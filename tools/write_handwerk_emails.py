"""
write_handwerk_emails.py — Personalisierte Cold-Emails für Handwerksbetriebe.

Liest Kontakte aus Google Sheet Tab "Handwerk-Email" (Status="Neu", kein Email-Text),
scrapt kurz die Firmen-Website für Kontext, generiert dann SMYKM-Cold-Emails
mit Claude Sonnet und schreibt sie ins Sheet.

Voraussetzungen:
  - .env: ANTHROPIC_API_KEY, HANDWERK_SHEET_ID, HANDWERK_SENDER_EMAIL
  - Leads bereits im Sheet via find_handwerk_leads.py

Usage:
    python tools/write_handwerk_emails.py --dry-run   # Nur Terminal, kein Upload
    python tools/write_handwerk_emails.py             # Terminal + Sheet-Update
    python tools/write_handwerk_emails.py --limit 10  # Max 10 Emails generieren
"""

import sys
import re
import json

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
import argparse
import os
from datetime import datetime
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).parent.parent))
from tools.utils import load_env, get_env, tmp_path

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept-Language": "de-DE,de;q=0.9",
}

# Pitch-Templates nach Handwerk-Typ
PITCH_BY_TYPE = {
    "Elektriker": (
        "Ich baue KI-Agenten für Elektrobetriebe: ein System das Kundenanfragen "
        "per WhatsApp und E-Mail innerhalb von 30 Sekunden beantwortet — auch wenn ihr "
        "auf der Baustelle seid. Kein verpasster Auftrag mehr wegen nicht abgenommenem Telefon. "
        "Das System qualifiziert automatisch, schickt dem Kunden eine professionelle Antwort "
        "und euch eine Zusammenfassung. 24/7, ohne Extra-Personal."
    ),
    "SHK": (
        "Ich baue KI-Agenten für SHK-Betriebe: automatische Terminanfragen beantworten, "
        "Notfall-Anfragen priorisieren und Angebote vorbereiten — alles ohne dass jemand "
        "im Büro sitzen muss. Das spart 2-3 Stunden Büroarbeit täglich."
    ),
    "Bau": (
        "Ich baue KI-Agenten für Bauunternehmen: automatische Kundenkommunikation, "
        "Statusupdates an Bauherren und Angebotsanfragen bearbeiten — ohne Büropersonal. "
        "Das reduziert den Verwaltungsaufwand deutlich und ihr verliert keine Anfragen mehr."
    ),
    "Maler": (
        "Ich baue KI-Agenten für Malerbetriebe: Angebotsanfragen werden automatisch "
        "beantwortet und qualifiziert — auch nachts und am Wochenende. "
        "Kein potenzieller Auftrag geht mehr verloren weil niemand ans Telefon gegangen ist."
    ),
    "Dachdecker": (
        "Ich baue KI-Agenten für Dachdeckerbetriebe: Notfall-Anfragen (Sturmschäden, "
        "Leckagen) werden sofort beantwortet und priorisiert — auch wenn ihr auf dem Dach seid. "
        "Kein Auftrag geht mehr verloren wegen Nichterreichbarkeit."
    ),
    "Facility": (
        "Ich baue KI-Agenten für Facility-Management: Mieter- und Eigentümer-Anfragen "
        "werden automatisch entgegengenommen, kategorisiert und weitergeleitet — "
        "ohne dass alles manuell bearbeitet werden muss. Das macht eine Person so effektiv wie drei."
    ),
}

# Spalten-Mapping (0-basiert)
COL_NAME = 0
COL_TYPE = 1
COL_CITY = 2
COL_URL = 3
COL_EMAIL = 4
COL_STATUS = 5
COL_SENT_AT = 6
COL_REPLY = 7
COL_NOTES = 8
COL_BODY = 9


def fetch_website_text(url: str) -> str:
    """Holt kurzen Text von der Homepage für Email-Kontext."""
    try:
        resp = requests.get(url, headers=HEADERS, timeout=6, allow_redirects=True)
        text = re.sub(r"<[^>]+>", " ", resp.text)
        text = re.sub(r"\s+", " ", text).strip()
        return text[:2000]
    except Exception:
        return ""


