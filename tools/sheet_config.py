"""
sheet_config.py — Config-Tab im Google Sheet lesen und schreiben.

Legt einen "Config"-Tab im bestehenden Outreach-Sheet an und befuellt ihn
mit den Konfigurationsdaten fuer alle drei Lead-Tools:
  - YouTube Keywords      (Spalte A)
  - Reddit Subreddits     (Spalte C)
  - LinkedIn Zielgruppen  (Spalten E, F, G)

Die drei Lead-Tools lesen ihre Konfiguration von hier.
Ist der Tab nicht erreichbar, wird auf die hardcodierten Standardwerte
zurueckgefallen.

Usage:
    python tools/sheet_config.py           # Tab erstellen falls nicht vorhanden
    python tools/sheet_config.py --reset   # Tab komplett mit Standardwerten neu befuellen
"""

import sys
import os
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from tools.utils import load_env, tmp_path

CONFIG_TAB = "Config"
SHEET_ID_FILE = "influencer_sheet_id.txt"
SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]

# ── Standardwerte (Fallback wenn Sheet nicht erreichbar) ──────────────────────

DEFAULT_YOUTUBE_KEYWORDS = [
    "Immobilien Investment Deutschland",
    "Airbnb Wohnung vermieten",
    "Rendite Immobilien Berechnung",
    "Ferienunterkunft Investment",
    "Wohnung kaufen Deutschland 2025",
    "Kurzzeitvermietung Strategie",
    "Immobilien passives Einkommen",
    "Airbnb Investition Deutschland",
    "STR Investment Germany",
    "Immobilien Rendite berechnen",
]

DEFAULT_REDDIT_SUBREDDITS = [
    "Immobilien",
    "finanzen",
    "personalfinance_de",
    "germany",
]

DEFAULT_LINKEDIN_TARGETS = [
    {
        "type": "Immobilien-Investor",
        "description": "Privatpersonen die in Immobilien investieren",
        "hint": "Suche nach Personen die Woerter wie 'Immobilien', 'Investor', 'Rendite' im Profil haben",
    },
    {
        "type": "Airbnb-Host",
        "description": "Personen die Wohnungen kurzzeitig vermieten",
        "hint": "Suche nach 'Airbnb Host', 'Ferienwohnung', 'Kurzzeitvermietung'",
    },
    {
        "type": "Immobilienmakler",
        "description": "Makler die Kaufinteressenten kennen",
        "hint": "Suche nach 'Immobilienmakler', 'Real Estate Agent Deutschland'",
    },
    {
        "type": "Finanzberater Immobilien",
        "description": "Berater die Investoren bei Immobilienkauf helfen",
        "hint": "Suche nach 'Finanzberater', 'Vermoegensverwaltung', 'Kapitalanlage Immobilien'",
    },
    {
        "type": "PropTech-Enthusiast",
        "description": "Technologie-affine Immobilien-Interessierte",
        "hint": "Suche nach 'PropTech', 'Real Estate Technology', 'Immo-Startup'",
    },
    {
        "type": "Immobilien-Blogger / Content Creator",
        "description": "Personen die ueber Immobilien schreiben oder Inhalte erstellen",
        "hint": "Suche nach 'Immobilien Blogger', 'Real Estate Content', 'Finanzblogger'",
    },
    {
        "type": "Bautraeger / Entwickler",
        "description": "Personen im Bereich Projektentwicklung und Bautraeger",
        "hint": "Suche nach 'Projektentwickler', 'Bautraeger', 'Real Estate Developer'",
    },
]

# ── Interner Cache (vermeidet mehrfache API-Calls pro Script-Lauf) ─────────────
_config_cache: dict | None = None


# ── Google Sheets Hilfsfunktionen ─────────────────────────────────────────────

def _build_service():
    try:
        from google.oauth2.credentials import Credentials
        from google.auth.transport.requests import Request
        from googleapiclient.discovery import build
    except ImportError:
        return None

    token_file = os.getenv("GOOGLE_TOKEN_FILE", "token.json")
    token_path = Path(__file__).parent.parent / token_file

    if not token_path.exists():
        return None

    creds = Credentials.from_authorized_user_file(str(token_path), SCOPES)
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        token_path.write_text(creds.to_json(), encoding="utf-8")

    return build("sheets", "v4", credentials=creds)


def _get_sheet_id() -> str | None:
    id_file = tmp_path(SHEET_ID_FILE)
    if id_file.exists():
        return id_file.read_text(encoding="utf-8").strip()
    return None


