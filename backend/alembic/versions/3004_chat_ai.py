"""Chat documental con IA (fase 13, web 3.10.0; ADR-020).

- ``runs.queue`` admite ``chat`` (turnos con IA en un ``worker-chat`` sin Docling).
- ``chat_turns``: operaciones ``answer``, ``summarize`` y ``compare``; estados ``queued``, ``running``, ``partial``,
  ``cancelled`` e ``interrupted``; ``run_id`` (FK nullable a ``runs``, ``ON DELETE SET NULL``) con su índice.
- ``uq_chat_turns_active_ai``: índice único parcial (un solo turno con IA ``queued``/``running`` por conversación,
  también con dos peticiones simultáneas).
- ``chat_turn_sources.source_id``: id de la fuente en el turno (``S3``, ``A1``…), nulo en los turnos sin IA.
- ``projects.ai_external_allowed`` (``false``) y ``projects.ai_local_only_folders`` (``[]``): destino de la IA.

La bajada borra los turnos con IA y sus fuentes (sus operaciones y estados no caben en los CHECK de ``3003``), los runs
de la cola ``chat`` con sus filas hijas (eventos, artefactos…; las referencias ``SET NULL`` se vacían antes, sin
depender de ``PRAGMA foreign_keys``) y las columnas nuevas.

Revision ID: 3004
Revises: 3003
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "3004"
down_revision: str | None = "3003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OPERATIONS_3003 = "operation IN ('search', 'count', 'list')"
_STATUS_3003 = "status IN ('completed', 'error')"
_OPERATIONS = "operation IN ('search', 'count', 'list', 'answer', 'summarize', 'compare')"
_STATUS = "status IN ('queued', 'running', 'completed', 'partial', 'error', 'cancelled', 'interrupted')"
_ACTIVE_AI = "mode = 'ai' AND status IN ('queued', 'running')"
_AI_TURNS = (
    "SELECT id FROM chat_turns WHERE operation IN ('answer', 'summarize', 'compare') "
    "OR status NOT IN ('completed', 'error')"
)
_CHAT_RUNS = "SELECT id FROM runs WHERE queue = 'chat'"
#: Filas hijas de un run que se borran con él (``ON DELETE CASCADE``).
_RUN_CHILDREN = ("run_events", "artifacts", "scan_errors", "duplicate_groups")
#: Referencias a un run que se vacían (``ON DELETE SET NULL``).
_RUN_REFERENCES = (
    ("ai_usage", "run_id"),
    ("context_review_proposals", "run_id"),
    ("project_contexts", "built_by_run_id"),
    ("scanned_folders", "last_run_id"),
    ("chat_turns", "run_id"),
)


def upgrade() -> None:
    with op.batch_alter_table("runs") as batch:
        batch.drop_constraint(op.f("ck_runs_queue"), type_="check")
        batch.create_check_constraint(op.f("ck_runs_queue"), "queue IN ('cpu', 'gpu', 'chat')")
    with op.batch_alter_table("chat_turns") as batch:
        batch.drop_constraint(op.f("ck_chat_turns_operation"), type_="check")
        batch.drop_constraint(op.f("ck_chat_turns_status"), type_="check")
        batch.create_check_constraint(op.f("ck_chat_turns_operation"), _OPERATIONS)
        batch.create_check_constraint(op.f("ck_chat_turns_status"), _STATUS)
        batch.add_column(sa.Column("run_id", sa.String(length=36), nullable=True))
        batch.create_foreign_key(op.f("fk_chat_turns_run_id_runs"), "runs", ["run_id"], ["id"], ondelete="SET NULL")
        batch.create_index(op.f("ix_chat_turns_run_id"), ["run_id"])
    op.create_index(
        "uq_chat_turns_active_ai", "chat_turns", ["conversation_id"], unique=True, sqlite_where=sa.text(_ACTIVE_AI)
    )
    with op.batch_alter_table("chat_turn_sources") as batch:
        batch.add_column(sa.Column("source_id", sa.String(length=16), nullable=True))
    with op.batch_alter_table("projects") as batch:
        batch.add_column(sa.Column("ai_external_allowed", sa.Boolean(), nullable=False, server_default=sa.false()))
        batch.add_column(sa.Column("ai_local_only_folders", sa.JSON(), nullable=False, server_default="[]"))


def downgrade() -> None:
    op.execute(f"DELETE FROM chat_turn_sources WHERE turn_id IN ({_AI_TURNS})")  # noqa: S608 - constantes
    op.execute(f"DELETE FROM chat_turns WHERE id IN ({_AI_TURNS})")  # noqa: S608 - constantes
    for table in _RUN_CHILDREN:
        op.execute(f"DELETE FROM {table} WHERE run_id IN ({_CHAT_RUNS})")  # noqa: S608 - constantes
    for table, column in _RUN_REFERENCES:
        op.execute(f"UPDATE {table} SET {column} = NULL WHERE {column} IN ({_CHAT_RUNS})")  # noqa: S608 - constantes
    op.execute("DELETE FROM runs WHERE queue = 'chat'")
    op.drop_index("uq_chat_turns_active_ai", table_name="chat_turns")
    with op.batch_alter_table("projects") as batch:
        batch.drop_column("ai_local_only_folders")
        batch.drop_column("ai_external_allowed")
    with op.batch_alter_table("chat_turn_sources") as batch:
        batch.drop_column("source_id")
    with op.batch_alter_table("chat_turns") as batch:
        batch.drop_index(op.f("ix_chat_turns_run_id"))
        batch.drop_constraint(op.f("fk_chat_turns_run_id_runs"), type_="foreignkey")
        batch.drop_column("run_id")
        batch.drop_constraint(op.f("ck_chat_turns_status"), type_="check")
        batch.drop_constraint(op.f("ck_chat_turns_operation"), type_="check")
        batch.create_check_constraint(op.f("ck_chat_turns_operation"), _OPERATIONS_3003)
        batch.create_check_constraint(op.f("ck_chat_turns_status"), _STATUS_3003)
    with op.batch_alter_table("runs") as batch:
        batch.drop_constraint(op.f("ck_runs_queue"), type_="check")
        batch.create_check_constraint(op.f("ck_runs_queue"), "queue IN ('cpu', 'gpu')")
