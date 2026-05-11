"""
generate_linkedin_search_leads.py — Taeglich 5 LinkedIn-Suchbegriffe generieren.

Gibt konkrete Suchbegriffe aus, die du in LinkedIn eingibst,
um 5 relevante Profile zu finden und anzuschreiben.
Kein API, kein Budget — nur 5 Minuten manuelle Suche.

Usage:
    python tools/generate_linkedin_search_leads.py
    python tools/generate_linkedin_search_leads.py --dry-run
"""

import sys
import json
import argparse
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from tools.utils import load_env, get_env
from tools.sheet_config import get_linkedin_targets

import anthropic

SYSTEM_PROMPT = """Du hilfst beim Erstellen von LinkedIn-Suchbegriffen fuer PropAnalyzer.
PropAnalyzer ist ein Tool das in 30 Sekunden zeigt ob eine deutsche Wohnung als
Airbnb/Kurzzeitvermietungs-Investment profitabel ist (propanalyzer.de).

Gib immer konkrete, direkt in LinkedIn eintippbare Suchbegriffe aus.
Keine vagen Begriffe. Jeder Begriff soll eine klare, engagierte Zielgruppe ansprechen."""


def generate_search_leads(client: anthropic.Anthropic, target: dict, date_str: str) -> list[dict]:
    prompt = f"""Datum: {date_str}
Zielgruppe heute: {target['type']}
Beschreibung: {target['description']}
Tipp: {target['hint']}

Erstelle 5 konkrete LinkedIn-Suchbegriffe um Menschen zu finden, die PropAnalyzer interessieren koennte.
Jeder Begriff soll:
- Direkt in die LinkedIn-Suchleiste eintippbar sein
- Auf Deutsche fokussiert sein (Deutschland, Oesterreich, Schweiz)
- Eine spezifische Untergruppe ansprechen (nicht zu breit)

Gib deine Antwort als JSON-Array zurueck:
[
  {{
    "search_term": "Der genaue Suchbegriff fuer LinkedIn",
    "why": "Warum diese Personen PropAnalyzer interessieren koennte (1 Satz)",
    "message_tip": "Worauf du in deiner Nachricht eingehen solltest (1 Satz)"
  }}
]

Antworte NUR mit validem JSON."""

    message = client.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=600,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": prompt}],
    )
    raw = message.content[0].text.strip()
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]
    return json.loads(raw.strip())


def main():
    parser = argparse.ArgumentParser(description="Taeglich 5 LinkedIn-Suchbegriffe generieren")
    parser.add_argument("--dry-run", action="store_true", help="Ausgabe ohne API-Call (zeigt Zielgruppe)")
    args = parser.parse_args()

    load_env()

    today = datetime.now()
    date_str = today.strftime("%d.%m.%Y")
    weekday = today.weekday()
    target_types = get_linkedin_targets()
    target = target_types[weekday % len(target_types)]

    if args.dry_run:
        print(f"\n[DRY RUN] Zielgruppe heute ({date_str}): {target['type']}")
        print(f"Beschreibung: {target['description']}")
        return 0

    api_key = get_env("ANTHROPIC_API_KEY")
    client = anthropic.Anthropic(api_key=api_key)

    print(f"\nGeneriere LinkedIn-Suchbegriffe fuer: {target['type']}...")
    leads = generate_search_leads(client, target, date_str)

    print(f"\n{'='*60}")
    print(f"LINKEDIN-SUCHBEGRIFFE — {date_str}")
    print(f"Zielgruppe: {target['type']}")
    print(f"{'='*60}")
    print("\nOeffne LinkedIn → Suchleiste → tippe den Begriff ein → 'Personen' filtern\n")

    for i, lead in enumerate(leads, 1):
        print(f"{i}. Suche: \"{lead['search_term']}\"")
        print(f"   Warum: {lead['why']}")
        print(f"   Tipp:  {lead['message_tip']}")
        print()

    print(f"{'='*60}")
    print("Nachricht zum Kopieren (LinkedIn):")
    print()
    print("\"Hallo [Name], ich sehe du bist im Immobilienbereich aktiv.")
    print("Ich hab PropAnalyzer gebaut — zeigt in 30 Sekunden ob eine")
    print("Wohnung als STR-Investment profitabel ist.")
    print("Wuerde mich sehr ueber dein Feedback freuen: propanalyzer.de\"")
    print(f"{'='*60}\n")

    return 0


if __name__ == "__main__":
    sys.exit(main())
