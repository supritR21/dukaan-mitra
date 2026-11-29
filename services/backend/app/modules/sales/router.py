from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from html import escape
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from fastapi.responses import HTMLResponse
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_session, get_shop_membership
from app.modules.catalog.models import InventoryBatch, Product, StockMovement
from app.modules.finance.models import CreditTransaction
from app.modules.operations.idempotency import json_value, run_once
from app.modules.operations.schemas import SaleInput
from app.modules.parties.models import Customer
from app.modules.parties.router import require_customer
from app.modules.sales.models import Payment, Sale, SaleItem
from app.modules.shops.models import Shop, ShopMembership

router = APIRouter(prefix="/shops/{shop_id}/sales", tags=["sales"])
CENT = Decimal("0.01")


def money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def utc_or_now(value: datetime | None) -> datetime:
    if value is None:
        return datetime.now(timezone.utc)
    if value.tzinfo is None:
        raise HTTPException(status_code=422, detail="Timestamp must include a timezone")
    return value.astimezone(timezone.utc)


async def require_sale(session: AsyncSession, shop_id: UUID, sale_id: UUID, *, lock=False) -> Sale:
    query = select(Sale).where(Sale.id == sale_id, Sale.shop_id == shop_id)
    sale = await session.scalar(query.with_for_update() if lock else query)
    if sale is None:
        raise HTTPException(status_code=404, detail="Sale not found")
    return sale


async def sale_detail(session: AsyncSession, sale: Sale) -> dict:
    items = (await session.execute(select(SaleItem, Product.name, Product.unit).join(
        Product, Product.id == SaleItem.product_id
    ).where(SaleItem.shop_id == sale.shop_id, SaleItem.sale_id == sale.id)
    .order_by(SaleItem.id))).all()
    payments = (await session.scalars(select(Payment).where(
        Payment.shop_id == sale.shop_id, Payment.sale_id == sale.id
    ))).all()
    return json_value({
        "id": sale.id, "shop_id": sale.shop_id, "customer_id": sale.customer_id,
        "occurred_at": sale.occurred_at, "total_amount": sale.total_amount,
        "discount_amount": sale.discount_amount, "status": sale.status,
        "reversed_at": sale.reversed_at, "source": sale.source,
        "items": [{
            "id": item.id, "product_id": item.product_id, "product_name": name,
            "unit": unit, "batch_id": item.batch_id, "quantity": item.quantity,
            "unit_price": item.unit_price, "unit_cost": item.unit_cost,
        } for item, name, unit in items],
        "payments": [{"id": payment.id, "method": payment.method, "amount": payment.amount} for payment in payments],
    })


