"""Redirections 301/302 — contrat `/admin/redirects` (EF-511, EF-704)."""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, require
from app.core.db import get_session
from app.core.errors import ApiError
from app.models.i18n import Redirect

router = APIRouter(prefix="/admin/redirects", tags=["admin-settings"])


class RedirectCreate(BaseModel):
    old_path: str = Field(min_length=1, max_length=500)
    target_path: str = Field(min_length=1, max_length=500)
    status_code: int = 301


def _item(row: Redirect) -> dict[str, Any]:
    return {
        "id": row.id,
        "old_path": row.old_path,
        "target_path": row.target_path,
        "status_code": row.status_code,
        "auto_generated": row.auto_generated,
        "created_at": row.created_at,
    }


def _validate_paths(old_path: str, target_path: str) -> None:
    if not old_path.startswith("/"):
        raise ApiError(422, "VALIDATION_ERROR", "old_path doit commencer par '/'.")
    if not target_path.startswith("/"):
        raise ApiError(422, "VALIDATION_ERROR", "target_path doit commencer par '/'.")
    if old_path == target_path:
        raise ApiError(422, "VALIDATION_ERROR", "old_path et target_path identiques (boucle).")


@router.get("")
async def list_redirects(
    ctx: Annotated[AuthContext, Depends(require("seo", "view"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> list[dict[str, Any]]:
    rows = (await db.execute(select(Redirect).order_by(Redirect.created_at))).scalars().all()
    return [_item(r) for r in rows]


@router.post("", status_code=201)
async def create_redirect(
    body: RedirectCreate,
    ctx: Annotated[AuthContext, Depends(require("seo", "create"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    if body.status_code not in (301, 302):
        raise ApiError(422, "VALIDATION_ERROR", "status_code doit être 301 ou 302.")
    _validate_paths(body.old_path, body.target_path)

    # Boucle : une redirection inverse existe déjà.
    existing_reverse = (
        await db.execute(
            select(Redirect).where(
                Redirect.old_path == body.target_path,
                Redirect.target_path == body.old_path,
            )
        )
    ).scalar_one_or_none()
    if existing_reverse is not None:
        raise ApiError(422, "VALIDATION_ERROR", "Boucle de redirection interdite.")

    # Cible valide : si une redirection existe pour la cible, éviter la chaîne.
    chain = (
        await db.execute(select(Redirect).where(Redirect.old_path == body.target_path))
    ).scalar_one_or_none()
    if chain is not None:
        raise ApiError(
            422,
            "VALIDATION_ERROR",
            "La cible est déjà source d'une redirection (chaîne interdite).",
        )

    row = Redirect(
        old_path=body.old_path,
        target_path=body.target_path,
        status_code=body.status_code,
        auto_generated=False,
    )
    db.add(row)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise ApiError(409, "CONFLICT", "old_path déjà utilisé.") from None
    await db.refresh(row)
    return _item(row)


@router.delete("/{redirect_id}", status_code=204)
async def delete_redirect(
    redirect_id: uuid.UUID,
    ctx: Annotated[AuthContext, Depends(require("seo", "delete"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> None:
    row = (
        await db.execute(select(Redirect).where(Redirect.id == redirect_id))
    ).scalar_one_or_none()
    if row is None:
        raise ApiError(404, "CONTENT_NOT_FOUND", "Redirection introuvable.")
    await db.delete(row)
    await db.commit()
    return None


__all__ = ["router"]
