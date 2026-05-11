"""
write_b2b_emails.py — Spezifische B2B Cold-Emails fuer 17 Immobilienfirmen.

Generiert mit Claude Sonnet (nicht Haiku) wirklich firmenspezifische Emails:
- STR-Manager  → PropAnalyzer + KI-Agent fuer Preisoptimierung
- Makler       → KI-Agent fuer Exposés, Marktberichte, Kundenkommunikation
- Investment   → PropAnalyzer als Due-Diligence-Tool + KI-Analyse-Automation
- PropTech     → Partnerschaft/Integration / White-Label

Ausgabe:
- .tmp/b2b_emails_ready.txt  (direkt kopierbar, eine Email pro Firma)
- Google Sheet Tab "B2B-Email" Spalte "Cold-Email" aktualisiert

Usage:
    python tools/write_b2b_emails.py --dry-run   # Nur Terminal, kein Upload
    python tools/write_b2b_emails.py             # Terminal + Sheet-Update
"""

import sys
import json
import argparse
from pathlib import Path
from datetime import datetime

sys.path.insert(0, str(Path(__file__).parent.parent))
from tools.utils import load_env, get_env, tmp_path

# Kontakte die NICHT kontaktiert werden sollen
SKIP_COMPANIES = {
    "Brickwise",   # Platzhalter-Email (max.mustermann@email.com)
    "Casai",       # support@-Postfach, kein Entscheider
    "Vacasa",      # US-Firma, deutsche Email macht keinen Sinn
}

SENDER_SIGNATURE = """Viele Grüße,
Chimezie Obi
KI-Automatisierungen für Immobilienunternehmen
chimezie@propanalyzer.de"""

