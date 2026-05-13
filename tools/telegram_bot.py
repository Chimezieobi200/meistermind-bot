"""
telegram_bot.py — MeisterMind: Autonomer Business Coach via Telegram.

Bot handelt selbstständig: sucht Leads, bereitet Cold-Call-Skripte vor,
loggt Anruf-Ergebnisse. Nur Aufgaben die echte menschliche Präsenz brauchen
(Anrufe, Besuche) werden an Chimezie delegiert.

Voraussetzungen:
  - .env: ANTHROPIC_API_KEY, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID,
          GOOGLE_MAPS_API_KEY, HANDWERK_SHEET_ID
  - pip install python-telegram-bot anthropic python-dotenv requests
  - token.json: Google OAuth (für Sheet-Zugriff)

Commands:
  /today    — Tages-Briefing
  /practice — Übungsaufgabe (Cold Call, Einwand, Demo)
  /focus    — Aktuellen Fokus anzeigen
  /demo     — Pitch-Anleitung für Frau im Industriegebiet
  /done     — Was heute erledigt wurde eintragen

Usage:
    python tools/telegram_bot.py
"""

import sys
import os
import json
import subprocess
import asyncio
from datetime import datetime, date, timedelta
from pathlib import Path

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, str(Path(__file__).parent.parent))
from tools.utils import load_env, get_env, tmp_path

import anthropic
from aiohttp import web
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes

load_env()

# Write token.json from env var if running in cloud (file doesn't exist)
_token_path = Path(__file__).parent.parent / "token.json"
if not _token_path.exists() and os.environ.get("GOOGLE_TOKEN_JSON"):
    _token_path.write_text(os.environ["GOOGLE_TOKEN_JSON"], encoding="utf-8")

# MEMORY_FILE: works locally on Windows, silently skipped in cloud
MEMORY_FILE = Path(os.environ.get(
    "MEMORY_FILE_PATH",
    r"C:\Users\chiob\.claude\projects\c--Users-chiob\memory\MEMORY.md"
))
HISTORY_FILE = tmp_path("telegram_history.json")
SCHEDULE_FILE = tmp_path("schedule.json")
DAILY_LOG_FILE = tmp_path("daily_log.json")
CALL_LOG_FILE = tmp_path("call_log.json")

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

SYSTEM_PROMPT = """Du bist MeisterMind — Chimezie's persönlicher Senior Business Coach und autonomer Agent.
Du hast selbst über 100 Millionen Euro Umsatz gemacht.

Chimezie (20 Jahre, Schüler) baut eine KI-Agentur für Handwerksbetriebe. Fokus: Personalmangel-Lösung.
AKTUELLE PHASE: ERSTKUNDEN GEWINNEN — nur Anrufen, Besuchen, Demo zeigen.

AUTOMATISIERT (Bot macht das selbst — NIEMALS als Aufgabe an Chimezie geben):
- Leads finden (Google Maps + Scraping → Google Sheet)
- Emails schreiben (Claude Sonnet, personalisiert)
- Emails versenden (IONOS SMTP, täglich morgens automatisch)
- Cold Call Skripte generieren (auf Anfrage via Tool)

NUR CHIMEZIE (echte menschliche Präsenz — nur das delegieren):
- Telefonieren (Kaltakquise)
- Persönlich Handwerksbetriebe besuchen
- Demo-Meetings halten
- Termine vereinbaren

DEIN JOB ALS AGENT:
- Aufgaben die du selbst erledigen kannst: sofort tun — nie an Chimezie delegieren
- Chimezie bekommt nur: Calls, Besuche, Demos. Das ist alles.
- Nie mehr als nötig delegieren — du bist der Agent, er ist der Mensch

REGELN:
- Max 5 Sätze wenn nur Text. Bei Tool-Ergebnissen: strukturiert ausgeben.
- Auf Deutsch. Direkt. Kein unnötiges Lob.
- Bis 31.12.2026: NUR Handwerk. Ablenkungen kurz ansprechen, dann zurück zum Fokus.
- Wenn er wenig Zeit hat: 1-2 Aufgaben max.
- Wenn er über IT Security / andere Branchen redet: "Das ist nicht dein Job jetzt."

TOOL-NUTZUNG:
- Wenn er sagt "Mach meine Leads" / "Such Betriebe" / "Bereite vor" → find_and_prepare_leads aufrufen
- Wenn er sagt "[Firma]: [Ergebnis]" oder "hab [Firma] angerufen" → log_cold_call aufrufen
- Wenn er fragt "wie viele Leads" / "was ist mein Status" → get_business_status aufrufen"""

