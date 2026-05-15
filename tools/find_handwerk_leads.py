"""
find_handwerk_leads.py — Findet Handwerksbetriebe als Outreach-Leads.

Strategie:
1. Google Maps Places API → Handwerksbetriebe in deutschen Städten
2. Impressum-Scraping + Claude Haiku → E-Mail und Kontaktdaten
3. Schreibt neue Leads in Google Sheet Tab "Handwerk-Email"

Voraussetzungen:
  - .env: GOOGLE_MAPS_API_KEY, ANTHROPIC_API_KEY, HANDWERK_SHEET_ID
  - Google Sheet Tab "Handwerk-Email" mit Spalten A–J (gleich wie B2B-Email)

Usage:
    python tools/find_handwerk_leads.py --dry-run          # Vorschau
    python tools/find_handwerk_leads.py                    # Live
    python tools/find_handwerk_leads.py --type Elektriker
    python tools/find_handwerk_leads.py --count 20
"""

import sys
import re
import time
import json
import argparse
import random

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

import requests

sys.path.insert(0, str(Path(__file__).parent.parent))
from tools.utils import load_env, get_env, tmp_path

MAPS_BASE = "https://maps.googleapis.com/maps/api/place"

HANDWERK_TYPES = {
    "Elektriker": {
        "queries": ["Elektrobetrieb", "Elektriker GmbH", "Elektrotechnik"],
        "maps_type": "electrician",
    },
    "SHK": {
        "queries": ["Sanitär Heizung Klima", "Installateur Betrieb", "SHK Fachbetrieb"],
        "maps_type": "plumber",
    },
    "Bau": {
        "queries": ["Bauunternehmen GmbH", "Baufirma", "Hochbau"],
        "maps_type": "general_contractor",
    },
    "Maler": {
        "queries": ["Malerbetrieb", "Maler und Lackierer", "Malermeister"],
        "maps_type": "painter",
    },
    "Dachdecker": {
        "queries": ["Dachdeckerei", "Dachdecker Betrieb", "Bedachung GmbH"],
        "maps_type": "",
    },
    "Facility": {
        "queries": ["Hausmeisterdienste GmbH", "Facility Management", "Gebäudeservice"],
        "maps_type": "",
    },
}

# Täglich rotieren: Montag=Elektriker, Dienstag=SHK, ...
WEEKDAY_TYPE = {
    0: "Elektriker", 1: "SHK", 2: "Bau",
    3: "Maler", 4: "Dachdecker", 5: "Facility", 6: "Elektriker",
}

CITIES = [
    "München", "Hamburg", "Berlin", "Köln", "Frankfurt",
    "Stuttgart", "Düsseldorf", "Dortmund", "Essen", "Leipzig",
    "Bremen", "Dresden", "Hannover", "Nürnberg", "Duisburg",
    "Bochum", "Wuppertal", "Bielefeld", "Bonn", "Münster",
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept-Language": "de-DE,de;q=0.9",
}

# E-Mail-Adressen die übersprungen werden (Generisch/kein Entscheider)
SKIP_EMAIL_PATTERNS = ["noreply", "no-reply", "donotreply", "newsletter", "abuse", "spam"]
SKIP_EMAIL_DOMAINS = ["mysite.com", "wix.com", "squarespace.com", "example.com", "test.de"]


def get_today_type() -> str:
    return WEEKDAY_TYPE[datetime.now().weekday()]


def get_today_city() -> str:
    day = datetime.now().day
    return CITIES[day % len(CITIES)]


def search_places(query: str, city: str, api_key: str) -> list[dict]:
    """Google Maps Places Text Search — gibt bis zu 20 Treffer zurück."""
    resp = requests.get(
        f"{MAPS_BASE}/textsearch/json",
        params={
            "query": f"{query} {city} Deutschland",
            "key": api_key,
            "language": "de",
            "region": "de",
        },
        timeout=10,
    )
    data = resp.json()
    status = data.get("status")
    if status == "ZERO_RESULTS":
        return []
    if status != "OK":
        print(f"  Maps API Fehler: {status} — {data.get('error_message', '')}")
        return []
    return data.get("results", [])


def get_place_details(place_id: str, api_key: str) -> dict:
    """Holt Website-URL und Telefonnummer via Place Details API."""
    resp = requests.get(
        f"{MAPS_BASE}/details/json",
        params={
            "place_id": place_id,
            "fields": "website,formatted_phone_number",
            "key": api_key,
            "language": "de",
        },
        timeout=10,
    )
    result = resp.json().get("result", {})
    return {
        "website": result.get("website", ""),
        "phone": result.get("formatted_phone_number", ""),
    }


