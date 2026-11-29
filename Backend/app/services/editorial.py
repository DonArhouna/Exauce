"""Workflow éditorial des référentiels — partenaires, secteurs, interventions.

Décision du 2026-11-29 (note `modules-sans-workflow.md`) : seuls les modules
réservés à `admin` publient immédiatement. Les trois référentiels ci-dessous
relèvent du module `pages` :

- l'éditeur écrit un brouillon (`data`), sans toucher à la version en ligne ;
- le relecteur approuve (`pages:review`) ;
- l'admin publie (`pages:publish`) : `data` est alors copiée dans
  `published_data`, seule donnée lue par le public.

Ce module centralise le verrou optimiste, le contrôle de langue, les
transitions et la copie de publication, pour que les trois routeurs ne
diffèrent que par leurs champs.
"""

from __future__ import annotations

import re
import unicodedata
import uuid
from collections.abc import Awaitable, Callable, Sequence
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, require
from app.core.db import get_session
from app.core.errors import ApiError
from app.models.i18n import EntityTranslation
from app.services.audit import record_audit

LANGS: tuple[str, str] = ("fr", "en")


class WorkflowTransition(BaseModel):
    """Corps des quatre transitions (`PageTransitionRequest` du contrat)."""

    revision: int
    comment: str | None = Field(default=None, max_length=1000)


# ------------------------------------------------------------------ contrôles --


def check_lang(ctx: AuthContext, module: str, action: str, lang: str) -> None:
    """`403 NOT_PERMITTED_LANG` si la permission d'écrire cette langue manque."""
    for permission in ctx.permissions:
        if (
            permission.module == module
            and permission.action == action
            and (permission.lang is None or permission.lang == lang)
        ):
            return
    raise ApiError(403, "NOT_PERMITTED_LANG", f"Langue non autorisée : {lang}.")


def check_langs(ctx: AuthContext, module: str, action: str, langs: Sequence[str]) -> None:
    for lang in langs:
        check_lang(ctx, module, action, lang)


def has_permission(ctx: AuthContext, module: str, action: str) -> bool:
    return any(
        permission.module == module and permission.action == action
        for permission in ctx.permissions
    )


def require_permission(ctx: AuthContext, module: str, action: str, detail: str) -> None:
    if not has_permission(ctx, module, action):
        raise ApiError(403, "FORBIDDEN", detail)


def check_revision(entity: Any, revision: int) -> None:
    """`409 CONFLICT` si le client travaille sur une révision périmée."""
    if entity.revision != revision:
        raise ApiError(
            409,
            "CONFLICT",
            "Le contenu a changé depuis votre dernier chargement : rechargez-le.",
        )


def transition(entity: Any, expected: str) -> None:
    if entity.status != expected:
        raise ApiError(
            409,
            "INVALID_TRANSITION",
            f"Transition impossible depuis le statut {entity.status}.",
        )


def bump(entity: Any) -> None:
    entity.revision += 1


def reopen(entity: Any) -> None:
    """Ramène en `draft` un contenu relu ou publié que l'on modifie.

    Sans cette réouverture, la machine à états ne repartirait pas de `draft`
    et une fiche déjà publiée ne pourrait plus jamais être republiée (même
    constat que pour les pages, test de bout en bout 2026-11-28).
    """
    if entity.status != "draft":
        entity.status = "draft"
        entity.submitted_by = None


def slugify(text: str) -> str:
    """Slug d'URL stable (`Titre FR` → `titre-fr`)."""
    normalized = unicodedata.normalize("NFKD", text)
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii").lower()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text).strip("-")
    return slug[:150] or "contenu"


async def unique_slug(
    db: AsyncSession,
    *,
    entity_type: str,
    lang: str,
    base: str,
    exclude_id: uuid.UUID | None = None,
) -> str:
    """Slug libre pour `(entity_type, lang)` (`titre`, `titre-2`, …).

    La contrainte `uq_entity_translations_slug` est globale au couple : deux
    fiches de même titre ne peuvent pas partager la même ancre publique.
    """
    candidate = slugify(base)
    statement = select(EntityTranslation.slug).where(
        EntityTranslation.entity_type == entity_type,
        EntityTranslation.lang == lang,
        EntityTranslation.slug.like(f"{candidate}%"),
    )
    if exclude_id is not None:
        statement = statement.where(EntityTranslation.entity_id != exclude_id)
    taken = {slug for slug in (await db.execute(statement)).scalars() if slug}
    if candidate not in taken:
        return candidate
    for index in range(2, 100):
        numbered = f"{candidate}-{index}"
        if numbered not in taken:
            return numbered
    return f"{candidate}-{uuid.uuid4().hex[:6]}"


