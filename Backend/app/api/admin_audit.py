"""Journal d'audit back-office — contrat `GET /admin/audit` (ENF-701 / EF-901).

Lecture seule : le journal est append-only, aucune route d'écriture. Le tri
est `at` descendant (les plus récents d'abord), `actor_name` vient d'une
jointure sur `users` (NULL pour les entrées `system`).
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, require
from app.core.db import get_session
from app.core.errors import ApiError
from app.models.auth import User
from app.models.leads import AuditLog

router = APIRouter(prefix="/admin/audit", tags=["admin-audit"])

#: Plafond raisonnable : le contrat ne fixe pas de maximum explicite.
MAX_LIMIT = 200


def audit_payload(entry: AuditLog, actor_name: str | None = None) -> dict[str, Any]:
    """Corps `AuditEntry` du contrat."""
    return {
        "id": str(entry.id),
        "at": entry.at,
        "actor_type": entry.actor_type,
        "actor_name": actor_name,
        "action": entry.action,
        "entity_type": entry.entity_type,
        "entity_id": entry.entity_id,
        "ip": entry.ip,
    }


@router.get("")
async def list_audit(
    ctx: Annotated[AuthContext, Depends(require("audit", "view"))],
    db: Annotated[AsyncSession, Depends(get_session)],
    entity_type: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """Entrées d'audit paginées : `{items, total}`."""
    if not 1 <= limit <= MAX_LIMIT:
        raise ApiError(
            422, "VALIDATION_ERROR", f"limit doit être compris entre 1 et {MAX_LIMIT}."
        )
    if offset < 0:
        raise ApiError(422, "VALIDATION_ERROR", "offset doit être positif ou nul.")

    filters = [AuditLog.entity_type == entity_type] if entity_type else []

    total = (
        await db.execute(select(func.count()).select_from(AuditLog).where(*filters))
    ).scalar_one()
    query = (
        select(AuditLog, User.display_name)
        .outerjoin(User, User.id == AuditLog.actor_id)
        .where(*filters)
        .order_by(AuditLog.at.desc(), AuditLog.id.desc())
        .limit(limit)
        .offset(offset)
    )
    rows = (await db.execute(query)).all()
    return {
        "items": [audit_payload(entry, name) for entry, name in rows],
        "total": total,
    }


__all__ = ["audit_payload", "router"]