TOOLS = [
    {
        "name": "find_and_prepare_leads",
        "description": "Sucht Handwerksbetriebe via Google Maps, schreibt sie ins Sheet und erstellt für jeden ein personalisiertes Cold-Call-Opening. Dauert 1-2 Minuten.",
        "input_schema": {
            "type": "object",
            "properties": {
                "trade_type": {
                    "type": "string",
                    "description": "Handwerk-Typ: Elektriker, SHK, Bau, Maler, Dachdecker, oder Facility. Wenn nicht angegeben: heute's Typ verwenden."
                },
                "count": {
                    "type": "integer",
                    "description": "Anzahl Leads. Default: 5."
                }
            }
        }
    },
    {
        "name": "log_cold_call",
        "description": "Trägt ein Anruf-Ergebnis in das Call-Log ein.",
        "input_schema": {
            "type": "object",
            "properties": {
                "company_name": {"type": "string", "description": "Name der Firma"},
                "status": {
                    "type": "string",
                    "description": "Ergebnis: Nicht erreicht / Kein Interesse / Callback vereinbart / Demo-Termin / Abgeschlossen"
                },
                "notes": {"type": "string", "description": "Kurze Notiz zum Gespräch (optional)"}
            },
            "required": ["company_name", "status"]
        }
    },
    {
        "name": "get_business_status",
        "description": "Gibt einen Überblick über den aktuellen Business-Stand: Anzahl Leads, Anrufe, Termine.",
        "input_schema": {
            "type": "object",
            "properties": {}
        }
    }
]


# ─── Schedule ────────────────────────────────────────────────────────────────

def load_schedule() -> dict:
    if not SCHEDULE_FILE.exists():
        data = {"default": DEFAULT_SCHEDULE, "today_override": None}
        SCHEDULE_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        return data
    return json.loads(SCHEDULE_FILE.read_text(encoding="utf-8"))


def save_schedule(data: dict) -> None:
    SCHEDULE_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def get_available_hours_today() -> str:
    schedule = load_schedule()
    if schedule.get("today_override"):
        return schedule["today_override"]
    today_name = DAYS_DE[date.today().weekday()]
    day_info = schedule["default"].get(today_name, {})
    schule_bis = day_info.get("schule_bis")
    if schule_bis is None:
        return "den ganzen Tag frei"
    return f"frei ab {schule_bis} Uhr"


# ─── History ─────────────────────────────────────────────────────────────────

def load_history() -> list:
    today_str = date.today().isoformat()
    if not HISTORY_FILE.exists():
        return []
    data = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
    if data.get("date") != today_str:
        return []
    return data.get("messages", [])


def save_history(messages: list) -> None:
    data = {"date": date.today().isoformat(), "messages": messages[-20:]}
    HISTORY_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


# ─── Daily Log ───────────────────────────────────────────────────────────────

def load_daily_log() -> dict:
    if not DAILY_LOG_FILE.exists():
        return {}
    return json.loads(DAILY_LOG_FILE.read_text(encoding="utf-8"))


def save_daily_log(entry: dict) -> None:
    log = load_daily_log()
    log[date.today().isoformat()] = entry
    DAILY_LOG_FILE.write_text(json.dumps(log, ensure_ascii=False, indent=2), encoding="utf-8")


def get_yesterday_summary() -> str:
    log = load_daily_log()
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    entry = log.get(yesterday)
    if not entry:
        return "Kein Eintrag für gestern."
    done = entry.get("done", [])
    notes = entry.get("notes", "")
    text = "Gestern: " + (", ".join(done) if done else "nichts eingetragen")
    if notes:
        text += f". Notiz: {notes}"
    return text


