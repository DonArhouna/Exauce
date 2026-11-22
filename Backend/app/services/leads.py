"""Leads — lecture, statut, notes, export CSV et alertes (tranche 2).

Aucune colonne n'est ajoutée : le formulaire public ne collecte ni société ni
secteur, donc l'export ne les expose pas (minimisation, §15 mock-divergences).
"""

from __future__ import annotations

import csv
import io
import logging
import uuid
from datetime import UTC
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError
from app.models.auth import Permission, Role, RolePermission, User, UserRole
from app.models.leads import Lead, LeadNote, Notification
from app.services.site_settings import read_setting

logger = logging.getLogger(__name__)

MAX_LIMIT = 100
ANONYMIZED = "anonymized"
STATUSES = frozenset({"new", "in_progress", "waiting", "done", "rejected", ANONYMIZED})

#: Transitions autorisées ; `anonymized` est terminal et irréversible.
TRANSITIONS: dict[str, frozenset[str]] = {
    "new": frozenset({"in_progress", "rejected", ANONYMIZED}),
    "in_progress": frozenset({"waiting", "done", "rejected", ANONYMIZED}),
    "waiting": frozenset({"in_progress", "done", "rejected", ANONYMIZED}),
    "done": frozenset({"in_progress", ANONYMIZED}),
    "rejected": frozenset({"in_progress", ANONYMIZED}),
    ANONYMIZED: frozenset(),
}

#: Export par défaut : ni message libre, ni société/secteur (non collectés).
EXPORT_HEADER = (
    "Référence",
    "Créée le",
    "Statut",
    "Nom",
    "E-mail",
    "Téléphone",
    "Sujet",
    "Langue",
)

NOTIFICATION_TITLE = "Nouvelle demande de contact"


# ------------------------------------------------------------------ payloads ---


