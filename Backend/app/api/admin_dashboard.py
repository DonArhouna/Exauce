"""Tableau de bord back-office — contrat `GET /admin/reports/dashboard` (EF-512).

Chaque groupe n'est présent que si la session détient la permission
correspondante (un groupe absent vaut « non autorisé » côté SPA).

Périmètre v1 (tranche socle) : `leads`, `publications` (draft / in_review),
`i18n` (complétude depuis `entity_translations`), `audit.recent`. Les groupes
`publication` (statut du site) et `content.unpublished_changes_count`
dépendent de la table `publication_jobs` — repoussés à la tranche des jobs de
publication (divergence consignée dans `Backoffice/docs/mock-divergences.md`).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, get_auth_context
from app.core.db import get_session
from app.models.auth import User
from app.models.content import Category, Publication
from app.models.i18n import EntityTranslation, Language
from app.models.leads import AuditLog, Lead

router = APIRouter(prefix="/admin/reports", tags=["admin-reports"])

#: Taille des échantillons (leads récents, audit récent).
RECENT_LIMIT = 5


def _lead_summary(lead: Lead) -> dict[str, Any]:
    """Corps `LeadSummary` du contrat."""
    return {
        "id": str(lead.id),
        "name": lead.name,
        "email": lead.email,
        "subject": lead.subject,
        "status": lead.status,
        "created_at": lead.created_at,
    }


def _audit_summary(entry: AuditLog, actor_name: str | None) -> dict[str, Any]:
    """Corps `AuditEntry` du contrat."""
    return {
        "id": str(entry.id),
        "at": entry.at,
        "actor_type": entry.actor_type,
        "actor_name": actor_name,
        "action": entry.action,
        "entity_type": entry.entity_type,
        "entity_id": entry.entity_id,
        "ip": entry.ip,
    }


def _has(ctx: AuthContext, module: str, action: str) -> bool:
    return any(
        permission.module == module and permission.action == action
        for permission in ctx.permissions
    )


@router.get("/dashboard")
async def dashboard(
    ctx: Annotated[AuthContext, Depends(get_auth_context)],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    """Agrégats du tableau de bord, groupes filtrés par permissions.

    Aucune permission globale n'est exigée par le contrat (401 seul) : chaque
    groupe conditionnel vérifie sa propre permission.
    """
    body: dict[str, Any] = {"generated_at": datetime.now(UTC)}

    if _has(ctx, "leads", "view"):
        new_count = (
            await db.execute(select(func.count()).select_from(Lead).where(Lead.status == "new"))
        ).scalar_one()
        recent_leads = (
            await db.execute(
                select(Lead).order_by(Lead.created_at.desc(), Lead.id.desc()).limit(RECENT_LIMIT)
            )
        ).scalars()
        body["leads"] = {
            "new_count": new_count,
            "recent": [_lead_summary(lead) for lead in recent_leads],
        }

    if _has(ctx, "publications", "view"):
        statuses = (
            await db.execute(
                select(Publication.status, func.count())
                .where(Publication.status.in_(["draft", "in_review"]))
                .group_by(Publication.status)
            )
        ).all()
        counts = dict(statuses)
        # Publications en ligne dont la catégorie manque au référentiel : elles
        # restent servies au public (`category_unknown`), mais l'anomalie doit
        # être visible en back-office pour être corrigée.
        category_unknown = (
            await db.execute(
                select(func.count())
                .select_from(Publication)
                .outerjoin(Category, Category.id == Publication.category_id)
                .where(Publication.status == "published", Category.id.is_(None))
            )
        ).scalar_one()
        body["publications"] = {
            "draft_count": counts.get("draft", 0),
            "in_review_count": counts.get("in_review", 0),
            "category_unknown_count": category_unknown,
        }

    if _has(ctx, "settings", "view"):
        # Complétude : cellules (entité × langue active) présentes dans
        # entity_translations, pondérées par le statut `published`. Les entités
        # sans aucune ligne de traduction ne sont pas décomptées (défaillance
        # connue, acceptable pour l'indicateur).
        lang_count = (
            await db.execute(
                select(func.count()).select_from(Language).where(Language.is_active.is_(True))
            )
        ).scalar_one()
        entities = (
            await db.execute(
                select(EntityTranslation.entity_type, EntityTranslation.entity_id).distinct()
            )
        ).all()
        published = (
            await db.execute(
                select(func.count())
                .select_from(EntityTranslation)
                .where(EntityTranslation.status == "published")
            )
        ).scalar_one()
        expected = len(entities) * max(lang_count, 1)
        missing = max(expected - published, 0)
        body["i18n"] = {
            "completeness_pct": round(published / expected * 100, 1) if expected else 0.0,
            "missing_count": missing,
        }

    if _has(ctx, "audit", "view"):
        rows = (
            await db.execute(
                select(AuditLog, User.display_name)
                .outerjoin(User, User.id == AuditLog.actor_id)
                .order_by(AuditLog.at.desc(), AuditLog.id.desc())
                .limit(RECENT_LIMIT)
            )
        ).all()
        body["audit"] = {"recent": [_audit_summary(entry, name) for entry, name in rows]}

    return body


__all__ = ["router"]