# Firmenspezifischer Kontext fuer bessere Email-Qualitaet
#
# person_hook (optional): Persoenlicher Hook ueber den Entscheider/Gruender.
# Trage hier echte, verifizierte Infos ein — z.B. aus LinkedIn oder Interviews.
# Beispiele: "Gruender kommt aus Hamburg, hat frueher bei Vonovia gearbeitet"
#            "CEO posted regelmaessig ueber seinen Hund auf LinkedIn"
#            "Gruenderin hat VWL in Muenchen studiert, vorher McKinsey"
# Wenn leer: Fallback auf Firmen-Hook fuer den Betreff.
COMPANY_CONTEXT = {
    "Smartments": {
        "beschreibung": "Berliner Apartmentanbieter fuer moeblierten Wohnen auf Zeit, business travel",
        "hook": "ihr seid auf moeblierten Wohnraum auf Zeit spezialisiert",
        "person_hook": "",  # z.B. "Gruender Marcus Riecke kommt aus Berlin, Ex-Zalando"
    },
    "Wunderflats": {
        "beschreibung": "Deutschlands groesste Plattform fuer moeblierten Wohnraum auf Zeit",
        "hook": "ihr verbindet tausende Eigentueumer mit Mietern auf Zeit",
        "person_hook": "",
    },
    "Habyt": {
        "beschreibung": "Globales Co-Living und flexible Apartments Unternehmen (ex-Quarters), in Berlin gegruendet",
        "hook": "ihr managed flexible Wohnkonzepte in mehreren Staedten weltweit",
        "person_hook": "",
    },
    "Homeday": {
        "beschreibung": "Online-Maklerburo mit KI-gestuetzter Immobilienbewertung, Berlin-basiert",
        "hook": "ihr nutzt bereits Technologie fuer schnellere Immobilienbewertung",
        "person_hook": "",
    },
    "PlanetHome": {
        "beschreibung": "Deutschlandweit aktives Makler-Netzwerk mit Fokus auf Eigenheime und Kapitalanlage",
        "hook": "ihr vermittelt sowohl Eigenheime als auch Kapitalanlage-Objekte",
        "person_hook": "",
    },
    "Engel & Voelkers": {
        "beschreibung": "Internationales Premium-Maklerhaus, Hamburg, globales Netzwerk",
        "hook": "ihr bedient internationale High-Net-Worth-Kunden die Rendite-Objekte suchen",
        "person_hook": "",
    },
    "Huettig Rompf": {
        "beschreibung": "Einer der groessten Baufinanzierungsvermittler Deutschlands, Frankfurt",
        "hook": "eure Kunden finanzieren Immobilien — viele davon als Kapitalanlage",
        "person_hook": "",
    },
    "Remax Deutschland": {
        "beschreibung": "Groesstes Maklernetzwerk weltweit, in Deutschland mit hunderten Franchisenehmern",
        "hook": "ihr habt hunderte unabhaengige Makler unter dem Remax-Dach",
        "person_hook": "",
    },
    "Exporo": {
        "beschreibung": "Deutschlands groesste Crowdinvesting-Plattform fuer Immobilien, Hamburg",
        "hook": "eure Investoren legen Geld in Immobilienprojekte an und brauchen schnelle Rentabilitaets-Checks",
        "person_hook": "",
    },
    "Zinsbaustein": {
        "beschreibung": "Berliner Immobilien-Crowdinvesting-Plattform fuer Privatanleger",
        "hook": "ihr kuratiert Immobilienprojekte fuer eure Anleger und macht Due Diligence",
        "person_hook": "",
    },
    "Immoprentice": {
        "beschreibung": "Immobilien-Investment-Blog und Community, Fokus auf passive Einkommen durch Vermietung",
        "hook": "eure Community sind genau die Leute die PropAnalyzer brauchen",
        "person_hook": "",
    },
    "Casavi": {
        "beschreibung": "PropTech-Startup aus Berlin: Software fuer Hausverwaltungen und WEG-Verwaltungen",
        "hook": "ihr baut Software fuer Hausverwaltungen — euer Markt ist unser Markt",
        "person_hook": "",
    },
    "Immoware24": {
        "beschreibung": "Cloud-basierte Hausverwaltungssoftware aus Halle, fuer professionelle Verwalter",
        "hook": "eure Kunden verwalten tausende Einheiten und suchen nach smarten Zusatztools",
        "person_hook": "",
    },
    "Haufe Immobilien": {
        "beschreibung": "Fuehrender Verlag und Software-Anbieter fuer die Immobilienwirtschaft, Freiburg",
        "hook": "ihr erreicht die gesamte deutsche Immobilienbranche mit euren Produkten und Inhalten",
        "person_hook": "",
    },
    "e-domizil": {
        "beschreibung": "Deutsche Ferienwohnungs-Plattform mit tausenden Objekten, Teil von HomeToGo",
        "hook": "ihr managed eine riesige Anzahl an STR-Objekten in ganz Deutschland",
        "person_hook": "",
    },
    "Atraveo": {
        "beschreibung": "Eines der groessten deutschen Ferienhaus-Portale, tausende Objekte europaweit",
        "hook": "ihr habt tausende Eigentueumer die wissen wollen ob ihr Objekt profitabel ist",
        "person_hook": "",
    },
    "Interhome": {
        "beschreibung": "Europaweit aktiver Ferienwohnungs-Anbieter, jetzt Teil von HomeToGo",
        "hook": "ihr managed Ferienwohnungen professionell fuer Eigentueumer",
        "person_hook": "",
    },
}

