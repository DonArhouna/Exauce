"""Types d'intervention — contrat `/admin/intervention-types` (EF-103).

Liste fermée du site (récurrentes / ponctuelles) : l'ordre et les textes sont
modifiables, la création et la suppression ne le sont pas. Module `pages` :
brouillon → relecture → publication, comme les pages.
"""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, require
from app.core.db import get_session
from app.core.errors import ApiError
from app.models.content import InterventionType
from app.models.i18n import EntityTranslation
from app.services.editorial import (
    LANGS,
    audit,
    bump,
    check_langs,
    load_translations,
    register_workflow_routes,
    reopen,
    write_translation,
)

router = APIRouter(prefix="/admin/intervention-types", tags=["admin-content"])

MODULE = "pages"


class InterventionTranslationInput(BaseModel):
    """Textes bilingues d'un mode d'intervention."""

    title: str = Field(min_length=1, max_length=120)
    intro: str | None = Field(default=None, max_length=4000)
    signature: str | None = Field(default=None, max_length=500)

    @field_validator("title")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("champ requis")
        return value

    @field_validator("intro", "signature")
    @classmethod
    def _blank_to_none(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None


class InterventionWrite(BaseModel):
    """Corps de `PATCH /admin/intervention-types/{id}` (ordre + textes)."""

    sort_order: int | None = Field(default=None, ge=0)
    translations: dict[str, InterventionTranslationInput]

    @model_validator(mode="after")
    def _translations(self) -> InterventionWrite:
        if not self.translations:
            raise ValueError("au moins une traduction est requise")
        return self


def _serialize(
    item: InterventionType, translations: dict[str, EntityTranslation]
) -> dict[str, Any]:
    payload: dict[str, Any] = {}
    for lang in LANGS:
        row = translations.get(lang)
        data = dict(row.data) if row is not None else {}
        payload[lang] = {
            "title": str(data.get("title") or ""),
            "intro": data.get("intro") or None,
            "signature": data.get("signature") or None,
        }
    return {
        "id": item.id,
        "code": item.code,
        "sort_order": item.sort_order,
        "status": item.status,
        "revision": item.revision,
        "published_langs": sorted(
            lang for lang, row in translations.items() if row.published_data is not None
        ),
        "translations": payload,
    }


async def _detail(db: AsyncSession, item: InterventionType) -> dict[str, Any]:
    translations = await load_translations(
        db, entity_type="interventiontype", entity_ids=[item.id]
    )
    return _serialize(item, translations.get(item.id, {}))


async def _intervention(db: AsyncSession, entity_id: uuid.UUID) -> InterventionType:
    item = (
        await db.execute(select(InterventionType).where(InterventionType.id == entity_id))
    ).scalar_one_or_none()
    if item is None:
        raise ApiError(404, "CONTENT_NOT_FOUND", "Type d'intervention introuvable.")
    return item


@router.get("")
async def list_intervention_types(
    ctx: Annotated[AuthContext, Depends(require(MODULE, "view"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> list[dict[str, Any]]:
    """Les modes d'intervention, brouillons compris, dans l'ordre d'affichage."""
    items = list(
        (
            await db.execute(
                select(InterventionType).order_by(
                    InterventionType.sort_order, InterventionType.code
                )
            )
        ).scalars()
    )
    translations = await load_translations(
        db, entity_type="interventiontype", entity_ids=[item.id for item in items]
    )
    return [_serialize(item, translations.get(item.id, {})) for item in items]


@router.patch("/{entity_id}")
async def update_intervention_type(
    entity_id: uuid.UUID,
    payload: InterventionWrite,
    request: Request,
    ctx: Annotated[AuthContext, Depends(require(MODULE, "edit"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    """Met à jour le brouillon ; le public garde la dernière version publiée."""
    item = await _intervention(db, entity_id)
    check_langs(ctx, MODULE, "edit", list(payload.translations))
    if payload.sort_order is not None:
        item.sort_order = payload.sort_order
    for lang, translation in payload.translations.items():
        await write_translation(
            db,
            entity_type="interventiontype",
            entity_id=item.id,
            lang=lang,
            data=translation.model_dump(),
            slug=None,
            published=False,
        )
    reopen(item)
    bump(item)
    await audit(
        db,
        request=request,
        ctx=ctx,
        action="intervention.update",
        entity_type="interventiontype",
        entity_id=item.id,
        after={"code": item.code, "revision": item.revision},
    )
    await db.commit()
    return await _detail(db, item)


register_workflow_routes(
    router,
    entity_type="interventiontype",
    loader=_intervention,
    serializer=_detail,
    audit_prefix="intervention",
)
