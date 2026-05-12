"""
send_daily_briefing.py — Tägliches Morgen-Briefing via Telegram.

Wird täglich um 08:00 Uhr von Windows Task Scheduler aufgerufen.
Generiert ein Briefing mit Claude und schickt es an den Telegram-Chat.

Voraussetzungen:
  - .env: ANTHROPIC_API_KEY, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
  - pip install anthropic python-dotenv requests

Usage:
    python tools/send_daily_briefing.py
"""

import sys
import json
import requests
from datetime import datetime, date, timedelta
from pathlib import Path

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, str(Path(__file__).parent.parent))
from tools.utils import load_env, get_env, tmp_path

import anthropic

load_env()

MEMORY_FILE = Path(r"C:\Users\chiob\.claude\projects\c--Users-chiob\memory\MEMORY.md")
SCHEDULE_FILE = tmp_path("schedule.json")
DAILY_LOG_FILE = tmp_path("daily_log.json")

DAYS_DE = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]

DEFAULT_SCHEDULE = {
    "Montag":     {"schule_bis": "13:00"},
    "Dienstag":   {"schule_bis": "15:00"},
    "Mittwoch":   {"schule_bis": "15:00"},
    "Donnerstag": {"schule_bis": "15:00"},
    "Freitag":    {"schule_bis": "13:00"},
    "Samstag":    {"schule_bis": None},
    "Sonntag":    {"schule_bis": None},
}


def load_schedule() -> dict:
    if not SCHEDULE_FILE.exists():
        data = {"default": DEFAULT_SCHEDULE, "today_override": None}
        SCHEDULE_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        return data
    data = json.loads(SCHEDULE_FILE.read_text(encoding="utf-8"))
    # Reset daily override (new day)
    if data.get("today_override"):
        data["today_override"] = None
        SCHEDULE_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return data


def get_available_hours_today() -> tuple[str, int]:
    """Returns (description, estimated_free_hours)."""
    schedule = load_schedule()
    today_name = DAYS_DE[date.today().weekday()]
    day_info = schedule["default"].get(today_name, {})
    schule_bis = day_info.get("schule_bis")
    if schule_bis is None:
        return "den ganzen Tag frei", 8
    hour = int(schule_bis.split(":")[0])
    free_hours = max(0, 19 - hour)
    return f"frei ab {schule_bis} Uhr (ca. {free_hours}h)", free_hours


def get_yesterday_summary() -> str:
    if not DAILY_LOG_FILE.exists():
        return ""
    log = json.loads(DAILY_LOG_FILE.read_text(encoding="utf-8"))
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    entry = log.get(yesterday)
    if not entry:
        return ""
    done = entry.get("done", [])
    notes = entry.get("notes", "")
    text = ", ".join(done) if done else "kein Eintrag"
    if notes:
        text += f" — {notes}"
    return text


def read_memory_context() -> str:
    if MEMORY_FILE.exists():
        return MEMORY_FILE.read_text(encoding="utf-8")[:1500]
    return ""


def generate_briefing() -> str:
    client = anthropic.Anthropic(api_key=get_env("ANTHROPIC_API_KEY"))

    today_name = DAYS_DE[date.today().weekday()]
    date_str = date.today().strftime("%d.%m.%Y")
    available_desc, free_hours = get_available_hours_today()
    yesterday = get_yesterday_summary()
    memory = read_memory_context()

    if free_hours <= 2:
        task_count = "1 Aufgabe (wenig Zeit heute)"
    elif free_hours <= 4:
        task_count = "2 Aufgaben"
    else:
        task_count = "3 Aufgaben + 1 Übung"

    prompt = f"""Erstelle das Tages-Briefing für Chimezie.

KONTEXT:
- Heute: {today_name}, {date_str}
- Verfügbare Zeit: {available_desc}
- Gestern gemacht: {yesterday if yesterday else "kein Eintrag vorhanden"}
- Projektstand (Memory): {memory}

FOKUS: Handwerksbetriebe als Kunden gewinnen. Personalmangel-Lösung mit KI.
Methode: Kaltakquise (Anrufen, persönlich besuchen, Demo zeigen).

AUFGABEN HEUTE: {task_count}

Schreib das Briefing GENAU in diesem Format (keine Markdown-Sterne oder Fettschrift):

Guten Morgen Chimezie! {today_name}, {date_str}

📋 GESTERN:
[Falls Eintrag vorhanden: 1 Satz was gemacht wurde + 1 konkreter Verbesserungshinweis.
Falls kein Eintrag: "Kein Eintrag. Trag heute mit /done ein was du gemacht hast."]

🎯 HEUTE:
[Nummerierte, sehr konkrete Aufgaben — jede mit einem klaren Handlungsschritt]

💪 ÜBUNG: (nur wenn genug Zeit)
[1 kurze, konkrete Übung: Cold Call Script, Einwand-Training, oder Demo-Pitch]

[1 Satz direkte Motivation — kein Floskeln, kein "Du schaffst das!"]"""

    response = client.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=600,
        messages=[{"role": "user", "content": prompt}],
    )
    return response.content[0].text.strip()


def send_telegram_message(text: str) -> bool:
    token = get_env("TELEGRAM_BOT_TOKEN")
    chat_id = get_env("TELEGRAM_CHAT_ID")
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {"chat_id": chat_id, "text": text, "parse_mode": "HTML"}
    response = requests.post(url, json=payload, timeout=15)
    if response.ok:
        print("Briefing gesendet.")
        return True
    print(f"Fehler beim Senden: {response.status_code} — {response.text}")
    return False


def main() -> None:
    print(f"Generiere Briefing für {date.today().strftime('%d.%m.%Y')}...")
    briefing = generate_briefing()
    print("\n--- BRIEFING ---")
    print(briefing)
    print("--- ENDE ---\n")
    send_telegram_message(briefing)


if __name__ == "__main__":
    main()
