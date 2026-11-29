from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_session, get_shop_membership, get_user_id
from app.modules.demo.seed import create_or_get_demo_shop
from app.modules.shops.models import ShopMembership
from app.modules.shops.repository import get_shop_row, list_shop_members, list_user_shops
from app.modules.shops.schemas import AssistantPreferencesUpdate, MemberAdd, MemberRead, ShopCreate, ShopRead
from app.modules.shops.service import add_employee, create_shop

router = APIRouter(prefix="/shops", tags=["shops"])


def to_shop_read(shop, settings, role: str) -> ShopRead:
    return ShopRead(
        id=shop.id,
        name=shop.name,
        category=shop.category,
        owner_name=shop.owner_name,
        location=shop.location,
        currency=shop.currency,
        preferred_language=settings.preferred_language,
        confirmation_mode=settings.confirmation_mode,
        quick_action_limit=settings.quick_action_limit,
        role=role,
        is_demo=shop.is_demo,
        demo_purchase_budget=settings.demo_purchase_budget,
    )


@router.post("", response_model=ShopRead, status_code=201)
async def create_shop_endpoint(
    data: ShopCreate,
    user_id: str = Depends(get_user_id),
    session: AsyncSession = Depends(get_session),
):
    try:
        shop_id = await create_shop(session, user_id, data)
    except IntegrityError as exc:
        sqlstate = getattr(exc.orig, "sqlstate", None) or getattr(
            exc.orig.__cause__, "sqlstate", None
        )
        if sqlstate == "23505":
            raise HTTPException(status_code=409, detail="Duplicate category or product SKU") from exc
        raise
    shop, settings = await get_shop_row(session, shop_id)
    return to_shop_read(shop, settings, "owner")


@router.get("", response_model=list[ShopRead])
async def list_shops_endpoint(
    user_id: str = Depends(get_user_id),
    session: AsyncSession = Depends(get_session),
):
    rows = await list_user_shops(session, user_id)
    return [to_shop_read(shop, settings, membership.role) for shop, membership, settings in rows]


@router.post("/demo", response_model=ShopRead, status_code=201)
async def create_demo_shop_endpoint(
    user_id: str = Depends(get_user_id),
    session: AsyncSession = Depends(get_session),
):
    shop_id = await create_or_get_demo_shop(session, user_id)
    shop, settings = await get_shop_row(session, shop_id)
    return to_shop_read(shop, settings, "owner")


@router.get("/{shop_id}", response_model=ShopRead)
async def get_shop_endpoint(
    shop_id: UUID,
    membership: ShopMembership = Depends(get_shop_membership),
    session: AsyncSession = Depends(get_session),
):
    shop, settings = await get_shop_row(session, shop_id)
    return to_shop_read(shop, settings, membership.role)


@router.patch("/{shop_id}/assistant-preferences", response_model=ShopRead)
async def update_assistant_preferences(
    shop_id: UUID, data: AssistantPreferencesUpdate,
    membership: ShopMembership = Depends(get_shop_membership),
    session: AsyncSession = Depends(get_session),
):
    if membership.role != "owner":
        raise HTTPException(status_code=403, detail="Only owners can change assistant preferences")
    shop, settings = await get_shop_row(session, shop_id)
    settings.confirmation_mode = data.confirmation_mode
    settings.quick_action_limit = data.quick_action_limit
    await session.commit()
    return to_shop_read(shop, settings, membership.role)


@router.get("/{shop_id}/members", response_model=list[MemberRead])
async def list_members_endpoint(
    shop_id: UUID,
    _membership: ShopMembership = Depends(get_shop_membership),
    session: AsyncSession = Depends(get_session),
):
    members = await list_shop_members(session, shop_id)
    return [MemberRead(id=member.id, user_id=member.user_id, role=member.role) for member in members]


@router.post("/{shop_id}/members", response_model=MemberRead, status_code=201)
async def add_member_endpoint(
    shop_id: UUID,
    data: MemberAdd,
    membership: ShopMembership = Depends(get_shop_membership),
    session: AsyncSession = Depends(get_session),
):
    if membership.role != "owner":
        raise HTTPException(status_code=403, detail="Only owners can add employees")
    try:
        employee = await add_employee(session, shop_id, data.email)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except IntegrityError as exc:
        raise HTTPException(status_code=409, detail="User is already a member") from exc
    return MemberRead(id=employee.id, user_id=employee.user_id, role=employee.role)
