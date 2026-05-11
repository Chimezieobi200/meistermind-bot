"""
setup_coldcall_tracker.py — Erstellt den Tab "Cold Calls" im B2B-Sheet.

Spalten: Firma | Ansprechpartner | Telefon | Stadt | Status | Datum | Notizen

Usage:
    python tools/setup_coldcall_tracker.py
"""

import sys
from pathlib import Path
from datetime import date

sys.path.insert(0, str(Path(__file__).parent.parent))

SHEET_ID = "1snvW8c_FRN0R0TPKaQ74lwBzVJjwJCK_Za_rsVJDrQs"
TAB_NAME = "Cold Calls"
TODAY = date.today().strftime("%d.%m.%Y")

HEADERS = ["Firma", "Ansprechpartner", "Telefon", "Stadt", "Status", "Datum", "Notizen"]

CONTACTS = [
    ["Maike Schlöbohm Immobilien", "Maike Schlöbohm",  "0176 85280752", "Hamburg",   "Nein",  TODAY, "War gerade mit Kunde"],
    ["Stefanie Hinsch Immobilien", "Stefanie Hinsch",   "040 73051556",  "Hamburg",   "Nein",  TODAY, "Direkt abgelehnt"],
    ["HIM Hanseatischer Immobilienmakler", "Erhan Karasu", "040 32901800", "Hamburg", "Offen", TODAY, ""],
    ["Immobilien Schmidt München", "(prüfen)",          "089 24583781",  "München",   "Offen", TODAY, ""],
    ["Rainer Fischer Immobilien",  "Rainer Fischer",    "089 131320",    "München",   "Offen", TODAY, ""],
    ["Bunz & Co",                  "(prüfen)",          "089 45212880",  "München",   "Offen", TODAY, ""],
    ["SPECHT IMMOBILIEN",          "(prüfen)",          "069 95011461",  "Frankfurt", "Offen", TODAY, ""],
    ["Ullstein Immobilienmakler",  "Angela Ullstein",   "069 67731110",  "Frankfurt", "Offen", TODAY, ""],
]


def build_service():
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request
    from googleapiclient.discovery import build

    token_path = Path(__file__).parent.parent / "token.json"
    if not token_path.exists():
        print("FEHLER: token.json fehlt. Erst google_auth_setup.py ausführen.")
        sys.exit(1)

    creds = Credentials.from_authorized_user_file(
        str(token_path), ["https://www.googleapis.com/auth/spreadsheets"]
    )
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        token_path.write_text(creds.to_json(), encoding="utf-8")

    return build("sheets", "v4", credentials=creds)


def get_existing_tabs(service) -> list[str]:
    meta = service.spreadsheets().get(spreadsheetId=SHEET_ID).execute()
    return [s["properties"]["title"] for s in meta["sheets"]]


def create_tab(service) -> int:
    result = service.spreadsheets().batchUpdate(
        spreadsheetId=SHEET_ID,
        body={"requests": [{"addSheet": {"properties": {"title": TAB_NAME}}}]},
    ).execute()
    return result["replies"][0]["addSheet"]["properties"]["sheetId"]


def write_headers_and_data(service):
    rows = [HEADERS] + CONTACTS
    service.spreadsheets().values().update(
        spreadsheetId=SHEET_ID,
        range=f"'{TAB_NAME}'!A1",
        valueInputOption="RAW",
        body={"values": rows},
    ).execute()


def format_tab(service, sheet_id: int):
    requests = [
        # Header fett + hellblauer Hintergrund
        {
            "repeatCell": {
                "range": {"sheetId": sheet_id, "startRowIndex": 0, "endRowIndex": 1},
                "cell": {
                    "userEnteredFormat": {
                        "backgroundColor": {"red": 0.67, "green": 0.84, "blue": 0.9},
                        "textFormat": {"bold": True},
                    }
                },
                "fields": "userEnteredFormat(backgroundColor,textFormat)",
            }
        },
        # Spaltenbreiten
        *[
            {
                "updateDimensionProperties": {
                    "range": {
                        "sheetId": sheet_id,
                        "dimension": "COLUMNS",
                        "startIndex": col,
                        "endIndex": col + 1,
                    },
                    "properties": {"pixelSize": width},
                    "fields": "pixelSize",
                }
            }
            for col, width in enumerate([220, 180, 140, 100, 80, 100, 220])
        ],
        # Erste Zeile einfrieren
        {
            "updateSheetProperties": {
                "properties": {
                    "sheetId": sheet_id,
                    "gridProperties": {"frozenRowCount": 1},
                },
                "fields": "gridProperties.frozenRowCount",
            }
        },
    ]
    service.spreadsheets().batchUpdate(
        spreadsheetId=SHEET_ID, body={"requests": requests}
    ).execute()


def main():
    print("Verbinde mit Google Sheets...")
    service = build_service()

    existing = get_existing_tabs(service)
    if TAB_NAME in existing:
        print(f"Tab '{TAB_NAME}' existiert bereits. Nichts geändert.")
        print(f"Sheet: https://docs.google.com/spreadsheets/d/{SHEET_ID}")
        return

    print(f"Erstelle Tab '{TAB_NAME}'...")
    sheet_id = create_tab(service)

    print("Schreibe Header und Kontakte...")
    write_headers_and_data(service)

    print("Formatiere Tab...")
    format_tab(service, sheet_id)

    print(f"\nFertig. {len(CONTACTS)} Kontakte eingetragen.")
    print(f"Sheet: https://docs.google.com/spreadsheets/d/{SHEET_ID}")


if __name__ == "__main__":
    main()
