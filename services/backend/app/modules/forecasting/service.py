"""Shop-scoped historical aggregation, model selection, and persistence."""

from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.catalog.models import InventoryBatch, Product, StockMovement
from app.modules.forecasting.models import DemandForecast
from app.modules.forecasting.pipeline import forecast, summarize_demand
from app.modules.sales.models import Sale, SaleItem

IST = timezone(timedelta(hours=5, minutes=30))
THREE = Decimal("0.001")


def payload(row: DemandForecast, product: Product) -> dict:
    return {
        "id": str(row.id), "run_id": str(row.run_id), "product_id": str(row.product_id),
        "product_name": product.name, "unit": product.unit, "horizon_days": row.horizon_days,
        "generated_at": row.generated_at.isoformat(),
        "forecast_start": (row.generated_at.astimezone(IST).date() + timedelta(days=1)).isoformat(),
        "expected_demand": str(row.expected_demand) if row.expected_demand is not None else None,
        "lower_demand": str(row.lower_demand) if row.lower_demand is not None else None,
        "upper_demand": str(row.upper_demand) if row.upper_demand is not None else None,
        "current_inventory": str(row.current_inventory),
        "expected_stockout_date": row.expected_stockout_date.isoformat() if row.expected_stockout_date else None,
        "suggested_replenishment": str(row.suggested_replenishment) if row.suggested_replenishment is not None else None,
        "methodology": row.methodology, "data_sufficiency": row.data_sufficiency,
        "history_days": row.history_days, "observed_days": row.observed_days,
        "mae": str(row.mae) if row.mae is not None else None,
        "wape": str(row.wape) if row.wape is not None else None,
        "daily_curve": row.daily_curve, "notes": row.notes,
    }


