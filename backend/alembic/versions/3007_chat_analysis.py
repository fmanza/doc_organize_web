"""Análisis exhaustivo del chat (F3, web 3.16.0; ADR-019).

- ``runs.queue`` admite ``analysis`` (análisis en un ``worker-analysis`` propio, para no quitar huecos al chat).
- ``chat_turns.operation`` admite ``analyze``.

La bajada borra los turnos ``analyze`` con sus fuentes y los runs de la cola ``analysis`` con sus filas hijas (las
referencias ``SET NULL`` se vacían antes), y vuelve a los CHECK de ``3004``.

Revision ID: 3007
Revises: 3006
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "3007"
down_revision: str | None = "3006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OPERATIONS_3004 = "operation IN ('search', 'count', 'list', 'answer', 'summarize', 'compare')"
_OPERATIONS = "operation IN ('search', 'count', 'list', 'answer', 'summarize', 'compare', 'analyze')"
_QUEUES_3004 = "queue IN ('cpu', 'gpu', 'chat')"
_QUEUES = "queue IN ('cpu', 'gpu', 'chat', 'analysis')"
_ANALYSIS_TURNS = "SELECT id FROM chat_turns WHERE operation = 'analyze'"
_ANALYSIS_RUNS = "SELECT id FROM runs WHERE queue = 'analysis'"
_RUN_CHILDREN = ("run_events", "artifacts", "scan_errors", "duplicate_groups")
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
        batch.create_check_constraint(op.f("ck_runs_queue"), _QUEUES)
    with op.batch_alter_table("chat_turns") as batch:
        batch.drop_constraint(op.f("ck_chat_turns_operation"), type_="check")
        batch.create_check_constraint(op.f("ck_chat_turns_operation"), _OPERATIONS)


def downgrade() -> None:
    op.execute(f"DELETE FROM chat_turn_sources WHERE turn_id IN ({_ANALYSIS_TURNS})")  # noqa: S608 - constantes
    op.execute(f"DELETE FROM chat_turns WHERE id IN ({_ANALYSIS_TURNS})")  # noqa: S608 - constantes
    for table in _RUN_CHILDREN:
        op.execute(f"DELETE FROM {table} WHERE run_id IN ({_ANALYSIS_RUNS})")  # noqa: S608 - constantes
    for table, column in _RUN_REFERENCES:
        op.execute(f"UPDATE {table} SET {column} = NULL WHERE {column} IN ({_ANALYSIS_RUNS})")  # noqa: S608
    op.execute("DELETE FROM runs WHERE queue = 'analysis'")
    with op.batch_alter_table("chat_turns") as batch:
        batch.drop_constraint(op.f("ck_chat_turns_operation"), type_="check")
        batch.create_check_constraint(op.f("ck_chat_turns_operation"), _OPERATIONS_3004)
    with op.batch_alter_table("runs") as batch:
        batch.drop_constraint(op.f("ck_runs_queue"), type_="check")
        batch.create_check_constraint(op.f("ck_runs_queue"), _QUEUES_3004)