def generate_email(contact: dict, website_text: str, sender_email: str, client) -> dict:
    """Generiert Betreff + Email-Text via Claude Sonnet."""
    hw_type = contact.get("type", "Elektriker")
    pitch = PITCH_BY_TYPE.get(hw_type, PITCH_BY_TYPE["Elektriker"])
    name = contact["name"]
    city = contact.get("city", "")
    ansprechpartner = contact.get("ansprechpartner", "").strip()

    if ansprechpartner:
        anrede = f"Hallo {ansprechpartner.split()[0]},"
        betreff_anweisung = f"Persönlicher Hook: du schreibst an {ansprechpartner}, Inhaber/Geschäftsführer von {name}."
    else:
        anrede = f"Hallo {name} Team,"
        betreff_anweisung = f"Firmen-Hook: {name} ist ein {hw_type}-Betrieb in {city}."

    website_kontext = ""
    if website_text:
        website_kontext = f"\nWas du über die Firma weißt (aus Website):\n{website_text[:800]}\n"

    prompt = f"""Schreib eine kurze B2B Cold-Email. Kein Marketing-Ton, kein ChatGPT-Klang.

EMPFÄNGER: {name} ({hw_type} in {city})
{website_kontext}
KONTEXT ÜBER DEN ABSENDER: Chimezie baut KI-Systeme, die Handwerksbetrieben helfen,
Kundenanfragen automatisch zu beantworten — auch wenn der Meister auf der Baustelle ist.
Das Problem: Jeder kennt es. Telefon klingelt, niemand geht ran. Anrufer ruft den nächsten an.

AUFGABE:
Schreib eine Email die klingt wie von einem echten Menschen — nicht von einem Bot.

REGELN:
- Fang mit etwas Konkretem über {name} an (aus dem Website-Kontext, wenn vorhanden)
  — aber kein "ich sehe dass ihr..." oder "Hallo {name} Team, ihr macht..."
- Dann 1 Satz: das Problem, das du erkennst (spezifisch für {hw_type}, nicht generisch)
- Dann 1-2 Sätze: was du machst — konkret, ohne Feature-Liste, ohne "revolutionär"
- Dann EINE echte offene Frage als Abschluss — z.B. "Wie regelt ihr das gerade?"
  oder "Macht ihr das intern schon irgendwie?" oder "Kommt euch das bekannt vor?"
- Kein "Bei Interesse melden Sie sich", kein "Kurzes Telefonat?", kein Kalenderlink
- Kein "ich möchte vorstellen", kein "Mehrwert", kein "skalieren", kein "innovativ"
- Schreib in Du-Form
- Max 4 Sätze Haupttext, unter 80 Wörter
- Echte Umlaute: ä, ö, ü, ß

BETREFF: Max 6 Wörter. Kein "KI-Lösung". Kein Fragezeichen. Klingt wie ein Gedanke, kein Angebot.
Beispiele: "kein Auftrag mehr verpassen", "wer geht ans Telefon", "wenn du auf dem Dach bist"

Beginne den Email-Text mit: "{anrede}" dann Leerzeile.
Email endet NICHT mit Signatur.

Antworte NUR mit validem JSON:
{{"betreff": "...", "email": "..."}}"""

    msg = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=500,
        messages=[{"role": "user", "content": prompt}],
    )
    raw = msg.content[0].text.strip()
    raw = re.sub(r"```(?:json)?", "", raw).strip().rstrip("`")
    return json.loads(raw)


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


def load_contacts(service, sheet_id: str) -> list[dict]:
    """Liest Kontakte mit Status='Neu' und noch keinem Email-Text."""
    result = service.spreadsheets().values().get(
        spreadsheetId=sheet_id, range="Handwerk-Email!A:J"
    ).execute()
    rows = result.get("values", [])
    if len(rows) < 2:
        return []

    contacts = []
    for i, row in enumerate(rows[1:], start=2):
        while len(row) < 10:
            row.append("")
        status = row[COL_STATUS].strip().lower()
        body = row[COL_BODY].strip()
        email = row[COL_EMAIL].strip()
        name = row[COL_NAME].strip()

        if not name or not email:
            continue
        if status != "neu":
            continue
        if body:
            continue

        contacts.append({
            "row": i,
            "name": name,
            "type": row[COL_TYPE].strip() or "Elektriker",
            "city": row[COL_CITY].strip(),
            "url": row[COL_URL].strip(),
            "email": email,
            "ansprechpartner": row[COL_NOTES].strip(),
        })
    return contacts


