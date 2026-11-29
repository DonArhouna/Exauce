"""Secteurs et sous-catégories — contrat `/admin/sectors` (EF-104).

Module `pages` : l'éditeur écrit un brouillon, le relecteur approuve, l'admin
publie (publication copie `data` dans `published_data`). `approved` est un
indicateur de validation du cabinet, visible en administration ; il ne filtre
pas l'API publique et le passer à `true` exige `pages:publish`. Le `kind` est
figé après création : une sous-catégorie ne devient pas un secteur.
"""

from __future__ import annotations

import re
import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, require
from app.core.db import get_session
from app.core.errors import ApiError
from app.models.content import Sector
from app.models.i18n import EntityTranslation
from app.services.editorial import (
    LANGS,
    audit,
    bump,
    check_langs,
    load_translations,
    register_workflow_routes,
    reopen,
    require_permission,
    unique_slug,
    write_translation,
)

router = APIRouter(prefix="/admin/sectors", tags=["admin-content"])

CODE_PATTERN = re.compile(r"^[a-z0-9-]{2,60}$")
MODULE = "pages"
KINDS = ("sector", "subcategory")


class SectorTranslationInput(BaseModel):
    """Titre et introduction bilingues d'un secteur ou d'une sous-catégorie."""

    title: str = Field(min_length=1, max_length=160)
    intro: str | None = Field(default=None, max_length=4000)

    @field_validator("title")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("champ requis")
        return value

    @field_validator("intro")
    @classmethod
    def _intro(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None


class SectorWrite(BaseModel):
    """Corps commun à la création et à la modification (`SectorUpsert`)."""

    code: str = Field(min_length=2, max_length=60)
    kind: str
    parent_id: uuid.UUID | None = None
    position: int | None = Field(default=None, ge=0)
    approved: bool = False
    translations: dict[str, SectorTranslationInput]

    @field_validator("code")
    @classmethod
    def _code(cls, value: str) -> str:
        value = value.strip().lower()
        if not CODE_PATTERN.match(value):
            raise ValueError("code invalide (2 à 60 caractères a-z, 0-9 ou -)")
        return value

    @field_validator("kind")
    @classmethod
    def _kind(cls, value: str) -> str:
        if value not in KINDS:
            raise ValueError("kind attendu : sector ou subcategory")
        return value

    @model_validator(mode="after")
    def _translations(self) -> SectorWrite:
        if "fr" not in self.translations:
            raise ValueError("traduction française requise")
        if self.kind == "sector" and self.parent_id is not None:
            raise ValueError("un secteur n'a pas de parent")
        if self.kind == "subcategory" and self.parent_id is None:
            raise ValueError("une sous-catégorie exige un secteur parent")
        return self


def _serialize(item: Sector, translations: dict[str, EntityTranslation]) -> dict[str, Any]:
    payload: dict[str, Any] = {}
    for lang in LANGS:
        row = translations.get(lang)
        data = dict(row.data) if row is not None else {}
        payload[lang] = {
            "title": str(data.get("title") or ""),
            "intro": data.get("intro") or None,
        }
    return {
        "id": item.id,
        "code": item.code,
        "kind": item.kind,
        "parent_id": item.parent_id,
        "position": item.position,
        "approved": item.approved,
        "status": item.status,
        "revision": item.revision,
        "published_langs": sorted(
            lang for lang, row in translations.items() if row.published_data is not None
        ),
        "translations": payload,
    }


async def _detail(db: AsyncSession, item: Sector) -> dict[str, Any]:
    translations = await load_translations(db, entity_type="sector", entity_ids=[item.id])
    return _serialize(item, translations.get(item.id, {}))


async def _sector(db: AsyncSession, sector_id: uuid.UUID) -> Sector:
    item = (await db.execute(select(Sector).where(Sector.id == sector_id))).scalar_one_or_none()
    if item is None:
        raise ApiError(404, "CONTENT_NOT_FOUND", "Secteur introuvable.")
    return item


async def _unique_code(db: AsyncSession, code: str, exclude: uuid.UUID | None) -> None:
    statement = select(Sector.id).where(func.lower(Sector.code) == code)
    if exclude is not None:
        statement = statement.where(Sector.id != exclude)
    if (await db.execute(statement)).first() is not None:
        raise ApiError(409, "CONFLICT", "Ce code de secteur existe déjà.")


async def _check_parent(db: AsyncSession, payload: SectorWrite) -> None:
    if payload.kind != "subcategory" or payload.parent_id is None:
        return
    parent = (
        await db.execute(select(Sector).where(Sector.id == payload.parent_id))
    ).scalar_one_or_none()
    if parent is None or parent.kind != "sector":
        raise ApiError(
            422,
            "VALIDATION_ERROR",
            "Le parent d'une sous-catégorie doit être un secteur.",
            errors=[
                {
                    "field": "parent_id",
                    "code": "INVALID_PARENT",
                    "message": "Secteur parent introuvable.",
                }
            ],
        )


def _check_approved(ctx: AuthContext, *, current: bool, requested: bool) -> None:
    """Passer `approved` à `true` est un acte de publication."""
    if requested and not current:
        require_permission(
            ctx,
            MODULE,
            "publish",
            "Le statut validé exige la permission pages:publish.",
        )


@router.get("")
async def list_sectors(
    ctx: Annotated[AuthContext, Depends(require(MODULE, "view"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> list[dict[str, Any]]:
    """Secteurs et sous-catégories, brouillons compris, dans l'ordre d'affichage."""
    items = list(
        (
            await db.execute(select(Sector).order_by(Sector.position, Sector.code))
        ).scalars()
    )
    translations = await load_translations(
        db, entity_type="sector", entity_ids=[item.id for item in items]
    )
    return [_serialize(item, translations.get(item.id, {})) for item in items]


@router.post("", status_code=201)
async def create_sector(
    payload: SectorWrite,
    request: Request,
    ctx: Annotated[AuthContext, Depends(require(MODULE, "create"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    """Crée un secteur ou une sous-catégorie en brouillon."""
    check_langs(ctx, MODULE, "create", list(payload.translations))
    _check_approved(ctx, current=False, requested=payload.approved)
    await _unique_code(db, payload.code, exclude=None)
    await _check_parent(db, payload)

    position = payload.position
    if position is None:
        current = (await db.execute(select(func.max(Sector.position)))).scalar_one() or 0
        position = current + 1

    item = Sector(
        kind=payload.kind,
        code=payload.code,
        parent_id=payload.parent_id,
        position=position,
        approved=payload.approved,
        status="draft",
        revision=0,
    )
    db.add(item)
    await db.flush()
    for lang, translation in payload.translations.items():
        await write_translation(
            db,
            entity_type="sector",
            entity_id=item.id,
            lang=lang,
            data=translation.model_dump(),
            slug=await unique_slug(
                db, entity_type="sector", lang=lang, base=translation.title
            ),
            published=False,
        )
    await audit(
        db,
        request=request,
        ctx=ctx,
        action="sector.create",
        entity_type="sector",
        entity_id=item.id,
        after={"code": item.code, "status": "draft"},
    )
    await db.commit()
    return await _detail(db, item)


@router.patch("/{sector_id}")
async def update_sector(
    sector_id: uuid.UUID,
    payload: SectorWrite,
    request: Request,
    ctx: Annotated[AuthContext, Depends(require(MODULE, "edit"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    """Met à jour le brouillon ; le public garde la dernière version publiée."""
    item = await _sector(db, sector_id)
    check_langs(ctx, MODULE, "edit", list(payload.translations))
    if payload.kind != item.kind:
        raise ApiError(
            422,
            "VALIDATION_ERROR",
            "Le type d'un secteur est figé : recréez-le pour changer de type.",
            errors=[
                {
                    "field": "kind",
                    "code": "IMMUTABLE",
                    "message": "Type figé après création.",
                }
            ],
        )
    _check_approved(ctx, current=item.approved, requested=payload.approved)
    await _unique_code(db, payload.code, exclude=item.id)
    await _check_parent(db, payload)

    item.code = payload.code
    item.parent_id = payload.parent_id
    item.approved = payload.approved
    if payload.position is not None:
        item.position = payload.position
    for lang, translation in payload.translations.items():
        await write_translation(
            db,
            entity_type="sector",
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
        action="sector.update",
        entity_type="sector",
        entity_id=item.id,
        after={"code": item.code, "approved": item.approved, "revision": item.revision},
    )
    await db.commit()
    return await _detail(db, item)


@router.delete("/{sector_id}", status_code=204)
async def delete_sector(
    sector_id: uuid.UUID,
    request: Request,
    ctx: Annotated[AuthContext, Depends(require(MODULE, "delete"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> None:
    """Supprime un secteur sans enfant (réservé à `pages:delete`)."""
    item = await _sector(db, sector_id)
    children = (
        await db.execute(select(func.count()).select_from(Sector).where(Sector.parent_id == item.id))
    ).scalar_one()
    if children:
        raise ApiError(
            409,
            "CONFLICT",
            "Supprimez d'abord les sous-catégories de ce secteur.",
        )
    await db.execute(
        delete(EntityTranslation).where(
            EntityTranslation.entity_type == "sector",
            EntityTranslation.entity_id == item.id,
        )
    )
    await db.delete(item)
    await audit(
        db,
        request=request,
        ctx=ctx,
        action="sector.delete",
        entity_type="sector",
        entity_id=item.id,
        after={"code": item.code},
    )
    await db.commit()


register_workflow_routes(
    router,
    entity_type="sector",
    loader=_sector,
    serializer=_detail,
    audit_prefix="sector",
)
