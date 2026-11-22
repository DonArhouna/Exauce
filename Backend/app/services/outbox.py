"""Dispatcher d'`outbox_emails` — reprise et abandon (tranche 2).

Idempotence : la ligne est verrouillée (`FOR UPDATE SKIP LOCKED`) avant
l'envoi, puis passée à `sent` **dans la même transaction** que l'envoi. Deux
dispatchers concurrents ne peuvent donc pas envoyer la même ligne.

Un échec de transport n'est jamais bloquant : la ligne reste en base, passe
en `pending` avec un `scheduled_at` de reprise (1/5/15/60/240 min), puis en
`abandoned` après la 5e tentative — avec une alerte aux administrateurs.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.auth import Role, User, UserRole
from app.models.leads import OutboxEmail
from app.services.leads import alert_recipients
from app.services.mailer import send_mail

logger = logging.getLogger(__name__)

#: Reprises après échec (minutes) — 5 tentatives au total.
BACKOFF_MINUTES: tuple[int, ...] = (1, 5, 15, 60, 240)
MAX_ATTEMPTS = len(BACKOFF_MINUTES)

LEAD_ALERT_TEMPLATE = "lead_alert"
ABANDON_ALERT_TEMPLATE = "outbox_abandoned"


async def _admin_emails(session: AsyncSession) -> list[str]:
    """Comptes actifs `admin` ou `super_admin` (destinataires de l'abandon)."""
    rows = (
        await session.execute(
            select(User.email)
            .join(UserRole, UserRole.user_id == User.id)
            .join(Role, Role.id == UserRole.role_id)
            .where(Role.code.in_(("admin", "super_admin")), User.is_active.is_(True))
            .distinct()
            .order_by(User.email)
        )
    ).scalars()
    return list(rows)


async def _deliver(session: AsyncSession, row: OutboxEmail) -> tuple[bool, str | None, bool]:
    """Rend le message ; `(ok, motif, permanent)` — `permanent` = aucun retry."""
    settings = get_settings()
    if row.template_key == LEAD_ALERT_TEMPLATE:
        recipients = await alert_recipients(session)
        if not recipients:
            return False, "aucun destinataire valide", True
        body = (
            "Une nouvelle demande de contact a été déposée.\n\n"
            f"Ouvrir le Backoffice : {settings.admin_base_url}/demandes\n"
        )
        sent = await send_mail(
            to=recipients, subject="Nouvelle demande de contact", body=body
        )
        return sent, None if sent else "échec du transport SMTP", False

    if row.template_key == ABANDON_ALERT_TEMPLATE:
        recipients = await _admin_emails(session)
        if not recipients:
            return False, "aucun administrateur actif", True
        payload = row.payload or {}
        body = (
            f"L'alerte {payload.get('outbox_id', row.id)} "
            f"({payload.get('template_key', '?')}) a été abandonnée après "
            f"{MAX_ATTEMPTS} tentatives.\n"
            f"Dernière erreur : {payload.get('last_error', 'inconnue')}\n"
        )
        sent = await send_mail(to=recipients, subject="Alerte e-mail abandonnée", body=body)
        return sent, None if sent else "échec du transport SMTP", False

    return False, f"modèle inconnu : {row.template_key}", True


def _enqueue_abandon_alert(session: AsyncSession, row: OutboxEmail) -> None:
    """Alerte les admins qu'une ligne vient d'être abandonnée (une seule fois)."""
    session.add(
        OutboxEmail(
            template_key=ABANDON_ALERT_TEMPLATE,
            payload={
                "template_key": row.template_key,
                "last_error": row.last_error,
                "outbox_id": str(row.id),
            },
            lang=row.lang,
            status="pending",
        )
    )


async def dispatch_once(session: AsyncSession, *, limit: int = 20) -> dict[str, int]:
    """Traite les lignes échues ; retourne `{sent, retried, abandoned, failed}`."""
    now = datetime.now(UTC)
    rows = list(
        (
            await session.execute(
                select(OutboxEmail)
                .where(
                    OutboxEmail.status == "pending",
                    or_(
                        OutboxEmail.scheduled_at.is_(None),
                        OutboxEmail.scheduled_at <= now,
                    ),
                )
                .order_by(OutboxEmail.id)
                .limit(limit)
                .with_for_update(skip_locked=True)
            )
        ).scalars()
    )

    counts = {"sent": 0, "retried": 0, "abandoned": 0, "failed": 0}
    for row in rows:
        ok, error, permanent = await _deliver(session, row)
        if ok:
            row.status = "sent"
            row.sent_at = datetime.now(UTC)
            row.last_error = None
            counts["sent"] += 1
        elif permanent:
            row.status = "failed"
            row.last_error = error
            counts["failed"] += 1
            logger.warning(
                "outbox : ligne non délivrable",
                extra={"outbox_id": str(row.id), "reason": error},
            )
        else:
            row.retry_count += 1
            row.last_error = (error or "échec inconnu")[:500]
            if row.retry_count >= MAX_ATTEMPTS:
                row.status = "abandoned"
                counts["abandoned"] += 1
                if row.template_key != ABANDON_ALERT_TEMPLATE:
                    _enqueue_abandon_alert(session, row)
                logger.error(
                    "outbox : alerte abandonnée",
                    extra={"outbox_id": str(row.id), "attempts": row.retry_count},
                )
            else:
                row.scheduled_at = datetime.now(UTC) + backoff_for(row.retry_count)
                counts["retried"] += 1
        await session.commit()

    return counts


def backoff_for(attempt: int) -> timedelta:
    """Délai de reprise pour la tentative `attempt` (1-based), borné."""
    index = min(max(attempt, 1), MAX_ATTEMPTS) - 1
    return timedelta(minutes=BACKOFF_MINUTES[index])


__all__ = [
    "ABANDON_ALERT_TEMPLATE",
    "BACKOFF_MINUTES",
    "LEAD_ALERT_TEMPLATE",
    "MAX_ATTEMPTS",
    "backoff_for",
    "dispatch_once",
]
