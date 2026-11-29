"""Build notifications from real shop records with database-level deduplication."""

from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.catalog.models import InventoryBatch, Product
from app.modules.finance.analytics_router import IST, calculate_summary
from app.modules.finance.models import CreditTransaction
from app.modules.finance.router import overdue_amount
from app.modules.notifications.models import Notification, NotificationPreferences
from app.modules.parties.models import Customer
from app.modules.sales.models import Sale, SaleItem

DEFAULTS = {"enabled": True, "low_stock": True, "expiry": True, "overdue_credit": True,
            "daily_summary": False, "weekly_summary": False, "scheduled_enabled": False}


def preference_payload(row: NotificationPreferences | None) -> dict:
    return {key: getattr(row, key) if row is not None else value for key, value in DEFAULTS.items()}


def notification_payload(row: Notification) -> dict:
    return {"id": str(row.id), "kind": row.kind, "title": row.title, "message": row.message,
            "details": row.details, "period_key": row.period_key,
            "created_at": row.created_at.isoformat(),
            "read_at": row.read_at.isoformat() if row.read_at else None}


def candidate(shop_id: UUID, kind: str, entity: str, period: str, title: str,
              message: str, details: dict) -> dict:
    return {"id": uuid4(), "shop_id": shop_id, "kind": kind, "entity_key": entity,
            "period_key": period, "title": title, "message": message, "details": details}


def expiry_advice(batch: InventoryBatch, product: Product, daily_sales: Decimal,
                  earlier_quantity: Decimal, today: date) -> dict:
    days = (batch.expiry_date - today).days + 1
    projected = daily_sales * days
    expected_to_sell = min(batch.remaining_quantity, max(Decimal(0), projected - earlier_quantity))
    at_risk = batch.remaining_quantity - expected_to_sell
    risk_cost = (at_risk * batch.unit_cost).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if at_risk <= 0:
        action = "At the recent sales pace, this batch may sell before expiry. Keep it visible."
        suggested_price = None
    elif product.selling_price > batch.unit_cost:
        suggested_price = max(batch.unit_cost, (product.selling_price * Decimal("0.9")).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP))
        action = (f"About {at_risk.quantize(Decimal('0.001'))} {product.unit} may remain. "
                  f"Promote it soon; ₹{suggested_price:.2f} is an example price that stays at or above batch cost.")
    else:
        suggested_price = None
        action = (f"About {at_risk.quantize(Decimal('0.001'))} {product.unit} may remain. "
                  "Promote it or review return options; a discount below batch cost would lose money.")
    return {"recent_daily_sales": str(daily_sales.quantize(Decimal("0.001"))),
            "projected_sales_before_expiry": str(projected.quantize(Decimal("0.001"))),
            "at_risk_quantity": str(at_risk.quantize(Decimal("0.001"))),
            "at_risk_cost": str(risk_cost),
            "suggested_price": str(suggested_price) if suggested_price is not None else None,
            "action": action}


