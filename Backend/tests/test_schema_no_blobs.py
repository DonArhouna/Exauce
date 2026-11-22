"""Garde de schéma : aucun binaire en base (règle média, note 2026-11-20).

Les médias ne sont **jamais** stockés dans PostgreSQL : seuls le chemin
relatif (`storage_key`) et les métadonnées (SHA-256, dimensions, durée, MIME)
le sont. Cette garde échoue si une colonne `bytea`/`LargeBinary` apparaît.
"""

from __future__ import annotations

from sqlalchemy import LargeBinary
from sqlalchemy.dialects.postgresql import BYTEA

import app.models  # noqa: F401  — enregistre toutes les tables dans `Base.metadata`
from app.models.base import Base


def test_no_binary_columns_in_schema() -> None:
    """Aucune colonne binaire : un ajout de `bytea` casse ce test."""
    offenders: list[str] = []
    for table in Base.metadata.sorted_tables:
        for column in table.columns:
            column_type = column.type
            if isinstance(column_type, (LargeBinary, BYTEA)) or (
                column_type.__class__.__name__.upper() == "BYTEA"
            ):
                offenders.append(f"{table.name}.{column.name}")
    assert not offenders, f"colonnes binaires interdites : {offenders}"


def test_media_tables_only_store_paths_and_metadata() -> None:
    """Les tables média n'exposent que des chemins/metadonnées, jamais de blob."""
    media_columns = {
        column.name
        for table in Base.metadata.sorted_tables
        if table.name in {"medias", "media_variants"}
        for column in table.columns
    }
    assert "storage_key" in media_columns
    assert "checksum" in media_columns
