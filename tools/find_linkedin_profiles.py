"""
find_linkedin_profiles.py — Taeglich 5 echte LinkedIn-Profile via Google Custom Search finden.

Sucht oeffentliche LinkedIn-Profile mit site:linkedin.com/in/ und schreibt sie
mit einer fertigen DM-Nachricht in den Google Sheets Outreach-Tracker.

Kein LinkedIn-Account noetig. Kostenlos bis 100 Queries/Tag.

Setup (einmalig):
    1. cse.google.com → "Neue Suchmaschine" → Sites: linkedin.com → ID kopieren
    2. console.cloud.google.com → "Custom Search JSON API" aktivieren → API Key
    3. Beides in .env eintragen als GOOGLE_CSE_API_KEY und GOOGLE_CSE_ID

Usage:
    python tools/find_linkedin_profiles.py
    python tools/find_linkedin_profiles.py --dry-run
"""

import sys
import re
import json
import argparse
from datetime import datetime
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).parent.parent))
from tools.utils import load_env, get_env
from tools.sheet_config import get_linkedin_targets

MAX_PROFILES = 5
CSE_ENDPOINT = "https://www.googleapis.com/customsearch/v1"


def _build_query(target: dict) -> str:
    """Baut den Google-Suchquery fuer einen LinkedIn-Zielgruppen-Typ."""
    typ = target["type"]
    hint = target.get("hint", "")

    # Extrahiere ersten Suchbegriff aus dem Hint
    # Hint hat Format: "Suche nach 'Begriff1', 'Begriff2', ..."
    terms = re.findall(r"'([^']+)'", hint)
    if terms:
        primary = terms[0]
    else:
        primary = typ

    return f'site:linkedin.com/in/ "{primary}" "Deutschland" OR "Oesterreich" OR "Schweiz"'


def _parse_profile(item: dict) -> dict | None:
    """Parst ein Google-Suchergebnis zu einem LinkedIn-Profil."""
    link = item.get("link", "")
    if "linkedin.com/in/" not in link:
        return None

    title = item.get("title", "")
    snippet = item.get("snippet", "")

    # Name: "Max Mustermann - Jobtitel | LinkedIn" → "Max Mustermann"
    name = title
    for sep in [" - ", " | ", " – "]:
        if sep in name:
            name = name.split(sep)[0].strip()
            break

    # Jobtitel: erster Teil des Snippets
    jobtitel = snippet.split("·")[1].strip() if "·" in snippet else snippet[:80].strip()

    return {
        "name": name,
        "platform": "LinkedIn",
        "subscribers": "",
        "email": "",
        "channel_url": link,
        "jobtitel": jobtitel,
    }


def find_linkedin_profiles(api_key: str, cse_id: str, target: dict) -> list[dict]:
    """Sucht LinkedIn-Profile via Google Custom Search."""
    query = _build_query(target)
    print(f"Google-Suche: {query}")

    params = {
        "key": api_key,
        "cx": cse_id,
        "q": query,
        "num": 10,
    }

    try:
        response = requests.get(CSE_ENDPOINT, params=params, timeout=15)
        response.raise_for_status()
        data = response.json()
    except requests.exceptions.RequestException as e:
        print(f"FEHLER bei Google-Suche: {e}")
        return []
    except json.JSONDecodeError:
        print("FEHLER: Ungueltige Antwort von Google CSE")
        return []

    if "error" in data:
        print(f"Google CSE Fehler: {data['error'].get('message', 'Unbekannt')}")
        return []

    items = data.get("items", [])
    if not items:
        print("Keine Ergebnisse gefunden.")
        return []

    profiles = []
    seen_urls = set()

    for item in items:
        if len(profiles) >= MAX_PROFILES:
            break
        profile = _parse_profile(item)
        if profile and profile["channel_url"] not in seen_urls:
            seen_urls.add(profile["channel_url"])
            profiles.append(profile)

    return profiles


def main():
    parser = argparse.ArgumentParser(description="Taeglich 5 LinkedIn-Profile finden")
    parser.add_argument("--dry-run", action="store_true",
                        help="Zielgruppe anzeigen ohne API-Calls")
    args = parser.parse_args()

    load_env()

    today = datetime.now()
    date_str = today.strftime("%d.%m.%Y")
    weekday = today.weekday()

    target_types = get_linkedin_targets()
    target = target_types[weekday % len(target_types)]

    if args.dry_run:
        print(f"\n[DRY RUN] Zielgruppe heute ({date_str}): {target['type']}")
        print(f"Beschreibung: {target['description']}")
        print(f"Suchquery wuerde sein: {_build_query(target)}")
        return 0

    try:
        api_key = get_env("GOOGLE_CSE_API_KEY")
        cse_id = get_env("GOOGLE_CSE_ID")
    except EnvironmentError:
        print("GOOGLE_CSE_API_KEY oder GOOGLE_CSE_ID fehlen in .env.")
        print("Anleitung:")
        print("  1. cse.google.com → Neue Suchmaschine → Sites: linkedin.com → ID kopieren")
        print("  2. console.cloud.google.com → Custom Search JSON API aktivieren → API Key")
        print("  3. Beides in .env eintragen")
        return 0

    print(f"\nSuche LinkedIn-Profile fuer: {target['type']} ({date_str})")
    profiles = find_linkedin_profiles(api_key, cse_id, target)

    if not profiles:
        print("Keine Profile gefunden.")
        return 0

    print(f"\n{len(profiles)} Profile gefunden:")
    for p in profiles:
        print(f"  {p['name']} — {p['jobtitel']}")
        print(f"  {p['channel_url']}")

    from tools.influencer_tracker import add_creators_to_sheet, generate_outreach_message
    print("\nGeneriere Nachrichten...")
    for p in profiles:
        p["message"] = generate_outreach_message(p)

    added = add_creators_to_sheet(profiles)
    print(f"\n{added} neue LinkedIn-Profile ins Sheet eingetragen "
          f"({len(profiles) - added} bereits vorhanden).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