def _get_config_tab_id(service, spreadsheet_id: str) -> int | None:
    """Gibt die interne Tab-ID des Config-Tabs zurueck."""
    spreadsheet = service.spreadsheets().get(spreadsheetId=spreadsheet_id).execute()
    for sheet in spreadsheet.get("sheets", []):
        if sheet["properties"]["title"] == CONFIG_TAB:
            return sheet["properties"]["sheetId"]
    return None


def _ensure_config_tab(service, sheet_id: str) -> None:
    """Legt den Config-Tab an falls er nicht existiert."""
    spreadsheet = service.spreadsheets().get(spreadsheetId=sheet_id).execute()
    sheets = spreadsheet.get("sheets", [])
    tab_exists = any(s["properties"]["title"] == CONFIG_TAB for s in sheets)

    if not tab_exists:
        service.spreadsheets().batchUpdate(
            spreadsheetId=sheet_id,
            body={"requests": [{"addSheet": {"properties": {"title": CONFIG_TAB}}}]},
        ).execute()


def _format_config_tab(service, spreadsheet_id: str) -> None:
    """Wendet Farben, Rahmen und Spaltenbreiten auf den Config-Tab an."""
    tab_id = _get_config_tab_id(service, spreadsheet_id)
    if tab_id is None:
        return

    def rgb(r, g, b):
        return {"red": r / 255, "green": g / 255, "blue": b / 255}

    GREEN  = rgb(52, 168, 83)    # YouTube
    ORANGE = rgb(230, 81, 0)     # Reddit
    BLUE   = rgb(10, 102, 194)   # LinkedIn
    WHITE  = rgb(255, 255, 255)
    LIGHT_GREEN  = rgb(232, 245, 233)
    LIGHT_ORANGE = rgb(255, 243, 224)
    LIGHT_BLUE   = rgb(232, 240, 254)
    GRAY_SEP     = rgb(240, 240, 240)

    num_data_rows = max(
        len(DEFAULT_YOUTUBE_KEYWORDS),
        len(DEFAULT_REDDIT_SUBREDDITS),
        len(DEFAULT_LINKEDIN_TARGETS),
    ) + 1  # +1 fuer Header

    def header_cell(color):
        return {
            "userEnteredFormat": {
                "backgroundColor": color,
                "textFormat": {"bold": True, "foregroundColor": WHITE, "fontSize": 10},
                "horizontalAlignment": "CENTER",
                "verticalAlignment": "MIDDLE",
            }
        }

    def data_cell(bg_color):
        return {
            "userEnteredFormat": {
                "backgroundColor": bg_color,
                "verticalAlignment": "MIDDLE",
                "wrapStrategy": "WRAP",
            }
        }

    def col_range(start, end):
        return {"sheetId": tab_id, "dimension": "COLUMNS", "startIndex": start, "endIndex": end}

    def cell_range(r0, r1, c0, c1):
        return {"sheetId": tab_id, "startRowIndex": r0, "endRowIndex": r1,
                "startColumnIndex": c0, "endColumnIndex": c1}

    def border(color):
        return {"style": "SOLID_MEDIUM", "color": color}

    requests = [
        # ── Zeilehoehe Header ───────────────────────────────────────────────
        {"updateDimensionProperties": {
            "range": {"sheetId": tab_id, "dimension": "ROWS", "startIndex": 0, "endIndex": 1},
            "properties": {"pixelSize": 38}, "fields": "pixelSize",
        }},
        # ── Spaltenbreiten ──────────────────────────────────────────────────
        {"updateDimensionProperties": {"range": col_range(0, 1), "properties": {"pixelSize": 240}, "fields": "pixelSize"}},  # A YouTube
        {"updateDimensionProperties": {"range": col_range(1, 2), "properties": {"pixelSize": 18},  "fields": "pixelSize"}},  # B Trenner
        {"updateDimensionProperties": {"range": col_range(2, 3), "properties": {"pixelSize": 180}, "fields": "pixelSize"}},  # C Reddit
        {"updateDimensionProperties": {"range": col_range(3, 4), "properties": {"pixelSize": 18},  "fields": "pixelSize"}},  # D Trenner
        {"updateDimensionProperties": {"range": col_range(4, 5), "properties": {"pixelSize": 200}, "fields": "pixelSize"}},  # E LinkedIn Typ
        {"updateDimensionProperties": {"range": col_range(5, 6), "properties": {"pixelSize": 260}, "fields": "pixelSize"}},  # F Beschreibung
        {"updateDimensionProperties": {"range": col_range(6, 7), "properties": {"pixelSize": 360}, "fields": "pixelSize"}},  # G Tipp
        # ── Zeile 1 einfrieren ──────────────────────────────────────────────
        {"updateSheetProperties": {
            "properties": {"sheetId": tab_id, "gridProperties": {"frozenRowCount": 1}},
            "fields": "gridProperties.frozenRowCount",
        }},
        # ── Header-Farben ───────────────────────────────────────────────────
        {"repeatCell": {"range": cell_range(0, 1, 0, 1), "cell": header_cell(GREEN),  "fields": "userEnteredFormat"}},
        {"repeatCell": {"range": cell_range(0, 1, 1, 2), "cell": {"userEnteredFormat": {"backgroundColor": GRAY_SEP}}, "fields": "userEnteredFormat"}},
        {"repeatCell": {"range": cell_range(0, 1, 2, 3), "cell": header_cell(ORANGE), "fields": "userEnteredFormat"}},
        {"repeatCell": {"range": cell_range(0, 1, 3, 4), "cell": {"userEnteredFormat": {"backgroundColor": GRAY_SEP}}, "fields": "userEnteredFormat"}},
        {"repeatCell": {"range": cell_range(0, 1, 4, 7), "cell": header_cell(BLUE),   "fields": "userEnteredFormat"}},
        # ── Daten-Hintergrundfarben ─────────────────────────────────────────
        {"repeatCell": {"range": cell_range(1, num_data_rows, 0, 1), "cell": data_cell(LIGHT_GREEN),  "fields": "userEnteredFormat"}},
        {"repeatCell": {"range": cell_range(1, num_data_rows, 1, 2), "cell": data_cell(GRAY_SEP),     "fields": "userEnteredFormat"}},
        {"repeatCell": {"range": cell_range(1, num_data_rows, 2, 3), "cell": data_cell(LIGHT_ORANGE), "fields": "userEnteredFormat"}},
        {"repeatCell": {"range": cell_range(1, num_data_rows, 3, 4), "cell": data_cell(GRAY_SEP),     "fields": "userEnteredFormat"}},
        {"repeatCell": {"range": cell_range(1, num_data_rows, 4, 7), "cell": data_cell(LIGHT_BLUE),   "fields": "userEnteredFormat"}},
        # ── Rahmen um die drei Sektionen ────────────────────────────────────
        {"updateBorders": {
            "range": cell_range(0, num_data_rows, 0, 1),
            "top": border(GREEN), "bottom": border(GREEN),
            "left": border(GREEN), "right": border(GREEN),
        }},
        {"updateBorders": {
            "range": cell_range(0, num_data_rows, 2, 3),
            "top": border(ORANGE), "bottom": border(ORANGE),
            "left": border(ORANGE), "right": border(ORANGE),
        }},
        {"updateBorders": {
            "range": cell_range(0, num_data_rows, 4, 7),
            "top": border(BLUE), "bottom": border(BLUE),
            "left": border(BLUE), "right": border(BLUE),
        }},
    ]

    service.spreadsheets().batchUpdate(
        spreadsheetId=spreadsheet_id,
        body={"requests": requests},
    ).execute()


