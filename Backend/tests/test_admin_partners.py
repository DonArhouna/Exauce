"""Tests `/admin/partners` — workflow éditorial des partenaires.

Décision du 2026-11-29 : l'éditeur écrit un brouillon, le relecteur approuve,
l'admin publie. Un brouillon n'est jamais servi par l'API publique.
"""

from __future__ import annotations

import uuid
from typing import Any

from conftest import API_PREFIX, login_admin
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.models.auth import Permission, Role, RolePermission, User, UserRole
from app.models.leads import AuditLog

PARTNERS = f"{API_PREFIX}/admin/partners"
PUBLIC = f"{API_PREFIX}/partners"
ROOT = "auth-root@exauceac.com"
EDITOR = "auth-editor@exauceac.com"
REVIEWER = "auth-reviewer@exauceac.com"
VIEWER = "auth-viewer@exauceac.com"


def _code() -> str:
    return f"tst-{uuid.uuid4().hex[:8]}"


def _payload(code: str, name: str = "Partenaire test", **overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "code": code,
        "website_url": None,
        "position": 90,
        "is_active": True,
        "translations": {
            "fr": {"name": name, "description": "Description de test."},
            "en": {"name": f"{name} (EN)", "description": None},
        },
    }
    payload.update(overrides)
    return payload


def _csrf(client: TestClient) -> dict[str, str]:
    return {"X-CSRF-Token": client.cookies["csrf_token"]}


def _public_names(client: TestClient, partner_id: str) -> list[str]:
    items = client.get(f"{PUBLIC}?lang=fr").json()["items"]
    return [item["translations"]["fr"]["name"] for item in items if item["id"] == partner_id]


def _transition(client: TestClient, partner_id: str, action: str, revision: int, **extra: Any):
    return client.post(
        f"{PARTNERS}/{partner_id}/{action}",
        json={"revision": revision, **extra},
        headers=_csrf(client),
    )


def _published(client: TestClient, partner_id: str) -> None:
    """Chaîne complète : soumission (éditeur), approbation (relecteur), publication."""
    login_admin(client, EDITOR)
    submitted = _transition(client, partner_id, "submit-review", _revision(client, partner_id))
    assert submitted.status_code == 200, submitted.text
    login_admin(client, REVIEWER)
    approved = _transition(client, partner_id, "approve", _revision(client, partner_id))
    assert approved.status_code == 200, approved.text
    login_admin(client, ROOT)
    published = _transition(client, partner_id, "publish", _revision(client, partner_id))
    assert published.status_code == 200, published.text


def _revision(client: TestClient, partner_id: str) -> int:
    items = client.get(PARTNERS).json()["items"]
    return next(item["revision"] for item in items if item["id"] == partner_id)


def test_partners_require_session(client: TestClient) -> None:
    assert client.get(PARTNERS).status_code == 401


def test_editor_cannot_publish_partner(client: TestClient, auth_env) -> None:  # noqa: ANN001
    login_admin(client, EDITOR)
    created = client.post(PARTNERS, json=_payload(_code(), "Brouillon"), headers=_csrf(client))
    assert created.status_code == 201, created.text
    partner = created.json()
    assert partner["status"] == "draft"
    assert partner["published_langs"] == []

    submitted = _transition(client, partner["id"], "submit-review", partner["revision"])
    assert submitted.status_code == 200, submitted.text

    approved = _transition(client, partner["id"], "approve", submitted.json()["revision"])
    assert approved.status_code == 403
    refused = _transition(client, partner["id"], "publish", submitted.json()["revision"])
    assert refused.status_code == 403
    assert refused.json()["code"] == "FORBIDDEN"

    login_admin(client, ROOT)
    client.delete(f"{PARTNERS}/{partner['id']}", headers=_csrf(client))


def test_draft_is_invisible_until_published(client: TestClient, auth_env) -> None:  # noqa: ANN001
    login_admin(client, EDITOR)
    code = _code()
    partner = client.post(
        PARTNERS, json=_payload(code, "Partenaire test"), headers=_csrf(client)
    ).json()
    partner_id = partner["id"]
    try:
        assert _public_names(client, partner_id) == []

        # Le relecteur approuve, l'admin publie : la version FR/EN arrive.
        _published(client, partner_id)
        assert _public_names(client, partner_id) == ["Partenaire test"]
        items = client.get(f"{PUBLIC}?lang=en").json()["items"]
        assert any(item["id"] == partner_id for item in items)

        # Une nouvelle écriture ne remplace pas la version en ligne.
        login_admin(client, EDITOR)
        edited = client.patch(
            f"{PARTNERS}/{partner_id}",
            json=_payload(code, "Partenaire modifié"),
            headers=_csrf(client),
        )
        assert edited.status_code == 200, edited.text
        assert edited.json()["status"] == "draft"
        assert _public_names(client, partner_id) == ["Partenaire test"]

        _published(client, partner_id)
        assert _public_names(client, partner_id) == ["Partenaire modifié"]
    finally:
        login_admin(client, ROOT)
        client.delete(f"{PARTNERS}/{partner_id}", headers=_csrf(client))


