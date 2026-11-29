from datetime import datetime, time, timedelta, timezone
from decimal import Decimal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_session, get_shop_membership
from app.modules.catalog.models import Product
from app.modules.finance.models import CreditTransaction
from app.modules.operations.idempotency import run_once
from app.modules.operations.schemas import HistoricalSalesImport
from app.modules.parties.models import Customer
from app.modules.sales.models import Payment, Sale, SaleItem
from app.modules.sales.router import money
from app.modules.shops.models import ShopMembership

router = APIRouter(prefix="/shops/{shop_id}/imports", tags=["imports"])
IST = timezone(timedelta(hours=5, minutes=30))


@router.post("/sales", status_code=201)
async def import_historical_sales(
    shop_id: UUID,
    data: HistoricalSalesImport,
    idempotency_key: str = Header(alias="Idempotency-Key"),
    _member: ShopMembership = Depends(get_shop_membership),
    session: AsyncSession = Depends(get_session),
):
    async def action() -> dict:
        today = datetime.now(IST).date()
        if any(row.occurred_on > today for row in data.rows):
            raise HTTPException(status_code=422, detail="Historical sale date cannot be in the future")
        products = (await session.scalars(select(Product).where(Product.shop_id == shop_id))).all()
        by_sku: dict[str, Product] = {}
        for product in products:
            key = product.sku.casefold()
            if key in by_sku:
                raise HTTPException(status_code=409, detail="Ambiguous case-insensitive product SKU")
            by_sku[key] = product
        missing = sorted({row.sku for row in data.rows if row.sku.casefold() not in by_sku})
        if missing:
            raise HTTPException(status_code=422, detail=f"Unknown product SKUs: {', '.join(missing[:10])}")

        customers = (await session.scalars(select(Customer).where(Customer.shop_id == shop_id))).all()
        by_name: dict[str, Customer] = {}
        ambiguous: set[str] = set()
        for customer in customers:
            key = customer.name.casefold()
            if key in by_name:
                ambiguous.add(key)
            else:
                by_name[key] = customer
        for row in data.rows:
            if row.payment_method == "credit" and not row.customer_name:
                raise HTTPException(status_code=422, detail="Credit rows require customer_name")
            if row.customer_name and row.customer_name.casefold() in ambiguous:
                raise HTTPException(status_code=422, detail=f"Ambiguous customer name: {row.customer_name}")
            if row.customer_name and row.customer_name.casefold() not in by_name:
                customer = Customer(id=uuid4(), shop_id=shop_id, name=row.customer_name.strip())
                by_name[row.customer_name.casefold()] = customer
                session.add(customer)
        await session.flush()

        sales: list[Sale] = []
        items: list[SaleItem] = []
        payments: list[Payment] = []
        credits: list[CreditTransaction] = []
        for row in data.rows:
            product = by_sku[row.sku.casefold()]
            customer = by_name.get(row.customer_name.casefold()) if row.customer_name else None
            occurred_at = datetime.combine(row.occurred_on, time(hour=12), tzinfo=IST).astimezone(timezone.utc)
            total = money(row.quantity * row.unit_price)
            if total <= Decimal("0"):
                raise HTTPException(status_code=422, detail="Imported sale total must be positive")
            sale = Sale(
                id=uuid4(), shop_id=shop_id, customer_id=customer.id if customer else None,
                occurred_at=occurred_at, total_amount=total,
                discount_amount=Decimal("0"), status="completed", source="import",
            )
            sales.append(sale)
            items.append(SaleItem(
                shop_id=shop_id, sale_id=sale.id, product_id=product.id,
                batch_id=None, quantity=row.quantity,
                unit_price=row.unit_price, unit_cost=row.unit_cost,
            ))
            payments.append(Payment(
                shop_id=shop_id, sale_id=sale.id,
                method=row.payment_method, amount=total,
            ))
            if row.payment_method == "credit":
                due_at = datetime.combine(row.due_on, time(hour=23, minute=59), tzinfo=IST).astimezone(timezone.utc) if row.due_on else None
                credits.append(CreditTransaction(
                    shop_id=shop_id, customer_id=customer.id, sale_id=sale.id,
                    kind="credit_sale", amount_change=total,
                    due_at=due_at, occurred_at=occurred_at,
                ))
        session.add_all(sales)
        await session.flush()
        session.add_all(items + payments + credits)
        await session.flush()
        return {
            "imported": len(sales), "first_date": min(row.occurred_on for row in data.rows).isoformat(),
            "last_date": max(row.occurred_on for row in data.rows).isoformat(),
            "inventory_changed": False,
        }
    return await run_once(session, shop_id, "historical_sales_import", idempotency_key, data, action)
