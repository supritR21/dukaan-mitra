from collections import defaultdict
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.catalog.models import Category, InventoryBatch, Product, StockMovement
from app.modules.shops.models import Shop, ShopMembership, ShopSettings
from app.modules.shops.repository import find_auth_user_id, get_membership
from app.modules.shops.schemas import ShopCreate


async def create_shop(session: AsyncSession, user_id: str, data: ShopCreate) -> UUID:
    async with session.begin():
        return await create_shop_records(session, user_id, data)


async def create_shop_records(
    session: AsyncSession, user_id: str, data: ShopCreate, *, is_demo: bool = False
) -> UUID:
    shop_id = uuid4()
    category_names = {name.strip().casefold(): name.strip() for name in data.categories if name.strip()}
    category_names.update(
        (product.category.strip().casefold(), product.category.strip())
        for product in data.initial_products
        if product.category and product.category.strip()
    )
    category_ids = {key: uuid4() for key in category_names}
    session.add(
        Shop(
            id=shop_id,
            name=data.name,
            category=data.category,
            owner_name=data.owner_name,
            location=data.location,
            currency=data.currency,
            is_demo=is_demo,
        )
    )
    await session.flush()
    session.add(ShopMembership(shop_id=shop_id, user_id=user_id, role="owner"))
    session.add(
        ShopSettings(
            shop_id=shop_id,
            preferred_language=data.preferred_language,
            opening_hours=data.opening_hours,
            demo_purchase_budget=Decimal("10000.00") if is_demo else None,
        )
    )
    for key, name in category_names.items():
        session.add(Category(id=category_ids[key], shop_id=shop_id, name=name))
    await session.flush()
    opening_products = []
    for initial in data.initial_products:
        product_id = uuid4()
        session.add(
            Product(
                id=product_id,
                shop_id=shop_id,
                category_id=category_ids.get(initial.category.casefold())
                if initial.category
                else None,
                sku=initial.sku,
                name=initial.name,
                unit=initial.unit,
                purchase_price=initial.purchase_price,
                selling_price=initial.selling_price,
                minimum_stock=initial.minimum_stock,
            )
        )
        opening_products.append((initial, product_id))
    await session.flush()
    opening_batches = []
    for initial, product_id in opening_products:
        if initial.quantity > 0:
            batch_id = uuid4()
            session.add(
                InventoryBatch(
                    id=batch_id,
                    shop_id=shop_id,
                    product_id=product_id,
                    original_quantity=initial.quantity,
                    remaining_quantity=initial.quantity,
                    unit_cost=initial.purchase_price,
                    expiry_date=initial.expiry_date,
                )
            )
            opening_batches.append((initial, product_id, batch_id))
    await session.flush()
    for initial, product_id, batch_id in opening_batches:
        session.add(
            StockMovement(
                shop_id=shop_id,
                product_id=product_id,
                batch_id=batch_id,
                quantity_change=initial.quantity,
                reason="opening_stock",
            )
        )
    return shop_id


async def add_employee(session: AsyncSession, shop_id: UUID, email: str) -> ShopMembership:
    user_id = await find_auth_user_id(session, email)
    if user_id is None:
        raise ValueError("No registered user has that email")
    if await get_membership(session, shop_id, user_id):
        raise ValueError("User is already a member of this shop")
    membership = ShopMembership(shop_id=shop_id, user_id=user_id, role="employee")
    session.add(membership)
    await session.commit()
    return membership


def product_quantities(batches: list[InventoryBatch]) -> dict[UUID, Decimal]:
    quantities: dict[UUID, Decimal] = defaultdict(lambda: Decimal("0"))
    for batch in batches:
        quantities[batch.product_id] += batch.remaining_quantity
    return quantities
