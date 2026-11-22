"""Comptes back-office — contrat `/admin/users` (EF-513) + MFA reset.

Création : mot de passe optionnel (≥ 14, Argon2id) ou invitation signée
(Q-105). `PATCH` : profil + rôles. `deactivate` : révoque les sessions.
`mfa/reset` : téléphone perdu — le compte réenrôle à sa prochaine connexion.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, require
from app.core.db import get_session
from app.core.errors import ApiError
from app.core.security import hash_password, password_is_strong
from app.models.auth import Role, Session, User, UserRole
from app.models.i18n import Language
from app.services.audit import record_audit
from app.services.invitations import create_invitation

router = APIRouter(prefix="/admin/users", tags=["admin-users"])


# ------------------------------------------------------------------ schémas ---


class AdminUserCreate(BaseModel):
    """Contrat `AdminUserCreate` (password ≥ 14, sinon invitation)."""

    email: EmailStr
    display_name: str = Field(min_length=1, max_length=120)
    password: str | None = Field(default=None, min_length=14)
    default_lang: str = "fr"
    send_invitation: bool = True
    role_codes: list[str] = Field(default_factory=list)


class AdminUserUpdate(BaseModel):
    """Contrat `AdminUserUpdate`."""

    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    default_lang: str | None = None
    role_codes: list[str] | None = None


# --------------------------------------------------------------- utilitaires ---


def user_payload(user: User, role_codes: list[str]) -> dict[str, Any]:
    """Corps `AdminUser` du contrat."""
    return {
        "id": str(user.id),
        "email": user.email,
        "display_name": user.display_name,
        "is_active": user.is_active,
        "default_lang": user.default_lang,
        "must_reset_password": user.must_reset_password,
        "mfa_enabled": user.mfa_active,
        "roles": role_codes,
        "last_login_at": user.last_login_at,
    }


async def _load_role_codes(session: AsyncSession, user_id: uuid.UUID) -> list[str]:
    """Codes des rôles d'un compte (ordre stable) — jointure directe."""
    rows = await session.execute(
        select(Role.code)
        .join(UserRole, UserRole.role_id == Role.id)
        .where(UserRole.user_id == user_id)
    )
    return sorted(code for (code,) in rows.all())


async def _check_role_codes(session: AsyncSession, role_codes: list[str]) -> None:
    """422 si un code de rôle n'existe pas (registre semé)."""
    known = {
        code
        for (code,) in (await session.execute(select(Role.code))).all()
    }
    unknown = sorted(set(role_codes) - known)
    if unknown:
        raise ApiError(
            422,
            "VALIDATION_ERROR",
            f"Rôle(s) inconnu(s) : {', '.join(unknown)}.",
            errors=[
                {"field": "role_codes", "code": "UNKNOWN_ROLE", "message": code}
                for code in unknown
            ],
        )


async def _check_lang(session: AsyncSession, lang: str) -> None:
    """422 `UNKNOWN_LANG` si la langue n'est pas active."""
    active = (
        await session.execute(
            select(Language.code).where(Language.code == lang, Language.is_active.is_(True))
        )
    ).scalar_one_or_none()
    if active is None:
        raise ApiError(422, "UNKNOWN_LANG", f"Langue inconnue ou inactive : {lang}.")


async def _replace_roles(
    session: AsyncSession, user: User, role_codes: list[str]
) -> None:
    """Remplace les rôles d'un compte (registre vérifié en amont)."""
    ids = {
        row.id
        for row in (
            await session.execute(select(Role).where(Role.code.in_(role_codes)))
        ).scalars()
    }
    existing = {
        row[0]
        for row in (
            await session.execute(
                select(UserRole.role_id).where(UserRole.user_id == user.id)
            )
        ).all()
    }
    if existing - ids:
        await session.execute(
            delete(UserRole).where(
                UserRole.user_id == user.id,
                UserRole.role_id.in_(existing - ids),
            )
        )
    for role_id in ids - existing:
        session.add(UserRole(user_id=user.id, role_id=role_id))


async def _load_user(session: AsyncSession, user_id: uuid.UUID) -> User | None:
    return (
        await session.execute(select(User).where(User.id == user_id))
    ).scalar_one_or_none()


# ------------------------------------------------------------------- routes ---


