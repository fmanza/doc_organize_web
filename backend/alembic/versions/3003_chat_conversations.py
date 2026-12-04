"""Conversaciones del chat documental (fase 12, web 3.9.0).

``conversations`` (privadas de su autor dentro de un proyecto), ``chat_turns`` (turnos sin IA, idempotentes por
``client_turn_id``) y ``chat_turn_sources`` (fuentes ``S1…`` con su localizador y cita). La bajada las borra.

Revision ID: 3003
Revises: 3002
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "3003"
down_revision: str | None = "3002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "conversations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("project_id", sa.Integer(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_conversations_project_owner_updated", "conversations", ["project_id", "owner_id", "updated_at"])
    op.create_table(
        "chat_turns",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "conversation_id", sa.Integer(), sa.ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("client_turn_id", sa.String(length=64), nullable=False),
        sa.Column("mode", sa.String(length=16), nullable=False),
        sa.Column("operation", sa.String(length=16), nullable=False),
        sa.Column("request", sa.JSON(), nullable=False),
        sa.Column("result", sa.JSON(), nullable=False),
        sa.Column("generation", sa.String(length=64), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("conversation_id", "client_turn_id", name="uq_chat_turns_conversation_client"),
        sa.UniqueConstraint("conversation_id", "seq", name="uq_chat_turns_conversation_seq"),
        sa.CheckConstraint("operation IN ('search', 'count', 'list')", name="operation"),
        sa.CheckConstraint("status IN ('completed', 'error')", name="status"),
    )
    op.create_table(
        "chat_turn_sources",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("turn_id", sa.Integer(), sa.ForeignKey("chat_turns.id", ondelete="CASCADE"), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("output", sa.String(length=4096), nullable=False),
        sa.Column("source", sa.String(length=4096), nullable=True),
        sa.Column("context_key", sa.String(length=4096), nullable=True),
        sa.Column("title", sa.String(length=1024), nullable=False),
        sa.Column("passage_id", sa.String(length=64), nullable=False),
        sa.Column("section", sa.String(length=1024), nullable=False),
        sa.Column("page_numbers", sa.JSON(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("quote", sa.String(length=300), nullable=False),
        sa.Column("snippet", sa.String(length=600), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.UniqueConstraint("turn_id", "ordinal", name="uq_chat_turn_sources_turn_ordinal"),
    )


def downgrade() -> None:
    op.drop_table("chat_turn_sources")
    op.drop_table("chat_turns")
    op.drop_index("ix_conversations_project_owner_updated", table_name="conversations")
    op.drop_table("conversations")
