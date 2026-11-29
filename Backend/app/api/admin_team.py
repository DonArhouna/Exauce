"""Gestion de l'équipe — contrat `/admin/team` (EF-107).

Module réservé à `admin` : comme les bureaux, une écriture vaut publication.
Chaque traduction est écrite dans `data` **et** `published_data` ; le public ne
lit que `published_data`. Un seul fondateur (index partiel) : désigner un
fondateur le retire des autres fiches, et le fondateur ne peut être supprimé.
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
from app.models.site import TeamMember
from app.services.editorial import (
    LANGS,
    audit,
    check_langs,
    load_translations,
    write_translation,
)

router = APIRouter(prefix="/admin/team", tags=["admin-settings"])

CODE_PATTERN = re.compile(r"^[A-Za-z0-9-]{2,40}$")
MODULE = "team"


class TeamTranslationInput(BaseModel):
    """Textes bilingues d'un membre (nom, rôle, biographie facultative)."""

    full_name: str = Field(min_length=1, max_length=120)
    role: str = Field(min_length=1, max_length=160)
    bio: str | None = Field(default=None, max_length=2000)

    @field_validator("full_name", "role")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("champ requis")
        return value

    @field_validator("bio")
    @classmethod
    def _bio(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None


class TeamWrite(BaseModel):
    """Corps commun à la création et à la modification (`TeamMemberUpsert`)."""

    code: str = Field(min_length=2, max_length=40)
    position: int | None = Field(default=None, ge=1)
    is_founder: bool = False
    is_active: bool = True
    email: EmailStr | None = None
    linkedin_url: str | None = Field(default=None, max_length=500)
    translations: dict[str, TeamTranslationInput]

    @field_validator("code")
    @classmethod
    def _code(cls, value: str) -> str:
        value = value.strip()
        if not CODE_PATTERN.match(value):
            raise ValueError("code invalide (2 à 40 caractères A-Z, a-z, 0-9 ou -)")
        return value

    @field_validator("linkedin_url")
    @classmethod
    def _blank_to_none(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None

    @model_validator(mode="after")
    def _translations(self) -> TeamWrite:
        if "fr" not in self.translations:
            raise ValueError("traduction française requise")
        # Une fiche anglaise absente reprend le français (repli du site).
        if "en" not in self.translations:
            self.translations["en"] = self.translations["fr"].model_copy()
        return self


def _serialize(
    member: TeamMember, translations: dict[str, EntityTranslation]
) -> dict[str, Any]:
    payload: dict[str, Any] = {}
    for lang in LANGS:
        row = translations.get(lang)
        data = dict(row.data) if row is not None else {}
        payload[lang] = {
            "full_name": str(data.get("full_name") or ""),
            "role": str(data.get("role") or ""),
            "bio": data.get("bio") or None,
        }
    return {
        "id": member.id,
        "code": member.code,
        "position": member.position,
        "is_founder": member.is_founder,
        "is_active": member.is_active,
        "email": member.email,
        "linkedin_url": member.linkedin_url,
        "translations": payload,
    }


async def _detail(db: AsyncSession, member: TeamMember) -> dict[str, Any]:
    translations = (await load_translations(db, entity_type="team_member", entity_ids=[member.id]))
    return _serialize(member, translations.get(member.id, {}))


async def _member(db: AsyncSession, member_id: uuid.UUID) -> TeamMember:
    member = (
        await db.execute(select(TeamMember).where(TeamMember.id == member_id))
    ).scalar_one_or_none()
    if member is None:
        raise ApiError(404, "CONTENT_NOT_FOUND", "Membre d'équipe introuvable.")
    return member


async def _clear_founder(db: AsyncSession, keep: uuid.UUID | None) -> None:
    statement = update(TeamMember).where(TeamMember.is_founder.is_(True))
    if keep is not None:
        statement = statement.where(TeamMember.id != keep)
    await db.execute(statement.values(is_founder=False))


@router.get("")
async def list_team(
    ctx: Annotated[AuthContext, Depends(require(MODULE, "view"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> list[dict[str, Any]]:
    """Fiches de l'équipe, fondateur en premier puis par position."""
    members = list(
        (
            await db.execute(
                select(TeamMember).order_by(TeamMember.is_founder.desc(), TeamMember.position)
            )
        ).scalars()
    )
    translations = await load_translations(
        db, entity_type="team_member", entity_ids=[member.id for member in members]
    )
    return [_serialize(member, translations.get(member.id, {})) for member in members]


@router.post("", status_code=201)
async def create_member(
    payload: TeamWrite,
    request: Request,
    ctx: Annotated[AuthContext, Depends(require(MODULE, "create"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    """Crée un membre ; l'écriture est publiée immédiatement."""
    check_langs(ctx, MODULE, "create", list(payload.translations))
    taken = (
        await db.execute(
            select(TeamMember.id).where(func.lower(TeamMember.code) == payload.code.lower())
        )
    ).first()
    if taken is not None:
        raise ApiError(409, "CONFLICT", "Ce code de membre existe déjà.")

    if payload.is_founder:
        await _clear_founder(db, keep=None)

    position = payload.position
    if position is None:
        current = (await db.execute(select(func.max(TeamMember.position)))).scalar_one() or 0
        position = current + 1

    member = TeamMember(
        code=payload.code,
        is_founder=payload.is_founder,
        is_active=payload.is_active,
        position=position,
        email=str(payload.email) if payload.email else None,
        linkedin_url=payload.linkedin_url,
    )
    db.add(member)
    await db.flush()
    for lang in LANGS:
        await write_translation(
            db,
            entity_type="team_member",
            entity_id=member.id,
            lang=lang,
            data=payload.translations[lang].model_dump(),
            slug=None,
            published=True,
        )
    await audit(
        db,
        request=request,
        ctx=ctx,
        action="team.create",
        entity_type="team_member",
        entity_id=member.id,
        after={"code": member.code},
    )
    await db.commit()
    return await _detail(db, member)


@router.patch("/{member_id}")
async def update_member(
    member_id: uuid.UUID,
    payload: TeamWrite,
    request: Request,
    ctx: Annotated[AuthContext, Depends(require(MODULE, "edit"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    """Modifie un membre ; la modification est publiée immédiatement."""
    member = await _member(db, member_id)
    check_langs(ctx, MODULE, "edit", list(payload.translations))
    taken = (
        await db.execute(
            select(TeamMember.id).where(
                func.lower(TeamMember.code) == payload.code.lower(), TeamMember.id != member_id
            )
        )
    ).first()
    if taken is not None:
        raise ApiError(409, "CONFLICT", "Ce code de membre existe déjà.")

    if payload.is_founder:
        await _clear_founder(db, keep=member.id)

    member.code = payload.code
    member.is_founder = payload.is_founder
    member.is_active = payload.is_active
    member.position = payload.position if payload.position is not None else member.position
    member.email = str(payload.email) if payload.email else None
    member.linkedin_url = payload.linkedin_url
    for lang in LANGS:
        await write_translation(
            db,
            entity_type="team_member",
            entity_id=member.id,
            lang=lang,
            data=payload.translations[lang].model_dump(),
            slug=None,
            published=True,
        )
    await audit(
        db,
        request=request,
        ctx=ctx,
        action="team.update",
        entity_type="team_member",
        entity_id=member.id,
        after={"code": member.code},
    )
    await db.commit()
    return await _detail(db, member)


@router.delete("/{member_id}", status_code=204)
async def delete_member(
    member_id: uuid.UUID,
    request: Request,
    ctx: Annotated[AuthContext, Depends(require(MODULE, "delete"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> None:
    """Supprime un membre ; le fondateur est protégé."""
    member = await _member(db, member_id)
    if member.is_founder:
        raise ApiError(
            409,
            "FOUNDER_PROTECTED",
            "Le fondateur ne peut pas être supprimé : désignez d'abord un autre fondateur.",
        )
    await db.execute(
        delete(EntityTranslation).where(
            EntityTranslation.entity_type == "team_member",
            EntityTranslation.entity_id == member.id,
        )
    )
    await db.delete(member)
    await audit(
        db,
        request=request,
        ctx=ctx,
        action="team.delete",
        entity_type="team_member",
        entity_id=member.id,
        after={"code": member.code},
    )
    await db.commit()
