"""
check_bounces.py — Bounce-Monitor mit automatischem Retry.

Ablauf nach dem Versand:
1. Einloggen ins IONOS-Postfach (IMAP)
2. Posteingang nach Bounce-Emails durchsuchen (Mailer-Daemon, Unzustellbar usw.)
3. Fehlgeschlagene Email-Adresse extrahieren
4. Neue Email-Adresse auf der Firmenwebsite suchen (Impressum/Kontakt)
5a. Neue Adresse gefunden → Email erneut senden + Sheet aktualisieren
5b. Keine Adresse gefunden → als "Bounce" im Sheet markieren
6. Bounce-Email aus Posteingang in "Bounces"-Ordner verschieben

Usage:
    python tools/check_bounces.py           # Live-Betrieb
    python tools/check_bounces.py --dry-run # Nur anzeigen, nichts senden
"""

import sys
import re
import email
import imaplib

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
import smtplib
import argparse
import uuid
import time
import json
from datetime import datetime
from pathlib import Path
from email.header import decode_header
from email.mime.text import MIMEText
from email.utils import formatdate
from urllib.parse import urlparse

import requests

sys.path.insert(0, str(Path(__file__).parent.parent))
from tools.utils import load_env, get_env

IMAP_HOST = "imap.ionos.de"
IMAP_PORT = 993
SMTP_HOST = "smtp.ionos.de"
SMTP_PORT = 587
BOUNCE_FOLDER = "Bounces"
SHEET_TAB = "Handwerk-Email"
SENDER_NAME = "Chimezie Obi"

COL_NAME = 0
COL_TYPE = 1
COL_CITY = 2
COL_URL = 3
COL_EMAIL = 4
COL_STATUS = 5
COL_SENT_AT = 6
COL_NOTES = 8
COL_BODY = 9

BOUNCE_SUBJECTS = [
    "undeliverable", "unzustellbar", "delivery failed", "delivery failure",
    "delivery status notification", "mail delivery failed", "returned mail",
    "failure notice", "non-delivery", "non delivery",
]

SKIP_EMAIL_PATTERNS = ["noreply", "no-reply", "donotreply", "newsletter", "abuse", "spam"]
SKIP_EMAIL_DOMAINS = ["mysite.com", "wix.com", "squarespace.com", "example.com", "test.de"]
PLACEHOLDER_DOMAINS = ("domain.com", "beispiel.de", "example.org", "mustermann.de", "placeholder.com")
SKIP_IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".gif", ".svg", ".webp", ".ico", ".bmp")

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept-Language": "de-DE,de;q=0.9",
}


# ── IMAP-Hilfsfunktionen ─────────────────────────────────────────────────────

def find_sent_folder(imap) -> str | None:
    """Gibt den IMAP-Gesendet-Ordner zurück — erkennt ihn am \\Sent-Flag oder Namen."""
    _, folders = imap.list()
    by_flag = None
    by_name = None
    for f in folders:
        if not f:
            continue
        decoded = f.decode() if isinstance(f, bytes) else f
        parts = decoded.rsplit('"', 2)
        if len(parts) >= 2 and parts[-1].strip() == "":
            name = parts[-2].strip()
        else:
            name = decoded.rsplit(" ", 1)[-1].strip().strip('"')
        if not name:
            continue
        if r"\Sent" in decoded or "\\Sent" in decoded:
            by_flag = f'"{name}"'
        if any(kw in name.lower() for kw in ["sent", "gesend", "gesendet"]):
            by_name = f'"{name}"'
    return by_flag or by_name


def ensure_bounce_folder(imap) -> None:
    _, folders = imap.list()
    existing = [(f.decode() if isinstance(f, bytes) else f).lower() for f in folders if f]
    if not any(BOUNCE_FOLDER.lower() in f for f in existing):
        imap.create(BOUNCE_FOLDER)
        print(f"  Ordner '{BOUNCE_FOLDER}' erstellt.")


def find_bounce_uids(imap) -> list[bytes]:
    imap.select("INBOX")
    all_uids: set[bytes] = set()
    for term in [
        '(FROM "mailer-daemon")', '(FROM "postmaster")',
        '(SUBJECT "undeliverable")', '(SUBJECT "unzustellbar")',
        '(SUBJECT "delivery failed")', '(SUBJECT "delivery failure")',
        '(SUBJECT "failure notice")', '(SUBJECT "returned mail")',
        '(SUBJECT "non-delivery")',
    ]:
        try:
            _, data = imap.search(None, term)
            if data and data[0]:
                for uid in data[0].split():
                    all_uids.add(uid)
        except Exception:
            continue
    return list(all_uids)


