"""Fixtures de test : application fraîche, overrides de dépendances, base auth.

Les fixtures `auth_env` préparent des comptes de test **dédiés** (e-mails
`auth-*@exauceac.com`) sur la base dev, puis les purgent à la sortie
(utilisateurs en cascade : sessions, invitations, rôles ; tentatives de
connexion par e-mail). Sans PostgreSQL joignable, elles sautent (skip),
comme les tests de seed.
"""

from __future__ import annotations

import json
import os
import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import AsyncExitStack
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, NoReturn

import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.api.health import db_probe
from app.core.config import get_settings
from app.core.dev_guard import ensure_dev_command
from app.core.ratelimit import reset_password_forgot_limiter
from app.main import create_app
from app.models.auth import LoginAttempt, Role, User, UserRole
from app.models.content import Page, PageSection, Publication
from app.models.i18n import EntityTranslation, Language
from app.models.leads import AuditLog, LeadNote
from app.models.media import Media
from app.models.site import SiteSetting

#: Mot de passe de test (20 caractères — plancher contrat : 14).
#: Le hachage ci-dessous est **réservé aux fixtures** : l'application garde
#: les paramètres OWASP de `app.core.security` (vérifié par
#: `tests/test_db_env_guard.py`).
AUTH_PASSWORD = "Password-de-test-14!"

#: Hachage Argon2id **de test**, calculé une fois pour tous les comptes.
#: Les paramètres sont réduits (le coût de production reste celui de
#: `app.core.security`) : sinon chaque fixture `auth_env` paierait dix
#: hachages OWASP, soit l'essentiel des 400 s de la suite.
_TEST_HASHER = PasswordHasher(time_cost=1, memory_cost=1024, parallelism=1)
_TEST_PASSWORD_HASH: str | None = None


def auth_password_hash() -> str:
    global _TEST_PASSWORD_HASH
    if _TEST_PASSWORD_HASH is None:
        _TEST_PASSWORD_HASH = _TEST_HASHER.hash(AUTH_PASSWORD)
    return _TEST_PASSWORD_HASH


#: Secret TOTP fixe pour `auth-mfa` (160 bits, les codes sont générés à la volée).
TOTP_SECRET = "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP"

#: e-mail -> (rôle, mot de passe | None pour activation/invitation).
AUTH_USERS: dict[str, tuple[str, str | None]] = {
    "auth-editor@exauceac.com": ("editor", AUTH_PASSWORD),
    "auth-lockout@exauceac.com": ("editor", AUTH_PASSWORD),
    "auth-admin@exauceac.com": ("admin", AUTH_PASSWORD),
    "auth-reviewer@exauceac.com": ("reviewer", AUTH_PASSWORD),
    "auth-manager@exauceac.com": ("admin", AUTH_PASSWORD),
    "auth-root@exauceac.com": ("super_admin", AUTH_PASSWORD),
    "auth-mfa@exauceac.com": ("editor", AUTH_PASSWORD),
    "auth-crm@exauceac.com": ("crm", AUTH_PASSWORD),
    "auth-viewer@exauceac.com": ("viewer", AUTH_PASSWORD),
    "auth-founder@exauceac.com": ("super_admin", None),
    "auth-activate@exauceac.com": ("editor", None),
    "auth-reset@exauceac.com": ("editor", AUTH_PASSWORD),
}
MFA_EMAIL = "auth-mfa@exauceac.com"

#: Comptes pré-enrôlés TOTP (mêmes codes de test) — les rôles à MFA
#: obligatoire (`admin`, `super_admin`) ne peuvent pas se connecter sans.
MFA_ENROLLED = frozenset(
    {"auth-mfa@exauceac.com", "auth-manager@exauceac.com", "auth-root@exauceac.com"}
)

#: E-mail « inconnu » des tests d'anti-énumération (jamais créé en base).
AUTH_UNKNOWN_EMAIL = "auth-unknown@exauceac.com"

API_PREFIX = "/api/v1"


def pytest_configure(config: pytest.Config) -> None:
    """Désactive le dispatcher d'outbox pendant les tests (aucun SMTP requis).

    L'environnement doit être posé avant la première construction de
    `Settings` ; le cache est donc vidé après la variable.
    """
    os.environ.setdefault("EXAUCE_OUTBOX_DISPATCH_ENABLED", "false")
    # La suite tourne toujours sous `EXAUCE_ENV=test` : c'est la seule
    # combinaison qui active le moteur SQLAlchemy par boucle (app.core.db).
    os.environ.setdefault("EXAUCE_ENV", "test")
    # MailHog peut être absent : un refus de connexion Windows coûte 2 à 4 s
    # par envoi. Le délai court borne le coût des tests d'e-mail.
    os.environ.setdefault("EXAUCE_MAILHOG_TIMEOUT_SECONDS", "0.2")
    get_settings.cache_clear()


