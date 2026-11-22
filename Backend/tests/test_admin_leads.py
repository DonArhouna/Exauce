"""Tests des demandes de contact — `/admin/leads` (tranche 2, sans migration).

Couvre : gardes 401/403, liste/filtre/pagination, détail et 404, transitions
de statut + audit, anonymisation (droit dédié, effacement, terminal), notes
internes, export CSV (8 colonnes, BOM, formules neutralisées, anonymisés
exclus) et le message libre sous MFA (enrôlement / vérification), notifications
in-app des comptes `leads:view`.
"""

from __future__ import annotations

import csv
import io
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from conftest import API_PREFIX, AUTH_PASSWORD, TOTP_SECRET, login_admin
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.models.auth import Permission, Role, RolePermission, User, UserRole
from app.models.leads import AuditLog, Lead, Notification, OutboxEmail
from app.services.leads import NOTIFICATION_TITLE, csv_cell, notify_lead_new

ADMIN = "auth-manager@exauceac.com"
ROOT = "auth-root@exauceac.com"
EDITOR = "auth-editor@exauceac.com"
CRM = "auth-crm@exauceac.com"

LEADS = f"{API_PREFIX}/admin/leads"
EXPORT = f"{LEADS}/export.csv"
NOTIFICATIONS = f"{API_PREFIX}/admin/notifications"

PREFIX = "lead-test-"


# ------------------------------------------------------------------ helpers ---


async def _purge(session: AsyncSession) -> None:
    """Efface les leads de test (et notifications/outbox associées)."""
    ids = [
        str(lead_id)
        for lead_id in (
            await session.execute(select(Lead.id).where(Lead.email.like(f"{PREFIX}%")))
        ).scalars()
    ]
    if ids:
        await session.execute(
            delete(Notification).where(Notification.payload["lead_id"].astext.in_(ids))
        )
        await session.execute(
            delete(OutboxEmail).where(OutboxEmail.payload["lead_id"].astext.in_(ids))
        )
        await session.execute(delete(Lead).where(Lead.id.in_(ids)))


async def _create(
    session: AsyncSession,
    *,
    suffix: str,
    status: str = "new",
    name: str = "Alice Test",
    subject: str = "Audit",
    message: str = "Message de test.",
    phone: str | None = "+221000000000",
    created_at: datetime | None = None,
) -> Lead:
    lead = Lead(
        name=name,
        email=f"{PREFIX}{suffix}@exauceac.com",
        phone=phone,
        subject=subject,
        message=message,
        lang="fr",
        status=status,
        created_at=created_at or datetime.now(UTC),
    )
    session.add(lead)
    await session.commit()
    return lead


async def _audit(session: AsyncSession, action: str, entity_id: uuid.UUID | None = None) -> Any:
    stmt = select(AuditLog).where(AuditLog.action == action)
    if entity_id is not None:
        stmt = stmt.where(AuditLog.entity_id == entity_id)
    stmt = stmt.order_by(AuditLog.at.desc(), AuditLog.id.desc()).limit(1)
    return (await session.execute(stmt)).scalar_one_or_none()


async def _status_only_user(session: AsyncSession) -> uuid.UUID:
    """Rôle jetable `leads:view` + `leads:status` (sans `leads:anonymize`)."""
    code = f"test_lead_status_{uuid.uuid4().hex[:10]}"
    role = Role(code=code, label="Test statut lead")
    session.add(role)
    await session.flush()
    permissions = list(
        (
            await session.execute(
                select(Permission).where(
                    Permission.module == "leads",
                    Permission.action.in_(("view", "status")),
                    Permission.lang.is_(None),
                )
            )
        ).scalars()
    )
    assert len(permissions) == 2, "permissions leads:view/status absentes du seed"
    for permission in permissions:
        session.add(RolePermission(role_id=role.id, permission_id=permission.id))
    user = User(
        email="auth-status@exauceac.com",
        display_name="Statut seul",
        password_hash=hash_password(AUTH_PASSWORD),
        is_active=True,
        default_lang="fr",
    )
    session.add(user)
    await session.flush()
    session.add(UserRole(user_id=user.id, role_id=role.id))
    await session.commit()
    return role.id


