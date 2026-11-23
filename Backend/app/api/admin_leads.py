"""Demandes de contact (leads) — contrat `/admin/leads` (EF-304/305).

Tranche 2, sans migration : le formulaire public ne collecte ni société ni
secteur, donc ces colonnes ne sont ni stockées ni exportées (minimisation).
L'export par défaut ne contient pas le message libre ; `include_message=true`
exige un compte MFA actif et laisse une trace d'audit explicite.
"""

from __future__ import annotations

import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, require
from app.core.db import get_session
from app.core.errors import ApiError
from app.models.leads import LeadNote
from app.services import leads as service
from app.services.audit import record_audit

router = APIRouter(prefix="/admin/leads", tags=["admin-leads"])

LeadStatus = Literal["new", "in_progress", "waiting", "done", "rejected", "anonymized"]


class LeadStatusUpdate(BaseModel):
    """Corps `LeadStatusUpdate` du contrat."""

    status: LeadStatus
    note: str | None = Field(default=None, max_length=5000)


class LeadNoteCreate(BaseModel):
    """Corps `LeadNoteCreate` du contrat (`internal` par défaut `true`)."""

    note: str = Field(min_length=1, max_length=5000)
    internal: bool = True


def _has_permission(ctx: AuthContext, module: str, action: str) -> bool:
    return any(p.module == module and p.action == action for p in ctx.permissions)


def _audit_meta(request: Request) -> dict[str, Any]:
    return {
        "ip": request.client.host if request.client else None,
        "user_agent": request.headers.get("user-agent"),
    }


# ------------------------------------------------------------------- export ---


@router.get("/export.csv")
async def export_csv(
    request: Request,
    ctx: Annotated[AuthContext, Depends(require("leads", "export"))],
    db: Annotated[AsyncSession, Depends(get_session)],
    include_message: bool = False,
) -> Response:
    """Export CSV (anonymisés exclus) ; message libre sous MFA + audit."""
    if include_message and not ctx.user.mfa_active:
        reason = (
            "MFA_ENROLLMENT_REQUIRED"
            if ctx.user.mfa_secret is None
            else "MFA_VERIFICATION_REQUIRED"
        )
        raise ApiError(
            403,
            "MFA_REQUIRED",
            "L'export du message libre exige une session MFA vérifiée.",
            errors=[
                {
                    "field": "mfa",
                    "code": reason,
                    "message": "Activez ou vérifiez votre authentification à deux facteurs.",
                }
            ],
        )

    rows, excluded = await service.export_leads(db, include_message=include_message)
    body = service.build_csv(rows, include_message=include_message)
    await record_audit(
        db,
        action="lead.export",
        entity_type="lead",
        actor=ctx.user,
        after={
            "include_message": include_message,
            "rows": len(rows),
            "anonymized_excluded": excluded,
        },
        **_audit_meta(request),
    )
    await db.commit()
    return Response(
        content=body,
        media_type="text/csv",
        headers={
            "Content-Disposition": 'attachment; filename="demandes.csv"',
            "X-Anonymized-Excluded": str(excluded),
        },
    )


# -------------------------------------------------------------------- liste ---


@router.get("")
async def list_leads(
    ctx: Annotated[AuthContext, Depends(require("leads", "view"))],
    db: Annotated[AsyncSession, Depends(get_session)],
    status: LeadStatus | None = None,
    limit: int = Query(default=20, ge=1, le=service.MAX_LIMIT),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    """Liste paginée et filtrable (`{items, total}`)."""
    rows, total = await service.list_leads(db, status=status, limit=limit, offset=offset)
    notes = await service.notes_for(db, [lead.id for lead in rows])
    return {
        "items": [service.lead_payload(lead, notes[lead.id]) for lead in rows],
        "total": total,
    }


@router.get("/{lead_id}")
async def get_lead(
    lead_id: uuid.UUID,
    ctx: Annotated[AuthContext, Depends(require("leads", "view"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    """Détail d'une demande et de ses notes internes."""
    lead = await service.get_lead(db, lead_id)
    notes = await service.get_notes(db, lead.id)
    return service.lead_payload(lead, notes)


# ------------------------------------------------------------------- statut ---


@router.patch("/{lead_id}/status")
async def update_status(
    lead_id: uuid.UUID,
    payload: LeadStatusUpdate,
    request: Request,
    ctx: Annotated[AuthContext, Depends(require("leads", "status"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    """Change le statut ; `anonymized` efface les données personnelles."""
    lead = await service.get_lead(db, lead_id)
    previous = lead.status

    if payload.status == service.ANONYMIZED and previous != service.ANONYMIZED:
        # Effacement irréversible : permission dédiée (`leads:anonymize`).
        if not _has_permission(ctx, "leads", "anonymize"):
            raise ApiError(
                403,
                "FORBIDDEN",
                "Permission requise : leads:anonymize.",
            )
        service.assert_transition(previous, payload.status)
        before = service.anonymize(lead)
        await record_audit(
            db,
            action="lead.anonymize",
            entity_type="lead",
            entity_id=lead.id,
            actor=ctx.user,
            before=before,
            after={"status": service.ANONYMIZED},
            **_audit_meta(request),
        )
    else:
        service.assert_transition(previous, payload.status)
        if payload.status != previous:
            lead.status = payload.status
            await record_audit(
                db,
                action="lead.status_update",
                entity_type="lead",
                entity_id=lead.id,
                actor=ctx.user,
                before={"status": previous},
                after={"status": payload.status},
                **_audit_meta(request),
            )

    if payload.note:
        db.add(
            LeadNote(
                lead_id=lead.id,
                author_id=ctx.user.id,
                note=payload.note,
                internal=True,
            )
        )
        await record_audit(
            db,
            action="lead.note_add",
            entity_type="lead",
            entity_id=lead.id,
            actor=ctx.user,
            after={"internal": True},
            **_audit_meta(request),
        )

    await db.commit()
    notes = await service.get_notes(db, lead.id)
    return service.lead_payload(lead, notes)


# -------------------------------------------------------------------- notes ---


@router.post("/{lead_id}/notes", status_code=201)
async def add_note(
    lead_id: uuid.UUID,
    payload: LeadNoteCreate,
    request: Request,
    ctx: Annotated[AuthContext, Depends(require("leads", "notes"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    """Ajoute une note interne (201)."""
    lead = await service.get_lead(db, lead_id)
    note = LeadNote(
        lead_id=lead.id,
        author_id=ctx.user.id,
        note=payload.note,
        internal=payload.internal,
    )
    db.add(note)
    await db.flush()
    await record_audit(
        db,
        action="lead.note_add",
        entity_type="lead",
        entity_id=lead.id,
        actor=ctx.user,
        after={"internal": payload.internal},
        **_audit_meta(request),
    )
    await db.commit()
    return service.note_payload(note, ctx.user.display_name)


__all__ = ["router"]
