"""Jeton d'activation lu dans MailHog (dev/test uniquement).

Remplace l'appel HTTP direct du parcours Playwright par une commande soumise à
`app.core.dev_guard` : refus si `EXAUCE_ENV` n'est pas `dev`/`test`, si la base
n'est pas locale ou si MailHog n'est pas local / le service Compose.

La commande attend jusqu'à 30 s l'e-mail destiné à l'adresse demandée, puis
imprime le jeton d'activation trouvé dans le corps du message.

Usage :
    python -m app.cli.dev_mail_token fondateur@exauceac.com
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.request

from app.core.config import get_settings
from app.core.dev_guard import EXIT_REFUSED, DevGuardError, ensure_dev_command

EXIT_NOT_FOUND = 1
WAIT_SECONDS = 30.0
POLL_SECONDS = 0.5
TOKEN_PATTERN = re.compile(r"Jeton[^:]*:\s*(\S+)")


def decode_quoted_printable(body: str) -> str:
    """Décode le quoted-printable minimal renvoyé brut par MailHog."""
    body = re.sub(r"=\r?\n", "", body)
    return re.sub(
        r"=([0-9A-Fa-f]{2})",
        lambda match: chr(int(match.group(1), 16)),
        body,
    )


def _messages(url: str) -> list[dict]:
    with urllib.request.urlopen(url, timeout=5.0) as response:
        payload = json.loads(response.read().decode("utf-8"))
    return list(payload.get("items") or [])


def _token_for(messages: list[dict], email: str) -> str | None:
    target = email.lower()
    for item in messages:
        recipients = {
            f"{to.get('Mailbox', '')}@{to.get('Domain', '')}".lower()
            for to in (item.get("To") or [])
        }
        if target not in recipients:
            continue
        content = item.get("Content") or {}
        body = decode_quoted_printable(content.get("Body") or "")
        match = TOKEN_PATTERN.search(body)
        if match:
            return match.group(1)
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.cli.dev_mail_token",
        description="Attend et affiche le jeton d'activation reçu dans MailHog.",
    )
    parser.add_argument("email", help="e-mail du destinataire")
    args = parser.parse_args(argv)

    try:
        ensure_dev_command(mail=True)
    except DevGuardError as exc:
        print(f"refusé : {exc}", file=sys.stderr)
        return EXIT_REFUSED

    settings = get_settings()
    url = f"http://{settings.mailhog_host}:{settings.mailhog_http_port}/api/v2/messages?limit=100"
    deadline = time.monotonic() + WAIT_SECONDS
    while time.monotonic() < deadline:
        try:
            token = _token_for(_messages(url), args.email)
        except (urllib.error.URLError, json.JSONDecodeError) as exc:
            print(f"MailHog injoignable ({url}) : {exc}", file=sys.stderr)
            return EXIT_NOT_FOUND
        if token:
            print(token)
            return 0
        time.sleep(POLL_SECONDS)

    print(f"aucun e-mail d'invitation pour {args.email}", file=sys.stderr)
    return EXIT_NOT_FOUND


if __name__ == "__main__":
    raise SystemExit(main())
