"""Prepare, persist, and review constrained purchase recommendations."""

from collections import defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.catalog.models import InventoryBatch, Product
from app.modules.forecasting.service import IST, generate_forecasts
from app.modules.optimization.engine import money_from_scaled, solve, units
from app.modules.optimization.models import PurchasePlan
from app.modules.optimization.schemas import PlanDecision, PlanInput
from app.modules.parties.models import Supplier, SupplierProduct


def milli(value: Decimal) -> int:
    scaled = value * 1000
    if value < 0 or scaled != scaled.to_integral_value():
        raise HTTPException(status_code=422, detail="Quantities must be nonnegative with at most three decimals")
    return int(scaled)


def paise(value: Decimal) -> int:
    scaled = value * 100
    if scaled != scaled.to_integral_value():
        raise HTTPException(status_code=422, detail="Prices must have at most two decimals")
    return int(scaled)


def unmet_after_lead(curve: list[dict], batches: list[InventoryBatch], lead: int,
                     shelf_life: int | None, ratio: Decimal) -> int:
    """Use current batches first in expiry order; count demand a supplier can still serve."""
    remaining = [[batch.expiry_date, milli(batch.remaining_quantity)] for batch in batches]
    remaining.sort(key=lambda row: row[0] or date.max)
    unmet = 0
    for offset, point in enumerate(curve):
        day = date.fromisoformat(point["date"])
        demand = milli((Decimal(str(point["expected"])) * ratio).quantize(
            Decimal("0.001"), rounding=ROUND_HALF_UP))
        for batch in remaining:
            if batch[0] is not None and batch[0] < day:
                batch[1] = 0
            take = min(batch[1], demand)
            batch[1] -= take
            demand -= take
            if demand == 0:
                break
        if offset >= lead and (shelf_life is None or offset < lead + shelf_life):
            unmet += demand
    return unmet


def plan_payload(row: PurchasePlan) -> dict:
    return {"id": str(row.id), "shop_id": str(row.shop_id), "status": row.status,
            "budget": str(row.budget), "horizon_days": row.horizon_days,
            "objective": row.objective, "forecast_run_id": str(row.forecast_run_id),
            "created_at": row.created_at.isoformat(), "updated_at": row.updated_at.isoformat(),
            **row.result}


def totals(result: dict, budget: Decimal) -> dict:
    investment = sum((Decimal(row["investment"]) for row in result["items"]), Decimal(0))
    revenue = sum((Decimal(row["expected_revenue"]) for row in result["items"]), Decimal(0))
    profit = revenue - investment
    return {**result, "total_investment": str(investment), "expected_revenue": str(revenue),
            "expected_incremental_profit": str(profit), "remaining_budget": str(budget - investment),
            "expected_return_percent": str((profit * 100 / investment).quantize(Decimal("0.1")))
            if investment else None}


