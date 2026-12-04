"""Gestion des partenaires — contrat `/admin/partners`.

Module `pages` : l'éditeur écrit un brouillon, le relecteur approuve, l'admin
publie (décision du 2026-11-29). Le public ne lit que `published_data` ; un
partenaire sans traduction publiée reste hors du site. `code` est un
identifiant stable unique ; le nom FR reste aussi dans la colonne `name` pour
les lectures existantes.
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
from app.models.i18n import EntityTranslation
from app.models.partners import PARTNER_CATEGORIES, Partner
from app.services.editorial import (
    LANGS,
    audit,
    bump,
    check_langs,
    load_translations,
    register_workflow_routes,
    reopen,
    unique_slug,
    write_translation,
)

router = APIRouter(prefix="/admin/partners", tags=["admin-content"])

CODE_PATTERN = re.compile(r"^[a-z0-9-]{2,60}$")
MODULE = "pages"


class PartnerTranslationInput(BaseModel):
    """Nom et description bilingues d'un partenaire."""

    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=1000)

    @field_validator("name")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("champ requis")
        return value

    @field_validator("description")
    @classmethod
    def _description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None


class PartnerWrite(BaseModel):
    """Corps commun à la création et à la modification (`PartnerUpsert`)."""

    code: str | None = Field(default=None, max_length=60)
    category: str | None = Field(default=None, max_length=40)
    website_url: str | None = Field(default=None, max_length=500)
    position: int | None = Field(default=None, ge=0)
    is_active: bool = True
    translations: dict[str, PartnerTranslationInput]

    @field_validator("code")
    @classmethod
    def _code(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip().lower()
        if not CODE_PATTERN.match(value):
            raise ValueError("code invalide (2 à 60 caractères a-z, 0-9 ou -)")
        return value

    @field_validator("category")
    @classmethod
    def _category(cls, value: str | None) -> str | None:
        """Liste fermée : une catégorie inconnue est refusée, jamais stockée."""
        if value is None:
            return None
        value = value.strip().lower()
        if value not in PARTNER_CATEGORIES:
            raise ValueError(f"catégorie inconnue (attendu : {', '.join(PARTNER_CATEGORIES)})")
        return value

    @field_validator("website_url")
    @classmethod
    def _url(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None

    @model_validator(mode="after")
    def _translations(self) -> PartnerWrite:
        if "fr" not in self.translations:
            raise ValueError("traduction française requise")
        return self


def _published_langs(translations: dict[str, EntityTranslation]) -> list[str]:
    return sorted(lang for lang, row in translations.items() if row.published_data is not None)


def _category_of(translations: dict[str, EntityTranslation]) -> str | None:
    """Catégorie du brouillon (FR d'abord), dans la liste fermée."""
    for lang in ("fr", "en"):
        row = translations.get(lang)
        value = dict(row.data).get("category") if row is not None else None
        if value in PARTNER_CATEGORIES:
            return str(value)
    return None


def _serialize(partner: Partner, translations: dict[str, EntityTranslation]) -> dict[str, Any]:
    payload: dict[str, Any] = {}
    for lang in LANGS:
        row = translations.get(lang)
        data = dict(row.data) if row is not None else {}
        payload[lang] = {
            "name": str(data.get("name") or (partner.name if lang == "fr" else "")),
            "description": data.get("description") or None,
        }
    return {
        "id": partner.id,
        "code": partner.source_key,
        "category": _category_of(translations),
        "logo_media_id": partner.logo_media_id,
        "website_url": partner.website_url,
        "position": partner.position,
        "is_active": partner.is_active,
        "status": partner.status,
        "revision": partner.revision,
        "published_langs": _published_langs(translations),
        "translations": payload,
    }


async def _detail(db: AsyncSession, partner: Partner) -> dict[str, Any]:
    translations = await load_translations(db, entity_type="partner", entity_ids=[partner.id])
    return _serialize(partner, translations.get(partner.id, {}))


async def _partner(db: AsyncSession, partner_id: uuid.UUID) -> Partner:
    partner = (
        await db.execute(select(Partner).where(Partner.id == partner_id))
    ).scalar_one_or_none()
    if partner is None:
        raise ApiError(404, "CONTENT_NOT_FOUND", "Partenaire introuvable.")
    return partner


async def _unique_code(db: AsyncSession, code: str, exclude: uuid.UUID | None) -> None:
    statement = select(Partner.id).where(func.lower(Partner.source_key) == code)
    if exclude is not None:
        statement = statement.where(Partner.id != exclude)
    if (await db.execute(statement)).first() is not None:
        raise ApiError(409, "CONFLICT", "Ce code de partenaire existe déjà.")


@router.get("")
async def list_partners(
    ctx: Annotated[AuthContext, Depends(require(MODULE, "view"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    """Tous les partenaires, brouillons compris, dans l'ordre d'affichage."""
    partners = list(
        (
            await db.execute(
                select(Partner).order_by(Partner.position, Partner.source_key, Partner.id)
            )
        ).scalars()
    )
    translations = await load_translations(
        db, entity_type="partner", entity_ids=[partner.id for partner in partners]
    )
    return {
        "items": [_serialize(partner, translations.get(partner.id, {})) for partner in partners]
    }


@router.post("", status_code=201)
async def create_partner(
    payload: PartnerWrite,
    request: Request,
    ctx: Annotated[AuthContext, Depends(require(MODULE, "edit"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    """Crée un partenaire en brouillon : la publication est un acte distinct."""
    check_langs(ctx, MODULE, "edit", list(payload.translations))
    code = payload.code
    if code is not None:
        await _unique_code(db, code, exclude=None)

    position = payload.position
    if position is None:
        current = (await db.execute(select(func.max(Partner.position)))).scalar_one() or 0
        position = current + 1

    partner = Partner(
        source_key=code,
        name=payload.translations["fr"].name,
        website_url=payload.website_url,
        position=position,
        is_active=payload.is_active,
        status="draft",
        revision=0,
    )
    db.add(partner)
    await db.flush()
    for lang, translation in payload.translations.items():
        await write_translation(
            db,
            entity_type="partner",
            entity_id=partner.id,
            lang=lang,
            data={**translation.model_dump(), "category": payload.category},
            slug=await unique_slug(db, entity_type="partner", lang=lang, base=translation.name),
            published=False,
        )
    await audit(
        db,
        request=request,
        ctx=ctx,
        action="partner.create",
        entity_type="partner",
        entity_id=partner.id,
        after={"code": partner.source_key, "status": "draft"},
    )
    await db.commit()
    return await _detail(db, partner)


@router.patch("/{partner_id}")
async def update_partner(
    partner_id: uuid.UUID,
    payload: PartnerWrite,
    request: Request,
    ctx: Annotated[AuthContext, Depends(require(MODULE, "edit"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    """Met à jour le brouillon ; le public garde la dernière version publiée."""
    partner = await _partner(db, partner_id)
    check_langs(ctx, MODULE, "edit", list(payload.translations))
    if payload.code is not None:
        await _unique_code(db, payload.code, exclude=partner.id)
        partner.source_key = payload.code

    partner.name = payload.translations["fr"].name
    partner.website_url = payload.website_url
    partner.is_active = payload.is_active
    if payload.position is not None:
        partner.position = payload.position
    for lang, translation in payload.translations.items():
        await write_translation(
            db,
            entity_type="partner",
            entity_id=partner.id,
            lang=lang,
            data={**translation.model_dump(), "category": payload.category},
            slug=None,
            published=False,
        )
    reopen(partner)
    bump(partner)
    await audit(
        db,
        request=request,
        ctx=ctx,
        action="partner.update",
        entity_type="partner",
        entity_id=partner.id,
        after={"code": partner.source_key, "revision": partner.revision},
    )
    await db.commit()
    return await _detail(db, partner)


@router.delete("/{partner_id}", status_code=204)
async def delete_partner(
    partner_id: uuid.UUID,
    request: Request,
    ctx: Annotated[AuthContext, Depends(require(MODULE, "delete"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> None:
    """Supprime un partenaire (réservé à `pages:delete`, donc à l'admin)."""
    partner = await _partner(db, partner_id)
    await db.execute(
        delete(EntityTranslation).where(
            EntityTranslation.entity_type == "partner",
            EntityTranslation.entity_id == partner.id,
        )
    )
    await db.delete(partner)
    await audit(
        db,
        request=request,
        ctx=ctx,
        action="partner.delete",
        entity_type="partner",
        entity_id=partner.id,
        after={"code": partner.source_key},
    )
    await db.commit()


register_workflow_routes(
    router,
    entity_type="partner",
    loader=_partner,
    serializer=_detail,
    audit_prefix="partner",
)