def test_auto_approval_is_forbidden(client: TestClient, auth_env) -> None:  # noqa: ANN001
    login_admin(client, ROOT)
    partner = client.post(PARTNERS, json=_payload(_code()), headers=_csrf(client)).json()
    try:
        submitted = _transition(client, partner["id"], "submit-review", partner["revision"])
        assert submitted.status_code == 200
        approve = _transition(client, partner["id"], "approve", submitted.json()["revision"])
        assert approve.status_code == 403
        assert approve.json()["code"] == "AUTO_APPROVAL_FORBIDDEN"
    finally:
        login_admin(client, ROOT)
        client.delete(f"{PARTNERS}/{partner['id']}", headers=_csrf(client))


def test_duplicate_code_is_refused(client: TestClient, auth_env) -> None:  # noqa: ANN001
    login_admin(client, ROOT)
    code = _code()
    first = client.post(PARTNERS, json=_payload(code), headers=_csrf(client))
    assert first.status_code == 201
    duplicate = client.post(PARTNERS, json=_payload(code), headers=_csrf(client))
    assert duplicate.status_code == 409
    client.delete(f"{PARTNERS}/{first.json()['id']}", headers=_csrf(client))


async def test_writing_a_language_requires_its_permission(client: TestClient, auth_env) -> None:  # noqa: ANN001
    """Un compte limité au FR reçoit `403 NOT_PERMITTED_LANG` pour l'EN."""
    session = auth_env["session"]
    role = Role(code="test_lang_scoped", label="Test langue")
    session.add(role)
    await session.flush()
    permission = (
        (
            await session.execute(
                select(Permission).where(
                    Permission.module == "pages",
                    Permission.action == "edit",
                    Permission.lang == "fr",
                )
            )
        )
        .scalars()
        .first()
    )
    assert permission is not None
    session.add(RolePermission(role_id=role.id, permission_id=permission.id))
    crm = (await session.execute(select(User).where(User.email == VIEWER))).scalar_one()
    session.add(UserRole(user_id=crm.id, role_id=role.id))
    await session.commit()

    login_admin(client, ROOT)
    created = client.post(PARTNERS, json=_payload(_code()), headers=_csrf(client))
    assert created.status_code == 201, created.text
    partner = created.json()
    try:
        login_admin(client, VIEWER)

        refused = client.patch(
            f"{PARTNERS}/{partner['id']}",
            json=_payload(
                partner["code"],
                "FR autorisé",
                translations={
                    "fr": {"name": "FR autorisé"},
                    "en": {"name": "EN interdit"},
                },
            ),
            headers=_csrf(client),
        )
        assert refused.status_code == 403, refused.text
        assert refused.json()["code"] == "NOT_PERMITTED_LANG"

        allowed = client.patch(
            f"{PARTNERS}/{partner['id']}",
            json=_payload(partner["code"], "Titre FR", translations={"fr": {"name": "Titre FR"}}),
            headers=_csrf(client),
        )
        assert allowed.status_code == 200, allowed.text

        login_admin(client, ROOT)
        client.delete(f"{PARTNERS}/{partner['id']}", headers=_csrf(client))
    finally:
        await session.execute(delete(UserRole).where(UserRole.role_id == role.id))
        await session.execute(delete(RolePermission).where(RolePermission.role_id == role.id))
        await session.execute(delete(Role).where(Role.id == role.id))
        await session.commit()


async def test_each_step_leaves_an_audit_row(client: TestClient, auth_env) -> None:  # noqa: ANN001
    login_admin(client, EDITOR)
    partner = client.post(PARTNERS, json=_payload(_code()), headers=_csrf(client)).json()
    try:
        _published(client, partner["id"])
        rows = (
            await auth_env["session"].execute(
                select(AuditLog.action).where(AuditLog.entity_id == uuid.UUID(partner["id"]))
            )
        ).scalars()
        found = list(rows)
        assert "partner.create" in found
        assert "partner.workflow" in found
        assert "partner.publish" in found
    finally:
        login_admin(client, ROOT)
        client.delete(f"{PARTNERS}/{partner['id']}", headers=_csrf(client))
