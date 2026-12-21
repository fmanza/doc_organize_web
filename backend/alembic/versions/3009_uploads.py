"""Subida de documentos desde el navegador (web 3.17).

- ``locations.uploads_allowed``: la ubicación admite subidas (lo activa un administrador; solo con ``rw``).
- ``uploads``: un fichero subido, su estado (cuarentena, aceptado, rechazado…) y dónde quedó publicado.

La bajada quita la tabla y la columna: lo ya publicado sigue en la carpeta de subidas como cualquier fichero. Es el paso
de vuelta atrás del despliegue reversible (``docs/guides/despliegue.md``).

Revision ID: 3009
Revises: 3008
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "3009"
down_revision: str | None = "3008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("locations") as batch:
        batch.add_column(sa.Column("uploads_allowed", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.create_table(
        "uploads",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("batch_id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("folder", sa.String(length=4096), nullable=False),
        sa.Column("original_name", sa.String(length=255), nullable=False),
        sa.Column("published_name", sa.String(length=512), nullable=True),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("detected_type", sa.String(length=16), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("reason", sa.String(length=128), nullable=True),
        sa.Column("scan_after", sa.Boolean(), nullable=False),
        sa.Column("run_id", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("checked_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint(
            "status IN ('quarantined', 'accepted', 'rejected_type', 'rejected_virus', 'expired', 'error')",
            name=op.f("ck_uploads_status"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_uploads_project_id_projects"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_uploads_user_id_users"), ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["run_id"], ["runs.id"], name=op.f("fk_uploads_run_id_runs"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_uploads")),
    )
    op.create_index("ix_uploads_project_created", "uploads", ["project_id", "created_at"])
    op.create_index("ix_uploads_user_created", "uploads", ["user_id", "created_at"])
    op.create_index("ix_uploads_batch", "uploads", ["batch_id"])


def downgrade() -> None:
    op.drop_index("ix_uploads_batch", table_name="uploads")
    op.drop_index("ix_uploads_user_created", table_name="uploads")
    op.drop_index("ix_uploads_project_created", table_name="uploads")
    op.drop_table("uploads")
    with op.batch_alter_table("locations") as batch:
        batch.drop_column("uploads_allowed")
