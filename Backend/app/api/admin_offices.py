"""Gestion des bureaux — contrat `/admin/offices` (EF-106).

Ces contenus n'ont pas de workflow de relecture : une écriture vaut
publication. Chaque traduction est donc écrite dans `data` **et**
`published_data` (le public ne lit que `published_data`), avec le statut
`published`. Un seul siège : activer le drapeau le retire des autres bureaux.
"""

from __future__ import annotations

import re
import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, require
from app.core.db import get_session
from app.core.errors import ApiError
from app.models.i18n import EntityTranslation
from app.models.site import Office
from app.services.audit import record_audit

router = APIRouter(prefix="/admin/offices", tags=["admin-settings"])

LANGS = ("fr", "en")
CODE_PATTERN = re.compile(r"^[A-Z0-9-]{2,8}$")


class OfficeTranslationInput(BaseModel):
    """Fiche bilingue d'un bureau (nom, ville, lignes d'adresse)."""

    name: str = Field(min_length=1, max_length=120)
    city: str = Field(min_length=1, max_length=120)
    address_lines: list[str] = Field(default_factory=list, max_length=10)

    @field_validator("name", "city")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("champ requis")
        return value

    @field_validator("address_lines")
    @classmethod
    def _lines(cls, value: list[str]) -> list[str]:
        return [line.strip() for line in value if line.strip()]


