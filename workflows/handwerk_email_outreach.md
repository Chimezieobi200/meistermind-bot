# Handwerk Email Outreach — Täglicher Workflow

## Ziel
Täglich ~50 personalisierte Cold-Emails an Handwerksbetriebe versenden, die unter Personalmangel leiden. Ziel: Interesse an KI-Automatisierungs-Lösungen wecken.

## Voraussetzungen (einmalig einrichten)

### 1. IONOS Domain + E-Mail
- Neue Domain auf IONOS kaufen (z.B. `chimezie-automation.de`)
- E-Mail erstellen (z.B. `chimezie@chimezie-automation.de`)
- In `.env` eintragen: `HANDWERK_SENDER_EMAIL=chimezie@[neuedomain].de`
- IONOS-Passwort ggf. aktualisieren: `IONOS_EMAIL_PASSWORD=...`

### 2. Google Sheet anlegen
- Neues Google Sheet erstellen: `Handwerk-Outreach`
- Tab umbenennen zu: `Handwerk-Email`
- Spaltenheader Zeile 1: `Firmenname | Typ | Stadt | Website | E-Mail | Status | Kontaktiert am | Antwort | Notizen | Cold-Email`
- Sheet-ID aus der URL kopieren → in `.env` eintragen: `HANDWERK_SHEET_ID=...`

### 3. .env vollständig
```
HANDWERK_SHEET_ID=<Sheet-ID>
HANDWERK_SENDER_EMAIL=chimezie@<neuedomain>.de
IONOS_EMAIL_PASSWORD=<Passwort>
GOOGLE_MAPS_API_KEY=<bereits vorhanden>
ANTHROPIC_API_KEY=<bereits vorhanden>
```

---

## Täglicher Ablauf

### Schritt 1 — Neue Leads finden (jeden Tag)
```bash
python tools/find_handwerk_leads.py --count 20
```
- Sucht automatisch nach dem heutigen Handwerk-Typ (rotiert Mo–Sa)
- Extrahiert E-Mail aus Impressum via Claude Haiku
- Schreibt ~15–20 neue Kontakte ins Sheet

Bei Bedarf Typ manuell wählen:
```bash
python tools/find_handwerk_leads.py --type Elektriker --count 20
python tools/find_handwerk_leads.py --type SHK --count 20
```

### Schritt 2 — Emails generieren
```bash
python tools/write_handwerk_emails.py
```
- Liest alle Kontakte mit Status="Neu"
- Scrapt Website kurz für Kontext
- Generiert SMYKM-Email mit Claude Sonnet
- Schreibt Email-Text + Betreff ins Sheet

Nur eine begrenzte Anzahl:
```bash
python tools/write_handwerk_emails.py --limit 20
```

### Schritt 3 — Emails versenden
```bash
python tools/send_b2b_emails.py --limit 50
```
- Sendet max. 50 Emails pro Tag (Warm-up: erste Woche nur 10/Tag)
- 15–20 Sekunden Delay zwischen Emails (Anti-Spam)
- Markiert jede gesendete Email als "Versendet" im Sheet

### Schritt 4 — Follow-ups (nach 5 Tagen)
```bash
python tools/follow_up_emails.py
```
- Sendet automatisch Follow-ups an alle ohne Antwort nach ≥5 Tagen
- Betreff: "Re: [Original-Betreff]"

---

## Warm-up Plan (neue Domain)

| Woche | Emails/Tag |
|-------|-----------|
| 1     | 5–10      |
| 2     | 15–20     |
| 3     | 25–30     |
| 4+    | 40–50     |

Nicht zu schnell steigern — neue Domain hat keine Reputation.

---

## Status-Werte im Sheet

| Status              | Bedeutung                          |
|---------------------|------------------------------------|
| Neu                 | Gefunden, noch kein Email-Text     |
| Versendet           | Cold-Email gesendet                |
| Follow-up gesendet  | Follow-up nach 5 Tagen gesendet    |
| Geantwortet         | Hat geantwortet (manuell setzen)   |
| Interessiert        | Interesse gezeigt (manuell setzen) |
| Kein Interesse      | Abgesagt (manuell setzen)          |

---

## Dry-Run Testen (vor erstem Live-Lauf)

```bash
# Schritt 1: Leads finden, nicht ins Sheet schreiben
python tools/find_handwerk_leads.py --dry-run

# Schritt 2: Emails generieren, nicht ins Sheet schreiben
python tools/write_handwerk_emails.py --dry-run

# Schritt 3: Versand-Vorschau, keine echten Emails
python tools/send_b2b_emails.py --dry-run --limit 5
```

---

## Handwerk-Typen (tägliche Rotation)

| Wochentag  | Typ        | Warum                                    |
|------------|------------|------------------------------------------|
| Montag     | Elektriker | Größter Mangel, gut zahlend              |
| Dienstag   | SHK        | Sanitär/Heizung/Klima — starker Mangel   |
| Mittwoch   | Bau        | Bauunternehmen, viele Anfragen           |
| Donnerstag | Maler      | Kleinbetriebe, direkter Entscheider      |
| Freitag    | Dachdecker | Saisonal stark, Notfall-Nische           |
| Samstag    | Facility   | Passt zu Hausmeister-Hintergrund         |

---

## Bekannte Einschränkungen

- **Google Maps API**: Gratis bis $200 Credits/Monat (~4.000 Places-Anfragen)
- **Impressum-Scraping**: Einige Firmen haben kein Impressum oder es ist JS-rendered → kein Email
- **IONOS SMTP**: Limit ca. 3 Emails/Minute → bei 50 Emails: ~20 Minuten Laufzeit
- **Claude Haiku**: Manchmal falsches Email-Format → Regex-Fallback aktiv