async def generate_forecasts(session: AsyncSession, shop_id: UUID, horizon_days: int,
                             product_ids: list[UUID] | None = None,
                             festival_dates: list[date] | None = None) -> dict:
    if product_ids and len(set(product_ids)) != len(product_ids):
        raise HTTPException(status_code=422, detail="Duplicate product ID")
    products = (await session.scalars(select(Product).where(
        Product.shop_id == shop_id, Product.active.is_(True),
        *( [Product.id.in_(product_ids)] if product_ids else []),
    ).order_by(Product.name).limit(500))).all()
    if product_ids and len(products) != len(product_ids):
        raise HTTPException(status_code=404, detail="Product not found in this shop")
    today = datetime.now(IST).date()
    start = today + timedelta(days=1)
    first = today - timedelta(days=729)
    bound = datetime.combine(first, time.min, IST).astimezone(timezone.utc)
    end = datetime.combine(today, time.min, IST).astimezone(timezone.utc)
    day_expr = func.date(func.timezone("Asia/Kolkata", Sale.occurred_at))
    rows = (await session.execute(select(SaleItem.product_id, day_expr, func.sum(SaleItem.quantity),
            func.sum(SaleItem.quantity * SaleItem.unit_price)).join(
        Sale, (Sale.id == SaleItem.sale_id) & (Sale.shop_id == SaleItem.shop_id)
    ).where(Sale.shop_id == shop_id, Sale.status == "completed", Sale.occurred_at >= bound,
            Sale.occurred_at < end).group_by(SaleItem.product_id, day_expr))).all()
    demand: dict[UUID, dict[date, float]] = defaultdict(dict)
    prices: dict[UUID, dict[date, float]] = defaultdict(dict)
    for product_id, day, quantity, gross in rows:
        demand[product_id][day] = float(quantity)
        prices[product_id][day] = float(gross / quantity)

    # Reconstruct known zero balances after the first positive stock movement. Earlier imported
    # history has unknown stock status and remains uncensored.
    move_day = func.date(func.timezone("Asia/Kolkata", StockMovement.created_at))
    moves = (await session.execute(select(StockMovement.product_id, move_day,
            func.sum(StockMovement.quantity_change)).where(StockMovement.shop_id == shop_id,
            StockMovement.created_at >= bound, StockMovement.created_at < end)
            .group_by(StockMovement.product_id, move_day)
            .order_by(StockMovement.product_id, move_day))).all()
    by_move: dict[UUID, list[tuple[date, float]]] = defaultdict(list)
    for product_id, day, change in moves:
        by_move[product_id].append((day, float(change)))
    stockout: dict[UUID, set[date]] = defaultdict(set)
    for product_id, changes in by_move.items():
        balance = 0.0
        known = False
        for index, (day, change) in enumerate(changes):
            if change > 0:
                known = True
            balance += change
            next_day = changes[index + 1][0] if index + 1 < len(changes) else today
            if known and balance <= 0:
                cursor = day
                while cursor < next_day:
                    stockout[product_id].add(cursor)
                    cursor += timedelta(days=1)

    product_map = {product.id: product for product in products}
    peer_rates: dict[UUID, list[tuple[UUID, float]]] = defaultdict(list)
    # Category estimates use all shop products, including those outside a filtered request.
    categories = dict((await session.execute(select(Product.id, Product.category_id).where(
        Product.shop_id == shop_id, Product.active.is_(True)))).all())
    for product_id, by_day in demand.items():
        category = categories.get(product_id)
        if category and len(by_day) >= 3:
            span = max(7, (today - min(by_day)).days)
            peer_rates[category].append((product_id, sum(by_day.values()) / span))

    batches = (await session.scalars(select(InventoryBatch).where(
        InventoryBatch.shop_id == shop_id, InventoryBatch.remaining_quantity > 0,
        (InventoryBatch.expiry_date.is_(None) | (InventoryBatch.expiry_date >= today)),
        *( [InventoryBatch.product_id.in_(product_map)] if product_map else []),
    ))).all()
    inventory: dict[UUID, Decimal] = defaultdict(lambda: Decimal("0"))
    for batch in batches:
        inventory[batch.product_id] += batch.remaining_quantity
    run_id = uuid4()
    generated_at = datetime.now(timezone.utc)
    saved: list[DemandForecast] = []
    for product in products:
        sales = demand[product.id]
        first_day = min(sales) if sales else today
        days = (today - first_day).days
        history = [None if first_day + timedelta(days=i) in stockout[product.id]
                   and first_day + timedelta(days=i) not in sales else
                   sales.get(first_day + timedelta(days=i), 0.0) for i in range(days)]
        price_history = [prices[product.id].get(first_day + timedelta(days=i)) for i in range(days)]
        peers = [rate for peer_id, rate in peer_rates.get(product.category_id, [])
                 if peer_id != product.id] if product.category_id else []
        proxy = sum(peers) / len(peers) if peers else None
        result = forecast(history, start, horizon_days, float(product.selling_price),
                          set(festival_dates or []), proxy, price_history)
        current = inventory[product.id]
        expected = lower = upper = replenishment = stockout_date = None
        daily_curve = []
        if result["daily"]:
            expected, lower, upper, stockout_date, replenishment = summarize_demand(
                result["daily"], result["mae"], float(current), start, float(product.minimum_stock))
            daily_curve = [{"date": (start + timedelta(days=i)).isoformat(),
                            "expected": round(value, 3)} for i, value in enumerate(result["daily"])]
        row = DemandForecast(
            run_id=run_id, shop_id=shop_id, product_id=product.id, generated_at=generated_at,
            horizon_days=horizon_days, expected_demand=Decimal(str(expected)).quantize(THREE) if expected is not None else None,
            lower_demand=Decimal(str(lower)).quantize(THREE) if lower is not None else None,
            upper_demand=Decimal(str(upper)).quantize(THREE) if upper is not None else None,
            current_inventory=current, expected_stockout_date=stockout_date,
            suggested_replenishment=Decimal(str(replenishment)).quantize(THREE) if replenishment is not None else None,
            methodology=result["methodology"], data_sufficiency=result["data_sufficiency"],
            history_days=days, observed_days=sum(value is not None and value > 0 for value in history),
            mae=Decimal(str(result["mae"])).quantize(THREE) if result["mae"] is not None else None,
            wape=Decimal(str(result["wape"])).quantize(Decimal("0.0001")) if result["wape"] is not None else None,
            daily_curve=daily_curve, notes=result["notes"],
        )
        session.add(row)
        saved.append(row)
    await session.commit()
    return {"run_id": str(run_id), "generated_at": generated_at.isoformat(), "horizon_days": horizon_days,
            "forecasts": [payload(row, product_map[row.product_id]) for row in saved]}


async def latest_forecasts(session: AsyncSession, shop_id: UUID) -> dict:
    latest = await session.scalar(select(DemandForecast.run_id).where(
        DemandForecast.shop_id == shop_id).order_by(DemandForecast.generated_at.desc()).limit(1))
    if latest is None:
        return {"run_id": None, "forecasts": []}
    rows = (await session.execute(select(DemandForecast, Product).join(
        Product, (Product.id == DemandForecast.product_id) & (Product.shop_id == DemandForecast.shop_id)
    ).where(DemandForecast.shop_id == shop_id, DemandForecast.run_id == latest)
        .order_by(Product.name))).all()
    return {"run_id": str(latest), "forecasts": [payload(row, product) for row, product in rows]}
