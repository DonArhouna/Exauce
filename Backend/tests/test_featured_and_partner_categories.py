"""À la une et catégories de partenaires — contrat M3.3.

- `featured` : au plus une publication marquée, lue dans un réglage unique ;
- `category` : servie avec le partenaire, hors liste fermée ignorée ;
- `GET /partner-categories` : une catégorie vide n'est jamais renvoyée.

Sans PostgreSQL, ces tests sautent (skip).
"""

from __future__ import annotations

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
from app.models.partners import Partner
from app.models.site import SiteSetting
from app.services import featured as featured_service

PUBLICATIONS = f"{API_PREFIX}/publications"
PARTNERS = f"{API_PREFIX}/partners"
CATEGORIES = f"{API_PREFIX}/partner-categories"


@pytest.fixture()
async def session() -> AsyncIterator[AsyncSession]:
    engine = create_async_engine(get_settings().database_url, pool_pre_ping=True)
    try:
        connection = await engine.connect()
    except Exception as exc:  # noqa: BLE001 — types d'erreur réseau variés
        await engine.dispose()
        pytest.skip(f"PostgreSQL injoignable ({exc.__class__.__name__})")
    sess = AsyncSession(bind=connection)
    created: dict[str, list[uuid.UUID]] = {"publication": [], "partner": []}
    sess.info["created"] = created
    try:
        yield sess
    finally:
        await sess.rollback()
        for entity_type, ids in created.items():
            if ids:
                await sess.execute(
                    delete(EntityTranslation).where(
                        EntityTranslation.entity_type == entity_type,
                        EntityTranslation.entity_id.in_(ids),
                    )
                )
        if created["publication"]:
            await sess.execute(
                delete(Publication).where(Publication.id.in_(created["publication"]))
            )
        if created["partner"]:
            await sess.execute(delete(Partner).where(Partner.id.in_(created["partner"])))
        await sess.commit()
        # Le réglage de une est global : on efface la ligne créée, pour ne pas
        # fausser les comptes du seed (parité des `site_settings`).
        await sess.execute(
            delete(SiteSetting).where(
                SiteSetting.group_key == featured_service.GROUP,
                SiteSetting.setting_key == featured_service.KEY,
            )
        )
        await sess.commit()
        await sess.close()
        await connection.close()
        await engine.dispose()


async def _publication(session: AsyncSession, *, source_key: str | None = None) -> uuid.UUID:
    category_id = (
        await session.execute(select(Category.id).where(Category.code == "audit"))
    ).scalar_one()
    publication = Publication(
        category_id=category_id,
        status="published",
        published_at=datetime.now(UTC),
        source_key=source_key,
    )
    session.add(publication)
    await session.flush()
    publication_id = publication.id
    session.info["created"]["publication"].append(publication_id)
    for lang, slug in (
        ("fr", f"une-{publication_id.hex[:8]}"),
        ("en", f"front-{publication_id.hex[:8]}"),
    ):
        session.add(
            EntityTranslation(
                entity_type="publication",
                entity_id=publication_id,
                lang=lang,
                slug=slug,
                status="published",
                data={"title": f"Titre {lang}", "excerpt": f"Résumé {lang}"},
                published_data={"title": f"Titre {lang}", "excerpt": f"Résumé {lang}"},
            )
        )
    await session.commit()
    return publication_id


async def _partner(session: AsyncSession, *, category: str | None) -> uuid.UUID:
    partner = Partner(
        source_key=f"partner-{uuid.uuid4().hex[:8]}",
        name="Partenaire test",
        status="published",
        revision=0,
        position=99,
        is_active=True,
    )
    session.add(partner)
    await session.flush()
    partner_id = partner.id
    session.info["created"]["partner"].append(partner_id)
    for lang in ("fr", "en"):
        data = {"name": f"Partenaire {lang}", "description": None}
        if category is not None:
            data["category"] = category
        session.add(
            EntityTranslation(
                entity_type="partner",
                entity_id=partner_id,
                lang=lang,
                slug=f"partenaire-{partner_id.hex[:8]}-{lang}",
                status="published",
                data=data,
                published_data=dict(data),
            )
        )
    await session.commit()
    return partner_id


async def test_featured_une_seule_publication_et_lecture_publique(
    client: TestClient,
    session: AsyncSession,
) -> None:
    first = await _publication(session)
    second = await _publication(session)

    await featured_service.set_featured(session, first)
    await featured_service.set_featured(session, second)
    await session.commit()

    listing = client.get(PUBLICATIONS, params={"lang": "fr", "limit": 100})
    assert listing.status_code == 200
    flagged = [item["id"] for item in listing.json()["items"] if item["featured"]]
    assert flagged == [str(second)]
    # Le réglage ne garde qu'une valeur : l'unicité est structurelle.
    assert await featured_service.featured_publication_id(session) == second


async def test_partner_category_et_categories_representees(
    client: TestClient,
    session: AsyncSession,
) -> None:
    await _partner(session, category="audit")
    await _partner(session, category="training")
    # Catégorie hors liste fermée : ignorée, partenaire toujours visible.
    await _partner(session, category="inconnue")

    listing = client.get(PARTNERS, params={"lang": "fr"})
    assert listing.status_code == 200
    served = {item["category"] for item in listing.json()["items"]}
    assert {"audit", "training"} <= served
    assert "inconnue" not in served

    categories = client.get(CATEGORIES)
    assert categories.status_code == 200
    items = {item["code"]: item["count"] for item in categories.json()["items"]}
    assert items.get("audit", 0) >= 1
    assert items.get("training", 0) >= 1
    # Une catégorie sans partenaire n'est jamais proposée.
    assert "technology" not in items
    assert all(count >= 1 for count in items.values())
