from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_session, get_shop_membership
from app.modules.catalog.models import InventoryBatch, Product, StockMovement
from app.modules.catalog.router import require_product
from app.modules.operations.idempotency import json_value, run_once
from app.modules.operations.schemas import StockAdjustmentInput, StockReceiptInput
from app.modules.sales.models import Sale, SaleItem
from app.modules.shops.models import ShopMembership

router = APIRouter(prefix="/shops/{shop_id}/inventory", tags=["inventory"])


def batch_payload(batch: InventoryBatch) -> dict:
    return json_value({
        "id": batch.id, "product_id": batch.product_id,
        "original_quantity": batch.original_quantity,
        "remaining_quantity": batch.remaining_quantity,
        "unit_cost": batch.unit_cost, "expiry_date": batch.expiry_date,
        "received_at": batch.received_at,
    })


@router.get("")
async def inventory_summary(
    shop_id: UUID,
    _member: ShopMembership = Depends(get_shop_membership),
    session: AsyncSession = Depends(get_session),
):
    products = (await session.scalars(select(Product).where(Product.shop_id == shop_id).order_by(Product.name))).all()
    batches = (await session.scalars(select(InventoryBatch).where(InventoryBatch.shop_id == shop_id))).all()
    quantity = {product.id: Decimal("0") for product in products}
    value = {product.id: Decimal("0") for product in products}
    for batch in batches:
        quantity[batch.product_id] += batch.remaining_quantity
        value[batch.product_id] += batch.remaining_quantity * batch.unit_cost
    return json_value([{
        "product_id": product.id, "sku": product.sku, "name": product.name,
        "unit": product.unit, "quantity": quantity[product.id],
        "minimum_stock": product.minimum_stock, "inventory_value": value[product.id],
        "average_unit_cost": (value[product.id] / quantity[product.id]).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP,
        ) if quantity[product.id] > 0 else None,
        "low_stock": product.active and quantity[product.id] <= product.minimum_stock,
    } for product in products])


@router.get("/batches")
async def list_batches(
    shop_id: UUID,
    product_id: UUID | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    _member: ShopMembership = Depends(get_shop_membership),
    session: AsyncSession = Depends(get_session),
):
    query = select(InventoryBatch).where(InventoryBatch.shop_id == shop_id)
    if product_id:
        query = query.where(InventoryBatch.product_id == product_id)
    rows = (await session.scalars(query.order_by(InventoryBatch.received_at.desc(), InventoryBatch.id.desc()).limit(limit).offset(offset))).all()
    return [batch_payload(row) for row in rows]


@router.post("/batches", status_code=201)
async def receive_stock(
    shop_id: UUID,
    data: StockReceiptInput,
    idempotency_key: str = Header(alias="Idempotency-Key"),
    _member: ShopMembership = Depends(get_shop_membership),
    session: AsyncSession = Depends(get_session),
):
    async def action() -> dict:
        product = await require_product(session, shop_id, data.product_id)
        if not product.active:
            raise HTTPException(status_code=409, detail="Product is inactive")
        batch = InventoryBatch(
            shop_id=shop_id, product_id=data.product_id,
            original_quantity=data.quantity, remaining_quantity=data.quantity,
            unit_cost=data.unit_cost, expiry_date=data.expiry_date,
        )
        session.add(batch)
        await session.flush()
        session.add(StockMovement(
            shop_id=shop_id, product_id=data.product_id, batch_id=batch.id,
            quantity_change=data.quantity, reason="stock_receipt",
            source_type="manual_receipt", source_id=batch.id,
        ))
        return batch_payload(batch)
    return await run_once(session, shop_id, "stock_receipt", idempotency_key, data, action)


@router.post("/adjustments", status_code=201)
async def adjust_stock(
    shop_id: UUID,
    data: StockAdjustmentInput,
    idempotency_key: str = Header(alias="Idempotency-Key"),
    _member: ShopMembership = Depends(get_shop_membership),
    session: AsyncSession = Depends(get_session),
):
    async def action() -> dict:
        batch = await session.scalar(select(InventoryBatch).where(
            InventoryBatch.id == data.batch_id, InventoryBatch.shop_id == shop_id,
        ).with_for_update())
        if batch is None:
            raise HTTPException(status_code=404, detail="Inventory batch not found")
        if batch.remaining_quantity + data.quantity_change < 0:
            raise HTTPException(status_code=409, detail="Insufficient stock in batch")
        if data.quantity_change > 0:
            batch.original_quantity += data.quantity_change
        batch.remaining_quantity += data.quantity_change
        session.add(StockMovement(
            shop_id=shop_id, product_id=batch.product_id, batch_id=batch.id,
            quantity_change=data.quantity_change, reason=data.reason,
            source_type="adjustment", source_id=batch.id,
        ))
        return batch_payload(batch)
    return await run_once(session, shop_id, "stock_adjustment", idempotency_key, data, action)


@router.get("/movements")
async def list_movements(
    shop_id: UUID,
    product_id: UUID | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    _member: ShopMembership = Depends(get_shop_membership),
    session: AsyncSession = Depends(get_session),
):
    query = select(StockMovement).where(StockMovement.shop_id == shop_id)
    if product_id:
        query = query.where(StockMovement.product_id == product_id)
    rows = (await session.scalars(query.order_by(StockMovement.created_at.desc()).limit(limit).offset(offset))).all()
    return json_value([{
        "id": row.id, "product_id": row.product_id, "batch_id": row.batch_id,
        "quantity_change": row.quantity_change, "reason": row.reason,
        "source_type": row.source_type, "source_id": row.source_id,
        "created_at": row.created_at,
    } for row in rows])


@router.get("/alerts")
async def inventory_alerts(
    shop_id: UUID,
    days: int = Query(default=7, ge=1, le=90),
    slow_days: int = Query(default=30, ge=1, le=365),
    _member: ShopMembership = Depends(get_shop_membership),
    session: AsyncSession = Depends(get_session),
):
    stock = await inventory_summary(shop_id, _member, session)
    today = datetime.now(timezone(timedelta(hours=5, minutes=30))).date()
    expiring = (await session.execute(select(InventoryBatch, Product.name).join(
        Product, Product.id == InventoryBatch.product_id
    ).where(
        InventoryBatch.shop_id == shop_id,
        InventoryBatch.remaining_quantity > 0,
        InventoryBatch.expiry_date.between(today, today + timedelta(days=days)),
    ).order_by(InventoryBatch.expiry_date))).all()
    last_sale = (await session.execute(select(
        SaleItem.product_id, func.max(Sale.occurred_at)
    ).join(Sale, Sale.id == SaleItem.sale_id).where(
        SaleItem.shop_id == shop_id, Sale.status == "completed"
    ).group_by(SaleItem.product_id))).all()
    last_sale_by_product = {product_id: occurred.date() for product_id, occurred in last_sale}
    return {
        "low_stock": [row for row in stock if row["low_stock"]],
        "expiring": [{**batch_payload(batch), "product_name": name} for batch, name in expiring],
        "slow_moving": [row for row in stock if Decimal(row["quantity"]) > 0 and
                        (row["product_id"] not in last_sale_by_product or
                         last_sale_by_product[row["product_id"]] < today - timedelta(days=slow_days))],
    }
