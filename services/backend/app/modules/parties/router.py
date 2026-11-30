from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import String, cast, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_session, get_shop_membership
from app.modules.catalog.router import require_product
from app.modules.entities.resolver import assert_unique_name
from app.modules.operations.idempotency import json_value
from app.modules.operations.schemas import CustomerInput, SupplierInput, SupplierQuoteInput
from app.modules.parties.models import Customer, Supplier, SupplierProduct
from app.modules.shops.models import ShopMembership

router = APIRouter(prefix="/shops/{shop_id}", tags=["parties"])


async def require_supplier(session: AsyncSession, shop_id: UUID, supplier_id: UUID) -> Supplier:
    supplier = await session.scalar(select(Supplier).where(Supplier.id == supplier_id, Supplier.shop_id == shop_id))
    if supplier is None:
        raise HTTPException(status_code=404, detail="Supplier not found")
    return supplier


async def require_customer(session: AsyncSession, shop_id: UUID, customer_id: UUID) -> Customer:
    customer = await session.scalar(select(Customer).where(Customer.id == customer_id, Customer.shop_id == shop_id))
    if customer is None:
        raise HTTPException(status_code=404, detail="Customer not found")
    return customer


def supplier_payload(row: Supplier) -> dict:
    return json_value({"id": row.id, "name": row.name, "phone": row.phone})


def customer_payload(row: Customer) -> dict:
    return json_value({"id": row.id, "name": row.name, "phone": row.phone, "aliases": row.aliases})


async def save_customer(session: AsyncSession, shop_id: UUID, data: CustomerInput,
                        customer: Customer | None = None) -> dict:
    try:
        await assert_unique_name(session, Customer, shop_id, data.name, data.aliases,
                                 customer.id if customer else None)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if customer is None:
        customer = Customer(shop_id=shop_id)
        session.add(customer)
    customer.name = data.name.strip()
    customer.phone = data.phone
    customer.aliases = data.aliases
    try:
        await session.flush()
        if not session.info.get("defer_commit"):
            await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Customer already exists") from exc
    return customer_payload(customer)


def quote_payload(row: SupplierProduct) -> dict:
    return json_value({
        "id": row.id, "supplier_id": row.supplier_id, "product_id": row.product_id,
        "quoted_price": row.quoted_price, "minimum_order_quantity": row.minimum_order_quantity,
        "pack_size": row.pack_size, "lead_time_days": row.lead_time_days,
        "quoted_at": row.quoted_at,
    })


@router.get("/suppliers")
async def list_suppliers(
    shop_id: UUID,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    _member: ShopMembership = Depends(get_shop_membership),
    session: AsyncSession = Depends(get_session),
):
    rows = (await session.scalars(select(Supplier).where(Supplier.shop_id == shop_id).order_by(Supplier.name, Supplier.id).limit(limit).offset(offset))).all()
    return [supplier_payload(row) for row in rows]


@router.post("/suppliers", status_code=201)
async def create_supplier(
    shop_id: UUID,
    data: SupplierInput,
    _member: ShopMembership = Depends(get_shop_membership),
    session: AsyncSession = Depends(get_session),
):
    supplier = Supplier(shop_id=shop_id, name=data.name.strip(), phone=data.phone)
    session.add(supplier)
    await session.commit()
    return supplier_payload(supplier)


@router.patch("/suppliers/{supplier_id}")
async def update_supplier(
    shop_id: UUID,
    supplier_id: UUID,
    data: SupplierInput,
    _member: ShopMembership = Depends(get_shop_membership),
    session: AsyncSession = Depends(get_session),
):
    supplier = await require_supplier(session, shop_id, supplier_id)
    supplier.name, supplier.phone = data.name.strip(), data.phone
    await session.commit()
    return supplier_payload(supplier)


@router.get("/suppliers/{supplier_id}/quotes")
async def list_supplier_quotes(
    shop_id: UUID,
    supplier_id: UUID,
    _member: ShopMembership = Depends(get_shop_membership),
    session: AsyncSession = Depends(get_session),
):
    await require_supplier(session, shop_id, supplier_id)
    rows = (await session.scalars(select(SupplierProduct).where(
        SupplierProduct.shop_id == shop_id, SupplierProduct.supplier_id == supplier_id,
    ).order_by(SupplierProduct.quoted_price))).all()
    return [quote_payload(row) for row in rows]


@router.put("/suppliers/{supplier_id}/quotes/{product_id}")
async def upsert_quote(
    shop_id: UUID,
    supplier_id: UUID,
    product_id: UUID,
    data: SupplierQuoteInput,
    _member: ShopMembership = Depends(get_shop_membership),
    session: AsyncSession = Depends(get_session),
):
    if data.product_id != product_id:
        raise HTTPException(status_code=422, detail="Product ID does not match URL")
    await require_supplier(session, shop_id, supplier_id)
    await require_product(session, shop_id, product_id)
    row = await session.scalar(select(SupplierProduct).where(
        SupplierProduct.shop_id == shop_id,
        SupplierProduct.supplier_id == supplier_id,
        SupplierProduct.product_id == product_id,
    ))
    if row is None:
        row = SupplierProduct(shop_id=shop_id, supplier_id=supplier_id, product_id=product_id)
        session.add(row)
    row.quoted_price = data.quoted_price
    row.minimum_order_quantity = data.minimum_order_quantity
    row.pack_size = data.pack_size
    row.lead_time_days = data.lead_time_days
    from datetime import datetime, timezone
    row.quoted_at = datetime.now(timezone.utc)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Supplier quote already exists") from exc
    return quote_payload(row)


@router.get("/supplier-prices")
async def compare_supplier_prices(
    shop_id: UUID,
    product_id: UUID,
    _member: ShopMembership = Depends(get_shop_membership),
    session: AsyncSession = Depends(get_session),
):
    await require_product(session, shop_id, product_id)
    rows = (await session.execute(select(SupplierProduct, Supplier.name).join(
        Supplier, Supplier.id == SupplierProduct.supplier_id
    ).where(SupplierProduct.shop_id == shop_id, SupplierProduct.product_id == product_id)
    .order_by(SupplierProduct.quoted_price))).all()
    return [{**quote_payload(quote), "supplier_name": name} for quote, name in rows]


@router.get("/customers")
async def list_customers(
    shop_id: UUID,
    q: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    _member: ShopMembership = Depends(get_shop_membership),
    session: AsyncSession = Depends(get_session),
):
    query = select(Customer).where(Customer.shop_id == shop_id)
    if q:
        query = query.where(Customer.name.ilike(f"%{q}%") | cast(Customer.aliases, String).ilike(f"%{q}%"))
    rows = (await session.scalars(query.order_by(Customer.name, Customer.id).limit(limit).offset(offset))).all()
    return [customer_payload(row) for row in rows]


@router.post("/customers", status_code=201)
async def create_customer(
    shop_id: UUID,
    data: CustomerInput,
    _member: ShopMembership = Depends(get_shop_membership),
    session: AsyncSession = Depends(get_session),
):
    return await save_customer(session, shop_id, data)


@router.patch("/customers/{customer_id}")
async def update_customer(
    shop_id: UUID,
    customer_id: UUID,
    data: CustomerInput,
    _member: ShopMembership = Depends(get_shop_membership),
    session: AsyncSession = Depends(get_session),
):
    customer = await require_customer(session, shop_id, customer_id)
    if "aliases" not in data.model_fields_set:
        data = data.model_copy(update={"aliases": list(customer.aliases or [])})
    return await save_customer(session, shop_id, data, customer)
