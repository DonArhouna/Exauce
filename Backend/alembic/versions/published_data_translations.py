"""entity_translations — published_data (version publique figée)

Revision ID: published_data_translations
Revises: pages_revision_workflow
Create Date: 2026-11-28

Le public doit servir la dernière version **publiée** jusqu'à la
republication, jamais un brouillon ni une autre langue à la place. L'édition
continue d'écrire `data` (brouillon) ; la publication copie `data` dans
`published_data`, seule colonne lue par les routes publiques. La reprise
recopie les traductions déjà publiées pour que rien ne disparaisse.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "published_data_translations"
down_revision: Union[str, Sequence[str], None] = "pages_revision_workflow"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Ajoute la colonne et fige l'existant publié."""
    op.add_column(
        "entity_translations",
        sa.Column("published_data", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.execute(
        "UPDATE entity_translations SET published_data = data WHERE status = 'published'"
    )


def downgrade() -> None:
    """Retire la colonne (le public relit alors `data`)."""
    op.drop_column("entity_translations", "published_data")