async def create_plan(session: AsyncSession, shop_id: UUID, user_id: str, data: PlanInput) -> dict:
    selected = set(data.product_ids or [])
    essentials = set(data.essential_product_ids) | set(data.essential_minimums)
    if data.product_ids and not essentials.issubset(selected):
        raise HTTPException(status_code=422, detail="Essential products must be in the selected products")
    for mapping in (data.storage_capacities, data.essential_minimums):
        for value in mapping.values():
            milli(value)
    if any(days <= 0 or days > 365 for days in data.shelf_life_days.values()):
        raise HTTPException(status_code=422, detail="Shelf life must be 1 to 365 days")
    forecast = await generate_forecasts(session, shop_id, data.horizon_days, data.product_ids)
    forecasts = {UUID(row["product_id"]): row for row in forecast["forecasts"]}
    if not (essentials | set(data.storage_capacities) | set(data.shelf_life_days)).issubset(forecasts):
        raise HTTPException(status_code=404, detail="Configured product not found in this shop")
    products = {row.id: row for row in (await session.scalars(select(Product).where(
        Product.shop_id == shop_id, Product.id.in_(forecasts)))).all()}
    offers = (await session.execute(select(SupplierProduct, Supplier.name).join(
        Supplier, (Supplier.id == SupplierProduct.supplier_id) &
        (Supplier.shop_id == SupplierProduct.shop_id)).where(
            SupplierProduct.shop_id == shop_id, SupplierProduct.product_id.in_(forecasts)))).all()
    by_product: dict[UUID, list[tuple[SupplierProduct, str]]] = defaultdict(list)
    for quote, name in offers:
        by_product[quote.product_id].append((quote, name))
    batches = (await session.scalars(select(InventoryBatch).where(
        InventoryBatch.shop_id == shop_id, InventoryBatch.product_id.in_(forecasts),
        InventoryBatch.remaining_quantity > 0,
        (InventoryBatch.expiry_date.is_(None) |
         (InventoryBatch.expiry_date >= datetime.now(IST).date()))))).all()
    stock: dict[UUID, list[InventoryBatch]] = defaultdict(list)
    for batch in batches:
        stock[batch.product_id].append(batch)
    options = []
    exclusions = []
    essential_minimums: dict[str, int] = {}
    for product_id, row in forecasts.items():
        product = products[product_id]
        current = Decimal(row["current_inventory"])
        minimum = data.essential_minimums.get(product_id, product.minimum_stock)
        min_buy = milli(max(Decimal(0), minimum - current)) if product_id in essentials else 0
        if min_buy:
            essential_minimums[str(product_id)] = min_buy
        if row["expected_demand"] is None:
            exclusions.append({"product_id": str(product_id), "product_name": product.name,
                               "reason": "Insufficient product or category sales history."})
            continue
        if not by_product[product_id]:
            exclusions.append({"product_id": str(product_id), "product_name": product.name,
                               "reason": "No recorded supplier quote."})
            continue
        capacity = data.storage_capacities.get(product_id)
        room = milli(max(Decimal(0), capacity - current)) if capacity is not None else None
        ratio = (Decimal(row["lower_demand"]) / Decimal(row["expected_demand"])) if (
            data.objective == "low_risk" and Decimal(row["expected_demand"]) > 0) else Decimal(1)
        eligible = 0
        for quote, supplier_name in by_product[product_id]:
            if quote.lead_time_days >= data.horizon_days:
                continue
            shelf = data.shelf_life_days.get(product_id)
            if shelf is None:
                observed_shelf = [(batch.expiry_date - batch.received_at.astimezone(IST).date()).days
                                  for batch in stock[product_id] if batch.expiry_date and batch.received_at]
                reliable = [days for days in observed_shelf if 0 < days <= 365]
                shelf = min(reliable) if len(reliable) >= 2 else None
            unmet = unmet_after_lead(row["daily_curve"], stock[product_id],
                                     quote.lead_time_days, shelf, ratio)
            if unmet == 0 and min_buy == 0:
                continue
            if room == 0:
                continue
            options.append({
                "product_id": str(product_id), "product_name": product.name, "unit": product.unit,
                "supplier_id": str(quote.supplier_id), "supplier_name": supplier_name,
                "lead_time_days": quote.lead_time_days, "pack_size": str(quote.pack_size),
                "minimum_order_quantity": str(quote.minimum_order_quantity),
                "quoted_price": str(quote.quoted_price), "selling_price": str(product.selling_price),
                "cost_paise": paise(quote.quoted_price), "selling_paise": paise(product.selling_price),
                "pack_milli": milli(quote.pack_size), "moq_milli": milli(quote.minimum_order_quantity),
                "unmet_milli": unmet, "essential_milli": min_buy, "capacity_milli": room,
                "essential": product_id in essentials, "forecast_demand": row["expected_demand"],
                "current_inventory": row["current_inventory"], "data_sufficiency": row["data_sufficiency"],
                "shelf_life_days": shelf,
            })
            eligible += 1
        if not eligible:
            exclusions.append({"product_id": str(product_id), "product_name": product.name,
                               "reason": "Existing stock covers demand, or supplier timing, shelf life, or storage leaves no feasible replenishment."})
    solved = solve(options, paise(data.budget), data.objective, essential_minimums)
    if solved["solver_status"] in {"infeasible", "unknown"}:
        raise HTTPException(status_code=422, detail="No feasible plan under this budget and the essential, pack, supplier, or storage constraints")
    chosen = {item["product_id"] for item in solved["items"]}
    for product_id, row in forecasts.items():
        if str(product_id) not in chosen and not any(entry["product_id"] == str(product_id) for entry in exclusions):
            exclusions.append({"product_id": str(product_id), "product_name": row["product_name"],
                               "reason": "A different product or supplier produced more value within the budget; minimum order or margin may also make this unattractive."})
    result = totals({**solved, "exclusions": exclusions,
                     "assumptions": ["Estimates use the latest sales forecast and recorded supplier quotes.",
                                     "Only extra sales not covered by usable current stock are valued.",
                                     "Batch expiry, quote lead time, pack size and minimum order are applied where recorded.",
                                     "This plan does not create purchase orders or reserve stock."]}, data.budget)
    row = PurchasePlan(shop_id=shop_id, created_by=user_id, budget=data.budget,
                       horizon_days=data.horizon_days, objective=data.objective,
                       forecast_run_id=UUID(forecast["run_id"]),
                       snapshot={"input": data.model_dump(mode="json"), "options": options,
                                 "essential_minimums": essential_minimums}, result=result)
    session.add(row)
    await session.commit()
    return plan_payload(row)


