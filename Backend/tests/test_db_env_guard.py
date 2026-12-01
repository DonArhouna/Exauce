"""Garde d'environnement du moteur et paramètres Argon2 de production.

La branche « moteur par boucle » de `app.core.db` n'existe que pour la suite.
Ces tests verrouillent les deux côtés :

- sous `EXAUCE_ENV=test` + pytest, chaque boucle a son moteur ;
- sous `EXAUCE_ENV=production`, même avec pytest importé, le moteur global
  (et son pool) reste unique ;
- les paramètres Argon2 applicatifs restent ceux de production, le hachage
  allégé de `conftest` n'étant utilisé que par les fixtures.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import conftest
import pytest
from pydantic import ValidationError

from app.core import db, security
from app.core.config import Settings


class _FakeEngine:
    """Moteur factice : aucun pool, aucune connexion."""

    def __init__(self) -> None:
        self.disposed = False

    async def dispose(self) -> None:
        self.disposed = True


def _patch_settings(monkeypatch: pytest.MonkeyPatch, env: str) -> None:
    monkeypatch.setattr(db, "get_settings", lambda: SimpleNamespace(env=env))


async def test_production_garde_un_moteur_global_meme_sous_pytest(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    created: list[_FakeEngine] = []

    def _create() -> Any:
        engine = _FakeEngine()
        created.append(engine)
        return engine

    _patch_settings(monkeypatch, "production")
    monkeypatch.setattr(db, "_create_engine", _create)
    monkeypatch.setattr(db, "_engine", None)
    monkeypatch.setattr(db, "_session_factory", None)
    monkeypatch.setattr(db, "_test_engines", {})
    monkeypatch.setattr(db, "_test_factories", {})

    first = db.get_engine()
    second = db.get_engine()

    assert first is second
    assert len(created) == 1
    assert db._engine is first
    assert db._test_engines == {}

    factory_first = db.get_session_factory()
    factory_second = db.get_session_factory()
    assert factory_first is factory_second
    assert db._test_factories == {}

    await db.dispose_engine()
    assert first.disposed is True
    assert db._engine is None


async def test_environnement_test_isole_le_moteur_par_boucle(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    created: list[_FakeEngine] = []

    def _create() -> Any:
        engine = _FakeEngine()
        created.append(engine)
        return engine

    _patch_settings(monkeypatch, "test")
    monkeypatch.setattr(db, "_create_engine", _create)
    monkeypatch.setattr(db, "_engine", None)
    monkeypatch.setattr(db, "_test_engines", {})
    monkeypatch.setattr(db, "_test_factories", {})

    first = db.get_engine()
    second = db.get_engine()

    assert first is second
    assert len(created) == 1
    assert db._engine is None
    assert list(db._test_engines.values()) == [first]

    await db.dispose_engine()
    assert first.disposed is True


async def test_environnement_dev_n_active_pas_le_moteur_par_boucle(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Hors `test`, même sous pytest, on garde le pool global."""
    _patch_settings(monkeypatch, "dev")
    engine = _FakeEngine()
    monkeypatch.setattr(db, "_create_engine", lambda: engine)
    monkeypatch.setattr(db, "_engine", None)
    monkeypatch.setattr(db, "_test_engines", {})

    assert db.get_engine() is engine
    assert db._engine is engine
    assert db._test_engines == {}


def test_parametres_argon2_de_production_inchanges() -> None:
    """Le hachage applicatif garde les réglages OWASP (Argon2id)."""
    hasher = security._session_hasher
    assert hasher.time_cost == 3
    assert hasher.memory_cost == 65536
    assert hasher.parallelism == 4
    assert hasher.hash_len == 32
    assert hasher.salt_len == 16
    assert hasher.type.name == "ID"


def test_hachage_de_test_reste_reserve_aux_fixtures() -> None:
    """Le hachage allégé ne fuit pas dans le chemin applicatif."""
    assert conftest._TEST_HASHER.time_cost == 1
    assert conftest._TEST_HASHER.memory_cost == 1024
    assert conftest._TEST_HASHER.parallelism == 1
    assert conftest._TEST_HASHER is not security._session_hasher

    digest = security.hash_password("Password-de-test-14!")
    assert "$argon2id$v=19$m=65536,t=3,p=4$" in digest
    assert security.verify_password(digest, "Password-de-test-14!")
    assert not security.verify_password(conftest.auth_password_hash(), "")


# ------------------------------------------------- base locale des tests ----


@pytest.mark.parametrize(
    "host",
    [
        "127.0.0.1",
        "localhost",
        "[::1]",
        "db",
    ],
)
def test_environnement_test_accepte_une_base_locale(host: str) -> None:
    """`EXAUCE_ENV=test` accepte la boucle locale et le service Compose."""
    settings = Settings(
        env="test", database_url=f"postgresql+asyncpg://exauce:exauce@{host}:5432/exauce"
    )
    assert settings.env == "test"
    assert db._test_scoped_engines() is True  # noqa: SLF001 — garde testée directement


@pytest.mark.parametrize("host", ["10.0.4.12", "db.exemple.com", "postgres.internal"])
def test_environnement_test_refuse_une_base_distante(host: str) -> None:
    """Refus de la branche test sur une base non locale (moteurs jetables)."""
    with pytest.raises(ValidationError, match="EXAUCE_ENV=test exige une base locale"):
        Settings(
            env="test",
            database_url=f"postgresql+asyncpg://exauce:exauce@{host}:5432/exauce",
        )


def test_base_distante_acceptee_hors_environnement_test() -> None:
    """La garde ne concerne que `test` : dev et production gardent leur URL."""
    settings = Settings(
        env="dev", database_url="postgresql+asyncpg://exauce:exauce@db.exemple.com:5432/exauce"
    )
    assert settings.env == "dev"
