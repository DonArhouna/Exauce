"""Paramètres du site back-office — contrat `/admin/settings` (EF-510).

La table `site_settings` porte des valeurs JSONB ; la convention partagée avec
`public_content` est le wrapper `{"value": X}` pour un scalaire. Les endpoints
admin exposent la valeur nue (le wrapper est réécrit à l'enregistrement).
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, require
from app.core.db import get_session
from app.core.errors import ApiError
from app.models.site import SiteSetting
from app.services.audit import record_audit

router = APIRouter(prefix="/admin/settings", tags=["admin-settings"])

#: Groupes ouverts au contrat (`GET /admin/settings/{group_key}` enum).
GROUP_KEYS = frozenset(
    {
        "identity",
        "contact",
        "cookies",
        "ui_copy",
        "features",
        "seo",
        "retention",
        "partners",
    }
)


def unwrap(value: dict[str, Any]) -> Any:
    """`{"value": X}` → X ; toute autre structure JSONB passe telle quelle."""
    if set(value) == {"value"}:
        return value["value"]
    return value


def wrap(value: Any) -> dict[str, Any]:
    """Scalaire → wrapper JSONB ; les dict passent tels quels."""
    return value if isinstance(value, dict) else {"value": value}


async def _groups(session: AsyncSession) -> dict[str, dict[str, Any]]:
    rows = (await session.execute(select(SiteSetting).order_by(SiteSetting.group_key))).scalars()
    grouped: dict[str, dict[str, Any]] = {}
    for row in rows:
        grouped.setdefault(row.group_key, {})[row.setting_key] = unwrap(row.value)
    return grouped


@router.get("")
async def list_settings(
    ctx: Annotated[AuthContext, Depends(require("settings", "view"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> list[dict[str, Any]]:
    """Groupes de paramètres (seuls les groupes existants apparaissent)."""
    grouped = await _groups(db)
    return [
        {"group_key": group_key, "settings": settings}
        for group_key, settings in sorted(grouped.items())
    ]


@router.get("/{group_key}")
async def get_group(
    group_key: str,
    ctx: Annotated[AuthContext, Depends(require("settings", "view"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    """Paramètres d'un groupe ; 404 si le groupe n'a aucun réglage."""
    if group_key not in GROUP_KEYS:
        raise ApiError(
            422, "VALIDATION_ERROR", f"Groupe inconnu : {', '.join(sorted(GROUP_KEYS))}."
        )
    grouped = await _groups(db)
    if group_key not in grouped:
        raise ApiError(404, "CONTENT_NOT_FOUND", f"Aucun réglage pour « {group_key} ».")
    return {"group_key": group_key, "settings": grouped[group_key]}


@router.put("/{group_key}")
async def put_group(
    group_key: str,
    payload: dict[str, Any],
    request: Request,
    ctx: Annotated[AuthContext, Depends(require("settings", "edit"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    """Enregistre un groupe : clés mises à jour ou créées, clés absentes du
    corps conservées (enregistrement par formulaire, clé par clé côté SPA)."""
    if group_key not in GROUP_KEYS:
        raise ApiError(
            422, "VALIDATION_ERROR", f"Groupe inconnu : {', '.join(sorted(GROUP_KEYS))}."
        )
    if not isinstance(payload, dict) or not payload:
        raise ApiError(422, "VALIDATION_ERROR", "Corps de réglages attendu (objet non vide).")

    existing = {
        row.setting_key: row
        for row in (
            await db.execute(select(SiteSetting).where(SiteSetting.group_key == group_key))
        ).scalars()
    }
    before = {key: unwrap(row.value) for key, row in existing.items()}

    for key, value in payload.items():
        if not key or len(key) > 40 or not key.replace("_", "").isalnum():
            raise ApiError(422, "VALIDATION_ERROR", f"Clé de réglage invalide : « {key} ».")
        wrapped = wrap(value)
        row = existing.get(key)
        if row is None:
            db.add(
                SiteSetting(
                    group_key=group_key,
                    setting_key=key,
                    value=wrapped,
                    updated_by=ctx.user.id,
                )
            )
        else:
            row.value = wrapped
            row.updated_by = ctx.user.id
    await record_audit(
        db,
        action="settings.update",
        entity_type="settings",
        actor=ctx.user,
        before={"group_key": group_key, **before},
        after={"group_key": group_key, **payload},
        ip=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )
    await db.commit()

    grouped = await _groups(db)
    return {"group_key": group_key, "settings": grouped[group_key]}


__all__ = ["GROUP_KEYS", "router", "unwrap", "wrap"]
