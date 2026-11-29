"""Track historical sales without changing opening inventory.

Revision ID: c3a8f9820b17
Revises: b119a8f3c210
"""

from alembic import op
import sqlalchemy as sa

revision = "c3a8f9820b17"
down_revision = "b119a8f3c210"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("sales", sa.Column("source", sa.String(length=20), server_default="live", nullable=False))
    op.alter_column("sale_items", "batch_id", existing_type=sa.UUID(), nullable=True)


def downgrade() -> None:
    missing_batches = op.get_bind().execute(sa.text("SELECT count(*) FROM sale_items WHERE batch_id IS NULL")).scalar_one()
    if missing_batches:
        raise RuntimeError("Historical sales exist; export or remove them explicitly before downgrading")
    op.alter_column("sale_items", "batch_id", existing_type=sa.UUID(), nullable=False)
    op.drop_column("sales", "source")
