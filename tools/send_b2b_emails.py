"""
send_b2b_emails.py — Versendet B2B Cold-Emails via IONOS SMTP.

Liest Emails aus Google Sheet Tab "B2B-Email", versendet sie per SMTP
(chimezie@propanalyzer.de via IONOS) und markiert sie als "Versendet".

Voraussetzungen:
  - .env mit IONOS_EMAIL_PASSWORD (Passwort fuer chimezie@propanalyzer.de)
  - token.json + credentials.json fuer Google Sheets
  - Emails bereits im Sheet (Spalte J) via write_b2b_emails.py generiert

Usage:
    python tools/send_b2b_emails.py --dry-run          # Vorschau ohne Versand
    python tools/send_b2b_emails.py --limit 5          # Max 5 Emails senden
    python tools/send_b2b_emails.py                    # Alle unversendeten senden
"""

import sys
import os
import imaplib
import smtplib

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
import argparse
import uuid
import time
import random
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.utils import formatdate
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from tools.utils import load_env, get_env

# IONOS SMTP/IMAP Einstellungen
SMTP_HOST = "smtp.ionos.de"
SMTP_PORT = 587
IMAP_HOST = "imap.ionos.de"
IMAP_PORT = 993
SENDER_NAME = "Chimezie Obi"

# Werden in main() nach load_env() gesetzt
SENDER_EMAIL = ""
SHEET_ID = ""

SKIP_COMPANIES: set = set()
SKIP_EMAILS: set = set()

# Google Sheet
SHEET_TAB = "Handwerk-Email"

# Spalten-Mapping (0-basiert)
COL_NAME = 0       # A: Firmenname
COL_TYPE = 1       # B: Typ
COL_CITY = 2       # C: Stadt
COL_URL = 3        # D: Website
COL_EMAIL = 4      # E: E-Mail-Adresse
COL_STATUS = 5     # F: Status
COL_SENT_AT = 6    # G: Kontaktiert am
COL_REPLY = 7      # H: Antwort
COL_NOTES = 8      # I: Notizen (Betreff)
COL_BODY = 9       # J: Cold-Email

PRIORITY_ORDER: list = []


def get_sheet_service():
    """Google Sheets API Service zurueckgeben."""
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


def load_contacts_from_sheet(service) -> list[dict]:
    """Laedt alle Kontakte aus dem Sheet, filtert bereits versendete."""
    result = service.spreadsheets().values().get(
        spreadsheetId=SHEET_ID,
        range=f"{SHEET_TAB}!A:J"
    ).execute()
    rows = result.get("values", [])

    if not rows or len(rows) < 2:
        print("Sheet ist leer oder hat nur Header.")
        return []

    # Erst alle bereits gesendeten E-Mail-Adressen sammeln (verhindert Duplikat-Sends)
    sent_emails: set[str] = set()
    sent_names: set[str] = set()
    for row in rows[1:]:
        while len(row) < 10:
            row.append("")
        if row[COL_STATUS].strip().lower() in ("versendet", "sent", "gesendet", "follow-up gesendet"):
            if row[COL_EMAIL].strip():
                sent_emails.add(row[COL_EMAIL].strip().lower())
            if row[COL_NAME].strip():
                sent_names.add(row[COL_NAME].strip())

    contacts = []
    for i, row in enumerate(rows[1:], start=2):  # skip header, 1-basiert
        # Zeile auffuellen falls Spalten fehlen
        while len(row) < 10:
            row.append("")

        name = row[COL_NAME].strip()
        email_addr = row[COL_EMAIL].strip()
        status = row[COL_STATUS].strip()
        body = row[COL_BODY].strip()
        notes = row[COL_NOTES].strip()  # "Betreff: ..."

        if not name or not email_addr or not body:
            continue
        if status.lower() in ("versendet", "sent", "gesendet", "follow-up gesendet"):
            continue
        # Duplikat-Schutz: Email oder Firmenname wurde bereits kontaktiert
        if email_addr.lower() in sent_emails or name in sent_names:
            continue
        if name in SKIP_COMPANIES or email_addr in SKIP_EMAILS:
            continue

        # Betreff aus Notizen extrahieren
        betreff = ""
        if notes.startswith("Betreff:"):
            betreff = notes[len("Betreff:"):].strip()
        elif notes:
            betreff = notes.strip()

        contacts.append({
            "row": i,
            "name": name,
            "type": row[COL_TYPE].strip(),
            "email": email_addr,
            "betreff": betreff or f"PropAnalyzer — Frage an {name}",
            "body": body,
        })

    # Nach Prioritaet sortieren
    def priority_key(c):
        try:
            return PRIORITY_ORDER.index(c["name"])
        except ValueError:
            return len(PRIORITY_ORDER)

    contacts.sort(key=priority_key)

    # Duplikate entfernen — pro Firma nur 1 Email (die erste im Sheet)
    seen = set()
    unique = []
    for c in contacts:
        if c["name"] not in seen:
            seen.add(c["name"])
            unique.append(c)

    return unique


