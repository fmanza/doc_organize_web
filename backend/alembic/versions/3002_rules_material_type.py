"""Propuesta de las reglas en el tipo de material (web 3.2.0, doc_organize 2.7.0).

``context_documents.rules_material_type`` y ``rules_material_type_confidence``: lo que asignaron las reglas en el tipo
de material aunque después lo sustituyera la IA (``ai_scope="all"``), como ``rules_domain`` en el dominio. Nulas en las
filas existentes hasta reconstruir el contexto. La bajada las borra.

Revision ID: 3002
Revises: 3001
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "3002"
down_revision: str | None = "3001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("context_documents") as batch:
        batch.add_column(sa.Column("rules_material_type", sa.String(length=128), nullable=True))
        batch.add_column(sa.Column("rules_material_type_confidence", sa.Float(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("context_documents") as batch:
        batch.drop_column("rules_material_type_confidence")
        batch.drop_column("rules_material_type")
