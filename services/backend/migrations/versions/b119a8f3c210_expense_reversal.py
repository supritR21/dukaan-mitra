"""Add expense reversal timestamp.

Revision ID: b119a8f3c210
Revises: 5edca7693e47
"""

from alembic import op
import sqlalchemy as sa

revision = "b119a8f3c210"
down_revision = "5edca7693e47"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("expenses", sa.Column("reversed_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("expenses", "reversed_at")
