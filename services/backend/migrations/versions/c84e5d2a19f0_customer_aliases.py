"""Customer multilingual aliases.

Revision ID: c84e5d2a19f0
Revises: a47cf3219d20
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "c84e5d2a19f0"
down_revision = "a47cf3219d20"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("customers", sa.Column("aliases", postgresql.JSONB(), nullable=False,
                                        server_default=sa.text("'[]'::jsonb")))
    op.alter_column("customers", "aliases", server_default=None)


def downgrade() -> None:
    op.drop_column("customers", "aliases")
