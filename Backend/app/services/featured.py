"""Publication « à la une » — unicité portée par un réglage unique.

Le contrat impose **au plus une** publication `featured` à la fois. Plutôt
qu'une colonne dénormalisée (interdite sans migration pour cette tranche), la
désignation vit dans un `site_settings` unique : écrire ce réglage remplace
mécaniquement la une précédente, l'unicité est donc structurelle et non
seulement vérifiée avant écriture.

Le public lit la valeur avec `featured_publication_id` ; un identifiant
inconnu (publication supprimée) est ignoré, le client retombe sur la plus
récente.
"""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError
from app.models.content import Publication
from app.models.site import SiteSetting
from app.services import site_settings

GROUP = "content"
KEY = "featured_publication"


async def featured_publication_id(session: AsyncSession) -> uuid.UUID | None:
    """Identifiant de la publication à la une, ou `None` si aucune/invalide."""
    raw = await site_settings.read_setting(session, GROUP, KEY)
    if raw is None or raw == "":
        return None
    try:
        return uuid.UUID(str(raw))
    except (TypeError, ValueError):
        return None


async def set_featured(session: AsyncSession, publication_id: uuid.UUID | None) -> None:
    """Désigne l'unique publication à la une (`None` la retire).

    L'écriture ne fait que remplacer la valeur du réglage : aucune seconde
    publication ne peut rester marquée. Une publication inconnue est refusée.
    """
    if publication_id is not None:
        exists = (
            await session.execute(select(Publication.id).where(Publication.id == publication_id))
        ).scalar_one_or_none()
        if exists is None:
            raise ApiError(404, "CONTENT_NOT_FOUND", "Publication introuvable.")
    value = {"value": str(publication_id) if publication_id is not None else None}
    row = (
        await session.execute(
            select(SiteSetting).where(
                SiteSetting.group_key == GROUP,
                SiteSetting.setting_key == KEY,
            )
        )
    ).scalar_one_or_none()
    if row is None:
        session.add(SiteSetting(group_key=GROUP, setting_key=KEY, value=value))
    else:
        row.value = value