# Pitch-Templates nach Firmentyp — Fokus: KI-Automatisierung (nicht PropAnalyzer)
PITCH_BY_TYPE = {
    "STR-Management": {
        "pitch_fokus": (
            "Ich baue KI-Agenten die STR-Management-Prozesse automatisieren. "
            "Konkret: automatische Gästekommunikation (Check-in, Fragen, Bewertungsanfragen), "
            "dynamische Preisoptimierung basierend auf Marktdaten, "
            "und automatische Auslastungsreports. "
            "Das spart dem Team 5-10 Stunden pro Woche — ohne dass ein Entwickler dauerhaft gebraucht wird."
        ),
        "cta": "Kurzes Gespraech vorschlagen",
        "ton": "Casual-professionell, Gruender zu Gruender, Du-Form",
    },
    "Makler": {
        "pitch_fokus": (
            "Ich baue KI-Agenten speziell fuer Maklerbueros: "
            "automatische Exposé-Erstellung aus Objektdaten (spart 2-3 Stunden pro Objekt), "
            "KI-Marktberichte fuer Kunden auf Knopfdruck, "
            "und automatisierte Follow-up-Emails an Interessenten. "
            "Kein generisches Tool — ich baue was genau zu euren Prozessen passt."
        ),
        "cta": "Kurzes Gespraech vorschlagen, Sie-Form",
        "ton": "Professionell, Sie-Form, direkt und konkret",
    },
    "Investment": {
        "pitch_fokus": (
            "Ich baue KI-Agenten die Investment-Prozesse automatisieren: "
            "schnellere Due Diligence durch automatische Datenauswertung, "
            "Renditeberechnungen auf Knopfdruck, "
            "und automatische Investor-Reports. "
            "Das macht manuelle Tabellenarbeit ueberfluessig."
        ),
        "cta": "Kurzes Gespraech vorschlagen",
        "ton": "Analytisch, zahlenorientiert, Du-Form bei Startups / Sie-Form bei groesseren Unternehmen",
    },
    "PropTech": {
        "pitch_fokus": (
            "Ich baue individuelle KI-Features fuer PropTech-Plattformen: "
            "smarte Empfehlungen, automatische Datenauswertungen, "
            "oder KI-Agenten die euren Kunden echten Mehrwert bringen. "
            "Kein Copy-Paste — ich baue was in eure Architektur passt."
        ),
        "cta": "Kurzes Gespraech vorschlagen, Du-Form bei Startups",
        "ton": "Professionell, B2B-Partnerschaft-Sprache, Du-Form bei Startups",
    },
    "Hausverwaltung": {
        "pitch_fokus": (
            "Ich baue KI-Agenten fuer Hausverwaltungen: "
            "automatische Mieteranfragen beantworten, "
            "Instandhaltungs-Tickets automatisch weiterleiten und priorisieren, "
            "und Dokumentenverarbeitung (Mietvertraege, Nebenkostenabrechnungen). "
            "Das reduziert den manuellen Aufwand deutlich."
        ),
        "cta": "Kurzes Gespraech vorschlagen, Sie-Form",
        "ton": "Professionell, Sie-Form, direkt und konkret",
    },
}