@router.post("", status_code=201)
async def create_sale(
    shop_id: UUID,
    data: SaleInput,
    idempotency_key: str = Header(alias="Idempotency-Key"),
    _member: ShopMembership = Depends(get_shop_membership),
    session: AsyncSession = Depends(get_session),
):
    async def action() -> dict:
        if data.customer_id:
            await require_customer(session, shop_id, data.customer_id)
        product_ids = sorted((item.product_id for item in data.items), key=str)
        products = (await session.scalars(select(Product).where(
            Product.shop_id == shop_id, Product.id.in_(product_ids)
        ))).all()
        product_by_id = {product.id: product for product in products}
        if len(product_by_id) != len(product_ids):
            raise HTTPException(status_code=404, detail="Product not found")
        if any(not product.active for product in products):
            raise HTTPException(status_code=409, detail="Inactive products cannot be sold")
        lines = {item.product_id: item for item in data.items}
        subtotal = sum((
            money(item.quantity * (item.unit_price if item.unit_price is not None else product_by_id[item.product_id].selling_price))
            for item in data.items
        ), Decimal("0"))
        if data.discount_amount > subtotal:
            raise HTTPException(status_code=422, detail="Discount exceeds subtotal")
        total = subtotal - data.discount_amount
        if sum((payment.amount for payment in data.payments), Decimal("0")) != total:
            raise HTTPException(status_code=422, detail="Payment amounts must equal sale total")
        if data.due_at and not any(payment.method == "credit" for payment in data.payments):
            raise HTTPException(status_code=422, detail="Due date requires a credit payment")

        today = datetime.now(timezone(timedelta(hours=5, minutes=30))).date()
        batches = (await session.scalars(select(InventoryBatch).where(
            InventoryBatch.shop_id == shop_id,
            InventoryBatch.product_id.in_(product_ids),
            InventoryBatch.remaining_quantity > 0,
            or_(InventoryBatch.expiry_date.is_(None), InventoryBatch.expiry_date >= today),
        ).order_by(
            InventoryBatch.product_id,
            InventoryBatch.expiry_date.asc().nullslast(),
            InventoryBatch.received_at, InventoryBatch.id,
        ).with_for_update())).all()
        by_product: dict[UUID, list[InventoryBatch]] = defaultdict(list)
        for batch in batches:
            by_product[batch.product_id].append(batch)
        allocations: list[tuple[InventoryBatch, Decimal, Decimal]] = []
        for product_id in product_ids:
            line = lines[product_id]
            remaining = line.quantity
            price = line.unit_price if line.unit_price is not None else product_by_id[product_id].selling_price
            for batch in by_product[product_id]:
                take = min(remaining, batch.remaining_quantity)
                if take > 0:
                    allocations.append((batch, take, price))
                    remaining -= take
                if remaining == 0:
                    break
            if remaining > 0:
                raise HTTPException(status_code=409, detail=f"Insufficient unexpired stock for {product_by_id[product_id].name}")

        occurred_at = utc_or_now(data.occurred_at)
        sale = Sale(
            shop_id=shop_id, customer_id=data.customer_id,
            occurred_at=occurred_at, total_amount=total,
            discount_amount=data.discount_amount, status="completed",
            source="live",
        )
        session.add(sale)
        await session.flush()
        for batch, quantity, price in allocations:
            batch.remaining_quantity -= quantity
            session.add(SaleItem(
                shop_id=shop_id, sale_id=sale.id, product_id=batch.product_id,
                batch_id=batch.id, quantity=quantity, unit_price=price, unit_cost=batch.unit_cost,
            ))
            session.add(StockMovement(
                shop_id=shop_id, product_id=batch.product_id, batch_id=batch.id,
                quantity_change=-quantity, reason="sale",
                source_type="sale", source_id=sale.id,
            ))
        for payment in data.payments:
            session.add(Payment(
                shop_id=shop_id, sale_id=sale.id,
                method=payment.method, amount=payment.amount,
            ))
            if payment.method == "credit":
                session.add(CreditTransaction(
                    shop_id=shop_id, customer_id=data.customer_id,
                    sale_id=sale.id, kind="credit_sale",
                    amount_change=payment.amount,
                    due_at=utc_or_now(data.due_at) if data.due_at else None,
                    occurred_at=occurred_at,
                ))
        await session.flush()
        return await sale_detail(session, sale)

    return await run_once(session, shop_id, "sale_create", idempotency_key, data, action)


