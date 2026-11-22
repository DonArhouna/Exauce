"""Recherche admin — contrat `GET /admin/search` (stub v1).

Le contrat décrit la réponse `{"status": "not_implemented", "results": []}` :
la recherche globale (pages, publications, leads, média) arrive dans une
tranche ultérieure (décision produit 2026-11).
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, require
from app.core.db import get_session

router = APIRouter(prefix="/admin/search", tags=["admin-search"])


@router.get("")
async def search(
    ctx: Annotated[AuthContext, Depends(require("pages", "view"))],
    db: Annotated[AsyncSession, Depends(get_session)],  # noqa: ARG001 — signature contrat
    q: Annotated[str, Query(min_length=1, max_length=200)],
    lang: str | None = None,
) -> dict[str, Any]:
    """Stub v1 : `not_implemented`, aucun résultat."""
    return {"status": "not_implemented", "results": []}


__all__ = ["router"]
