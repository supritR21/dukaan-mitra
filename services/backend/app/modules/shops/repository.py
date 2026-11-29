from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.catalog.models import InventoryBatch, Product
from app.modules.shops.models import Shop, ShopMembership, ShopSettings


async def get_membership(
    session: AsyncSession, shop_id: UUID, user_id: str
) -> ShopMembership | None:
    return await session.scalar(
        select(ShopMembership).where(
            ShopMembership.shop_id == shop_id, ShopMembership.user_id == user_id
        )
    )


async def list_user_shops(session: AsyncSession, user_id: str):
    result = await session.execute(
        select(Shop, ShopMembership, ShopSettings)
        .join(ShopMembership, ShopMembership.shop_id == Shop.id)
        .join(ShopSettings, ShopSettings.shop_id == Shop.id)
        .where(ShopMembership.user_id == user_id)
        .order_by(Shop.created_at)
    )
    return result.all()


async def get_shop_row(session: AsyncSession, shop_id: UUID):
    result = await session.execute(
        select(Shop, ShopSettings)
        .join(ShopSettings, ShopSettings.shop_id == Shop.id)
        .where(Shop.id == shop_id)
    )
    return result.one_or_none()


async def find_auth_user_id(session: AsyncSession, email: str) -> str | None:
    result = await session.execute(
        text('SELECT id FROM "user" WHERE lower(email) = lower(:email)'),
        {"email": email},
    )
    return result.scalar_one_or_none()


async def list_shop_members(session: AsyncSession, shop_id: UUID):
    result = await session.scalars(
        select(ShopMembership)
        .where(ShopMembership.shop_id == shop_id)
        .order_by(ShopMembership.created_at)
    )
    return result.all()


async def list_shop_products(session: AsyncSession, shop_id: UUID):
    products = (
        await session.scalars(select(Product).where(Product.shop_id == shop_id).order_by(Product.name))
    ).all()
    batches = (
        await session.scalars(select(InventoryBatch).where(InventoryBatch.shop_id == shop_id))
    ).all()
    return products, batches
