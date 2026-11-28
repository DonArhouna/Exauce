"""Premier accès du fondateur et enrôlement MFA — EF-401/EF-501 (doc 09 §2.1).

Chaîne vérifiée de bout en bout, sans route d'enrôlement dédiée (le contrat a
été réconcilié le 2026-11-28) :

1. invitation signée (secret TOTP délivré dans l'e-mail — `doc 10 §2`) ;
2. activation : mot de passe + premier code TOTP, session ouverte et dix codes
   de secours affichés une seule fois ;
3. connexion suivante : mot de passe → `mfa_required` → code TOTP ;
4. secours : code de secours à 8 chiffres accepté quand l'application
   d'authentification est inaccessible ;
5. compte à rôle obligatoire sans TOTP : le login renvoie
   `mfa_enrollment_required` avec le secret, le QR et les codes de secours, et
   le même appel rejoué avec le premier code achève l'enrôlement.

Sans PostgreSQL, `auth_env` saute (skip) comme le reste de l'intégration.
"""

from __future__ import annotations

import pyotp
from conftest import API_PREFIX, AUTH_PASSWORD, login_admin
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth import User
from app.services.invitations import create_invitation

AUTH = f"{API_PREFIX}/admin/auth"


def _logout(client: TestClient) -> None:
    """Déconnecte le client de test (en-tête CSRF de la session courante)."""
    headers = {"X-CSRF-Token": client.cookies.get("csrf_token", "")}
    response = client.post(f"{AUTH}/logout", headers=headers)
    assert response.status_code == 204, response.text


async def _user(session: AsyncSession, email: str) -> User:
    return (await session.execute(select(User).where(User.email == email))).scalar_one()


async def test_founder_first_access(client: TestClient, auth_env) -> None:  # noqa: ANN001
    """Invitation → mot de passe + TOTP → codes de secours → connexion."""
    session: AsyncSession = auth_env["session"]
    founder = await _user(session, "auth-founder@exauceac.com")
    assert founder.password_hash is None, (
        "le fondateur est invité, jamais créé avec un mot de passe"
    )

    token = await create_invitation(session, founder)
    await session.commit()
    secret = founder.mfa_secret
    assert secret, "l'invitation d'un rôle à MFA obligatoire porte un secret TOTP"

    # 1. Le mot de passe seul ne suffit pas : le premier code est exigé.
    without_code = client.post(f"{AUTH}/activate", json={"token": token, "password": AUTH_PASSWORD})
    assert without_code.status_code == 422, without_code.text
    assert client.cookies.get("session_id") is None

    # 2. Activation complète : session + codes de secours affichés une fois.
    activated = client.post(
        f"{AUTH}/activate",
        json={"token": token, "password": AUTH_PASSWORD, "totp_code": pyotp.TOTP(secret).now()},
    )
    assert activated.status_code == 200, activated.text
    body = activated.json()
    assert body["status"] == "authenticated"
    assert body["user"]["mfa_enabled"] is True
    assert body["user"]["must_reset_password"] is False
    assert body["csrf_token"] == client.cookies.get("csrf_token")
    recovery_codes = body["recovery_codes"]
    assert len(recovery_codes) == 10
    assert len(set(recovery_codes)) == 10
    _logout(client)

    # 3. Connexion suivante : mot de passe, puis TOTP.
    password_only = client.post(
        f"{AUTH}/login", json={"email": founder.email, "password": AUTH_PASSWORD}
    )
    assert password_only.status_code == 200
    assert password_only.json() == {"status": "mfa_required"}
    assert client.cookies.get("session_id") is None

    with_code = client.post(
        f"{AUTH}/login",
        json={
            "email": founder.email,
            "password": AUTH_PASSWORD,
            "totp_code": pyotp.TOTP(secret).now(),
        },
    )
    assert with_code.status_code == 200, with_code.text
    assert with_code.json()["status"] == "authenticated"
    _logout(client)

    # 4. Code de secours : accepté sans application d'authentification.
    with_backup = client.post(
        f"{AUTH}/login",
        json={
            "email": founder.email,
            "password": AUTH_PASSWORD,
            "totp_code": recovery_codes[0],
        },
    )
    assert with_backup.status_code == 200, with_backup.text
    assert with_backup.json()["status"] == "authenticated"


async def test_login_enrolls_mfa_inline(client: TestClient, auth_env) -> None:  # noqa: ANN001
    """Rôle obligatoire sans TOTP : le login livre l'enrôlement, puis l'achève."""
    session: AsyncSession = auth_env["session"]
    admin = await _user(session, "auth-admin@exauceac.com")
    assert admin.mfa_active is False, "compte admin semé sans MFA enrôlé"

    first = client.post(f"{AUTH}/login", json={"email": admin.email, "password": AUTH_PASSWORD})
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["status"] == "mfa_enrollment_required"
    enrollment = body["mfa_enrollment"]
    assert enrollment["totp_secret"]
    assert enrollment["otpauth_uri"].startswith("otpauth://totp/")
    assert "<svg" in enrollment["qr_svg"]
    assert len(enrollment["backup_codes"]) == 10
    assert client.cookies.get("session_id") is None

    second = client.post(
        f"{AUTH}/login",
        json={
            "email": admin.email,
            "password": AUTH_PASSWORD,
            "totp_code": pyotp.TOTP(enrollment["totp_secret"]).now(),
        },
    )
    assert second.status_code == 200, second.text
    assert second.json()["status"] == "authenticated"
    await session.refresh(admin)
    assert admin.mfa_active is True


def test_recovery_codes_regeneration(client: TestClient, auth_env) -> None:  # noqa: ANN001
    """Régénération : mot de passe exigé, MFA actif requis, dix codes rendus."""
    csrf = login_admin(client, "auth-manager@exauceac.com")
    headers = {"X-CSRF-Token": csrf}

    wrong = client.post(
        f"{AUTH}/mfa/recovery-codes", json={"password": "mauvais-mot-de-passe"}, headers=headers
    )
    assert wrong.status_code == 403
    assert wrong.json()["code"] == "FORBIDDEN"

    ok = client.post(
        f"{AUTH}/mfa/recovery-codes", json={"password": AUTH_PASSWORD}, headers=headers
    )
    assert ok.status_code == 200, ok.text
    body = ok.json()
    assert len(body["recovery_codes"]) == 10
    assert body["generated_at"]
    _logout(client)

    # Compte sans MFA actif : rien à régénérer.
    csrf = login_admin(client, "auth-editor@exauceac.com")
    refused = client.post(
        f"{AUTH}/mfa/recovery-codes",
        json={"password": AUTH_PASSWORD},
        headers={"X-CSRF-Token": csrf},
    )
    assert refused.status_code == 409
    assert refused.json()["code"] == "MFA_REQUIRED"