class OfficeWrite(BaseModel):
    """Corps commun à la création et à la modification (`OfficeUpsert`)."""

    code: str = Field(min_length=2, max_length=8)
    position: int | None = Field(default=None, ge=1)
    is_headquarters: bool = False
    is_active: bool = True
    phone_fixed: str | None = Field(default=None, max_length=40)
    phone_mobile: str | None = Field(default=None, max_length=40)
    email: EmailStr | None = None
    map_url: str | None = Field(default=None, max_length=500)
    translations: dict[str, OfficeTranslationInput]

    @field_validator("code")
    @classmethod
    def _code(cls, value: str) -> str:
        value = value.strip().upper()
        if not CODE_PATTERN.match(value):
            raise ValueError("code invalide (2 à 8 caractères A-Z, 0-9 ou -)")
        return value

    @field_validator("phone_fixed", "phone_mobile", "map_url")
    @classmethod
    def _blank_to_none(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None

    @model_validator(mode="after")
    def _translations(self) -> OfficeWrite:
        if "fr" not in self.translations:
            raise ValueError("traduction française requise")
        # Une fiche anglaise absente reprend le français : le site n'affiche
        # jamais de bureau sans nom.
        if "en" not in self.translations:
            self.translations["en"] = self.translations["fr"].model_copy()
        return self


def _serialize(office: Office, translations: dict[str, EntityTranslation]) -> dict[str, Any]:
    payload: dict[str, Any] = {}
    for lang in LANGS:
        row = translations.get(lang)
        data = dict(row.data) if row is not None else {}
        payload[lang] = {
            "name": str(data.get("name") or ""),
            "city": str(data.get("city") or ""),
            "address_lines": [str(line) for line in data.get("address_lines") or []],
        }
    return {
        "id": office.id,
        "code": office.code,
        "position": office.position,
        "is_headquarters": office.is_headquarters,
        "is_active": office.is_active,
        "phone_fixed": office.phone_fixed,
        "phone_mobile": office.phone_mobile,
        "email": office.email,
        "map_url": office.map_url,
        "translations": payload,
    }


async def _translations(
    db: AsyncSession, office_ids: list[uuid.UUID]
) -> dict[uuid.UUID, dict[str, EntityTranslation]]:
    if not office_ids:
        return {}
    rows = (
        await db.execute(
            select(EntityTranslation).where(
                EntityTranslation.entity_type == "office",
                EntityTranslation.entity_id.in_(office_ids),
                EntityTranslation.lang.in_(LANGS),
            )
        )
    ).scalars()
    result: dict[uuid.UUID, dict[str, EntityTranslation]] = {}
    for row in rows:
        result.setdefault(row.entity_id, {})[row.lang] = row
    return result


async def _detail(db: AsyncSession, office: Office) -> dict[str, Any]:
    translations = (await _translations(db, [office.id])).get(office.id, {})
    return _serialize(office, translations)


async def _office(db: AsyncSession, office_id: uuid.UUID) -> Office:
    office = (await db.execute(select(Office).where(Office.id == office_id))).scalar_one_or_none()
    if office is None:
        raise ApiError(404, "CONTENT_NOT_FOUND", "Bureau introuvable.")
    return office


async def _write_translations(
    db: AsyncSession, office: Office, translations: dict[str, OfficeTranslationInput]
) -> None:
    for lang in LANGS:
        data = translations[lang].model_dump()
        row = (
            await db.execute(
                select(EntityTranslation).where(
                    EntityTranslation.entity_type == "office",
                    EntityTranslation.entity_id == office.id,
                    EntityTranslation.lang == lang,
                )
            )
        ).scalar_one_or_none()
        if row is None:
            row = EntityTranslation(
                entity_type="office",
                entity_id=office.id,
                lang=lang,
                status="published",
                data=data,
                published_data=dict(data),
            )
            db.add(row)
        else:
            row.data = data
            row.published_data = dict(data)
            row.status = "published"


async def _clear_headquarters(db: AsyncSession, keep: uuid.UUID | None) -> None:
    statement = update(Office).where(Office.is_headquarters.is_(True))
    if keep is not None:
        statement = statement.where(Office.id != keep)
    await db.execute(statement.values(is_headquarters=False))


async def _audit(
    request: Request,
    db: AsyncSession,
    ctx: AuthContext,
    action: str,
    office: Office,
    *,
    after: dict[str, Any] | None = None,
) -> None:
    await record_audit(
        db,
        action=action,
        entity_type="office",
        entity_id=office.id,
        actor=ctx.user,
        after=after,
        ip=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )


@router.get("")
async def list_offices(
    ctx: Annotated[AuthContext, Depends(require("offices", "view"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> list[dict[str, Any]]:
    """Tous les bureaux, actifs ou non, triés par position."""
    offices = list(
        (await db.execute(select(Office).order_by(Office.position, Office.code))).scalars()
    )
    translations = await _translations(db, [office.id for office in offices])
    return [_serialize(office, translations.get(office.id, {})) for office in offices]


@router.post("", status_code=201)
async def create_office(
    payload: OfficeWrite,
    request: Request,
    ctx: Annotated[AuthContext, Depends(require("offices", "create"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    """Crée un bureau ; écrire `data` et `published_data` le publie aussitôt."""
    taken = (
        await db.execute(select(Office.id).where(func.upper(Office.code) == payload.code))
    ).first()
    if taken is not None:
        raise ApiError(409, "CONFLICT", "Ce code de bureau existe déjà.")

    if payload.is_headquarters:
        await _clear_headquarters(db, keep=None)

    position = payload.position
    if position is None:
        current = (await db.execute(select(func.max(Office.position)))).scalar_one() or 0
        position = current + 1

    office = Office(
        code=payload.code,
        is_headquarters=payload.is_headquarters,
        is_active=payload.is_active,
        position=position,
        phone_fixed=payload.phone_fixed,
        phone_mobile=payload.phone_mobile,
        email=str(payload.email) if payload.email else None,
        map_url=payload.map_url,
    )
    db.add(office)
    await db.flush()
    await _write_translations(db, office, payload.translations)
    await _audit(request, db, ctx, "office.create", office, after={"code": office.code})
    await db.commit()
    return await _detail(db, office)


@router.patch("/{office_id}")
async def update_office(
    office_id: uuid.UUID,
    payload: OfficeWrite,
    request: Request,
    ctx: Annotated[AuthContext, Depends(require("offices", "edit"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    """Modifie un bureau ; la modification est publiée immédiatement."""
    office = await _office(db, office_id)
    taken = (
        await db.execute(
            select(Office.id).where(func.upper(Office.code) == payload.code, Office.id != office_id)
        )
    ).first()
    if taken is not None:
        raise ApiError(409, "CONFLICT", "Ce code de bureau existe déjà.")

    if payload.is_headquarters:
        await _clear_headquarters(db, keep=office.id)

    office.code = payload.code
    office.is_headquarters = payload.is_headquarters
    office.is_active = payload.is_active
    office.position = payload.position if payload.position is not None else office.position
    office.phone_fixed = payload.phone_fixed
    office.phone_mobile = payload.phone_mobile
    office.email = str(payload.email) if payload.email else None
    office.map_url = payload.map_url
    await _write_translations(db, office, payload.translations)
    await _audit(request, db, ctx, "office.update", office, after={"code": office.code})
    await db.commit()
    return await _detail(db, office)


@router.delete("/{office_id}", status_code=204)
async def delete_office(
    office_id: uuid.UUID,
    request: Request,
    ctx: Annotated[AuthContext, Depends(require("offices", "delete"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> None:
    """Supprime un bureau ; le siège ne peut être supprimé sans successeur."""
    office = await _office(db, office_id)
    if office.is_headquarters:
        raise ApiError(
            400,
            "HEADQUARTERS_PROTECTED",
            "Désignez d'abord un autre siège avant de supprimer celui-ci.",
        )
    await db.execute(
        delete(EntityTranslation).where(
            EntityTranslation.entity_type == "office",
            EntityTranslation.entity_id == office.id,
        )
    )
    await db.delete(office)
    await _audit(request, db, ctx, "office.delete", office, after={"code": office.code})
    await db.commit()
