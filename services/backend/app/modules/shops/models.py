from datetime import datetime
from uuid import UUID, uuid4

from decimal import Decimal

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Numeric, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base_model import Base


class Shop(Base):
    __tablename__ = "shops"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    category: Mapped[str] = mapped_column(String(60), nullable=False)
    owner_name: Mapped[str] = mapped_column(String(120), nullable=False)
    location: Mapped[str] = mapped_column(String(200), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    is_demo: Mapped[bool] = mapped_column(default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ShopMembership(Base):
    __tablename__ = "shop_memberships"
    __table_args__ = (
        UniqueConstraint("shop_id", "user_id", name="uq_membership_shop_user"),
        CheckConstraint("role IN ('owner', 'employee')", name="ck_membership_role"),
        Index("ix_memberships_user_shop", "user_id", "shop_id"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    shop_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("shops.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ShopSettings(Base):
    __tablename__ = "shop_settings"
    __table_args__ = (
        CheckConstraint("demo_purchase_budget >= 0", name="ck_demo_budget_nonnegative"),
        CheckConstraint("confirmation_mode IN ('always', 'quick')", name="ck_assistant_confirmation_mode"),
        CheckConstraint("quick_action_limit >= 0", name="ck_assistant_quick_limit"),
    )

    shop_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("shops.id", ondelete="CASCADE"), primary_key=True
    )
    preferred_language: Mapped[str] = mapped_column(String(8), nullable=False, default="hi")
    confirmation_mode: Mapped[str] = mapped_column(String(12), nullable=False, default="always")
    quick_action_limit: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("500"))
    opening_hours: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    demo_purchase_budget: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
