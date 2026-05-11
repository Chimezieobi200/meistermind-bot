"""
follow_up_emails.py — Sendet Follow-up Emails an Firmen ohne Antwort.

Liest das Sheet Tab "B2B-Email", findet Eintraege mit Status "Versendet"
die kein Antwort haben und mindestens 5 Tage alt sind, und sendet
eine kurze Follow-up Mail.

Usage:
    python tools/follow_up_emails.py --dry-run     # Vorschau ohne Versand
    python tools/follow_up_emails.py               # Alle faelligen Follow-ups senden
    python tools/follow_up_emails.py --days 3      # Bereits nach 3 Tagen ohne Antwort
"""

import sys
import os
import imaplib
import smtplib
import argparse
import uuid
import time
import random
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.utils import formatdate
from datetime import datetime, timedelta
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

FOLLOW_UP_STATUSES = {"versendet", "sent", "gesendet"}
ALREADY_DONE = {"follow-up gesendet", "follow-up sent", "kein interesse", "nicht erreichbar"}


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


def parse_date(date_str: str) -> datetime | None:
    """Parst deutsches Datumsformat TT.MM.JJJJ."""
    for fmt in ("%d.%m.%Y", "%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(date_str.strip(), fmt)
        except ValueError:
            continue
    return None


def load_followup_candidates(service, min_days: int) -> list[dict]:
    """Laedt Kontakte die Follow-up brauchen."""
    result = service.spreadsheets().values().get(
        spreadsheetId=SHEET_ID,
        range=f"{SHEET_TAB}!A:J"
    ).execute()
    rows = result.get("values", [])

    if not rows or len(rows) < 2:
        print("Sheet ist leer oder hat nur Header.")
        return []

    cutoff = datetime.now() - timedelta(days=min_days)
    candidates = []

    for i, row in enumerate(rows[1:], start=2):
        while len(row) < 10:
            row.append("")

        name = row[COL_NAME].strip()
        email_addr = row[COL_EMAIL].strip()
        status = row[COL_STATUS].strip().lower()
        reply = row[COL_REPLY].strip()
        sent_at_str = row[COL_SENT_AT].strip()
        notes = row[COL_NOTES].strip()

        if not name or not email_addr:
            continue
        if status not in FOLLOW_UP_STATUSES:
            continue
        if status in ALREADY_DONE:
            continue
        if reply:  # hat bereits geantwortet
            continue

        sent_at = parse_date(sent_at_str)
        if not sent_at:
            continue
        if sent_at > cutoff:
            continue  # noch nicht alt genug

        # Betreff aus Notizen extrahieren
        betreff = ""
        if notes.startswith("Betreff:"):
            betreff = notes[len("Betreff:"):].strip()
        elif notes:
            betreff = notes.strip()

        candidates.append({
            "row": i,
            "name": name,
            "email": email_addr,
            "original_betreff": betreff,
            "sent_at": sent_at,
            "days_ago": (datetime.now() - sent_at).days,
        })

    # Dedup: pro Email-Adresse nur 1 Follow-up (neueste Zeile)
    seen_emails: set[str] = set()
    unique: list[dict] = []
    for c in candidates:
        key = c["email"].lower()
        if key not in seen_emails:
            seen_emails.add(key)
            unique.append(c)
    candidates = unique

    return candidates


def build_followup_subject(original_betreff: str) -> str:
    """Baut den Follow-up Betreff."""
    if original_betreff:
        return f"Re: {original_betreff}"
    return "Kurze Nachfrage — PropAnalyzer"


def build_followup_body(contact: dict) -> str:
    """Generiert den Follow-up Text."""
    return (
        f"Hallo {contact['name']} Team,\n\n"
        f"ich wollte kurz nachfragen, ob meine Nachricht von vor "
        f"{contact['days_ago']} Tagen angekommen ist.\n\n"
        f"Falls es derzeit kein passendes Timing ist, kein Problem — "
        f"ich melde mich zu einem anderen Zeitpunkt wieder.\n\n"
        f"Falls Sie Fragen haben, antworten Sie gerne auf diese Mail.\n\n"
        f"Viele Grüße,\n"
        f"Chimezie Obi\n"
        f"KI-Automatisierungen für Handwerk\n"
        f"{SENDER_EMAIL}"
    )


def build_message(contact: dict) -> MIMEText:
    domain = SENDER_EMAIL.split("@")[-1] if "@" in SENDER_EMAIL else "mail.de"
    msg = MIMEText(build_followup_body(contact), "plain", "utf-8")
    msg["Subject"] = build_followup_subject(contact["original_betreff"])
    msg["From"] = f"{SENDER_NAME} <{SENDER_EMAIL}>"
    msg["To"] = contact["email"]
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = f"<{uuid.uuid4()}@{domain}>"
    return msg


def log_error(firma: str, email: str, fehler: str) -> None:
    log_path = Path(__file__).parent.parent / ".tmp" / "send_errors.log"
    log_path.parent.mkdir(exist_ok=True)
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(log_path, "a", encoding="utf-8") as f:
        f.write(f"[{ts}] FOLLOW-UP FEHLER | {firma} | {email} | {fehler}\n")


def mark_followup_sent(service, row: int) -> None:
    today = datetime.now().strftime("%d.%m.%Y")
    service.spreadsheets().values().batchUpdate(
        spreadsheetId=SHEET_ID,
        body={
            "valueInputOption": "RAW",
            "data": [
                {"range": f"{SHEET_TAB}!F{row}", "values": [["Follow-up gesendet"]]},
                {"range": f"{SHEET_TAB}!G{row}", "values": [[today]]},
            ],
        }
    ).execute()


def main():
    parser = argparse.ArgumentParser(description="Follow-up Emails senden")
    parser.add_argument("--dry-run", action="store_true", help="Kein Versand, nur Vorschau")
    parser.add_argument("--days", type=int, default=5, help="Mindest-Wartezeit in Tagen (default: 5)")
    args = parser.parse_args()

    load_env()
    global SENDER_EMAIL, SHEET_ID
    SENDER_EMAIL = os.getenv("HANDWERK_SENDER_EMAIL", "chimezie@propanalyzer.de")
    SHEET_ID = get_env("HANDWERK_SHEET_ID")
    password = get_env("IONOS_EMAIL_PASSWORD")

    print(f"\n{'='*70}")
    print(f"Handwerk Follow-up Versand")
    print(f"Mindest-Wartezeit: {args.days} Tage ohne Antwort")
    print(f"Modus: {'DRY RUN (kein Versand)' if args.dry_run else 'LIVE'}")
    print(f"{'='*70}\n")

    service = get_sheet_service()
    candidates = load_followup_candidates(service, args.days)

    if not candidates:
        print(f"Keine Kontakte gefunden, die >= {args.days} Tage auf Antwort warten.")
        return 0

    print(f"Gefunden: {len(candidates)} Follow-up Kandidaten\n")
    for c in candidates:
        print(f"  - {c['name']} <{c['email']}> — vor {c['days_ago']} Tagen kontaktiert")

    if args.dry_run:
        print(f"\n[DRY RUN] {len(candidates)} Follow-ups wuerden versendet.")
        return 0

    print()
    sent = 0
    failed = 0

    def build_smtp() -> smtplib.SMTP:
        smtp = smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=30)
        smtp.ehlo()
        smtp.starttls()
        smtp.login(SENDER_EMAIL, password)
        return smtp

    try:
        imap = imaplib.IMAP4_SSL(IMAP_HOST, IMAP_PORT)
        imap.login(SENDER_EMAIL, password)

        smtp = build_smtp()
        print(f"SMTP + IMAP verbunden — sende {len(candidates)} Follow-ups...\n")

        for i, c in enumerate(candidates, 1):
            subj = build_followup_subject(c["original_betreff"])
            print(f"[{i}/{len(candidates)}] {c['name']} | Betreff: {subj}", end=" ... ", flush=True)
            try:
                msg = build_message(c)
                raw = msg.as_bytes()
                smtp.sendmail(SENDER_EMAIL, c["email"], raw)
                try:
                    imap_date = imaplib.Time2Internaldate(time.time())
                    imap.append('"Gesendete Objekte"', None, imap_date, raw)
                except Exception:
                    pass
                mark_followup_sent(service, c["row"])
                print("OK")
                sent += 1
            except (smtplib.SMTPServerDisconnected, smtplib.SMTPResponseException) as e:
                # Reconnect bei Session-Limit (451) oder Verbindungsabbruch
                print(f"reconnect ({e}...", end=" ", flush=True)
                try:
                    try:
                        smtp.quit()
                    except Exception:
                        pass
                    time.sleep(2)
                    smtp = build_smtp()
                    msg = build_message(c)
                    raw = msg.as_bytes()
                    smtp.sendmail(SENDER_EMAIL, c["email"], raw)
                    try:
                        imap_date = imaplib.Time2Internaldate(time.time())
                        imap.append('"Gesendete Objekte"', None, imap_date, raw)
                    except Exception:
                        pass
                    mark_followup_sent(service, c["row"])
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

            if i < len(candidates):
                time.sleep(random.uniform(3.0, 6.0))

        smtp.quit()
        imap.logout()

    except smtplib.SMTPAuthenticationError:
        print("\nFEHLER: SMTP Login fehlgeschlagen. Prüfe IONOS_EMAIL_PASSWORD in .env")
        return 1
    except Exception as e:
        print(f"\nFEHLER: {e}")
        return 1

    print(f"\n{'='*70}")
    print(f"Fertig: {sent} Follow-ups versendet, {failed} fehlgeschlagen")
    print(f"Sheet: https://docs.google.com/spreadsheets/d/{SHEET_ID}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