# ── Email-Parsing ─────────────────────────────────────────────────────────────

def decode_subject(raw: str) -> str:
    parts = decode_header(raw)
    out = []
    for part, charset in parts:
        if isinstance(part, bytes):
            out.append(part.decode(charset or "utf-8", errors="replace"))
        else:
            out.append(part)
    return "".join(out)


def is_bounce_msg(subject: str, from_addr: str) -> bool:
    if "mailer-daemon" in from_addr.lower() or "postmaster" in from_addr.lower():
        return True
    return any(kw in subject.lower() for kw in BOUNCE_SUBJECTS)


def extract_failed_email(msg: email.message.Message, sender: str) -> str | None:
    # 1. DSN-Header (RFC 3464 Standard)
    for part in msg.walk():
        if part.get_content_type() == "message/delivery-status":
            payload = part.get_payload(decode=True)
            if isinstance(payload, bytes):
                text = payload.decode("utf-8", errors="replace")
            elif isinstance(payload, list):
                text = "\n".join(p.as_string() if hasattr(p, "as_string") else str(p) for p in payload)
            else:
                text = str(payload)
            for line in text.splitlines():
                if line.lower().startswith(("final-recipient:", "original-recipient:")):
                    m = re.search(r"[\w.+-]+@[\w.-]+\.\w+", line)
                    if m:
                        return m.group(0).lower()

    # 2. Regex-Fallback im Plaintext-Body
    body = ""
    for part in msg.walk():
        if part.get_content_type() in ("text/plain", "text/html"):
            raw = part.get_payload(decode=True)
            if raw:
                body += raw.decode("utf-8", errors="replace") + "\n"

    for addr in re.findall(r"[\w.+-]+@[\w.-]+\.\w+", body):
        lower = addr.lower()
        if any(x in lower for x in ["mailer-daemon", "postmaster", "noreply", "no-reply"]):
            continue
        if lower == sender.lower():
            continue
        return lower

    return None


# ── Neue Email auf Website suchen ─────────────────────────────────────────────

def _find_contact_urls(website: str) -> list[str]:
    urls = [website]
    try:
        resp = requests.get(website, headers=HEADERS, timeout=8, allow_redirects=True)
        parsed = urlparse(website)
        base = f"{parsed.scheme}://{parsed.netloc}"
        for pattern in [
            r'href=["\']([^"\']*impressum[^"\']*)["\']',
            r'href=["\']([^"\']*kontakt[^"\']*)["\']',
            r'href=["\']([^"\']*contact[^"\']*)["\']',
        ]:
            for url in re.findall(pattern, resp.text, re.IGNORECASE)[:1]:
                if url.startswith("http"):
                    urls.append(url)
                elif url.startswith("/"):
                    urls.append(f"{base}{url}")
                else:
                    urls.append(f"{base}/{url}")
        direct = re.findall(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}", resp.text)
        if direct:
            urls.insert(0, f"__direct__{direct[0]}")
    except Exception:
        pass
    return urls


def _extract_email_from_html(html: str, client) -> str:
    text = re.sub(r"<[^>]+>", " ", html)
    text = re.sub(r"\s+", " ", text).strip()[:3000]
    try:
        msg = client.messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=100,
            messages=[{"role": "user", "content": (
                f"Extrahiere die Kontakt-Email aus diesem deutschen Impressum-Text.\n\n"
                f"TEXT: {text}\n\n"
                f'Antworte NUR mit JSON: {{"email": "..."}}'
            )}],
        )
        raw = msg.content[0].text.strip()
        raw = re.sub(r"```(?:json)?", "", raw).strip().rstrip("`")
        return json.loads(raw).get("email", "")
    except Exception:
        emails = re.findall(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}", html)
        return emails[0] if emails else ""


