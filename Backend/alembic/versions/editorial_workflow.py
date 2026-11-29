"""Workflow éditorial — partenaires, secteurs, types d'intervention

Revision ID: editorial_workflow
Revises: section_list_items
Create Date: 2026-11-29

Décision du 2026-11-29 : seuls les modules réservés à `admin` (bureaux,
équipe) publient immédiatement. Partenaires, secteurs et types d'intervention
relèvent du module `pages` (l'éditeur écrit, le relecteur approuve, l'admin
publie) : ils portent donc le même état que les pages.

Les lignes existantes sont marquées `published` : elles ont déjà
`published_data` (le public les lit). Les nouvelles lignes naissent `draft`.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "editorial_workflow"
down_revision: str | Sequence[str] | None = "section_list_items"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("partners", "sectors", "intervention_types")
STATUSES = "('draft','in_review','approved','published')"


def upgrade() -> None:
    for table in TABLES:
        op.add_column(
            table,
            sa.Column(
                "status",
                sa.String(length=16),
                nullable=False,
                server_default="draft",
            ),
        )
        op.add_column(
            table,
            sa.Column(
                "revision",
                sa.Integer(),
                nullable=False,
                server_default="0",
            ),
        )
        op.add_column(
            table,
            sa.Column(
                "submitted_by",
                postgresql.UUID(as_uuid=True),
                sa.ForeignKey("users.id", ondelete="SET NULL"),
                nullable=True,
            ),
        )
        op.create_check_constraint(f"ck_{table}_status", table, f"status IN {STATUSES}")
        # Ces lignes ont déjà une version publiée : les déclarer `draft`
        # couperait le site public jusqu'à une republication manuelle.
        op.execute(f"UPDATE {table} SET status = 'published'")


def downgrade() -> None:
    for table in TABLES:
        op.drop_constraint(f"ck_{table}_status", table, type_="check")
        op.drop_column(table, "submitted_by")
        op.drop_column(table, "revision")
        op.drop_column(table, "status")
