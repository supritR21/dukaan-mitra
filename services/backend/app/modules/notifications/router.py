from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_session, get_shop_membership
from app.modules.notifications.models import Notification, NotificationPreferences
from app.modules.notifications.service import generate_notifications, notification_payload, preference_payload
from app.modules.shops.models import ShopMembership

router = APIRouter(prefix="/shops/{shop_id}/notifications", tags=["notifications"])


class PreferencesInput(BaseModel):
    enabled: bool = True
    low_stock: bool = True
    expiry: bool = True
    overdue_credit: bool = True
    daily_summary: bool = False
    weekly_summary: bool = False
    scheduled_enabled: bool = False


@router.get("/preferences")
async def get_preferences(shop_id: UUID, _member: ShopMembership = Depends(get_shop_membership),
                          session: AsyncSession = Depends(get_session)):
    return preference_payload(await session.get(NotificationPreferences, shop_id))


@router.put("/preferences")
async def set_preferences(shop_id: UUID, data: PreferencesInput,
                          member: ShopMembership = Depends(get_shop_membership),
                          session: AsyncSession = Depends(get_session)):
    if member.role != "owner":
        raise HTTPException(status_code=403, detail="Only owners can change notification preferences")
    row = await session.get(NotificationPreferences, shop_id)
    if row is None:
        row = NotificationPreferences(shop_id=shop_id, **data.model_dump())
        session.add(row)
    else:
        for key, value in data.model_dump().items():
            setattr(row, key, value)
    await session.commit()
    return preference_payload(row)


@router.get("")
async def list_notifications(shop_id: UUID, unread_only: bool = False,
                             limit: int = Query(default=100, ge=1, le=200),
                             _member: ShopMembership = Depends(get_shop_membership),
                             session: AsyncSession = Depends(get_session)):
    query = select(Notification).where(Notification.shop_id == shop_id)
    if unread_only:
        query = query.where(Notification.read_at.is_(None))
    rows = (await session.scalars(query.order_by(Notification.created_at.desc(),
                                                Notification.id.desc()).limit(limit))).all()
    return [notification_payload(row) for row in rows]


@router.post("/refresh")
async def refresh(shop_id: UUID, _member: ShopMembership = Depends(get_shop_membership),
                  session: AsyncSession = Depends(get_session)):
    return {"created": await generate_notifications(session, shop_id)}


@router.post("/{notification_id}/read")
async def mark_read(shop_id: UUID, notification_id: UUID,
                    _member: ShopMembership = Depends(get_shop_membership),
                    session: AsyncSession = Depends(get_session)):
    row = await session.scalar(select(Notification).where(Notification.shop_id == shop_id,
        Notification.id == notification_id).with_for_update())
    if row is None:
        raise HTTPException(status_code=404, detail="Notification not found")
    if row.read_at is None:
        row.read_at = datetime.now(timezone.utc)
        await session.commit()
    return notification_payload(row)
