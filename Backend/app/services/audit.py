"""Journal d'audit append-only — ENF-701 / EF-901 (doc 08 §4).

Aucune mise à jour ni suppression : la table ne porte que des INSERT. Le
service ne fait pas de commit : l'appelant garde la main sur la transaction
(écriture atomique avec la mutation auditée).
"""

from __future__ import annotations

import ipaddress
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth import User
from app.models.leads import AuditLog

ACTIONS = frozenset(
    {
        "user.create",
        "user.update",
        "user.deactivate",
        "user.mfa_reset",
        "user.login",
        "user.profile_update",
        "settings.update",
        "settings.update_request",
        "role.create",
        "role.update",
        "role.delete",
        "page.create",
        "page.update",
        "page.delete",
        "page.translation",
        "page.workflow",
        "page.publish",
        "section.create",
        "section.update",
        "section.delete",
        "section.move",
        "section.translation",
        "publication.create",
        "publication.update",
        "publication.delete",
        "publication.media_add",
        "publication.media_remove",
        "tree.create",
        "tree.update",
        "tree.move",
        "tree.translation",
        "tree.delete",
        "tree.restore",
        "sector.create",
        "sector.update",
        "sector.delete",
        "sector.workflow",
        "sector.publish",
        "intervention.create",
        "intervention.update",
        "intervention.delete",
        "intervention.workflow",
        "intervention.publish",
        "partner.create",
        "partner.update",
        "partner.delete",
        "partner.workflow",
        "partner.publish",
        "office.create",
        "office.update",
        "office.delete",
        "team.create",
        "team.update",
        "team.delete",
        "media.upload",
        "media.update",
        "media.replace",
        "media.delete",
        "redirect.create",
        "redirect.update",
        "redirect.delete",
        "lead.status_update",
        "lead.note_add",
        "lead.anonymize",
        "lead.export",
        "lead.assign",
        "notification.read",
    }
)


def actor_identity(user: User | None) -> tuple[str, uuid.UUID | None, str | None]:
    """Triplet (actor_type, actor_id, actor_name) pour la ligne d'audit."""
    if user is None:
        return "system", None, None
    return "user", user.id, user.display_name


def valid_ip(host: str | None) -> str | None:
    """IP valide pour une colonne INET, sinon `None` (TestClient : hôte fictif)."""
    if not host:
        return None
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return None
    return host


async def record_audit(
    session: AsyncSession,
    *,
    action: str,
    entity_type: str,
    entity_id: uuid.UUID | None = None,
    actor: User | None = None,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
    ip: str | None = None,
    user_agent: str | None = None,
    at: datetime | None = None,
) -> AuditLog:
    """Insère une entrée d'audit (flush, sans commit)."""
    if action not in ACTIONS:
        raise ValueError(f"Action d'audit inconnue : {action}")
    actor_type, actor_id, _actor_name = actor_identity(actor)
    entry = AuditLog(
        at=at or datetime.now(UTC),
        actor_type=actor_type,
        actor_id=actor_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        before_data=before,
        after_data=after,
        ip=valid_ip(ip),
        user_agent=user_agent[:400] if user_agent else None,
    )
    session.add(entry)
    await session.flush()
    return entry


__all__ = ["ACTIONS", "actor_identity", "record_audit", "valid_ip"]
