"""Tests publics `/pages/{key}` et `/partners` (EF-107).

Couvre : page inconnue (`404 CONTENT_NOT_FOUND`), champs bilingues et repli
explicite (`is_fallback`), données de section par langue, langue inconnue
(`422 UNKNOWN_LANG`), et partenaires actifs triés par position.

Les tests de fuite vérifient la règle du 2026-11-28 : le public ne voit que
le **contenu publié**, langue par langue — titre, SEO, slugs et sections.
Un `draft` ne remplace jamais une traduction absente.
"""

from __future__ import annotations

from conftest import API_PREFIX
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.i18n import EntityTranslation
from app.models.partners import Partner

PAGES = f"{API_PREFIX}/pages"
PARTNERS = f"{API_PREFIX}/partners"


def test_page_unknown(client: TestClient, auth_env) -> None:  # noqa: ANN001
    response = client.get(f"{PAGES}/page-qui-nexiste-pas")
    assert response.status_code == 404
    assert response.json()["code"] == "CONTENT_NOT_FOUND"


def test_page_content_by_language(client: TestClient, temp_page) -> None:  # noqa: ANN001
    response = client.get(f"{PAGES}/{temp_page['key']}", params={"lang": "fr"})
    assert response.status_code == 200
    body = response.json()
    assert body["page_key"] == temp_page["key"]
    assert body["title"] == {"value": "Titre fr", "is_fallback": False}
    assert body["titles"] == {"fr": "Titre fr", "en": "Titre en"}
    assert body["slugs"] == {
        "fr": f"{temp_page['key']}-fr",
        "en": f"{temp_page['key']}-en",
    }
    assert body["section_count"] == 2
    assert all(set(section["data"]) == {"fr", "en"} for section in body["sections"])
    assert body["sections"][0]["data"]["en"]["title"] == "Section hero en"


async def test_page_fallback_when_language_not_published(
    client: TestClient,
    temp_page,  # noqa: ANN001
) -> None:
    session: AsyncSession = temp_page["session"]
    await session.execute(
        update(EntityTranslation)
        .where(
            EntityTranslation.entity_type == "page",
            EntityTranslation.entity_id == temp_page["id"],
            EntityTranslation.lang == "en",
        )
        # Jamais publiée dans cette langue : aucun `published_data`.
        .values(status="draft", published_data=None)
    )
    await session.commit()

    response = client.get(f"{PAGES}/{temp_page['key']}", params={"lang": "en"})
    assert response.status_code == 200
    body = response.json()
    assert body["title"] == {"value": "Titre fr", "is_fallback": True}
    # Aucune trace du brouillon EN dans les cartes de traduction.
    for key in ("titles", "slugs", "nav_label", "intro", "seo_title", "seo_description"):
        assert "en" not in body[key], f"brouillon EN exposé dans {key}"


async def test_page_section_draft_is_never_public(
    client: TestClient,
    temp_page,  # noqa: ANN001
) -> None:
    """Section EN en brouillon : non rendue ; section entièrement brouillon : absente."""
    session: AsyncSession = temp_page["session"]
    partially_draft, fully_draft = temp_page["section_ids"]
    await session.execute(
        update(EntityTranslation)
        .where(
            EntityTranslation.entity_type == "page_section",
            EntityTranslation.entity_id == partially_draft,
            EntityTranslation.lang == "en",
        )
        .values(status="draft", published_data=None)
    )
    await session.execute(
        update(EntityTranslation)
        .where(
            EntityTranslation.entity_type == "page_section",
            EntityTranslation.entity_id == fully_draft,
        )
        .values(status="draft", published_data=None)
    )
    await session.commit()

    body = client.get(f"{PAGES}/{temp_page['key']}", params={"lang": "en"}).json()
    assert body["section_count"] == 1
    assert [section["section_type"] for section in body["sections"]] == ["hero"]
    assert set(body["sections"][0]["data"]) == {"fr"}


async def test_page_without_published_translation_is_404(
    client: TestClient,
    temp_page,  # noqa: ANN001
) -> None:
    """Page entièrement en brouillon : elle n'existe pas côté public."""
    session: AsyncSession = temp_page["session"]
    await session.execute(
        update(EntityTranslation)
        .where(
            EntityTranslation.entity_type == "page",
            EntityTranslation.entity_id == temp_page["id"],
        )
        .values(status="draft", published_data=None)
    )
    await session.commit()

    response = client.get(f"{PAGES}/{temp_page['key']}", params={"lang": "fr"})
    assert response.status_code == 404
    assert response.json()["code"] == "CONTENT_NOT_FOUND"


