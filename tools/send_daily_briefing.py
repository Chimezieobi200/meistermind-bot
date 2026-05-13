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
import re
import json
import subprocess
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


def run_automation_pipeline() -> dict:
    """Runs lead-finding, email generation, and sending. Returns summary dict."""
    project_dir = Path(__file__).parent.parent
    tools_dir = project_dir / "tools"
    python = sys.executable

    results = {"leads_found": "?", "emails_generated": "?", "emails_sent": "?", "errors": []}

    steps = [
        ("Leads suchen",   [python, str(tools_dir / "find_handwerk_leads.py"),  "--count", "20"]),
        ("Emails schreiben", [python, str(tools_dir / "write_handwerk_emails.py"), "--limit", "50"]),
        ("Emails senden",  [python, str(tools_dir / "send_b2b_emails.py"),      "--limit", "50"]),
    ]

    for name, cmd in steps:
        print(f"\n▶ {name}...")
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=420,
                cwd=str(project_dir),
            )
            output = (proc.stdout + proc.stderr).strip()
            print(output[:600])

            if "find_handwerk" in cmd[1]:
                m = re.search(r"(\d+)\s*(?:neue?|Lead|Kontakt|gefunden)", output, re.IGNORECASE)
                if m:
                    results["leads_found"] = int(m.group(1))
            elif "write_handwerk" in cmd[1]:
                m = re.search(r"(\d+)\s*(?:E-?mail|Nachricht|generier)", output, re.IGNORECASE)
                if m:
                    results["emails_generated"] = int(m.group(1))
            elif "send_b2b" in cmd[1]:
                m = re.search(r"(\d+)\s*(?:gesendet|versendet|sent|verschickt)", output, re.IGNORECASE)
                if m:
                    results["emails_sent"] = int(m.group(1))

            if proc.returncode != 0 and not output:
                results["errors"].append(f"{name}: Fehler (Code {proc.returncode})")

        except subprocess.TimeoutExpired:
            results["errors"].append(f"{name}: Timeout (7 Min.)")
            print(f"  ⚠ Timeout")
        except Exception as e:
            results["errors"].append(f"{name}: {e}")
            print(f"  ⚠ {e}")

    return results


def generate_briefing(pipeline: dict | None = None) -> str:
    client = anthropic.Anthropic(api_key=get_env("ANTHROPIC_API_KEY"))

    today_name = DAYS_DE[date.today().weekday()]
    date_str = date.today().strftime("%d.%m.%Y")
    available_desc, free_hours = get_available_hours_today()
    yesterday = get_yesterday_summary()
    memory = read_memory_context()

    max_tasks = 2 if free_hours <= 3 else 3

    # Build automation summary
    if pipeline:
        auto_lines = [
            f"- {pipeline['leads_found']} neue Leads gefunden und ins Sheet eingetragen",
            f"- {pipeline['emails_generated']} personalisierte Kalt-Emails generiert",
            f"- {pipeline['emails_sent']} Emails erfolgreich versendet",
        ]
        if pipeline.get("errors"):
            auto_lines.append("- Fehler: " + ", ".join(pipeline["errors"]))
        auto_block = "\n".join(auto_lines)
    else:
        auto_block = "- Pipeline läuft täglich morgens automatisch"

    prompt = f"""Erstelle das Tages-Briefing für Chimezie.

KONTEXT:
- Heute: {today_name}, {date_str}
- Verfügbare Zeit: {available_desc}
- Gestern gemacht: {yesterday if yesterday else "kein Eintrag vorhanden"}
- Projektstand: {memory[:600]}

BOT HAT HEUTE BEREITS ERLEDIGT:
{auto_block}

WICHTIGE REGEL — CHIMEZIE BEKOMMT NIEMALS DIESE AUFGABEN:
- Leads suchen / Betriebe recherchieren (Bot macht das automatisch)
- Emails schreiben oder versenden (Bot macht das automatisch)
- Daten ins Sheet eintragen (Bot macht das automatisch)

CHIMEZIE'S EINZIGE AUFGABEN (echte menschliche Präsenz):
- Telefonieren (Kaltakquise anhand der Leads im Sheet)
- Persönlich zu Handwerkern gehen
- Demo zeigen / Termin vereinbaren

Schreib das Briefing GENAU in diesem Format (keine Markdown-Sterne):

Guten Morgen Chimezie! {today_name}, {date_str}

📋 GESTERN:
[Falls Eintrag: 1 Satz was gemacht + 1 konkreter Verbesserungshinweis. Falls kein Eintrag: "Kein Eintrag. Trag heute mit /done ein was du gemacht hast."]

🤖 HEUTE ERLEDIGT:
[Automation-Ergebnisse — was der Bot heute morgen gemacht hat, konkret mit Zahlen]

📞 DEINE AUFGABEN:
[Nur Anrufe, Besuche, Demos — max {max_tasks} Punkte. Konkret: welche Betriebe, welche Aktion.]

💪 ÜBUNG: (nur wenn genug Zeit)
[1 kurze Übung: Cold Call Opener laut sagen, Einwand üben, oder Demo-Pitch]

[1 Satz direkte Motivation — kein "Du schaffst das!"]"""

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
    print(f"MeisterMind startet — {date.today().strftime('%d.%m.%Y')}")

    # Instant wake-up message so Chimezie weiß dass der Bot arbeitet
    send_telegram_message(
        f"Guten Morgen! Pipeline startet...\n"
        f"Suche Leads, generiere und sende Emails.\n"
        f"Dein Briefing kommt in ~20 Minuten."
    )

    # Run automation pipeline
    print("\n=== AUTOMATION PIPELINE ===")
    pipeline = run_automation_pipeline()
    print(f"\nPipeline-Ergebnis: {pipeline}")

    # Generate and send full briefing with results
    print("\n=== BRIEFING ===")
    briefing = generate_briefing(pipeline)
    print(briefing)
    send_telegram_message(briefing)


if __name__ == "__main__":
    main()