def _write_defaults(service, sheet_id: str) -> None:
    """Schreibt Standardwerte in den Config-Tab."""
    headers = [
        "YouTube Keywords", "", "Reddit Subreddits", "",
        "LinkedIn Typ", "Beschreibung", "Tipp",
    ]

    max_rows = max(
        len(DEFAULT_YOUTUBE_KEYWORDS),
        len(DEFAULT_REDDIT_SUBREDDITS),
        len(DEFAULT_LINKEDIN_TARGETS),
    )

    rows = [headers]
    for i in range(max_rows):
        yt = DEFAULT_YOUTUBE_KEYWORDS[i] if i < len(DEFAULT_YOUTUBE_KEYWORDS) else ""
        reddit = DEFAULT_REDDIT_SUBREDDITS[i] if i < len(DEFAULT_REDDIT_SUBREDDITS) else ""
        if i < len(DEFAULT_LINKEDIN_TARGETS):
            t = DEFAULT_LINKEDIN_TARGETS[i]
            li_typ, li_desc, li_hint = t["type"], t["description"], t["hint"]
        else:
            li_typ = li_desc = li_hint = ""
        rows.append([yt, "", reddit, "", li_typ, li_desc, li_hint])

    service.spreadsheets().values().update(
        spreadsheetId=sheet_id,
        range=f"{CONFIG_TAB}!A1",
        valueInputOption="RAW",
        body={"values": rows},
    ).execute()


