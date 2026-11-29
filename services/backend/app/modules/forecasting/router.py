from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_session, get_shop_membership
from app.modules.forecasting.service import generate_forecasts, latest_forecasts
from app.modules.shops.models import ShopMembership

router = APIRouter(prefix="/shops/{shop_id}/forecasts", tags=["forecasts"])


class GenerateInput(BaseModel):
    horizon_days: int = Field(default=7, ge=7, le=30)
    product_ids: list[UUID] | None = Field(default=None, max_length=100)
    festival_dates: list[date] = Field(default_factory=list, max_length=30)


@router.post("/generate")
async def generate(shop_id: UUID, data: GenerateInput,
                   _member: ShopMembership = Depends(get_shop_membership),
                   session: AsyncSession = Depends(get_session)):
    return await generate_forecasts(session, shop_id, data.horizon_days,
                                    data.product_ids, data.festival_dates)


@router.get("/latest")
async def latest(shop_id: UUID, _member: ShopMembership = Depends(get_shop_membership),
                 session: AsyncSession = Depends(get_session)):
    return await latest_forecasts(session, shop_id)
