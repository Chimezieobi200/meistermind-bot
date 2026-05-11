"""
fix_umlaut_emails.py — Ersetzt ae/oe/ue durch echte Umlaute in B2B Cold-Emails.

Liest Cold-Emails aus Google Sheet Tab "B2B-Email" (Spalten I + J),
fixte alle Umlaut-Ersetzungen (ae->ae, oe->oe, ue->ue, ss->ss) und
schreibt zurueck ins Sheet + aktualisiert .tmp/b2b_emails_ready.txt.

Usage:
    python tools/fix_umlaut_emails.py --dry-run   # Nur Terminal-Vorschau
    python tools/fix_umlaut_emails.py             # Terminal + Sheet + TXT-Update
"""

import sys
import argparse
from pathlib import Path

# Windows Terminal: UTF-8 Output erzwingen
if sys.platform == "win32":
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

sys.path.insert(0, str(Path(__file__).parent.parent))
from tools.utils import load_env, tmp_path

SHEET_ID = "1snvW8c_FRN0R0TPKaQ74lwBzVJjwJCK_Za_rsVJDrQs"

# Ersetzungsliste: (falsch, korrekt) — laengste zuerst um Teilwort-Konflikte zu vermeiden
REPLACEMENTS = [
    # Kompositum-Varianten mit Bindestrich zuerst
    ("STR-Profitabilitaet", "STR-Profitabilität"),
    ("STR-Rentabilitaet",   "STR-Rentabilität"),
    ("Eigentuemer-Kommunikation", "Eigentümer-Kommunikation"),
    ("Eigentuemer-Basis",   "Eigentümer-Basis"),
    # Lange Woerter zuerst
    ("Rentabilitaetsanalyse", "Rentabilitätsanalyse"),
    ("massgeschneiderter",  "maßgeschneiderter"),
    ("massgeschneiderten",  "maßgeschneiderten"),
    ("massgeschneidert",    "maßgeschneidert"),
    ("unabhaengigen",       "unabhängigen"),
    ("unabhaengig",         "unabhängig"),
    ("vollstaendigen",      "vollständigen"),
    ("vollstaendige",       "vollständige"),
    ("vollstaendig",        "vollständig"),
    ("Rentabilitaets",      "Rentabilitäts"),
    ("Rentabilitaet",       "Rentabilität"),
    ("Profitabilitaet",     "Profitabilität"),
    ("Eigentueumern",       "Eigentümern"),
    ("Eigentuemern",        "Eigentümern"),
    ("Eigentueumer",        "Eigentümer"),
    ("Eigentuemer",         "Eigentümer"),
    ("einfliessen",         "einfließen"),
    ("ausschoepfen",        "ausschöpfen"),
    ("ausschoepft",         "ausschöpft"),
    ("uebernehmen",         "übernehmen"),
    ("verknuepfen",         "verknüpfen"),
    ("verknuepft",          "verknüpft"),
    ("einfuehren",          "einführen"),
    ("Gespraeche",          "Gespräche"),
    ("Gespraech",           "Gespräch"),
    ("Loesungen",           "Lösungen"),
    ("taeglichen",          "täglichen"),
    ("taeglich",            "täglich"),
    ("staendige",           "ständige"),
    ("staendig",            "ständig"),
    ("Staedte",             "Städte"),
    ("Staedten",            "Städten"),
    ("Darueber",            "Darüber"),
    ("darueber",            "darüber"),
    ("Ausserdem",           "Außerdem"),
    ("ausserdem",           "außerdem"),
    ("Haettet",             "Hättet"),
    ("haettet",             "hättet"),
    ("Haetten",             "Hätten"),
    ("haetten",             "hätten"),
    ("Waere",               "Wäre"),
    ("waere",               "wäre"),
    ("naechsten",           "nächsten"),
    ("naechster",           "nächster"),
    ("naechste",            "nächste"),
    ("groessten",           "größten"),
    ("groesseren",          "größeren"),
    ("groesste",            "größte"),
    ("groesser",            "größer"),
    ("moeblierten",         "möblierten"),
    ("moebliertes",         "möbliertes"),
    ("moebliert",           "möbliert"),
    ("moechtten",           "möchten"),
    ("moechten",            "möchten"),
    ("moechtest",           "möchtest"),
    ("moechtet",            "möchtet"),
    ("moechte",             "möchte"),
    ("koennten",            "könnten"),
    ("koennen",             "können"),
    ("koennte",             "könnte"),
    ("koennt",              "könnt"),
    ("wuerden",             "würden"),
    ("wuerdet",             "würdet"),
    ("wuerde",              "würde"),
    ("muessen",             "müssen"),
    ("Gruesse",             "Grüße"),
    ("Gruender",            "Gründer"),
    ("Gruendern",           "Gründern"),
    ("frueher",             "früher"),
    ("fruher",              "früher"),
    ("spaeter",             "später"),
    ("Spaeter",             "Später"),
    ("laesst",              "lässt"),
    ("Loesung",             "Lösung"),
    ("Uebernehmen",         "Übernehmen"),
    ("Ueber",               "Über"),
    ("ueber",               "über"),
    ("Fuer",                "Für"),
    ("fuer",                "für"),
    # Typo-Variante ohne 'e' (KI hat manchmal 'taeglich' als 'taglich' ausgegeben)
    ("taglich",             "täglich"),
]