def build_message(contact: dict) -> MIMEText:
    """Baut die Email-Nachricht auf."""
    domain = SENDER_EMAIL.split("@")[-1] if "@" in SENDER_EMAIL else "mail.de"
    msg = MIMEText(contact["body"], "plain", "utf-8")
    msg["Subject"] = contact["betreff"]
    msg["From"] = f"{SENDER_NAME} <{SENDER_EMAIL}>"
    msg["To"] = contact["email"]
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = f"<{uuid.uuid4()}@{domain}>"
    return msg


def log_error(firma: str, email: str, fehler: str) -> None:
    """Schreibt fehlgeschlagene Sends in .tmp/send_errors.log."""
    log_path = Path(__file__).parent.parent / ".tmp" / "send_errors.log"
    log_path.parent.mkdir(exist_ok=True)
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(log_path, "a", encoding="utf-8") as f:
        f.write(f"[{ts}] FEHLER | {firma} | {email} | {fehler}\n")


def find_sent_folder(imap_conn) -> str | None:
    """Gibt den IMAP-Gesendet-Ordner zurück — erkennt ihn am \\Sent-Flag oder Namen."""
    _, folders = imap_conn.list()
    by_flag = None
    by_name = None

    for f in folders:
        if not f:
            continue
        decoded = f.decode() if isinstance(f, bytes) else f
        # Ordnername extrahieren: letzter Token nach dem Trennzeichen
        # Format: (\flags) "/" "Ordner Name"  oder  (\flags) "/" OrdnerName
        parts = decoded.rsplit('"', 2)
        if len(parts) >= 2 and parts[-1].strip() == "":
            # Quoted: (\flags) "/" "Name"  → parts[-2] ist der Name
            name = parts[-2].strip()
        else:
            # Unquoted: letztes Wort nach dem Delimiter
            name = decoded.rsplit(" ", 1)[-1].strip().strip('"')

        if not name:
            continue

        # Bevorzuge das offizielle \Sent-IMAP-Flag
        if r"\Sent" in decoded or "\\Sent" in decoded:
            by_flag = f'"{name}"'
        # Fallback: Namenssuche
        if any(kw in name.lower() for kw in ["sent", "gesend", "gesendet"]):
            by_name = f'"{name}"'

    result = by_flag or by_name
    if not result:
        print("  [WARNUNG] Kein Gesendet-Ordner gefunden — Kopien werden nicht gespeichert")
    return result


def send_email(smtp_conn, imap_conn, contact: dict, sent_folder: str | None = None) -> bool:
    """Versendet eine Email via SMTP und speichert Kopie im Gesendet-Ordner."""
    msg = build_message(contact)
    raw = msg.as_bytes()

    # Senden — Rückgabewert prüfen (enthält abgelehnte Empfänger)
    failed_recipients = smtp_conn.sendmail(SENDER_EMAIL, contact["email"], raw)
    if failed_recipients:
        raise Exception(f"Empfänger abgelehnt: {failed_recipients}")

    # Kopie in Gesendet speichern
    if imap_conn and sent_folder:
        imap_date = imaplib.Time2Internaldate(time.time())
        try:
            imap_conn.append(sent_folder, None, imap_date, raw)
        except Exception as e:
            print(f"  [WARNUNG] Gesendet-Kopie fehlgeschlagen ({sent_folder}): {e}")

    return True


def mark_as_sent(service, row: int) -> None:
    """Setzt Status auf 'Versendet' und traegt Datum ein."""
    today = datetime.now().strftime("%d.%m.%Y")
    service.spreadsheets().values().batchUpdate(
        spreadsheetId=SHEET_ID,
        body={
            "valueInputOption": "RAW",
            "data": [
                {"range": f"{SHEET_TAB}!F{row}", "values": [["Versendet"]]},
                {"range": f"{SHEET_TAB}!G{row}", "values": [[today]]},
            ],
        }
    ).execute()


