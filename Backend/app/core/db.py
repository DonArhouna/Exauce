"""Accès PostgreSQL (SQLAlchemy 2.0 async) et base déclarative."""

from __future__ import annotations

import asyncio
import logging
import sys
from collections.abc import AsyncIterator
from typing import Any
from weakref import WeakKeyDictionary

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

#: En test, chaque `TestClient` vit dans sa propre boucle : un moteur (et son
#: pool) est donc associé à la boucle qui l'a créé. Réutiliser une connexion
#: d'une boucle close lève « attached to a different loop ».
_test_engines: WeakKeyDictionary[asyncio.AbstractEventLoop, AsyncEngine] = WeakKeyDictionary()
_test_factories: WeakKeyDictionary[asyncio.AbstractEventLoop, async_sessionmaker[AsyncSession]] = (
    WeakKeyDictionary()
)


def _test_scoped_engines() -> bool:
    """Vrai **uniquement** sous pytest avec `EXAUCE_ENV=test`.

    Le moteur par boucle existe pour les `TestClient` de la suite : il ne doit
    jamais s'activer dans un processus de production qui importerait pytest
    (outil de diagnostic, par exemple). La production garde donc son pool
    global, quel que soit le contenu de `sys.modules`.
    """
    return "pytest" in sys.modules and get_settings().env == "test"


def _create_engine() -> AsyncEngine:
    settings = get_settings()
    return create_async_engine(
        settings.database_url,
        pool_pre_ping=True,
        pool_size=settings.database_pool_size,
        max_overflow=settings.database_max_overflow,
    )


def get_engine() -> AsyncEngine:
    global _engine
    if _test_scoped_engines():
        loop = asyncio.get_running_loop()
        engine = _test_engines.get(loop)
        if engine is None:
            engine = _create_engine()
            _test_engines[loop] = engine
        return engine
    if _engine is None:
        _engine = _create_engine()
    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    global _session_factory
    if _test_scoped_engines():
        loop = asyncio.get_running_loop()
        factory = _test_factories.get(loop)
        if factory is None:
            factory = async_sessionmaker(
                get_engine(),
                expire_on_commit=False,
                class_=AsyncSession,
            )
            _test_factories[loop] = factory
        return factory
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

    Le moteur est rattaché à la boucle qui l'a créé. En test, chaque
    application a son moteur par boucle : on retire celui de la boucle
    courante. Un échec est journalisé sans interrompre l'arrêt.
    """
    global _engine, _session_factory
    engines: list[AsyncEngine] = []
    if _test_scoped_engines():
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:  # boucle déjà close
            loop = None
        if loop is not None:
            _test_factories.pop(loop, None)
            loop_engine = _test_engines.pop(loop, None)
            if loop_engine is not None:
                engines.append(loop_engine)
    if _engine is not None:
        engines.append(_engine)
        _engine = None
        _session_factory = None
    for engine in engines:
        try:
            await engine.dispose()
        except Exception:  # noqa: BLE001 — l'arrêt ne doit jamais échouer
            logger.warning("fermeture du moteur impossible : état réinitialisé", exc_info=True)


def as_dict(obj: Any) -> dict[str, Any]:  # pragma: no cover - utilitaire
    return {c.name: getattr(obj, c.name) for c in obj.__table__.columns}