def generate_email(contact: dict, client) -> dict:
    """Generiert Betreff + Email-Text fuer eine Firma via Claude Sonnet."""
    name = contact["name"]
    company_type = contact["type"]
    ctx = COMPANY_CONTEXT.get(name, {})
    pitch = PITCH_BY_TYPE.get(company_type, PITCH_BY_TYPE["STR-Management"])

    beschreibung = ctx.get("beschreibung", f"{company_type}-Unternehmen")
    hook = ctx.get("hook", "ihr seid im Immobilienbereich aktiv")
    person_hook = ctx.get("person_hook", "").strip()

    # Betreff-Anweisung je nach verfuegbaren Daten
    if person_hook:
        betreff_anweisung = f"""BETREFF-HOOK (persoenlich, verifiziert): {person_hook}
   Format: [persoenlicher Hook ueber Entscheider] + {name} + propanalyzer.de
   Beispiel-Logik (Sam McKenna): "Schweiz + Le Dip Cheeseburger + [Firmenname]" — macht nur fuer die Person Sinn.
   Nutze den persoenlichen Hook so dass nur der Empfaenger versteht warum er steht."""
        erster_satz_anweisung = f"""ERSTER SATZ — Variante B (persoenlicher Hook vorhanden):
   Gehe direkt auf den verifizierten persoenlichen Hook ein.
   Beispiel: "[Name], ich habe [konkreter Fakt aus person_hook] gesehen/gelesen und [authentische Verbindung]."
   WICHTIG: Nur genau das schreiben was in "{person_hook}" steht — nichts hinzuerfinden."""
    else:
        betreff_anweisung = f"""BETREFF-HOOK (Firmen-Ebene als Fallback): {hook}
   Format: [firmenspezifischer Hook] + {name} + propanalyzer.de
   Beispiel-Logik: "moeblierten Wohnraum auf Zeit + Smartments + propanalyzer.de"
   Macht fuer Aussenstehende keinen vollstaendigen Sinn — genau richtig."""
        erster_satz_anweisung = """ERSTER SATZ — Variante A (kein persoenlicher Hook):
   "Wir wurden noch nicht richtig vorgestellt, aber ich bin Chimezie Obi und [kurze authentische Verbindung zur Firma]."
   NIEMALS behaupten einen Post oder Artikel gesehen zu haben — nur verifizierte Fakten."""

    prompt = f"""Du schreibst eine B2B Cold-Email nach dem SMYKM-Framework (Show Me You Know Me).
Absender: Chimezie Obi — baut KI-Automatisierungen fuer Immobilienunternehmen.

EMPFAENGER-FIRMA: {name}
Firmentyp: {company_type}
Was die Firma macht: {beschreibung}

WAS DU ANBIETEST:
{pitch['pitch_fokus']}

TON: {pitch['ton']}

=== SMYKM EMAIL-STRUKTUR (PFLICHT) ===

1. BETREFF:
   {betreff_anweisung}
   WICHTIG: KEIN "propanalyzer.de" im Betreff. KEIN "PropAnalyzer" im Betreff.
   Max 6 Woerter, lowercase ausser Eigennamen.
   Gut: "KI fuer eure Exposés", "Automatisierung der Gaestekommunikation"
   Schlecht: "kurze Frage", "Idee fuer euer Team", "PropAnalyzer fuer {name}"

2. {erster_satz_anweisung}

3. KONKRETES PROBLEM BENENNEN (1 Satz):
   Zeig dass du weisst welcher Ablauf bei {name} am meisten Zeit oder Geld kostet.
   Noch keine Loesung nennen. Nur das Problem.

4. LOESUNG (1-2 Saetze):
   "Ich baue KI-Agenten die [konkret das Problem] automatisieren."
   Kein PropAnalyzer erwaehnen. Nur: was du baust + konkrete Zeitersparnis oder Effizienzgewinn.
   Adressiere kurz den wahrscheinlichsten Einwand: "Wir haben das schon" → erklaere kurz warum dein Ansatz trotzdem relevant ist.

5. CLOSING — exakt diese Formulierung:
   Sie-Form: "Haben Sie in den naechsten ein bis zwei Wochen Zeit, mehr zu erfahren? Lassen Sie mich wissen, was fuer Sie passt, und ich schicke Ihnen eine Einladung zu."
   Du-Form:  "Habt ihr in den naechsten ein bis zwei Wochen Zeit, mehr zu erfahren? Lasst mich wissen, was fuer euch passt, und ich schicke eine Einladung."
   KEIN Kalenderlink. KEINE spezifischen Zeiten.

=== STIL-REGELN ===
- Schreib wie ein Mensch der das in 5 Minuten tippt — kein ChatGPT-Ton
- Max 5 Saetze im Email-Text (ohne Betreff, ohne Closing)
- Kurze Saetze. Mal laenger. Abwechslung in der Satzlaenge.
- Keine Bullet Points, keine nummerierten Listen im Email-Text
- Keine KI-Muster: kein "revolutionaer", "innovativ", "Mehrwert", "skalieren", "ich wuerde mich freuen"
- Kein "Sehr geehrte", kein "ich moechte mich vorstellen"
- KEIN PropAnalyzer im Email-Text, KEIN propanalyzer.de im Email-Text
- Echte Umlaute: ae→ä, oe→ö, ue→ü, ss→ß wo korrekt
- Chimezie erwaehnt sein Alter nicht
- Email endet NICHT mit Signatur — wird separat hinzugefuegt
- Beginne mit: "Hallo," (neue Zeile danach)

Gib deine Antwort als JSON zurueck:
{{
  "betreff": "Die Betreffzeile (max 6 Woerter, kein PropAnalyzer, kein propanalyzer.de)",
  "email": "Der Email-Text (SMYKM-Struktur, menschlich, kein AI-Gefuehl)"
}}

Antworte NUR mit validem JSON."""

    import json as json_mod
    msg = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=500,
        messages=[{"role": "user", "content": prompt}],
    )

    raw = msg.content[0].text.strip()
    if raw.startswith("```"):
        parts = raw.split("```")
        raw = parts[1]
        if raw.startswith("json"):
            raw = raw[4:]
    return json_mod.loads(raw.strip())


