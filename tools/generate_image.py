"""
generate_image.py — Generiert das Bild fuer den heutigen Post.

Zwei Modi je nach image_type in daily_posts.json:
  - "screenshot": Playwright-Screenshot von propanalyzer.vercel.app
  - "chart": matplotlib-Infografik passend zum Thema
  - "none": kein Bild, Script beendet erfolgreich ohne Output

Speichert Bild in .tmp/post_image.png

Usage:
    python tools/generate_image.py
    python tools/generate_image.py --dry-run   # Bild generieren aber nur in .tmp speichern
"""

import sys
import json
import argparse
import os
from pathlib import Path
from datetime import datetime

sys.path.insert(0, str(Path(__file__).parent.parent))
from tools.utils import load_env, tmp_path


# PropAnalyzer Farben
COLOR_BG = "#0f172a"          # slate-900
COLOR_CARD = "#1e293b"        # slate-800
COLOR_ACCENT = "#6366f1"      # indigo-500
COLOR_GREEN = "#22c55e"       # green-500
COLOR_YELLOW = "#eab308"      # yellow-500
COLOR_RED = "#ef4444"         # red-500
COLOR_TEXT = "#f1f5f9"        # slate-100
COLOR_MUTED = "#94a3b8"       # slate-400


def generate_screenshot(topic_id: str, image_path: Path) -> bool:
    """Macht einen Screenshot von PropAnalyzer mit Playwright."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("FEHLER: playwright nicht installiert. Bitte: py -m pip install playwright && py -m playwright install chromium")
        return False

    # Welchen Teil der App fuer welches Thema screenshotten
    TOPIC_URLS = {
        "feature_spotlight": "https://propanalyzer.vercel.app/analyze",
        "founder_story":     "https://propanalyzer.vercel.app",
        "investor_mistakes": "https://propanalyzer.vercel.app/analyze",
    }
    url = TOPIC_URLS.get(topic_id, "https://propanalyzer.vercel.app")

    print(f"  Screenshot von: {url}")

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1280, "height": 800})
        page.goto(url, wait_until="networkidle", timeout=30000)
        page.wait_for_timeout(2000)  # Animationen abwarten
        page.screenshot(path=str(image_path), full_page=False)
        browser.close()

    print(f"  Screenshot gespeichert: {image_path}")
    return True


def _day_variant(modulo: int) -> int:
    """Gibt die Variante des Tages zurueck (rotiert taeglich)."""
    return datetime.now().timetuple().tm_yday % modulo


def generate_chart_market_data(image_path: Path) -> bool:
    """Rendite-Vergleich — rotiert taeglich zwischen 6 Varianten."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.patches as mpatches

    variant = _day_variant(6)

    if variant == 0:
        # Variante A: Nettomietrendite nach Stadt
        labels = ["Leipzig", "Dresden", "Dortmund", "Duisburg", "Erfurt", "Mannheim", "Muenchen", "Hamburg", "Berlin"]
        values = [5.8, 5.2, 4.9, 5.1, 5.4, 4.2, 2.9, 3.4, 3.1]
        xlabel = "Nettomietrendite (%)"
        title = "Nettomietrendite nach Stadt\n(Richtwerte 2026, Airbnb-Kurzzeitvermietung)"
        colors = [COLOR_GREEN if v >= 4.5 else COLOR_YELLOW if v >= 3.5 else COLOR_RED for v in values]
        xlim = 7.5
        fmt = "{:.1f}%"
        legend = [
            mpatches.Patch(color=COLOR_GREEN, label=">= 4.5% (attraktiv)"),
            mpatches.Patch(color=COLOR_YELLOW, label="3.5-4.5% (okay)"),
            mpatches.Patch(color=COLOR_RED,    label="< 3.5% (schwach)"),
        ]
    elif variant == 1:
        # Variante B: Durchschnittliche Auslastung nach Stadt
        labels = ["Berlin", "Hamburg", "Muenchen", "Koeln", "Leipzig", "Dresden", "Frankfurt", "Stuttgart"]
        values = [72, 68, 74, 65, 61, 58, 70, 63]
        xlabel = "Durchschnittliche Auslastung (%)"
        title = "Airbnb-Auslastung nach Stadt\n(Jahresdurchschnitt 2026)"
        colors = [COLOR_GREEN if v >= 70 else COLOR_YELLOW if v >= 60 else COLOR_RED for v in values]
        xlim = 90
        fmt = "{}%"
        legend = [
            mpatches.Patch(color=COLOR_GREEN, label=">= 70% (stark)"),
            mpatches.Patch(color=COLOR_YELLOW, label="60-70% (okay)"),
            mpatches.Patch(color=COLOR_RED,    label="< 60% (schwach)"),
        ]
    elif variant == 2:
        # Variante C: Durchschnittlicher Tagessatz (ADR)
        labels = ["Muenchen", "Hamburg", "Berlin", "Frankfurt", "Koeln", "Stuttgart", "Leipzig", "Dresden"]
        values = [148, 132, 118, 125, 108, 112, 89, 82]
        xlabel = "Durchschn. Tagessatz (EUR)"
        title = "Airbnb-Tagessatz nach Stadt\n(Jahresdurchschnitt 2026)"
        colors = [COLOR_GREEN if v >= 120 else COLOR_YELLOW if v >= 95 else COLOR_RED for v in values]
        xlim = 175
        fmt = "{}€"
        legend = [
            mpatches.Patch(color=COLOR_GREEN, label=">= 120€ (premium)"),
            mpatches.Patch(color=COLOR_YELLOW, label="95-120€ (mittel)"),
            mpatches.Patch(color=COLOR_RED,    label="< 95€ (niedrig)"),
        ]
    elif variant == 3:
        # Variante D: Kaufpreisfaktor nach Stadt
        labels = ["Muenchen", "Berlin", "Hamburg", "Frankfurt", "Stuttgart", "Koeln", "Leipzig", "Dortmund"]
        values = [38, 32, 29, 28, 26, 24, 19, 17]
        xlabel = "Kaufpreisfaktor (x Jahresmiete)"
        title = "Kaufpreisfaktor nach Stadt 2026\n(< 20 = attraktiv, > 30 = teuer)"
        colors = [COLOR_RED if v >= 30 else COLOR_YELLOW if v >= 22 else COLOR_GREEN for v in values]
        xlim = 45
        fmt = "{}x"
        legend = [
            mpatches.Patch(color=COLOR_GREEN, label="< 22 (guenstig)"),
            mpatches.Patch(color=COLOR_YELLOW, label="22-30 (okay)"),
            mpatches.Patch(color=COLOR_RED,    label="> 30 (teuer)"),
        ]
    elif variant == 4:
        # Variante E: Eigenkapitalrendite mit Hebel
        labels = ["10% EK", "15% EK", "20% EK", "25% EK", "30% EK", "40% EK", "50% EK"]
        values = [18.4, 13.2, 10.1, 8.3, 7.1, 5.6, 4.8]
        xlabel = "Eigenkapitalrendite (%)"
        title = "Leverage-Effekt bei Immobilien\n(Beispiel: 4% Nettomietrendite, 3.5% Zins)"
        colors = [COLOR_GREEN if v >= 10 else COLOR_YELLOW if v >= 6 else COLOR_RED for v in values]
        xlim = 22
        fmt = "{:.1f}%"
        legend = [
            mpatches.Patch(color=COLOR_GREEN, label=">= 10% (stark)"),
            mpatches.Patch(color=COLOR_YELLOW, label="6-10% (okay)"),
            mpatches.Patch(color=COLOR_RED,    label="< 6% (schwach)"),
        ]
    else:
        # Variante F: Mietrendite nach Objekttyp
        labels = ["1-Zimmer", "2-Zimmer", "3-Zimmer", "4-Zimmer", "Mehrfamilien", "Gewerbe"]
        values = [5.1, 4.6, 4.0, 3.7, 5.8, 6.2]
        xlabel = "Durchschn. Nettomietrendite (%)"
        title = "Rendite nach Objekttyp\n(Deutschlandweit, Richtwerte 2026)"
        colors = [COLOR_GREEN if v >= 4.5 else COLOR_YELLOW if v >= 3.5 else COLOR_RED for v in values]
        xlim = 8
        fmt = "{:.1f}%"
        legend = [
            mpatches.Patch(color=COLOR_GREEN, label=">= 4.5% (attraktiv)"),
            mpatches.Patch(color=COLOR_YELLOW, label="3.5-4.5% (okay)"),
            mpatches.Patch(color=COLOR_RED,    label="< 3.5% (schwach)"),
        ]

    fig, ax = plt.subplots(figsize=(10, 6))
    fig.patch.set_facecolor(COLOR_BG)
    ax.set_facecolor(COLOR_CARD)

    bars = ax.barh(labels, values, color=colors, height=0.6, zorder=3)
    for bar, val in zip(bars, values):
        ax.text(val + xlim * 0.01, bar.get_y() + bar.get_height() / 2,
                fmt.format(val), va="center", color=COLOR_TEXT, fontsize=10, fontweight="bold")

    ax.set_xlabel(xlabel, color=COLOR_MUTED, fontsize=11)
    ax.set_title(title, color=COLOR_TEXT, fontsize=13, fontweight="bold", pad=15)
    ax.tick_params(colors=COLOR_TEXT, labelsize=10)
    ax.spines[["top", "right", "bottom", "left"]].set_visible(False)
    ax.xaxis.grid(True, color="#334155", linewidth=0.5, zorder=0)
    ax.set_xlim(0, xlim)
    ax.legend(handles=legend, loc="lower right", facecolor=COLOR_BG,
              edgecolor=COLOR_CARD, labelcolor=COLOR_TEXT, fontsize=9)
    fig.text(0.98, 0.02, "propanalyzer.de", ha="right", va="bottom",
             color=COLOR_ACCENT, fontsize=9, alpha=0.8)

    plt.tight_layout(pad=1.5)
    plt.savefig(str(image_path), dpi=150, bbox_inches="tight", facecolor=COLOR_BG)
    plt.close()
    print(f"  Chart gespeichert: {image_path} (Variante {variant})")
    return True


