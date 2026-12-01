"""Statut d'avant archivage des nœuds de l'arbre.

La suppression logique (`status = 'archived'`) doit être réversible dans l'état
exact d'avant : brouillon reste brouillon, publié redevient publié. La colonne
retient ce statut le temps de l'archivage ; la restauration la relit puis
l'efface.

Revision ID: content_nodes_archived_from
Revises: content_nodes_archived_status
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "content_nodes_archived_from"
down_revision = "content_nodes_archived_status"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "content_nodes",
        sa.Column("archived_from_status", sa.String(length=16), nullable=True),
    )
    op.create_check_constraint(
        "ck_content_nodes_archived_from_status",
        "content_nodes",
        "archived_from_status IS NULL OR archived_from_status IN "
        "('draft','in_review','approved','published','stale')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_content_nodes_archived_from_status", "content_nodes", type_="check")
    op.drop_column("content_nodes", "archived_from_status")