def fix_umlauts(text: str) -> str:
    """Ersetzt alle Umlaut-Ersetzungen in einem Text durch echte Umlaute.

    Benutzt einfaches str.replace() (case-sensitiv) — beide Gross-/Kleinschreibvarianten
    sind in der REPLACEMENTS-Liste enthalten. Laengere Woerter werden zuerst ersetzt
    um Teilwort-Konflikte zu vermeiden.
    """
    for wrong, correct in REPLACEMENTS:
        text = text.replace(wrong, correct)
    return text


def get_sheet_service():
    """Gibt den Google Sheets Service zurueck oder None bei Fehler."""
    try:
        from google.oauth2.credentials import Credentials
        from google.auth.transport.requests import Request
        from googleapiclient.discovery import build
    except ImportError:
        print("WARNUNG: Google-Bibliotheken nicht installiert.")
        return None

    token_path = Path(__file__).parent.parent / "token.json"
    if not token_path.exists():
        print("WARNUNG: token.json fehlt.")
        return None

    creds = Credentials.from_authorized_user_file(
        str(token_path), ["https://www.googleapis.com/auth/spreadsheets"]
    )
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        token_path.write_text(creds.to_json(), encoding="utf-8")

    return build("sheets", "v4", credentials=creds)


def read_sheet_emails(service) -> list[dict]:
    """Liest alle Zeilen aus Tab 'B2B-Email' (Spalten A bis K)."""
    result = service.spreadsheets().values().get(
        spreadsheetId=SHEET_ID,
        range="B2B-Email!A:K"
    ).execute()
    rows = result.get("values", [])
    if len(rows) < 2:
        return []

    emails = []
    for i, row in enumerate(rows[1:], start=2):
        name = row[0] if len(row) > 0 else ""
        notizen = row[8] if len(row) > 8 else ""   # Spalte I = Index 8
        cold_email = row[9] if len(row) > 9 else ""  # Spalte J = Index 9
        emails.append({
            "row": i,
            "name": name,
            "notizen": notizen,
            "cold_email": cold_email,
        })
    return emails


def update_sheet(service, fixed_emails: list[dict]) -> int:
    """Schreibt fixte Emails zurueck ins Sheet (Spalten I + J)."""
    updates = []
    for e in fixed_emails:
        row = e["row"]
        if e.get("notizen_fixed"):
            updates.append({
                "range": f"B2B-Email!I{row}",
                "values": [[e["notizen_fixed"]]],
            })
        if e.get("cold_email_fixed"):
            updates.append({
                "range": f"B2B-Email!J{row}",
                "values": [[e["cold_email_fixed"]]],
            })

    if not updates:
        return 0

    service.spreadsheets().values().batchUpdate(
        spreadsheetId=SHEET_ID,
        body={"valueInputOption": "RAW", "data": updates},
    ).execute()
    return len(updates)


