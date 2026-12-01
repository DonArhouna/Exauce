"""content_nodes — statut `archived` (suppression logique)

Revision ID: content_nodes_archived_status
Revises: editorial_workflow
Create Date: 2026-12-01

La suppression d'un nœud de l'arbre des services devient logique : le nœud
et sa descendance passent en `archived` au lieu d'être effacés. Ils
disparaissent du public, restent restaurables (`PATCH is_active`) et leurs
versions restent consultables. La contrainte de statut doit donc accepter
cette valeur.
"""

from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "content_nodes_archived_status"
down_revision: Union[str, Sequence[str], None] = "editorial_workflow"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.drop_constraint("ck_content_nodes_status", "content_nodes", type_="check")
    op.create_check_constraint(
        "ck_content_nodes_status",
        "content_nodes",
        "status IN ('draft','in_review','published','stale','archived')",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("UPDATE content_nodes SET status = 'draft' WHERE status = 'archived'")
    op.drop_constraint("ck_content_nodes_status", "content_nodes", type_="check")
    op.create_check_constraint(
        "ck_content_nodes_status",
        "content_nodes",
        "status IN ('draft','in_review','published','stale')",
    )
