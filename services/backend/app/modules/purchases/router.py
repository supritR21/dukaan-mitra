from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_session, get_shop_membership
from app.modules.catalog.models import InventoryBatch, Product, StockMovement
from app.modules.operations.idempotency import json_value, run_once
from app.modules.operations.schemas import PurchaseInput, SupplierPaymentInput
from app.modules.parties.router import require_supplier
from app.modules.purchases.models import Purchase, PurchaseItem, SupplierPayment
from app.modules.sales.router import money
from app.modules.shops.models import ShopMembership

router = APIRouter(prefix="/shops/{shop_id}/purchases", tags=["purchases"])


async def require_purchase(session: AsyncSession, shop_id: UUID, purchase_id: UUID, *, lock=False) -> Purchase:
    query = select(Purchase).where(Purchase.id == purchase_id, Purchase.shop_id == shop_id)
    row = await session.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise HTTPException(status_code=404, detail="Purchase not found")
    return row


async def purchase_detail(session: AsyncSession, purchase: Purchase) -> dict:
    items = (await session.execute(select(PurchaseItem, Product.name, Product.unit).join(
        Product, Product.id == PurchaseItem.product_id
    ).where(PurchaseItem.shop_id == purchase.shop_id, PurchaseItem.purchase_id == purchase.id))).all()
    payments = (await session.scalars(select(SupplierPayment).where(
        SupplierPayment.shop_id == purchase.shop_id,
        SupplierPayment.purchase_id == purchase.id,
    ).order_by(SupplierPayment.occurred_at))).all()
    paid = sum((payment.amount for payment in payments), Decimal("0"))
    return json_value({
        "id": purchase.id, "supplier_id": purchase.supplier_id,
        "status": purchase.status, "total_amount": purchase.total_amount,
        "paid_amount": paid, "outstanding": purchase.total_amount - paid,
        "created_at": purchase.created_at, "received_at": purchase.received_at,
        "items": [{
            "id": item.id, "product_id": item.product_id, "product_name": name,
            "unit": unit, "quantity": item.quantity, "unit_cost": item.unit_cost,
            "expiry_date": item.expiry_date,
        } for item, name, unit in items],
        "payments": [{
            "id": payment.id, "amount": payment.amount,
            "method": payment.method, "occurred_at": payment.occurred_at,
        } for payment in payments],
    })


@router.post("", status_code=201)
async def create_purchase(
    shop_id: UUID,
    data: PurchaseInput,
    idempotency_key: str = Header(alias="Idempotency-Key"),
    _member: ShopMembership = Depends(get_shop_membership),
    session: AsyncSession = Depends(get_session),
):
    async def action() -> dict:
        await require_supplier(session, shop_id, data.supplier_id)
        product_ids = [item.product_id for item in data.items]
        found = set((await session.scalars(select(Product.id).where(
            Product.shop_id == shop_id, Product.id.in_(product_ids), Product.active.is_(True),
        ))).all())
        if len(found) != len(product_ids):
            raise HTTPException(status_code=404, detail="Product not found or inactive")
        total = sum((money(item.quantity * item.unit_cost) for item in data.items), Decimal("0"))
        purchase = Purchase(
            shop_id=shop_id, supplier_id=data.supplier_id,
            total_amount=total, status="ordered",
        )
        session.add(purchase)
        await session.flush()
        for item in data.items:
            session.add(PurchaseItem(
                shop_id=shop_id, purchase_id=purchase.id,
                product_id=item.product_id, quantity=item.quantity,
                unit_cost=item.unit_cost, expiry_date=item.expiry_date,
            ))
        await session.flush()
        return await purchase_detail(session, purchase)
    return await run_once(session, shop_id, "purchase_create", idempotency_key, data, action)