# ------------------------------------------------------- journal des passages --
#
# Chaque exécution complète laisse un fichier JSON dans `Backend/test-runs/`
# (ou dans `EXAUCE_TEST_RUN_DIR`) : horodatage, issue, compteurs et, pour
# chaque échec, le nom du test et son message. Les tests instables se
# diagnostiquent ainsi sur des traces conservées, pas sur un terminal perdu.

_RUN_STARTED = datetime.now(UTC)
_OUTCOMES = {"passed": 0, "failed": 0, "skipped": 0}
_FAILURES: list[dict[str, str]] = []


def pytest_runtest_logreport(report: pytest.TestReport) -> None:
    """Compte les issues et conserve nom + message de chaque échec."""
    if report.when == "call":
        if report.passed:
            _OUTCOMES["passed"] += 1
        elif report.failed:
            _OUTCOMES["failed"] += 1
        elif report.skipped:
            _OUTCOMES["skipped"] += 1
    elif report.skipped:
        _OUTCOMES["skipped"] += 1
    if report.failed:
        _FAILURES.append(
            {
                "nodeid": report.nodeid,
                "when": report.when,
                "message": report.longreprtext[-4000:],
            }
        )


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    """Écrit le passage complet (une ligne d'historique + un fichier détaillé)."""
    finished = datetime.now(UTC)
    run_dir = Path(
        os.environ.get(
            "EXAUCE_TEST_RUN_DIR", str(Path(__file__).resolve().parents[1] / "test-runs")
        )
    )
    stamp = _RUN_STARTED.strftime("%Y%m%dT%H%M%SZ")
    record = {
        "suite": "backend",
        "started_at": _RUN_STARTED.isoformat(),
        "finished_at": finished.isoformat(),
        "duration_seconds": round((finished - _RUN_STARTED).total_seconds(), 3),
        "exitstatus": int(exitstatus),
        "collected": int(getattr(session, "testscollected", 0)),
        "outcomes": dict(_OUTCOMES),
        "failures": list(_FAILURES),
    }
    try:
        run_dir.mkdir(parents=True, exist_ok=True)
        detail = run_dir / f"backend-{stamp}.json"
        detail.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        summary = {
            key: record[key]
            for key in ("suite", "started_at", "exitstatus", "collected", "outcomes")
        }
        summary["failures"] = [failure["nodeid"] for failure in _FAILURES]
        with (run_dir / "history.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(summary, ensure_ascii=False) + "\n")
    except OSError as exc:  # noqa: BLE001 — un disque plein ne masque pas le résultat des tests
        print(f"journal des tests non écrit ({exc.__class__.__name__}: {exc})")
    skipped = _OUTCOMES["skipped"]
    if skipped:
        print(
            f"\n{skipped} test(s) sauté(s) (base/MailHog indisponibles ou outil absent) — "
            "EXAUCE_REQUIRE_DB=1 impose l'exécution des tests de base."
        )


def login_admin(client: TestClient, email: str, password: str = AUTH_PASSWORD) -> str:
    """Connexion d'un compte de test ; retourne le jeton CSRF (cookies posés)."""
    payload = {"email": email, "password": password}
    response = client.post(f"{API_PREFIX}/admin/auth/login", json=payload)
    assert response.status_code == 200, response.text
    body = response.json()
    if body["status"] == "mfa_required":
        import pyotp

        code = pyotp.TOTP(TOTP_SECRET).now()
        response = client.post(
            f"{API_PREFIX}/admin/auth/login", json={**payload, "totp_code": code}
        )
        assert response.status_code == 200, response.text
        body = response.json()
    assert body["status"] == "authenticated", body
    csrf = body["csrf_token"]
    assert client.cookies.get("csrf_token") == csrf
    return csrf


#: Rôles semés (doc 06 §6.2) — recréés si la base n'a pas encore été seedée.
SEEDED_ROLES: dict[str, str] = {
    "super_admin": "Super-admin",
    "admin": "Administrateur",
    "editor": "Rédacteur",
    "reviewer": "Relecteur",
    "crm": "Chargé de relation clients",
    "viewer": "Lecteur",
}


def database_required() -> bool:
    """`EXAUCE_REQUIRE_DB=1` (CI, run-tests.ps1) : une base absente fait échouer."""
    return os.environ.get("EXAUCE_REQUIRE_DB", "").strip() == "1"


def skip_or_fail(message: str) -> NoReturn:
    """Saute un test qui a besoin de la base, ou échoue si la base est exigée."""
    if database_required():
        pytest.fail(message, pytrace=False)
    pytest.skip(message)


async def connect_db_or_skip() -> tuple[Any, AsyncSession]:
    """Connexion à la base de test, après la garde dev (env, hôte, nom).

    Si PostgreSQL est injoignable : échec quand `EXAUCE_REQUIRE_DB=1`,
    saut compté sinon (base locale de développement seulement).
    """
    ensure_dev_command(settings=get_settings())
    engine = create_async_engine(get_settings().database_url, pool_pre_ping=True)
    try:
        connection = await engine.connect()
    except Exception as exc:  # noqa: BLE001 — types d'erreur réseau variés
        await engine.dispose()
        skip_or_fail(
            f"PostgreSQL injoignable ({exc.__class__.__name__}) — "
            "'docker compose up -d db' puis 'alembic upgrade head'"
        )
    session = AsyncSession(bind=connection, expire_on_commit=False)
    return engine, session


@pytest.fixture()
async def seeded_db() -> AsyncIterator[None]:
    """Base de test joignable et semée, sans compte jetable (tests publics)."""
    engine, session = await connect_db_or_skip()
    connection = session.bind
    try:
        seeded_lang = (await session.execute(select(Language.code).limit(1))).first()
        if seeded_lang is None:
            skip_or_fail("base non semée : 'python -m app.cli.seed' d'abord")
        yield
    finally:
        await session.close()
        await connection.close()
        await engine.dispose()


@pytest.fixture()
def client() -> Iterator[TestClient]:
    """Client de test synchrones ; la sonde de base répond `up` par défaut."""
    app = create_app()
    app.dependency_overrides[db_probe] = _probe_up
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def client_db_down() -> Iterator[TestClient]:
    """Client de test où PostgreSQL est injoignable."""
    app = create_app()
    app.dependency_overrides[db_probe] = _probe_down
    with TestClient(app) as test_client:
        yield test_client


async def _probe_up() -> str:
    return "up"


async def _probe_down() -> str:
    return "down"


async def _purge_test_accounts(session: AsyncSession) -> None:
    """Supprime les comptes de test `auth-*@exauceac.com` et leurs traces.

    Le journal d'audit est append-only (trigger + FK `ON DELETE RESTRICT`) :
    la purge des fixtures désactive brièvement le trigger le temps d'effacer
    les seules lignes dont l'acteur est un compte de test. En production, on
    ne supprime jamais un compte audité (désactivation seulement).
    """
    test_users = select(User.id).where(User.email.like("auth-%@exauceac.com"))
    await session.execute(text("ALTER TABLE audit_log DISABLE TRIGGER trg_audit_log_append_only"))
    try:
        await session.execute(delete(AuditLog).where(AuditLog.actor_id.in_(test_users)))
    finally:
        await session.execute(
            text("ALTER TABLE audit_log ENABLE TRIGGER trg_audit_log_append_only")
        )
    # FK `ON DELETE RESTRICT` nullables : on détache les comptes de test avant
    # de les supprimer (paramètres modifiés, publications signées, médias).
    await session.execute(
        update(SiteSetting).where(SiteSetting.updated_by.in_(test_users)).values(updated_by=None)
    )
    await session.execute(
        update(Publication).where(Publication.author_id.in_(test_users)).values(author_id=None)
    )
    await session.execute(
        update(Media).where(Media.uploaded_by.in_(test_users)).values(uploaded_by=None)
    )
    # `lead_notes.author_id` est RESTRICT : supprimer les notes de test avant
    # les comptes (les leads et leurs notes en cascade partent avec le lead).
    await session.execute(delete(LeadNote).where(LeadNote.author_id.in_(test_users)))
    await session.execute(delete(User).where(User.email.like("auth-%@exauceac.com")))
    await session.execute(
        delete(LoginAttempt).where(LoginAttempt.email.like("auth-%@exauceac.com"))
    )


async def _close_auth_env(engine: Any, connection: Any, session: Any) -> None:
    """Purge puis libère session, connexion et moteur — **quoi qu'il arrive**.

    La purge des comptes de test peut lever (journal d'audit append-only, FK
    `RESTRICT`). Sans `AsyncExitStack`, la connexion asyncpg resterait
    rattachée à la boucle du test, puis serait ramassée par le GC après sa
    fermeture (`send` sur un socket mort, « connexion non checked-in »). Les
    erreurs de purge restent visibles : elles ne sont pas avalées.
    """
    async with AsyncExitStack() as stack:
        stack.push_async_callback(engine.dispose)
        stack.push_async_callback(connection.close)
        stack.push_async_callback(session.close)
        await session.rollback()
        await _purge_test_accounts(session)
        await session.commit()


@pytest.fixture(autouse=True)
def _reset_password_forgot_limiter() -> Iterator[None]:
    """Isole chaque test du compteur `password-forgot` (mémoire partagée)."""
    reset_password_forgot_limiter()
    yield
    reset_password_forgot_limiter()


@pytest.fixture()
async def auth_env() -> AsyncIterator[dict[str, Any]]:
    """Comptes de test + session SQL dédiée ; purge complète à la sortie."""
    engine, session = await connect_db_or_skip()
    connection = session.bind
    try:
        seeded_lang = (await session.execute(select(Language.code).limit(1))).first()
        if seeded_lang is None:
            skip_or_fail("base non semée : 'python -m app.cli.seed' d'abord")

        # Rôles manquants (base après migration seule).
        role_ids = dict((await session.execute(select(Role.code, Role.id))).all())
        for code, label in SEEDED_ROLES.items():
            if code not in role_ids:
                session.add(Role(code=code, label=label))
        await session.flush()
        role_ids = dict((await session.execute(select(Role.code, Role.id))).all())

        # Purge des comptes de test résiduels (crash précédent), puis création.
        await _purge_test_accounts(session)
        users: dict[str, Any] = {}
        for email, (role, password) in AUTH_USERS.items():
            user = User(
                email=email,
                display_name=f"Compte {email.split('@')[0]}",
                password_hash=auth_password_hash() if password else None,
                is_active=True,
                mfa_active=email in MFA_ENROLLED,
                mfa_secret=TOTP_SECRET if email in MFA_ENROLLED else None,
                must_reset_password=password is None,
                default_lang="fr",
            )
            session.add(user)
            await session.flush()
            session.add(UserRole(user_id=user.id, role_id=role_ids[role]))
            users[email] = user.id
        await session.commit()
        yield {"session": session, "users": users}
    finally:
        await _close_auth_env(engine, connection, session)


@pytest.fixture()
async def temp_page(auth_env: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
    """Page jetable (deux sections) pour les tests d'édition et publics.

    Créée directement en base (le contrat n'expose pas `POST /admin/pages`),
    puis supprimée avec ses traductions à la sortie. `pending_langs` permet
    aux tests de simuler une traduction non publiée.
    """
    session: AsyncSession = auth_env["session"]
    key = f"test-pages-{uuid.uuid4().hex[:8]}"
    page = Page(
        page_key=key,
        template="standard",
        is_in_nav=False,
        nav_position=None,
        is_system=False,
        status="draft",
        banners_pending=False,
        revision=0,
    )
    session.add(page)
    await session.flush()

    for lang in ("fr", "en"):
        data = {
            "title": f"Titre {lang}",
            "nav_label": f"Navigation {lang}",
            "intro": f"Intro {lang}",
            "seo_title": f"SEO {lang}",
            "seo_description": f"Description {lang}",
        }
        session.add(
            EntityTranslation(
                entity_type="page",
                entity_id=page.id,
                lang=lang,
                slug=f"{key}-{lang}",
                status="published",
                data=data,
                published_data=dict(data),
            )
        )

    section_ids: list[uuid.UUID] = []
    for position, code in ((1, "hero"), (2, "cta")):
        section = PageSection(
            page_id=page.id,
            section_type=code,
            source_key=f"{key}-{code}-{position}",
            position=position,
            is_active=True,
            config={},
        )
        session.add(section)
        await session.flush()
        section_ids.append(section.id)
        for lang in ("fr", "en"):
            data = {"title": f"Section {code} {lang}"}
            session.add(
                EntityTranslation(
                    entity_type="page_section",
                    entity_id=section.id,
                    lang=lang,
                    status="published",
                    data=data,
                    published_data=dict(data),
                )
            )
    await session.commit()

    yield {
        "id": page.id,
        "key": key,
        "section_ids": section_ids,
        "session": session,
    }

    current_sections = list(
        (
            await session.execute(select(PageSection.id).where(PageSection.page_id == page.id))
        ).scalars()
    )
    if current_sections:
        await session.execute(
            delete(EntityTranslation).where(
                EntityTranslation.entity_type == "page_section",
                EntityTranslation.entity_id.in_(current_sections),
            )
        )
    await session.execute(
        delete(EntityTranslation).where(
            EntityTranslation.entity_type == "page",
            EntityTranslation.entity_id == page.id,
        )
    )
    await session.execute(delete(Page).where(Page.id == page.id))
    await session.commit()
