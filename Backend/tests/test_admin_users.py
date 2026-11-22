"""Tests comptes back-office — `/admin/users` (EF-513) + MFA reset.

Couvre : 401/403, liste, création avec mot de passe (201 + login), création
par invitation (mot de passe omis), doublon 409, rôle inconnu 422, mot de
passe trop court 422, fiche 404, PATCH profil/rôles, auto-désactivation 409,
désactivation + révocation des sessions, `mfa/reset` (204, secret effacé).
"""

from __future__ import annotations

import uuid

from conftest import API_PREFIX, AUTH_PASSWORD, login_admin
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth import User

ADMIN = "auth-manager@exauceac.com"
EDITOR = "auth-editor@exauceac.com"
MFA = "auth-mfa@exauceac.com"

USERS = f"{API_PREFIX}/admin/users"


async def _user_id(session: AsyncSession, email: str) -> uuid.UUID:
    return (
        await session.execute(select(User.id).where(User.email == email))
    ).scalar_one()


# ------------------------------------------------------------------ gardes ---


async def test_users_require_session(client: TestClient) -> None:
    assert client.get(USERS).status_code == 401
    # Mutation sans session : le double jeton CSRF manque d'abord (403).
    assert client.post(USERS, json={}).status_code == 403


async def test_users_require_permission(client: TestClient, auth_env) -> None:  # noqa: ANN001
    login_admin(client, EDITOR)  # editor : ni users:view ni users:create
    assert client.get(USERS).status_code == 403
    assert (
        client.post(
            USERS,
            json={
                "email": "auth-nouveau@exauceac.com",
                "display_name": "Nouveau",
            },
            headers={"X-CSRF-Token": client.cookies["csrf_token"]},
        ).status_code
        == 403
    )


# ------------------------------------------------------------------ lecture ---


async def test_list_users(client: TestClient, auth_env) -> None:  # noqa: ANN001
    login_admin(client, ADMIN)
    response = client.get(USERS)
    assert response.status_code == 200
    emails = {row["email"]: row for row in response.json()}
    assert EDITOR in emails and ADMIN in emails
    editor = emails[EDITOR]
    assert editor["roles"] == ["editor"]
    assert editor["is_active"] is True
    assert editor["mfa_enabled"] is False
    assert editor["default_lang"] == "fr"


async def test_get_user_404(client: TestClient, auth_env) -> None:  # noqa: ANN001
    login_admin(client, ADMIN)
    response = client.get(f"{USERS}/{uuid.uuid4()}")
    assert response.status_code == 404
    assert response.json()["code"] == "CONTENT_NOT_FOUND"


# ---------------------------------------------------------------- création ---


