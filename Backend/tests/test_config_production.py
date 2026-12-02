"""Démarrage en production : aucun secret ou mot de passe de développement."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.core.config import (
    DEV_DATABASE_PASSWORD,
    DEV_INVITATION_SECRET_KEY,
    DEV_SECRET_KEY,
    Settings,
)

STRONG_SECRET = "prod-secret-0123456789-abcdefghijklmnop"
STRONG_INVITATION_SECRET = "prod-invitation-0123456789-abcdefghij"
STRONG_DATABASE_URL = "postgresql+asyncpg://exauce:mot-de-passe-solide@db:5432/exauce"


def production_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "env": "production",
        "secret_key": STRONG_SECRET,
        "invitation_secret_key": STRONG_INVITATION_SECRET,
        "database_url": STRONG_DATABASE_URL,
        "_env_file": None,
    }
    values.update(overrides)
    return Settings(**values)  # type: ignore[arg-type]


def test_production_accepts_real_secrets() -> None:
    settings = production_settings()
    assert settings.is_production


@pytest.mark.parametrize(
    ("field", "value", "expected"),
    [
        ("secret_key", DEV_SECRET_KEY, "EXAUCE_SECRET_KEY"),
        ("secret_key", "", "EXAUCE_SECRET_KEY"),
        (
            "invitation_secret_key",
            DEV_INVITATION_SECRET_KEY,
            "EXAUCE_INVITATION_SECRET_KEY",
        ),
        ("invitation_secret_key", "", "EXAUCE_INVITATION_SECRET_KEY"),
        (
            "database_url",
            "postgresql+asyncpg://exauce:@db:5432/exauce",
            "EXAUCE_DATABASE_URL",
        ),
        (
            "database_url",
            f"postgresql+asyncpg://exauce:{DEV_DATABASE_PASSWORD}@db:5432/exauce",
            "EXAUCE_DATABASE_URL",
        ),
        (
            "database_url",
            "postgresql+asyncpg://exauce:change-me@db:5432/exauce",
            "EXAUCE_DATABASE_URL",
        ),
    ],
)
def test_production_refuses_default_secret(field: str, value: str, expected: str) -> None:
    with pytest.raises(ValidationError) as error:
        production_settings(**{field: value})
    assert expected in str(error.value)


def test_development_keeps_permissive_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    # `env` explicite : la suite pose `EXAUCE_ENV=test` pour le moteur par
    # boucle ; ce test vérifie les valeurs par défaut du mode dev, donc il ne
    # dépend pas des variables d'environnement posées par l'appelant (la CI
    # définit `EXAUCE_SECRET_KEY` pour tout le job).
    monkeypatch.delenv("EXAUCE_SECRET_KEY", raising=False)
    settings = Settings(_env_file=None, env="dev")  # type: ignore[call-arg]
    assert settings.env == "dev"
    assert settings.secret_key == DEV_SECRET_KEY