def update_sheet(service, sheet_id: str, results: list[dict], sender_email: str) -> None:
    """Schreibt Betreff (Spalte I) und Email-Text (Spalte J) ins Sheet."""
    updates = []
    for r in results:
        row = r["row"]
        signature = f"\n\nViele Grüße,\nChimezie Obi\nKI-Automatisierungen für Handwerk\n{sender_email}"
        full_body = r["email_text"] + signature
        updates.append({"range": f"Handwerk-Email!I{row}", "values": [[f"Betreff: {r['betreff']}"]]})
        updates.append({"range": f"Handwerk-Email!J{row}", "values": [[full_body]]})

    if updates:
        service.spreadsheets().values().batchUpdate(
            spreadsheetId=sheet_id,
            body={"valueInputOption": "RAW", "data": updates},
        ).execute()


def save_txt(results: list[dict], sender_email: str) -> Path:
    lines = ["=" * 70, "Handwerk Cold-Emails", f"Erstellt: {datetime.now().strftime('%d.%m.%Y %H:%M')}", "=" * 70, ""]
    signature = f"Viele Grüße,\nChimezie Obi\nKI-Automatisierungen für Handwerk\n{sender_email}"
    for i, r in enumerate(results, 1):
        lines += [
            "=" * 70,
            f"#{i} — {r['name']} ({r['type']})",
            f"AN:      {r['email']}",
            f"BETREFF: {r['betreff']}",
            "=" * 70, "",
            r["email_text"], "",
            signature, "",
        ]
    out = tmp_path("handwerk_emails_ready.txt")
    out.write_text("\n".join(lines), encoding="utf-8")
    return out


def main():
    parser = argparse.ArgumentParser(description="Handwerk Cold-Emails generieren")
    parser.add_argument("--dry-run", action="store_true", help="Kein Sheet-Update")
    parser.add_argument("--limit", type=int, default=0, help="Max Anzahl (0 = alle)")
    args = parser.parse_args()

    load_env()
    anthropic_key = get_env("ANTHROPIC_API_KEY")
    sheet_id = get_env("HANDWERK_SHEET_ID")
    sender_email = os.getenv("HANDWERK_SENDER_EMAIL", "chimezie@propanalyzer.de")

    import anthropic
    client = anthropic.Anthropic(api_key=anthropic_key)

    print(f"\n{'='*70}")
    print(f"Handwerk Cold-Email Generator — Claude Sonnet")
    print(f"Absender: {sender_email}")
    print(f"Modus: {'DRY RUN' if args.dry_run else 'LIVE'}")
    print(f"{'='*70}\n")

    service = get_sheet_service()
    contacts = load_contacts(service, sheet_id)

    if not contacts:
        print("Keine Kontakte mit Status='Neu' und leerem Email-Feld gefunden.")
        print("Zuerst ausführen: python tools/find_handwerk_leads.py")
        return 1

    if args.limit > 0:
        contacts = contacts[:args.limit]

    print(f"Contacts: {len(contacts)} werden verarbeitet\n")

    results = []
    for i, contact in enumerate(contacts, 1):
        print(f"[{i}/{len(contacts)}] {contact['name']} ({contact['type']}) ...", end=" ", flush=True)
        try:
            website_text = fetch_website_text(contact["url"]) if contact["url"] else ""
            generated = generate_email(contact, website_text, sender_email, client)
            results.append({
                "row": contact["row"],
                "name": contact["name"],
                "type": contact["type"],
                "email": contact["email"],
                "betreff": generated.get("betreff", "kurze Frage"),
                "email_text": generated.get("email", ""),
            })
            print("OK")
            print(f"    Betreff: {results[-1]['betreff']}")
            preview = results[-1]["email_text"][:100].replace("\n", " ")
            print(f"    Text:    {preview}...\n")
        except Exception as e:
            print(f"FEHLER: {e}")
            continue

    txt_path = save_txt(results, sender_email)
    print(f"\n{'='*70}")
    print(f"Fertig: {len(results)} Emails generiert")
    print(f"TXT-Datei: {txt_path}")

    if not args.dry_run and results:
        print("\nAktualisiere Google Sheet...")
        update_sheet(service, sheet_id, results, sender_email)
        print(f"Sheet: https://docs.google.com/spreadsheets/d/{sheet_id}")
    elif args.dry_run:
        print("\n[DRY RUN] Sheet-Update übersprungen.")

    return 0


if __name__ == "__main__":
    sys.exit(main())
