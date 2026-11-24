"""section_types — usage et is_editable

Revision ID: section_types_usage_editable
Revises: partners_11th_page
Create Date: 2026-11-24

Le contrat `GET /admin/section-types` expose la page d'usage (doc 16 §3.4)
et un drapeau `editable` qui signale les types hors du périmètre d'édition
(repli lecture seule). Les deux valeurs viennent du seed, pas du code.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "section_types_usage_editable"
down_revision: Union[str, Sequence[str], None] = "partners_11th_page"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "section_types",
        sa.Column("usage", sa.String(length=120), nullable=False, server_default=""),
    )
    op.add_column(
        "section_types",
        sa.Column(
            "is_editable",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("section_types", "is_editable")
    op.drop_column("section_types", "usage")
