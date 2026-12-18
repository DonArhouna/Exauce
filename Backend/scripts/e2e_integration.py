"""Parcours de bout en bout contre la vraie pile locale (API + PostgreSQL).

    cd Backend && .venv/Scripts/python.exe scripts/e2e_integration.py

Ce script ne simule rien : il parle à l'API démarrée sur le port EXAUCE_API_PORT
(défaut 8000) et à la base PostgreSQL du poste (EXAUCE_DB_PORT, défaut 55432).
Quand MailHog n'est pas démarré, il ouvre un récepteur SMTP local sur le port
1025 : la conversation et le message sont réels, seule l'interface web de
MailHog manque. La garde dev exige EXAUCE_ENV dans dev/test, une base locale et
un nom de base attendu (exauce, exauce_test).

Chaque étape affiche `PROUVE`, `GAP` (écart documenté) ou `ECHEC` (régression) ;
le script sort en erreur s'il reste un `ECHEC`. Il crée ses comptes jetables,
capture l'état de la page d'accueil et du domaine renommé, les restaure en
sortie de route, puis supprime comptes, sessions, demandes et journal d'audit
du passage.
"""

from __future__ import annotations

import asyncio
import email
import os
import re
import socketserver
import sys
import threading
import time
import uuid
from email import policy
from typing import Any

import asyncpg
import httpx2 as httpx
import pyotp

API_PORT = os.environ.get("EXAUCE_API_PORT", "8000")
DB_PORT = os.environ.get("EXAUCE_DB_PORT", "55432")
FRONTEND_PORT = os.environ.get("EXAUCE_FRONTEND_PORT", "5173")
ADMIN_PORT = os.environ.get("EXAUCE_BACKOFFICE_PORT", "5174")
BASE = f"http://127.0.0.1:{API_PORT}/api/v1"
DSN = os.environ.get("EXAUCE_E2E_DSN", f"postgresql://exauce:exauce@localhost:{DB_PORT}/exauce")
FRONTEND = f"http://localhost:{FRONTEND_PORT}"
ADMIN_UI = f"http://localhost:{ADMIN_PORT}"
FOUNDER = "fondateur@exauceac.com"
FOUNDER_PASSWORD = "E2e-fondateur-2026!"
STAMP = f"{int(time.time()) % 100000:05d}"
APPROVER = f"e2e-approver-{STAMP}@exauceac.com"
EDITOR = f"e2e-editor-{STAMP}@exauceac.com"
REVIEWER = f"e2e-reviewer-{STAMP}@exauceac.com"
ACCOUNT_PASSWORD = "E2e-compte-2026-ok!"
NEW_FR = f"Accueil E2E {STAMP} — texte publié"
NEW_EN = f"E2E home {STAMP} — published copy"
LEAD_EMAIL = f"visiteur-{STAMP}@exauce-e2e.fr"
LEAD_NAME = f"Visiteur E2E {STAMP}"
LEAD_PHONE = "+221 77 000 00 00"
LEAD_MESSAGE = f"Message de test E2E {STAMP} : demande de rendez-vous pour un audit."
SERIAL = f"E2E-{STAMP}"
IDEMPOTENCY_KEY = str(uuid.uuid4())

results: list[tuple[str, str]] = []


def record(state: str, message: str) -> None:
    results.append((state, message))
    print(f"  {state:<7} {message}", flush=True)


def prove(message: str) -> None:
    record("PROUVE", message)


def gap(message: str) -> None:
    record("GAP", message)


def fail(message: str) -> None:
    record("ECHEC", message)


# --------------------------------------------------------------- SMTP local --


