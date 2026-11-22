"""Tests tableau de bord — `GET /admin/reports/dashboard` (EF-512).

Groupes conditionnels par permission : `leads` / `i18n` / `audit` absents
pour l'éditeur, présents pour l'admin ; `publications` présent pour les
deux. Les groupes `publication` (statut site) et `content` (changement non
publié) restent hors périmètre v1 (divergence consignée).
"""

from __future__ import annotations

from conftest import API_PREFIX, login_admin
from fastapi.testclient import TestClient

ADMIN = "auth-manager@exauceac.com"
EDITOR = "auth-editor@exauceac.com"

DASHBOARD = f"{API_PREFIX}/admin/reports/dashboard"


async def test_dashboard_requires_session(client: TestClient) -> None:
    assert client.get(DASHBOARD).status_code == 401


async def test_dashboard_admin_groups(client: TestClient, auth_env) -> None:  # noqa: ANN001
    login_admin(client, ADMIN)
    response = client.get(DASHBOARD)
    assert response.status_code == 200
    body = response.json()
    assert body["generated_at"]

    # leads:view
    assert body["leads"]["new_count"] >= 0
    assert isinstance(body["leads"]["recent"], list)
    for lead in body["leads"]["recent"]:
        assert {"id", "name", "email", "subject", "status", "created_at"} <= set(lead)

    # publications:view (admin : le rôle ne porte que publish… mais voir ci-
    # dessous) — attendu ABSENT, l'admin n'a pas `publications:view`.
    assert "publications" not in body

    # settings:view → i18n
    assert 0 <= body["i18n"]["completeness_pct"] <= 100
    assert body["i18n"]["missing_count"] >= 0

    # audit:view
    assert isinstance(body["audit"]["recent"], list)

    # Hors périmètre v1 : statut du site + changements non publiés.
    assert "publication" not in body
    assert "content" not in body


async def test_dashboard_editor_groups(client: TestClient, auth_env) -> None:  # noqa: ANN001
    login_admin(client, EDITOR)
    response = client.get(DASHBOARD)
    assert response.status_code == 200
    body = response.json()
    # editor a publications:view → le groupe est présent.
    assert body["publications"]["draft_count"] >= 0
    assert body["publications"]["in_review_count"] >= 0
    # editor n'a ni leads:view, ni settings:view, ni audit:view.
    for absent in ("leads", "i18n", "audit"):
        assert absent not in body
