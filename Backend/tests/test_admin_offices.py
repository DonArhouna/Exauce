"""Tests `/admin/offices` — gestion des bureaux (EF-106).

Ces contenus n'ont pas de workflow : une écriture est publiée immédiatement.
Les tests créent des bureaux au code aléatoire (`TST…`) et les suppriment ;
les bureaux du seed ne sont jamais modifiés.
"""

from __future__ import annotations

import uuid
from typing import Any

from conftest import API_PREFIX, login_admin
from fastapi.testclient import TestClient

OFFICES = f"{API_PREFIX}/admin/offices"
PUBLIC = f"{API_PREFIX}/offices"
ROOT = "auth-root@exauceac.com"
EDITOR = "auth-editor@exauceac.com"


def _code() -> str:
    return f"TST{uuid.uuid4().hex[:4].upper()}"


def _payload(code: str, name: str = "Bureau test", **overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "code": code,
        "position": 90,
        "is_headquarters": False,
        "is_active": True,
        "phone_fixed": "+221 33 000 00 00",
        "phone_mobile": None,
        "email": None,
        "map_url": None,
        "translations": {
            "fr": {"name": name, "city": "Dakar", "address_lines": ["1, rue du Test"]},
            "en": {"name": f"{name} (EN)", "city": "Dakar", "address_lines": ["1 Test street"]},
        },
    }
    payload.update(overrides)
    return payload


def _csrf(client: TestClient) -> dict[str, str]:
    return {"X-CSRF-Token": client.cookies["csrf_token"]}


def _delete_quietly(client: TestClient, office_id: str, csrf: dict[str, str]) -> None:
    client.delete(f"{OFFICES}/{office_id}", headers=csrf)


def test_offices_require_session(client: TestClient) -> None:
    assert client.get(OFFICES).status_code == 401


def test_offices_require_permission(client: TestClient, auth_env) -> None:  # noqa: ANN001
    login_admin(client, EDITOR)
    assert client.get(OFFICES).status_code == 403
    response = client.post(OFFICES, json=_payload(_code()), headers=_csrf(client))
    assert response.status_code == 403


def test_created_office_is_published_immediately(client: TestClient, auth_env) -> None:  # noqa: ANN001
    login_admin(client, ROOT)
    code = _code()
    response = client.post(OFFICES, json=_payload(code, "Bureau publié"), headers=_csrf(client))
    assert response.status_code == 201, response.text
    office = response.json()
    assert office["translations"]["fr"]["name"] == "Bureau publié"
    assert office["translations"]["en"]["name"] == "Bureau publié (EN)"

    public = client.get(f"{PUBLIC}?lang=fr").json()
    assert any(item["id"] == office["id"] and item["name"] == "Bureau publié" for item in public)
    public_en = client.get(f"{PUBLIC}?lang=en").json()
    assert any(
        item["id"] == office["id"] and item["name"] == "Bureau publié (EN)" for item in public_en
    )

    _delete_quietly(client, office["id"], _csrf(client))


def test_update_translation_reaches_public(client: TestClient, auth_env) -> None:  # noqa: ANN001
    login_admin(client, ROOT)
    response = client.post(OFFICES, json=_payload(_code(), "Avant"), headers=_csrf(client))
    office = response.json()

    updated = client.patch(
        f"{OFFICES}/{office['id']}",
        json=_payload(office["code"], "Après"),
        headers=_csrf(client),
    )
    assert updated.status_code == 200, updated.text
    public = client.get(f"{PUBLIC}?lang=fr").json()
    assert any(item["id"] == office["id"] and item["name"] == "Après" for item in public)
    assert not any(item["id"] == office["id"] and item["name"] == "Avant" for item in public)

    _delete_quietly(client, office["id"], _csrf(client))


def test_duplicate_code_is_refused(client: TestClient, auth_env) -> None:  # noqa: ANN001
    login_admin(client, ROOT)
    code = _code()
    first = client.post(OFFICES, json=_payload(code), headers=_csrf(client))
    assert first.status_code == 201
    duplicate = client.post(OFFICES, json=_payload(code.lower()), headers=_csrf(client))
    assert duplicate.status_code == 409, duplicate.text
    assert duplicate.json()["code"] == "CONFLICT"
    _delete_quietly(client, first.json()["id"], _csrf(client))


def test_invalid_payload_is_refused(client: TestClient, auth_env) -> None:  # noqa: ANN001
    login_admin(client, ROOT)
    bad_code = client.post(OFFICES, json=_payload("bad code!"), headers=_csrf(client))
    assert bad_code.status_code == 422
    missing_fr = client.post(
        OFFICES,
        json=_payload(_code(), translations={"en": {"name": "EN", "city": "Dakar"}}),
        headers=_csrf(client),
    )
    assert missing_fr.status_code == 422


def test_headquarters_is_unique_and_protected(client: TestClient, auth_env) -> None:  # noqa: ANN001
    """Un seul siège ; supprimer le siège est refusé (400).

    Le siège du seed est restauré à la fin : `/settings/public` lit les
    coordonnées de contact sur le siège, et un run sans siège les viderait
    pour les tests suivants.
    """
    login_admin(client, ROOT)
    csrf = _csrf(client)
    seeded_hq = next((item for item in client.get(OFFICES).json() if item["is_headquarters"]), None)
    first = client.post(OFFICES, json=_payload(_code(), is_headquarters=True), headers=csrf).json()
    second = client.post(OFFICES, json=_payload(_code(), is_headquarters=True), headers=csrf).json()

    try:
        offices = {item["id"]: item for item in client.get(OFFICES).json()}
        assert offices[first["id"]]["is_headquarters"] is False
        assert offices[second["id"]]["is_headquarters"] is True

        refused = client.delete(f"{OFFICES}/{second['id']}", headers=csrf)
        assert refused.status_code == 400
        assert refused.json()["code"] == "HEADQUARTERS_PROTECTED"

        client.patch(
            f"{OFFICES}/{second['id']}",
            json=_payload(second["code"], is_headquarters=False),
            headers=csrf,
        )
        assert client.delete(f"{OFFICES}/{second['id']}", headers=csrf).status_code == 204
        assert client.delete(f"{OFFICES}/{first['id']}", headers=csrf).status_code == 204
    finally:
        if seeded_hq is not None:
            restored = {key: value for key, value in seeded_hq.items() if key != "id"}
            restored["is_headquarters"] = True
            client.patch(f"{OFFICES}/{seeded_hq['id']}", json=restored, headers=csrf)