@router.get("")
async def list_sales(
    shop_id: UUID,
    start: datetime | None = None,
    end: datetime | None = None,
    customer_id: UUID | None = None,
    status: str | None = Query(default=None, pattern="^(completed|reversed)$"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _member: ShopMembership = Depends(get_shop_membership),
    session: AsyncSession = Depends(get_session),
):
    query = select(Sale).where(Sale.shop_id == shop_id)
    if start:
        query = query.where(Sale.occurred_at >= utc_or_now(start))
    if end:
        query = query.where(Sale.occurred_at < utc_or_now(end))
    if customer_id:
        query = query.where(Sale.customer_id == customer_id)
    if status:
        query = query.where(Sale.status == status)
    sales = (await session.scalars(query.order_by(Sale.occurred_at.desc(), Sale.id.desc()).limit(limit).offset(offset))).all()
    return json_value([{
        "id": sale.id, "customer_id": sale.customer_id,
        "occurred_at": sale.occurred_at, "total_amount": sale.total_amount,
        "discount_amount": sale.discount_amount, "status": sale.status,
        "source": sale.source,
    } for sale in sales])


@router.get("/{sale_id}")
async def get_sale(
    shop_id: UUID,
    sale_id: UUID,
    _member: ShopMembership = Depends(get_shop_membership),
    session: AsyncSession = Depends(get_session),
):
    return await sale_detail(session, await require_sale(session, shop_id, sale_id))


@router.post("/{sale_id}/reverse")
async def reverse_sale(
    shop_id: UUID,
    sale_id: UUID,
    idempotency_key: str = Header(alias="Idempotency-Key"),
    _member: ShopMembership = Depends(get_shop_membership),
    session: AsyncSession = Depends(get_session),
):
    async def action() -> dict:
        sale = await require_sale(session, shop_id, sale_id, lock=True)
        if sale.status != "completed":
            raise HTTPException(status_code=409, detail="Sale is already reversed")
        items = (await session.scalars(select(SaleItem).where(
            SaleItem.shop_id == shop_id, SaleItem.sale_id == sale_id
        ).order_by(SaleItem.batch_id))).all()
        batch_ids = sorted({item.batch_id for item in items if item.batch_id is not None}, key=str)
        batches = (await session.scalars(select(InventoryBatch).where(
            InventoryBatch.shop_id == shop_id, InventoryBatch.id.in_(batch_ids)
        ).order_by(InventoryBatch.id).with_for_update())).all()
        by_id = {batch.id: batch for batch in batches}
        for item in items:
            if item.batch_id is None:
                continue  # Historical imports never changed current stock.
            batch = by_id[item.batch_id]
            if batch.remaining_quantity + item.quantity > batch.original_quantity:
                raise HTTPException(status_code=409, detail="Cannot restore stock above batch capacity")
            batch.remaining_quantity += item.quantity
            session.add(StockMovement(
                shop_id=shop_id, product_id=item.product_id, batch_id=item.batch_id,
                quantity_change=item.quantity, reason="sale_reversal",
                source_type="sale", source_id=sale.id,
            ))
        credit = await session.scalar(select(func.coalesce(func.sum(Payment.amount), 0)).where(
            Payment.shop_id == shop_id, Payment.sale_id == sale_id, Payment.method == "credit"
        ))
        if credit:
            await session.scalar(select(Customer.id).where(
                Customer.shop_id == shop_id,
                Customer.id == sale.customer_id,
            ).with_for_update())
            balance = await session.scalar(select(func.coalesce(func.sum(CreditTransaction.amount_change), 0)).where(
                CreditTransaction.shop_id == shop_id,
                CreditTransaction.customer_id == sale.customer_id,
            ))
            if balance < credit:
                raise HTTPException(status_code=409, detail="Credit already repaid; resolve the customer ledger before reversing")
            session.add(CreditTransaction(
                shop_id=shop_id, customer_id=sale.customer_id,
                sale_id=sale.id, kind="sale_reversal", amount_change=-credit,
                occurred_at=datetime.now(timezone.utc),
            ))
        sale.status = "reversed"
        sale.reversed_at = datetime.now(timezone.utc)
        await session.flush()
        return await sale_detail(session, sale)

    return await run_once(session, shop_id, "sale_reverse", idempotency_key, {"sale_id": str(sale_id)}, action)


@router.get("/{sale_id}/invoice", response_class=HTMLResponse)
async def sale_invoice(
    shop_id: UUID,
    sale_id: UUID,
    _member: ShopMembership = Depends(get_shop_membership),
    session: AsyncSession = Depends(get_session),
):
    sale = await require_sale(session, shop_id, sale_id)
    detail = await sale_detail(session, sale)
    shop = await session.scalar(select(Shop).where(Shop.id == shop_id))
    rows = "".join(
        f"<tr><td>{escape(item['product_name'])}</td><td>{escape(item['quantity'])} {escape(item['unit'])}</td><td>₹{escape(item['unit_price'])}</td></tr>"
        for item in detail["items"]
    )
    label = "CANCELLED — REVERSED SALE" if sale.status == "reversed" else "Invoice"
    return HTMLResponse(
        "<!doctype html><html><head><meta charset='utf-8'><title>Invoice</title>"
        "<style>body{font:16px sans-serif;max-width:700px;margin:40px auto;color:#123}"
        "table{width:100%;border-collapse:collapse}td,th{padding:10px;border-bottom:1px solid #ddd;text-align:left}"
        "@media print{body{margin:10mm}}</style></head><body>"
        f"<h1>{escape(shop.name)}</h1><p>{escape(label)} · {sale.id}</p>"
        f"<p>{sale.occurred_at.date().isoformat()}</p><table><tr><th>Product</th><th>Quantity</th><th>Unit price</th></tr>{rows}</table>"
        f"<p>Discount: ₹{sale.discount_amount}</p><h2>Total: ₹{sale.total_amount}</h2>"
        "<p>Generated by DukaanMitra</p></body></html>"
    )
