from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
import json
import logging
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import Numeric, case, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_session, get_shop_membership
from app.modules.catalog.models import Category, InventoryBatch, Product
from app.modules.finance.models import CreditTransaction, Expense
from app.modules.operations.idempotency import json_value
from app.modules.purchases.models import SupplierPayment
from app.modules.sales.models import Payment, Sale, SaleItem
from app.modules.shops.models import ShopMembership

router = APIRouter(prefix="/shops/{shop_id}/analytics", tags=["analytics"])
logger = logging.getLogger(__name__)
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
    sales_scope = select(
        Sale.id.label("sale_id"), Sale.total_amount, Sale.occurred_at,
    ).where(
        Sale.shop_id == shop_id, Sale.status == "completed",
        Sale.occurred_at >= start, Sale.occurred_at < end,
    ).cte("scoped_sales")
    sales_count, shop_revenue = (await session.execute(select(
        func.count(sales_scope.c.sale_id), func.coalesce(func.sum(sales_scope.c.total_amount), 0),
    ))).one()
    subtotals = select(
        SaleItem.sale_id,
        func.sum(SaleItem.quantity * SaleItem.unit_price).label("subtotal"),
    ).join(sales_scope, sales_scope.c.sale_id == SaleItem.sale_id).where(
        SaleItem.shop_id == shop_id,
    ).group_by(SaleItem.sale_id).cte("sale_subtotals")
    gross_line = SaleItem.quantity * SaleItem.unit_price
    # Allocate a sale-level discount across its lines before category filtering.
    net_line = case(
        (subtotals.c.subtotal > 0,
         cast(gross_line * sales_scope.c.total_amount, Numeric(60, 30))
         / cast(subtotals.c.subtotal, Numeric(60, 30))),
        else_=ZERO,
    )
    lines = select(
        SaleItem.sale_id, SaleItem.product_id, Product.name, Product.category_id,
        func.date(func.timezone("Asia/Kolkata", sales_scope.c.occurred_at)).label("sale_day"),
        SaleItem.quantity.label("quantity"), net_line.label("revenue"),
        func.round(SaleItem.quantity * SaleItem.unit_cost, 2).label("cost"),
    ).join(sales_scope, sales_scope.c.sale_id == SaleItem.sale_id).join(
        subtotals, subtotals.c.sale_id == SaleItem.sale_id,
    ).join(Product, Product.id == SaleItem.product_id).where(
        SaleItem.shop_id == shop_id,
    ).cte("sale_lines")
    selected_lines = lines.c.category_id == category_id if category_id else True
    product_rows = (await session.execute(select(
        lines.c.product_id, lines.c.name,
        func.sum(lines.c.quantity), func.sum(lines.c.revenue), func.sum(lines.c.cost),
    ).where(selected_lines).group_by(lines.c.product_id, lines.c.name))).all()
    day_rows = (await session.execute(select(
        lines.c.sale_day, func.sum(lines.c.revenue), func.sum(lines.c.cost),
        func.count(func.distinct(lines.c.sale_id)),
    ).where(selected_lines).group_by(lines.c.sale_day).order_by(lines.c.sale_day))).all()
    products = [{
        "product_id": str(product_id), "name": name, "quantity": quantity,
        "revenue": amount(product_revenue),
        "gross_profit": amount(product_revenue - product_cost),
    } for product_id, name, quantity, product_revenue, product_cost in product_rows]
    trend = [{
        "date": day.isoformat(), "revenue": amount(day_revenue), "cogs": amount(day_cost),
        "gross_profit": amount(day_revenue - day_cost), "sales_count": day_count,
    } for day, day_revenue, day_cost, day_count in day_rows]
    revenue = amount(sum((row[1] for row in day_rows), ZERO)) if category_id else amount(shop_revenue)
    cogs = amount(sum((row[2] for row in day_rows), ZERO))
    if category_id:
        sales_count = sum(row[3] for row in day_rows)

    expense_rows = (await session.execute(select(
        Expense.category, func.sum(Expense.amount),
    ).where(
        Expense.shop_id == shop_id, Expense.reversed_at.is_(None),
        Expense.occurred_at >= start, Expense.occurred_at < end,
    ).group_by(Expense.category).order_by(Expense.category))).all()
    expense_total = sum((value for _, value in expense_rows), ZERO)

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
        "sales_count": sales_count,
        "top_selling_products": sorted(products, key=lambda row: (-row["quantity"], row["product_id"]))[:10],
        "most_profitable_products": sorted(products, key=lambda row: (-row["gross_profit"], row["product_id"]))[:10],
        "expense_breakdown": [{"category": key, "amount": amount(value)} for key, value in expense_rows],
        "daily_trend": trend,
    }
    return json_value(result)


@router.get("/summary")
async def analytics_summary(
    shop_id: UUID,
    request: Request,
    start_date: date | None = None,
    end_date: date | None = None,
    category_id: UUID | None = None,
    _member: ShopMembership = Depends(get_shop_membership),
    session: AsyncSession = Depends(get_session),
):
    _, _, first, last = date_bounds(start_date, end_date)
    redis = getattr(request.app.state, "redis", None)
    cache_key = None
    if redis is not None:
        try:
            version = await redis.get(f"analytics:version:{shop_id}") or "0"
            cache_key = f"analytics:summary:{shop_id}:{version}:{first}:{last}:{category_id or 'all'}"
            cached = await redis.get(cache_key)
            if cached is not None:
                return json.loads(cached)
        except Exception:
            logger.warning("Analytics cache read failed", exc_info=True)
            cache_key = None
    result = await calculate_summary(session, shop_id, start_date, end_date, category_id)
    if cache_key is not None:
        try:
            await redis.set(cache_key, json.dumps(result), ex=60)
        except Exception:
            logger.warning("Analytics cache write failed", exc_info=True)
    return result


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
