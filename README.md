# KI-News-Agent

Automatisierter Research-, Bewertungs- und Distributions-Agent für KI-News: recherchiert täglich eigenständig, bewertet die Relevanz mit KI und spielt die Ergebnisse auf mehreren Kanälen aus – inklusive täglichem Audio-Podcast.

Entstanden als Portfolio-Projekt während der Umschulung zum Fachinformatiker für Systemintegration (FISI). Seit Ende November 2026 läuft der Agent nicht mehr über GitHub Actions, sondern über **n8n auf meinem eigenen Server** (Homelab).

🔗 **Live-Dashboard:** [dome-ki-news.streamlit.app](https://dome-ki-news.streamlit.app)
📡 **Telegram-Kanal:** [t.me/KI_NEWS_AGENT](https://t.me/KI_NEWS_AGENT)

---

## Was macht der Agent?

Jeden Tag läuft vollautomatisch eine Pipeline, die:

1. **recherchiert** – RSS-Feeds ausgewählter Quellen (u. a. OpenAI, Google DeepMind, heise, MIT Technology Review, Ars Technica) plus ergänzende Websuche über die Claude-API,
2. **prüft** – Duplikate per URL-Abgleich und inhaltlich per KI erkennen,
3. **bewertet** – Claude Haiku fasst jeden Artikel zusammen, vergibt Kategorie und Relevanz (Hoch / Mittel / Niedrig) mit Begründung,
4. **speichert** – strukturiert in einer PostgreSQL-Datenbank (Supabase),
5. **ausspielt**:
   - **Dashboard** (Streamlit) – alle Einträge mit Filtern und Link zur Originalquelle
   - **Täglicher Podcast** – KI-Sprechtext der Tagesnews, vertont mit Google Cloud Text-to-Speech, als MP3 im Telegram-Kanal
   - **Wochenrückblick** – montags von Claude Sonnet geschrieben (Dashboard), dienstags als Teaser im Telegram-Kanal

Kein manueller Eingriff nötig.

---

## Architektur

```mermaid
flowchart LR
    A[n8n<br/>eigener Server] -->|täglich| B[Sammeln & Bewerten<br/>Python]
    A -->|täglich| P[Podcast<br/>Python]
    A -->|wöchentlich| W[Wochenrückblick<br/>Python]
    B --> C[Claude API<br/>Websuche + Haiku]
    C --> D[(Supabase<br/>PostgreSQL)]
    D --> P
    P --> T[Google Cloud TTS]
    T --> H[Telegram-Kanal]
    D --> W
    W --> S[Claude Sonnet]
    S --> D
    W --> H
    D --> E[Streamlit-Dashboard]
```

**Ablauf kurz:** n8n übernimmt die Zeitsteuerung und startet die Python-Skripte aus diesem Repo. Die Skripte holen die News, lassen sie von Claude bewerten und schreiben alles nach Supabase. Daraus entstehen der tägliche Podcast (KI-Zusammenfassung → Google Cloud TTS → Telegram), der Wochenrückblick und das Dashboard.

| Job | Rhythmus | Skript |
|---|---|---|
| Sammeln & Bewerten | täglich, früh morgens | `src/main.py` |
| Podcast | täglich, direkt danach | `src/daily_podcast.py` |
| Wochenrückblick erzeugen | montags | `src/weekly_summary.py` |
| Wochen-Teaser an Telegram | dienstags | `src/send_telegram.py` |

---

## Warum der Umzug auf den eigenen Server?

- **Kontrolle:** GitHub startete die geplanten Läufe zuletzt teils um Stunden verspätet. Mit n8n laufen die Jobs pünktlich, Logs und Fehler sehe ich direkt auf meinem Server.
- **Kosten:** Keine zusätzlichen Hosting-Kosten – der Server läuft ohnehin. Parallel wurden die API-Kosten optimiert (Bewertung in Paketen, schlankere Websuche, günstigeres Modell für den Podcast): von ca. 8 auf **ca. 2,50–3 USD pro Monat**.
- **Lernwert:** Workflow-Automatisierung mit n8n, Betrieb eines eigenen Dienstes im Homelab – genau die Themen aus der FISI-Umschulung.

---

## Tech-Stack

| Bereich | Technologie |
|---|---|
| Sprache | Python 3.12 |
| Automatisierung | n8n (self-hosted, eigener Server) |
| Datenbank | Supabase (PostgreSQL) |
| KI | Claude API – Websuche, Claude Haiku 4.5 (Bewertung, Podcast-Text), Claude Sonnet (Wochenrückblick) |
| Sprachausgabe | Google Cloud Text-to-Speech (SSML für korrekte Aussprache von „KI“, „IT“, „AI“) |
| Dashboard | Streamlit (Streamlit Community Cloud) |
| Distribution | Telegram Bot API |

**Laufende Kosten:** ca. 2,50–3 USD/Monat (Claude-API). Supabase, Google TTS und Streamlit laufen im kostenlosen Kontingent.

---

## Zuverlässigkeit

- **Retry beim Telegram-Versand:** bis zu 3 Versuche bei Netzwerkfehlern, Zeitüberschreitung oder Überlastung; andere Fehler brechen sofort ab
- **Podcast nachsenden:** die letzte MP3 wird vor dem Versand abgelegt und kann mit `python src/daily_podcast.py --nachsenden` erneut verschickt werden, ohne neu zu erzeugen
- **Robustes Parsing:** KI-Antworten werden geprüft; schlägt ein Bewertungspaket fehl, werden die Artikel einzeln nachbewertet

---

## Datenmodell (Supabase/PostgreSQL)

| Tabelle | Zweck |
|---|---|
| `quellen` | Erfasste Quellen der recherchierten News |
| `kategorien` | Kategorisierung der Einträge |
| `news_eintraege` | Einzelne bewertete News-Einträge (Kern-Tabelle, Zusatzdaten als JSONB) |
| `wochenrueckblicke` | Generierte wöchentliche Zusammenfassungen |

---

## Design System

Einheitlicher „Dark Tech / Terminal“-Look für Dashboard und Telegram-Kanal:

- Hintergrund: `#0E1117`, Akzentfarbe: `#00D9FF` (Cyan)
- Schrift: Inter (Fließtext) + JetBrains Mono (technische Werte)
- Logo: Signal-Motiv

---

## Screenshots

![Dashboard – Wochenrückblick](docs/screenshots/dashboard-wochenrueckblick.jpg)
![Dashboard – News-Tabelle](docs/screenshots/dashboard-tabelle.jpg)
![Telegram-Kanal](docs/screenshots/telegram-kanal.jpg)

---

## Lokal ausführen

```bash
git clone https://github.com/Hill-Dominik/ki-news-agent.git
cd ki-news-agent
pip install -r requirements.txt
cp .env.example .env   # Werte eintragen, .env wird nie committed
python src/main.py
```

Benötigte Umgebungsvariablen (nur Namen, Werte gehören in die `.env`):

| Variable | Wofür |
|---|---|
| `SUPABASE_URL`, `SUPABASE_SERVICE_KEY` | Datenbank (Schreibzugriff) |
| `ANTHROPIC_API_KEY` | Claude-API inkl. Websuche |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | Versand in den Telegram-Kanal |
| `GOOGLE_TTS_CREDENTIALS` | Service-Account (JSON) für Google Cloud TTS |

Dashboard lokal: `pip install -r dashboard/requirements.txt` und `streamlit run dashboard/app.py`. Secrets dafür in `dashboard/.streamlit/secrets.toml` (Vorlage: `secrets.toml.example`, gitignored); das Dashboard nutzt nur einen lesenden Schlüssel.

Supabase: Tabellen wie oben anlegen. War „auto-expose tables“ beim Projekt-Setup deaktiviert, müssen die Rechte für `service_role` und `anon` per SQL vergeben werden.

---

## Projektstruktur

```
ki-news-agent/
├── config/
│   └── quellen.yaml            # RSS-Feeds und Suchanfragen
├── dashboard/
│   ├── app.py                  # Streamlit-Dashboard
│   ├── assets/                 # Logo, Favicon
│   └── requirements.txt
├── docs/screenshots/
├── src/
│   ├── main.py                 # Sammeln & Bewerten (täglicher Lauf)
│   ├── sources.py              # RSS + Websuche
│   ├── bewertung.py            # Bewertung mit Claude (in Paketen)
│   ├── db.py                   # Supabase-Anbindung
│   ├── daily_podcast.py        # Podcast-Text, TTS, Versand
│   ├── weekly_summary.py       # Wochenrückblick
│   ├── send_telegram.py        # Wochen-Teaser an Telegram
│   ├── telegram_versand.py     # Telegram-Versand mit Retry
│   └── utils.py                # gemeinsame Hilfsfunktionen
├── .env.example
├── requirements.txt
└── README.md
```

---

## Sicherheit

- Keine Secrets im Code, in Commits oder im Klartext – ausschließlich über Umgebungsvariablen (lokal und auf dem Server über eine `.env`, die nie ins Repo kommt)
- Server-Details (Adressen, Zugänge, Konfiguration) sind bewusst nicht Teil dieses öffentlichen Repos
- Supabase: Least-Privilege – schreibender Schlüssel nur im Agenten, das Dashboard liest mit einem öffentlichen Nur-Lese-Schlüssel, Row-Level-Security aktiv
- Vor jedem Commit: `git status -u`, damit keine Secret-Dateien mitkommen

---

## Projektverlauf

| Datum | Meilenstein |
|---|---|
| 08/2026 | Planung, Datenbank, tägliche Pipeline live (GitHub Actions) |
| 09/2026 | Dashboard, Wochenrückblick, Telegram-Kanal, täglicher Podcast, Design System |
| 09/2026 | 4 Wochen Testphase mit Feedback aus dem Umschulungs-Jahrgang (Aussprache-Fix per SSML) |
| 11/2026 | API-Kosten von ca. 8 auf ca. 2,50–3 USD/Monat gesenkt |
| 11/2026 | Umzug der Automatisierung von GitHub Actions zu n8n auf dem eigenen Server |

---

## Autor

Dominik – gebaut im Rahmen der FISI-Umschulung als Lern- und Portfolio-Projekt.
📧 dominik.hill1988@gmail.com

## Lizenz

MIT – siehe [LICENSE](LICENSE).
