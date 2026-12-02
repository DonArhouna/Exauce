"""Publications publiques — catégorie hors référentiel (EF-105).

Une publication **publiée** dont la catégorie manque au référentiel reste
servie : `category_code` vaut `""`, `category_unknown` vaut `true` et un
avertissement nominatif est journalisé côté API. Aucune disparition
silencieuse : c'est au client d'appliquer son repli.

Sans PostgreSQL, ces tests sautent (skip).
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime

import pytest
from conftest import API_PREFIX
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core.config import get_settings
from app.models.content import Category, Publication
from app.models.i18n import EntityTranslation

PUBLICATIONS = f"{API_PREFIX}/publications"


@pytest.fixture()
async def session() -> AsyncIterator[AsyncSession]:
    """Session sur la base dev, commitée (le client HTTP lit une autre connexion)."""
    engine = create_async_engine(get_settings().database_url, pool_pre_ping=True)
    try:
        connection = await engine.connect()
    except Exception as exc:  # noqa: BLE001 — types d'erreur réseau variés
        await engine.dispose()
        pytest.skip(
            f"PostgreSQL injoignable ({exc.__class__.__name__}) — "
            "'docker compose up -d db' puis 'alembic upgrade head'"
        )
    sess = AsyncSession(bind=connection)
    created: list[uuid.UUID] = []
    sess.info["created"] = created
    try:
        yield sess
    finally:
        if created:
            await sess.rollback()
            await sess.execute(
                delete(EntityTranslation).where(
                    EntityTranslation.entity_type == "publication",
                    EntityTranslation.entity_id.in_(created),
                )
            )
            await sess.execute(delete(Publication).where(Publication.id.in_(created)))
            await sess.commit()
        await sess.close()
        await connection.close()
        await engine.dispose()


async def _publication(
    session: AsyncSession, *, category_code: str | None
) -> tuple[str, str, uuid.UUID]:
    """Crée une publication publiée FR+EN ; `category_code=None` la laisse sans catégorie."""
    suffix = uuid.uuid4().hex[:10]
    category_id = None
    if category_code is not None:
        category_id = (
            await session.execute(select(Category.id).where(Category.code == category_code))
        ).scalar_one()
    publication = Publication(
        source_key=f"public-test-{suffix}",
        status="published",
        published_at=datetime.now(UTC),
        category_id=category_id,
    )
    session.add(publication)
    await session.flush()
    slugs = {
        "fr": f"publication-test-fr-{suffix}",
        "en": f"publication-test-en-{suffix}",
    }
    for lang, slug in slugs.items():
        session.add(
            EntityTranslation(
                entity_type="publication",
                entity_id=publication.id,
                lang=lang,
                slug=slug,
                status="published",
                data={},
                published_data={
                    "title": f"Titre {lang}",
                    "excerpt": f"Résumé {lang}",
                    "body": f"Corps {lang}",
                },
            )
        )
    await session.flush()
    # Identifiant lu **avant** le commit : après, l'attribut est expiré et un
    # accès déclencherait une requête synchrone hors greenlet.
    publication_id = publication.id
    session.info["created"].append(publication_id)
    await session.commit()
    return slugs["fr"], slugs["en"], publication_id


async def test_publication_sans_categorie_reste_visible_et_signalee(
    client: TestClient,
    session: AsyncSession,
    caplog: pytest.LogCaptureFixture,
) -> None:
    slug_fr, slug_en, publication_id = await _publication(session, category_code=None)

    with caplog.at_level(logging.WARNING, logger="app.services.public_content"):
        listing = client.get(PUBLICATIONS, params={"lang": "fr", "limit": 100})
        detail = client.get(f"{PUBLICATIONS}/{slug_fr}", params={"lang": "fr"})

    assert listing.status_code == 200
    found = {item["slug"]: item for item in listing.json()["items"]}.get(slug_fr)
    assert found is not None, "publication sans catégorie écartée de la liste"
    assert found["category_code"] == ""
    assert found["category_unknown"] is True

    assert detail.status_code == 200
    assert detail.json()["category_unknown"] is True
    assert detail.json()["slug"] == slug_fr

    # L'avertissement nomme la publication : l'anomalie est corrigeable.
    warnings = [record for record in caplog.records if record.levelno == logging.WARNING]
    assert any(str(publication_id) in record.getMessage() for record in warnings), [
        record.getMessage() for record in warnings
    ]
    # Le slug EN de la même publication est servi par le même détail.
    assert client.get(f"{PUBLICATIONS}/{slug_en}", params={"lang": "en"}).status_code == 200


async def test_detail_lang_all_sert_les_deux_langues_en_une_requete(
    client: TestClient,
    session: AsyncSession,
) -> None:
    """`lang=all` : cartes par langue ; les champs scalaires restent la langue par défaut."""
    slug_fr, slug_en, _ = await _publication(session, category_code="audit")

    for slug in (slug_fr, slug_en):
        response = client.get(f"{PUBLICATIONS}/{slug}", params={"lang": "all"})
        assert response.status_code == 200, slug
        body = response.json()
        # Scalaire = langue par défaut, quel que soit le slug demandé.
        assert body["slug"] == slug_fr
        assert body["titles"] == {"fr": "Titre fr", "en": "Titre en"}
        assert body["slugs"] == {"fr": slug_fr, "en": slug_en}
        assert body["excerpts"] == {"fr": "Résumé fr", "en": "Résumé en"}
        assert body["bodies"]["en"] == "Corps en"
        assert body["authors"] == {}

    # Sans `all`, rien ne change pour un client existant : une langue, pas de
    # cartes — et le slug reste localisé (slug FR + `lang=en` → 404).
    single = client.get(f"{PUBLICATIONS}/{slug_en}", params={"lang": "en"})
    assert single.status_code == 200
    body = single.json()
    assert body["slug"] == slug_en
    assert body["title"] == "Titre en"
    assert body["body"]["value"] == "Corps en"
    assert "titles" not in body
    assert client.get(f"{PUBLICATIONS}/{slug_fr}", params={"lang": "en"}).status_code == 404


async def test_publication_categorisee_n_est_pas_signalee(
    client: TestClient,
    session: AsyncSession,
    caplog: pytest.LogCaptureFixture,
) -> None:
    slug_fr, _, publication_id = await _publication(session, category_code="governance")

    with caplog.at_level(logging.WARNING, logger="app.services.public_content"):
        listing = client.get(PUBLICATIONS, params={"lang": "fr", "limit": 100})

    assert listing.status_code == 200
    found = {item["slug"]: item for item in listing.json()["items"]}[slug_fr]
    assert found["category_code"] == "governance"
    assert found["category_unknown"] is False
    assert not [
        record
        for record in caplog.records
        if record.levelno == logging.WARNING and str(publication_id) in record.getMessage()
    ]