def lead_payload(lead: Lead, notes: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Corps `LeadDetail` du contrat (identifiants en chaînes)."""
    return {
        "id": str(lead.id),
        "name": lead.name,
        "email": lead.email,
        "phone": lead.phone,
        "subject": lead.subject,
        "message": lead.message,
        "lang": lead.lang,
        "status": lead.status,
        "assigned_to": str(lead.assigned_to) if lead.assigned_to else None,
        "created_at": lead.created_at,
        "notes": notes or [],
    }


def note_payload(note: LeadNote, author_name: str | None) -> dict[str, Any]:
    return {
        "id": str(note.id),
        "author_name": author_name,
        "note": note.note,
        "created_at": note.created_at,
    }


# ------------------------------------------------------------------ lecture ---


async def list_leads(
    session: AsyncSession,
    *,
    status: str | None = None,
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[Lead], int]:
    """Page de leads (tous statuts) et total correspondant au filtre."""
    if status is not None and status not in STATUSES:
        raise ApiError(422, "VALIDATION_ERROR", f"Statut inconnu : {status}.")
    if not 1 <= limit <= MAX_LIMIT:
        raise ApiError(422, "VALIDATION_ERROR", f"limit doit être compris entre 1 et {MAX_LIMIT}.")
    if offset < 0:
        raise ApiError(422, "VALIDATION_ERROR", "offset doit être positif ou nul.")

    filters = [Lead.status == status] if status else []
    total = (
        await session.execute(select(func.count()).select_from(Lead).where(*filters))
    ).scalar_one()
    rows = (
        await session.execute(
            select(Lead)
            .where(*filters)
            .order_by(Lead.created_at.desc(), Lead.id.desc())
            .limit(limit)
            .offset(offset)
        )
    ).scalars()
    return list(rows), total


async def get_lead(session: AsyncSession, lead_id: uuid.UUID) -> Lead:
    lead = (await session.execute(select(Lead).where(Lead.id == lead_id))).scalar_one_or_none()
    if lead is None:
        raise ApiError(404, "CONTENT_NOT_FOUND", "Demande introuvable.")
    return lead


async def get_notes(session: AsyncSession, lead_id: uuid.UUID) -> list[dict[str, Any]]:
    rows = (
        await session.execute(
            select(LeadNote, User.display_name)
            .join(User, User.id == LeadNote.author_id)
            .where(LeadNote.lead_id == lead_id)
            .order_by(LeadNote.created_at, LeadNote.id)
        )
    ).all()
    return [note_payload(note, author_name) for note, author_name in rows]


async def notes_for(
    session: AsyncSession, lead_ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[dict[str, Any]]]:
    """Notes de plusieurs leads en une requête (liste paginée)."""
    grouped: dict[uuid.UUID, list[dict[str, Any]]] = {lead_id: [] for lead_id in lead_ids}
    if not lead_ids:
        return grouped
    rows = (
        await session.execute(
            select(LeadNote, User.display_name)
            .join(User, User.id == LeadNote.author_id)
            .where(LeadNote.lead_id.in_(lead_ids))
            .order_by(LeadNote.created_at, LeadNote.id)
        )
    ).all()
    for note, author_name in rows:
        grouped[note.lead_id].append(note_payload(note, author_name))
    return grouped


# ------------------------------------------------------------------- statut ---


def assert_transition(current: str, target: str) -> None:
    """`409 INVALID_TRANSITION` si le couple n'est pas autorisé."""
    if target == current:
        return
    if target not in TRANSITIONS.get(current, frozenset()):
        raise ApiError(
            409,
            "INVALID_TRANSITION",
            f"Transition « {current} » → « {target} » interdite.",
        )


def anonymize(lead: Lead) -> dict[str, Any]:
    """Efface les données personnelles d'un lead (irréversible)."""
    before = {"name": lead.name, "email": lead.email, "phone": lead.phone}
    lead.name = "Anonymisé"
    lead.email = f"anonyme+{lead.id}@invalid"
    lead.phone = None
    lead.subject = "Demande anonymisée"
    lead.message = "[anonymisé]"
    lead.status = ANONYMIZED
    return before


# ------------------------------------------------------------------ export ---


def csv_cell(value: Any) -> str:
    """Cellule neutre pour Excel/LibreOffice (formules neutralisées)."""
    if value is None:
        return ""
    text = str(value)
    if text.lstrip()[:1] in {"=", "+", "-", "@"}:
        return "'" + text
    return text


def build_csv(rows: list[Lead], *, include_message: bool) -> str:
    """CSV RFC 4180, UTF-8 avec BOM, CRLF, toutes les cellules entre guillemets."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, quoting=csv.QUOTE_ALL, lineterminator="\r\n")
    header = list(EXPORT_HEADER) + (["Message"] if include_message else [])
    writer.writerow(header)
    for lead in rows:
        values: list[Any] = [
            str(lead.id),
            lead.created_at.astimezone(UTC).isoformat(),
            lead.status,
            lead.name,
            lead.email,
            lead.phone,
            lead.subject,
            lead.lang,
        ]
        if include_message:
            values.append(lead.message)
        writer.writerow([csv_cell(value) for value in values])
    return "\ufeff" + buffer.getvalue()


async def export_leads(
    session: AsyncSession, *, include_message: bool
) -> tuple[list[Lead], int]:
    """Leads exportables (anonymisés exclus) + nombre d'anonymisés écartés."""
    rows = list(
        (
            await session.execute(
                select(Lead)
                .where(Lead.status != ANONYMIZED)
                .order_by(Lead.created_at, Lead.id)
            )
        ).scalars()
    )
    excluded = (
        await session.execute(
            select(func.count()).select_from(Lead).where(Lead.status == ANONYMIZED)
        )
    ).scalar_one()
    return rows, excluded


# ------------------------------------------------------------- notifications ---


async def _users_with_permission(
    session: AsyncSession, module: str, action: str
) -> list[User]:
    rows = (
        await session.execute(
            select(User)
            .join(UserRole, UserRole.user_id == User.id)
            .join(RolePermission, RolePermission.role_id == UserRole.role_id)
            .join(Permission, Permission.id == RolePermission.permission_id)
            .where(
                Permission.module == module,
                Permission.action == action,
                User.is_active.is_(True),
            )
            .distinct()
            .order_by(User.email)
        )
    ).scalars()
    return list(rows)


async def _users_with_role(session: AsyncSession, code: str) -> list[User]:
    rows = (
        await session.execute(
            select(User)
            .join(UserRole, UserRole.user_id == User.id)
            .join(Role, Role.id == UserRole.role_id)
            .where(Role.code == code, User.is_active.is_(True))
            .order_by(User.email)
        )
    ).scalars()
    return list(rows)


async def notify_lead_new(session: AsyncSession, lead: Lead) -> int:
    """Une notification in-app par compte actif portant `leads:view`."""
    recipients = await _users_with_permission(session, "leads", "view")
    for user in recipients:
        session.add(
            Notification(
                user_id=user.id,
                kind="lead_new",
                payload={"title": NOTIFICATION_TITLE, "lead_id": str(lead.id)},
            )
        )
    return len(recipients)


async def alert_recipients(session: AsyncSession) -> list[str]:
    """Destinataires de l'e-mail d'alerte (aucune donnée personnelle dans le mail).

    - liste configurée (`contact.lead_alert_recipients`) : seuls les comptes
      actifs ayant `leads:view` sont retenus ; les autres sont ignorés avec un
      journal (ils restent affichés dans les Paramètres) ;
    - liste configurée sans aucun destinataire valide → `admin` actifs ;
    - liste vide → `crm` actifs, sinon `admin` actifs.
    """
    configured = await read_setting(session, "contact", "lead_alert_recipients", [])
    emails = configured if isinstance(configured, list) else []

    if emails:
        eligible = {user.email for user in await _users_with_permission(session, "leads", "view")}
        valid: list[str] = []
        for email in emails:
            normalized = str(email).strip().lower()
            if normalized in eligible:
                valid.append(normalized)
            else:
                logger.warning(
                    "destinataire d'alerte ignoré (compte inactif ou sans leads:view)",
                    extra={"email": normalized},
                )
        if valid:
            return sorted(set(valid))
        return [user.email for user in await _users_with_role(session, "admin")]

    crm = await _users_with_role(session, "crm")
    if crm:
        return [user.email for user in crm]
    return [user.email for user in await _users_with_role(session, "admin")]


__all__ = [
    "ANONYMIZED",
    "EXPORT_HEADER",
    "MAX_LIMIT",
    "NOTIFICATION_TITLE",
    "STATUSES",
    "TRANSITIONS",
    "alert_recipients",
    "anonymize",
    "assert_transition",
    "build_csv",
    "csv_cell",
    "export_leads",
    "get_lead",
    "get_notes",
    "lead_payload",
    "list_leads",
    "note_payload",
    "notes_for",
    "notify_lead_new",
]
