"""entity_translations — champs de section en listes

Revision ID: section_list_items
Revises: published_data_translations
Create Date: 2026-11-28

Le schema du catalogue (`section_types.translation_schema`) déclare des
champs `array` (`trust_bar.items`, `stats.items`, `values_grid.items`,
`interventions_compare.rows`). Le seed les stockait en **objet** indexé par
clé, ce qui affichait « 0/1 » dans l'éditeur. Le seed produit désormais des
listes d'objets portant un champ `key` ; cette reprise convertit les lignes
existantes, brouillon et version publiée séparément (aucun brouillon ne
remplace la version en ligne).
"""

import json
from typing import Any, Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "section_list_items"
down_revision: Union[str, Sequence[str], None] = "published_data_translations"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _as_list(value: dict[str, Any]) -> list[dict[str, Any]]:
    """`{onecca: {text: ...}}` → `[{key: onecca, text: ...}]`."""
    items: list[dict[str, Any]] = []
    for key, entry in value.items():
        item: dict[str, Any] = {"key": key}
        if isinstance(entry, dict):
            item.update(entry)
        else:
            item["value"] = entry
        items.append(item)
    return items


def _as_object(value: list[Any]) -> dict[str, Any]:
    """Retour : `[{key: onecca, text: ...}]` → `{onecca: {text: ...}}`."""
    result: dict[str, Any] = {}
    for index, entry in enumerate(value):
        if not isinstance(entry, dict):
            result[str(index)] = entry
            continue
        key = str(entry.get("key", index))
        result[key] = {name: item for name, item in entry.items() if name != "key"}
    return result


def _convert(reverse: bool) -> None:
    connection = op.get_bind()
    rows = connection.execute(
        sa.text(
            """
            SELECT t.id::text AS id,
                   t.data::text AS data,
                   t.published_data::text AS published_data,
                   st.translation_schema::text AS schema
            FROM entity_translations t
            JOIN page_sections ps ON ps.id = t.entity_id
            JOIN section_types st ON st.code = ps.section_type
            WHERE t.entity_type = 'page_section'
            """
        )
    ).all()

    for row in rows:
        schema = json.loads(row.schema)
        list_keys = [
            key
            for key, prop in (schema.get("properties") or {}).items()
            if prop.get("type") == "array"
        ]
        if not list_keys:
            continue

        data = json.loads(row.data)
        published = json.loads(row.published_data) if row.published_data else None
        changed = False
        for key in list_keys:
            if not reverse:
                if isinstance(data.get(key), dict):
                    data[key] = _as_list(data[key])
                    changed = True
                if published is not None and isinstance(published.get(key), dict):
                    published[key] = _as_list(published[key])
                    changed = True
            else:
                if isinstance(data.get(key), list):
                    data[key] = _as_object(data[key])
                    changed = True
                if published is not None and isinstance(published.get(key), list):
                    published[key] = _as_object(published[key])
                    changed = True

        if changed:
            connection.execute(
                sa.text(
                    """
                    UPDATE entity_translations
                    SET data = CAST(:data AS jsonb),
                        published_data = CAST(:published AS jsonb)
                    WHERE id = CAST(:id AS uuid)
                    """
                ),
                {
                    "id": row.id,
                    "data": json.dumps(data),
                    "published": json.dumps(published) if published is not None else None,
                },
            )


def upgrade() -> None:
    """Objet indexé → liste d'objets avec `key`."""
    _convert(reverse=False)


def downgrade() -> None:
    """Liste d'objets → objet indexé par `key`."""
    _convert(reverse=True)
