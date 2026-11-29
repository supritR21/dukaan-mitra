"""Optional Celery worker and local-time Beat schedule."""

import asyncio
import logging

from celery import Celery
from celery.schedules import crontab
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.config import get_settings
from app.db.session import create_engine
from app.modules.notifications.models import NotificationPreferences
from app.modules.notifications.service import generate_notifications

settings = get_settings()
celery_app = Celery("dukaan_notifications", broker=settings.redis_url)
celery_app.conf.update(
    timezone="Asia/Kolkata",
    enable_utc=True,
    task_ignore_result=True,
    broker_connection_retry_on_startup=True,
    beat_schedule={
        "daily-shop-notifications": {
            "task": "app.modules.notifications.tasks.refresh_scheduled_shops",
            "schedule": crontab(hour=8, minute=0),
        },
    },
)
logger = logging.getLogger(__name__)


async def _refresh_all() -> int:
    engine = create_engine(settings)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    created = 0
    try:
        async with factory() as session:
            shop_ids = (await session.scalars(select(NotificationPreferences.shop_id).where(
                NotificationPreferences.scheduled_enabled.is_(True),
                NotificationPreferences.enabled.is_(True)))).all()
        for shop_id in shop_ids:
            try:
                async with factory() as session:
                    created += await generate_notifications(session, shop_id)
            except Exception:
                logger.exception("Scheduled notifications failed for shop %s", shop_id)
        return created
    finally:
        await engine.dispose()


@celery_app.task(name="app.modules.notifications.tasks.refresh_scheduled_shops")
def refresh_scheduled_shops() -> int:
    return asyncio.run(_refresh_all())
