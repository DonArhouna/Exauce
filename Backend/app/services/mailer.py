"""Envoi d'e-mails transactionnels vers MailHog en dev (page 11 §3).

Les messages sont mis en file dans `outbox_emails` et délivrés par le
dispatcher (`app.services.outbox`) : reprise avec backoff, abandon après
5 tentatives. Un échec de transport n'est jamais une erreur HTTP.
"""

from __future__ import annotations

import asyncio
import logging
import smtplib
from collections.abc import Sequence
from email.message import EmailMessage

from app.core.config import get_settings

logger = logging.getLogger(__name__)


def _send_sync(message: EmailMessage) -> None:
    settings = get_settings()
    with smtplib.SMTP(
        settings.mailhog_host,
        settings.mailhog_port,
        timeout=settings.mailhog_timeout_seconds,
    ) as smtp:
        smtp.send_message(message)


async def send_mail(*, to: str | Sequence[str], subject: str, body: str) -> bool:
    """Envoie un mail texte ; `False` si le transport échoue (jamais de 500).

    `to` accepte plusieurs destinataires : un seul message est envoyé, donc un
    échec ne peut pas provoquer un renvoi partiel vers certains destinataires.
    """
    settings = get_settings()
    recipients = [to] if isinstance(to, str) else list(to)
    message = EmailMessage()
    message["From"] = settings.mail_from
    message["To"] = ", ".join(recipients)
    message["Subject"] = subject
    message.set_content(body)
    try:
        await asyncio.to_thread(_send_sync, message)
    except (OSError, smtplib.SMTPException) as exc:
        logger.error(
            "échec d'envoi à %s:%s (%s)", settings.mailhog_host, settings.mailhog_port, exc
        )
        return False
    return True
