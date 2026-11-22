"""Tests du dispatcher `outbox_emails` — reprise, abandon, destinataires.

Le transport SMTP est monkeypatché : aucun MailHog n'est requis. Chaque cas
vérifie l'idempotence (pas de double envoi), le backoff 1/5/15/60/240 min,
l'abandon après 5 tentatives avec alerte aux administrateurs, et les règles de
résolution des destinataires (`contact.lead_alert_recipients`).
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.ratelimit import reset_contact_limiter
from app.models.idempotency import IdempotencyKey
from app.models.leads import Lead, Notification, OutboxEmail
from app.models.site import SiteSetting
from app.services import outbox as dispatcher
from app.services.contact import ContactRequest, submit_contact
from app.services.leads import alert_recipients
from app.services.outbox import (
    ABANDON_ALERT_TEMPLATE,
    BACKOFF_MINUTES,
    LEAD_ALERT_TEMPLATE,
    MAX_ATTEMPTS,
    backoff_for,
    dispatch_once,
)

ADMIN = "auth-manager@exauceac.com"
ROOT = "auth-root@exauceac.com"
CRM = "auth-crm@exauceac.com"

TEMPLATES = (LEAD_ALERT_TEMPLATE, ABANDON_ALERT_TEMPLATE)


async def _clear(session: AsyncSession) -> None:
    await session.execute(delete(OutboxEmail).where(OutboxEmail.template_key.in_(TEMPLATES)))
    await session.commit()


@pytest.fixture()
async def outbox_env(
    auth_env: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[dict[str, Any]]:
    """Session isolée + faux transport ; le dispatcher applicatif est coupé."""
    session: AsyncSession = auth_env["session"]
    await _clear(session)
    sent: list[dict[str, Any]] = []
    state = {"ok": True}

    async def fake_send_mail(
        *, to: str | list[str], subject: str, body: str
    ) -> bool:
        sent.append({"to": to, "subject": subject, "body": body})
        return bool(state["ok"])

    monkeypatch.setattr(dispatcher, "send_mail", fake_send_mail)
    try:
        yield {**auth_env, "sent": sent, "state": state}
    finally:
        await _clear(session)


async def _enqueue(
    session: AsyncSession, *, template_key: str = LEAD_ALERT_TEMPLATE
) -> OutboxEmail:
    row = OutboxEmail(
        template_key=template_key,
        payload={"lead_id": str(uuid.uuid4())},
        lang="fr",
        status="pending",
    )
    session.add(row)
    await session.commit()
    return row


async def test_lead_alert_body_never_contains_prospect_data(
    outbox_env: dict[str, Any],
) -> None:  # noqa: ANN001
    """Bout en bout : les données du prospect restent hors de l'e-mail d'alerte.

    La soumission réelle passe par `POST /contact` (service) : le payload de
    l'outbox ne porte que `lead_id`, et le gabarit ne rend que le lien
    `ADMIN_BASE_URL`. Nom, e-mail, téléphone, sujet et message sont donc absents
    du sujet comme du corps.
    """
    session: AsyncSession = outbox_env["session"]
    sent: list[dict[str, Any]] = outbox_env["sent"]
    reset_contact_limiter()
    key = str(uuid.uuid4())
    pii = {
        "name": "Nom-PII-9988",
        "email": "prospect-pii-9988@example.com",
        "phone": "+33 6 99 88 77 66",
        "subject": "Objet-PII-9988",
        "message": "Message-PII-9988 à ne jamais transmettre.",
    }
    payload = ContactRequest(**pii, elapsed_ms=3000)
    result = await submit_contact(
        session, payload=payload, idempotency_key=key, client_key="pii-test"
    )
    lead_id = uuid.UUID(result.body["id"])

    try:
        counts = await dispatch_once(session)
        assert counts["sent"] == 1
        assert len(sent) == 1
        message = sent[0]
        for value in pii.values():
            assert value not in message["subject"]
            assert value not in message["body"]
        assert get_settings().admin_base_url in message["body"]
    finally:
        await session.execute(
            delete(Notification).where(Notification.payload["lead_id"].astext == str(lead_id))
        )
        await session.execute(
            delete(OutboxEmail).where(
                OutboxEmail.payload["lead_id"].astext == str(lead_id)
            )
        )
        await session.execute(delete(Lead).where(Lead.id == lead_id))
        await session.execute(delete(IdempotencyKey).where(IdempotencyKey.key == key))
        await session.commit()


async def _revive(session: AsyncSession, row: OutboxEmail) -> None:
    """Rend la ligne échue (le backoff est testé séparément)."""
    row.scheduled_at = datetime.now(UTC) - timedelta(seconds=1)
    await session.commit()


def test_backoff_sequence() -> None:
    assert BACKOFF_MINUTES == (1, 5, 15, 60, 240)
    assert [backoff_for(n).total_seconds() / 60 for n in range(1, 6)] == [1, 5, 15, 60, 240]
    assert MAX_ATTEMPTS == 5
    # Bornes : une tentative hors plage retombe sur la première/dernière valeur.
    assert backoff_for(0) == timedelta(minutes=1)
    assert backoff_for(99) == timedelta(minutes=240)


async def test_dispatch_sends_once_without_pii(outbox_env: dict[str, Any]) -> None:  # noqa: ANN001
    session: AsyncSession = outbox_env["session"]
    sent: list[dict[str, Any]] = outbox_env["sent"]
    row = await _enqueue(session)

    counts = await dispatch_once(session)

    assert counts == {"sent": 1, "retried": 0, "abandoned": 0, "failed": 0}
    assert row.status == "sent"
    assert row.sent_at is not None
    assert row.last_error is None
    assert len(sent) == 1
    assert sent[0]["subject"] == "Nouvelle demande de contact"
    assert "nouvelle demande de contact" in sent[0]["body"].lower()
    assert get_settings().admin_base_url in sent[0]["body"]
    # Aucune donnée personnelle : le payload ne porte que l'identifiant du lead.
    assert "lead_id" not in sent[0]["body"]

    # Deuxième passage : rien n'est renvoyé (idempotence).
    again = await dispatch_once(session)
    assert again == {"sent": 0, "retried": 0, "abandoned": 0, "failed": 0}
    assert len(sent) == 1


async def test_dispatch_retries_then_succeeds(outbox_env: dict[str, Any]) -> None:  # noqa: ANN001
    session: AsyncSession = outbox_env["session"]
    sent: list[dict[str, Any]] = outbox_env["sent"]
    state: dict[str, Any] = outbox_env["state"]
    state["ok"] = False
    row = await _enqueue(session)

    first = await dispatch_once(session)

    assert first["retried"] == 1
    assert row.status == "pending"
    assert row.retry_count == 1
    assert row.scheduled_at is not None
    schedule = row.scheduled_at
    if schedule.tzinfo is None:  # pragma: no cover - PostgreSQL renvoie UTC
        schedule = schedule.replace(tzinfo=UTC)
    assert timedelta(minutes=0.5) < schedule - datetime.now(UTC) < timedelta(minutes=2)

    # Pas encore échue : aucune tentative supplémentaire (seule la première
    # tentative, en échec, a été tracée par le faux transport).
    skipped = await dispatch_once(session)
    assert skipped["retried"] == 0 and len(sent) == 1

    state["ok"] = True
    await _revive(session, row)
    second = await dispatch_once(session)

    assert second["sent"] == 1
    assert row.status == "sent"
    assert row.retry_count == 1
    assert len(sent) == 2


async def test_dispatch_abandons_after_five_attempts_and_alerts(outbox_env: dict[str, Any]) -> None:  # noqa: ANN001,E501
    session: AsyncSession = outbox_env["session"]
    sent: list[dict[str, Any]] = outbox_env["sent"]
    state: dict[str, Any] = outbox_env["state"]
    state["ok"] = False
    row = await _enqueue(session)

    for attempt in range(1, MAX_ATTEMPTS + 1):
        if attempt > 1:
            await _revive(session, row)
        counts = await dispatch_once(session)
        if attempt < MAX_ATTEMPTS:
            assert counts["retried"] == 1, (attempt, counts)
        else:
            assert counts["abandoned"] == 1, (attempt, counts)

    assert row.status == "abandoned"
    assert row.retry_count == MAX_ATTEMPTS
    assert row.last_error
    assert len(sent) == MAX_ATTEMPTS  # 5 tentatives en échec, aucun envoi réussi

    alerts = list(
        (
            await session.execute(
                select(OutboxEmail).where(
                    OutboxEmail.template_key == ABANDON_ALERT_TEMPLATE
                )
            )
        ).scalars()
    )
    assert len(alerts) == 1
    assert alerts[0].payload["outbox_id"] == str(row.id)

    # L'alerte d'abandon part aux administrateurs actifs.
    state["ok"] = True
    await _revive(session, alerts[0])
    counts = await dispatch_once(session)
    assert counts["sent"] == 1
    assert sent[-1]["subject"] == "Alerte e-mail abandonnée"
    recipients = sent[-1]["to"]
    assert isinstance(recipients, list)
    assert ADMIN in recipients and ROOT in recipients


async def _set_recipients(session: AsyncSession, value: list[str]) -> None:
    row = (
        await session.execute(
            select(SiteSetting).where(
                SiteSetting.group_key == "contact",
                SiteSetting.setting_key == "lead_alert_recipients",
            )
        )
    ).scalar_one_or_none()
    if row is None:
        session.add(
            SiteSetting(
                group_key="contact",
                setting_key="lead_alert_recipients",
                value={"value": value},
                is_translatable=False,
            )
        )
    else:
        row.value = {"value": value}
    await session.commit()


async def test_alert_recipients_rules(outbox_env: dict[str, Any]) -> None:  # noqa: ANN001
    session: AsyncSession = outbox_env["session"]
    try:
        # Liste configurée : seuls les comptes actifs `leads:view` retenus ;
        # un destinataire invalide est ignoré (pas retiré de la liste).
        await _set_recipients(session, [ADMIN, "ghost@exauceac.com"])
        recipients = await alert_recipients(session)
        assert ADMIN in recipients
        assert "ghost@exauceac.com" not in recipients

        # Aucun destinataire valide → repli sur les administrateurs actifs.
        await _set_recipients(session, ["ghost@exauceac.com"])
        recipients = await alert_recipients(session)
        assert ADMIN in recipients
        assert "ghost@exauceac.com" not in recipients

        # Liste vide → comptes `crm` actifs.
        await _set_recipients(session, [])
        recipients = await alert_recipients(session)
        assert CRM in recipients
    finally:
        await _set_recipients(session, [])