def generate_chart_investment_framework(image_path: Path) -> bool:
    """Investment-Framework — rotiert taeglich zwischen 5 Varianten."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.patches as patches

    variant = _day_variant(5)

    fig, ax = plt.subplots(figsize=(10, 6))
    fig.patch.set_facecolor(COLOR_BG)
    ax.set_facecolor(COLOR_BG)
    ax.axis("off")

    if variant == 0:
        # Variante A: Deal Score Breakdown
        ax.set_title("PropAnalyzer Deal Score — Wie er berechnet wird",
                     color=COLOR_TEXT, fontsize=14, fontweight="bold", pad=20)
        rows = [
            ("Nettomietrendite", "30 Punkte", ">= 5%: 30 | 4-5%: 20 | 3-4%: 10", COLOR_GREEN),
            ("Monatl. Cashflow", "25 Punkte", ">= 0 EUR: 25 | -100 bis 0: 15 | < -100: 5", COLOR_ACCENT),
            ("LTV (Beleihung)",  "25 Punkte", "<= 70%: 25 | 70-80%: 15 | 80-90%: 5", COLOR_YELLOW),
            ("Leerstandsquote",  "20 Punkte", "<= 3%: 20 | 3-5%: 15 | 5-8%: 10", COLOR_RED),
        ]
        y = 0.82
        for label, pts, criteria, color in rows:
            rect = patches.FancyBboxPatch((0.05, y - 0.14), 0.9, 0.13, boxstyle="round,pad=0.01",
                                          facecolor=COLOR_CARD, edgecolor=color, linewidth=2, transform=ax.transAxes)
            bar  = patches.FancyBboxPatch((0.05, y - 0.14), 0.012, 0.13, boxstyle="round,pad=0.005",
                                          facecolor=color, edgecolor="none", transform=ax.transAxes)
            ax.add_patch(rect); ax.add_patch(bar)
            ax.text(0.10, y - 0.035, label, transform=ax.transAxes, color=COLOR_TEXT, fontsize=11, fontweight="bold", va="top")
            ax.text(0.10, y - 0.075, criteria, transform=ax.transAxes, color=COLOR_MUTED, fontsize=9, va="top")
            ax.text(0.92, y - 0.055, pts, transform=ax.transAxes, color=color, fontsize=12, fontweight="bold", va="center", ha="right")
            y -= 0.18

    elif variant == 1:
        # Variante B: Cashflow-Rechnung Beispiel
        ax.set_title("Cashflow-Rechnung: Beispiel Leipzig 180.000 EUR",
                     color=COLOR_TEXT, fontsize=13, fontweight="bold", pad=20)
        rows = [
            ("+", "Monatliche Kaltmiete",     "800 EUR",  COLOR_GREEN),
            ("−", "Leerstand (5%)",            "40 EUR",   COLOR_RED),
            ("−", "Hausverwaltung (6%)",       "45 EUR",   COLOR_RED),
            ("−", "Instandhaltungsreserve",    "150 EUR",  COLOR_RED),
            ("−", "Kreditrate (3% Zins + 2%)", "750 EUR",  COLOR_RED),
            ("=", "Monatlicher Cashflow",      "−185 EUR", COLOR_YELLOW),
        ]
        y = 0.84
        for sign, label, val, color in rows:
            is_total = sign == "="
            bg = "#1e3a5f" if is_total else COLOR_CARD
            rect = patches.FancyBboxPatch((0.05, y - 0.11), 0.9, 0.10, boxstyle="round,pad=0.01",
                                          facecolor=bg, edgecolor=color, linewidth=2 if is_total else 1, transform=ax.transAxes)
            ax.add_patch(rect)
            ax.text(0.08, y - 0.055, sign, transform=ax.transAxes, color=color, fontsize=13, fontweight="bold", va="center")
            ax.text(0.14, y - 0.055, label, transform=ax.transAxes, color=COLOR_TEXT, fontsize=10, fontweight="bold" if is_total else "normal", va="center")
            ax.text(0.92, y - 0.055, val, transform=ax.transAxes, color=color, fontsize=11, fontweight="bold", va="center", ha="right")
            y -= 0.135

    elif variant == 2:
        # Variante C: Rendite-Vergleich Brutto vs Netto
        ax.set_title("Brutto vs. Netto-Rendite — der Unterschied zählt",
                     color=COLOR_TEXT, fontsize=13, fontweight="bold", pad=20)
        rows = [
            ("Bruttomietrendite",    "6.0%", "Miete / Kaufpreis (ohne Kosten)",         COLOR_YELLOW),
            ("Nettomietrendite",     "4.1%", "Nach Verwaltung, Leerstand, Instandh.",    COLOR_GREEN),
            ("After-Tax Cashflow",  "+47€/Mo.", "Nach Steuer inkl. AfA-Ersparnis",       COLOR_ACCENT),
            ("Eigenkapitalrendite",  "9.8%", "Auf eingesetztes EK (Leverage-Effekt)",    COLOR_GREEN),
        ]
        y = 0.82
        for label, val, desc, color in rows:
            rect = patches.FancyBboxPatch((0.05, y - 0.14), 0.9, 0.13, boxstyle="round,pad=0.01",
                                          facecolor=COLOR_CARD, edgecolor=color, linewidth=2, transform=ax.transAxes)
            bar  = patches.FancyBboxPatch((0.05, y - 0.14), 0.012, 0.13, boxstyle="round,pad=0.005",
                                          facecolor=color, edgecolor="none", transform=ax.transAxes)
            ax.add_patch(rect); ax.add_patch(bar)
            ax.text(0.10, y - 0.035, label, transform=ax.transAxes, color=COLOR_TEXT, fontsize=11, fontweight="bold", va="top")
            ax.text(0.10, y - 0.075, desc,  transform=ax.transAxes, color=COLOR_MUTED, fontsize=9, va="top")
            ax.text(0.92, y - 0.055, val,   transform=ax.transAxes, color=color, fontsize=13, fontweight="bold", va="center", ha="right")
            y -= 0.18

    elif variant == 3:
        # Variante D: 5-Schritte Analyse-Checkliste
        ax.set_title("PropAnalyzer: 5 Schritte zur Deal-Analyse",
                     color=COLOR_TEXT, fontsize=13, fontweight="bold", pad=20)
        rows = [
            ("01", "Kaufpreis pruefen",        "KPF berechnen: Kaufpreis / Jahreskaltmiete",  COLOR_ACCENT),
            ("02", "Nettomietrendite",         "Alle Kosten abziehen — nicht nur Brutto",     COLOR_GREEN),
            ("03", "Finanzierung simulieren",  "Zins + Tilgung vs. Mieteinnahmen",            COLOR_YELLOW),
            ("04", "Steuervorteil berechnen",  "AfA-Abschreibung spart bis zu 45% Steuern",  COLOR_GREEN),
            ("05", "Deal Score bewerten",      ">= 70 Punkte = guter Deal",                   COLOR_ACCENT),
        ]
        y = 0.88
        for num, label, desc, color in rows:
            rect = patches.FancyBboxPatch((0.05, y - 0.11), 0.9, 0.10, boxstyle="round,pad=0.01",
                                          facecolor=COLOR_CARD, edgecolor=color, linewidth=1.5, transform=ax.transAxes)
            ax.add_patch(rect)
            ax.text(0.09, y - 0.055, num,   transform=ax.transAxes, color=color, fontsize=11, fontweight="bold", va="center")
            ax.text(0.15, y - 0.035, label, transform=ax.transAxes, color=COLOR_TEXT, fontsize=10, fontweight="bold", va="top")
            ax.text(0.15, y - 0.072, desc,  transform=ax.transAxes, color=COLOR_MUTED, fontsize=8.5, va="top")
            y -= 0.135

    else:
        # Variante E: Finanzierungsvergleich Eigenkapital
        ax.set_title("Wie viel Eigenkapital brauchst du wirklich?",
                     color=COLOR_TEXT, fontsize=13, fontweight="bold", pad=20)
        rows = [
            ("Kaufpreis",            "200.000 EUR", "Beispiel: 3-Zimmer Leipzig",           COLOR_TEXT),
            ("Kaufnebenkosten",       "18.000 EUR", "~9%: Notar, Grunderwerbsteuer, Makler", COLOR_YELLOW),
            ("Bankfinanzierung",     "160.000 EUR", "80% Beleihung (LTV)",                   COLOR_ACCENT),
            ("Mindest-EK",            "58.000 EUR", "Kaufpreis 20% + alle Nebenkosten",      COLOR_GREEN),
            ("Empfehlung PropAna.",   "75.000 EUR", "inkl. 3 Monats-Reserve fuer Leerstand", COLOR_GREEN),
        ]
        y = 0.88
        for label, val, desc, color in rows:
            rect = patches.FancyBboxPatch((0.05, y - 0.11), 0.9, 0.10, boxstyle="round,pad=0.01",
                                          facecolor=COLOR_CARD, edgecolor=color, linewidth=1.5, transform=ax.transAxes)
            bar = patches.FancyBboxPatch((0.05, y - 0.11), 0.010, 0.10, boxstyle="round,pad=0.005",
                                         facecolor=color, edgecolor="none", transform=ax.transAxes)
            ax.add_patch(rect); ax.add_patch(bar)
            ax.text(0.10, y - 0.035, label, transform=ax.transAxes, color=COLOR_TEXT, fontsize=10, fontweight="bold", va="top")
            ax.text(0.10, y - 0.072, desc,  transform=ax.transAxes, color=COLOR_MUTED, fontsize=8.5, va="top")
            ax.text(0.92, y - 0.055, val,   transform=ax.transAxes, color=color, fontsize=11, fontweight="bold", va="center", ha="right")
            y -= 0.135

    fig.text(0.98, 0.02, "propanalyzer.de", ha="right", va="bottom",
             color=COLOR_ACCENT, fontsize=9, alpha=0.8)
    plt.savefig(str(image_path), dpi=150, bbox_inches="tight", facecolor=COLOR_BG)
    plt.close()
    print(f"  Infografik gespeichert: {image_path} (Variante {variant})")
    return True


def generate_chart_investor_mistakes(image_path: Path) -> bool:
    """Haufige Fehler von Investoren — rotiert taeglich."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.patches as patches

    variant = _day_variant(4)

    fig, ax = plt.subplots(figsize=(10, 6))
    fig.patch.set_facecolor(COLOR_BG)
    ax.set_facecolor(COLOR_BG)
    ax.axis("off")

    if variant == 0:
        ax.set_title("Die 4 teuersten Fehler beim Immobilien-Investment",
                     color=COLOR_TEXT, fontsize=13, fontweight="bold", pad=20)
        rows = [
            ("01", "Nur Bruttorendite berechnen",      "Nettomietrendite ist 1-2% niedriger",        COLOR_RED),
            ("02", "Leerstand ignorieren",             "5% Leerstand = 18 Tage/Jahr ohne Miete",     COLOR_YELLOW),
            ("03", "Keine Instandhaltungsreserve",     "Faustregel: 1% des Kaufpreises/Jahr",         COLOR_RED),
            ("04", "Steuern vergessen",                "Bis 45% auf Mietgewinne — AfA nutzen!",      COLOR_YELLOW),
        ]
    elif variant == 1:
        ax.set_title("Warum 80% der Deals schlechter sind als gedacht",
                     color=COLOR_TEXT, fontsize=13, fontweight="bold", pad=20)
        rows = [
            ("❌", "Kaufpreis zu hoch",               "KPI: Kaufpreisfaktor > 25 = teuer",           COLOR_RED),
            ("❌", "Zinsen unterschätzt",              "1% mehr Zins = ~150€/Mo. mehr Rate",          COLOR_RED),
            ("⚠️", "Auslastung überschätzt",          "Realität: 55-70%, nicht 85%+",               COLOR_YELLOW),
            ("✓",  "PropAnalyzer rechnet alles durch", "Deal Score zeigt die Wahrheit",              COLOR_GREEN),
        ]
    elif variant == 2:
        ax.set_title("Was Anfaenger bei der Finanzierung falsch machen",
                     color=COLOR_TEXT, fontsize=13, fontweight="bold", pad=20)
        rows = [
            ("❌", "Nur 10% Eigenkapital",            "Bank finanziert oft max. 80% — Rest musst du stemmen",  COLOR_RED),
            ("❌", "Zinsbindung zu kurz",              "5 Jahre = Zinsrisiko. Lieber 15-20 Jahre sichern",      COLOR_RED),
            ("⚠️", "Keine Tilgung einkalkuliert",     "Nur Zins zahlen = kein Vermögensaufbau",               COLOR_YELLOW),
            ("✓",  "PropAnalyzer simuliert alles",    "Zins, Tilgung, Cashflow — auf einen Blick",            COLOR_GREEN),
        ]
    else:
        ax.set_title("Steuer-Fehler die Immobilieninvestoren Geld kosten",
                     color=COLOR_TEXT, fontsize=13, fontweight="bold", pad=20)
        rows = [
            ("❌", "AfA nicht genutzt",               "2% p.a. auf Gebaeudewert = echte Steuerersparnis",     COLOR_RED),
            ("❌", "Werbungskosten vergessen",         "Verwaltung, Zinsen, Reparaturen absetzbar",            COLOR_RED),
            ("⚠️", "Spekulationssteuer ignoriert",    "Verkauf < 10 Jahre = volle Besteuerung des Gewinns",   COLOR_YELLOW),
            ("✓",  "PropAnalyzer berechnet AfA",      "After-Tax Cashflow direkt im Deal Score sichtbar",     COLOR_GREEN),
        ]

    y = 0.82
    for icon, label, desc, color in rows:
        rect = patches.FancyBboxPatch((0.05, y - 0.14), 0.9, 0.13, boxstyle="round,pad=0.01",
                                      facecolor=COLOR_CARD, edgecolor=color, linewidth=2, transform=ax.transAxes)
        ax.add_patch(rect)
        ax.text(0.09, y - 0.055, icon, transform=ax.transAxes, color=color, fontsize=12, fontweight="bold", va="center")
        ax.text(0.16, y - 0.035, label, transform=ax.transAxes, color=COLOR_TEXT, fontsize=11, fontweight="bold", va="top")
        ax.text(0.16, y - 0.075, desc,  transform=ax.transAxes, color=COLOR_MUTED, fontsize=9, va="top")
        y -= 0.18

    fig.text(0.98, 0.02, "propanalyzer.de", ha="right", va="bottom",
             color=COLOR_ACCENT, fontsize=9, alpha=0.8)
    plt.savefig(str(image_path), dpi=150, bbox_inches="tight", facecolor=COLOR_BG)
    plt.close()
    print(f"  Infografik gespeichert: {image_path} (Variante {variant})")
    return True


