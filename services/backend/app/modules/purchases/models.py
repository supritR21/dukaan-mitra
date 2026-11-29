from datetime import date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, ForeignKeyConstraint, Index, Numeric, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base_model import Base


class Purchase(Base):
    __tablename__ = "purchases"
    __table_args__ = (
        UniqueConstraint("id", "shop_id", name="uq_purchase_id_shop"),
        ForeignKeyConstraint(["supplier_id", "shop_id"], ["suppliers.id", "suppliers.shop_id"], name="fk_purchase_supplier_shop"),
        CheckConstraint("total_amount >= 0", name="ck_purchase_total_nonnegative"),
        CheckConstraint("status IN ('ordered', 'received', 'cancelled')", name="ck_purchase_status"),
        Index("ix_purchases_shop_created", "shop_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    shop_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("shops.id", ondelete="CASCADE"), nullable=False)
    supplier_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="ordered")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PurchaseItem(Base):
    __tablename__ = "purchase_items"
    __table_args__ = (
        ForeignKeyConstraint(["purchase_id", "shop_id"], ["purchases.id", "purchases.shop_id"], name="fk_purchase_item_purchase_shop"),
        ForeignKeyConstraint(["product_id", "shop_id"], ["products.id", "products.shop_id"], name="fk_purchase_item_product_shop"),
        CheckConstraint("quantity > 0 AND unit_cost >= 0", name="ck_purchase_item_values"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    shop_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("shops.id", ondelete="CASCADE"), nullable=False)
    purchase_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    product_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    expiry_date: Mapped[date | None] = mapped_column(Date, nullable=True)


class SupplierPayment(Base):
    __tablename__ = "supplier_payments"
    __table_args__ = (
        ForeignKeyConstraint(["purchase_id", "shop_id"], ["purchases.id", "purchases.shop_id"], name="fk_supplier_payment_purchase_shop"),
        CheckConstraint("amount > 0", name="ck_supplier_payment_positive"),
        Index("ix_supplier_payments_shop_purchase", "shop_id", "purchase_id"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    shop_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("shops.id", ondelete="CASCADE"), nullable=False)
    purchase_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    method: Mapped[str] = mapped_column(String(16), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
