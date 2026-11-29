"""Persist smart purchase plans.

Revision ID: a8d53c47f106
Revises: e6a1048c927b
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "a8d53c47f106"
down_revision = "e6a1048c927b"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "purchase_plans",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("shop_id", sa.UUID(), sa.ForeignKey("shops.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_by", sa.String(255), nullable=False),
        sa.Column("budget", sa.Numeric(14, 2), nullable=False),
        sa.Column("horizon_days", sa.Integer(), nullable=False),
        sa.Column("objective", sa.String(32), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("forecast_run_id", sa.UUID(), nullable=False),
        sa.Column("snapshot", postgresql.JSONB(), nullable=False),
        sa.Column("result", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("status IN ('draft', 'approved', 'rejected')", name="ck_purchase_plan_status"),
    )
    op.create_index("ix_purchase_plans_shop_created", "purchase_plans", ["shop_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_purchase_plans_shop_created", table_name="purchase_plans")
    op.drop_table("purchase_plans")
