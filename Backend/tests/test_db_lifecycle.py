"""Cycle de vie du moteur async et des ressources de test.

Ces tests ne touchent pas PostgreSQL : ils verrouillent les garanties qui
empêchent un moteur asyncpg de survivre à sa boucle événementielle (source des
erreurs `send`/socket non rattachées observées avec `password-forgot`).
"""

from __future__ import annotations

import logging
from typing import Any

import conftest
import pytest

from app.core import db


class _BrokenEngine:
    """Moteur dont la fermeture échoue (boucle déjà close)."""

    async def dispose(self) -> None:
        raise RuntimeError("boucle fermée")


async def test_dispose_engine_oublie_le_moteur_meme_si_la_fermeture_echoue(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Un moteur non fermable n'est jamais réutilisé par l'application suivante.

    Hermétique : la branche « moteur par boucle » est forcée à `False` (aucun
    moteur réel de la boucle courante n'entre dans la fermeture) et les deux
    globals sont posés par `monkeypatch`, qui les restaure à la sortie quoi
    qu'il arrive. Le test ne dépend donc ni de l'ordre des tests ni d'un
    moteur laissé par une autre fixture.
    """
    monkeypatch.setattr(db, "_test_scoped_engines", lambda: False)
    monkeypatch.setattr(db, "_engine", _BrokenEngine())
    monkeypatch.setattr(db, "_session_factory", object())

    with caplog.at_level(logging.WARNING, logger="app.core.db"):
        await db.dispose_engine()

    assert db._engine is None
    assert db._session_factory is None
    assert "fermeture du moteur impossible" in caplog.text


class _Recorder:
    """Ressource dont on enregistre la fermeture."""

    def __init__(self, calls: list[str], event: str) -> None:
        self._calls = calls
        self._event = event

    async def close(self) -> None:
        self._calls.append(self._event)


class _RecorderEngine:
    def __init__(self, calls: list[str]) -> None:
        self._calls = calls

    async def dispose(self) -> None:
        self._calls.append("engine.dispose")


class _RecorderSession:
    def __init__(self, calls: list[str]) -> None:
        self._calls = calls

    async def rollback(self) -> None:
        self._calls.append("rollback")

    async def commit(self) -> None:
        self._calls.append("commit")

    async def close(self) -> None:
        self._calls.append("session.close")


async def test_fermeture_libere_tout_meme_si_la_purge_echoue(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Session, connexion et moteur sont rendus même quand la purge lève."""
    calls: list[str] = []

    async def _failing_purge(session: Any) -> None:
        calls.append("purge")
        raise RuntimeError("purge impossible")

    monkeypatch.setattr(conftest, "_purge_test_accounts", _failing_purge)

    with pytest.raises(RuntimeError, match="purge impossible"):
        await conftest._close_auth_env(  # noqa: SLF001 — helper testé directement
            _RecorderEngine(calls),
            _Recorder(calls, "connection.close"),
            _RecorderSession(calls),
        )

    assert calls == [
        "rollback",
        "purge",
        "session.close",
        "connection.close",
        "engine.dispose",
    ]