def get_place_website(place_id: str, api_key: str) -> str:
    """Holt Website-URL via Place Details API (Abwärtskompatibilität)."""
    return get_place_details(place_id, api_key)["website"]


def find_contact_urls(website: str) -> list[str]:
    """Findet Impressum- und Kontakt-URLs auf der Homepage."""
    urls = [website]
    try:
        resp = requests.get(website, headers=HEADERS, timeout=8, allow_redirects=True)
        parsed = urlparse(website)
        base = f"{parsed.scheme}://{parsed.netloc}"

        for pattern_str in [r'href=["\']([^"\']*impressum[^"\']*)["\']',
                             r'href=["\']([^"\']*kontakt[^"\']*)["\']',
                             r'href=["\']([^"\']*contact[^"\']*)["\']']:
            matches = re.findall(pattern_str, resp.text, re.IGNORECASE)
            for url in matches[:1]:
                if url.startswith("http"):
                    urls.append(url)
                elif url.startswith("/"):
                    urls.append(f"{base}{url}")
                else:
                    urls.append(f"{base}/{url}")

        # Direkt E-Mails aus Homepage extrahieren
        direct = re.findall(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}", resp.text)
        if direct:
            urls.insert(0, f"__direct__{direct[0]}")
    except Exception:
        pass
    return urls


def extract_contact_info(html: str, client) -> dict:
    """Claude Haiku extrahiert E-Mail und Ansprechpartner aus Impressum-HTML."""
    text = re.sub(r"<[^>]+>", " ", html)
    text = re.sub(r"\s+", " ", text).strip()[:3000]

    msg = client.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=150,
        messages=[{
            "role": "user",
            "content": (
                f"Extrahiere aus diesem deutschen Impressum-Text die Kontaktdaten.\n\n"
                f"TEXT: {text}\n\n"
                f'Antworte NUR mit JSON: {{"email": "...", "stadt": "...", "ansprechpartner": "..."}}'
            ),
        }],
    )
    raw = msg.content[0].text.strip()
    raw = re.sub(r"```(?:json)?", "", raw).strip().rstrip("`")
    try:
        return json.loads(raw)
    except Exception:
        emails = re.findall(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}", html)
        return {"email": emails[0] if emails else "", "stadt": "", "ansprechpartner": ""}


SKIP_IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".gif", ".svg", ".webp", ".ico", ".bmp")
PLACEHOLDER_DOMAINS = ("domain.com", "beispiel.de", "example.org", "mustermann.de", "placeholder.com")

def is_valid_email(email: str) -> bool:
    if not email or "@" not in email:
        return False
    lower = email.lower()
    if any(pattern in lower for pattern in SKIP_EMAIL_PATTERNS):
        return False
    domain = lower.split("@")[-1]
    if domain in SKIP_EMAIL_DOMAINS or domain in PLACEHOLDER_DOMAINS:
        return False
    if any(domain.endswith(ext) for ext in SKIP_IMAGE_EXTENSIONS):
        return False
    # Plausibilitätsprüfung: Domain muss mindestens einen Punkt enthalten
    if "." not in domain:
        return False
    # Benutzer-Teil darf nicht wie ein Dateiname aussehen (enthält Bildformate)
    local = lower.split("@")[0]
    if any(ext.lstrip(".") in local for ext in SKIP_IMAGE_EXTENSIONS):
        return False
    return True


def get_sheet_service():
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request
    from googleapiclient.discovery import build

    token_path = Path(__file__).parent.parent / "token.json"
    creds = Credentials.from_authorized_user_file(
        str(token_path), ["https://www.googleapis.com/auth/spreadsheets"]
    )
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        token_path.write_text(creds.to_json(), encoding="utf-8")
    return build("sheets", "v4", credentials=creds)


def get_existing_emails(service, sheet_id: str) -> set[str]:
    """Liest alle bereits bekannten E-Mail-Adressen aus dem Sheet."""
    try:
        result = service.spreadsheets().values().get(
            spreadsheetId=sheet_id, range="Handwerk-Email!E:E"
        ).execute()
        rows = result.get("values", [])
        return {row[0].strip().lower() for row in rows[1:] if row and row[0].strip()}
    except Exception:
        return set()