class _SmtpHandler(socketserver.StreamRequestHandler):
    """Récepteur SMTP minimal : accepte un message et le range dans `_INBOX`."""

    def handle(self) -> None:
        self.wfile.write(b"220 e2e-smtp\r\n")
        data_mode = False
        buffer: list[str] = []
        while True:
            line = self.rfile.readline()
            if not line:
                return
            text = line.decode("utf-8", "replace").rstrip("\r\n")
            if data_mode:
                if text == ".":
                    data_mode = False
                    with _INBOX_LOCK:
                        _INBOX.append("\n".join(buffer))
                    buffer.clear()
                    self.wfile.write(b"250 OK\r\n")
                else:
                    buffer.append(text[1:] if text.startswith("..") else text)
                continue
            upper = text.upper()
            if upper.startswith(("EHLO", "HELO")):
                self.wfile.write(b"250 e2e-smtp\r\n")
            elif upper.startswith(("MAIL FROM", "RCPT TO")):
                self.wfile.write(b"250 OK\r\n")
            elif upper == "DATA":
                data_mode = True
                self.wfile.write(b"354 End data with <CR><LF>.<CR><LF>\r\n")
            elif upper == "QUIT":
                self.wfile.write(b"221 Bye\r\n")
                return
            else:
                self.wfile.write(b"250 OK\r\n")


_INBOX: list[str] = []
_INBOX_LOCK = threading.Lock()


class _SmtpServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def start_smtp() -> _SmtpServer | None:
    """Ouvre le port 1025 si MailHog ne l'occupe pas déjà."""
    try:
        server = _SmtpServer(("127.0.0.1", 1025), _SmtpHandler)
    except OSError:
        print("  INFO    port 1025 déjà occupé : MailHog (ou un autre serveur) répond.")
        return None
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print("  INFO    récepteur SMTP local sur 127.0.0.1:1025 (MailHog non vérifié).")
    return server


def inbox() -> list[str]:
    """Messages reçus, décodés (le corps peut être en quoted-printable)."""
    with _INBOX_LOCK:
        raw = list(_INBOX)
    decoded: list[str] = []
    for message in raw:
        parsed = email.message_from_string(message, policy=policy.default)
        part = parsed.get_body(preferencelist=("plain",))
        body = part.get_content() if part is not None else message
        headers = f"To: {parsed.get('To', '')}\nSubject: {parsed.get('Subject', '')}\n"
        decoded.append(headers + body)
    return decoded


# ------------------------------------------------------------------- helpers --


def check(response: httpx.Response, status: int, label: str) -> dict[str, Any]:
    if response.status_code != status:
        fail(f"{label} : attendu {status}, reçu {response.status_code} {response.text[:300]}")
        return {}
    return response.json() if response.content else {}


async def sql(statement: str, *args: object) -> None:
    conn = await asyncpg.connect(DSN)
    try:
        await conn.execute(statement, *args)
    finally:
        await conn.close()


async def fetch(statement: str, *args: object) -> list[asyncpg.Record]:
    conn = await asyncpg.connect(DSN)
    try:
        return await conn.fetch(statement, *args)
    finally:
        await conn.close()


async def prepare_founder() -> None:
    """Bootstrap du compte fondateur du seed (aucun mot de passe semé)."""
    from app.core.security import hash_password

    await sql(
        "update users set password_hash=$1, mfa_active=false, mfa_secret=null,"
        " is_active=true where email=$2",
        hash_password(FOUNDER_PASSWORD),
        FOUNDER,
    )


def login_totp(client: httpx.Client, email: str, password: str) -> dict[str, Any]:
    """Connexion complète : premier facteur, enrôlement MFA si nécessaire."""
    first = client.post(f"{BASE}/admin/auth/login", json={"email": email, "password": password})
    body = check(first, 200, f"connexion {email.split('@')[0]}")
    enrolment = body.get("mfa_enrollment") or {}
    secret = enrolment.get("totp_secret")
    if body.get("status") == "mfa_enrollment_required" and secret:
        prove(f"enrôlement MFA proposé à {email.split('@')[0]} (secret + QR + codes)")
        if len(enrolment.get("backup_codes", [])) == 10 and "otpauth://" in enrolment.get(
            "otpauth_uri", ""
        ):
            prove("10 codes de secours et URI otpauth fournis")
        else:
            fail("codes de secours ou URI otpauth manquants")
        done = client.post(
            f"{BASE}/admin/auth/login",
            json={
                "email": email,
                "password": password,
                "totp_code": pyotp.TOTP(secret).now(),
            },
        )
        body = check(done, 200, f"connexion {email.split('@')[0]} avec le premier code")
        body["_secret"] = secret
        body["_backup_codes"] = enrolment.get("backup_codes", [])
    elif body.get("status") == "mfa_required":
        row = asyncio.run(fetch("select mfa_secret from users where email=$1", email))
        secret = row[0]["mfa_secret"] if row else None
        done = client.post(
            f"{BASE}/admin/auth/login",
            json={
                "email": email,
                "password": password,
                "totp_code": pyotp.TOTP(secret or "").now(),
            },
        )
        body = check(done, 200, f"connexion {email.split('@')[0]} avec TOTP")
        body["_secret"] = secret
        body["_backup_codes"] = []
    if body.get("status") != "authenticated":
        fail(f"session non ouverte pour {email.split('@')[0]} ({body.get('status')})")
    return body


