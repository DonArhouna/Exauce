"""Catalogue des types de section — contrat `GET /admin/section-types` (EF-501).

Source unique de vérité : la table `section_types` (seed de 23 codes), jamais
le code applicatif. Le Backoffice génère ses formulaires depuis les schémas.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, require
from app.core.db import get_session
from app.models.content import SectionType

router = APIRouter(prefix="/admin/section-types", tags=["admin-pages"])


@router.get("")
async def list_section_types(
    ctx: Annotated[AuthContext, Depends(require("pages", "view"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, list[dict[str, Any]]]:
    """Catalogue trié par code, avec `config_schema` et `translation_schema`."""
    rows = (await db.execute(select(SectionType).order_by(SectionType.code))).scalars()
    return {
        "items": [
            {
                "code": row.code,
                "label": row.label,
                "usage": row.usage,
                "config_schema": row.config_schema,
                "translation_schema": row.translation_schema,
                "editable": row.is_editable,
            }
            for row in rows
        ]
    }


__all__ = ["router"]
