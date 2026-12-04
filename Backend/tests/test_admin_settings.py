"""Tests du socle back-office — paramètres (`/admin/settings`, EF-510).

Couvre : 401 sans session, 403 sans permission, liste + groupe, 404 groupe
vide, 422 groupe/clé inconnue, PUT avec audit (`settings.update`), wrapper
JSONB `{"value": X}`, clés absentes du PUT conservées.
"""

from __future__ import annotations

from typing import Any

from conftest import API_PREFIX, login_admin
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.leads import AuditLog

ADMIN = "auth-manager@exauceac.com"
EDITOR = "auth-editor@exauceac.com"

SETTINGS = f"{API_PREFIX}/admin/settings"


async def _audit_rows(session: AsyncSession, action: str) -> list[Any]:
    rows = await session.execute(
        select(AuditLog).where(AuditLog.action == action).order_by(AuditLog.at.desc())
    )
    return list(rows.scalars())


# --------------------------------------------------------------------- 401 ---


async def test_settings_require_session(client: TestClient) -> None:
    for path in ("", "/identity", "/cookies"):
        response = client.get(f"{SETTINGS}{path}")
        assert response.status_code == 401, (path, response.text)
        assert response.json()["code"] == "UNAUTHENTICATED"


async def test_settings_require_permission(client: TestClient, auth_env) -> None:  # noqa: ANN001
    login_admin(client, EDITOR)
    assert client.get(SETTINGS).status_code == 403
    assert client.get(f"{SETTINGS}/identity").status_code == 403

    put = client.put(
        f"{SETTINGS}/cookies",
        json={"accept_label": "OK"},
        headers={"X-CSRF-Token": client.cookies["csrf_token"]},
    )
    assert put.status_code == 403


# ------------------------------------------------------------------ lecture ---


async def test_settings_list_groups(client: TestClient, auth_env) -> None:  # noqa: ANN001
    login_admin(client, ADMIN)
    response = client.get(SETTINGS)
    assert response.status_code == 200
    groups = {group["group_key"]: group["settings"] for group in response.json()}
    # Groupes semés : les 3 du doc 15 + `contact.lead_alert_recipients`
    # (tranche 2, valeur par défaut hors doc 15), puis les catégories de
    # partenaires et le réglage de démonstration (ajouts postérieurs : la
    # base de dev peut précéder un reseed, d'où l'inclusion et non l'égalité).
    assert {"contact", "cookies", "identity", "ui_copy"} <= set(groups)
    assert groups["contact"]["lead_alert_recipients"] == []
    assert groups["identity"]["legal_name"] == "EXAUCE Audit & Conseils SAS"
    assert {"accept_label", "refuse_label", "custom_label", "custom_text"} <= set(groups["cookies"])


async def test_settings_get_group_and_404(client: TestClient, auth_env) -> None:  # noqa: ANN001
    login_admin(client, ADMIN)
    identity = client.get(f"{SETTINGS}/identity")
    assert identity.status_code == 200
    assert identity.json() == {
        "group_key": "identity",
        "settings": {"legal_name": "EXAUCE Audit & Conseils SAS"},
    }

    contact = client.get(f"{SETTINGS}/contact")
    assert contact.status_code == 200
    assert contact.json() == {
        "group_key": "contact",
        "settings": {
            "lead_alert_recipients": [],
            "email": "contact@exauceac.com",
            "phone_fixed": "+221 33 814 51 24",
            "phone_mobile": "+221 77 099 31 83",
        },
    }

    seo = client.get(f"{SETTINGS}/seo")  # groupe du contrat, non semé
    assert seo.status_code == 404
    assert seo.json()["code"] == "CONTENT_NOT_FOUND"


async def test_settings_unknown_group_is_422(client: TestClient, auth_env) -> None:  # noqa: ANN001
    login_admin(client, ADMIN)
    response = client.get(f"{SETTINGS}/nope")
    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION_ERROR"


# -------------------------------------------------------------------- écriture ---


async def test_put_group_updates_and_audits(client: TestClient, auth_env) -> None:  # noqa: ANN001
    csrf = login_admin(client, ADMIN)
    headers = {"X-CSRF-Token": csrf}
    original = client.get(f"{SETTINGS}/identity").json()["settings"]
    try:
        response = client.put(
            f"{SETTINGS}/identity",
            json={"legal_name": "EXAUCE Audit & Conseils SARL"},
            headers=headers,
        )
        assert response.status_code == 200
        assert response.json()["settings"]["legal_name"] == "EXAUCE Audit & Conseils SARL"

        # Relecture : valeur persistée, wrapper `{"value": X}` re-déplié.
        assert client.get(f"{SETTINGS}/identity").json()["settings"]["legal_name"] == (
            "EXAUCE Audit & Conseils SARL"
        )

        # Journal d'audit : entrée `settings.update` signée par l'admin.
        session: AsyncSession = auth_env["session"]
        entries = await _audit_rows(session, "settings.update")
        assert entries, "l'enregistrement doit écrire une entrée d'audit"
        after = entries[0].after_data
        assert after["legal_name"] == "EXAUCE Audit & Conseils SARL"
        assert entries[0].actor_id is not None
    finally:
        client.put(f"{SETTINGS}/identity", json=original, headers=headers)


async def test_put_group_preserves_absent_keys(client: TestClient, auth_env) -> None:  # noqa: ANN001
    csrf = login_admin(client, ADMIN)
    headers = {"X-CSRF-Token": csrf}
    original = client.get(f"{SETTINGS}/cookies").json()["settings"]
    try:
        response = client.put(
            f"{SETTINGS}/cookies",
            json={"accept_label": "Accepter"},
            headers=headers,
        )
        assert response.status_code == 200
        settings = response.json()["settings"]
        assert settings["accept_label"] == "Accepter"
        # Les autres clés du groupe (refuse_label, custom_label, custom_text)
        # sont conservées : le PUT n'est pas un remplacement.
        assert "refuse_label" in settings
        assert "custom_text" in settings
        assert settings["refuse_label"] == original["refuse_label"]
    finally:
        client.put(f"{SETTINGS}/cookies", json=original, headers=headers)


async def test_put_group_validations(client: TestClient, auth_env) -> None:  # noqa: ANN001
    csrf = login_admin(client, ADMIN)
    headers = {"X-CSRF-Token": csrf}
    unknown = client.put(f"{SETTINGS}/nope", json={"a": 1}, headers=headers)
    assert unknown.status_code == 422

    empty = client.put(f"{SETTINGS}/cookies", json={}, headers=headers)
    assert empty.status_code == 422

    bad_key = client.put(f"{SETTINGS}/cookies", json={"mauvaise clé!": 1}, headers=headers)
    assert bad_key.status_code == 422


async def test_put_requires_csrf(client: TestClient, auth_env) -> None:  # noqa: ANN001
    login_admin(client, ADMIN)
    response = client.put(f"{SETTINGS}/cookies", json={"accept_label": "OK"})
    assert response.status_code == 403
    assert response.json()["code"] == "CSRF_TOKEN_MISSING"
