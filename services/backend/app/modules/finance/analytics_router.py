from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_session, get_shop_membership
from app.modules.catalog.models import Category, InventoryBatch, Product
from app.modules.finance.models import CreditTransaction, Expense
from app.modules.operations.idempotency import json_value
from app.modules.purchases.models import SupplierPayment
from app.modules.sales.models import Payment, Sale, SaleItem
from app.modules.shops.models import ShopMembership

router = APIRouter(prefix="/shops/{shop_id}/analytics", tags=["analytics"])
IST = timezone(timedelta(hours=5, minutes=30))
ZERO = Decimal("0")
CENT = Decimal("0.01")


def amount(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def date_bounds(start_date: date | None, end_date: date | None) -> tuple[datetime, datetime, date, date]:
    today = datetime.now(IST).date()
    first = start_date or today.replace(day=1)
    last = end_date or today
    if first > last or (last - first).days > 730:
        raise HTTPException(status_code=422, detail="Select a valid range of at most 731 days")
    start = datetime.combine(first, time.min, tzinfo=IST).astimezone(timezone.utc)
    end = datetime.combine(last + timedelta(days=1), time.min, tzinfo=IST).astimezone(timezone.utc)
    return start, end, first, last


async def calculate_summary(
    session: AsyncSession,
    shop_id: UUID,
    start_date: date | None,
    end_date: date | None,
    category_id: UUID | None,
) -> dict:
    start, end, first, last = date_bounds(start_date, end_date)
    if category_id and not await session.scalar(select(Category.id).where(
        Category.shop_id == shop_id, Category.id == category_id
    )):
        raise HTTPException(status_code=404, detail="Category not found")
    sales = (await session.scalars(select(Sale).where(
        Sale.shop_id == shop_id, Sale.status == "completed",
        Sale.occurred_at >= start, Sale.occurred_at < end,
    ).order_by(Sale.occurred_at))).all()
    sale_ids = [sale.id for sale in sales]
    sale_by_id = {sale.id: sale for sale in sales}
    items = []
    if sale_ids:
        items = (await session.execute(select(
            SaleItem, Product.name, Product.category_id
        ).join(Product, Product.id == SaleItem.product_id).where(
            SaleItem.shop_id == shop_id, SaleItem.sale_id.in_(sale_ids),
        ))).all()
    subtotal_by_sale: dict[UUID, Decimal] = defaultdict(lambda: ZERO)
    for item, _name, _category in items:
        subtotal_by_sale[item.sale_id] += item.quantity * item.unit_price

    revenue = ZERO
    cogs = ZERO
    by_product: dict[UUID, dict] = {}
    by_day: dict[str, dict] = defaultdict(lambda: {"revenue": ZERO, "cogs": ZERO, "sales": set()})
    for item, name, item_category in items:
        if category_id and item_category != category_id:
            continue
        sale = sale_by_id[item.sale_id]
        gross = item.quantity * item.unit_price
        subtotal = subtotal_by_sale[item.sale_id]
        net = gross * sale.total_amount / subtotal if subtotal > 0 else ZERO
        cost = amount(item.quantity * item.unit_cost)
        revenue += net
        cogs += cost
        point = by_product.setdefault(item.product_id, {
            "product_id": str(item.product_id), "name": name,
            "quantity": ZERO, "revenue": ZERO, "gross_profit": ZERO,
        })
        point["quantity"] += item.quantity
        point["revenue"] += net
        point["gross_profit"] += net - cost
        day = sale.occurred_at.astimezone(IST).date().isoformat()
        by_day[day]["revenue"] += net
        by_day[day]["cogs"] += cost
        by_day[day]["sales"].add(sale.id)
    if not category_id:
        revenue = sum((sale.total_amount for sale in sales), ZERO)

    expenses = (await session.scalars(select(Expense).where(
        Expense.shop_id == shop_id, Expense.reversed_at.is_(None),
        Expense.occurred_at >= start, Expense.occurred_at < end,
    ))).all()
    expense_total = sum((row.amount for row in expenses), ZERO)
    expense_breakdown: dict[str, Decimal] = defaultdict(lambda: ZERO)
    for row in expenses:
        expense_breakdown[row.category] += row.amount

    cash_sales = await session.scalar(select(func.coalesce(func.sum(Payment.amount), 0)).join(
        Sale, Sale.id == Payment.sale_id
    ).where(
        Payment.shop_id == shop_id, Payment.method.in_(["cash", "upi"]),
        Sale.status == "completed", Sale.occurred_at >= start, Sale.occurred_at < end,
    ))
    repayments = await session.scalar(select(func.coalesce(func.sum(-CreditTransaction.amount_change), 0)).where(
        CreditTransaction.shop_id == shop_id, CreditTransaction.kind == "repayment",
        CreditTransaction.occurred_at >= start, CreditTransaction.occurred_at < end,
    ))
    credit_outstanding = await session.scalar(select(func.coalesce(func.sum(CreditTransaction.amount_change), 0)).where(
        CreditTransaction.shop_id == shop_id,
    ))
    purchase_outflow = await session.scalar(select(func.coalesce(func.sum(SupplierPayment.amount), 0)).where(
        SupplierPayment.shop_id == shop_id,
        SupplierPayment.occurred_at >= start, SupplierPayment.occurred_at < end,
    ))
    inventory_value = await session.scalar(select(func.coalesce(func.sum(
        InventoryBatch.remaining_quantity * InventoryBatch.unit_cost
    ), 0)).where(InventoryBatch.shop_id == shop_id))

    products = list(by_product.values())
    trend = [{
        "date": day, "revenue": amount(values["revenue"]), "cogs": amount(values["cogs"]),
        "gross_profit": amount(values["revenue"] - values["cogs"]), "sales_count": len(values["sales"]),
    } for day, values in sorted(by_day.items())]
    for point in products:
        point["revenue"] = amount(point["revenue"])
        point["gross_profit"] = amount(point["gross_profit"])
    revenue = amount(revenue)
    cogs = amount(cogs)
    gross_profit = revenue - cogs
    result = {
        "start_date": first, "end_date": last, "category_id": category_id,
        "revenue": revenue, "cost_of_goods_sold": cogs, "gross_profit": gross_profit,
        "operating_expenses": expense_total,
        "net_operating_profit": gross_profit - expense_total if category_id is None else None,
        "cash_sales_collected": cash_sales, "customer_repayments": repayments,
        "cash_collected": cash_sales + repayments,
        "purchase_payments": purchase_outflow,
        "net_cash_flow": cash_sales + repayments - expense_total - purchase_outflow,
        "cash_scope": "shop" if category_id else "selected_range",
        "customer_credit_outstanding": credit_outstanding,
        "inventory_value": amount(inventory_value),
        "sales_count": len(sales) if category_id is None else len({sale_id for values in by_day.values() for sale_id in values["sales"]}),
        "top_selling_products": sorted(products, key=lambda row: row["quantity"], reverse=True)[:10],
        "most_profitable_products": sorted(products, key=lambda row: row["gross_profit"], reverse=True)[:10],
        "expense_breakdown": [{"category": key, "amount": amount} for key, amount in sorted(expense_breakdown.items())],
        "daily_trend": trend,
    }
    return json_value(result)


@router.get("/summary")
async def analytics_summary(
    shop_id: UUID,
    start_date: date | None = None,
    end_date: date | None = None,
    category_id: UUID | None = None,
    _member: ShopMembership = Depends(get_shop_membership),
    session: AsyncSession = Depends(get_session),
):
    return await calculate_summary(session, shop_id, start_date, end_date, category_id)


@router.get("/profit")
async def profit_report(
    shop_id: UUID,
    start_date: date | None = None,
    end_date: date | None = None,
    category_id: UUID | None = None,
    _member: ShopMembership = Depends(get_shop_membership),
    session: AsyncSession = Depends(get_session),
):
    summary = await calculate_summary(session, shop_id, start_date, end_date, category_id)
    return {key: summary[key] for key in (
        "start_date", "end_date", "category_id", "revenue", "cost_of_goods_sold",
        "gross_profit", "operating_expenses", "net_operating_profit",
    )}


@router.get("/sales-report")
async def sales_report(
    shop_id: UUID,
    period: str = Query(default="daily", pattern="^(daily|weekly|monthly)$"),
    start_date: date | None = None,
    end_date: date | None = None,
    _member: ShopMembership = Depends(get_shop_membership),
    session: AsyncSession = Depends(get_session),
):
    summary = await calculate_summary(session, shop_id, start_date, end_date, None)
    buckets: dict[str, dict] = defaultdict(lambda: {
        "revenue": ZERO, "cogs": ZERO, "gross_profit": ZERO, "sales_count": 0,
    })
    for row in summary["daily_trend"]:
        day = date.fromisoformat(row["date"])
        key = (
            day.isoformat() if period == "daily" else
            f"{day.isocalendar().year}-W{day.isocalendar().week:02d}" if period == "weekly" else
            day.strftime("%Y-%m")
        )
        bucket = buckets[key]
        for amount in ("revenue", "cogs", "gross_profit"):
            bucket[amount] += Decimal(row[amount])
        bucket["sales_count"] += row["sales_count"]
    return json_value([{"period": key, **value} for key, value in sorted(buckets.items())])