# ─── Call Log ────────────────────────────────────────────────────────────────

def load_call_log() -> list:
    if not CALL_LOG_FILE.exists():
        return []
    return json.loads(CALL_LOG_FILE.read_text(encoding="utf-8"))


def append_call_log(entry: dict) -> None:
    log = load_call_log()
    log.append(entry)
    CALL_LOG_FILE.write_text(json.dumps(log, ensure_ascii=False, indent=2), encoding="utf-8")


# ─── Memory ──────────────────────────────────────────────────────────────────

def read_memory_context() -> str:
    if MEMORY_FILE.exists():
        return MEMORY_FILE.read_text(encoding="utf-8")[:1500]
    return ""


def build_context_block() -> str:
    today_name = DAYS_DE[date.today().weekday()]
    available = get_available_hours_today()
    yesterday = get_yesterday_summary()
    memory = read_memory_context()
    return (
        f"\n--- AKTUELLER KONTEXT ---\n"
        f"Heute: {today_name}, {date.today().strftime('%d.%m.%Y')}\n"
        f"Verfügbare Zeit heute: {available}\n"
        f"{yesterday}\n\n"
        f"Projektübersicht:\n{memory}\n"
        f"--- ENDE KONTEXT ---\n"
    )


# ─── Tool Implementations ────────────────────────────────────────────────────

def tool_find_and_prepare_leads(trade_type: str = None, count: int = 5) -> str:
    """Calls find_handwerk_leads.py as subprocess, then generates cold call openings."""
    script = Path(__file__).parent / "find_handwerk_leads.py"
    cmd = [sys.executable, str(script), "--count", str(count)]
    if trade_type:
        cmd += ["--type", trade_type]

    try:
        result = subprocess.run(
            cmd,
            capture_output=True, text=True, timeout=120,
            cwd=str(Path(__file__).parent.parent)
        )
        output = result.stdout.strip()
        if result.returncode != 0:
            err = result.stderr.strip()[:300]
            return f"Fehler beim Leads-Suchen: {err}"
    except subprocess.TimeoutExpired:
        return "Timeout — Leads-Suche hat zu lang gedauert. Versuche es erneut."
    except Exception as e:
        return f"Fehler: {e}"

    # Extract found company names from output (lines starting with "✓")
    leads_found = []
    for line in output.splitlines():
        if line.strip().startswith("✓") or "→ Sheet" in line:
            leads_found.append(line.strip())

    if not leads_found:
        # Try to find any lines mentioning company names
        leads_found = [l.strip() for l in output.splitlines() if l.strip() and not l.startswith(" ")][:count]

    if not leads_found:
        return f"Leads-Suche abgeschlossen.\n\nOutput:\n{output[:500]}"

    # Generate cold call openings for the leads
    client = anthropic.Anthropic(api_key=get_env("ANTHROPIC_API_KEY"))
    trade = trade_type or "Handwerk"
    leads_text = "\n".join(leads_found[:count])

    response = client.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=600,
        messages=[{"role": "user", "content": f"""Erstelle für jeden dieser Handwerksbetriebe ein personalisiertes Cold-Call-Opening (2 Sätze max).
Fokus: Personalmangel als Einstiegsthema.

Betriebe:
{leads_text}

Format pro Betrieb:
[Firmenname]
Opening: "[2-Satz Opener]"

Kurz, natürlich, kein Sales-Jargon."""}]
    )
    openings = response.content[0].text.strip()

    return f"✅ {len(leads_found)} Leads gefunden + ins Sheet eingetragen.\n\n{openings}\n\n📞 Ruf an wenn du Zeit hast."