@pytest.fixture()
async def leads_env(auth_env: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:  # noqa: ANN001
    """Session de test nettoyée autour de chaque test."""
    session: AsyncSession = auth_env["session"]
    await _purge(session)
    await session.commit()
    try:
        yield auth_env
    finally:
        await _purge(session)
        await session.commit()


# --------------------------------------------------------------- gardes 401 ---


async def test_leads_require_session(client: TestClient) -> None:
    assert client.get(LEADS).status_code == 401
    assert client.get(EXPORT).status_code == 401
    assert client.get(f"{LEADS}/{uuid.uuid4()}").status_code == 401


async def test_leads_require_permission(
    client: TestClient, leads_env: dict[str, Any]
) -> None:  # noqa: ANN001
    csrf = login_admin(client, EDITOR)  # editor : aucun droit leads
    headers = {"X-CSRF-Token": csrf}
    assert client.get(LEADS).status_code == 403
    assert client.get(EXPORT).status_code == 403
    assert client.get(f"{LEADS}/{uuid.uuid4()}").status_code == 403
    assert (
        client.patch(
            f"{LEADS}/{uuid.uuid4()}/status",
            json={"status": "in_progress"},
            headers=headers,
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"{LEADS}/{uuid.uuid4()}/notes", json={"note": "x"}, headers=headers
        ).status_code
        == 403
    )


# -------------------------------------------------------------------- lecture ---


async def test_list_filters_and_pagination(
    client: TestClient, leads_env: dict[str, Any]
) -> None:  # noqa: ANN001
    session: AsyncSession = leads_env["session"]
    base = datetime(2099, 1, 1, tzinfo=UTC)
    first = await _create(session, suffix="list-a", created_at=base)
    second = await _create(
        session, suffix="list-b", created_at=base + timedelta(seconds=1)
    )
    third = await _create(
        session, suffix="list-c", status="done", created_at=base + timedelta(seconds=2)
    )

    login_admin(client, ADMIN)

    page = client.get(LEADS, params={"limit": 2})
    assert page.status_code == 200, page.text
    body = page.json()
    assert [item["id"] for item in body["items"]] == [str(third.id), str(second.id)]
    assert body["total"] >= 3
    assert set(body["items"][0]) == {
        "id",
        "name",
        "email",
        "phone",
        "subject",
        "message",
        "lang",
        "status",
        "assigned_to",
        "created_at",
        "notes",
    }

    offset = client.get(LEADS, params={"limit": 1, "offset": 1}).json()
    assert offset["items"][0]["id"] == str(second.id)

    done = client.get(LEADS, params={"status": "done", "limit": 100}).json()
    assert all(item["status"] == "done" for item in done["items"])
    assert str(third.id) in {item["id"] for item in done["items"]}
    assert str(first.id) not in {item["id"] for item in done["items"]}

    unknown = client.get(LEADS, params={"status": "bogus"})
    assert unknown.status_code == 422
    assert unknown.json()["code"] == "VALIDATION_ERROR"
    assert client.get(LEADS, params={"limit": 101}).status_code == 422
    assert client.get(LEADS, params={"offset": -1}).status_code == 422


async def test_detail_and_404(client: TestClient, leads_env: dict[str, Any]) -> None:  # noqa: ANN001
    session: AsyncSession = leads_env["session"]
    lead = await _create(session, suffix="detail", name="Bob Détail", phone=None)
    login_admin(client, ADMIN)

    response = client.get(f"{LEADS}/{lead.id}")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["id"] == str(lead.id)
    assert body["name"] == "Bob Détail"
    assert body["phone"] is None
    assert body["status"] == "new"
    assert body["notes"] == []
    assert body["created_at"].startswith("20")

    missing = client.get(f"{LEADS}/{uuid.uuid4()}")
    assert missing.status_code == 404
    assert missing.json()["code"] == "CONTENT_NOT_FOUND"


# -------------------------------------------------------------------- statut ---


async def test_status_transitions_and_audit(
    client: TestClient, leads_env: dict[str, Any]
) -> None:  # noqa: ANN001
    session: AsyncSession = leads_env["session"]
    lead = await _create(session, suffix="status")
    csrf = login_admin(client, ADMIN)
    headers = {"X-CSRF-Token": csrf}

    first = client.patch(
        f"{LEADS}/{lead.id}/status",
        json={"status": "in_progress", "note": "Premier contact"},
        headers=headers,
    )
    assert first.status_code == 200, first.text
    assert first.json()["status"] == "in_progress"
    assert first.json()["notes"][-1]["note"] == "Premier contact"
    assert first.json()["notes"][-1]["author_name"] == "Compte auth-manager"

    second = client.patch(
        f"{LEADS}/{lead.id}/status", json={"status": "done"}, headers=headers
    )
    assert second.status_code == 200, second.text
    assert second.json()["status"] == "done"

    blocked = client.patch(
        f"{LEADS}/{lead.id}/status", json={"status": "new"}, headers=headers
    )
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "INVALID_TRANSITION"

    status_audits = list(
        (
            await session.execute(
                select(AuditLog).where(
                    AuditLog.action == "lead.status_update",
                    AuditLog.entity_id == lead.id,
                )
            )
        ).scalars()
    )
    assert {(row.before_data or {}).get("status") for row in status_audits} >= {
        "new",
        "in_progress",
    }
    assert {(row.after_data or {}).get("status") for row in status_audits} >= {
        "in_progress",
        "done",
    }
    note_audit = await _audit(session, "lead.note_add", lead.id)
    assert note_audit is not None

    missing = client.patch(
        f"{LEADS}/{uuid.uuid4()}/status",
        json={"status": "in_progress"},
        headers=headers,
    )
    assert missing.status_code == 404


async def test_anonymization_erases_pii_and_is_terminal(
    client: TestClient, leads_env: dict[str, Any]
) -> None:  # noqa: ANN001
    session: AsyncSession = leads_env["session"]
    lead = await _create(
        session,
        suffix="pii",
        name="Personne Identifiable",
        subject="Sujet confidentiel",
        message="Message très personnel.",
    )
    csrf = login_admin(client, ADMIN)
    headers = {"X-CSRF-Token": csrf}

    response = client.patch(
        f"{LEADS}/{lead.id}/status", json={"status": "anonymized"}, headers=headers
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "anonymized"
    assert body["name"] == "Anonymisé"
    assert body["email"] != f"{PREFIX}pii@exauceac.com"
    assert body["phone"] is None
    assert body["subject"] == "Demande anonymisée"
    assert body["message"] == "[anonymisé]"

    audit = await _audit(session, "lead.anonymize", lead.id)
    assert audit is not None
    assert audit.before_data == {
        "name": "Personne Identifiable",
        "email": f"{PREFIX}pii@exauceac.com",
        "phone": "+221000000000",
    }
    assert audit.after_data == {"status": "anonymized"}

    terminal = client.patch(
        f"{LEADS}/{lead.id}/status", json={"status": "in_progress"}, headers=headers
    )
    assert terminal.status_code == 409
    assert terminal.json()["code"] == "INVALID_TRANSITION"


async def test_anonymize_requires_dedicated_permission(
    client: TestClient, leads_env: dict[str, Any]
) -> None:  # noqa: ANN001
    session: AsyncSession = leads_env["session"]
    lead = await _create(session, suffix="perm")
    role_id = await _status_only_user(session)
    try:
        csrf = login_admin(client, "auth-status@exauceac.com")
        headers = {"X-CSRF-Token": csrf}
        assert client.get(LEADS).status_code == 200
        allowed = client.patch(
            f"{LEADS}/{lead.id}/status",
            json={"status": "in_progress"},
            headers=headers,
        )
        assert allowed.status_code == 200, allowed.text

        denied = client.patch(
            f"{LEADS}/{lead.id}/status",
            json={"status": "anonymized"},
            headers=headers,
        )
        assert denied.status_code == 403
        assert denied.json()["code"] == "FORBIDDEN"

        await session.rollback()
        refreshed = (
            await session.execute(
                select(Lead)
                .where(Lead.id == lead.id)
                .execution_options(populate_existing=True)
            )
        ).scalar_one()
        assert refreshed.status == "in_progress"
        assert refreshed.name == "Alice Test"
    finally:
        # Le compte `auth-*` est purgé par `auth_env` ; on retire le rôle jetable.
        await session.execute(delete(Role).where(Role.id == role_id))
        await session.commit()


# --------------------------------------------------------------------- notes ---


async def test_add_note_and_validations(
    client: TestClient, leads_env: dict[str, Any]
) -> None:  # noqa: ANN001
    session: AsyncSession = leads_env["session"]
    lead = await _create(session, suffix="note")
    csrf = login_admin(client, ADMIN)
    headers = {"X-CSRF-Token": csrf}

    response = client.post(
        f"{LEADS}/{lead.id}/notes",
        json={"note": "Rappeler demain matin."},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["note"] == "Rappeler demain matin."
    assert body["author_name"] == "Compte auth-manager"

    detail = client.get(f"{LEADS}/{lead.id}").json()
    assert [note["id"] for note in detail["notes"]] == [body["id"]]

    audit = await _audit(session, "lead.note_add", lead.id)
    assert audit is not None
    assert audit.after_data == {"internal": True}

    empty = client.post(
        f"{LEADS}/{lead.id}/notes", json={"note": ""}, headers=headers
    )
    assert empty.status_code == 422
    missing = client.post(
        f"{LEADS}/{uuid.uuid4()}/notes", json={"note": "x"}, headers=headers
    )
    assert missing.status_code == 404


# -------------------------------------------------------------------- export ---


def _csv_rows(content: bytes) -> list[list[str]]:
    text = content.decode("utf-8")
    assert text.startswith("\ufeff")
    return list(csv.reader(io.StringIO(text[1:])))


async def test_export_csv_default_columns(client: TestClient, leads_env: dict[str, Any]) -> None:  # noqa: ANN001
    session: AsyncSession = leads_env["session"]
    base = datetime(2099, 2, 1, tzinfo=UTC)
    formula = await _create(
        session,
        suffix="export-formula",
        name="=SUM(A1)",
        message="message secret à ne pas exporter",
        created_at=base,
    )
    plain = await _create(
        session,
        suffix="export-plain",
        name="Alice Export",
        message="second message secret",
        created_at=base + timedelta(seconds=1),
    )
    anonymized = await _create(
        session,
        suffix="export-anon",
        status="anonymized",
        name="Anonymisé",
        created_at=base + timedelta(seconds=2),
    )

    login_admin(client, ADMIN)
    response = client.get(EXPORT)
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/csv")
    assert "charset=utf-8" in response.headers["content-type"]

    rows = _csv_rows(response.content)
    assert rows[0] == [
        "Référence",
        "Créée le",
        "Statut",
        "Nom",
        "E-mail",
        "Téléphone",
        "Sujet",
        "Langue",
    ]
    by_id = {row[0]: row for row in rows[1:]}
    # Date ISO 8601 UTC, stable et non traduite.
    assert by_id[str(plain.id)][1] == "2099-02-01T00:00:01+00:00"
    assert by_id[str(formula.id)][3] == "'=SUM(A1)"
    assert by_id[str(plain.id)][3] == "Alice Export"
    assert "message secret" not in response.text
    assert "second message secret" not in response.text
    assert str(anonymized.id) not in by_id

    expected_excluded = (
        await session.execute(
            select(func.count()).select_from(Lead).where(Lead.status == "anonymized")
        )
    ).scalar_one()
    assert int(response.headers["X-Anonymized-Excluded"]) == expected_excluded

    audit = await _audit(session, "lead.export")
    assert audit is not None
    assert audit.after_data["include_message"] is False
    assert audit.after_data["anonymized_excluded"] == expected_excluded


async def test_export_include_message_requires_mfa(
    client: TestClient, leads_env: dict[str, Any]
) -> None:  # noqa: ANN001
    session: AsyncSession = leads_env["session"]
    lead = await _create(
        session, suffix="export-message", message="contenu confidentiel"
    )
    login_admin(client, ADMIN)

    async def _set_mfa(*, secret: str | None, active: bool) -> None:
        await session.execute(
            update(User)
            .where(User.email == ADMIN)
            .values(mfa_secret=secret, mfa_active=active)
        )
        await session.commit()

    try:
        await _set_mfa(secret=None, active=False)
        enrollment = client.get(EXPORT, params={"include_message": "true"})
        assert enrollment.status_code == 403
        assert enrollment.json()["code"] == "MFA_REQUIRED"
        assert enrollment.json()["errors"][0]["code"] == "MFA_ENROLLMENT_REQUIRED"

        await _set_mfa(secret=TOTP_SECRET, active=False)
        verification = client.get(EXPORT, params={"include_message": "true"})
        assert verification.status_code == 403
        assert verification.json()["code"] == "MFA_REQUIRED"
        assert verification.json()["errors"][0]["code"] == "MFA_VERIFICATION_REQUIRED"

        await _set_mfa(secret=TOTP_SECRET, active=True)
        response = client.get(EXPORT, params={"include_message": "true"})
        assert response.status_code == 200, response.text
        rows = _csv_rows(response.content)
        assert rows[0][-1] == "Message"
        assert len(rows[0]) == 9
        by_id = {row[0]: row for row in rows[1:]}
        assert by_id[str(lead.id)][-1] == "contenu confidentiel"

        audit = await _audit(session, "lead.export")
        assert audit is not None
        assert audit.after_data["include_message"] is True
    finally:
        await _set_mfa(secret=TOTP_SECRET, active=True)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("=1+1", "'=1+1"),
        ("+33 6 00 00 00 00", "'+33 6 00 00 00 00"),
        ("-42", "'-42"),
        ("@import", "'@import"),
        ("Alice", "Alice"),
        ("", ""),
        (None, ""),
    ],
)
def test_csv_cell_neutralizes_formulas(value: Any, expected: str) -> None:
    assert csv_cell(value) == expected


# ------------------------------------------------------------- notifications ---


async def test_notifications_lead_new(client: TestClient, leads_env: dict[str, Any]) -> None:  # noqa: ANN001
    session: AsyncSession = leads_env["session"]
    lead = await _create(session, suffix="notif")
    recipients = await notify_lead_new(session, lead)
    await session.commit()

    expected_ids = {leads_env["users"][email] for email in (ADMIN, ROOT, CRM)}
    assert recipients >= len(expected_ids)
    rows = list(
        (
            await session.execute(
                select(Notification).where(Notification.user_id.in_(expected_ids))
            )
        ).scalars()
    )
    assert {row.user_id for row in rows} == expected_ids
    assert all(row.kind == "lead_new" for row in rows)
    assert all((row.payload or {}).get("lead_id") == str(lead.id) for row in rows)

    editor_rows = list(
        (
            await session.execute(
                select(Notification).where(
                    Notification.user_id == leads_env["users"][EDITOR]
                )
            )
        ).scalars()
    )
    assert editor_rows == []

    csrf = login_admin(client, ADMIN)
    headers = {"X-CSRF-Token": csrf}
    listing = client.get(NOTIFICATIONS)
    assert listing.status_code == 200
    item = next(
        entry for entry in listing.json()["items"] if entry["lead_id"] == str(lead.id)
    )
    assert item["kind"] == "lead_new"
    assert item["title"] == NOTIFICATION_TITLE
    assert item["read_at"] is None

    read = client.post(f"{NOTIFICATIONS}/{item['id']}/read", headers=headers)
    assert read.status_code == 204

    root_notification = next(
        row for row in rows if row.user_id == leads_env["users"][ROOT]
    )
    cross_user = client.post(
        f"{NOTIFICATIONS}/{root_notification.id}/read", headers=headers
    )
    assert cross_user.status_code == 404
