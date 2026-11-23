"""Rôles et registre de permissions back-office — `/admin/roles`, `/admin/permissions`.

Lecture seule en v1 : le contrat n'ouvre pas le registre en écriture
(l'écart est consigné dans `Backoffice/docs/mock-divergences.md` §13-4).
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, require
from app.core.db import get_session
from app.models.auth import Permission, Role, RolePermission

router = APIRouter(tags=["admin-rbac"])


def permission_payload(permission: Permission) -> dict[str, Any]:
    """Corps `Permission` du contrat."""
    return {
        "id": str(permission.id),
        "module": permission.module,
        "action": permission.action,
        "lang": permission.lang,
    }


@router.get("/admin/roles")
async def list_roles(
    ctx: Annotated[AuthContext, Depends(require("users", "view"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> list[dict[str, Any]]:
    """Rôles semés avec leurs permissions effectives (ordre stable)."""
    roles = (await db.execute(select(Role).order_by(Role.code))).scalars().all()
    links = (
        await db.execute(
            select(RolePermission.role_id, Permission)
            .join(Permission, Permission.id == RolePermission.permission_id)
            .order_by(Permission.module, Permission.action, Permission.lang)
        )
    ).all()
    by_role: dict[Any, list[Permission]] = {}
    for role_id, permission in links:
        by_role.setdefault(role_id, []).append(permission)
    return [
        {
            "id": str(role.id),
            "code": role.code,
            "label": role.label,
            "permissions": [permission_payload(p) for p in by_role.get(role.id, [])],
        }
        for role in roles
    ]


@router.get("/admin/permissions")
async def list_permissions(
    ctx: Annotated[AuthContext, Depends(require("settings", "view"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> list[dict[str, Any]]:
    """Registre fermé des permissions (module × action × langue)."""
    permissions = (
        (
            await db.execute(
                select(Permission).order_by(Permission.module, Permission.action, Permission.lang)
            )
        )
        .scalars()
        .all()
    )
    return [permission_payload(permission) for permission in permissions]


__all__ = ["router"]
