"""Persist shop-scoped demand forecast runs.

Revision ID: e6a1048c927b
Revises: d248f9a6b103
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "e6a1048c927b"
down_revision = "d248f9a6b103"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "demand_forecasts",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("run_id", sa.UUID(), nullable=False),
        sa.Column("shop_id", sa.UUID(), sa.ForeignKey("shops.id", ondelete="CASCADE"), nullable=False),
        sa.Column("product_id", sa.UUID(), nullable=False),
        sa.Column("generated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("horizon_days", sa.Integer(), nullable=False),
        sa.Column("expected_demand", sa.Numeric(14, 3)),
        sa.Column("lower_demand", sa.Numeric(14, 3)),
        sa.Column("upper_demand", sa.Numeric(14, 3)),
        sa.Column("current_inventory", sa.Numeric(14, 3), nullable=False),
        sa.Column("expected_stockout_date", sa.Date()),
        sa.Column("suggested_replenishment", sa.Numeric(14, 3)),
        sa.Column("methodology", sa.String(40), nullable=False),
        sa.Column("data_sufficiency", sa.String(40), nullable=False),
        sa.Column("history_days", sa.Integer(), nullable=False),
        sa.Column("observed_days", sa.Integer(), nullable=False),
        sa.Column("mae", sa.Numeric(14, 3)),
        sa.Column("wape", sa.Numeric(8, 4)),
        sa.Column("daily_curve", postgresql.JSONB(), nullable=False),
        sa.Column("notes", postgresql.JSONB(), nullable=False),
        sa.ForeignKeyConstraint(["product_id", "shop_id"], ["products.id", "products.shop_id"], name="fk_forecast_product_shop"),
    )
    op.create_index("ix_forecasts_shop_run", "demand_forecasts", ["shop_id", "run_id"])
    op.create_index("ix_forecasts_shop_generated", "demand_forecasts", ["shop_id", "generated_at"])


def downgrade() -> None:
    op.drop_index("ix_forecasts_shop_generated", table_name="demand_forecasts")
    op.drop_index("ix_forecasts_shop_run", table_name="demand_forecasts")
    op.drop_table("demand_forecasts")