def generate_image(topic_id: str, image_type: str, image_path: Path) -> bool:
    """Hauptfunktion: waehlt den richtigen Generator je nach image_type."""
    if image_type == "none":
        print("  Kein Bild fuer dieses Thema.")
        return True

    if image_type == "screenshot":
        return generate_screenshot(topic_id, image_path)

    if image_type == "chart":
        if topic_id == "market_data":
            return generate_chart_market_data(image_path)
        elif topic_id == "investment_framework":
            return generate_chart_investment_framework(image_path)
        elif topic_id == "investor_mistakes":
            return generate_chart_investor_mistakes(image_path)
        else:
            # Fallback: rotiere zwischen allen Chart-Typen
            v = _day_variant(3)
            if v == 0: return generate_chart_market_data(image_path)
            if v == 1: return generate_chart_investment_framework(image_path)
            return generate_chart_investor_mistakes(image_path)

    print(f"  Unbekannter image_type: {image_type}")
    return False


def main():
    parser = argparse.ArgumentParser(description="Bild fuer den heutigen Post generieren")
    parser.add_argument("--dry-run", action="store_true", help="Bild generieren aber nur lokal speichern")
    args = parser.parse_args()

    load_env()

    posts_file = tmp_path("daily_posts.json")
    if not posts_file.exists():
        print("FEHLER: .tmp/daily_posts.json nicht gefunden. Erst generate_content.py ausfuehren.")
        return 1

    data = json.loads(posts_file.read_text(encoding="utf-8"))
    topic_id = data.get("topic_id", "")
    image_type = data.get("image_type", "none")
    topic_label = data.get("topic_label", "")

    print(f"Thema: {topic_label}")
    print(f"Bild-Typ: {image_type}")

    image_path = tmp_path("post_image.png")

    # Altes Bild loeschen falls vorhanden
    if image_path.exists():
        image_path.unlink()

    success = generate_image(topic_id, image_type, image_path)

    if success and image_type != "none":
        if image_path.exists():
            size_kb = image_path.stat().st_size // 1024
            print(f"Bild bereit: {image_path} ({size_kb} KB)")
        if args.dry_run:
            print("DRY RUN - Bild gespeichert, aber nicht gepostet.")

    return 0 if success else 1


if __name__ == "__main__":
    sys.exit(main())
