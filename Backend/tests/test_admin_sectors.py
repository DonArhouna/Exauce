"""Tests `/admin/sectors` — workflow, `approved` et intégrité de l'arbre.

`approved` est un indicateur du cabinet (visible en admin), il ne filtre pas
l'API publique ; le passer à `true` exige `pages:publish`.
"""

from __future__ import annotations

import uuid
from typing import Any

from conftest import API_PREFIX, login_admin
from fastapi.testclient import TestClient

SECTORS = f"{API_PREFIX}/admin/sectors"
PUBLIC = f"{API_PREFIX}/sectors"
ROOT = "auth-root@exauceac.com"
EDITOR = "auth-editor@exauceac.com"
REVIEWER = "auth-reviewer@exauceac.com"


def _code() -> str:
    return f"tst-{uuid.uuid4().hex[:8]}"


def _payload(code: str, title: str = "Secteur test", **overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "code": code,
        "kind": "sector",
        "parent_id": None,
        "position": 90,
        "approved": False,
        "translations": {
            "fr": {"title": title, "intro": None},
            "en": {"title": f"{title} (EN)", "intro": None},
        },
    }
    payload.update(overrides)
    return payload


def _csrf(client: TestClient) -> dict[str, str]:
    return {"X-CSRF-Token": client.cookies["csrf_token"]}


def _sector(client: TestClient, sector_id: str) -> dict[str, Any]:
    return next(item for item in client.get(SECTORS).json() if item["id"] == sector_id)


def _public_titles(client: TestClient, lang: str = "fr") -> list[str]:
    titles: list[str] = []
    for root in client.get(f"{PUBLIC}?lang={lang}").json():
        titles.append(root["title"])
        titles.extend(sub["title"] for sub in root["subcategories"])
    return titles


def _transition(client: TestClient, sector_id: str, action: str, revision: int, **extra: Any):
    return client.post(
        f"{SECTORS}/{sector_id}/{action}",
        json={"revision": revision, **extra},
        headers=_csrf(client),
    )


def _publish(client: TestClient, sector_id: str) -> None:
    login_admin(client, EDITOR)
    submitted = _transition(
        client, sector_id, "submit-review", _sector(client, sector_id)["revision"]
    )
    assert submitted.status_code == 200, submitted.text
    login_admin(client, REVIEWER)
    approved = _transition(client, sector_id, "approve", _sector(client, sector_id)["revision"])
    assert approved.status_code == 200, approved.text
    login_admin(client, ROOT)
    published = _transition(client, sector_id, "publish", _sector(client, sector_id)["revision"])
    assert published.status_code == 200, published.text


def test_sectors_require_session(client: TestClient) -> None:
    assert client.get(SECTORS).status_code == 401


def test_seed_tree_is_exposed_without_filtering_approved(client: TestClient, auth_env) -> None:  # noqa: ANN001
    login_admin(client, ROOT)
    sectors = client.get(SECTORS).json()
    assert all(item["approved"] is False for item in sectors)
    public = client.get(f"{PUBLIC}?lang=fr").json()
    assert [root["code"] for root in public] == ["public", "prive", "non-gouvernemental"]
    assert sum(len(root["subcategories"]) for root in public) == 9


def test_draft_then_publish(client: TestClient, auth_env) -> None:  # noqa: ANN001
    login_admin(client, EDITOR)
    code = _code()
    created = client.post(SECTORS, json=_payload(code, "Secteur Brouillon"), headers=_csrf(client))
    assert created.status_code == 201, created.text
    sector = created.json()
    try:
        assert sector["status"] == "draft"
        assert "Secteur Brouillon" not in _public_titles(client)
        assert "Secteur Brouillon (EN)" not in _public_titles(client, "en")

        _publish(client, sector["id"])
        assert "Secteur Brouillon" in _public_titles(client)
        assert "Secteur Brouillon (EN)" in _public_titles(client, "en")
    finally:
        login_admin(client, ROOT)
        assert client.delete(f"{SECTORS}/{sector['id']}", headers=_csrf(client)).status_code == 204
    assert "Secteur Brouillon" not in _public_titles(client)


def test_approved_requires_publish_permission(client: TestClient, auth_env) -> None:  # noqa: ANN001
    login_admin(client, EDITOR)
    code = _code()
    refused = client.post(SECTORS, json=_payload(code, approved=True), headers=_csrf(client))
    assert refused.status_code == 403, refused.text
    assert refused.json()["code"] == "FORBIDDEN"

    sector = client.post(SECTORS, json=_payload(code), headers=_csrf(client)).json()
    try:
        refused_patch = client.patch(
            f"{SECTORS}/{sector['id']}",
            json=_payload(code, approved=True),
            headers=_csrf(client),
        )
        assert refused_patch.status_code == 403

        login_admin(client, ROOT)
        accepted = client.patch(
            f"{SECTORS}/{sector['id']}",
            json=_payload(code, approved=True),
            headers=_csrf(client),
        )
        assert accepted.status_code == 200, accepted.text
        assert accepted.json()["approved"] is True
        # L'indicateur ne filtre pas l'API publique.
        assert _sector(client, sector["id"])["approved"] is True
    finally:
        login_admin(client, ROOT)
        client.delete(f"{SECTORS}/{sector['id']}", headers=_csrf(client))


def test_kind_is_immutable_and_tree_is_protected(client: TestClient, auth_env) -> None:  # noqa: ANN001
    login_admin(client, ROOT)
    parent = next(item for item in client.get(SECTORS).json() if item["code"] == "public")
    child = client.post(
        SECTORS,
        json=_payload(_code(), "Sous-catégorie test", kind="subcategory", parent_id=parent["id"]),
        headers=_csrf(client),
    ).json()

    switched = client.patch(
        f"{SECTORS}/{child['id']}",
        json=_payload(child["code"], kind="sector", parent_id=None),
        headers=_csrf(client),
    )
    assert switched.status_code == 422

    refused = client.delete(f"{SECTORS}/{parent['id']}", headers=_csrf(client))
    assert refused.status_code == 409
    assert client.delete(f"{SECTORS}/{child['id']}", headers=_csrf(client)).status_code == 204


def test_subcategory_requires_a_sector_parent(client: TestClient, auth_env) -> None:  # noqa: ANN001
    login_admin(client, ROOT)
    bad = client.post(
        SECTORS,
        json=_payload(_code(), kind="subcategory", parent_id=None),
        headers=_csrf(client),
    )
    assert bad.status_code == 422