async def test_edited_language_serves_its_last_published_version(
    client: TestClient,
    temp_page,  # noqa: ANN001
) -> None:
    """Édition EN en brouillon : le public EN garde la version publiée EN.

    Il ne bascule pas sur le FR : une langue déjà publiée ne se remplace
    jamais par une autre, seule sa dernière version publiée est servie.
    """
    session: AsyncSession = temp_page["session"]
    await session.execute(
        update(EntityTranslation)
        .where(
            EntityTranslation.entity_type == "page",
            EntityTranslation.entity_id == temp_page["id"],
            EntityTranslation.lang == "en",
        )
        .values(status="draft", data={"title": "Brouillon EN", "seo_title": "SEO brouillon"})
    )
    await session.commit()

    body = client.get(f"{PAGES}/{temp_page['key']}", params={"lang": "en"}).json()
    assert body["title"] == {"value": "Titre en", "is_fallback": False}
    assert body["titles"] == {"fr": "Titre fr", "en": "Titre en"}
    assert "Brouillon EN" not in str(body)


def test_page_unknown_language(client: TestClient, temp_page) -> None:  # noqa: ANN001
    response = client.get(f"{PAGES}/{temp_page['key']}", params={"lang": "de"})
    assert response.status_code == 422
    assert response.json()["code"] == "UNKNOWN_LANG"


async def test_partners_order_and_fallback(client: TestClient, auth_env) -> None:  # noqa: ANN001
    session: AsyncSession = auth_env["session"]
    expected = list(
        (
            await session.execute(
                select(Partner.id, Partner.position)
                .where(Partner.is_active.is_(True))
                .order_by(Partner.position, Partner.source_key)
            )
        ).all()
    )
    assert expected

    response = client.get(PARTNERS, params={"lang": "fr"})
    assert response.status_code == 200
    items = response.json()["items"]
    assert [item["id"] for item in items] == [str(partner_id) for partner_id, _ in expected]
    assert all(item["is_active"] for item in items)
    assert all(isinstance(item["is_fallback"], bool) for item in items)
    assert all(set(item["translations"]) <= {"fr", "en"} for item in items)
    assert "_selected" not in items[0]


def test_partners_unknown_language(client: TestClient, auth_env) -> None:  # noqa: ANN001
    response = client.get(PARTNERS, params={"lang": "de"})
    assert response.status_code == 422
    assert response.json()["code"] == "UNKNOWN_LANG"


async def test_partners_draft_translation_is_never_public(
    client: TestClient,
    auth_env,  # noqa: ANN001
) -> None:
    """Partenaire sans traduction publiée : absent ; langue en brouillon : masquée."""
    session: AsyncSession = auth_env["session"]
    partners = list(
        (
            await session.execute(
                select(Partner).order_by(Partner.position, Partner.source_key).limit(2)
            )
        ).scalars()
    )
    assert len(partners) == 2, "le seed doit fournir au moins deux partenaires"
    unpublishable, partial = partners
    previous = list(
        (
            await session.execute(
                select(
                    EntityTranslation.id,
                    EntityTranslation.status,
                    EntityTranslation.published_data,
                ).where(
                    EntityTranslation.entity_type == "partner",
                    EntityTranslation.entity_id.in_([unpublishable.id, partial.id]),
                )
            )
        ).all()
    )
    try:
        await session.execute(
            update(EntityTranslation)
            .where(
                EntityTranslation.entity_type == "partner",
                EntityTranslation.entity_id == unpublishable.id,
            )
            .values(status="draft", published_data=None)
        )
        await session.execute(
            update(EntityTranslation)
            .where(
                EntityTranslation.entity_type == "partner",
                EntityTranslation.entity_id == partial.id,
                EntityTranslation.lang == "en",
            )
            .values(status="draft", published_data=None)
        )
        await session.commit()

        body = client.get(PARTNERS, params={"lang": "en"}).json()
        ids = [item["id"] for item in body["items"]]
        assert str(unpublishable.id) not in ids
        item = next(item for item in body["items"] if item["id"] == str(partial.id))
        assert set(item["translations"]) == {"fr"}
        assert item["is_fallback"] is True
    finally:
        # Le seed est partagé par la base de dev : on rétablit les statuts.
        for translation_id, status, published_data in previous:
            await session.execute(
                update(EntityTranslation)
                .where(EntityTranslation.id == translation_id)
                .values(status=status, published_data=published_data)
            )
        await session.commit()