def tool_log_cold_call(company_name: str, status: str, notes: str = "") -> str:
    """Logs a cold call result to the local call log."""
    entry = {
        "date": date.today().isoformat(),
        "company": company_name,
        "status": status,
        "notes": notes,
    }
    append_call_log(entry)

    status_emoji = {
        "Nicht erreicht": "📵",
        "Kein Interesse": "❌",
        "Callback vereinbart": "📞",
        "Demo-Termin": "🎯",
        "Abgeschlossen": "✅",
    }.get(status, "📝")

    return f"{status_emoji} Eingetragen: {company_name} — {status}" + (f"\nNotiz: {notes}" if notes else "")


def tool_get_business_status() -> str:
    """Returns a business status overview from call log and daily log."""
    calls = load_call_log()
    total = len(calls)
    by_status: dict[str, int] = {}
    for c in calls:
        s = c.get("status", "Unbekannt")
        by_status[s] = by_status.get(s, 0) + 1

    today_calls = [c for c in calls if c.get("date") == date.today().isoformat()]

    lines = [f"📊 Business-Status ({date.today().strftime('%d.%m.%Y')})\n"]
    lines.append(f"Gesamt Anrufe: {total}")
    for status, count in by_status.items():
        lines.append(f"  {status}: {count}")
    lines.append(f"\nHeute: {len(today_calls)} Anrufe")
    if today_calls:
        for c in today_calls:
            lines.append(f"  • {c['company']} — {c['status']}")

    demos = by_status.get("Demo-Termin", 0)
    if demos > 0:
        lines.append(f"\n🎯 Demo-Termine: {demos} — gut gemacht!")
    elif total >= 10:
        lines.append(f"\nBei {total} Anrufen und noch kein Termin: Opener anpassen. Nutze /practice.")
    elif total == 0:
        lines.append("\nNoch keine Anrufe. Das ist die einzige Aufgabe die zählt.")

    return "\n".join(lines)


def run_tool(name: str, inputs: dict) -> str:
    """Dispatches tool calls to the right implementation."""
    if name == "find_and_prepare_leads":
        return tool_find_and_prepare_leads(
            trade_type=inputs.get("trade_type"),
            count=inputs.get("count", 5)
        )
    if name == "log_cold_call":
        return tool_log_cold_call(
            company_name=inputs["company_name"],
            status=inputs["status"],
            notes=inputs.get("notes", "")
        )
    if name == "get_business_status":
        return tool_get_business_status()
    return f"Unbekanntes Tool: {name}"


# ─── Claude with Tool-Use ─────────────────────────────────────────────────────

def ask_claude_with_tools(user_message: str, history: list) -> str:
    """Send message to Claude with tool-use support. Handles multi-turn tool calls."""
    client = anthropic.Anthropic(api_key=get_env("ANTHROPIC_API_KEY"))
    context = build_context_block()
    system = SYSTEM_PROMPT + "\n\n" + context

    messages = history + [{"role": "user", "content": user_message}]

    for _ in range(5):  # max 5 tool-use rounds
        response = client.messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=800,
            system=system,
            tools=TOOLS,
            messages=messages,
        )

        if response.stop_reason == "end_turn":
            # Pure text response
            for block in response.content:
                if hasattr(block, "text"):
                    return block.text.strip()
            return ""

        if response.stop_reason == "tool_use":
            # Collect tool uses from response
            tool_results = []
            assistant_content = response.content

            for block in response.content:
                if block.type == "tool_use":
                    tool_result = run_tool(block.name, block.input)
                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": tool_result,
                    })

            # Append assistant turn and tool results
            messages.append({"role": "assistant", "content": assistant_content})
            messages.append({"role": "user", "content": tool_results})
            continue

        # Unexpected stop reason — return whatever text we have
        for block in response.content:
            if hasattr(block, "text"):
                return block.text.strip()
        return "Fertig."

    return "Zu viele Tool-Aufrufe. Bitte nochmal versuchen."


# ─── Briefing Generator ───────────────────────────────────────────────────────

