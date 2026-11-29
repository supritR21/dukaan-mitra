"""Shop product aliases for multilingual assistant resolution.

Revision ID: a47cf3219d20
Revises: f912b27e40a3
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "a47cf3219d20"
down_revision = "f912b27e40a3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("shop_settings", sa.Column("confirmation_mode", sa.String(length=12), nullable=False,
                                             server_default="always"))
    op.add_column("shop_settings", sa.Column("quick_action_limit", sa.Numeric(14, 2), nullable=False,
                                             server_default="500"))
    op.create_check_constraint("ck_assistant_confirmation_mode", "shop_settings",
                               "confirmation_mode IN ('always', 'quick')")
    op.create_check_constraint("ck_assistant_quick_limit", "shop_settings", "quick_action_limit >= 0")
    op.add_column("products", sa.Column("aliases", postgresql.JSONB(), nullable=False,
                                        server_default=sa.text("'[]'::jsonb")))
    op.execute("""
        UPDATE products SET aliases = CASE lower(name)
            WHEN 'rice' THEN '["chawal", "चावल"]'::jsonb
            WHEN 'milk' THEN '["doodh", "दूध"]'::jsonb
            WHEN 'sugar' THEN '["cheeni", "chini", "चीनी"]'::jsonb
            WHEN 'atta' THEN '["aata", "आटा"]'::jsonb
            WHEN 'cooking oil' THEN '["tel", "तेल"]'::jsonb
            ELSE aliases END
        WHERE lower(name) IN ('rice', 'milk', 'sugar', 'atta', 'cooking oil')
    """)
    op.alter_column("products", "aliases", server_default=None)


def downgrade() -> None:
    op.drop_column("products", "aliases")
    op.drop_constraint("ck_assistant_quick_limit", "shop_settings", type_="check")
    op.drop_constraint("ck_assistant_confirmation_mode", "shop_settings", type_="check")
    op.drop_column("shop_settings", "quick_action_limit")
    op.drop_column("shop_settings", "confirmation_mode")
