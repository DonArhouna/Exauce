"""Purge des demandes de démonstration (`leads`) — dev uniquement.

Les demandes du formulaire public ne font pas partie du seed : les essais
(contact réel, tests de bout en bout) en laissent derrière eux. Cette commande
les efface toutes, avec leurs notes (cascade), sans toucher au journal
d'audit (append-only) ni au contenu éditorial.

Usage :
    python -m app.cli.reset_demo_leads          # compte seulement (dry-run)
    python -m app.cli.reset_demo_leads --yes    # supprime

Refus en production : aucune donnée client réelle ne doit être purgée.
"""

from __future__ import annotations

import argparse
import asyncio
import sys

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session_factory
from app.core.dev_guard import EXIT_REFUSED, DevGuardError, ensure_dev_command
from app.models.leads import Lead, LeadNote


async def _count(session: AsyncSession) -> tuple[int, int]:
    leads = (await session.execute(select(func.count()).select_from(Lead))).scalar_one()
    notes = (await session.execute(select(func.count()).select_from(LeadNote))).scalar_one()
    return int(leads), int(notes)


async def _purge(session: AsyncSession) -> tuple[int, int]:
    """Supprime notes puis demandes ; retourne (demandes, notes) effacées."""
    leads, notes = await _count(session)
    await session.execute(delete(LeadNote))
    await session.execute(delete(Lead))
    await session.commit()
    return leads, notes


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.cli.reset_demo_leads",
        description="Purge les demandes de test de la base de développement.",
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="supprime réellement (sans ce drapeau, affiche seulement le compte)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        ensure_dev_command()
    except DevGuardError as exc:
        print(f"refusé : {exc}", file=sys.stderr)
        return EXIT_REFUSED

    async def _run() -> int:
        factory = get_session_factory()
        async with factory() as session:
            leads, notes = await _count(session)
            if not args.yes:
                print(f"demandes={leads} notes={notes} (dry-run, ajoutez --yes)")
                return 0
            removed_leads, removed_notes = await _purge(session)
        print(f"demandes supprimées={removed_leads} notes supprimées={removed_notes}")
        return 0

    return asyncio.run(_run())


if __name__ == "__main__":
    raise SystemExit(main())
