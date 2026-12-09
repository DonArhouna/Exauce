"""Garde des commandes destructives : refus hors dev/test ou base distante."""

from __future__ import annotations

import pytest

from app.cli import dev_clear_mail, dev_mail_token, dev_reset_mfa, invite
from app.core.config import Settings
from app.core.dev_guard import DevGuardError, ensure_dev_command


def _settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "env": "test",
        "database_url": "postgresql+asyncpg://exauce:exauce@localhost:5432/exauce",
        "mailhog_host": "localhost",
    }
    values.update(overrides)
    return Settings(**values)  # type: ignore[arg-type]


def test_refuse_sans_variable_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("EXAUCE_ENV", raising=False)
    with pytest.raises(DevGuardError, match="EXAUCE_ENV"):
        ensure_dev_command(settings=_settings())


def test_refuse_en_production(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EXAUCE_ENV", "production")
    with pytest.raises(DevGuardError, match="production"):
        ensure_dev_command(settings=_settings())


def test_refuse_si_les_reglages_divergent(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EXAUCE_ENV", "test")
    production = Settings(
        env="production",
        secret_key="prod-only-secret-0123456789abcdef",
        invitation_secret_key="prod-only-invitation-0123456789abcdef",
        database_url="postgresql+asyncpg://exauce:Prod-Password-14!@localhost:5432/exauce",
    )
    with pytest.raises(DevGuardError, match="production"):
        ensure_dev_command(settings=production)


def test_refuse_base_distante(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EXAUCE_ENV", "dev")
    settings = _settings(
        env="dev",
        database_url="postgresql+asyncpg://exauce:secret@db.exemple.com:5432/exauce",
    )
    with pytest.raises(DevGuardError, match="base distante"):
        ensure_dev_command(settings=settings)


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "::1", "db"])
def test_accepte_base_locale_ou_service_compose(monkeypatch: pytest.MonkeyPatch, host: str) -> None:
    monkeypatch.setenv("EXAUCE_ENV", "test")
    authority = f"[{host}]" if ":" in host else host
    url = f"postgresql+asyncpg://exauce:exauce@{authority}:5432/exauce"
    ensure_dev_command(settings=_settings(database_url=url))


def test_refuse_mailhog_distant(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EXAUCE_ENV", "dev")
    settings = _settings(env="dev", mailhog_host="smtp.exemple.com")
    with pytest.raises(DevGuardError, match="MailHog distant"):
        ensure_dev_command(mail=True, settings=settings)


def test_accepte_mailhog_du_service_compose(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EXAUCE_ENV", "dev")
    ensure_dev_command(mail=True, settings=_settings(env="dev", mailhog_host="mailhog"))


def test_cli_reset_mfa_refuse_en_production(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("EXAUCE_ENV", "production")
    assert dev_reset_mfa.main(["fondateur@exauceac.com"]) == 2
    assert "refusé" in capsys.readouterr().err


def test_cli_clear_mail_refuse_en_production(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("EXAUCE_ENV", "production")
    assert dev_clear_mail.main([]) == 2
    assert "refusé" in capsys.readouterr().err


def test_cli_invite_refuse_en_production(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("EXAUCE_ENV", "production")
    assert invite.main(["fondateur@exauceac.com"]) == 2
    assert "refusé" in capsys.readouterr().err


def test_cli_mail_token_refuse_en_production(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("EXAUCE_ENV", "production")
    assert dev_mail_token.main(["fondateur@exauceac.com"]) == 2
    assert "refusé" in capsys.readouterr().err


def test_mail_token_extrait_le_jeton_quoted_printable() -> None:
    body = (
        "Bonjour,\n\nJeton d'activation : abc=2Edef=2E123\n\n"
        "Lien : http://localhost:5174/activation\r\n"
    )
    message = {
        "To": [{"Mailbox": "fondateur", "Domain": "exauceac.com"}],
        "Content": {"Body": body},
    }
    assert dev_mail_token._token_for([message], "FONDATEUR@exauceac.com") == "abc.def.123"
    assert dev_mail_token._token_for([message], "autre@exauceac.com") is None
