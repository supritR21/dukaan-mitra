"""Persist assistant conversations, requests, messages, and audit events.

Revision ID: d248f9a6b103
Revises: c3a8f9820b17
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "d248f9a6b103"
down_revision = "c3a8f9820b17"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "assistant_conversations",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("shop_id", sa.UUID(), sa.ForeignKey("shops.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.String(255), nullable=False),
        sa.Column("title", sa.String(120), nullable=False),
        sa.Column("pending_request_id", sa.UUID()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_assistant_conversation_owner", "assistant_conversations", ["shop_id", "user_id", "updated_at"])
    op.create_table(
        "assistant_requests",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("conversation_id", sa.UUID(), sa.ForeignKey("assistant_conversations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("shop_id", sa.UUID(), sa.ForeignKey("shops.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.String(255), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("plan", postgresql.JSONB(), nullable=False),
        sa.Column("result", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_assistant_request_conversation", "assistant_requests", ["conversation_id", "created_at"])
    op.create_table(
        "assistant_messages",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("conversation_id", sa.UUID(), sa.ForeignKey("assistant_conversations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("shop_id", sa.UUID(), sa.ForeignKey("shops.id", ondelete="CASCADE"), nullable=False),
        sa.Column("request_id", sa.UUID(), sa.ForeignKey("assistant_requests.id", ondelete="CASCADE"), nullable=False),
        sa.Column("role", sa.String(12), nullable=False),
        sa.Column("content", sa.String(4000), nullable=False),
        sa.Column("cards", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_assistant_message_history", "assistant_messages", ["conversation_id", "created_at"])
    op.create_table(
        "assistant_audit_events",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("shop_id", sa.UUID(), sa.ForeignKey("shops.id", ondelete="CASCADE"), nullable=False),
        sa.Column("conversation_id", sa.UUID(), sa.ForeignKey("assistant_conversations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("request_id", sa.UUID(), sa.ForeignKey("assistant_requests.id", ondelete="CASCADE"), nullable=False),
        sa.Column("step_index", sa.Integer(), nullable=False),
        sa.Column("action", sa.String(40), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column("result", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("request_id", "step_index", name="uq_assistant_audit_request_step"),
    )
    op.create_index("ix_assistant_audit_shop", "assistant_audit_events", ["shop_id", "created_at"])


def downgrade() -> None:
    op.drop_table("assistant_audit_events")
    op.drop_table("assistant_messages")
    op.drop_table("assistant_requests")
    op.drop_table("assistant_conversations")
