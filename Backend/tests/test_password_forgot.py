"""Rate-limit de `POST /admin/auth/password-forgot` — note §7, doc 08 §5.

Deux clés indépendantes (IP **puis** e-mail) : la réponse 429 est strictement
identique que le compte existe ou non (anti-énumération), `Retry-After` est
présent, et le quota d'un e-mail ne se vide pas depuis une autre IP.

Un seul `TestClient` par test : le moteur asyncpg est global et rattaché à la
boucle événementielle de la première application (règle de la suite).

Sans PostgreSQL, les tests d'intégration sautent (skip).
"""

from __future__ import annotations

import re

import pytest
from conftest import AUTH_UNKNOWN_EMAIL
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.ratelimit import (
    ANONYMOUS_BUCKET,
    PASSWORD_FORGOT_WINDOW_SECONDS,
    password_forgot_limiter,
)
from app.models.auth import Invitation

EDITOR = "auth-editor@exauceac.com"
PREFIX = "/api/v1/admin/auth/password-forgot"


async def test_password_forgot_429_identical_for_known_and_unknown(
    client: TestClient, auth_env
) -> None:  # noqa: ANN001
    """429 + `Retry-After` une fois le quota atteint, égal hors détail temporel."""
    limit = get_settings().rate_limit_forgot_per_10min
    session = auth_env["session"]

    # Compartiment IP « testclient » : quota atteint sur un compte inconnu.
    for _ in range(limit):
        assert client.post(PREFIX, json={"email": AUTH_UNKNOWN_EMAIL}).status_code == 202
    blocked_unknown = client.post(PREFIX, json={"email": AUTH_UNKNOWN_EMAIL})
    assert blocked_unknown.status_code == 429
    assert blocked_unknown.headers.get("content-type", "").startswith("application/problem+json")
    assert int(blocked_unknown.headers["Retry-After"]) >= 1

    # Même IP, compte existant : réponse équivalente — le compteur est vérifié
    # avant tout lookup, la 429 ne dépend jamais du compte.
    blocked_known = client.post(PREFIX, json={"email": EDITOR})
    assert blocked_known.status_code == 429
    assert int(blocked_known.headers["Retry-After"]) >= 1

    # Tout est égal hors `detail` (secondes, dépend du temps) et `correlation_id`
    # (unique par requête) : aucune information sur l'existence du compte.
    bodies = []
    for response in (blocked_unknown, blocked_known):
        body = response.json()
        body.pop("correlation_id", None)
        body["detail"] = re.sub(r"\d+", "N", body["detail"])
        bodies.append(body)
    assert bodies[0] == bodies[1]
    assert bodies[0]["code"] == "RATE_LIMITED"

    # Aucun travail fait pour le compte existant sur une requête bloquée.
    invitations = (
        await session.execute(
            select(func.count())
            .select_from(Invitation)
            .where(Invitation.user_id == auth_env["users"][EDITOR])
        )
    ).scalar_one()
    assert invitations == 0


async def test_password_forgot_limits_are_per_ip_and_per_email(
    client: TestClient, auth_env
) -> None:  # noqa: ANN001
    """Clé IP et clé e-mail toutes deux posées par l'endpoint, IP vérifiée d'abord."""
    limit = get_settings().rate_limit_forgot_per_10min

    # Quota atteint : les deux clés avancent en même temps.
    for _ in range(limit):
        assert client.post(PREFIX, json={"email": "forgot-ip-a@example.com"}).status_code == 202

    # Même IP, autre e-mail : bloqué par la clé IP — la clé e-mail de la
    # nouvelle adresse n'est même pas consultée (0 jeton consommé).
    assert client.post(PREFIX, json={"email": "forgot-ip-a2@example.com"}).status_code == 429

    limiter = password_forgot_limiter()
    hits = limiter._hits  # noqa: SLF001 — vérification du câblage des clés
    assert len(hits[f"ip:{ANONYMOUS_BUCKET}"]) == limit
    assert len(hits["email:forgot-ip-a@example.com"]) == limit
    assert len(hits["email:forgot-ip-a2@example.com"]) == 0


def test_password_forgot_limiter_is_configured_and_refusals_do_not_consume() -> None:
    """Compartiment dédié : limites en configuration, un 429 ne consomme pas."""
    limiter = password_forgot_limiter()
    assert limiter.limit == get_settings().rate_limit_forgot_per_10min
    assert limiter.window_seconds == PASSWORD_FORGOT_WINDOW_SECONDS

    key = "email:unit@example.com"
    for _ in range(limiter.limit):
        assert limiter.retry_after(key, now=1_000.0) is None
    # Refus : aucun jeton consommé, le temps d'attente décroît seulement.
    first = limiter.retry_after(key, now=1_000.0)
    second = limiter.retry_after(key, now=1_001.0)
    assert first is not None and second is not None
    assert second == pytest.approx(first - 1.0)
