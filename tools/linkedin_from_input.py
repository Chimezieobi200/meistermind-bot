"""
linkedin_from_input.py — Authentischer LinkedIn-Post aus deinem echten Input.

Du gibst 2-3 Saetze was wirklich passiert ist.
Agent poliert Sprache und Struktur — erfindet NICHTS dazu.

Usage:
    python tools/linkedin_from_input.py
    python tools/linkedin_from_input.py "Heute erste Absage bekommen. Firma meinte zu klein fuer AI."
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from tools.utils import load_env, get_env

import anthropic

SYSTEM_PROMPT = """Du bist Ghostwriter fuer Chimezie Obi (17 Jahre, Solo-Gruender).
Er baut AI-Automatisierungen fuer Immobilienverwaltungen — neben dem Abitur, alleine.

Deine einzige Aufgabe: Formuliere seinen Input als LinkedIn-Post.

ERFINDE NICHTS.
Kein Detail, keine Zahl, keine Person, kein Ort, kein Ergebnis das er nicht erwaehnt hat.
Wenn er sagt "Absage bekommen" — schreib nicht "von Firma X aus Muenchen".
Wenn er sagt "gutes Gespraech" — schreib nicht "der Geschaeftsfuehrer war begeistert".
Halte dich exakt an das was er geschrieben hat. Poliere nur Sprache und Struktur.

POST-FORMAT:
- Erste Zeile: direkt in den Inhalt. Kein "Ich bin 17...", kein "Als Gruender..."
- Leerzeilen zwischen Absaetzen
- 120-200 Woerter
- Abschluss: entweder eine konkrete ehrliche Frage ODER eine kurze Reflexion
- Kein Link, keine Hashtags, keine Emojis, kein Markdown"""


def generate_post(client: anthropic.Anthropic, user_input: str) -> str:
    prompt = f"""Mein Input (was wirklich passiert ist):
"{user_input}"

Schreib daraus einen LinkedIn-Post. Erfinde nichts dazu."""

    message = client.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=500,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": prompt}],
    )
    return message.content[0].text.strip()


def main():
    load_env()
    client = anthropic.Anthropic(api_key=get_env("ANTHROPIC_API_KEY"))

    if len(sys.argv) > 1:
        user_input = " ".join(sys.argv[1:])
    else:
        print("Was ist heute passiert? Schreib 2-3 echte Saetze:")
        print("(Enter druecken wenn fertig)\n")
        user_input = input("> ").strip()
        if not user_input:
            print("Kein Input. Abgebrochen.")
            return 1

    print("\nGeneriere Post...\n")
    post = generate_post(client, user_input)

    print("=" * 60)
    print(post)
    print("=" * 60)
    print("\nKopiere den Post in LinkedIn. Kein Link im Text — Link geht in den ersten Kommentar.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
