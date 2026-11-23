"""Accès PostgreSQL (SQLAlchemy 2.0 async) et base déclarative."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from typing import Any

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import get_settings
from app.models.base import Base  # noqa: F401  (Base ré-exportée pour les migrations)

logger = logging.getLogger(__name__)

_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def get_engine() -> AsyncEngine:
    global _engine
    if _engine is None:
        settings = get_settings()
        _engine = create_async_engine(
            settings.database_url,
            pool_pre_ping=True,
            pool_size=settings.database_pool_size,
            max_overflow=settings.database_max_overflow,
        )
    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(
            get_engine(),
            expire_on_commit=False,
            class_=AsyncSession,
        )
    return _session_factory


async def get_session() -> AsyncIterator[AsyncSession]:
    """Dépendance FastAPI : une session par requête, commit explicite côté service."""
    async with get_session_factory()() as session:
        yield session


async def dispose_engine() -> None:
    """Ferme le pool et **oublie** le moteur, même si la fermeture échoue.

    Le moteur est global et rattaché à la boucle qui l'a créé. Une application
    de test crée la sienne puis s'arrête : un moteur conservé après une
    fermeture en échec (boucle déjà close, socket ramassé par le GC) serait
    réutilisé par l'application suivante et lèverait des erreurs asyncpg
    « attached to a different loop ». On remet donc les globales à `None`
    **avant** de fermer, et un échec est journalisé sans interrompre l'arrêt.
    """
    global _engine, _session_factory
    engine = _engine
    _engine = None
    _session_factory = None
    if engine is None:
        return
    try:
        await engine.dispose()
    except Exception:  # noqa: BLE001 — l'arrêt ne doit jamais échouer
        logger.warning("fermeture du moteur impossible : état réinitialisé", exc_info=True)


def as_dict(obj: Any) -> dict[str, Any]:  # pragma: no cover - utilitaire
    return {c.name: getattr(obj, c.name) for c in obj.__table__.columns}