async def latest_plan(session: AsyncSession, shop_id: UUID) -> dict | None:
    row = await session.scalar(select(PurchasePlan).where(PurchasePlan.shop_id == shop_id)
                               .order_by(PurchasePlan.created_at.desc()).limit(1))
    return plan_payload(row) if row else None


async def decide_plan(session: AsyncSession, shop_id: UUID, plan_id: UUID,
                      data: PlanDecision) -> dict:
    row = await session.scalar(select(PurchasePlan).where(PurchasePlan.shop_id == shop_id,
        PurchasePlan.id == plan_id).with_for_update())
    if row is None:
        raise HTTPException(status_code=404, detail="Plan not found")
    if row.status != "draft":
        raise HTTPException(status_code=409, detail="Plan was already decided")
    if data.decision == "reject" and data.edits:
        raise HTTPException(status_code=422, detail="A rejected plan cannot have edits")
    if data.decision == "approve":
        changed = {str(edit.product_id): milli(edit.quantity) for edit in data.edits}
        if len(changed) != len(data.edits):
            raise HTTPException(status_code=422, detail="Duplicate product edit")
        items = [dict(item) for item in row.result["items"]]
        if not set(changed).issubset({item["product_id"] for item in items}):
            raise HTTPException(status_code=422, detail="Edits must refer to selected products")
        for item in items:
            if item["product_id"] not in changed:
                continue
            quantity = changed[item["product_id"]]
            option = next(option for option in row.snapshot["options"] if
                          option["product_id"] == item["product_id"] and
                          option["supplier_id"] == item["supplier_id"])
            if quantity and (quantity % option["pack_milli"] or quantity < option["moq_milli"]):
                raise HTTPException(status_code=422, detail="Edited quantity must meet pack size and minimum order")
            if option["capacity_milli"] is not None and quantity > option["capacity_milli"]:
                raise HTTPException(status_code=422, detail="Edited quantity exceeds storage capacity")
            if quantity > max(option["unmet_milli"], option["essential_milli"], option["moq_milli"]) + option["pack_milli"]:
                raise HTTPException(status_code=422, detail="Edited quantity exceeds planning demand")
            sales = min(quantity, option["unmet_milli"])
            item.update(quantity=units(quantity), expected_additional_sales=units(sales),
                        investment=money_from_scaled(quantity * option["cost_paise"]),
                        expected_revenue=money_from_scaled(sales * option["selling_paise"]),
                        expected_profit=money_from_scaled(sales * option["selling_paise"] -
                                                           quantity * option["cost_paise"]))
        items = [item for item in items if Decimal(item["quantity"]) > 0]
        for product_id, minimum in row.snapshot["essential_minimums"].items():
            if sum(milli(Decimal(item["quantity"])) for item in items if item["product_id"] == product_id) < minimum:
                raise HTTPException(status_code=422, detail="Edited plan misses an essential stock minimum")
        result = totals({**row.result, "items": items}, row.budget)
        if Decimal(result["total_investment"]) > row.budget:
            raise HTTPException(status_code=422, detail="Edited plan exceeds budget")
        row.result = result
    row.status = "approved" if data.decision == "approve" else "rejected"
    row.updated_at = datetime.now(timezone.utc)
    await session.commit()
    return plan_payload(row)
