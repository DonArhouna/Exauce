"""Tests publics `/pages/{key}` et `/partners` (EF-107).

Couvre : page inconnue (`404 CONTENT_NOT_FOUND`), champs bilingues et repli
explicite (`is_fallback`), données de section par langue, langue inconnue
(`422 UNKNOWN_LANG`), et partenaires actifs triés par position.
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
        .values(status="draft")
    )
    await session.commit()

    response = client.get(f"{PAGES}/{temp_page['key']}", params={"lang": "en"})
    assert response.status_code == 200
    body = response.json()
    assert body["title"] == {"value": "Titre fr", "is_fallback": True}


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