@router.get("")
async def list_purchases(
    shop_id: UUID,
    supplier_id: UUID | None = None,
    status: str | None = Query(default=None, pattern="^(ordered|received|cancelled)$"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _member: ShopMembership = Depends(get_shop_membership),
    session: AsyncSession = Depends(get_session),
):
    query = select(Purchase).where(Purchase.shop_id == shop_id)
    if supplier_id:
        query = query.where(Purchase.supplier_id == supplier_id)
    if status:
        query = query.where(Purchase.status == status)
    rows = (await session.scalars(query.order_by(Purchase.created_at.desc(), Purchase.id.desc()).limit(limit).offset(offset))).all()
    return json_value([{
        "id": row.id, "supplier_id": row.supplier_id,
        "total_amount": row.total_amount, "status": row.status,
        "created_at": row.created_at, "received_at": row.received_at,
    } for row in rows])


@router.get("/{purchase_id}")
async def get_purchase(
    shop_id: UUID,
    purchase_id: UUID,
    _member: ShopMembership = Depends(get_shop_membership),
    session: AsyncSession = Depends(get_session),
):
    return await purchase_detail(session, await require_purchase(session, shop_id, purchase_id))


@router.post("/{purchase_id}/receive")
async def receive_purchase(
    shop_id: UUID,
    purchase_id: UUID,
    idempotency_key: str = Header(alias="Idempotency-Key"),
    _member: ShopMembership = Depends(get_shop_membership),
    session: AsyncSession = Depends(get_session),
):
    async def action() -> dict:
        purchase = await require_purchase(session, shop_id, purchase_id, lock=True)
        if purchase.status != "ordered":
            raise HTTPException(status_code=409, detail="Only ordered purchases can be received")
        items = (await session.scalars(select(PurchaseItem).where(
            PurchaseItem.shop_id == shop_id, PurchaseItem.purchase_id == purchase_id,
        ))).all()
        for item in items:
            batch = InventoryBatch(
                shop_id=shop_id, product_id=item.product_id,
                original_quantity=item.quantity, remaining_quantity=item.quantity,
                unit_cost=item.unit_cost, expiry_date=item.expiry_date,
            )
            session.add(batch)
            await session.flush()
            session.add(StockMovement(
                shop_id=shop_id, product_id=item.product_id, batch_id=batch.id,
                quantity_change=item.quantity, reason="purchase_receipt",
                source_type="purchase", source_id=purchase.id,
            ))
        purchase.status = "received"
        purchase.received_at = datetime.now(timezone.utc)
        await session.flush()
        return await purchase_detail(session, purchase)
    return await run_once(session, shop_id, "purchase_receive", idempotency_key, {"purchase_id": str(purchase_id)}, action)


@router.post("/{purchase_id}/payments", status_code=201)
async def pay_supplier(
    shop_id: UUID,
    purchase_id: UUID,
    data: SupplierPaymentInput,
    idempotency_key: str = Header(alias="Idempotency-Key"),
    _member: ShopMembership = Depends(get_shop_membership),
    session: AsyncSession = Depends(get_session),
):
    async def action() -> dict:
        purchase = await require_purchase(session, shop_id, purchase_id, lock=True)
        if purchase.status == "cancelled":
            raise HTTPException(status_code=409, detail="Cancelled purchase cannot be paid")
        paid = await session.scalar(select(func.coalesce(func.sum(SupplierPayment.amount), 0)).where(
            SupplierPayment.shop_id == shop_id, SupplierPayment.purchase_id == purchase_id,
        ))
        if paid + data.amount > purchase.total_amount:
            raise HTTPException(status_code=409, detail="Payment exceeds outstanding purchase amount")
        payment = SupplierPayment(
            shop_id=shop_id, purchase_id=purchase_id,
            amount=data.amount, method=data.method,
        )
        session.add(payment)
        await session.flush()
        return await purchase_detail(session, purchase)
    return await run_once(session, shop_id, "purchase_payment", idempotency_key, {"purchase_id": str(purchase_id), **data.model_dump(mode="json")}, action)


@router.post("/{purchase_id}/cancel")
async def cancel_purchase(
    shop_id: UUID,
    purchase_id: UUID,
    idempotency_key: str = Header(alias="Idempotency-Key"),
    _member: ShopMembership = Depends(get_shop_membership),
    session: AsyncSession = Depends(get_session),
):
    async def action() -> dict:
        purchase = await require_purchase(session, shop_id, purchase_id, lock=True)
        if purchase.status != "ordered":
            raise HTTPException(status_code=409, detail="Only unpaid orders can be cancelled")
        paid = await session.scalar(select(func.coalesce(func.sum(SupplierPayment.amount), 0)).where(
            SupplierPayment.shop_id == shop_id, SupplierPayment.purchase_id == purchase_id,
        ))
        if paid > 0:
            raise HTTPException(status_code=409, detail="Refund supplier payments before cancelling")
        purchase.status = "cancelled"
        await session.flush()
        return await purchase_detail(session, purchase)
    return await run_once(session, shop_id, "purchase_cancel", idempotency_key, {"purchase_id": str(purchase_id)}, action)


@router.get("/balances/suppliers")
async def supplier_balances(
    shop_id: UUID,
    _member: ShopMembership = Depends(get_shop_membership),
    session: AsyncSession = Depends(get_session),
):
    purchases = (await session.scalars(select(Purchase).where(
        Purchase.shop_id == shop_id, Purchase.status != "cancelled",
    ))).all()
    payments = (await session.execute(select(
        SupplierPayment.purchase_id, func.sum(SupplierPayment.amount)
    ).where(SupplierPayment.shop_id == shop_id).group_by(SupplierPayment.purchase_id))).all()
    paid = dict(payments)
    balances: dict[str, Decimal] = {}
    for purchase in purchases:
        key = str(purchase.supplier_id)
        balances[key] = balances.get(key, Decimal("0")) + purchase.total_amount - paid.get(purchase.id, Decimal("0"))
    return json_value([{"supplier_id": key, "outstanding": value} for key, value in balances.items()])
