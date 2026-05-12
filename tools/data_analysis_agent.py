"""
data_analysis_agent.py — KI-Datenanalyse für Handwerksbetriebe.

Liest eine Excel/CSV-Datei ein, analysiert sie mit Claude und gibt
konkrete Business-Insights auf Deutsch aus. Gedacht als Demo-Produkt
für Kunden (z.B. Frau im Industriegebiet die viele Firmen verwaltet).

Voraussetzungen:
  - .env: ANTHROPIC_API_KEY
  - pip install anthropic pandas openpyxl python-dotenv

Usage:
    python tools/data_analysis_agent.py --file meine_daten.xlsx
    python tools/data_analysis_agent.py --file auftragsliste.csv
    python tools/data_analysis_agent.py --file stundenzettel.xlsx --question "Welche Kunden machen am meisten Aufwand?"
"""

import sys
import argparse
import json
from pathlib import Path

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, str(Path(__file__).parent.parent))
from tools.utils import load_env, get_env

import anthropic

try:
    import pandas as pd
    PANDAS_AVAILABLE = True
except ImportError:
    PANDAS_AVAILABLE = False


def read_file(file_path: Path) -> tuple[str, str]:
    """Reads Excel or CSV and returns (data_as_text, summary_info)."""
    suffix = file_path.suffix.lower()

    if not PANDAS_AVAILABLE:
        # Fallback: read as raw text
        try:
            content = file_path.read_text(encoding="utf-8", errors="replace")
            return content[:4000], f"Datei: {file_path.name}"
        except Exception as e:
            return "", f"Fehler beim Lesen: {e}"

    try:
        if suffix in (".xlsx", ".xls"):
            df = pd.read_excel(file_path)
        elif suffix == ".csv":
            # Try different separators
            for sep in [",", ";", "\t"]:
                try:
                    df = pd.read_csv(file_path, sep=sep, encoding="utf-8")
                    if len(df.columns) > 1:
                        break
                except Exception:
                    continue
        else:
            return file_path.read_text(encoding="utf-8", errors="replace")[:4000], file_path.name
    except Exception as e:
        return "", f"Fehler beim Lesen der Datei: {e}"

    rows, cols = df.shape
    col_names = ", ".join(str(c) for c in df.columns)
    summary = f"Datei: {file_path.name} | {rows} Zeilen, {cols} Spalten\nSpalten: {col_names}"

    # Convert to readable text (limit to first 100 rows for context)
    sample = df.head(100).to_string(index=False, max_rows=100)
    if len(sample) > 5000:
        sample = sample[:5000] + "\n... (gekürzt)"

    return sample, summary


def analyze_with_claude(data_text: str, file_summary: str, question: str = None) -> str:
    """Sends data to Claude for analysis and returns insights."""
    client = anthropic.Anthropic(api_key=get_env("ANTHROPIC_API_KEY"))

    if question:
        focus = f"Beantworte konkret diese Frage: {question}"
    else:
        focus = """Analysiere die Daten und gib diese Insights:
1. Was fällt sofort auf? (größte Muster, Auffälligkeiten)
2. Wo wird am meisten Zeit/Aufwand verbraucht?
3. Was läuft gut, was läuft schlecht?
4. 2-3 konkrete Empfehlungen was sofort verbessert werden könnte"""

    prompt = f"""Du bist ein Datenanalyse-Agent für einen deutschen Handwerksbetrieb / Verwaltungsbüro.

{file_summary}

DATEN:
{data_text}

{focus}

Schreib auf Deutsch. Kurz und konkret — keine Floskeln. Zahlen wo möglich nennen.
Format: Übersichtliche Abschnitte mit klaren Überschriften."""

    response = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=1000,
        messages=[{"role": "user", "content": prompt}],
    )
    return response.content[0].text.strip()


def interactive_mode(file_path: Path) -> None:
    """Interactive chat mode for ongoing data analysis."""
    print(f"\nLese Datei: {file_path.name}...")
    data_text, file_summary = read_file(file_path)

    if not data_text:
        print(f"Fehler: {file_summary}")
        return

    print(f"\n{file_summary}")
    print("\nErste Analyse wird erstellt...\n")
    print("=" * 60)

    first_analysis = analyze_with_claude(data_text, file_summary)
    print(first_analysis)
    print("=" * 60)

    print("\nStelle weitere Fragen zu den Daten (oder 'exit' zum Beenden):")
    while True:
        question = input("\nDeine Frage: ").strip()
        if question.lower() in ("exit", "quit", "q", "ende"):
            break
        if not question:
            continue
        print("\nAnalysiere...")
        answer = analyze_with_claude(data_text, file_summary, question)
        print("\n" + answer)


def main() -> None:
    parser = argparse.ArgumentParser(description="Datenanalyse-Agent für Handwerksbetriebe")
    parser.add_argument("--file", required=True, help="Pfad zur Excel/CSV-Datei")
    parser.add_argument("--question", help="Konkrete Frage an die Daten (optional)")
    parser.add_argument("--interactive", action="store_true", help="Interaktiver Chat-Modus")
    args = parser.parse_args()

    load_env()

    file_path = Path(args.file)
    if not file_path.exists():
        print(f"Datei nicht gefunden: {file_path}")
        sys.exit(1)

    if args.interactive or not args.question:
        interactive_mode(file_path)
    else:
        data_text, file_summary = read_file(file_path)
        if not data_text:
            print(f"Fehler: {file_summary}")
            sys.exit(1)
        result = analyze_with_claude(data_text, file_summary, args.question)
        print(result)


if __name__ == "__main__":
    main()
