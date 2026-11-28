"""Édition des pages et sections — contrat `/admin/pages` (EF-501).

Le Backend est la source de vérité : le Backoffice lit ces routes et écrit
les champs qu'il affiche. Toute mutation compare `revision` (verrou
optimiste) et renvoie la page complète avec sa nouvelle révision.

Workflow en quatre routes : `submit-review`, `approve`, `reject`, `publish`.
`submitted_by` interdit l'auto-approbation. Les traductions passent en
`draft` à l'écriture et repassent en `published` à la publication, ce qui
fait fonctionner le repli de langue du site public entre les deux.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, require, require_lang
from app.core.db import get_session
from app.core.errors import ApiError
from app.models.content import Page, PageSection, SectionType
from app.models.i18n import EntityTranslation
from app.services.audit import record_audit

router = APIRouter(prefix="/admin", tags=["admin-pages"])

LANGS = ("fr", "en")


# ------------------------------------------------------------------ schémas --


class PagePatch(BaseModel):
    """`PATCH /admin/pages/{id}` — navigation et bandeaux.

    Le statut ne passe pas par cette route : le workflow en quatre routes
    (`submit-review`, `approve`, `reject`, `publish`) en est seul maître.
    """

    revision: int = Field(ge=0)
    is_in_nav: bool | None = None
    nav_position: int | None = Field(default=None, ge=0)
    banners_pending: bool | None = None


class PageContentUpdate(BaseModel):
    revision: int = Field(ge=0)
    title: str | None = None
    nav_label: str | None = None
    intro: str | None = None


class PageSeoUpdate(BaseModel):
    revision: int = Field(ge=0)
    seo_title: str | None = None
    seo_description: str | None = None


class SectionUpsert(BaseModel):
    section_type: str
    source_key: str | None = None
    position: int | None = Field(default=None, ge=0)
    is_active: bool = True
    config: dict[str, Any] = Field(default_factory=dict)
    data: dict[str, dict[str, Any]] = Field(default_factory=dict)
    revision: int = Field(ge=0)


class SectionPatch(BaseModel):
    revision: int = Field(ge=0)
    position: int | None = Field(default=None, ge=0)
    is_active: bool | None = None


class SectionContentUpdate(BaseModel):
    revision: int = Field(ge=0)
    data: dict[str, Any]


class PageTransitionRequest(BaseModel):
    revision: int = Field(ge=0)
    comment: str | None = Field(default=None, max_length=1000)


# ------------------------------------------------------------------ helpers ---


async def _audit(
    request: Request,
    db: AsyncSession,
    ctx: AuthContext,
    action: str,
    entity_type: str,
    entity_id: uuid.UUID,
    *,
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


async def _page(db: AsyncSession, page_id: uuid.UUID) -> Page:
    page = (await db.execute(select(Page).where(Page.id == page_id))).scalar_one_or_none()
    if page is None:
        raise ApiError(404, "CONTENT_NOT_FOUND", "Page introuvable.")
    return page


async def _section(db: AsyncSession, section_id: uuid.UUID) -> PageSection:
    section = (
        await db.execute(select(PageSection).where(PageSection.id == section_id))
    ).scalar_one_or_none()
    if section is None:
        raise ApiError(404, "CONTENT_NOT_FOUND", "Section introuvable.")
    return section


def _reopen(page: Page) -> None:
    """Ramène en `draft` une page publiée dès qu'on la modifie.

    La machine à états ne part que de `draft` (`draft → in_review → approved →
    published → unpublished`) : sans cette réouverture, un contenu validé sur
    une page **déjà publiée** ne pouvait plus jamais être republié, et l'écran
    n'offrait aucune action (constat du test de bout en bout 2026-11-28).
    """
    if page.status == "published":
        page.status = "draft"


def _check_revision(page: Page, revision: int) -> None:
    if page.revision != revision:
        raise ApiError(
            409,
            "CONFLICT",
            f"Révision périmée (courante : {page.revision}). Rechargez la page.",
        )


async def _translations(
    db: AsyncSession,
    entity_type: str,
    entity_ids: list[uuid.UUID],
    langs: tuple[str, ...] = LANGS,
) -> dict[uuid.UUID, dict[str, EntityTranslation]]:
    if not entity_ids:
        return {}
    rows = (
        await db.execute(
            select(EntityTranslation).where(
                EntityTranslation.entity_type == entity_type,
                EntityTranslation.entity_id.in_(entity_ids),
                EntityTranslation.lang.in_(langs),
            )
        )
    ).scalars()
    result: dict[uuid.UUID, dict[str, EntityTranslation]] = {}
    for row in rows:
        result.setdefault(row.entity_id, {})[row.lang] = row
    return result


async def _translation(
    db: AsyncSession, entity_type: str, entity_id: uuid.UUID, lang: str
) -> EntityTranslation:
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
            status="draft",
            data={},
        )
        db.add(row)
        await db.flush()
    return row


def _localized(translations: dict[str, EntityTranslation], key: str) -> dict[str, str]:
    return {
        lang: str(translations[lang].data.get(key, "")) if lang in translations else ""
        for lang in LANGS
    }


def _serialize_section(
    section: PageSection, translations: dict[str, EntityTranslation]
) -> dict[str, Any]:
    return {
        "id": section.id,
        "section_type": section.section_type,
        "source_key": section.source_key,
        "position": section.position,
        "is_active": section.is_active,
        "config": section.config or {},
        "data": {
            lang: dict(translations[lang].data) if lang in translations else {} for lang in LANGS
        },
    }


async def _page_detail(db: AsyncSession, page: Page) -> dict[str, Any]:
    translations = (await _translations(db, "page", [page.id])).get(page.id, {})
    sections = list(
        (
            await db.execute(
                select(PageSection)
                .where(PageSection.page_id == page.id)
                .order_by(PageSection.position)
            )
        ).scalars()
    )
    section_translations = await _translations(
        db, "page_section", [section.id for section in sections]
    )
    titles = _localized(translations, "title")
    return {
        "id": page.id,
        "page_key": page.page_key,
        "template": page.template,
        "is_in_nav": page.is_in_nav,
        "nav_position": page.nav_position,
        "is_system": page.is_system,
        "status": page.status,
        "banners_pending": page.banners_pending,
        "revision": page.revision,
        "title": {"value": titles["fr"], "is_fallback": False},
        "titles": titles,
        "nav_label": _localized(translations, "nav_label"),
        "intro": _localized(translations, "intro"),
        "seo_title": _localized(translations, "seo_title"),
        "seo_description": _localized(translations, "seo_description"),
        "slugs": {
            lang: (translations[lang].slug or "") if lang in translations else "" for lang in LANGS
        },
        "section_count": len(sections),
        "sections": [
            _serialize_section(section, section_translations.get(section.id, {}))
            for section in sections
        ],
    }


def _bump(page: Page) -> None:
    page.revision += 1


def _check_lang(ctx: AuthContext, module: str, action: str, lang: str) -> None:
    for permission in ctx.permissions:
        if (
            permission.module == module
            and permission.action == action
            and (permission.lang is None or permission.lang == lang)
        ):
            return
    raise ApiError(403, "NOT_PERMITTED_LANG", f"Langue non autorisée : {lang}.")


def _validate_data(
    schema: dict[str, Any], data: dict[str, Any], path: str = ""
) -> tuple[list[dict[str, str]], dict[str, Any]]:
    """Valide `data` contre le `translation_schema` du catalogue.

    Retourne (erreurs au format `errors[]`, données nettoyées). Les champs
    `readOnly` sont retirés ; les champs inconnus sont conservés.
    """
    errors: list[dict[str, str]] = []
    properties = schema.get("properties", {})
    required = schema.get("required", [])
    cleaned = dict(data)

    for key in required:
        prop = properties.get(key, {})
        if prop.get("readOnly"):
            continue
        value = data.get(key)
        if value is None or value == "" or value == []:
            errors.append(
                {
                    "field": f"{path}{key}",
                    "code": "REQUIRED",
                    "message": "Champ requis.",
                }
            )

    for key, prop in properties.items():
        field_path = f"{path}{key}"
        if prop.get("readOnly"):
            cleaned.pop(key, None)
            continue
        if key not in data:
            continue
        value = data[key]
        kind = prop.get("type")
        if kind == "array":
            if not isinstance(value, list):
                errors.append({"field": field_path, "code": "TYPE", "message": "Liste attendue."})
                continue
            item_schema = prop.get("items", {})
            items: list[Any] = []
            for index, item in enumerate(value):
                if item_schema.get("type") == "object":
                    if not isinstance(item, dict):
                        errors.append(
                            {
                                "field": f"{field_path}.{index}",
                                "code": "TYPE",
                                "message": "Objet attendu.",
                            }
                        )
                        continue
                    item_errors, item_clean = _validate_data(
                        item_schema, item, f"{field_path}.{index}."
                    )
                    errors.extend(item_errors)
                    items.append(item_clean)
                else:
                    items.append(item)
            cleaned[key] = items
        elif kind == "string":
            if not isinstance(value, str):
                errors.append({"field": field_path, "code": "TYPE", "message": "Texte attendu."})
            elif prop.get("maxLength") and len(value) > prop["maxLength"]:
                errors.append(
                    {
                        "field": field_path,
                        "code": "MAX_LENGTH",
                        "message": f"{prop['maxLength']} caractères maximum.",
                    }
                )
    return errors, cleaned


async def _renumber(db: AsyncSession, page_id: uuid.UUID) -> list[PageSection]:
    """Renumérote les positions 1..n dans l'ordre courant (contrainte différée)."""
    sections = list(
        (
            await db.execute(
                select(PageSection)
                .where(PageSection.page_id == page_id)
                .order_by(PageSection.position, PageSection.id)
            )
        ).scalars()
    )
    for index, section in enumerate(sections, start=1):
        section.position = index
    await db.flush()
    return sections