def append_leads(service, sheet_id: str, rows: list[list]) -> None:
    service.spreadsheets().values().append(
        spreadsheetId=sheet_id,
        range="Handwerk-Email!A:J",
        valueInputOption="RAW",
        insertDataOption="INSERT_ROWS",
        body={"values": rows},
    ).execute()


def main():
    parser = argparse.ArgumentParser(description="Handwerk-Leads finden")
    parser.add_argument("--dry-run", action="store_true", help="Kein Sheet-Update")
    parser.add_argument("--type", help="Handwerk-Typ (Elektriker, SHK, Bau, Maler, Dachdecker, Facility)")
    parser.add_argument("--count", type=int, default=15, help="Zielanzahl neuer Leads (default: 15)")
    args = parser.parse_args()

    load_env()
    maps_key = get_env("GOOGLE_MAPS_API_KEY")
    anthropic_key = get_env("ANTHROPIC_API_KEY")
    sheet_id = get_env("HANDWERK_SHEET_ID")

    import anthropic
    client = anthropic.Anthropic(api_key=anthropic_key)

    hw_type = args.type or get_today_type()
    city = get_today_city()
    type_config = HANDWERK_TYPES.get(hw_type, HANDWERK_TYPES["Elektriker"])
    search_query = random.choice(type_config["queries"])

    print(f"\n{'='*70}")
    print(f"Handwerk Lead-Finder — {hw_type} in {city}")
    print(f"Query: '{search_query} {city} Deutschland'")
    print(f"Ziel: {args.count} neue Leads | Modus: {'DRY RUN' if args.dry_run else 'LIVE'}")
    print(f"{'='*70}\n")

    service = get_sheet_service() if not args.dry_run else None
    existing = get_existing_emails(service, sheet_id) if service else set()
    new_leads = []

    places = search_places(search_query, city, maps_key)
    print(f"Google Maps: {len(places)} Betriebe gefunden\n")

    if not places:
        print("Keine Treffer. Versuche anderen Typ oder Stadt.")
        return 1

    for place in places:
        if len(new_leads) >= args.count:
            break

        name = place.get("name", "").strip()
        place_id = place.get("place_id", "")
        if not name or not place_id:
            continue

        print(f"  [{len(new_leads)+1:02d}] {name[:45]:<45}", end=" ", flush=True)

        time.sleep(0.3)
        details = get_place_details(place_id, maps_key)
        website = details["website"]
        phone = details["phone"]
        if not website:
            print("keine Website — skip")
            continue

        try:
            contact_urls = find_contact_urls(website)
            contact = {"email": "", "stadt": "", "ansprechpartner": ""}

            for url in contact_urls:
                if url.startswith("__direct__"):
                    email_candidate = url[len("__direct__"):]
                    if is_valid_email(email_candidate):
                        contact["email"] = email_candidate
                        break
                else:
                    time.sleep(0.4 + random.uniform(0, 0.3))
                    try:
                        resp = requests.get(url, headers=HEADERS, timeout=7)
                        contact = extract_contact_info(resp.text, client)
                        if contact.get("email"):
                            break
                    except Exception:
                        continue
        except Exception as e:
            print(f"Fehler: {e}")
            continue

        email = contact.get("email", "").strip()
        if not is_valid_email(email):
            print("keine E-Mail — skip")
            continue
        if email.lower() in existing:
            print(f"bereits vorhanden ({email})")
            continue

        stadt = contact.get("stadt", "").strip() or city
        ansprechpartner = contact.get("ansprechpartner", "").strip()

        row = [
            name, hw_type, stadt, website, email,
            "Neu", "", "", ansprechpartner, phone,
        ]
        new_leads.append(row)
        existing.add(email.lower())
        print(f"OK -> {email}")

        time.sleep(0.5)

    print(f"\n{'='*70}")
    print(f"Neue Leads: {len(new_leads)}\n")
    for lead in new_leads:
        print(f"  {lead[0]} | {lead[1]} | {lead[2]} | {lead[4]}")

    if not args.dry_run and new_leads:
        append_leads(service, sheet_id, new_leads)
        print(f"\nSheet aktualisiert (+{len(new_leads)} Zeilen)")
        print(f"Sheet: https://docs.google.com/spreadsheets/d/{sheet_id}")
    elif args.dry_run:
        out = tmp_path("handwerk_leads_preview.txt")
        lines = [f"{r[0]} | {r[1]} | {r[2]} | {r[4]}" for r in new_leads]
        out.write_text("\n".join(lines), encoding="utf-8")
        print(f"\n[DRY RUN] Vorschau gespeichert: {out}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