def _read_from_sheet(service, sheet_id: str) -> dict | None:
    """Liest Config-Tab aus. Gibt None zurueck wenn Tab leer oder nicht vorhanden."""
    try:
        result = service.spreadsheets().values().get(
            spreadsheetId=sheet_id,
            range=f"{CONFIG_TAB}!A:G",
        ).execute()
    except Exception:
        return None

    rows = result.get("values", [])
    if len(rows) < 2:
        return None

    youtube_keywords, reddit_subreddits, linkedin_targets = [], [], []

    for row in rows[1:]:  # Header ueberspringen
        if len(row) > 0 and row[0].strip():
            youtube_keywords.append(row[0].strip())
        if len(row) > 2 and row[2].strip():
            reddit_subreddits.append(row[2].strip())
        if len(row) > 4 and row[4].strip():
            linkedin_targets.append({
                "type": row[4].strip(),
                "description": row[5].strip() if len(row) > 5 else "",
                "hint": row[6].strip() if len(row) > 6 else "",
            })

    return {
        "youtube_keywords": youtube_keywords or None,
        "reddit_subreddits": reddit_subreddits or None,
        "linkedin_targets": linkedin_targets or None,
    }


def _load_config() -> dict:
    """Laedt Config vom Sheet, cached das Ergebnis fuer den Script-Lauf."""
    global _config_cache
    if _config_cache is not None:
        return _config_cache

    load_env()
    service = _build_service()
    if service is None:
        _config_cache = {}
        return _config_cache

    sheet_id = _get_sheet_id()
    if not sheet_id:
        _config_cache = {}
        return _config_cache

    _config_cache = _read_from_sheet(service, sheet_id) or {}
    return _config_cache


# ── Oeffentliche API fuer die Lead-Tools ──────────────────────────────────────

def get_youtube_keywords() -> list[str]:
    """Gibt YouTube-Keywords aus dem Config-Tab zurueck (Fallback: Standardliste)."""
    return _load_config().get("youtube_keywords") or DEFAULT_YOUTUBE_KEYWORDS


def get_reddit_subreddits() -> list[str]:
    """Gibt Reddit-Subreddits aus dem Config-Tab zurueck (Fallback: Standardliste)."""
    return _load_config().get("reddit_subreddits") or DEFAULT_REDDIT_SUBREDDITS


def get_linkedin_targets() -> list[dict]:
    """Gibt LinkedIn-Zielgruppen aus dem Config-Tab zurueck (Fallback: Standardliste)."""
    return _load_config().get("linkedin_targets") or DEFAULT_LINKEDIN_TARGETS


# ── Setup-Funktion ────────────────────────────────────────────────────────────

def setup_config_tab(reset: bool = False) -> str | None:
    """
    Erstellt den Config-Tab und befuellt ihn mit Standardwerten.
    Mit --reset werden bestehende Werte ueberschrieben.
    Gibt die Sheet-URL zurueck.
    """
    load_env()
    service = _build_service()
    if service is None:
        print("FEHLER: Google-Credentials nicht gefunden (token.json fehlt).")
        print("Erst 'python tools/influencer_tracker.py' ausfuehren um OAuth einzurichten.")
        return None

    sheet_id = _get_sheet_id()
    if not sheet_id:
        print("FEHLER: Kein Sheet gefunden.")
        print("Erst 'python tools/influencer_tracker.py' ausfuehren um das Sheet zu erstellen.")
        return None

    _ensure_config_tab(service, sheet_id)

    if reset:
        _write_defaults(service, sheet_id)
        print("Config-Tab mit Standardwerten neu befuellt.")
    else:
        existing = _read_from_sheet(service, sheet_id)
        if not existing or not any(v for v in existing.values() if v):
            _write_defaults(service, sheet_id)
            print("Config-Tab erstellt und mit Standardwerten befuellt.")
        else:
            print("Config-Tab bereits vorhanden — keine Aenderungen.")
            counts = {
                "YouTube Keywords": len(existing.get("youtube_keywords") or []),
                "Reddit Subreddits": len(existing.get("reddit_subreddits") or []),
                "LinkedIn Zielgruppen": len(existing.get("linkedin_targets") or []),
            }
            for label, count in counts.items():
                print(f"  {label}: {count} Eintraege")

    _format_config_tab(service, sheet_id)
    print("Formatierung angewendet.")

    url = f"https://docs.google.com/spreadsheets/d/{sheet_id}"
    print(f"\nSheet-URL: {url}")
    print(f"Tab: Oeffne das Sheet und klicke unten auf den Reiter '{CONFIG_TAB}'")
    return url


# ── CLI ───────────────────────────────────────────────────────────────────────

def main():
    import argparse
    parser = argparse.ArgumentParser(description="Config-Tab im Google Sheet verwalten")
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Config-Tab komplett mit Standardwerten neu befuellen (ueberschreibt Aenderungen)",
    )
    args = parser.parse_args()
    setup_config_tab(reset=args.reset)
    return 0


if __name__ == "__main__":
    sys.exit(main())
