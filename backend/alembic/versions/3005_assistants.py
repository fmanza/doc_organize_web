"""Asistentes y plantillas de pregunta del chat (fase 14, web 3.11.0; ADR-019 §10).

- ``assistants``: asistente o plantilla de un proyecto, ``personal`` o ``project``, con estado y ``lock_version``.
- ``assistant_versions``: versiones (el borrador y las publicadas, inmutables).
- ``chat_turns.assistant_version_id``: versión usada en el turno (FK nullable, ``ON DELETE SET NULL``).

La bajada quita la columna y las dos tablas (los turnos conservan en ``request`` el nombre y la versión usados). Es el
paso de vuelta atrás del despliegue reversible (``docs/guides/despliegue.md``).

Revision ID: 3005
Revises: 3004
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "3005"
down_revision: str | None = "3004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "assistants",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("project_id", sa.Integer(), nullable=False),
        sa.Column("owner_id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("scope", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("lock_version", sa.Integer(), nullable=False),
        sa.Column("current_version", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("kind IN ('assistant', 'template')", name=op.f("ck_assistants_kind")),
        sa.CheckConstraint("scope IN ('personal', 'project')", name=op.f("ck_assistants_scope")),
        sa.CheckConstraint("status IN ('draft', 'published', 'archived')", name=op.f("ck_assistants_status")),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_assistants_project_id_projects"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name=op.f("fk_assistants_owner_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_assistants")),
    )
    op.create_index("ix_assistants_project_id", "assistants", ["project_id"])
    op.create_index("ix_assistants_owner_id", "assistants", ["owner_id"])
    op.create_table(
        "assistant_versions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("assistant_id", sa.Integer(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("published", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.String(length=500), nullable=False),
        sa.Column("instructions", sa.Text(), nullable=False),
        sa.Column("template", sa.Text(), nullable=False),
        sa.Column("variables", sa.JSON(), nullable=False),
        sa.Column("operation", sa.String(length=16), nullable=False),
        sa.Column("default_scope", sa.JSON(), nullable=False),
        sa.Column("output_format", sa.String(length=16), nullable=False),
        sa.Column("limits", sa.JSON(), nullable=False),
        sa.Column("examples", sa.JSON(), nullable=False),
        sa.Column("created_by", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "operation IN ('search', 'answer', 'summarize', 'compare')", name=op.f("ck_assistant_versions_operation")
        ),
        sa.CheckConstraint(
            "output_format IN ('text', 'list', 'table')", name=op.f("ck_assistant_versions_output_format")
        ),
        sa.ForeignKeyConstraint(
            ["assistant_id"],
            ["assistants.id"],
            name=op.f("fk_assistant_versions_assistant_id_assistants"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_assistant_versions_created_by_users"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_assistant_versions")),
        sa.UniqueConstraint("assistant_id", "version", name="uq_assistant_versions_assistant_version"),
    )
    with op.batch_alter_table("chat_turns") as batch:
        batch.add_column(sa.Column("assistant_version_id", sa.Integer(), nullable=True))
        batch.create_foreign_key(
            op.f("fk_chat_turns_assistant_version_id_assistant_versions"),
            "assistant_versions",
            ["assistant_version_id"],
            ["id"],
            ondelete="SET NULL",
        )


def downgrade() -> None:
    with op.batch_alter_table("chat_turns") as batch:
        batch.drop_constraint(op.f("fk_chat_turns_assistant_version_id_assistant_versions"), type_="foreignkey")
        batch.drop_column("assistant_version_id")
    op.drop_table("assistant_versions")
    op.drop_index("ix_assistants_owner_id", table_name="assistants")
    op.drop_index("ix_assistants_project_id", table_name="assistants")
    op.drop_table("assistants")