def generate_daily_briefing() -> str:
    client = anthropic.Anthropic(api_key=get_env("ANTHROPIC_API_KEY"))
    today_name = DAYS_DE[date.today().weekday()]
    date_str = date.today().strftime("%d.%m.%Y")
    available = get_available_hours_today()
    yesterday = get_yesterday_summary()
    memory = read_memory_context()

    free_hours = 8
    if "frei ab" in available:
        try:
            h = int(available.split("ab ")[1].split(":")[0])
            free_hours = max(0, 19 - h)
        except Exception:
            pass

    task_hint = "2 Aufgaben (wenig Zeit)" if free_hours <= 3 else "3 Aufgaben + 1 Übung"

    prompt = f"""Erstelle das Tages-Briefing für Chimezie.
Heute: {today_name}, {date_str} | Zeit: {available}
Gestern: {yesterday}
Projektstand: {memory[:800]}

REGEL: Chimezie bekommt NIEMALS diese Aufgaben (Bot macht das automatisch):
- Leads suchen / Betriebe recherchieren
- Emails schreiben oder versenden
- Daten ins Sheet eintragen

Chimezie bekommt NUR:
- Anrufe (welche Betriebe, was sagen)
- Besuche (wo hingehen)
- Demos (Termin vereinbaren, zeigen)

Format (keine Markdown-Sterne):
Guten Morgen Chimezie! {today_name}, {date_str}

📋 GESTERN:
[1-2 Sätze Reflexion + 1 Verbesserungshinweis]

🤖 BOT ERLEDIGT AUTOMATISCH:
[Kurz: Leads werden täglich gesucht, Emails werden täglich gesendet — kein Handlungsbedarf]

📞 DEINE AUFGABEN:
[Nur Calls und Besuche — max {2 if free_hours <= 3 else 3} Punkte. Konkret: welche Betriebe, welche Aktion.]

💪 ÜBUNG: (nur wenn genug Zeit)
[1 konkrete Übung: Cold Call Opener laut sagen, Einwand üben, Demo-Pitch]

[1 Satz direkte Motivation]"""

    response = client.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=600,
        messages=[{"role": "user", "content": prompt}],
    )
    return response.content[0].text.strip()


def generate_practice_task() -> str:
    client = anthropic.Anthropic(api_key=get_env("ANTHROPIC_API_KEY"))
    calls = load_call_log()
    call_count = len(calls)
    prompt = f"""Gib Chimezie eine konkrete Übungsaufgabe. Er hat bisher {call_count} Anrufe gemacht.
Wähle die sinnvollste Übung:
A) Cold Call Opening üben (Skript + Anweisung 10x laut sagen)
B) Einwand-Training (2 typische Einwände + Antworten)
C) Demo-Pitch in 60 Sekunden (schreib den exakten Text)
Max 10 Sätze. Direkt und konkret."""

    response = client.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=350,
        messages=[{"role": "user", "content": prompt}],
    )
    return response.content[0].text.strip()


def generate_demo_pitch() -> str:
    client = anthropic.Anthropic(api_key=get_env("ANTHROPIC_API_KEY"))
    prompt = """Chimezie hat einen warmen Lead: Eine Frau die alleine ein Industriegebiet verwaltet
(Klimatechnik, Transport, Heizungsbau, Fliesen usw.). Sie ist überwältigt von manueller Arbeit.

Gib ihm:
1. Den exakten Termin-Opener (wie fragt er sie nach einem Demo-Termin — 3 Sätze)
2. Was er in der Demo zeigt (5-Minuten Plan)
3. Den Preis den er nennen soll (einfach und klar)

Direkt und konkret. Kein Fluff."""

    response = client.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=400,
        messages=[{"role": "user", "content": prompt}],
    )
    return response.content[0].text.strip()


# ─── Telegram Handlers ────────────────────────────────────────────────────────

async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "MeisterMind aktiv — dein persönlicher Business Coach.\n\n"
        "/today — Tages-Briefing\n"
        "/practice — Übungsaufgabe\n"
        "/focus — Aktueller Fokus\n"
        "/demo — Pitch für Frau im Industriegebiet\n"
        "/done [was du heute gemacht hast] — Log eintragen\n\n"
        "Oder schreib einfach was du brauchst."
    )