@router.get("")
async def list_users(
    ctx: Annotated[AuthContext, Depends(require("users", "view"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> list[dict[str, Any]]:
    """Comptes du back-office (ordre e-mail)."""
    users = (
        await db.execute(select(User).order_by(User.email))
    ).scalars().all()
    return [user_payload(user, await _load_role_codes(db, user.id)) for user in users]


@router.post("", status_code=201)
async def create_user(
    payload: AdminUserCreate,
    request: Request,
    ctx: Annotated[AuthContext, Depends(require("users", "create"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    """Crée un compte ; sans mot de passe, émet l'invitation (201)."""
    email = payload.email.lower()
    duplicate = (
        await db.execute(select(User).where(User.email == email))
    ).scalar_one_or_none()
    if duplicate is not None:
        raise ApiError(409, "CONFLICT", "Un compte existe déjà avec cet e-mail.")
    await _check_role_codes(db, payload.role_codes)
    await _check_lang(db, payload.default_lang)

    if payload.password is not None and not password_is_strong(payload.password):
        raise ApiError(422, "VALIDATION_ERROR", "Mot de passe : 14 caractères minimum.")

    user = User(
        email=email,
        display_name=payload.display_name,
        password_hash=hash_password(payload.password) if payload.password else None,
        is_active=True,
        must_reset_password=payload.password is None,
        default_lang=payload.default_lang,
    )
    db.add(user)
    await db.flush()
    await _replace_roles(db, user, payload.role_codes)

    invitation_sent = False
    if payload.password is None and payload.send_invitation:
        await create_invitation(db, user, created_by=ctx.user, purpose="activate")
        invitation_sent = True

    await record_audit(
        db,
        action="user.create",
        entity_type="user",
        entity_id=user.id,
        actor=ctx.user,
        after={"email": email, "roles": payload.role_codes, "invitation": invitation_sent},
        ip=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )
    await db.commit()
    body = user_payload(user, await _load_role_codes(db, user.id))
    body["invitation_sent"] = invitation_sent
    return body


@router.get("/{user_id}")
async def get_user(
    user_id: uuid.UUID,
    ctx: Annotated[AuthContext, Depends(require("users", "view"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    """Fiche d'un compte."""
    user = await _load_user(db, user_id)
    if user is None:
        raise ApiError(404, "CONTENT_NOT_FOUND", "Compte introuvable.")
    return user_payload(user, await _load_role_codes(db, user.id))


@router.patch("/{user_id}")
async def patch_user(
    user_id: uuid.UUID,
    payload: AdminUserUpdate,
    request: Request,
    ctx: Annotated[AuthContext, Depends(require("users", "edit"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    """Profil + rôles ; l'e-mail n'est jamais modifiable."""
    user = await _load_user(db, user_id)
    if user is None:
        raise ApiError(404, "CONTENT_NOT_FOUND", "Compte introuvable.")

    before = user_payload(user, await _load_role_codes(db, user.id))
    if payload.default_lang is not None:
        await _check_lang(db, payload.default_lang)
        user.default_lang = payload.default_lang
    if payload.display_name is not None:
        user.display_name = payload.display_name
    role_codes = await _load_role_codes(db, user.id)
    if payload.role_codes is not None:
        await _check_role_codes(db, payload.role_codes)
        await _replace_roles(db, user, payload.role_codes)
        role_codes = await _load_role_codes(db, user.id)

    await record_audit(
        db,
        action="user.update",
        entity_type="user",
        entity_id=user.id,
        actor=ctx.user,
        before=before,
        after=user_payload(user, role_codes),
        ip=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )
    await db.commit()
    return user_payload(user, role_codes)


@router.post("/{user_id}/deactivate")
async def deactivate_user(
    user_id: uuid.UUID,
    request: Request,
    ctx: Annotated[AuthContext, Depends(require("users", "deactivate"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    """Désactive immédiatement un compte et révoque ses sessions actives."""
    user = await _load_user(db, user_id)
    if user is None:
        raise ApiError(404, "CONTENT_NOT_FOUND", "Compte introuvable.")
    if user.id == ctx.user.id:
        raise ApiError(
            409, "CONFLICT", "Impossible de désactiver votre propre compte."
        )

    user.is_active = False
    await db.execute(
        update(Session)
        .where(Session.user_id == user.id, Session.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )
    await record_audit(
        db,
        action="user.deactivate",
        entity_type="user",
        entity_id=user.id,
        actor=ctx.user,
        before={"is_active": True},
        after={"is_active": False},
        ip=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )
    await db.commit()
    return user_payload(user, await _load_role_codes(db, user.id))


@router.post("/{user_id}/mfa/reset", status_code=204)
async def reset_mfa(
    user_id: uuid.UUID,
    request: Request,
    ctx: Annotated[AuthContext, Depends(require("users", "edit"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    """Téléphone perdu : efface le secret TOTP ; réenrôlement à la connexion."""
    user = await _load_user(db, user_id)
    if user is None:
        raise ApiError(404, "CONTENT_NOT_FOUND", "Compte introuvable.")
    had_mfa = user.mfa_active
    user.mfa_active = False
    user.mfa_secret = None
    if had_mfa:
        await record_audit(
            db,
            action="user.mfa_reset",
            entity_type="user",
            entity_id=user.id,
            actor=ctx.user,
            ip=request.client.host if request.client else None,
            user_agent=request.headers.get("user-agent"),
        )
        await db.commit()
    return Response(status_code=204)


__all__ = ["router", "user_payload"]
