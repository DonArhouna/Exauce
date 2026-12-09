"""Remise à zéro du second facteur d'un compte (dev/test uniquement).

Utilisée par le parcours Playwright complet pour rejouer l'enrôlement MFA du
fondateur sans passer par `psql`. La commande est soumise à
`app.core.dev_guard` : refus si `EXAUCE_ENV` n'est pas `dev`/`test` ou si la
base n'est pas locale.

Usage :
    python -m app.cli.dev_reset_mfa fondateur@exauceac.com
"""

from __future__ import annotations

import argparse
import asyncio
import sys

from sqlalchemy import select

from app.core.db import get_session_factory
from app.core.dev_guard import EXIT_REFUSED, DevGuardError, ensure_dev_command
from app.models.auth import User

EXIT_NOT_FOUND = 1


async def _reset(email: str) -> int:
    async with get_session_factory()() as session:
        user = (
            await session.execute(select(User).where(User.email == email.lower()))
        ).scalar_one_or_none()
        if user is None:
            print(f"compte introuvable : {email}", file=sys.stderr)
            return EXIT_NOT_FOUND
        user.mfa_secret = None
        user.mfa_active = False
        await session.commit()
    print(f"MFA réinitialisé pour {email} (enrôlement au prochain login)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.cli.dev_reset_mfa",
        description="Réinitialise le secret et l'activation MFA d'un compte de dev.",
    )
    parser.add_argument("email", help="e-mail du compte cible")
    args = parser.parse_args(argv)

    try:
        ensure_dev_command()
    except DevGuardError as exc:
        print(f"refusé : {exc}", file=sys.stderr)
        return EXIT_REFUSED
    return asyncio.run(_reset(args.email))


if __name__ == "__main__":
    raise SystemExit(main())
