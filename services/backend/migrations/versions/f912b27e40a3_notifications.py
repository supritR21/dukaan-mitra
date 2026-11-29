"""Shop notification preferences and deduplicated inbox.

Revision ID: f912b27e40a3
Revises: a8d53c47f106
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "f912b27e40a3"
down_revision = "a8d53c47f106"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "notification_preferences",
        sa.Column("shop_id", sa.UUID(), sa.ForeignKey("shops.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("low_stock", sa.Boolean(), nullable=False),
        sa.Column("expiry", sa.Boolean(), nullable=False),
        sa.Column("overdue_credit", sa.Boolean(), nullable=False),
        sa.Column("daily_summary", sa.Boolean(), nullable=False),
        sa.Column("weekly_summary", sa.Boolean(), nullable=False),
        sa.Column("scheduled_enabled", sa.Boolean(), nullable=False),
    )
    op.create_table(
        "notifications",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("shop_id", sa.UUID(), sa.ForeignKey("shops.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("entity_key", sa.String(100), nullable=False),
        sa.Column("period_key", sa.String(20), nullable=False),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("message", sa.String(500), nullable=False),
        sa.Column("details", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("shop_id", "kind", "entity_key", "period_key", name="uq_notification_dedupe"),
    )
    op.create_index("ix_notifications_shop_created", "notifications", ["shop_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_notifications_shop_created", table_name="notifications")
    op.drop_table("notifications")
    op.drop_table("notification_preferences")
