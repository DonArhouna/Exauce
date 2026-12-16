"""Garde des commandes destructives de développement.

Toute commande de maintenance qui écrit ou efface des données (remise à zéro
du MFA, purge des demandes, vidage ou lecture de MailHog, invitations) doit
s'exécuter **uniquement** sur un environnement de développement :

- `EXAUCE_ENV` doit valoir explicitement `dev` ou `test` (fail closed : une
  variable absente ou une valeur inconnue refuse l'exécution) ;
- l'hôte de la base doit être local (`127.0.0.1`, `localhost`, `::1`) ou le
  service Compose `db` ;
- le nom de la base doit être l'un des noms attendus (`exauce`, `exauce_test`) :
  une base voisine du poste n'est jamais purgée ou modifiée par erreur ;
- pour une commande qui touche MailHog, son hôte doit être local ou le service
  Compose `mailhog`.

Le contrôle lit la variable d'environnement **et** les réglages effectifs :
une divergence entre les deux refuse aussi la commande.
"""

from __future__ import annotations

import os
from urllib.parse import urlsplit

from app.core.config import Settings, get_settings

DEV_ENVS = frozenset({"dev", "test"})
LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1", "db"})
LOCAL_MAIL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1", "mailhog"})
EXPECTED_DATABASE_NAMES = frozenset({"exauce", "exauce_test"})

EXIT_REFUSED = 2


class DevGuardError(RuntimeError):
    """Commande destructive refusée hors d'un environnement de développement."""


def _host(url: str) -> str:
    return (urlsplit(url).hostname or "").strip().lower()


def _database_name(url: str) -> str:
    return urlsplit(url).path.lstrip("/").split("/", 1)[0].strip().lower()


def ensure_dev_command(*, mail: bool = False, settings: Settings | None = None) -> None:
    """Lève `DevGuardError` si la commande ne peut pas s'exécuter sans risque."""
    env = os.environ.get("EXAUCE_ENV", "").strip().lower()
    if env not in DEV_ENVS:
        raise DevGuardError(f"EXAUCE_ENV={env or '(absente)'} : commande réservée à dev/test.")

    current = settings or get_settings()
    if current.env.strip().lower() not in DEV_ENVS:
        raise DevGuardError(f"réglages EXAUCE_ENV={current.env} : commande réservée à dev/test.")

    host = _host(current.database_url)
    if host not in LOCAL_HOSTS:
        raise DevGuardError(f"base distante ({host or 'hôte inconnu'}) : commande refusée.")

    name = _database_name(current.database_url)
    if name not in EXPECTED_DATABASE_NAMES:
        raise DevGuardError(
            f"nom de base inattendu ({name or 'absent'}) : commande refusée "
            f"(noms attendus : {', '.join(sorted(EXPECTED_DATABASE_NAMES))})."
        )

    if mail:
        mail_host = (current.mailhog_host or "").strip().lower()
        if mail_host not in LOCAL_MAIL_HOSTS:
            raise DevGuardError(
                f"MailHog distant ({mail_host or 'hôte inconnu'}) : commande refusée."
            )
