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
from datetime import UTC, datetime, timedelta

import pytest
from conftest import API_PREFIX
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core import config
from app.core.config import Settings, get_settings
from app.models.content import Category, Publication
from app.models.i18n import EntityTranslation
from app.models.site import SiteSetting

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
    session: AsyncSession,
    *,
    category_code: str | None,
    status: str = "published",
    source_key: str | None = None,
    published_at: datetime | None = None,
) -> tuple[str, str, uuid.UUID]:
    """Crée une publication FR+EN ; `category_code=None` la laisse sans catégorie."""
    suffix = uuid.uuid4().hex[:10]
    category_id = None
    if category_code is not None:
        category_id = (
            await session.execute(select(Category.id).where(Category.code == category_code))
        ).scalar_one()
    publication = Publication(
        source_key=source_key or f"public-test-{suffix}",
        status=status,
        published_at=published_at or datetime.now(UTC),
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


async def test_liste_sert_les_slugs_et_ecarte_les_demonstrations(
    client: TestClient,
    session: AsyncSession,
) -> None:
    """La liste porte les slugs par langue et ne sert jamais une démonstration.

    Les publications `pub-*` ne sont servies qu'en développement, quand le
    réglage `features.demo_content` est actif (seed `--with-demo`). Ici il est
    désactivé : le préfixe suffit à les écarter.
    """
    flag = (
        await session.execute(
            select(SiteSetting).where(
                SiteSetting.group_key == "features",
                SiteSetting.setting_key == "demo_content",
            )
        )
    ).scalar_one_or_none()
    if flag is None:
        flag = SiteSetting(group_key="features", setting_key="demo_content", value={"value": False})
        session.add(flag)
    previous = flag.value
    flag.value = {"value": False}
    await session.commit()

    slug_fr, slug_en, _ = await _publication(session, category_code="legal")
    demo_slug, _, _ = await _publication(
        session, category_code="legal", source_key=f"pub-{uuid.uuid4().hex[:8]}"
    )

    listing = client.get(PUBLICATIONS, params={"lang": "fr", "limit": 100})
    assert listing.status_code == 200
    items = {item["slug"]: item for item in listing.json()["items"]}
    assert items[slug_fr]["slugs"]["fr"] == slug_fr
    assert items[slug_fr]["slugs"]["en"] == slug_en
    # Une publication de démonstration publiée par erreur ne fuit pas.
    assert demo_slug not in items
    assert client.get(f"{PUBLICATIONS}/{demo_slug}", params={"lang": "fr"}).status_code == 404

    flag.value = previous
    await session.commit()


async def test_related_limite_aux_publiees_de_meme_categorie(
    client: TestClient,
    session: AsyncSession,
) -> None:
    """`related` : 3 publiées de la même catégorie, hors courante, brouillon et démo."""
    slug_fr, slug_en, current_id = await _publication(session, category_code="audit")
    # Dates futures : les 4 sœurs passent devant toute donnée déjà en base, donc
    # l'ordre des liées ne dépend pas du contenu de la base de dev.
    now = datetime.now(UTC)
    siblings = [
        await _publication(
            session, category_code="audit", published_at=now + timedelta(days=offset)
        )
        for offset in range(1, 5)
    ]
    _, _, other_id = await _publication(
        session, category_code="finance", published_at=now + timedelta(days=5)
    )
    _, _, draft_id = await _publication(session, category_code="audit", status="draft")
    _, _, demo_id = await _publication(
        session, category_code="audit", source_key=f"pub-{uuid.uuid4().hex[:8]}"
    )

    response = client.get(f"{PUBLICATIONS}/{slug_fr}", params={"lang": "all"})
    assert response.status_code == 200
    related = response.json()["related"]
    ids = {item["id"] for item in related}

    assert len(related) == 3
    assert current_id not in ids
    assert other_id not in ids and draft_id not in ids and demo_id not in ids
    # Les 3 plus récentes, de la plus récente à la plus ancienne : la 4e sœur
    # est écartée par la limite.
    newest = [str(siblings[index][2]) for index in (3, 2, 1)]
    assert ids == set(newest)
    assert [item["id"] for item in related] == newest
    for item in related:
        assert item["category_code"] == "audit"
        assert item["slugs"]["fr"] and item["slugs"]["en"]
        # Cartes par langue : le bloc lié reste lisible en FR comme en EN.
        assert item["titles"]["fr"].startswith("Titre fr")
        assert item["titles"]["en"].startswith("Titre en")
        assert item["excerpts"]["en"].startswith("Résumé en")

    # Détail anglais : les liens liées pointent vers les slugs de cette langue.
    english = client.get(f"{PUBLICATIONS}/{slug_en}", params={"lang": "en"})
    assert english.status_code == 200
    assert english.json()["slug"] == slug_en
    assert len(english.json()["related"]) == 3


async def test_related_vide_sans_categorie_connue(
    client: TestClient,
    session: AsyncSession,
) -> None:
    """Une catégorie inconnue n'a pas de liées : la section disparaît, sans erreur."""
    slug_fr, _, _ = await _publication(session, category_code=None)

    response = client.get(f"{PUBLICATIONS}/{slug_fr}", params={"lang": "fr"})
    assert response.status_code == 200
    assert response.json()["related"] == []


async def test_demonstration_publiee_jamais_servie_en_production(
    client: TestClient,
    session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`EXAUCE_ENV=production` : une démo publiée par erreur reste invisible.

    Le filtre `source_key NOT LIKE 'pub-%'` est **inconditionnel** : il ne dépend
    ni de l'environnement, ni des options de seed. Ce test le fige sous un objet
    de configuration de production (secrets réels, base non-dev), pour qu'une
    régression du filtre échoue ici plutôt qu'en ligne — liste, détail,
    `related` et recherche compris.
    """
    production = Settings(
        env="production",
        secret_key="production-secret-not-a-dev-value-0123456789",
        invitation_secret_key="production-invitation-secret-0123456789",
        database_url="postgresql+asyncpg://exauce:production-password@db.example.com:5432/exauce",
    )
    assert production.is_production
    monkeypatch.setattr(config, "get_settings", lambda: production)

    # Dates futures : l'ordre ne dépend pas du contenu de la base de dev, et la
    # démo sortirait en tête si le filtre cédait.
    now = datetime.now(UTC)
    demo_fr, _, demo_id = await _publication(
        session,
        category_code="audit",
        source_key=f"pub-{uuid.uuid4().hex[:8]}",
        published_at=now + timedelta(days=3),
    )
    real_fr, _, real_id = await _publication(
        session, category_code="audit", published_at=now + timedelta(days=2)
    )
    current_fr, _, _ = await _publication(
        session, category_code="audit", published_at=now + timedelta(days=1)
    )

    listing = client.get(PUBLICATIONS, params={"lang": "fr", "limit": 100})
    assert listing.status_code == 200
    items = {item["id"]: item for item in listing.json()["items"]}
    assert str(real_id) in items
    assert str(demo_id) not in items
    assert demo_fr not in {item["slug"] for item in items.values()}

    # Détail : la démo n'est pas résolvable, même en connaissant son slug.
    assert client.get(f"{PUBLICATIONS}/{demo_fr}", params={"lang": "fr"}).status_code == 404

    # Liées : la démo de la même catégorie ne remplace pas une vraie publication.
    detail = client.get(f"{PUBLICATIONS}/{current_fr}", params={"lang": "fr"})
    assert detail.status_code == 200
    related_ids = [item["id"] for item in detail.json()["related"]]
    assert str(demo_id) not in related_ids
    assert str(real_id) in related_ids

    # Recherche : aucun résultat ne pointe vers la démo.
    found = client.get(f"{API_PREFIX}/search", params={"q": "Titre", "lang": "fr"})
    assert found.status_code == 200
    assert str(demo_id) not in {
        str(hit["entity_id"])
        for hit in found.json()["results"]
        if hit["entity_type"] == "publication"
    }
