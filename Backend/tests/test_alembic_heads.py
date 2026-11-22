"""Garde de migration : une seule tête Alembic (décision tranche 2).

Deux têtes ouvertes rendraient `alembic upgrade head` ambigu. La future
migration média (0002) devra se rebaser sur la révision courante, jamais
créer une branche parallèle.
"""

from __future__ import annotations

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory

BACKEND_ROOT = Path(__file__).resolve().parents[1]


def test_single_alembic_head() -> None:
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    heads = ScriptDirectory.from_config(config).get_heads()
    assert len(heads) == 1, f"têtes Alembic multiples : {heads}"