# --------------------------------------------------------------- traductions --


async def load_translations(
    db: AsyncSession,
    *,
    entity_type: str,
    entity_ids: Sequence[uuid.UUID],
) -> dict[uuid.UUID, dict[str, EntityTranslation]]:
    """Traductions FR/EN indexées par entité puis par langue."""
    if not entity_ids:
        return {}
    rows = (
        await db.execute(
            select(EntityTranslation).where(
                EntityTranslation.entity_type == entity_type,
                EntityTranslation.entity_id.in_(entity_ids),
                EntityTranslation.lang.in_(LANGS),
            )
        )
    ).scalars()
    result: dict[uuid.UUID, dict[str, EntityTranslation]] = {}
    for row in rows:
        result.setdefault(row.entity_id, {})[row.lang] = row
    return result


async def write_translation(
    db: AsyncSession,
    *,
    entity_type: str,
    entity_id: uuid.UUID,
    lang: str,
    data: dict[str, Any],
    slug: str | None,
    published: bool,
) -> None:
    """Écrit le brouillon d'une langue — ou le publie (`published=True`).

    Un brouillon ne touché pas `published_data` : la version en ligne reste
    celle de la dernière publication.
    """
    row = (
        await db.execute(
            select(EntityTranslation).where(
                EntityTranslation.entity_type == entity_type,
                EntityTranslation.entity_id == entity_id,
                EntityTranslation.lang == lang,
            )
        )
    ).scalar_one_or_none()
    if row is None:
        row = EntityTranslation(
            entity_type=entity_type,
            entity_id=entity_id,
            lang=lang,
            slug=slug,
            status="draft",
            data=data,
            published_data=dict(data) if published else None,
        )
        db.add(row)
        return
    row.data = data
    if slug:
        row.slug = slug
    if published:
        row.status = "published"
        row.published_data = dict(data)
        row.published_at = datetime.now(UTC)
    else:
        row.status = "draft"


async def publish_translations(
    db: AsyncSession, *, entity_type: str, entity_id: uuid.UUID
) -> datetime:
    """Copie `data` dans `published_data` pour toutes les langues de l'entité."""
    now = datetime.now(UTC)
    for row in (
        await db.execute(
            select(EntityTranslation).where(
                EntityTranslation.entity_type == entity_type,
                EntityTranslation.entity_id == entity_id,
            )
        )
    ).scalars():
        row.status = "published"
        row.published_data = dict(row.data)
        row.published_at = now
    return now


# ------------------------------------------------------------------- audit ----


async def audit(
    db: AsyncSession,
    *,
    request: Request,
    ctx: AuthContext,
    action: str,
    entity_type: str,
    entity_id: uuid.UUID,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
) -> None:
    await record_audit(
        db,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        actor=ctx.user,
        before=before,
        after=after,
        ip=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )


# ---------------------------------------------------------------- workflow ----


Loader = Callable[[AsyncSession, uuid.UUID], Awaitable[Any]]
Serializer = Callable[[AsyncSession, Any], Awaitable[dict[str, Any]]]


