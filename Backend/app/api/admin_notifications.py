"""Notifications in-app — contrat `/admin/notifications` (EF-703).

Le modèle est **per-user** (`notifications.user_id NOT NULL`) : la liste et
la marque-lecture ne portent que sur les lignes de l'utilisateur courant.
La CRÉATION est câblée à la soumission d'un lead : une ligne `lead_new` par
compte actif portant `leads:view` (tranche 2, cf. mock-divergences §15).
"""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, require
from app.core.db import get_session
from app.core.errors import ApiError
from app.models.leads import Notification

router = APIRouter(prefix="/admin/notifications", tags=["admin-notifications"])

MAX_LIMIT = 100


def notification_payload(notification: Notification) -> dict[str, Any]:
    """Corps `AdminNotification` du contrat (titre/lead_id dérivés du payload)."""
    payload = notification.payload or {}
    return {
        "id": str(notification.id),
        "kind": notification.kind,
        "title": payload.get("title"),
        "lead_id": payload.get("lead_id"),
        "read_at": notification.read_at,
        "created_at": notification.created_at,
    }


@router.get("")
async def list_notifications(
    ctx: Annotated[AuthContext, Depends(require("leads", "view"))],
    db: Annotated[AsyncSession, Depends(get_session)],
    unread_only: bool = False,
    limit: int = 20,
) -> dict[str, Any]:
    """Notifications de l'utilisateur courant : `{items, unread_count}`."""
    if not 1 <= limit <= MAX_LIMIT:
        raise ApiError(
            422, "VALIDATION_ERROR", f"limit doit être compris entre 1 et {MAX_LIMIT}."
        )

    scope = Notification.user_id == ctx.user.id
    unread_count = (
        await db.execute(
            select(func.count())
            .select_from(Notification)
            .where(scope, Notification.read_at.is_(None))
        )
    ).scalar_one()
    filters = [scope] + ([Notification.read_at.is_(None)] if unread_only else [])
    rows = (
        await db.execute(
            select(Notification)
            .where(*filters)
            .order_by(Notification.created_at.desc(), Notification.id.desc())
            .limit(limit)
        )
    ).scalars()
    return {
        "items": [notification_payload(notification) for notification in rows],
        "unread_count": unread_count,
    }


@router.post("/{notification_id}/read", status_code=204)
async def mark_read(
    notification_id: uuid.UUID,
    ctx: Annotated[AuthContext, Depends(require("leads", "view"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    """Marque une notification (de l'utilisateur courant) comme lue — 204/404."""
    notification = (
        await db.execute(
            select(Notification).where(
                Notification.id == notification_id, Notification.user_id == ctx.user.id
            )
        )
    ).scalar_one_or_none()
    if notification is None:
        raise ApiError(404, "CONTENT_NOT_FOUND", "Notification introuvable.")
    if notification.read_at is None:
        notification.read_at = func.now()
        await db.commit()
    return Response(status_code=204)


__all__ = ["notification_payload", "router"]
