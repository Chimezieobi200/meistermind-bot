# Workflow: Täglicher Telegram Business Coach

## Ziel
Chimezie täglich morgens mit konkreten, priorisierten Aufgaben versorgen und tagsüber als Business Coach erreichbar sein — über Telegram, kostenlos, automatisch.

## Einmaliges Setup (nur beim ersten Mal)

### 1. Telegram Bot erstellen
1. In Telegram: [@BotFather](https://t.me/botfather) öffnen
2. `/newbot` eingeben → Name vergeben (z.B. "Mein Business Coach") → Username (z.B. `chimezie_coach_bot`)
3. Token kopieren → in `.env` bei `TELEGRAM_BOT_TOKEN=` eintragen

### 2. Chat-ID herausfinden
1. `python tools/telegram_bot.py` starten
2. Im Telegram-Bot `/start` schreiben
3. Im Terminal erscheint eine Ausgabe mit deiner Chat-ID
   *(Alternativ: @userinfobot in Telegram anschreiben)*
4. Chat-ID in `.env` bei `TELEGRAM_CHAT_ID=` eintragen
5. Bot mit Ctrl+C stoppen

### 3. Abhängigkeiten installieren
```
pip install python-telegram-bot anthropic python-dotenv requests
```

### 4. Windows Task Scheduler einrichten
```
setup_daily_briefing_task.bat
```
→ Erstellt Task: täglich 08:00 Uhr → `send_daily_briefing.py`

---

## Täglicher Betrieb

### Bot starten (manuell)
```
python tools/telegram_bot.py
```
Der Bot läuft solange das Terminal offen ist. Für dauerhaften Betrieb: als Windows-Autostart einrichten.

### Morgen-Briefing (automatisch 08:00)
Windows Task Scheduler ruft `send_daily_briefing.py` auf.
Das Briefing enthält: Gestern-Reflexion, heute Aufgaben, Übung.

### Commands im Chat
| Command | Was passiert |
|---|---|
| `/today` | Briefing on demand generieren |
| `/practice` | Konkrete Übungsaufgabe (Cold Call, Einwand, Demo) |
| `/focus` | Aktuellen Fokus anzeigen |
| `/done [was du gemacht hast]` | Aktivitäten für morgens Briefing einloggen |

### Natürliche Sprache
- Einfach reinschreiben — der Bot antwortet wie ein Business Coach
- Zeitplan ändern: "Heute bin ich um 14 Uhr fertig" → Bot speichert und passt an
- Fragen zu Sales, Kaltakquise, Demo → direkte konkrete Antworten

---

## Dateien

| Datei | Zweck |
|---|---|
| `tools/telegram_bot.py` | Hauptbot (polling, Chat, Commands) |
| `tools/send_daily_briefing.py` | Morning Push (einmalig, Task Scheduler) |
| `.tmp/telegram_history.json` | Gesprächsverlauf heute (wird täglich resettet) |
| `.tmp/schedule.json` | Wochenplan (Schulzeiten, tägliche Overrides) |
| `.tmp/daily_log.json` | Was täglich gemacht wurde (für Gestern-Reflexion) |

---

## Fokus-Regel (bis 31.12.2026)
Nur Handwerk. Der Bot hält daran fest.
Wenn du abweichst: Bot bringt dich zurück.
Andere Branchen, IT Security, Tech-Themen: "Das ist nicht dein Job jetzt."

---

## Verbesserungen / Anpassungen
- Zeitplan ändern: `.tmp/schedule.json` direkt editieren oder im Chat sagen
- Neues Fokusthema: `SYSTEM_PROMPT` in `telegram_bot.py` anpassen
- Briefing-Format ändern: Prompt in `send_daily_briefing.py` anpassen