def fix_txt_file(txt_path: Path) -> int:
    """Fixte Umlaute in der lokalen TXT-Datei. Gibt Anzahl Aenderungen zurueck."""
    if not txt_path.exists():
        print(f"TXT-Datei nicht gefunden: {txt_path}")
        return 0

    original = txt_path.read_text(encoding="utf-8")
    fixed = fix_umlauts(original)

    if original == fixed:
        return 0

    txt_path.write_text(fixed, encoding="utf-8")
    # Zaehle Aenderungen grob
    changes = sum(1 for a, b in zip(original, fixed) if a != b)
    return changes


def main():
    parser = argparse.ArgumentParser(description="Umlaute in B2B Cold-Emails fixen")
    parser.add_argument("--dry-run", action="store_true",
                        help="Nur Vorschau, kein Sheet-Update und kein TXT-Ueberschreiben")
    args = parser.parse_args()

    load_env()

    print(f"\n{'='*70}")
    print("PropAnalyzer B2B Emails — Umlaut-Fix")
    print(f"{'='*70}\n")

    # TXT-Datei fixen
    txt_path = tmp_path("b2b_emails_ready.txt")
    if txt_path.exists():
        original_txt = txt_path.read_text(encoding="utf-8")
        fixed_txt = fix_umlauts(original_txt)

        if original_txt == fixed_txt:
            print("TXT-Datei: Keine Aenderungen noetig (bereits korrekte Umlaute)")
        else:
            # Zeige was sich geaendert hat
            orig_lines = original_txt.splitlines()
            fixed_lines = fixed_txt.splitlines()
            changes_shown = 0
            for i, (o, f) in enumerate(zip(orig_lines, fixed_lines)):
                if o != f and changes_shown < 20:
                    print(f"  Zeile {i+1}: {o.strip()}")
                    print(f"        -> {f.strip()}")
                    changes_shown += 1

            if not args.dry_run:
                txt_path.write_text(fixed_txt, encoding="utf-8")
                print(f"\nTXT-Datei aktualisiert: {txt_path}")
            else:
                print(f"\n[DRY RUN] TXT-Datei wuerde aktualisiert: {txt_path}")
    else:
        print(f"TXT-Datei nicht gefunden: {txt_path}")

    # Google Sheet fixen
    print(f"\n{'='*70}")
    print("Google Sheet wird verarbeitet...")
    service = get_sheet_service()
    if service is None:
        print("Sheet-Update uebersprungen (kein Zugang).")
        return 0

    emails = read_sheet_emails(service)
    if not emails:
        print("Keine Daten im Sheet gefunden.")
        return 0

    fixed_emails = []
    total_changes = 0

    for e in emails:
        entry = {"row": e["row"], "name": e["name"]}
        changed = False

        # Spalte I (Notizen / Betreff)
        if e["notizen"]:
            fixed_notizen = fix_umlauts(e["notizen"])
            if fixed_notizen != e["notizen"]:
                entry["notizen_fixed"] = fixed_notizen
                changed = True
                print(f"  {e['name']} Betreff: {e['notizen'][:60]}")
                print(f"           -> {fixed_notizen[:60]}")

        # Spalte J (Cold-Email)
        if e["cold_email"]:
            fixed_email = fix_umlauts(e["cold_email"])
            if fixed_email != e["cold_email"]:
                entry["cold_email_fixed"] = fixed_email
                changed = True
                # Erste geaenderte Zeile anzeigen
                orig_lines = e["cold_email"].splitlines()
                fixed_lines = fixed_email.splitlines()
                for o, f in zip(orig_lines, fixed_lines):
                    if o != f:
                        print(f"  {e['name']} Email: {o.strip()[:60]}")
                        print(f"          -> {f.strip()[:60]}")
                        break

        if changed:
            fixed_emails.append(entry)
            total_changes += 1

    if total_changes == 0:
        print("Sheet: Keine Aenderungen noetig (bereits korrekte Umlaute).")
        return 0

    print(f"\n{total_changes} Firmen benoetigen Korrekturen.")

    if not args.dry_run:
        n = update_sheet(service, fixed_emails)
        print(f"Sheet aktualisiert: {n} Felder geschrieben.")
        print(f"Sheet: https://docs.google.com/spreadsheets/d/{SHEET_ID}")
    else:
        print("[DRY RUN] Sheet-Update uebersprungen.")

    return 0


if __name__ == "__main__":
    sys.exit(main())