def register_workflow_routes(
    router: APIRouter,
    *,
    entity_type: str,
    loader: Loader,
    serializer: Serializer,
    audit_prefix: str,
    module: str = "pages",
) -> None:
    """Ajoute les quatre transitions du workflow éditorial au routeur.

    Même machine à états que les pages : `draft → in_review → approved →
    published`, avec auto-approbation interdite.

    Les dépendances sont passées en **valeurs par défaut** (`= Depends(...)`)
    et non dans des annotations `Annotated[...]` : le module active
    `from __future__ import annotations`, et une annotation sous forme de
    chaîne ne pourrait pas y résoudre la variable locale `module`.
    """
    guard_edit = require(module, "edit")
    guard_review = require(module, "review")
    guard_publish = require(module, "publish")

    @router.post("/{entity_id}/submit-review")
    async def submit_review(
        entity_id: uuid.UUID,
        payload: WorkflowTransition,
        request: Request,
        ctx: AuthContext = Depends(guard_edit),  # noqa: B008 — garde locale au routeur
        db: AsyncSession = Depends(get_session),  # noqa: B008
    ) -> dict[str, Any]:
        entity = await loader(db, entity_id)
        check_revision(entity, payload.revision)
        transition(entity, "draft")
        entity.status = "in_review"
        entity.submitted_by = ctx.user.id
        bump(entity)
        await audit(
            db,
            request=request,
            ctx=ctx,
            action=f"{audit_prefix}.workflow",
            entity_type=entity_type,
            entity_id=entity.id,
            before={"status": "draft"},
            after={"status": "in_review"},
        )
        await db.commit()
        return await serializer(db, entity)

    @router.post("/{entity_id}/approve")
    async def approve(
        entity_id: uuid.UUID,
        payload: WorkflowTransition,
        request: Request,
        ctx: AuthContext = Depends(guard_review),  # noqa: B008 — garde locale au routeur
        db: AsyncSession = Depends(get_session),  # noqa: B008
    ) -> dict[str, Any]:
        entity = await loader(db, entity_id)
        check_revision(entity, payload.revision)
        transition(entity, "in_review")
        if entity.submitted_by == ctx.user.id:
            raise ApiError(
                403,
                "AUTO_APPROVAL_FORBIDDEN",
                "Le compte qui a soumis le contenu ne peut pas l'approuver.",
            )
        entity.status = "approved"
        entity.submitted_by = None
        bump(entity)
        await audit(
            db,
            request=request,
            ctx=ctx,
            action=f"{audit_prefix}.workflow",
            entity_type=entity_type,
            entity_id=entity.id,
            before={"status": "in_review"},
            after={"status": "approved"},
        )
        await db.commit()
        return await serializer(db, entity)

    @router.post("/{entity_id}/reject")
    async def reject(
        entity_id: uuid.UUID,
        payload: WorkflowTransition,
        request: Request,
        ctx: AuthContext = Depends(guard_review),  # noqa: B008 — garde locale au routeur
        db: AsyncSession = Depends(get_session),  # noqa: B008
    ) -> dict[str, Any]:
        entity = await loader(db, entity_id)
        check_revision(entity, payload.revision)
        transition(entity, "in_review")
        comment = (payload.comment or "").strip()
        if not comment:
            raise ApiError(
                422,
                "VALIDATION_ERROR",
                "Le motif de rejet est obligatoire.",
                errors=[{"field": "comment", "code": "REQUIRED", "message": "Motif requis."}],
            )
        entity.status = "draft"
        entity.submitted_by = None
        bump(entity)
        await audit(
            db,
            request=request,
            ctx=ctx,
            action=f"{audit_prefix}.workflow",
            entity_type=entity_type,
            entity_id=entity.id,
            before={"status": "in_review"},
            after={"status": "draft", "comment": comment},
        )
        await db.commit()
        return await serializer(db, entity)

    @router.post("/{entity_id}/publish")
    async def publish(
        entity_id: uuid.UUID,
        payload: WorkflowTransition,
        request: Request,
        ctx: AuthContext = Depends(guard_publish),  # noqa: B008 — garde locale au routeur
        db: AsyncSession = Depends(get_session),  # noqa: B008
    ) -> dict[str, Any]:
        entity = await loader(db, entity_id)
        check_revision(entity, payload.revision)
        transition(entity, "approved")
        now = await publish_translations(db, entity_type=entity_type, entity_id=entity.id)
        entity.status = "published"
        entity.submitted_by = None
        bump(entity)
        await audit(
            db,
            request=request,
            ctx=ctx,
            action=f"{audit_prefix}.publish",
            entity_type=entity_type,
            entity_id=entity.id,
            before={"status": "approved"},
            after={"status": "published", "published_at": now.isoformat()},
        )
        await db.commit()
        return await serializer(db, entity)


__all__ = [
    "LANGS",
    "WorkflowTransition",
    "audit",
    "bump",
    "check_lang",
    "check_langs",
    "check_revision",
    "has_permission",
    "load_translations",
    "publish_translations",
    "register_workflow_routes",
    "reopen",
    "require_permission",
    "slugify",
    "transition",
    "unique_slug",
    "write_translation",
]
