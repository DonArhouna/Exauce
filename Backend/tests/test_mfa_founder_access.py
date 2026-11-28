"""Premier accès du fondateur et enrôlement MFA — EF-401/EF-501 (doc 09 §2.1).

Chaîne vérifiée de bout en bout, sans route d'enrôlement dédiée et **sans
secret TOTP dans l'e-mail** (décision du 2026-11-28) :

1. invitation signée : le corps de l'e-mail ne porte que le lien, aucun secret
   et aucune URI `otpauth` (mot de passe et second facteur ne partagent jamais
   la même boîte) ;
2. activation : mot de passe seul, session ouverte, MFA encore inactif ;
3. premier login : `mfa_enrollment_required` avec le secret, le QR et les dix
   codes de secours, affichés une seule fois ;
4. le même login rejoué avec le premier code achève l'enrôlement ;
5. connexions suivantes : mot de passe → `mfa_required` → code TOTP ;
6. secours : un code de secours à 8 chiffres est accepté.

Sans PostgreSQL, `auth_env` saute (skip) comme le reste de l'intégration.
"""

from __future__ import annotations

import pyotp
from conftest import API_PREFIX, AUTH_PASSWORD, login_admin
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth import User
from app.services import invitations as invitations_service
from app.services.invitations import create_invitation

AUTH = f"{API_PREFIX}/admin/auth"


def _logout(client: TestClient) -> None:
    """Déconnecte le client de test (en-tête CSRF de la session courante)."""
    headers = {"X-CSRF-Token": client.cookies.get("csrf_token", "")}
    response = client.post(f"{AUTH}/logout", headers=headers)
    assert response.status_code == 204, response.text


async def _user(session: AsyncSession, email: str) -> User:
    return (await session.execute(select(User).where(User.email == email))).scalar_one()


async def test_founder_first_access(client: TestClient, auth_env, monkeypatch) -> None:  # noqa: ANN001
    """Invitation sans secret → activation → enrôlement au login → connexion."""
    session: AsyncSession = auth_env["session"]
    founder = await _user(session, "auth-founder@exauceac.com")
    assert founder.password_hash is None, (
        "le fondateur est invité, jamais créé avec un mot de passe"
    )
    assert founder.mfa_secret is None, "aucun secret ne doit exister avant le premier login"

    mails: list[dict[str, str]] = []

    async def fake_send_mail(*, to: str, subject: str, body: str) -> bool:
        mails.append({"to": to, "subject": subject, "body": body})
        return True

    monkeypatch.setattr(invitations_service, "send_mail", fake_send_mail)
    token = await create_invitation(session, founder)
    await session.commit()

    # 1. L'e-mail d'invitation ne contient aucun secret TOTP.
    assert len(mails) == 1
    mail = mails[0]
    assert mail["to"] == founder.email
    assert token in mail["body"]
    assert "/admin/activate?token=" in mail["body"]
    assert "otpauth://" not in mail["body"]
    assert "qr_svg" not in mail["body"]
    assert founder.mfa_secret is None, "l'invitation ne génère plus de secret TOTP"

    # 2. Activation : le mot de passe seul suffit, sans code TOTP ni session.
    activated = client.post(f"{AUTH}/activate", json={"token": token, "password": AUTH_PASSWORD})
    assert activated.status_code == 200, activated.text
    assert activated.json() == {"status": "activated", "email": founder.email}
    assert client.cookies.get("session_id") is None
    await session.refresh(founder)
    assert founder.must_reset_password is False
    assert founder.mfa_active is False

    # 3. Premier login : enrôlement forcé, affiché une seule fois.
    first = client.post(f"{AUTH}/login", json={"email": founder.email, "password": AUTH_PASSWORD})
    assert first.status_code == 200, first.text
    enrollment = first.json()
    assert enrollment["status"] == "mfa_enrollment_required"
    secret = enrollment["mfa_enrollment"]["totp_secret"]
    assert secret
    assert enrollment["mfa_enrollment"]["otpauth_uri"].startswith("otpauth://totp/")
    assert "<svg" in enrollment["mfa_enrollment"]["qr_svg"]
    recovery_codes = enrollment["mfa_enrollment"]["backup_codes"]
    assert len(recovery_codes) == 10
    assert len(set(recovery_codes)) == 10
    assert client.cookies.get("session_id") is None

    # 4. Le premier code TOTP achève l'enrôlement et ouvre la session.
    confirmed = client.post(
        f"{AUTH}/login",
        json={
            "email": founder.email,
            "password": AUTH_PASSWORD,
            "totp_code": pyotp.TOTP(secret).now(),
        },
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["status"] == "authenticated"
    assert confirmed.json()["user"]["mfa_enabled"] is True
    _logout(client)
    await session.refresh(founder)
    assert founder.mfa_active is True

    # 5. Connexion suivante : mot de passe, puis TOTP.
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

    # 6. Code de secours : accepté sans application d'authentification.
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