def _is_valid(addr: str) -> bool:
    if not addr or "@" not in addr:
        return False
    lower = addr.lower()
    if any(p in lower for p in SKIP_EMAIL_PATTERNS):
        return False
    domain = lower.split("@")[-1]
    if domain in SKIP_EMAIL_DOMAINS or domain in PLACEHOLDER_DOMAINS:
        return False
    if any(domain.endswith(ext) for ext in SKIP_IMAGE_EXTENSIONS):
        return False
    if "." not in domain:
        return False
    local = lower.split("@")[0]
    if any(ext.lstrip(".") in local for ext in SKIP_IMAGE_EXTENSIONS):
        return False
    return True


def find_new_email(website: str, client) -> str | None:
    if not website:
        return None
    try:
        for url in _find_contact_urls(website):
            if url.startswith("__direct__"):
                candidate = url[len("__direct__"):]
                if _is_valid(candidate):
                    return candidate.lower()
            else:
                try:
                    resp = requests.get(url, headers=HEADERS, timeout=7)
                    addr = _extract_email_from_html(resp.text, client).strip()
                    if _is_valid(addr):
                        return addr.lower()
                except Exception:
                    continue
    except Exception:
        pass
    return None


# ── Google Sheets ─────────────────────────────────────────────────────────────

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
    result = service.spreadsheets().values().get(
        spreadsheetId=sheet_id, range=f"{SHEET_TAB}!A:J"
    ).execute()
    contacts = []
    for i, row in enumerate(result.get("values", [])[1:], start=2):
        while len(row) < 10:
            row.append("")
        addr = row[COL_EMAIL].strip().lower()
        if addr:
            contacts.append({
                "row": i,
                "email": addr,
                "name": row[COL_NAME].strip(),
                "url": row[COL_URL].strip(),
                "notes": row[COL_NOTES].strip(),
                "body": row[COL_BODY].strip(),
                "status": row[COL_STATUS].strip(),
            })
    return contacts


def mark_bounce(service, sheet_id: str, row: int) -> None:
    today = datetime.now().strftime("%d.%m.%Y")
    service.spreadsheets().values().batchUpdate(
        spreadsheetId=sheet_id,
        body={"valueInputOption": "RAW", "data": [
            {"range": f"{SHEET_TAB}!F{row}", "values": [["Bounce"]]},
            {"range": f"{SHEET_TAB}!I{row}", "values": [[f"Bounce {today} – kein Ersatz"]]},
        ]},
    ).execute()


def mark_resent(service, sheet_id: str, row: int, new_email: str, old_email: str) -> None:
    today = datetime.now().strftime("%d.%m.%Y")
    service.spreadsheets().values().batchUpdate(
        spreadsheetId=sheet_id,
        body={"valueInputOption": "RAW", "data": [
            {"range": f"{SHEET_TAB}!E{row}", "values": [[new_email]]},
            {"range": f"{SHEET_TAB}!F{row}", "values": [["Versendet"]]},
            {"range": f"{SHEET_TAB}!G{row}", "values": [[today]]},
            {"range": f"{SHEET_TAB}!I{row}", "values": [[f"Bounce → {new_email}"]]},
        ]},
    ).execute()


# ── Email senden ──────────────────────────────────────────────────────────────

