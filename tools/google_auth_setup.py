"""
google_auth_setup.py — Einmaliger Google OAuth-Flow.

Oeffnet den Browser, du loggst dich ein und erlaubst den Zugriff.
Danach wird token.json im Projektordner gespeichert.

Usage:
    python tools/google_auth_setup.py
"""

import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
CREDENTIALS = ROOT / "credentials.json"
TOKEN = ROOT / "token.json"
SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]


def main():
    try:
        from google_auth_oauthlib.flow import InstalledAppFlow
    except ImportError:
        print("FEHLER: Bitte erst ausfuehren: pip install google-auth-oauthlib")
        return 1

    if not CREDENTIALS.exists():
        print(f"FEHLER: {CREDENTIALS} nicht gefunden.")
        return 1

    print("Browser oeffnet sich — mit Google einloggen und Zugriff erlauben...")
    flow = InstalledAppFlow.from_client_secrets_file(str(CREDENTIALS), SCOPES)
    creds = flow.run_local_server(port=0)

    TOKEN.write_text(creds.to_json(), encoding="utf-8")
    print(f"Fertig! token.json gespeichert unter: {TOKEN}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