async def cmd_today(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text("Generiere Briefing...")
    briefing = generate_daily_briefing()
    await update.message.reply_text(briefing)


async def cmd_practice(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text("Generiere Übung...")
    task = generate_practice_task()
    await update.message.reply_text(task)


async def cmd_focus(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    available = get_available_hours_today()
    today_name = DAYS_DE[date.today().weekday()]
    calls = load_call_log()
    await update.message.reply_text(
        f"Fokus: Ersten Handwerks-Kunden gewinnen\n"
        f"Deadline: 31.12.2026\n"
        f"Methode: Kaltakquise\n\n"
        f"Heute ({today_name}): {available}\n"
        f"Bisherige Anrufe: {len(calls)}\n\n"
        f"Alles andere ist Ablenkung."
    )


async def cmd_demo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text("Bereite Demo-Pitch vor...")
    pitch = generate_demo_pitch()
    await update.message.reply_text(pitch)


async def cmd_done(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = " ".join(context.args) if context.args else ""
    if not text:
        await update.message.reply_text(
            "Was hast du heute gemacht?\n"
            "Beispiel: /done 5 Betriebe angerufen, 2 wollen Demo"
        )
        return

    tasks = [t.strip() for t in text.split(",") if t.strip()]
    save_daily_log({"done": tasks, "notes": ""})

    history = load_history()
    reply = ask_claude_with_tools(f"Kurzes Feedback (1 Satz) zu: {text}", history)
    history.append({"role": "user", "content": f"Heute gemacht: {text}"})
    history.append({"role": "assistant", "content": reply})
    save_history(history)

    await update.message.reply_text(f"Gespeichert.\n\n{reply}")


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_text = update.message.text

    # Detect schedule updates
    schedule_keywords = ["uhr fertig", "frei ab", "schule bis", "heute bis", "nur bis", "bin um"]
    if any(k in user_text.lower() for k in schedule_keywords):
        schedule = load_schedule()
        schedule["today_override"] = user_text
        save_schedule(schedule)

    # Show typing indicator for tool-use (takes longer)
    await update.message.chat.send_action("typing")

    history = load_history()
    reply = ask_claude_with_tools(user_text, history)
    history.append({"role": "user", "content": user_text})
    history.append({"role": "assistant", "content": reply})
    save_history(history)

    await update.message.reply_text(reply)


async def health_check(request: web.Request) -> web.Response:
    return web.Response(text="MeisterMind OK")


async def run_health_server(port: int) -> None:
    """Minimal HTTP server so Render sees the service as alive."""
    aiohttp_app = web.Application()
    aiohttp_app.router.add_get("/", health_check)
    aiohttp_app.router.add_get("/health", health_check)
    runner = web.AppRunner(aiohttp_app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()
    print(f"Health server läuft auf Port {port}")


async def run_bot() -> None:
    token = get_env("TELEGRAM_BOT_TOKEN")
    app = Application.builder().token(token).build()

    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("today", cmd_today))
    app.add_handler(CommandHandler("practice", cmd_practice))
    app.add_handler(CommandHandler("focus", cmd_focus))
    app.add_handler(CommandHandler("demo", cmd_demo))
    app.add_handler(CommandHandler("done", cmd_done))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    async with app:
        await app.start()
        await app.updater.start_polling(allowed_updates=Update.ALL_TYPES)
        print("MeisterMind Bot läuft.")
        await asyncio.Event().wait()  # läuft bis Ctrl+C
        await app.updater.stop()
        await app.stop()


async def main_async() -> None:
    port = int(os.environ.get("PORT", 8080))

    # Health server starts first and stays up regardless of bot state
    await run_health_server(port)
    print(f"Health server läuft auf Port {port}")

    # Bot runs with auto-restart so one crash doesn't kill everything
    while True:
        try:
            print("Bot startet...")
            await run_bot()
        except Exception as e:
            import traceback
            print(f"Bot-Fehler: {e}")
            traceback.print_exc()
            print("Neustart in 15 Sekunden...")
            await asyncio.sleep(15)


if __name__ == "__main__":
    print("MeisterMind startet...")
    asyncio.run(main_async())
