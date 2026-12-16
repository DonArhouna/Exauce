"""Configuration de l'API, lue depuis l'environnement (page 11 §3)."""

from __future__ import annotations

from functools import lru_cache
from urllib.parse import unquote, urlsplit

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEV_SECRET_KEY = "dev-only-insecure-secret-change-me-0123456789"
DEV_INVITATION_SECRET_KEY = "dev-only-insecure-invitation-change-me-0123456789"
DEV_DATABASE_PASSWORD = "exauce"

#: Hôtes acceptés quand `EXAUCE_ENV=test` : base locale ou service Compose.
LOCAL_DATABASE_HOSTS = frozenset({"127.0.0.1", "localhost", "::1", "db"})


class Settings(BaseSettings):
    """Réglages effectifs, injectés par variables d'environnement `EXAUCE_*`."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="EXAUCE_",
        extra="ignore",
    )

    env: str = "dev"
    secret_key: str = DEV_SECRET_KEY
    #: Clé distincte pour les invitations et réinitialisations signées.
    invitation_secret_key: str = DEV_INVITATION_SECRET_KEY

    #: Port hôte 55432 par défaut (EXAUCE_DB_PORT dans compose.yaml) : 5432
    #: reste libre pour un autre projet PostgreSQL du poste.
    database_url: str = (
        f"postgresql+asyncpg://exauce:{DEV_DATABASE_PASSWORD}@localhost:55432/exauce"
    )
    database_pool_size: int = 10
    database_max_overflow: int = 20

    api_prefix: str = "/api/v1"

    public_base_url: str = "http://localhost:5173"
    api_public_base_url: str = "http://localhost:8000"
    #: Backoffice (5174) : liens d'invitation, de réinitialisation et d'alerte.
    admin_base_url: str = "http://localhost:5174"
    cookie_domain: str = ""
    cors_origins: str = "http://localhost:5173,http://localhost:5174"

    default_lang: str = "fr"

    rate_limit_public_per_min: int = 60
    rate_limit_contact_per_10min: int = 5
    rate_limit_forgot_per_10min: int = 5
    rate_limit_admin_per_min: int = 120

    session_idle_minutes: int = 60

    mailhog_host: str = "localhost"
    mailhog_port: int = 1025
    #: API HTTP de MailHog (lecture et purge en dev/test).
    mailhog_http_port: int = 8025
    #: Délai de connexion SMTP. En test, un MailHog absent coûtait 2 à 4 s par
    #: envoi (refus de connexion Windows) ; la suite le ramène à 0,2 s.
    mailhog_timeout_seconds: float = 5.0
    mail_from: str = "no-reply@exauceac.com"

    #: Dispatcher d'outbox (tranche 2) : désactivable en test/CI.
    outbox_dispatch_enabled: bool = True
    outbox_dispatch_interval_seconds: int = 30

    media_root: str = "./media"

    #: Chemin vers le contrat openapi.yaml ; vide = chemin par défaut (repo local).
    contract_path: str = ""

    @property
    def cors_origins_list(self) -> list[str]:
        """Origines CORS explicites — jamais de wildcard (page 09 §2)."""
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def is_production(self) -> bool:
        return self.env == "production"

    @field_validator("env")
    @classmethod
    def _known_env(cls, value: str) -> str:
        allowed = {"dev", "test", "staging", "production"}
        if value not in allowed:
            raise ValueError(f"EXAUCE_ENV doit valoir l'un de {sorted(allowed)}")
        return value

    @model_validator(mode="after")
    def _production_requires_real_secrets(self) -> Settings:
        """Refuse de démarrer en production avec un secret ou mot de passe de dev."""
        if self.env != "production":
            return self
        problems: list[str] = []
        if not self.secret_key or self.secret_key == DEV_SECRET_KEY:
            problems.append("EXAUCE_SECRET_KEY")
        if (
            not self.invitation_secret_key
            or self.invitation_secret_key == DEV_INVITATION_SECRET_KEY
        ):
            problems.append("EXAUCE_INVITATION_SECRET_KEY")
        password = unquote(urlsplit(self.database_url).password or "")
        if not password or password in {DEV_DATABASE_PASSWORD, "change-me"}:
            problems.append("EXAUCE_DATABASE_URL")
        if problems:
            raise ValueError(
                "Configuration de production refusée : secrets par défaut ou absents ("
                + ", ".join(problems)
                + ")."
            )
        return self

    @model_validator(mode="after")
    def _test_requires_local_database(self) -> Settings:
        """`EXAUCE_ENV=test` n'ouvre le moteur par boucle que sur une base locale.

        La suite crée un moteur (et son pool) par boucle et écrit dans la base
        de développement : l'autoriser sur un hôte distant reviendrait à laver
        une base partagée avec des moteurs jetables. Seuls `127.0.0.1`,
        `localhost`, `::1` et le service `db` du Compose sont acceptés.
        """
        if self.env != "test":
            return self
        host = (urlsplit(self.database_url).hostname or "").lower()
        if host not in LOCAL_DATABASE_HOSTS:
            raise ValueError(
                "EXAUCE_ENV=test exige une base locale (127.0.0.1, localhost, ::1 "
                f"ou db) ; hôte reçu : {host or 'absent'}."
            )
        return self


@lru_cache
def get_settings() -> Settings:
    """Instance unique de la configuration (cacheée par processus)."""
    return Settings()
