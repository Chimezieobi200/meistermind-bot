# -*- coding: utf-8 -*-
"""
setup_google_cse.py - Google Custom Search Engine Setup-Assistent.

Oeffnet automatisch die richtigen Browser-Seiten und schreibt
GOOGLE_CSE_API_KEY und GOOGLE_CSE_ID direkt in .env.

Usage:
    python tools/setup_google_cse.py
    python tools/setup_google_cse.py --test   # Nur bestehende Konfiguration testen
"""

import sys
import os
import re
import time
import webbrowser
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

sys.path.insert(0, str(Path(__file__).parent.parent))
from tools.utils import load_env

PROJECT_NUMBER = "941254246443"
PROJECT_ID = "propanalyzer-490721"
ENV_FILE = Path(__file__).parent.parent / ".env"

# Direkte Aktivierungs-URLs
URL_CUSTOM_SEARCH_API = (
    f"https://console.cloud.google.com/apis/library/customsearch.googleapis.com"
    f"?project={PROJECT_ID}"
)
URL_CREATE_API_KEY = (
    f"https://console.cloud.google.com/apis/credentials/key/create"
    f"?project={PROJECT_ID}"
)
URL_CREDENTIALS = (
    f"https://console.cloud.google.com/apis/credentials"
    f"?project={PROJECT_ID}"
)
URL_CSE_CREATE = "https://cse.google.com/cse/create/new"


def _write_to_env(key, value):
    """Schreibt oder aktualisiert einen Schluessel in der .env Datei."""
    content = ENV_FILE.read_text(encoding="utf-8")
    pattern = rf"^{re.escape(key)}=.*$"
    replacement = f"{key}={value}"

    if re.search(pattern, content, flags=re.MULTILINE):
        content = re.sub(pattern, replacement, content, flags=re.MULTILINE)
    else:
        content = content.rstrip() + f"\n{replacement}\n"

    ENV_FILE.write_text(content, encoding="utf-8")
    print(f"  [OK] .env gespeichert: {key}={value[:25]}...")


def _test_search(api_key, cse_id):
    """Testet die CSE-Konfiguration."""
    import requests

    print("\n[TEST] Verbindung pruefen...")
    params = {
        "key": api_key,
        "cx": cse_id,
        "q": 'site:linkedin.com/in/ "Immobilien" "Deutschland"',
        "num": 1,
    }

    try:
        resp = requests.get(
            "https://www.googleapis.com/customsearch/v1",
            params=params,
            timeout=15,
        )
        data = resp.json()

        if "error" in data:
            msg = data["error"].get("message", "")
            code = data["error"].get("code", 0)
            print(f"  [FEHLER] {msg}")
            if "billing" in msg.lower():
                print("  -> Billing aktivieren: console.cloud.google.com -> Abrechnung")
            elif code == 403:
                print("  -> API Key oder CSE-ID pruefen")
            elif "Invalid Value" in msg or "cx" in msg.lower():
                print("  -> CSE-ID ungueltig. Nochmal pruefen.")
            return False

        total = data.get("searchInformation", {}).get("totalResults", "?")
        items = data.get("items", [])
        print(f"  [OK] {total} Ergebnisse gefunden.")
        if items:
            first = items[0]
            print(f"  Beispiel: {first.get('title', '')} - {first.get('link', '')}")
        return True

    except Exception as e:
        print(f"  [FEHLER] {e}")
        return False


def _step_enable_api():
    """Schritt 1: Custom Search API aktivieren."""
    load_env()
    # Wenn API Key schon vorhanden, koennen wir pruefe ob API aktiv ist
    existing_key = os.getenv("GOOGLE_CSE_API_KEY", "")

    print("=" * 60)
    print("SCHRITT 1: Custom Search JSON API aktivieren")
    print("=" * 60)
    print()
    print("Browser oeffnet sich auf der Aktivierungsseite...")
    print()
    print("Was zu tun ist:")
    print("  1. Sicherstellen dass das richtige Projekt ausgewaehlt ist:")
    print(f"     '{PROJECT_ID}'")
    print("  2. Auf den blauen Button 'Aktivieren' klicken")
    print("  3. Kurz warten bis die Seite neu laedt")
    print()

    webbrowser.open(URL_CUSTOM_SEARCH_API)
    input("  -> Druecke Enter wenn die API aktiviert ist: ")
    print()