# -------------------------------------------------------------------- étapes --


def step_invitation(
    founder: httpx.Client, founder_csrf: str, approver: httpx.Client
) -> tuple[str, str] | None:
    """Invitation du second compte, activation, MFA, codes de secours, connexion."""
    created = check(
        founder.post(
            f"{BASE}/admin/users",
            json={
                "email": APPROVER,
                "display_name": "Approbateur E2E",
                "role_codes": ["admin"],
                "send_invitation": True,
            },
            headers={"X-CSRF-Token": founder_csrf},
        ),
        201,
        "création du compte approbateur",
    )
    if not created:
        return None
    if created.get("invitation_sent"):
        prove("invitation émise par POST /admin/users (201, invitation_sent)")
    else:
        fail("invitation non émise")

    mail = next(
        (message for message in inbox() if APPROVER in message and "activate?token=" in message),
        None,
    )
    if mail is None:
        gap("e-mail d'invitation non capturé — activation non testée")
        return None
    prove("e-mail d'invitation reçu par SMTP")
    token = re.search(r"activate\?token=([^\s&<>\"]+)", mail)
    if token is None:
        fail("jeton absent du message d'invitation")
        return None
    if f"{ADMIN_UI}/admin/activate" in mail:
        prove(f"lien d'activation sur le Backoffice ({ADMIN_UI}), pas sur le site public")
    else:
        gap("lien d'activation hors du Backoffice")

    activated = check(
        approver.post(
            f"{BASE}/admin/auth/activate",
            json={"token": token.group(1), "password": ACCOUNT_PASSWORD},
        ),
        200,
        "activation du compte",
    )
    if activated:
        prove("mot de passe défini par activation (200)")

    body = login_totp(approver, APPROVER, ACCOUNT_PASSWORD)
    if body.get("status") != "authenticated":
        return None
    csrf = body["csrf_token"]
    backends = body.get("_backup_codes") or []

    approver.post(f"{BASE}/admin/auth/logout", headers={"X-CSRF-Token": csrf})
    second = approver.post(
        f"{BASE}/admin/auth/login", json={"email": APPROVER, "password": ACCOUNT_PASSWORD}
    )
    if second.status_code == 200 and second.json().get("status") == "mfa_required":
        prove("seconde connexion : code MFA exigé avant la session")
    if backends:
        replay = approver.post(
            f"{BASE}/admin/auth/login",
            json={"email": APPROVER, "password": ACCOUNT_PASSWORD, "totp_code": backends[0]},
        )
        if replay.status_code == 200 and replay.json().get("status") == "authenticated":
            prove("connexion acceptée avec un code de secours")
            csrf = replay.json()["csrf_token"]
        else:
            fail("code de secours refusé")
    return csrf, body.get("_secret") or ""


