"""
Aktualisiert Status im Cold Calls Tab.
Usage: python tools/update_coldcall_status.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build

SHEET_ID = "1snvW8c_FRN0R0TPKaQ74lwBzVJjwJCK_Za_rsVJDrQs"
TAB = "Cold Calls"

UPDATES = {
    "Ullstein Immobilienmakler": ("Warm", "Nicht abgenommen — Sprachmemo hinterlassen, wartet auf Rückruf"),
}

def main():
    token_path = Path(__file__).parent.parent / "token.json"
    creds = Credentials.from_authorized_user_file(
        str(token_path), ["https://www.googleapis.com/auth/spreadsheets"]
    )
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
    service = build("sheets", "v4", credentials=creds)

    result = service.spreadsheets().values().get(
        spreadsheetId=SHEET_ID, range=f"'{TAB}'!A:G"
    ).execute()
    rows = result.get("values", [])

    requests = []
    for i, row in enumerate(rows):
        if not row:
            continue
        firma = row[0]
        if firma in UPDATES:
            status, notiz = UPDATES[firma]
            requests.append({
                "range": f"'{TAB}'!E{i+1}:G{i+1}",
                "values": [[status, row[5] if len(row) > 5 else "", notiz]],
            })
            print(f"Update: {firma} -> {status}")

    if requests:
        service.spreadsheets().values().batchUpdate(
            spreadsheetId=SHEET_ID,
            body={"valueInputOption": "RAW", "data": requests},
        ).execute()
        print("Sheet aktualisiert.")

if __name__ == "__main__":
    main()
