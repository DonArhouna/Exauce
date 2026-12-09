"""Vidage de MailHog (dev/test uniquement).

Remplace la purge HTTP directe du parcours Playwright par une commande
soumise à `app.core.dev_guard` : refus si `EXAUCE_ENV` n'est pas `dev`/`test`,
si la base n'est pas locale ou si MailHog n'est pas local / le service Compose.

Usage :
    python -m app.cli.dev_clear_mail
"""

from __future__ import annotations

import argparse
import sys
import urllib.error
import urllib.request

from app.core.config import get_settings
from app.core.dev_guard import EXIT_REFUSED, DevGuardError, ensure_dev_command


def _purge(url: str) -> int:
    request = urllib.request.Request(url, method="DELETE")
    try:
        with urllib.request.urlopen(request, timeout=5.0) as response:
            return int(response.status)
    except urllib.error.URLError as exc:
        print(f"MailHog injoignable ({url}) : {exc}", file=sys.stderr)
        return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.cli.dev_clear_mail",
        description="Vide la boîte MailHog de développement.",
    )
    parser.parse_args(argv)

    try:
        ensure_dev_command(mail=True)
    except DevGuardError as exc:
        print(f"refusé : {exc}", file=sys.stderr)
        return EXIT_REFUSED

    settings = get_settings()
    url = f"http://{settings.mailhog_host}:{settings.mailhog_http_port}/api/v1/messages"
    status = _purge(url)
    if status >= 400:
        print(f"MailHog a refusé la purge (HTTP {status})", file=sys.stderr)
        return 1
    print(f"MailHog vidé ({url})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