async def generate_notifications(session: AsyncSession, shop_id: UUID,
                                 include_summaries: bool = True,
                                 today: date | None = None) -> int:
    today = today or datetime.now(IST).date()
    prefs = await session.get(NotificationPreferences, shop_id)
    flags = preference_payload(prefs)
    if not flags["enabled"]:
        return 0
    period = today.isoformat()
    rows: list[dict] = []
    products = (await session.scalars(select(Product).where(
        Product.shop_id == shop_id, Product.active.is_(True)))).all()
    by_product = {product.id: product for product in products}
    batches = (await session.scalars(select(InventoryBatch).where(
        InventoryBatch.shop_id == shop_id, InventoryBatch.remaining_quantity > 0))).all()
    usable: dict[UUID, Decimal] = defaultdict(lambda: Decimal(0))
    velocity: dict[UUID, Decimal] = {}
    if flags["expiry"]:
        start = datetime.combine(today - timedelta(days=13), time.min, tzinfo=IST).astimezone(timezone.utc)
        end = datetime.combine(today + timedelta(days=1), time.min, tzinfo=IST).astimezone(timezone.utc)
        sold = (await session.execute(select(SaleItem.product_id, func.sum(SaleItem.quantity))
            .join(Sale, Sale.id == SaleItem.sale_id)
            .where(SaleItem.shop_id == shop_id, Sale.shop_id == shop_id,
                   Sale.status == "completed", Sale.occurred_at >= start, Sale.occurred_at < end)
            .group_by(SaleItem.product_id))).all()
        velocity = {product_id: quantity / Decimal(14) for product_id, quantity in sold}
    earlier: dict[UUID, Decimal] = defaultdict(lambda: Decimal(0))
    for batch in sorted(batches, key=lambda item: (str(item.product_id), item.expiry_date or date.max,
                                                   item.received_at, str(item.id))):
        if batch.expiry_date is None or batch.expiry_date >= today:
            usable[batch.product_id] += batch.remaining_quantity
        if (flags["expiry"] and batch.product_id in by_product and batch.expiry_date and
                today <= batch.expiry_date <= today + timedelta(days=7)):
            product = by_product[batch.product_id]
            advice = expiry_advice(batch, product, velocity.get(batch.product_id, Decimal(0)),
                                   earlier[batch.product_id], today)
            rows.append(candidate(shop_id, "expiry", str(batch.id), period,
                f"{product.name} expires soon",
                f"{batch.remaining_quantity} {product.unit} of {product.name} expires on {batch.expiry_date}.",
                {"product_id": str(product.id), "batch_id": str(batch.id),
                 "quantity": str(batch.remaining_quantity), "expiry_date": batch.expiry_date.isoformat(),
                 **advice}))
        if batch.expiry_date is None or batch.expiry_date >= today:
            earlier[batch.product_id] += batch.remaining_quantity
    if flags["low_stock"]:
        for product in products:
            quantity = usable[product.id]
            if quantity <= product.minimum_stock:
                rows.append(candidate(shop_id, "low_stock", str(product.id), period,
                    f"Low stock: {product.name}",
                    f"{product.name} has {quantity} {product.unit} available; minimum is {product.minimum_stock}.",
                    {"product_id": str(product.id), "quantity": str(quantity),
                     "minimum_stock": str(product.minimum_stock), "unit": product.unit}))
    if flags["overdue_credit"]:
        now = datetime.now(timezone.utc)
        credits = (await session.scalars(select(CreditTransaction).where(
            CreditTransaction.shop_id == shop_id).order_by(CreditTransaction.occurred_at,
                                                       CreditTransaction.id))).all()
        by_customer: dict[UUID, list[CreditTransaction]] = defaultdict(list)
        for credit in credits:
            by_customer[credit.customer_id].append(credit)
        customers = {row.id: row.name for row in (await session.scalars(select(Customer).where(
            Customer.shop_id == shop_id))).all()}
        for customer_id, entries in by_customer.items():
            overdue, oldest = overdue_amount(entries, now)
            if overdue > 0 and customer_id in customers:
                name = customers[customer_id]
                rows.append(candidate(shop_id, "overdue_credit", str(customer_id), period,
                    f"Overdue credit: {name}", f"{name} has ₹{overdue:.2f} overdue credit.",
                    {"customer_id": str(customer_id), "amount": str(overdue),
                     "oldest_due_at": oldest.isoformat() if oldest else None}))
    if include_summaries:
        if flags["daily_summary"]:
            day = today - timedelta(days=1)
            summary = await calculate_summary(session, shop_id, day, day, None)
            rows.append(candidate(shop_id, "daily_summary", "shop", day.isoformat(),
                f"Business summary for {day}",
                f"Sales ₹{summary['revenue']}; gross profit ₹{summary['gross_profit']}; expenses ₹{summary['operating_expenses']}.",
                {"start_date": day.isoformat(), "end_date": day.isoformat(),
                 "revenue": summary["revenue"], "gross_profit": summary["gross_profit"],
                 "operating_expenses": summary["operating_expenses"],
                 "customer_credit_outstanding": summary["customer_credit_outstanding"],
                 "low_stock_count": sum(usable[p.id] <= p.minimum_stock for p in products)}))
        if flags["weekly_summary"]:
            end = today - timedelta(days=today.weekday() + 1)
            start = end - timedelta(days=6)
            summary = await calculate_summary(session, shop_id, start, end, None)
            rows.append(candidate(shop_id, "weekly_summary", "shop", start.isoformat(),
                f"Business summary for {start}–{end}",
                f"Sales ₹{summary['revenue']}; gross profit ₹{summary['gross_profit']}; expenses ₹{summary['operating_expenses']}.",
                {"start_date": start.isoformat(), "end_date": end.isoformat(),
                 "revenue": summary["revenue"], "gross_profit": summary["gross_profit"],
                 "operating_expenses": summary["operating_expenses"],
                 "customer_credit_outstanding": summary["customer_credit_outstanding"],
                 "low_stock_count": sum(usable[p.id] <= p.minimum_stock for p in products)}))
    if not rows:
        return 0
    result = await session.execute(pg_insert(Notification).values(rows).on_conflict_do_nothing(
        constraint="uq_notification_dedupe"))
    await session.commit()
    return result.rowcount