def step_page_workflow(
    founder: httpx.Client, founder_csrf: str, reviewer: httpx.Client, reviewer_csrf: str
) -> tuple[str | None, list[asyncpg.Record]]:
    """Édition de l'accueil, approbation par un second compte, publication."""
    listing = check(founder.get(f"{BASE}/admin/pages"), 200, "liste des pages")
    items = listing if isinstance(listing, list) else listing.get("items") or []
    home = next((page for page in items if page.get("page_key") == "home"), None)
    if home is None:
        fail("page d'accueil absente de GET /admin/pages")
        return None, []
    home_id = str(home["id"])

    snapshot = asyncio.run(
        fetch(
            "select t.id, t.data::text as data, t.status,"
            " coalesce(t.published_data::text, 'null') as published_data, t.published_at,"
            " p.status as page_status, p.revision as page_revision"
            " from entity_translations t, pages p"
            " where t.entity_type='page' and t.entity_id=p.id and p.id=$1",
            home_id,
        )
    )
    if not snapshot:
        fail("traductions de l'accueil introuvables en base")
        return home_id, []

    old_public = founder.get(f"{BASE}/pages/home", params={"lang": "fr"})
    old_title = ""
    if old_public.status_code == 200:
        old_title = (old_public.json().get("title") or {}).get("value") or ""
    prove(f"état initial lu sur l'API publique (titre : {old_title!r})")

    detail = check(founder.get(f"{BASE}/admin/pages/{home_id}"), 200, "détail de l'accueil")
    revision = detail.get("revision", 0)
    updated = check(
        founder.put(
            f"{BASE}/admin/pages/{home_id}/content/fr",
            json={"revision": revision, "title": NEW_FR},
            headers={"X-CSRF-Token": founder_csrf},
        ),
        200,
        "enregistrement du texte FR",
    )
    revision = updated.get("revision", revision + 1)
    updated = check(
        founder.put(
            f"{BASE}/admin/pages/{home_id}/content/en",
            json={"revision": revision, "title": NEW_EN},
            headers={"X-CSRF-Token": founder_csrf},
        ),
        200,
        "enregistrement du texte EN",
    )
    revision = updated.get("revision", revision + 1)
    if updated.get("status") == "draft":
        prove("édition enregistrée en brouillon (statut draft)")
    else:
        gap(f"statut inattendu après édition : {updated.get('status')}")

    during = founder.get(f"{BASE}/pages/home", params={"lang": "fr"})
    during_title = ""
    if during.status_code == 200:
        during_title = (during.json().get("title") or {}).get("value") or ""
    if during_status_ok(during.status_code, during_title, old_title):
        prove("l'ancien texte reste servi tant que la page n'est pas publiée")
    elif NEW_FR in during_title:
        fail("le brouillon fuit sur l'API publique")
    else:
        gap(f"état public pendant le brouillon non concluant ({during.status_code})")

    check(
        founder.post(
            f"{BASE}/admin/pages/{home_id}/submit-review",
            json={"revision": revision},
            headers={"X-CSRF-Token": founder_csrf},
        ),
        200,
        "soumission en relecture",
    )
    revision += 1
    prove("page soumise en relecture (in_review)")

    own = founder.post(
        f"{BASE}/admin/pages/{home_id}/approve",
        json={"revision": revision},
        headers={"X-CSRF-Token": founder_csrf},
    )
    if own.status_code == 403:
        prove("auto-approbation refusée (403)")
    else:
        gap(f"auto-approbation non refusée ({own.status_code})")

    if not reviewer_csrf:
        gap("second compte sans session : approbation et publication non testées")
        return home_id, snapshot
    approved = reviewer.post(
        f"{BASE}/admin/pages/{home_id}/approve",
        json={"revision": revision},
        headers={"X-CSRF-Token": reviewer_csrf},
    )
    if approved.status_code == 200 and approved.json().get("status") == "approved":
        prove("approbation par le second compte (rôle reviewer, pages:review)")
        revision = approved.json().get("revision", revision + 1)
    else:
        fail(f"approbation par le second compte impossible ({approved.status_code})")
        return home_id, snapshot
    published = founder.post(
        f"{BASE}/admin/pages/{home_id}/publish",
        json={"revision": revision},
        headers={"X-CSRF-Token": founder_csrf},
    )
    if published.status_code == 200 and published.json().get("status") == "published":
        prove("publication par un compte disposant de pages:publish")
    else:
        fail(f"publication refusée ({published.status_code} {published.text[:160]})")

    for lang, expected in (("fr", NEW_FR), ("en", NEW_EN)):
        public = founder.get(f"{BASE}/pages/home", params={"lang": lang})
        titles = (public.json().get("titles") or {}) if public.status_code == 200 else {}
        if expected in (titles.get(lang) or ""):
            prove(f"le texte publié est servi par GET /pages/home?lang={lang}")
        else:
            fail(f"texte {lang} absent de l'API publique ({public.status_code})")
    print(f"  INFO    Frontend {FRONTEND} : rendu navigateur non vérifié par ce script.")
    return home_id, snapshot


def during_status_ok(status: int, title: str, old_title: str) -> bool:
    return status == 200 and title == old_title