async def test_create_user_with_password(client: TestClient, auth_env) -> None:  # noqa: ANN001
    login_admin(client, ADMIN)
    email = "auth-cre@exauceac.com"
    response = client.post(
        USERS,
        json={
            "email": email,
            "display_name": "Compte créé",
            "password": AUTH_PASSWORD,
            "role_codes": ["editor"],
            "send_invitation": False,
        },
        headers={"X-CSRF-Token": client.cookies["csrf_token"]},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["email"] == email
    assert body["roles"] == ["editor"]
    assert body["must_reset_password"] is False
    assert body["is_active"] is True

    # Le mot de passe fonctionne immédiatement (hash Argon2id vérifié).
    client.cookies.clear()
    login = client.post(
        f"{API_PREFIX}/admin/auth/login", json={"email": email, "password": AUTH_PASSWORD}
    )
    assert login.status_code == 200


async def test_create_user_by_invitation(client: TestClient, auth_env) -> None:  # noqa: ANN001
    login_admin(client, ADMIN)
    email = "auth-inv@exauceac.com"
    response = client.post(
        USERS,
        json={"email": email, "display_name": "Invité", "role_codes": ["viewer"]},
        headers={"X-CSRF-Token": client.cookies["csrf_token"]},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["must_reset_password"] is True
    assert body["invitation_sent"] is True

    # Sans mot de passe : la connexion renvoie le même 401 anti-énumération.
    client.cookies.clear()
    login = client.post(
        f"{API_PREFIX}/admin/auth/login", json={"email": email, "password": AUTH_PASSWORD}
    )
    assert login.status_code == 401
    assert login.json()["code"] == "UNAUTHENTICATED"


async def test_create_user_conflict_and_validations(
    client: TestClient, auth_env
) -> None:  # noqa: ANN001
    login_admin(client, ADMIN)
    headers = {"X-CSRF-Token": client.cookies["csrf_token"]}

    duplicate = client.post(
        USERS,
        json={"email": EDITOR, "display_name": "Doublon", "password": AUTH_PASSWORD},
        headers=headers,
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "CONFLICT"

    unknown_role = client.post(
        USERS,
        json={
            "email": "auth-role@exauceac.com",
            "display_name": "Rôle inconnu",
            "role_codes": ["pas_un_role"],
        },
        headers=headers,
    )
    assert unknown_role.status_code == 422
    assert unknown_role.json()["code"] == "VALIDATION_ERROR"

    short = client.post(
        USERS,
        json={
            "email": "auth-court@exauceac.com",
            "display_name": "Court",
            "password": "court-mdp",
        },
        headers=headers,
    )
    assert short.status_code == 422


# -------------------------------------------------------------------- PATCH ---


async def test_patch_user_profile_and_roles(client: TestClient, auth_env) -> None:  # noqa: ANN001
    csrf = login_admin(client, ADMIN)
    headers = {"X-CSRF-Token": csrf}
    editor_id = await _user_id(auth_env["session"], EDITOR)

    response = client.patch(
        f"{USERS}/{editor_id}",
        json={"display_name": "Rédacteur renommé", "role_codes": ["reviewer"]},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["display_name"] == "Rédacteur renommé"
    assert body["roles"] == ["reviewer"]

    bad_lang = client.patch(
        f"{USERS}/{editor_id}", json={"default_lang": "xx"}, headers=headers
    )
    assert bad_lang.status_code == 422
    assert bad_lang.json()["code"] == "UNKNOWN_LANG"


async def test_patch_user_404(client: TestClient, auth_env) -> None:  # noqa: ANN001
    csrf = login_admin(client, ADMIN)
    response = client.patch(
        f"{USERS}/{uuid.uuid4()}",
        json={"display_name": "x"},
        headers={"X-CSRF-Token": csrf},
    )
    assert response.status_code == 404


# ------------------------------------------------------------- désactivation ---


async def test_deactivate_self_is_conflict(client: TestClient, auth_env) -> None:  # noqa: ANN001
    csrf = login_admin(client, ADMIN)
    admin_id = await _user_id(auth_env["session"], ADMIN)
    response = client.post(
        f"{USERS}/{admin_id}/deactivate", headers={"X-CSRF-Token": csrf}
    )
    assert response.status_code == 409
    assert response.json()["code"] == "CONFLICT"


async def test_deactivate_revokes_sessions(client: TestClient, auth_env) -> None:  # noqa: ANN001
    login_admin(client, EDITOR)
    editor_session = client.cookies.get("session_id")
    assert editor_session
    client.cookies.clear()
    login_admin(client, ADMIN)  # session admin
    session: AsyncSession = auth_env["session"]
    editor_id = await _user_id(session, EDITOR)

    response = client.post(
        f"{USERS}/{editor_id}/deactivate",
        headers={"X-CSRF-Token": client.cookies["csrf_token"]},
    )
    assert response.status_code == 200
    assert response.json()["is_active"] is False

    # La session de l'éditeur est révoquée : son appel suivant est 401.
    client.cookies.clear()
    client.cookies.set("session_id", editor_session)
    assert client.get(f"{API_PREFIX}/admin/auth/me").status_code == 401


async def test_deactivate_404(client: TestClient, auth_env) -> None:  # noqa: ANN001
    login_admin(client, ADMIN)
    response = client.post(
        f"{USERS}/{uuid.uuid4()}/deactivate",
        headers={"X-CSRF-Token": client.cookies["csrf_token"]},
    )
    assert response.status_code == 404


# ------------------------------------------------------------------ MFA reset ---


async def test_mfa_reset_clears_secret(client: TestClient, auth_env) -> None:  # noqa: ANN001
    login_admin(client, ADMIN)
    session: AsyncSession = auth_env["session"]
    mfa_id = await _user_id(session, MFA)
    before = await session.get(User, mfa_id)
    assert before is not None
    assert before.mfa_active is True

    response = client.post(
        f"{USERS}/{mfa_id}/mfa/reset",
        headers={"X-CSRF-Token": client.cookies["csrf_token"]},
    )
    assert response.status_code == 204

    session.expire_all()
    user = await session.get(User, mfa_id)
    assert user is not None
    assert user.mfa_active is False
    assert user.mfa_secret is None


async def test_mfa_reset_404(client: TestClient, auth_env) -> None:  # noqa: ANN001
    login_admin(client, ADMIN)
    response = client.post(
        f"{USERS}/{uuid.uuid4()}/mfa/reset",
        headers={"X-CSRF-Token": client.cookies["csrf_token"]},
    )
    assert response.status_code == 404