def update_sheet_column(contacts_with_emails: list[dict]) -> None:
    """Aktualisiert die Spalte 'Cold-Email' im Google Sheet Tab 'B2B-Email'."""
    try:
        from google.oauth2.credentials import Credentials
        from google.auth.transport.requests import Request
        from googleapiclient.discovery import build
    except ImportError:
        print("WARNUNG: Google-Bibliotheken fehlen, Sheet-Update uebersprungen.")
        return

    token_path = Path(__file__).parent.parent / "token.json"
    if not token_path.exists():
        print("WARNUNG: token.json fehlt, Sheet-Update uebersprungen.")
        return

    creds = Credentials.from_authorized_user_file(
        str(token_path), ["https://www.googleapis.com/auth/spreadsheets"]
    )
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        token_path.write_text(creds.to_json(), encoding="utf-8")

    service = build("sheets", "v4", credentials=creds)
    sheet_id = "1snvW8c_FRN0R0TPKaQ74lwBzVJjwJCK_Za_rsVJDrQs"

    # Alle Zeilen aus B2B-Email Tab lesen
    result = service.spreadsheets().values().get(
        spreadsheetId=sheet_id, range="B2B-Email!A:J"
    ).execute()
    rows = result.get("values", [])
    if not rows:
        print("WARNUNG: Sheet-Tab 'B2B-Email' ist leer.")
        return

    # Index-Map: Firmenname → Zeilennummer (1-basiert, Header = Zeile 1)
    name_to_row = {}
    for i, row in enumerate(rows[1:], start=2):  # skip header
        if row:
            name_to_row[row[0]] = i

    # Betreff (Spalte K = Index 10) + Cold-Email (Spalte J = Index 9) updaten
    updates = []
    for c in contacts_with_emails:
        row_num = name_to_row.get(c["name"])
        if row_num:
            full_email = c["email_text"] + "\n\n" + SENDER_SIGNATURE
            betreff = c.get("betreff", "")
            # Spalte J (Cold-Email) = Index 10 (A=1)
            updates.append({
                "range": f"B2B-Email!J{row_num}",
                "values": [[full_email]],
            })
            # Spalte K (Betreff) — falls vorhanden; sonst Notizen-Spalte nutzen
            updates.append({
                "range": f"B2B-Email!I{row_num}",  # Spalte I = Notizen
                "values": [[f"Betreff: {betreff}"]],
            })

    if updates:
        service.spreadsheets().values().batchUpdate(
            spreadsheetId=sheet_id,
            body={
                "valueInputOption": "RAW",
                "data": updates,
            }
        ).execute()
        print(f"Sheet aktualisiert: {len(updates)//2} Zeilen")


