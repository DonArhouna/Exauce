"""Mode `EXAUCE_REQUIRE_DB=1` : un test qui a besoin de la base échoue au lieu de sauter."""

from __future__ import annotations

import conftest
import pytest


def test_skip_or_fail_saute_sans_exigence(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("EXAUCE_REQUIRE_DB", raising=False)
    with pytest.raises(pytest.skip.Exception):
        conftest.skip_or_fail("PostgreSQL injoignable")


def test_skip_or_fail_echoue_si_base_exigee(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EXAUCE_REQUIRE_DB", "1")
    # pytest.fail.Exception porte le message de l'échec.
    with pytest.raises(pytest.fail.Exception) as caught:
        conftest.skip_or_fail("PostgreSQL injoignable")
    assert "PostgreSQL injoignable" in str(caught.value)
