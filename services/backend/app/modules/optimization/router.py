from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_session, get_shop_membership, get_user_id
from app.modules.optimization.models import PurchasePlan
from app.modules.optimization.schemas import PlanDecision, PlanInput
from app.modules.optimization.service import create_plan, decide_plan, latest_plan, plan_payload
from app.modules.shops.models import ShopMembership

router = APIRouter(prefix="/shops/{shop_id}/purchase-plans", tags=["purchase-plans"])


@router.post("/generate", status_code=201)
async def generate(shop_id: UUID, data: PlanInput,
                   _member: ShopMembership = Depends(get_shop_membership),
                   user_id: str = Depends(get_user_id),
                   session: AsyncSession = Depends(get_session)):
    return await create_plan(session, shop_id, user_id, data)


@router.get("/latest")
async def latest(shop_id: UUID, _member: ShopMembership = Depends(get_shop_membership),
                 session: AsyncSession = Depends(get_session)):
    return await latest_plan(session, shop_id)


@router.get("/{plan_id}")
async def get_plan(shop_id: UUID, plan_id: UUID,
                   _member: ShopMembership = Depends(get_shop_membership),
                   session: AsyncSession = Depends(get_session)):
    row = await session.scalar(select(PurchasePlan).where(PurchasePlan.shop_id == shop_id,
                                                         PurchasePlan.id == plan_id))
    if row is None:
        raise HTTPException(status_code=404, detail="Plan not found")
    return plan_payload(row)


@router.post("/{plan_id}/decision")
async def decide(shop_id: UUID, plan_id: UUID, data: PlanDecision,
                 _member: ShopMembership = Depends(get_shop_membership),
                 session: AsyncSession = Depends(get_session)):
    return await decide_plan(session, shop_id, plan_id, data)