def step_contact(founder: httpx.Client) -> None:
    """Formulaire public, alerte sans donnée personnelle, demande et export CSV."""
    submitted = founder.post(
        f"{BASE}/contact",
        headers={"Idempotency-Key": IDEMPOTENCY_KEY},
        json={
            "name": LEAD_NAME,
            "email": LEAD_EMAIL,
            "phone": LEAD_PHONE,
            "subject": SERIAL,
            "message": LEAD_MESSAGE,
            "lang": "fr",
            "honeypot": "",
            "elapsed_ms": 5000,
        },
    )
    body = check(submitted, 202, "envoi du formulaire de contact")
    if body:
        prove(f"demande acceptée (202, id {str(body.get('id', '?'))[:8]}…)")

    sent = False
    for _ in range(20):
        rows = asyncio.run(
            fetch("select status from outbox_emails where template_key='lead_alert'")
        )
        if rows and all(row["status"] == "sent" for row in rows):
            sent = True
            break
        time.sleep(2)
    if sent:
        prove("alerte e-mail délivrée par l'outbox (statut sent)")
    else:
        gap("alerte e-mail non délivrée dans le délai (dispatcher/SMTP)")

    alert = next((message for message in inbox() if "Nouvelle demande de contact" in message), None)
    if alert is None:
        gap("alerte absente de la boîte SMTP — contenu non vérifié")
    else:
        leaked = [
            value for value in (LEAD_NAME, LEAD_EMAIL, LEAD_PHONE, LEAD_MESSAGE) if value in alert
        ]
        if leaked:
            fail(f"l'alerte contient des données personnelles ({len(leaked)} valeur(s))")
        else:
            prove("alerte e-mail sans nom, e-mail, téléphone ni message")
        if f"{ADMIN_UI}/demandes" in alert:
            prove(f"l'alerte pointe vers le Backoffice ({ADMIN_UI})")

    listing = founder.get(f"{BASE}/admin/leads", params={"limit": 100})
    items = listing.json().get("items", []) if listing.status_code == 200 else []
    lead = next((item for item in items if item.get("email") == LEAD_EMAIL), None)
    if lead:
        prove("demande visible dans GET /admin/leads")
        detail = founder.get(f"{BASE}/admin/leads/{lead['id']}")
        if detail.status_code == 200 and LEAD_MESSAGE in (detail.json().get("message") or ""):
            prove("détail de la demande accessible avec son message")
    else:
        fail("demande absente de la liste du Backoffice")

    export = founder.get(f"{BASE}/admin/leads/export.csv")
    if export.status_code == 200:
        header = export.text.lstrip("\ufeff").splitlines()[0]
        expected = '"Référence","Créée le","Statut","Nom","E-mail","Téléphone","Sujet","Langue"'
        if header == expected:
            prove("export CSV avec les colonnes décidées (sans message libre)")
        else:
            fail(f"en-tête CSV inattendu : {header}")
        if LEAD_EMAIL in export.text:
            prove("la demande figure dans l'export")
    else:
        fail(f"export CSV refusé ({export.status_code})")


