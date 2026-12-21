"""Subidas en subcarpetas y reserva de cuota (web 3.18).

- ``uploads.subpath``: subcarpeta dentro de la carpeta de subidas (vacía en las de la 3.17).
- Estado ``receiving``: la fila se confirma **antes** de recibir el fichero, con el tamaño declarado, para que la cuota
  cuente lo que se está subiendo aunque haya varios procesos web.

La bajada borra las filas ``receiving`` (subidas a medias) y quita la columna.

Revision ID: 3010
Revises: 3009
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "3010"
down_revision: str | None = "3009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD = "status IN ('quarantined', 'accepted', 'rejected_type', 'rejected_virus', 'expired', 'error')"
NEW = "status IN ('receiving', 'quarantined', 'accepted', 'rejected_type', 'rejected_virus', 'expired', 'error')"


def upgrade() -> None:
    with op.batch_alter_table("uploads") as batch:
        batch.add_column(sa.Column("subpath", sa.String(length=512), server_default="", nullable=False))
        batch.drop_constraint(op.f("ck_uploads_status"), type_="check")
        batch.create_check_constraint(op.f("ck_uploads_status"), NEW)


def downgrade() -> None:
    op.execute("DELETE FROM uploads WHERE status = 'receiving'")
    with op.batch_alter_table("uploads") as batch:
        batch.drop_constraint(op.f("ck_uploads_status"), type_="check")
        batch.create_check_constraint(op.f("ck_uploads_status"), OLD)
        batch.drop_column("subpath")