def main():
    parser = argparse.ArgumentParser(description="B2B Cold-Emails versenden")
    parser.add_argument("--dry-run", action="store_true", help="Kein Versand, nur Vorschau")
    parser.add_argument("--limit", type=int, default=0, help="Max Anzahl Emails (0 = alle)")
    args = parser.parse_args()

    load_env()
    global SENDER_EMAIL, SHEET_ID
    SENDER_EMAIL = os.getenv("HANDWERK_SENDER_EMAIL", "chimezie@propanalyzer.de")
    SHEET_ID = get_env("HANDWERK_SHEET_ID")
    password = get_env("IONOS_EMAIL_PASSWORD")

    print(f"\n{'='*70}")
    print(f"Handwerk Email-Versand")
    print(f"Absender: {SENDER_EMAIL}")
    print(f"Modus: {'DRY RUN (kein Versand)' if args.dry_run else 'LIVE'}")
    print(f"{'='*70}\n")

    # Sheet laden
    service = get_sheet_service()
    contacts = load_contacts_from_sheet(service)

    if not contacts:
        print("Keine unversendeten Emails gefunden.")
        return 0

    if args.limit > 0:
        contacts = contacts[:args.limit]

    print(f"Gefunden: {len(contacts)} unversendete Emails\n")

    for i, c in enumerate(contacts, 1):
        print(f"[{i}/{len(contacts)}] {c['name']} <{c['email']}>")
        print(f"    Betreff: {c['betreff']}")
        preview = c['body'][:120].replace("\n", " ")
        print(f"    Text:    {preview}...")

        if args.dry_run:
            print("    [DRY RUN] nicht versendet\n")
            continue

        print("    Senden...", end=" ", flush=True)

    if args.dry_run:
        print(f"\n[DRY RUN] {len(contacts)} Emails wuerden versendet.")
        return 0

    # SMTP Verbindung aufbauen und alle senden
    sent = 0
    failed = 0

    def build_smtp() -> smtplib.SMTP:
        smtp = smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=30)
        smtp.ehlo()
        smtp.starttls()
        smtp.login(SENDER_EMAIL, password)
        return smtp

    try:
        # IMAP verbinden fuer Gesendet-Kopie
        imap = imaplib.IMAP4_SSL(IMAP_HOST, IMAP_PORT)
        imap.login(SENDER_EMAIL, password)

        sent_folder = find_sent_folder(imap)
        if sent_folder:
            print(f"Gesendet-Ordner: {sent_folder}")
        else:
            print("Gesendet-Ordner: nicht gefunden — Kopien werden nicht gespeichert")

        smtp = build_smtp()
        print(f"\nSMTP + IMAP verbunden — sende {len(contacts)} Emails...\n")

        for i, c in enumerate(contacts, 1):
            print(f"[{i}/{len(contacts)}] {c['name']} <{c['email']}>", end=" ... ", flush=True)
            try:
                send_email(smtp, imap, c, sent_folder)
                mark_as_sent(service, c["row"])
                print("OK")
                sent += 1
            except (smtplib.SMTPServerDisconnected, smtplib.SMTPResponseException):
                # Reconnect bei Session-Limit (451) oder Verbindungsabbruch
                print("reconnect...", end=" ", flush=True)
                try:
                    try:
                        smtp.quit()
                    except Exception:
                        pass
                    time.sleep(2)
                    smtp = build_smtp()
                    send_email(smtp, imap, c, sent_folder)
                    mark_as_sent(service, c["row"])
                    print("OK (retry)")
                    sent += 1
                except Exception as retry_e:
                    print(f"FEHLER (retry): {retry_e}")
                    log_error(c["name"], c["email"], str(retry_e))
                    failed += 1
            except Exception as e:
                print(f"FEHLER: {e}")
                log_error(c["name"], c["email"], str(e))
                failed += 1

            # Rate Limiting: 15-20 Sekunden zwischen Mails (IONOS: max ~3 Mails/Min)
            if i < len(contacts):
                delay = random.uniform(15.0, 20.0)
                time.sleep(delay)

        try:
            smtp.quit()
        except Exception:
            pass
        try:
            imap.logout()
        except Exception:
            pass

    except smtplib.SMTPAuthenticationError:
        print("\nFEHLER: SMTP Login fehlgeschlagen.")
        print("Prüfe IONOS_EMAIL_PASSWORD in .env")
        return 1
    except Exception as e:
        print(f"\nFEHLER: Verbindung fehlgeschlagen: {e}")
        return 1

    print(f"\n{'='*70}")
    print(f"Fertig: {sent} versendet, {failed} fehlgeschlagen")
    print(f"Sheet: https://docs.google.com/spreadsheets/d/{SHEET_ID}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