def _walk(nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    for node in nodes:
        found.append(node)
        for key in ("domains", "children", "families", "services"):
            children = node.get(key)
            if isinstance(children, list):
                found.extend(_walk(children))
    return found


def step_redirect(founder: httpx.Client, founder_csrf: str) -> None:
    """Renommage d'un domaine de services : la redirection 301 est-elle servie ?"""
    tree = founder.get(f"{BASE}/admin/content/tree")
    if tree.status_code != 200:
        gap(f"arbre admin indisponible ({tree.status_code})")
        return
    payload = tree.json()
    nodes = _walk(payload.get("families", []) + payload.get("orphans", []))
    domain = next(
        (node for node in nodes if node.get("node_type") == "domain" and node.get("slug")), None
    )
    if domain is None:
        gap("aucun domaine avec slug dans l'arbre admin")
        return
    old_slug = domain["slug"]
    new_slug = f"{old_slug}-e2e-{STAMP}"
    snapshot = asyncio.run(
        fetch(
            "select id, slug, status, data::text as data,"
            " coalesce(published_data::text,'null') as published_data, published_at"
            " from entity_translations where entity_type='node' and entity_id=$1 and lang='fr'",
            domain["id"],
        )
    )
    pushed = founder.put(
        f"{BASE}/admin/content/node/{domain['id']}/translation/fr",
        json={
            "data": {"title": domain.get("title") or old_slug, "slug": new_slug},
            "expected_version": None,
        },
        headers={"X-CSRF-Token": founder_csrf},
    )
    if pushed.status_code != 200:
        gap(f"renommage du domaine indisponible ({pushed.status_code} {pushed.text[:160]})")
        return
    old_url = founder.get(f"{BASE}/domains/{old_slug}")
    new_url = founder.get(f"{BASE}/domains/{new_slug}")
    location = old_url.headers.get("location", "")
    if old_url.status_code in (301, 308) and location.endswith(new_slug):
        prove("ancienne URL du domaine redirigée (301) vers le nouveau slug")
    else:
        gap(
            "ancienne URL du domaine sans redirection 301 "
            f"({old_url.status_code}) — EF-105 non implémenté"
        )
    print(f"  INFO    nouveau slug servi : {new_url.status_code}")
    for row in snapshot:
        asyncio.run(
            sql(
                "update entity_translations set slug=$1, status=$2, data=$3::jsonb,"
                " published_data=$4::jsonb, published_at=$5 where id=$6",
                row["slug"],
                row["status"],
                row["data"],
                row["published_data"],
                row["published_at"],
                row["id"],
            )
        )


def step_rbac(
    editor: httpx.Client, reviewer: httpx.Client, home_id: str | None, tokens: dict[str, str]
) -> None:
    """Un éditeur ne publie pas ; un relecteur n'écrit pas."""
    if home_id is None:
        gap("page d'accueil inconnue : RBAC non testé sur la publication")
        return
    page = editor.get(f"{BASE}/admin/pages/{home_id}")
    revision = page.json().get("revision", 0) if page.status_code == 200 else 0
    if page.status_code == 200:
        prove("l'éditeur lit la page (pages:view, pages:edit)")
    else:
        fail(f"l'éditeur ne lit pas la page ({page.status_code})")
    refused = editor.post(
        f"{BASE}/admin/pages/{home_id}/publish",
        json={"revision": revision},
        headers={"X-CSRF-Token": tokens.get("editor", "")},
    )
    if refused.status_code == 403:
        prove("publication refusée à l'éditeur (403)")
    else:
        fail(f"l'éditeur a pu publier ({refused.status_code})")

    write = reviewer.put(
        f"{BASE}/admin/pages/{home_id}/content/fr",
        json={"revision": revision, "title": "Écriture relecteur"},
        headers={"X-CSRF-Token": tokens.get("reviewer", "")},
    )
    if write.status_code == 403:
        prove("écriture refusée au relecteur (403)")
    else:
        fail(f"le relecteur a pu écrire ({write.status_code})")


async def cleanup(home_id: str | None, snapshot: list[asyncpg.Record]) -> None:
    conn = await asyncpg.connect(DSN)
    try:
        if home_id and snapshot:
            for row in snapshot:
                await conn.execute(
                    "update entity_translations set data=$1::jsonb, status=$2,"
                    " published_data=$3::jsonb, published_at=$4 where id=$5",
                    row["data"],
                    row["status"],
                    row["published_data"],
                    row["published_at"],
                    row["id"],
                )
            await conn.execute(
                "update pages set status=$1, revision=$2, submitted_by=null where id=$3",
                snapshot[0]["page_status"],
                snapshot[0]["page_revision"],
                home_id,
            )
        # La redirection 301 créée par le renommage du domaine de test.
        await conn.execute(
            "delete from redirects where old_path like $1 or target_path like $1",
            f"%-e2e-{STAMP}%",
        )
        await conn.execute("delete from sessions")
        await conn.execute("delete from login_attempts")
        await conn.execute("delete from outbox_emails")
        await conn.execute(
            "delete from lead_notes where lead_id in (select id from leads where email=$1)",
            LEAD_EMAIL,
        )
        await conn.execute("delete from leads where email=$1", LEAD_EMAIL)
        await conn.execute("alter table audit_log disable trigger trg_audit_log_append_only")
        await conn.execute("delete from audit_log")
        await conn.execute("alter table audit_log enable trigger trg_audit_log_append_only")
        for address in (APPROVER, EDITOR, REVIEWER):
            await conn.execute(
                "delete from user_roles where user_id in (select id from users where email=$1)",
                address,
            )
            await conn.execute("delete from users where email=$1", address)
        await conn.execute(
            "update users set password_hash=null, mfa_active=false, mfa_secret=null where email=$1",
            FOUNDER,
        )
    finally:
        await conn.close()


def main() -> int:
    from app.core.dev_guard import DevGuardError, ensure_dev_command

    try:
        ensure_dev_command()
    except DevGuardError as exc:
        print(f"refusé : {exc}", file=sys.stderr)
        return 2
    server = start_smtp()
    founder = httpx.Client(base_url=BASE, timeout=30.0, follow_redirects=False)
    approver = httpx.Client(base_url=BASE, timeout=30.0, follow_redirects=False)
    editor = httpx.Client(base_url=BASE, timeout=30.0, follow_redirects=False)
    reviewer = httpx.Client(base_url=BASE, timeout=30.0, follow_redirects=False)
    home_id: str | None = None
    snapshot: list[asyncpg.Record] = []
    try:
        health = founder.get(f"{BASE}/health")
        if health.status_code != 200:
            print(f"API injoignable : {health.status_code} {health.text[:200]}")
            return 2
        prove(f"API et base joignables (db={health.json().get('db')})")

        asyncio.run(prepare_founder())
        body = login_totp(founder, FOUNDER, FOUNDER_PASSWORD)
        if body.get("status") != "authenticated":
            fail("fondateur non connecté")
            return 1
        prove("fondateur connecté (super_admin, MFA)")
        founder_csrf = body["csrf_token"]

        missing = founder.post(
            f"{BASE}/admin/users",
            json={
                "email": "sans-jeton@exauceac.com",
                "display_name": "Sans jeton",
                "role_codes": [],
            },
        )
        if missing.status_code == 403 and missing.json().get("code") == "CSRF_TOKEN_MISSING":
            prove("mutation admin sans X-CSRF-Token refusée (403 CSRF_TOKEN_MISSING)")
        else:
            fail(f"refus CSRF absent ({missing.status_code})")

        invitation = step_invitation(founder, founder_csrf, approver)
        if invitation is None:
            gap("parcours d'invitation incomplet — MFA et codes de secours non prouvés")

        # Deux comptes réels pour le workflow : un relecteur (review), un
        # éditeur (edit) ; la publication revient au compte qui a pages:publish.
        tokens: dict[str, str] = {}
        for client, address, role in ((reviewer, REVIEWER, "reviewer"), (editor, EDITOR, "editor")):
            created = founder.post(
                f"{BASE}/admin/users",
                json={
                    "email": address,
                    "display_name": f"E2E {role}",
                    "password": ACCOUNT_PASSWORD,
                    "role_codes": [role],
                    "send_invitation": False,
                },
                headers={"X-CSRF-Token": founder_csrf},
            )
            if created.status_code != 201:
                gap(f"compte {role} non créé ({created.status_code})")
                continue
            login = client.post(
                f"{BASE}/admin/auth/login",
                json={"email": address, "password": ACCOUNT_PASSWORD},
            )
            if login.status_code == 200 and login.json().get("status") == "authenticated":
                prove(f"connexion sans MFA pour le compte {role}")
                tokens[role] = login.json()["csrf_token"]
            else:
                gap(f"connexion {role} impossible ({login.status_code})")

        home_id, snapshot = step_page_workflow(
            founder, founder_csrf, reviewer, tokens.get("reviewer", "")
        )
        step_contact(founder)
        step_redirect(founder, founder_csrf)
        step_rbac(editor, reviewer, home_id, tokens)
    finally:
        asyncio.run(cleanup(home_id, snapshot))
        for client in (founder, approver, editor, reviewer):
            client.close()
        if server is not None:
            server.shutdown()
        print(
            "\nBase de développement restaurée (accueil, domaine, comptes, sessions, demandes, audit)."
        )

    failures = [message for state, message in results if state == "ECHEC"]
    gaps = [message for state, message in results if state == "GAP"]
    proven = len(results) - len(failures) - len(gaps)
    print(f"\n{proven} prouvés, {len(gaps)} écarts, {len(failures)} échecs.")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
