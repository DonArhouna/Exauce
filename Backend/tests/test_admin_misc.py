"""Tests audit, notifications, recherche — `/admin/audit`, `/admin/notifications`,
`/admin/search`.

Audit : lecture paginée + filtre `entity_type`, entrées écrites par les
mutations, bornes `limit`/`offset`. Notifications : périmètre per-user,
marque-lecture idempotente, 404 hors périmètre. Recherche : stub v1
(`not_implemented`), 403 pour l'admin (pas de `pages:view`), 200 éditeur.
"""

from __future__ import annotations

import uuid

from conftest import API_PREFIX, login_admin
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.leads import Notification

ADMIN = "auth-manager@exauceac.com"
EDITOR = "auth-editor@exauceac.com"

AUDIT = f"{API_PREFIX}/admin/audit"
NOTIFICATIONS = f"{API_PREFIX}/admin/notifications"
SEARCH = f"{API_PREFIX}/admin/search"


# ------------------------------------------------------------------- audit ---


async def test_audit_requires_session(client: TestClient) -> None:
    assert client.get(AUDIT).status_code == 401


async def test_audit_requires_permission(client: TestClient, auth_env) -> None:  # noqa: ANN001
    login_admin(client, EDITOR)
    assert client.get(AUDIT).status_code == 403


async def test_audit_lists_written_entries(client: TestClient, auth_env) -> None:  # noqa: ANN001
    csrf = login_admin(client, ADMIN)
    headers = {"X-CSRF-Token": csrf}
    original = client.get(f"{API_PREFIX}/admin/settings/identity").json()["settings"]
    try:
        # Une mutation auditable d'abord (settings.update).
        put = client.put(
            f"{API_PREFIX}/admin/settings/identity",
            json={"legal_name": "EXAUCE Audit & Conseils"},
            headers=headers,
        )
        assert put.status_code == 200

        response = client.get(AUDIT)
        assert response.status_code == 200
        body = response.json()
        assert body["total"] >= 1
        settings_entries = [
            entry for entry in body["items"] if entry["action"] == "settings.update"
        ]
        assert settings_entries, "l'entrée settings.update doit figurer"
        entry = settings_entries[0]
        assert entry["actor_type"] == "user"
        assert entry["actor_name"] == "Compte auth-manager"
        assert entry["entity_type"] == "settings"

        # Filtre entity_type.
        filtered = client.get(AUDIT, params={"entity_type": "settings"})
        assert filtered.status_code == 200
        assert all(row["entity_type"] == "settings" for row in filtered.json()["items"])

        # Tri descendant : la première entrée est la plus récente.
        at_list = [row["at"] for row in body["items"]]
        assert at_list == sorted(at_list, reverse=True)
    finally:
        client.put(
            f"{API_PREFIX}/admin/settings/identity", json=original, headers=headers
        )


async def test_audit_pagination_bounds(client: TestClient, auth_env) -> None:  # noqa: ANN001
    login_admin(client, ADMIN)
    assert client.get(AUDIT, params={"limit": 0}).status_code == 422
    assert client.get(AUDIT, params={"limit": 201}).status_code == 422
    assert client.get(AUDIT, params={"offset": -1}).status_code == 422
    ok = client.get(AUDIT, params={"limit": 1, "offset": 0})
    assert ok.status_code == 200
    assert len(ok.json()["items"]) <= 1


# ------------------------------------------------------------ notifications ---


async def test_notifications_require_permission(client: TestClient, auth_env) -> None:  # noqa: ANN001
    login_admin(client, EDITOR)
    assert client.get(NOTIFICATIONS).status_code == 403


async def test_notifications_empty_and_per_user(
    client: TestClient, auth_env
) -> None:  # noqa: ANN001
    csrf = login_admin(client, ADMIN)
    session: AsyncSession = auth_env["session"]
    from app.models.auth import User

    admin_id = (
        await session.execute(select(User.id).where(User.email == ADMIN))
    ).scalar_one()

    empty = client.get(NOTIFICATIONS)
    assert empty.status_code == 200
    assert empty.json() == {"items": [], "unread_count": 0}

    # Une notification pour l'admin, une pour l'éditeur : périmètre per-user.
    session.add(
        Notification(
            user_id=admin_id, kind="lead_new", payload={"title": "Nouveau lead", "lead_id": None}
        )
    )
    editor_id = (
        await session.execute(select(User.id).where(User.email == EDITOR))
    ).scalar_one()
    session.add(
        Notification(
            user_id=editor_id, kind="lead_new", payload={"title": "Pour l'éditeur"}
        )
    )
    await session.commit()

    listed = client.get(NOTIFICATIONS)
    body = listed.json()
    assert len(body["items"]) == 1
    assert body["items"][0]["title"] == "Nouveau lead"
    assert body["items"][0]["kind"] == "lead_new"
    assert body["items"][0]["read_at"] is None
    assert body["unread_count"] == 1

    unread_only = client.get(NOTIFICATIONS, params={"unread_only": "true"})
    assert unread_only.json()["unread_count"] == 1

    # Marque-lecture : 204, idempotent, l'inconnu est 404.
    notification_id = body["items"][0]["id"]
    assert client.post(
        f"{NOTIFICATIONS}/{notification_id}/read", headers={"X-CSRF-Token": csrf}
    ).status_code == 204
    assert client.post(
        f"{NOTIFICATIONS}/{notification_id}/read", headers={"X-CSRF-Token": csrf}
    ).status_code == 204
    assert (
        client.post(
            f"{NOTIFICATIONS}/{uuid.uuid4()}/read", headers={"X-CSRF-Token": csrf}
        ).status_code
        == 404
    )

    after = client.get(NOTIFICATIONS)
    assert after.json()["unread_count"] == 0
    assert after.json()["items"][0]["read_at"] is not None


async def test_notifications_limit_bounds(client: TestClient, auth_env) -> None:  # noqa: ANN001
    login_admin(client, ADMIN)
    assert client.get(NOTIFICATIONS, params={"limit": 0}).status_code == 422
    assert client.get(NOTIFICATIONS, params={"limit": 101}).status_code == 422


# ------------------------------------------------------------------ search ---


async def test_search_requires_session(client: TestClient) -> None:
    assert client.get(SEARCH, params={"q": "audit"}).status_code == 401


async def test_search_stub_per_permission(client: TestClient, auth_env) -> None:  # noqa: ANN001
    # L'admin n'a pas `pages:view` (seulement `publish`) → 403.
    login_admin(client, ADMIN)
    assert client.get(SEARCH, params={"q": "audit"}).status_code == 403

    # L'éditeur a `pages:view` → stub conforme.
    login_admin(client, EDITOR)
    response = client.get(SEARCH, params={"q": "audit"})
    assert response.status_code == 200
    assert response.json() == {"status": "not_implemented", "results": []}

    # `q` requis (1..200).
    assert client.get(SEARCH).status_code == 422
    assert client.get(SEARCH, params={"q": "x" * 201}).status_code == 422