# ------------------------------------------------------------------- lecture --


@router.get("/pages")
async def list_pages(
    ctx: Annotated[AuthContext, Depends(require("pages", "view"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> list[dict[str, Any]]:
    """Liste des pages : navigation d'abord, puis `page_key`."""
    pages = list((await db.execute(select(Page))).scalars())
    translations = await _translations(db, "page", [page.id for page in pages])
    counts = dict(
        (
            await db.execute(
                select(PageSection.page_id, func.count())
                .where(PageSection.page_id.in_([page.id for page in pages]))
                .group_by(PageSection.page_id)
            )
        ).all()
    )
    ordered = sorted(
        pages,
        key=lambda page: (
            not page.is_in_nav,
            page.nav_position if page.nav_position is not None else 0,
            page.page_key,
        ),
    )
    return [
        {
            "id": page.id,
            "page_key": page.page_key,
            "template": page.template,
            "is_in_nav": page.is_in_nav,
            "nav_position": page.nav_position,
            "is_system": page.is_system,
            "status": page.status,
            "title": _localized(translations.get(page.id, {}), "title"),
            "section_count": int(counts.get(page.id, 0)),
        }
        for page in ordered
    ]


@router.get("/pages/{page_id}")
async def get_page(
    page_id: uuid.UUID,
    ctx: Annotated[AuthContext, Depends(require("pages", "view"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    """Détail complet : champs bilingues, slugs, sections ordonnées."""
    return await _page_detail(db, await _page(db, page_id))


# ------------------------------------------------------------------ écriture --


@router.patch("/pages/{page_id}")
async def patch_page(
    page_id: uuid.UUID,
    payload: PagePatch,
    request: Request,
    ctx: Annotated[AuthContext, Depends(require("pages", "edit"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    """Navigation et bandeaux. `revision` protège l'ordre."""
    page = await _page(db, page_id)
    fields = payload.model_fields_set
    _check_revision(page, payload.revision)
    if payload.is_in_nav is False and page.is_system:
        raise ApiError(
            422, "VALIDATION_ERROR", "Une page système reste toujours dans la navigation."
        )

    before = {
        "is_in_nav": page.is_in_nav,
        "nav_position": page.nav_position,
        "banners_pending": page.banners_pending,
    }
    if "is_in_nav" in fields and payload.is_in_nav is not None:
        page.is_in_nav = payload.is_in_nav
        if not payload.is_in_nav:
            page.nav_position = None
    if "nav_position" in fields:
        page.nav_position = payload.nav_position
    if "banners_pending" in fields and payload.banners_pending is not None:
        page.banners_pending = payload.banners_pending
    _reopen(page)
    _bump(page)
    await _audit(
        request,
        db,
        ctx,
        "page.update",
        "page",
        page.id,
        before=before,
        after={
            "is_in_nav": page.is_in_nav,
            "nav_position": page.nav_position,
            "banners_pending": page.banners_pending,
        },
    )
    await db.commit()
    return await _page_detail(db, page)


@router.put("/pages/{page_id}/content/{lang}")
async def put_page_content(
    page_id: uuid.UUID,
    lang: str,
    payload: PageContentUpdate,
    request: Request,
    ctx: Annotated[AuthContext, Depends(require_lang("pages", "edit"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    """Écrit `title`, `nav_label`, `intro` d'une langue."""
    page = await _page(db, page_id)
    _check_revision(page, payload.revision)
    fields: dict[str, Any] = {
        key: getattr(payload, key)
        for key in ("title", "nav_label", "intro")
        if key in payload.model_fields_set
    }
    if not fields:
        raise ApiError(422, "VALIDATION_ERROR", "Aucun champ de page à enregistrer.")

    translation = await _translation(db, "page", page.id, lang)
    before = {key: translation.data.get(key) for key in fields}
    translation.data = {**translation.data, **fields}
    translation.status = "draft"
    _reopen(page)
    _bump(page)
    await _audit(
        request,
        db,
        ctx,
        "page.translation",
        "page",
        page.id,
        before={**before, "lang": lang},
        after={**fields, "lang": lang},
    )
    await db.commit()
    return await _page_detail(db, page)


@router.put("/pages/{page_id}/seo/{lang}")
async def put_page_seo(
    page_id: uuid.UUID,
    lang: str,
    payload: PageSeoUpdate,
    request: Request,
    ctx: Annotated[AuthContext, Depends(require_lang("seo", "edit"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    """Écrit `seo_title` et `seo_description` d'une langue."""
    page = await _page(db, page_id)
    _check_revision(page, payload.revision)
    fields: dict[str, Any] = {
        key: getattr(payload, key)
        for key in ("seo_title", "seo_description")
        if key in payload.model_fields_set
    }
    if not fields:
        raise ApiError(422, "VALIDATION_ERROR", "Aucun champ SEO à enregistrer.")

    translation = await _translation(db, "page", page.id, lang)
    before = {key: translation.data.get(key) for key in fields}
    translation.data = {**translation.data, **fields}
    translation.status = "draft"
    _reopen(page)
    _bump(page)
    await _audit(
        request,
        db,
        ctx,
        "page.translation",
        "page",
        page.id,
        before={**before, "lang": lang},
        after={**fields, "lang": lang},
    )
    await db.commit()
    return await _page_detail(db, page)


@router.post("/pages/{page_id}/sections", status_code=201)
async def add_section(
    page_id: uuid.UUID,
    payload: SectionUpsert,
    request: Request,
    ctx: Annotated[AuthContext, Depends(require("pages", "edit"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    """Ajoute un bloc ; `editable=false` est refusé en 409."""
    page = await _page(db, page_id)
    _check_revision(page, payload.revision)

    section_type = (
        await db.execute(select(SectionType).where(SectionType.code == payload.section_type))
    ).scalar_one_or_none()
    if section_type is None or not section_type.is_active:
        raise ApiError(422, "VALIDATION_ERROR", "Type de section inconnu.")
    if not section_type.is_editable:
        raise ApiError(
            409,
            "SECTION_TYPE_NOT_EDITABLE",
            f"Le type {section_type.code} n'est pas éditable.",
        )

    existing = list(
        (
            await db.execute(
                select(PageSection)
                .where(PageSection.page_id == page.id)
                .order_by(PageSection.position)
            )
        ).scalars()
    )
    position = payload.position if payload.position is not None else len(existing) + 1
    position = max(1, min(position, len(existing) + 1))

    section = PageSection(
        page_id=page.id,
        section_type=payload.section_type,
        source_key=payload.source_key,
        position=position,
        is_active=payload.is_active,
        config=payload.config,
    )
    db.add(section)
    await db.flush()

    for lang in LANGS:
        db.add(
            EntityTranslation(
                entity_type="page_section",
                entity_id=section.id,
                lang=lang,
                status="draft",
                data=payload.data.get(lang, {}),
            )
        )
    await db.flush()

    ordered = sorted(existing + [section], key=lambda item: item.position)
    for index, item in enumerate(ordered, start=1):
        item.position = index
    await db.flush()

    _bump(page)
    await _audit(
        request,
        db,
        ctx,
        "section.create",
        "page_section",
        section.id,
        after={
            "page_id": str(page.id),
            "section_type": section.section_type,
            "position": section.position,
        },
    )
    await db.commit()
    translations = (await _translations(db, "page_section", [section.id])).get(section.id, {})
    return {
        "page": await _page_detail(db, page),
        "section": _serialize_section(section, translations),
    }


@router.patch("/sections/{section_id}")
async def patch_section(
    section_id: uuid.UUID,
    payload: SectionPatch,
    request: Request,
    ctx: Annotated[AuthContext, Depends(require("pages", "edit"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    """Position et activation d'un bloc."""
    section = await _section(db, section_id)
    page = await _page(db, section.page_id)
    _check_revision(page, payload.revision)

    before = {"position": section.position, "is_active": section.is_active}
    if payload.position is not None and payload.position != section.position:
        siblings = list(
            (
                await db.execute(
                    select(PageSection)
                    .where(PageSection.page_id == page.id)
                    .order_by(PageSection.position)
                )
            ).scalars()
        )
        siblings = [item for item in siblings if item.id != section.id]
        target = max(1, min(payload.position, len(siblings) + 1))
        siblings.insert(target - 1, section)
        for index, item in enumerate(siblings, start=1):
            item.position = index
        await db.flush()
    if payload.is_active is not None:
        section.is_active = payload.is_active

    _bump(page)
    await _audit(
        request,
        db,
        ctx,
        "section.move" if payload.position is not None else "section.update",
        "page_section",
        section.id,
        before=before,
        after={"position": section.position, "is_active": section.is_active},
    )
    await db.commit()
    translations = (await _translations(db, "page_section", [section.id])).get(section.id, {})
    return {
        "page": await _page_detail(db, page),
        "section": _serialize_section(section, translations),
    }


@router.delete("/sections/{section_id}", status_code=204)
async def delete_section(
    section_id: uuid.UUID,
    request: Request,
    ctx: Annotated[AuthContext, Depends(require("pages", "delete"))],
    db: Annotated[AsyncSession, Depends(get_session)],
    revision: Annotated[int | None, Query(ge=0)] = None,
) -> None:
    """Supprime un bloc ; `revision` en paramètre de requête (ou dans le corps)."""
    section = await _section(db, section_id)
    page = await _page(db, section.page_id)
    if revision is None:
        raise ApiError(422, "VALIDATION_ERROR", "Révision absente.")
    _check_revision(page, revision)

    await db.execute(
        delete(EntityTranslation).where(
            EntityTranslation.entity_type == "page_section",
            EntityTranslation.entity_id == section.id,
        )
    )
    await db.delete(section)
    await db.flush()
    await _renumber(db, page.id)
    _bump(page)
    await _audit(
        request,
        db,
        ctx,
        "section.delete",
        "page_section",
        section.id,
        before={"page_id": str(page.id), "section_type": section.section_type},
    )
    await db.commit()


@router.put("/sections/{section_id}/content/{lang}")
async def put_section_content(
    section_id: uuid.UUID,
    lang: str,
    payload: SectionContentUpdate,
    request: Request,
    ctx: Annotated[AuthContext, Depends(require_lang("pages", "edit"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    """Écrit les données d'une langue, validées par le catalogue."""
    section = await _section(db, section_id)
    page = await _page(db, section.page_id)
    _check_revision(page, payload.revision)

    section_type = (
        await db.execute(select(SectionType).where(SectionType.code == section.section_type))
    ).scalar_one_or_none()
    if section_type is None:
        raise ApiError(422, "VALIDATION_ERROR", "Type de section inconnu.")
    if not section_type.is_editable:
        raise ApiError(
            409,
            "SECTION_TYPE_NOT_EDITABLE",
            f"Le type {section_type.code} n'est pas éditable.",
        )

    errors, cleaned = _validate_data(section_type.translation_schema, payload.data)
    if errors:
        raise ApiError(
            422,
            "VALIDATION_ERROR",
            "Données de section invalides.",
            errors=errors,
        )

    translation = await _translation(db, "page_section", section.id, lang)
    before = dict(translation.data)
    translation.data = cleaned
    translation.status = "draft"
    _reopen(page)
    _bump(page)
    await _audit(
        request,
        db,
        ctx,
        "section.translation",
        "page_section",
        section.id,
        before={"lang": lang, "data": before},
        after={"lang": lang, "data": cleaned},
    )
    await db.commit()
    translations = (await _translations(db, "page_section", [section.id])).get(section.id, {})
    return {
        "page": await _page_detail(db, page),
        "section": _serialize_section(section, translations),
    }


# ------------------------------------------------------------------ workflow --


def _transition(page: Page, expected: str) -> None:
    if page.status != expected:
        raise ApiError(
            409,
            "INVALID_TRANSITION",
            f"Transition impossible depuis le statut {page.status}.",
        )


@router.post("/pages/{page_id}/submit-review")
async def submit_review(
    page_id: uuid.UUID,
    payload: PageTransitionRequest,
    request: Request,
    ctx: Annotated[AuthContext, Depends(require("pages", "edit"))],
    db: Annotated[AsyncSession, Depends(get_session)],
    lang: Annotated[str | None, Query(pattern=r"^(fr|en)$")] = None,
) -> dict[str, Any]:
    """`draft → in_review`, mémorise l'auteur de la soumission."""
    page = await _page(db, page_id)
    _check_revision(page, payload.revision)
    _transition(page, "draft")
    if lang is not None:
        _check_lang(ctx, "pages", "edit", lang)

    page.status = "in_review"
    page.submitted_by = ctx.user.id
    _bump(page)
    await _audit(
        request,
        db,
        ctx,
        "page.workflow",
        "page",
        page.id,
        before={"status": "draft"},
        after={"status": "in_review", "lang": lang},
    )
    await db.commit()
    return await _page_detail(db, page)


@router.post("/pages/{page_id}/approve")
async def approve_page(
    page_id: uuid.UUID,
    payload: PageTransitionRequest,
    request: Request,
    ctx: Annotated[AuthContext, Depends(require("pages", "review"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    """`in_review → approved`, sans auto-approbation."""
    page = await _page(db, page_id)
    _check_revision(page, payload.revision)
    _transition(page, "in_review")
    if page.submitted_by == ctx.user.id:
        raise ApiError(
            403,
            "AUTO_APPROVAL_FORBIDDEN",
            "Le compte qui a soumis la page ne peut pas l'approuver.",
        )

    page.status = "approved"
    page.submitted_by = None
    _bump(page)
    await _audit(
        request,
        db,
        ctx,
        "page.workflow",
        "page",
        page.id,
        before={"status": "in_review"},
        after={"status": "approved"},
    )
    await db.commit()
    return await _page_detail(db, page)


@router.post("/pages/{page_id}/reject")
async def reject_page(
    page_id: uuid.UUID,
    payload: PageTransitionRequest,
    request: Request,
    ctx: Annotated[AuthContext, Depends(require("pages", "review"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    """`in_review → draft`, motif obligatoire."""
    page = await _page(db, page_id)
    _check_revision(page, payload.revision)
    _transition(page, "in_review")
    comment = (payload.comment or "").strip()
    if not comment:
        raise ApiError(
            422,
            "VALIDATION_ERROR",
            "Le motif de rejet est obligatoire.",
            errors=[{"field": "comment", "code": "REQUIRED", "message": "Motif requis."}],
        )

    page.status = "draft"
    page.submitted_by = None
    _bump(page)
    await _audit(
        request,
        db,
        ctx,
        "page.workflow",
        "page",
        page.id,
        before={"status": "in_review"},
        after={"status": "draft", "comment": comment},
    )
    await db.commit()
    return await _page_detail(db, page)


@router.post("/pages/{page_id}/publish")
async def publish_page(
    page_id: uuid.UUID,
    payload: PageTransitionRequest,
    request: Request,
    ctx: Annotated[AuthContext, Depends(require("pages", "publish"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    """`approved → published`, publie les traductions de la page et des blocs."""
    page = await _page(db, page_id)
    _check_revision(page, payload.revision)
    _transition(page, "approved")
    if page.banners_pending:
        raise ApiError(
            422,
            "VALIDATION_ERROR",
            "Bandeaux légaux non finalisés : publication refusée.",
            errors=[
                {
                    "field": "banners_pending",
                    "code": "BANNERS_PENDING",
                    "message": "Finalisez les bandeaux légaux.",
                }
            ],
        )

    now = datetime.now(UTC)
    page.status = "published"
    page.submitted_by = None

    for row in (
        await db.execute(
            select(EntityTranslation).where(
                EntityTranslation.entity_type == "page",
                EntityTranslation.entity_id == page.id,
            )
        )
    ).scalars():
        row.status = "published"
        row.published_data = dict(row.data)
        row.published_at = now

    section_ids = [
        section.id
        for section in (
            await db.execute(select(PageSection).where(PageSection.page_id == page.id))
        ).scalars()
    ]
    if section_ids:
        for row in (
            await db.execute(
                select(EntityTranslation).where(
                    EntityTranslation.entity_type == "page_section",
                    EntityTranslation.entity_id.in_(section_ids),
                )
            )
        ).scalars():
            row.status = "published"
            row.published_data = dict(row.data)
            row.published_at = now

    _bump(page)
    await _audit(
        request,
        db,
        ctx,
        "page.publish",
        "page",
        page.id,
        before={"status": "approved"},
        after={"status": "published", "published_at": now.isoformat()},
    )
    await db.commit()
    return await _page_detail(db, page)


__all__ = ["router"]
