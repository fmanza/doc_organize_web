"""Cómo buscan las reglas las palabras clave de los ejes que organizan, por proyecto (web 3.20, doc_organize 4.1.0).

``projects.keyword_match``: ``substring`` (dentro de otras palabras, como hasta ahora) en todos los proyectos, también en
los nuevos; ``word`` (palabras y frases completas) solo si su propietario lo elige.

Revision ID: 3012
Revises: 3011
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "3012"
down_revision: str | None = "3011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("projects") as batch:
        batch.add_column(sa.Column("keyword_match", sa.String(16), server_default="substring", nullable=False))
        batch.create_check_constraint("keyword_match", "keyword_match IN ('substring', 'word')")


def downgrade() -> None:
    with op.batch_alter_table("projects") as batch:
        batch.drop_constraint("keyword_match", type_="check")
        batch.drop_column("keyword_match")
