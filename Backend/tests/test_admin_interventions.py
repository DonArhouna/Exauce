"""Tests `/admin/intervention-types` — workflow éditorial.

Liste fermée : l'ordre et les textes sont modifiables, pas la création. Le
public ne lit que `published_data`. La ligne du seed est restaurée à
l'identique à la fin de chaque test.
"""

from __future__ import annotations

from typing import Any

from conftest import API_PREFIX, login_admin
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.models.content import InterventionType
from app.models.i18n import EntityTranslation

INTERVENTIONS = f"{API_PREFIX}/admin/intervention-types"
PUBLIC = f"{API_PREFIX}/intervention-types"
ROOT = "auth-root@exauceac.com"
EDITOR = "auth-editor@exauceac.com"
REVIEWER = "auth-reviewer@exauceac.com"


def _csrf(client: TestClient) -> dict[str, str]:
    return {"X-CSRF-Token": client.cookies["csrf_token"]}


def _item(client: TestClient, code: str = "recurrentes") -> dict[str, Any]:
    return next(item for item in client.get(INTERVENTIONS).json() if item["code"] == code)


def _public_title(client: TestClient, code: str, lang: str = "fr") -> str | None:
    return next(
        (
            item["title"]
            for item in client.get(f"{PUBLIC}?lang={lang}").json()
            if item["code"] == code
        ),
        None,
    )


def _transition(client: TestClient, item_id: str, action: str, revision: int, **extra: Any):
    return client.post(
        f"{INTERVENTIONS}/{item_id}/{action}",
        json={"revision": revision, **extra},
        headers=_csrf(client),
    )


async def _snapshot(session, code: str) -> dict[str, Any]:  # noqa: ANN001
    item = (
        await session.execute(select(InterventionType).where(InterventionType.code == code))
    ).scalar_one()
    rows = list(
        (
            await session.execute(
                select(EntityTranslation).where(
                    EntityTranslation.entity_type == "interventiontype",
                    EntityTranslation.entity_id == item.id,
                )
            )
        ).scalars()
    )
    await session.refresh(item)
    for row in rows:
        await session.refresh(row)
    return {
        "item": item,
        "sort_order": item.sort_order,
        "status": item.status,
        "revision": item.revision,
        "submitted_by": item.submitted_by,
        "rows": [(row, dict(row.data), dict(row.published_data or {})) for row in rows],
    }


async def _restore(session, snapshot: dict[str, Any]) -> None:  # noqa: ANN001
    item = snapshot["item"]
    # Les requêtes HTTP ont écrit entre-temps : sans rafraîchissement, SQLAlchemy
    # ne verrait aucun changement et n'émettrait aucun UPDATE.
    await session.refresh(item)
    item.sort_order = snapshot["sort_order"]
    item.status = snapshot["status"]
    item.revision = snapshot["revision"]
    item.submitted_by = snapshot["submitted_by"]
    for row, data, published in snapshot["rows"]:
        await session.refresh(row)
        row.data = data
        row.published_data = published or None
        row.status = "published" if published else "draft"
    await session.commit()


def test_interventions_require_session(client: TestClient) -> None:
    assert client.get(INTERVENTIONS).status_code == 401


async def test_draft_then_publish_round_trip(client: TestClient, auth_env) -> None:  # noqa: ANN001
    session = auth_env["session"]
    snapshot = await _snapshot(session, "recurrentes")
    original = _public_title(client, "recurrentes")
    assert original

    try:
        login_admin(client, EDITOR)
        item = _item(client, "recurrentes")
        saved = client.patch(
            f"{INTERVENTIONS}/{item['id']}",
            json={
                "sort_order": item["sort_order"],
                "translations": {"fr": {"title": "Récurrentes (brouillon)"}},
            },
            headers=_csrf(client),
        )
        assert saved.status_code == 200, saved.text
        assert saved.json()["status"] == "draft"
        assert _public_title(client, "recurrentes") == original

        submitted = _transition(client, item["id"], "submit-review", saved.json()["revision"])
        assert submitted.status_code == 200, submitted.text

        login_admin(client, REVIEWER)
        approved = _transition(client, item["id"], "approve", submitted.json()["revision"])
        assert approved.status_code == 200, approved.text

        refused = _transition(client, item["id"], "publish", approved.json()["revision"])
        assert refused.status_code == 403
        assert refused.json()["code"] == "FORBIDDEN"

        login_admin(client, ROOT)
        published = _transition(client, item["id"], "publish", approved.json()["revision"])
        assert published.status_code == 200, published.text
        assert _public_title(client, "recurrentes") == "Récurrentes (brouillon)"

        # Liste fermée : pas de création.
        assert client.post(INTERVENTIONS, json={}, headers=_csrf(client)).status_code == 405
    finally:
        await _restore(session, snapshot)

    assert _public_title(client, "recurrentes") == original


async def test_both_languages_are_editable(client: TestClient, auth_env) -> None:  # noqa: ANN001
    session = auth_env["session"]
    snapshot = await _snapshot(session, "recurrentes")
    login_admin(client, EDITOR)

    try:
        item = _item(client, "recurrentes")
        saved = client.patch(
            f"{INTERVENTIONS}/{item['id']}",
            json={
                "translations": {
                    "fr": {"title": "FR test", "intro": "Intro FR"},
                    "en": {"title": "EN test", "intro": "Intro EN"},
                }
            },
            headers=_csrf(client),
        )
        assert saved.status_code == 200, saved.text
        body = saved.json()["translations"]
        assert body["fr"]["title"] == "FR test"
        assert body["en"]["title"] == "EN test"
    finally:
        await _restore(session, snapshot)

    login_admin(client, ROOT)
    assert _item(client, "recurrentes")["status"] == "published"
