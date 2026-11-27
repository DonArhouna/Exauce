"""pages — revision optimiste, auteur de soumission, statuts du workflow

Revision ID: pages_revision_workflow
Revises: section_types_usage_editable
Create Date: 2026-11-26

Le contrat `slice/pages` exige :

- une colonne `revision` sur `pages`, renvoyee dans toute mutation et comparee
  pour renvoyer `409 CONFLICT` (verrou optimiste) ;
- `submitted_by`, pour interdire l'auto-approbation (`403
  AUTO_APPROVAL_FORBIDDEN`) ;
- les statuts `approved` et `archived` du workflow en quatre routes.

`stale` reste valable pour les autres tables (noeuds, publications) mais
n'est pas un statut de page dans le contrat : la contrainte de `pages` est
reconstruite sur les cinq valeurs du contrat.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

# revision identifiers, used by Alembic.
revision: str = "pages_revision_workflow"
down_revision: Union[str, Sequence[str], None] = "section_types_usage_editable"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_OLD_STATUSES = "'draft','in_review','published','stale'"
_NEW_STATUSES = "'draft','in_review','approved','published','archived'"


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "pages",
        sa.Column("revision", sa.Integer(), nullable=False, server_default=sa.text("0")),
    )
    op.add_column(
        "pages",
        sa.Column("submitted_by", UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_pages_submitted_by",
        "pages",
        "users",
        ["submitted_by"],
        ["id"],
        ondelete="SET NULL",
    )
    op.drop_constraint("ck_pages_status", "pages", type_="check")
    op.create_check_constraint("ck_pages_status", "pages", f"status IN ({_NEW_STATUSES})")


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint("ck_pages_status", "pages", type_="check")
    op.create_check_constraint("ck_pages_status", "pages", f"status IN ({_OLD_STATUSES})")
    op.drop_constraint("fk_pages_submitted_by", "pages", type_="foreignkey")
    op.drop_column("pages", "submitted_by")
    op.drop_column("pages", "revision")
