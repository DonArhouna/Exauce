"""Redirections — contrat `/admin/redirects` (EF-511, EF-704)."""

from __future__ import annotations

from uuid import uuid4

from conftest import API_PREFIX, login_admin
from fastapi.testclient import TestClient

REDIRECTS = f"{API_PREFIX}/admin/redirects"
ADMIN = "auth-manager@exauceac.com"


def _csrf(client: TestClient) -> dict[str, str]:
    return {"X-CSRF-Token": client.cookies["csrf_token"]}


async def test_redirects_require_session(client: TestClient, auth_env) -> None:  # noqa: ANN001
    assert client.get(REDIRECTS).status_code == 401


async def test_list_redirects(client: TestClient, auth_env) -> None:  # noqa: ANN001
    login_admin(client, ADMIN)
    response = client.get(REDIRECTS)
    assert response.status_code == 200
    assert isinstance(response.json(), list)


async def test_create_and_delete_redirect(client: TestClient, auth_env) -> None:  # noqa: ANN001
    login_admin(client, ADMIN)
    old = f"/old-{uuid4().hex[:8]}"
    target = f"/new-{uuid4().hex[:8]}"
    created = client.post(
        REDIRECTS,
        json={"old_path": old, "target_path": target, "status_code": 301},
        headers=_csrf(client),
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["old_path"] == old
    assert body["target_path"] == target
    assert body["status_code"] == 301
    assert body["auto_generated"] is False

    deleted = client.delete(f"{REDIRECTS}/{body['id']}", headers=_csrf(client))
    assert deleted.status_code == 204


async def test_self_loop_forbidden(client: TestClient, auth_env) -> None:  # noqa: ANN001
    login_admin(client, ADMIN)
    path = f"/loop-{uuid4().hex[:8]}"
    response = client.post(
        REDIRECTS,
        json={"old_path": path, "target_path": path},
        headers=_csrf(client),
    )
    assert response.status_code == 422


async def test_reverse_loop_forbidden(client: TestClient, auth_env) -> None:  # noqa: ANN001
    login_admin(client, ADMIN)
    a = f"/a-{uuid4().hex[:8]}"
    b = f"/b-{uuid4().hex[:8]}"
    first = client.post(
        REDIRECTS, json={"old_path": a, "target_path": b}, headers=_csrf(client)
    )
    assert first.status_code == 201
    second = client.post(
        REDIRECTS, json={"old_path": b, "target_path": a}, headers=_csrf(client)
    )
    assert second.status_code == 422
    # cleanup
    client.delete(f"{REDIRECTS}/{first.json()['id']}", headers=_csrf(client))


async def test_invalid_target_path(client: TestClient, auth_env) -> None:  # noqa: ANN001
    login_admin(client, ADMIN)
    response = client.post(
        REDIRECTS,
        json={"old_path": f"/x-{uuid4().hex[:8]}", "target_path": "no-slash"},
        headers=_csrf(client),
    )
    assert response.status_code == 422


async def test_duplicate_old_path_conflict(client: TestClient, auth_env) -> None:  # noqa: ANN001
    login_admin(client, ADMIN)
    old = f"/dup-{uuid4().hex[:8]}"
    target = f"/tgt-{uuid4().hex[:8]}"
    first = client.post(
        REDIRECTS, json={"old_path": old, "target_path": target}, headers=_csrf(client)
    )
    assert first.status_code == 201
    second = client.post(
        REDIRECTS, json={"old_path": old, "target_path": target + "-2"}, headers=_csrf(client)
    )
    assert second.status_code == 409
    client.delete(f"{REDIRECTS}/{first.json()['id']}", headers=_csrf(client))