def _step_create_api_key():
    """Schritt 2: API Key erstellen und zurueckgeben."""
    load_env()
    existing = os.getenv("GOOGLE_CSE_API_KEY", "")
    if existing:
        print("=" * 60)
        print("SCHRITT 2: API Key")
        print("=" * 60)
        print(f"  [OK] GOOGLE_CSE_API_KEY bereits vorhanden: {existing[:25]}...")
        print()
        return existing

    print("=" * 60)
    print("SCHRITT 2: API Key erstellen")
    print("=" * 60)
    print()
    print("Browser oeffnet sich auf der Anmeldedaten-Seite...")
    print()
    print("Was zu tun ist:")
    print("  1. Klicke auf '+ ANMELDEDATEN ERSTELLEN'")
    print("  2. Waehle 'API-Schluessel'")
    print("  3. Der Key wird erstellt und angezeigt")
    print("  4. Kopiere den Key (sieht aus wie: AIzaSy...)")
    print()

    webbrowser.open(URL_CREDENTIALS)
    time.sleep(1)

    while True:
        api_key = input("  -> API Key hier einfuegen und Enter druecken: ").strip()
        if api_key.startswith("AIza") and len(api_key) > 20:
            return api_key
        if api_key:
            # Auch andere Formate akzeptieren
            confirm = input(f"  Ist '{api_key[:30]}...' der richtige Key? (j/n): ").strip().lower()
            if confirm in ("j", "ja", "y", "yes"):
                return api_key
        else:
            print("  Bitte den API Key eingeben.")


def _step_create_cse():
    """Schritt 3: CSE erstellen und ID zurueckgeben."""
    load_env()
    existing = os.getenv("GOOGLE_CSE_ID", "")
    if existing:
        print("=" * 60)
        print("SCHRITT 3: Custom Search Engine")
        print("=" * 60)
        print(f"  [OK] GOOGLE_CSE_ID bereits vorhanden: {existing}")
        print()
        return existing

    print("=" * 60)
    print("SCHRITT 3: Custom Search Engine erstellen")
    print("=" * 60)
    print()
    print("Browser oeffnet sich auf cse.google.com...")
    print()
    print("Was zu tun ist:")
    print("  1. Klicke 'Neue Suchmaschine'")
    print("  2. Bei 'Sites to search' eingeben:  linkedin.com")
    print("  3. Name: z.B. 'LinkedIn Suche'")
    print("  4. Klicke 'Erstellen'")
    print("  5. Auf der naechsten Seite: Klicke 'Anpassen'")
    print("  6. Die 'Such-Engine-ID' kopieren")
    print("     (Format: a1b2c3d4e5f6g7h8i:xyz...)")
    print()

    webbrowser.open(URL_CSE_CREATE)
    time.sleep(1)

    while True:
        cse_id = input("  -> Such-Engine-ID hier einfuegen und Enter druecken: ").strip()
        if cse_id:
            return cse_id
        print("  Bitte die Such-Engine-ID eingeben.")


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--test", action="store_true", help="Nur bestehende Konfiguration testen")
    args = parser.parse_args()

    print()
    print("=" * 60)
    print("Google Custom Search Setup fuer LinkedIn-Outreach")
    print("=" * 60)
    print()

    load_env()
    api_key = os.getenv("GOOGLE_CSE_API_KEY", "")
    cse_id = os.getenv("GOOGLE_CSE_ID", "")

    # Nur testen
    if args.test:
        if not api_key or not cse_id:
            print("[FEHLER] GOOGLE_CSE_API_KEY oder GOOGLE_CSE_ID fehlen in .env")
            return 1
        ok = _test_search(api_key, cse_id)
        if ok:
            print("\nAlles funktioniert! Starte mit:")
            print("  python tools/find_linkedin_profiles.py")
        return 0 if ok else 1

    # Schon komplett konfiguriert?
    if api_key and cse_id:
        print("[OK] Beide Keys bereits konfiguriert.")
        ok = _test_search(api_key, cse_id)
        if ok:
            print("\nSetup komplett. Starte mit:")
            print("  python tools/find_linkedin_profiles.py")
        else:
            print("\nFehler beim Test. Script erneut ausfuehren um Keys zu korrigieren.")
        return 0

    print("Dieses Script oeffnet automatisch die richtigen Seiten.")
    print("Insgesamt 3 kurze Schritte noetig.\n")
    input("Druecke Enter um zu starten...")
    print()

    # Schritt 1: API aktivieren
    _step_enable_api()

    # Schritt 2: API Key
    api_key = _step_create_api_key()
    if api_key:
        _write_to_env("GOOGLE_CSE_API_KEY", api_key)

    # Schritt 3: CSE erstellen
    cse_id = _step_create_cse()
    if cse_id:
        _write_to_env("GOOGLE_CSE_ID", cse_id)

    # Test
    if api_key and cse_id:
        ok = _test_search(api_key, cse_id)
        print()
        if ok:
            print("=" * 60)
            print("Setup abgeschlossen!")
            print()
            print("Taeglich ausfuehren mit:")
            print("  python tools/find_linkedin_profiles.py")
            print()
            print("Erst testen mit:")
            print("  python tools/find_linkedin_profiles.py --dry-run")
            print("=" * 60)
        else:
            print("Setup-Fehler. Bitte Keys in .env pruefen und erneut testen:")
            print("  python tools/setup_google_cse.py --test")
    else:
        print("[FEHLER] Setup unvollstaendig.")

    return 0


if __name__ == "__main__":
    sys.exit(main())
