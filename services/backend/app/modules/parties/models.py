from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Numeric, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base_model import Base


class Supplier(Base):
    __tablename__ = "suppliers"
    __table_args__ = (UniqueConstraint("id", "shop_id", name="uq_supplier_id_shop"),)

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    shop_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("shops.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SupplierProduct(Base):
    __tablename__ = "supplier_products"
    __table_args__ = (
        ForeignKeyConstraint(["supplier_id", "shop_id"], ["suppliers.id", "suppliers.shop_id"], name="fk_supplier_product_supplier_shop"),
        ForeignKeyConstraint(["product_id", "shop_id"], ["products.id", "products.shop_id"], name="fk_supplier_product_product_shop"),
        UniqueConstraint("shop_id", "supplier_id", "product_id", name="uq_supplier_product"),
        CheckConstraint("quoted_price >= 0 AND minimum_order_quantity > 0 AND pack_size > 0 AND lead_time_days >= 0", name="ck_supplier_product_values"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    shop_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("shops.id", ondelete="CASCADE"), nullable=False)
    supplier_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    product_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    quoted_price: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    minimum_order_quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=1)
    pack_size: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=1)
    lead_time_days: Mapped[int] = mapped_column(nullable=False, default=0)
    quoted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Customer(Base):
    __tablename__ = "customers"
    __table_args__ = (UniqueConstraint("id", "shop_id", name="uq_customer_id_shop"),)

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    shop_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("shops.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    aliases: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    phone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
