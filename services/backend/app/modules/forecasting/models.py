from datetime import date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import Date, DateTime, ForeignKey, ForeignKeyConstraint, Index, Integer, Numeric, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base_model import Base


class DemandForecast(Base):
    __tablename__ = "demand_forecasts"
    __table_args__ = (
        ForeignKeyConstraint(["product_id", "shop_id"], ["products.id", "products.shop_id"], name="fk_forecast_product_shop"),
        Index("ix_forecasts_shop_run", "shop_id", "run_id"),
        Index("ix_forecasts_shop_generated", "shop_id", "generated_at"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    run_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    shop_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("shops.id", ondelete="CASCADE"), nullable=False)
    product_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    horizon_days: Mapped[int] = mapped_column(Integer, nullable=False)
    expected_demand: Mapped[Decimal | None] = mapped_column(Numeric(14, 3))
    lower_demand: Mapped[Decimal | None] = mapped_column(Numeric(14, 3))
    upper_demand: Mapped[Decimal | None] = mapped_column(Numeric(14, 3))
    current_inventory: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    expected_stockout_date: Mapped[date | None] = mapped_column(Date)
    suggested_replenishment: Mapped[Decimal | None] = mapped_column(Numeric(14, 3))
    methodology: Mapped[str] = mapped_column(String(40), nullable=False)
    data_sufficiency: Mapped[str] = mapped_column(String(40), nullable=False)
    history_days: Mapped[int] = mapped_column(Integer, nullable=False)
    observed_days: Mapped[int] = mapped_column(Integer, nullable=False)
    mae: Mapped[Decimal | None] = mapped_column(Numeric(14, 3))
    wape: Mapped[Decimal | None] = mapped_column(Numeric(8, 4))
    daily_curve: Mapped[list] = mapped_column(JSONB, nullable=False)
    notes: Mapped[list] = mapped_column(JSONB, nullable=False)
