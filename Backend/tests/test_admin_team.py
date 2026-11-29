"""Tests `/admin/team` — équipe (EF-107).

Module réservé à `admin` : une écriture est publiée immédiatement. Les fiches
de test portent un code `TST…` et sont supprimées ; le fondateur du seed est
remis en place à la fin du test de protection.
"""

from __future__ import annotations

import uuid
from typing import Any

from conftest import API_PREFIX, login_admin
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from app.models.leads import AuditLog
from app.models.site import TeamMember

TEAM = f"{API_PREFIX}/admin/team"
PUBLIC = f"{API_PREFIX}/team"
ROOT = "auth-root@exauceac.com"
EDITOR = "auth-editor@exauceac.com"


def _code() -> str:
    return f"TST{uuid.uuid4().hex[:6]}"


def _payload(code: str, name: str = "Membre test", **overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "code": code,
        "position": 90,
        "is_founder": False,
        "is_active": True,
        "email": None,
        "linkedin_url": None,
        "translations": {
            "fr": {"full_name": name, "role": "Consultant", "bio": "Parcours de test."},
            "en": {"full_name": f"{name} (EN)", "role": "Consultant", "bio": None},
        },
    }
    payload.update(overrides)
    return payload


def _csrf(client: TestClient) -> dict[str, str]:
    return {"X-CSRF-Token": client.cookies["csrf_token"]}


def test_team_requires_session(client: TestClient) -> None:
    assert client.get(TEAM).status_code == 401


def test_team_is_admin_only(client: TestClient, auth_env) -> None:  # noqa: ANN001
    login_admin(client, EDITOR)
    assert client.get(TEAM).status_code == 403
    assert client.post(TEAM, json=_payload(_code()), headers=_csrf(client)).status_code == 403


def test_created_member_is_published_immediately(client: TestClient, auth_env) -> None:  # noqa: ANN001
    login_admin(client, ROOT)
    code = _code()
    created = client.post(TEAM, json=_payload(code, "Membre publié"), headers=_csrf(client))
    assert created.status_code == 201, created.text
    member = created.json()
    assert member["translations"]["fr"]["full_name"] == "Membre publié"

    public_fr = client.get(f"{PUBLIC}?lang=fr").json()
    assert any(
        item["id"] == member["id"] and item["full_name"] == "Membre publié" for item in public_fr
    )
    public_en = client.get(f"{PUBLIC}?lang=en").json()
    assert any(
        item["id"] == member["id"] and item["full_name"] == "Membre publié (EN)"
        for item in public_en
    )

    updated = client.patch(
        f"{TEAM}/{member['id']}", json=_payload(code, "Membre renommé"), headers=_csrf(client)
    )
    assert updated.status_code == 200, updated.text
    public_fr = client.get(f"{PUBLIC}?lang=fr").json()
    assert any(
        item["id"] == member["id"] and item["full_name"] == "Membre renommé" for item in public_fr
    )

    assert client.delete(f"{TEAM}/{member['id']}", headers=_csrf(client)).status_code == 204
    public_fr = client.get(f"{PUBLIC}?lang=fr").json()
    assert not any(item["code"] == code for item in public_fr)


def test_missing_english_falls_back_to_french(client: TestClient, auth_env) -> None:  # noqa: ANN001
    login_admin(client, ROOT)
    member = client.post(
        TEAM,
        json=_payload(
            _code(), translations={"fr": {"full_name": "FR seul", "role": "Rôle"}}
        ),
        headers=_csrf(client),
    ).json()
    assert member["translations"]["en"]["full_name"] == "FR seul"
    client.delete(f"{TEAM}/{member['id']}", headers=_csrf(client))


async def test_founder_is_unique_and_protected(client: TestClient, auth_env) -> None:  # noqa: ANN001
    session = auth_env["session"]
    login_admin(client, ROOT)
    code = _code()
    member = client.post(TEAM, json=_payload(code, is_founder=True), headers=_csrf(client)).json()

    members = {item["code"]: item for item in client.get(TEAM).json()}
    assert members[code]["is_founder"] is True
    assert members["fondateur"]["is_founder"] is False

    refused = client.delete(f"{TEAM}/{member['id']}", headers=_csrf(client))
    assert refused.status_code == 409, refused.text
    assert refused.json()["code"] == "FOUNDER_PROTECTED"

    # Remise en état : la fiche de test perd le statut (index unique), puis le
    # fondateur du seed le reprend.
    await session.execute(
        update(TeamMember)
        .where(TeamMember.id == uuid.UUID(member["id"]))
        .values(is_founder=False)
    )
    await session.execute(
        update(TeamMember).where(TeamMember.source_key == "fondateur").values(is_founder=True)
    )
    await session.commit()
    assert client.delete(f"{TEAM}/{member['id']}", headers=_csrf(client)).status_code == 204
    members = {item["code"]: item for item in client.get(TEAM).json()}
    assert members["fondateur"]["is_founder"] is True


async def test_each_write_leaves_an_audit_row(client: TestClient, auth_env) -> None:  # noqa: ANN001
    login_admin(client, ROOT)
    member = client.post(TEAM, json=_payload(_code()), headers=_csrf(client)).json()
    client.delete(f"{TEAM}/{member['id']}", headers=_csrf(client))

    rows = (
        await auth_env["session"].execute(
            select(AuditLog.action).where(AuditLog.entity_id == uuid.UUID(member["id"]))
        )
    ).scalars()
    found = list(rows)
    assert "team.create" in found
    assert "team.delete" in found
