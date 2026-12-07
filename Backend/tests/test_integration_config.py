"""Intégration des trois applications : cookies et CORS (doc 09 §2, ADR-009).

Deux configurations sont testées sans base :

- développement : `EXAUCE_COOKIE_DOMAIN` vide → cookie host-only sur localhost,
  sans attribut `Secure`, pour que `npm run dev` fonctionne en HTTP ;
- production : `EXAUCE_COOKIE_DOMAIN=.exauceac.com` → session partagée entre
  les sous-domaines, `Secure` posé par le serveur.

Le refus `403` sans jeton CSRF est couvert par `tests/test_csrf.py` ; ici on
vérifie qu'une origine étrangère ne reçoit aucun en-tête CORS (pas de joker).
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request
from starlette.responses import Response

from app.api import admin_auth
from app.core.config import Settings

COOKIE_DOMAIN = ".exauceac.com"


def _request() -> Request:
    return Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/api/v1/admin/auth/login",
            "headers": [(b"user-agent", b"pytest")],
            "client": ("127.0.0.1", 51234),
            "server": ("testserver", 80),
            "scheme": "https",
            "query_string": b"",
        }
    )


def _cookies(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """En-têtes `Set-Cookie` produits par une ouverture de session."""
    monkeypatch.setattr(admin_auth, "get_settings", lambda: settings)
    response = Response()
    request = _request()
    admin_auth._issue_session(response, request, user=object())  # type: ignore[arg-type]
    return response.headers.getlist("set-cookie")


def _cookie(cookies: list[str], name: str) -> str:
    return next(cookie for cookie in cookies if cookie.startswith(f"{name}="))


def test_dev_session_cookie_is_host_only(monkeypatch: pytest.MonkeyPatch) -> None:
    cookies = _cookies(Settings(env="dev", cookie_domain=""), monkeypatch)

    session = _cookie(cookies, "session_id")
    assert "HttpOnly" in session
    assert "SameSite=lax" in session
    assert "Domain=" not in session  # host-only : localhost en développement
    assert "Secure" not in session  # pas de HTTPS local


def test_production_session_cookie_is_shared_and_secure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings(
        env="production",
        secret_key="prod-test-secret-key-0123456789abcdef",
        invitation_secret_key="prod-test-invitation-key-0123456789abcdef",
        database_url="postgresql+asyncpg://exauce:not-the-dev-password@db:5432/exauce",
        cookie_domain=COOKIE_DOMAIN,
    )
    cookies = _cookies(settings, monkeypatch)

    session = _cookie(cookies, "session_id")
    csrf = _cookie(cookies, "csrf_token")
    assert f"Domain={COOKIE_DOMAIN}" in session
    assert "Secure" in session
    assert "HttpOnly" in session
    # Le jeton CSRF reste lisible par le JS (double-envoi) et partagé lui aussi.
    assert "HttpOnly" not in csrf
    assert f"Domain={COOKIE_DOMAIN}" in csrf
    assert "Secure" in csrf


def _client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    settings = Settings(env="dev")
    monkeypatch.setattr(admin_auth, "get_settings", lambda: settings)
    from app.main import create_app

    return TestClient(create_app(settings))


def test_allowed_origin_is_echoed_with_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    with _client(monkeypatch) as client:
        response = client.get("/api/v1/health", headers={"Origin": "http://localhost:5174"})
    assert response.headers["access-control-allow-origin"] == "http://localhost:5174"
    assert response.headers["access-control-allow-credentials"] == "true"


def test_foreign_origin_gets_no_cors_headers(monkeypatch: pytest.MonkeyPatch) -> None:
    with _client(monkeypatch) as client:
        response = client.get("/api/v1/health", headers={"Origin": "https://exemple.test"})
    assert "access-control-allow-origin" not in response.headers


def test_preflight_does_not_allow_wildcard(monkeypatch: pytest.MonkeyPatch) -> None:
    with _client(monkeypatch) as client:
        response = client.options(
            "/api/v1/admin/auth/login",
            headers={
                "Origin": "http://localhost:5174",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type,x-csrf-token",
            },
        )
    headers: Any = response.headers
    assert headers["access-control-allow-origin"] == "http://localhost:5174"
    assert headers["access-control-allow-credentials"] == "true"
    assert headers["access-control-allow-origin"] != "*"
