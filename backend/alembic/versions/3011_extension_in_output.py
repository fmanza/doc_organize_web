"""Nombre de las salidas con la extensión del original, por proyecto (web 3.19).

``projects.extension_in_output``: los proyectos existentes siguen como están (``acta.md``); los nuevos nacen con el ajuste
activado desde el código (``acta.pdf.md``).

Revision ID: 3011
Revises: 3010
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "3011"
down_revision: str | None = "3010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("projects") as batch:
        batch.add_column(sa.Column("extension_in_output", sa.Boolean(), server_default=sa.false(), nullable=False))


def downgrade() -> None:
    with op.batch_alter_table("projects") as batch:
        batch.drop_column("extension_in_output")
