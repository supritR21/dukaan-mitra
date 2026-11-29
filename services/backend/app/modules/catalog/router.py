from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import String, cast, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_session, get_shop_membership
from app.modules.catalog.aliases import normalize_name
from app.modules.catalog.models import Category, InventoryBatch, Product
from app.modules.operations.idempotency import json_value
from app.modules.operations.schemas import CategoryInput, ProductInput, ProductUpdate
from app.modules.shops.models import ShopMembership

router = APIRouter(prefix="/shops/{shop_id}", tags=["catalog"])


def product_payload(product: Product, quantity=Decimal("0"), expiry_date=None) -> dict:
    return json_value({
        "id": product.id, "sku": product.sku, "name": product.name, "aliases": product.aliases,
        "category_id": product.category_id, "unit": product.unit,
        "purchase_price": product.purchase_price, "selling_price": product.selling_price,
        "minimum_stock": product.minimum_stock, "active": product.active,
        "quantity": quantity, "expiry_date": expiry_date,
    })


async def require_category(session: AsyncSession, shop_id: UUID, category_id: UUID | None) -> None:
    if category_id is not None and not await session.scalar(
        select(Category.id).where(Category.id == category_id, Category.shop_id == shop_id)
    ):
        raise HTTPException(status_code=404, detail="Category not found")


async def require_product(session: AsyncSession, shop_id: UUID, product_id: UUID) -> Product:
    product = await session.scalar(
        select(Product).where(Product.id == product_id, Product.shop_id == shop_id)
    )
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    return product


async def validate_product_names(session: AsyncSession, shop_id: UUID, name: str,
                                 aliases: list[str], exclude_id: UUID | None = None) -> None:
    proposed = [normalize_name(value) for value in [name, *aliases]]
    if any(not value for value in proposed) or len(proposed) != len(set(proposed)):
        raise HTTPException(status_code=422, detail="Product name and aliases must be distinct")
    products = (await session.scalars(select(Product).where(Product.shop_id == shop_id))).all()
    for product in products:
        if product.id == exclude_id:
            continue
        existing = {normalize_name(value) for value in [product.name, *(product.aliases or [])]}
        if existing.intersection(proposed):
            raise HTTPException(status_code=409, detail=f"Name or alias already belongs to {product.name}")


async def product_with_stock(session: AsyncSession, product: Product) -> dict:
    batches = (await session.scalars(select(InventoryBatch).where(
        InventoryBatch.shop_id == product.shop_id,
        InventoryBatch.product_id == product.id,
    ))).all()
    quantity = sum((batch.remaining_quantity for batch in batches), Decimal("0"))
    expiry = min((batch.expiry_date for batch in batches if batch.expiry_date and batch.remaining_quantity > 0), default=None)
    return product_payload(product, quantity, expiry)


@router.get("/categories")
async def list_categories(
    shop_id: UUID,
    _member: ShopMembership = Depends(get_shop_membership),
    session: AsyncSession = Depends(get_session),
):
    rows = (await session.scalars(select(Category).where(Category.shop_id == shop_id).order_by(Category.name))).all()
    return [{"id": str(row.id), "name": row.name} for row in rows]


@router.post("/categories", status_code=201)
async def create_category(
    shop_id: UUID,
    data: CategoryInput,
    _member: ShopMembership = Depends(get_shop_membership),
    session: AsyncSession = Depends(get_session),
):
    category = Category(shop_id=shop_id, name=data.name.strip())
    session.add(category)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Category already exists") from exc
    return {"id": str(category.id), "name": category.name}


@router.patch("/categories/{category_id}")
async def rename_category(
    shop_id: UUID,
    category_id: UUID,
    data: CategoryInput,
    _member: ShopMembership = Depends(get_shop_membership),
    session: AsyncSession = Depends(get_session),
):
    category = await session.scalar(select(Category).where(Category.id == category_id, Category.shop_id == shop_id))
    if category is None:
        raise HTTPException(status_code=404, detail="Category not found")
    category.name = data.name.strip()
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Category already exists") from exc
    return {"id": str(category.id), "name": category.name}


@router.get("/products")
async def list_products(
    shop_id: UUID,
    q: str | None = Query(default=None, max_length=100),
    category_id: UUID | None = None,
    active: bool | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    _member: ShopMembership = Depends(get_shop_membership),
    session: AsyncSession = Depends(get_session),
):
    query = select(Product).where(Product.shop_id == shop_id)
    if q:
        query = query.where(Product.name.ilike(f"%{q}%") | Product.sku.ilike(f"%{q}%") |
                            cast(Product.aliases, String).ilike(f"%{q}%"))
    if category_id:
        query = query.where(Product.category_id == category_id)
    if active is not None:
        query = query.where(Product.active == active)
    products = (await session.scalars(query.order_by(Product.name, Product.id).limit(limit).offset(offset))).all()
    if not products:
        return []
    ids = [product.id for product in products]
    batches = (await session.scalars(select(InventoryBatch).where(
        InventoryBatch.shop_id == shop_id, InventoryBatch.product_id.in_(ids)
    ))).all()
    quantities = {product.id: Decimal("0") for product in products}
    expiries: dict[UUID, list] = {product.id: [] for product in products}
    for batch in batches:
        quantities[batch.product_id] += batch.remaining_quantity
        if batch.expiry_date and batch.remaining_quantity > 0:
            expiries[batch.product_id].append(batch.expiry_date)
    return [product_payload(product, quantities[product.id], min(expiries[product.id], default=None)) for product in products]


@router.post("/products", status_code=201)
async def create_product(
    shop_id: UUID,
    data: ProductInput,
    _member: ShopMembership = Depends(get_shop_membership),
    session: AsyncSession = Depends(get_session),
):
    await require_category(session, shop_id, data.category_id)
    await validate_product_names(session, shop_id, data.name, data.aliases)
    product = Product(shop_id=shop_id, **data.model_dump())
    session.add(product)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Product SKU already exists") from exc
    return await product_with_stock(session, product)


@router.get("/products/{product_id}")
async def get_product(
    shop_id: UUID,
    product_id: UUID,
    _member: ShopMembership = Depends(get_shop_membership),
    session: AsyncSession = Depends(get_session),
):
    return await product_with_stock(session, await require_product(session, shop_id, product_id))


@router.patch("/products/{product_id}")
async def update_product(
    shop_id: UUID,
    product_id: UUID,
    data: ProductUpdate,
    _member: ShopMembership = Depends(get_shop_membership),
    session: AsyncSession = Depends(get_session),
):
    product = await require_product(session, shop_id, product_id)
    values = data.model_dump(exclude_unset=True)
    if "category_id" in values:
        await require_category(session, shop_id, values["category_id"])
    await validate_product_names(session, shop_id, values.get("name") or product.name,
                                 values.get("aliases") if values.get("aliases") is not None else product.aliases,
                                 product.id)
    for key, value in values.items():
        if value is None and key != "category_id":
            raise HTTPException(status_code=422, detail=f"{key} cannot be null")
        setattr(product, key, value.strip() if isinstance(value, str) else value)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Product SKU already exists") from exc
    return await product_with_stock(session, product)
