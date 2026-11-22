"""Lecture des paramètres du site (`site_settings`) — valeurs JSONB dépliées.

Convention de stockage : un scalaire/liste est enveloppé dans `{"value": X}` ;
un objet est stocké tel quel (cf. `PUT /admin/settings/{group_key}`).
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.site import SiteSetting


def unwrap(value: dict[str, Any]) -> Any:
    """`{"value": X}` → X ; toute autre structure JSONB passe telle quelle."""
    if set(value) == {"value"}:
        return value["value"]
    return value


def wrap(value: Any) -> dict[str, Any]:
    """Scalaire/liste → wrapper JSONB ; les objets passent tels quels."""
    return value if isinstance(value, dict) else {"value": value}


async def read_group(session: AsyncSession, group_key: str) -> dict[str, Any]:
    """Toutes les clés d'un groupe, valeurs dépliées."""
    rows = (
        await session.execute(select(SiteSetting).where(SiteSetting.group_key == group_key))
    ).scalars()
    return {row.setting_key: unwrap(row.value) for row in rows}


async def read_setting(
    session: AsyncSession,
    group_key: str,
    setting_key: str,
    default: Any = None,
) -> Any:
    """Valeur d'une clé, ou `default` si la ligne n'existe pas."""
    row = (
        await session.execute(
            select(SiteSetting).where(
                SiteSetting.group_key == group_key,
                SiteSetting.setting_key == setting_key,
            )
        )
    ).scalar_one_or_none()
    if row is None:
        return default
    return unwrap(row.value)