def save_txt(contacts_with_emails: list[dict]) -> Path:
    """Speichert alle Emails als .txt Datei fuer direktes Kopieren."""
    lines = []
    lines.append("=" * 70)
    lines.append("PropAnalyzer B2B Outreach — Fertige Emails")
    lines.append(f"Erstellt: {datetime.now().strftime('%d.%m.%Y %H:%M')}")
    lines.append("=" * 70)
    lines.append("")

    for i, c in enumerate(contacts_with_emails, 1):
        lines.append(f"{'=' * 70}")
        lines.append(f"#{i} — {c['name']} ({c['type']})")
        lines.append(f"AN:      {c['contact_email']}")
        lines.append(f"BETREFF: {c.get('betreff', '—')}")
        lines.append(f"{'=' * 70}")
        lines.append("")
        lines.append(c["email_text"])
        lines.append("")
        lines.append(SENDER_SIGNATURE)
        lines.append("")

    out = tmp_path("b2b_emails_ready.txt")
    out.write_text("\n".join(lines), encoding="utf-8")
    return out


def main():
    parser = argparse.ArgumentParser(description="B2B Cold-Emails generieren")
    parser.add_argument("--dry-run", action="store_true", help="Kein Sheet-Update")
    args = parser.parse_args()

    load_env()

    import anthropic
    api_key = get_env("ANTHROPIC_API_KEY")
    client = anthropic.Anthropic(api_key=api_key)

    # Kontakte laden
    json_file = tmp_path("realestate_contacts.json")
    if not json_file.exists():
        print("FEHLER: .tmp/realestate_contacts.json nicht gefunden.")
        print("Bitte zuerst ausfuehren: python tools/find_realestate_contacts.py")
        return 1

    all_contacts = json.loads(json_file.read_text(encoding="utf-8"))

    # Schlechte Kontakte filtern
    contacts = [c for c in all_contacts if c["name"] not in SKIP_COMPANIES]
    skipped = [c["name"] for c in all_contacts if c["name"] in SKIP_COMPANIES]

    print(f"\n{'='*70}")
    print(f"PropAnalyzer B2B Cold-Emails — Claude Sonnet")
    print(f"Targets: {len(contacts)} Firmen (uebersprungen: {', '.join(skipped)})")
    print(f"{'='*70}\n")

    results = []
    for i, contact in enumerate(contacts, 1):
        name = contact["name"]
        company_type = contact["type"]
        email_addr = contact["email"]
        print(f"[{i}/{len(contacts)}] {name} ({company_type}) ...", end=" ", flush=True)

        try:
            generated = generate_email(contact, client)
            betreff = generated.get("betreff", "PropAnalyzer — kurze Frage")
            email_text = generated.get("email", "")

            result = {
                "name": name,
                "type": company_type,
                "contact_email": email_addr,
                "url": contact.get("url", ""),
                "betreff": betreff,
                "email_text": email_text,
            }
            results.append(result)
            print("OK")

            # Vorschau
            print(f"    Betreff: {betreff}")
            preview = email_text[:100].replace("\n", " ")
            print(f"    Text:    {preview}...")
            print()

        except Exception as e:
            print(f"FEHLER: {e}")
            continue

    # TXT-Datei speichern
    txt_path = save_txt(results)
    print(f"\n{'='*70}")
    print(f"Fertig: {len(results)} Emails generiert")
    print(f"TXT-Datei: {txt_path}")

    # Sheet updaten
    if not args.dry_run and results:
        print("\nAktualisiere Google Sheet...")
        update_sheet_column(results)
        print(f"Sheet: https://docs.google.com/spreadsheets/d/1snvW8c_FRN0R0TPKaQ74lwBzVJjwJCK_Za_rsVJDrQs")
    elif args.dry_run:
        print("\n[DRY RUN] Sheet-Update uebersprungen.")

    return 0


if __name__ == "__main__":
    sys.exit(main())