def send_retry(smtp, imap, sent_folder, contact: dict, new_email: str, sender_email: str) -> None:
    notes = contact["notes"]
    betreff = notes[len("Betreff:"):].strip() if notes.startswith("Betreff:") else notes
    betreff = betreff or f"Anfrage an {contact['name']}"

    domain = sender_email.split("@")[-1]
    msg = MIMEText(contact["body"], "plain", "utf-8")
    msg["Subject"] = betreff
    msg["From"] = f"{SENDER_NAME} <{sender_email}>"
    msg["To"] = new_email
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = f"<{uuid.uuid4()}@{domain}>"
    raw = msg.as_bytes()

    smtp.sendmail(sender_email, new_email, raw)

    if sent_folder:
        try:
            imap.append(sent_folder, None, imaplib.Time2Internaldate(time.time()), raw)
        except Exception:
            pass


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Bounce-Check mit Auto-Retry")
    parser.add_argument("--dry-run", action="store_true", help="Nur anzeigen, kein Versand")
    args = parser.parse_args()

    load_env()
    sender_email = get_env("HANDWERK_SENDER_EMAIL")
    password = get_env("IONOS_EMAIL_PASSWORD")
    sheet_id = get_env("HANDWERK_SHEET_ID")
    anthropic_key = get_env("ANTHROPIC_API_KEY")

    import anthropic
    client = anthropic.Anthropic(api_key=anthropic_key)

    print(f"\n{'='*70}")
    print(f"Bounce-Check mit Auto-Retry")
    print(f"Postfach: {sender_email}")
    print(f"Modus:    {'DRY RUN' if args.dry_run else 'LIVE'}")
    print(f"{'='*70}\n")

    # IMAP verbinden
    print("Verbinde mit IMAP...", end=" ", flush=True)
    imap = imaplib.IMAP4_SSL(IMAP_HOST, IMAP_PORT)
    imap.login(sender_email, password)
    print("OK")

    ensure_bounce_folder(imap)
    sent_folder = find_sent_folder(imap)
    if sent_folder:
        print(f"Gesendet-Ordner: {sent_folder}")

    print("Suche Bounce-Emails...", end=" ", flush=True)
    uids = find_bounce_uids(imap)
    print(f"{len(uids)} gefunden\n")

    if not uids:
        print("Keine Bounces — alles in Ordnung.")
        imap.logout()
        return 0

    # Sheet laden
    service = get_sheet_service()
    contacts = load_contacts(service, sheet_id)
    by_email = {c["email"]: c for c in contacts}

    # SMTP für Retry
    smtp = None
    if not args.dry_run:
        smtp = smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=30)
        smtp.ehlo()
        smtp.starttls()
        smtp.login(sender_email, password)

    retry_ok, no_alt, unknown = [], [], []

    imap.select("INBOX")

    for uid in uids:
        _, data = imap.fetch(uid, "(RFC822)")
        if not data or not data[0]:
            continue

        msg = email.message_from_bytes(data[0][1])
        subject = decode_subject(msg.get("Subject", ""))
        from_addr = msg.get("From", "")

        if not is_bounce_msg(subject, from_addr):
            continue

        failed = extract_failed_email(msg, sender_email)

        print(f"─ Bounce: {subject[:55]}")
        print(f"  Fehlgeschlagen: {failed or 'nicht erkennbar'}")

        if not failed or failed not in by_email:
            print(f"  → kein Treffer im Sheet\n")
            unknown.append(failed or "?")
            continue

        c = by_email[failed]
        print(f"  Firma:   {c['name']} (Zeile {c['row']})")
        print(f"  Website: {c['url'] or '—'}")
        print(f"  Suche neue Email...", end=" ", flush=True)

        new_email = find_new_email(c["url"], client)

        if new_email and new_email != failed:
            print(f"gefunden → {new_email}")
            if not args.dry_run:
                send_retry(smtp, imap, sent_folder, c, new_email, sender_email)
                mark_resent(service, sheet_id, c["row"], new_email, failed)
                imap.select("INBOX")
                imap.copy(uid, BOUNCE_FOLDER)
                imap.store(uid, "+FLAGS", "\\Deleted")
                print(f"  → Email erneut gesendet ✓")
            else:
                print(f"  [DRY RUN] würde an {new_email} senden")
            retry_ok.append({"name": c["name"], "alt": f"{failed} → {new_email}"})
        else:
            print(f"keine gefunden")
            if not args.dry_run:
                mark_bounce(service, sheet_id, c["row"])
                imap.select("INBOX")
                imap.copy(uid, BOUNCE_FOLDER)
                imap.store(uid, "+FLAGS", "\\Deleted")
                print(f"  → Als 'Bounce' markiert")
            else:
                print(f"  [DRY RUN] würde als 'Bounce' markieren")
            no_alt.append(c["name"])

        print()

    if not args.dry_run:
        imap.expunge()
        if smtp:
            try:
                smtp.quit()
            except Exception:
                pass

    imap.logout()

    print(f"{'='*70}")
    print(f"Ergebnis:")
    print(f"  ✓ Erneut gesendet:      {len(retry_ok)}")
    print(f"  ✗ Bounce (kein Ersatz): {len(no_alt)}")
    print(f"  ? Unbekannt:            {len(unknown)}")

    if retry_ok:
        print("\nErfolgreich erneut gesendet:")
        for r in retry_ok:
            print(f"  {r['name']}: {r['alt']}")
    if no_alt:
        print("\nKein Ersatz gefunden (manuell prüfen):")
        for name in no_alt:
            print(f"  - {name}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
