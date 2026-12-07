"""Borrador de la respuesta con IA mientras se escribe (fase 15, iteración 2, web 3.13.0; ADR-019 §12).

- ``chat_turns.draft``: JSON (``NULL`` fuera de un turno con IA en marcha) con el texto de las afirmaciones según las
  escribe el modelo, sin validar. El worker lo vacía al guardar el resultado o el error.

La bajada quita la columna: un borrador solo vale mientras dura el turno. Es el paso de vuelta atrás del despliegue
reversible (``docs/guides/despliegue.md``).

Revision ID: 3006
Revises: 3005
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "3006"
down_revision: str | None = "3005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("chat_turns") as batch:
        batch.add_column(sa.Column("draft", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("chat_turns") as batch:
        batch.drop_column("draft")
