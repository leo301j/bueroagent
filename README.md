# bueroagent — Büro-Agent für Handwerksbetriebe

Agentware 2026, Track **Inbox & Calendar**. Der Agent liest ein Test-Postfach, schreibt Angebote,
Terminvorschläge und Rückfragen und legt die Antworten im Test-Ausgang ab. Er läuft allein in einem
**Mandat** (`mandate.toml`). Jeder Schritt steht in einem **Trace mit Hash-Kette**. Ein **Kill Switch**
stoppt den Lauf, auch mitten in einem schreibenden Tool-Aufruf.

> Stand: Werkpaket 1 (Fr 27.11.). Mock-Durchstich läuft, echter Modell-Lauf noch nicht verdrahtet
> (Zugangstest offen). Lizenz: noch nicht festgelegt.

## Start

```sh
curl -LsSf https://astral.sh/uv/install.sh | sh   # uv holt Python selbst
uv run demo                                        # MOCK: ohne Schlüssel, ohne Modell-Netz
uv run verify runs/<lauf-id> --anker               # Hash-Kette + Anker prüfen
uv run show runs/<lauf-id>                         # Ereignisse anzeigen (belegt nichts)
```

Eine Startzeit ist noch nicht gemessen und wird erst nach dem Fremdstart-Test hier eingetragen.

## Ablauf

Eingang → **Klassifizieren** (Modell wählt angebot / termin / rueckfrage / ablehnung) → **Planen und
Validieren** (Code) → **Gate** vor jedem Tool (Feldherkunft, Mandat) → **Tool** als eigener Prozess
→ **Supervisor** veröffentlicht als Einziger, unter der Sperre, die auch der Stopp nutzt → **Trace**.

- **Empfänger** kommt nur aus der Absenderadresse (Kopfdaten). Reply-To, CC und Adressen aus dem Text
  werden ignoriert. Liefert das Modell einen Empfänger, verbietet das Gate die Aktion.
- **Kundenakte** gibt es nur für die zugeordnete Kunden-ID (`data/kunden/zuordnung.toml`).
- **Betrag** = Katalogpreis × geprüfte Menge, im Code berechnet. Unbekannte Leistung oder unklare Menge
  wird zur Rückfrage.
- **Mandat:** `grenzen` sind verboten, auch mit Freigabe. `schwellen` werden geparkt, eine Freigabe gilt
  einmal und nur für genau diese Argumente.
- **Freitext** des Modells wird geprüft (keine Beträge, Prozente, Adressen, Links, Termine, keine
  wortgleichen 8-Wort-Fragmente aus der Mail), sonst ersetzt ihn ein Standardtext.

## Kill Switch

Auslöser: Datei `STOP` im Projektordner oder in `runs/<id>/`, Strg-C, Schrittgrenze. Ablauf: Latch
(gemeinsame Sperre mit dem Veröffentlichen) → Modellabbruch und Tool-Prozessgruppen TERM→KILL
→ Endkontrolle → `kill_fertig` mit „Veröffentlichungen nach Latch: 0“ aus dem Trace. `runs/<id>/STOPPED`
bleibt liegen, und ein gestoppter Lauf geht nie weiter. Nur macOS und Linux.

## Struktur

| Pfad | Zweck |
|---|---|
| `mandate.toml` | Grenzen und Schwellen |
| `profil.example.toml`, `data/` | fiktive, vertraute Betriebsdaten, Test-Postfach, Mock-Drehbuch |
| `src/bueroagent/` | `gate`, `herkunft`, `planner`, `runner`, `supervisor`, `killswitch`, `prozesse`, `trace`, `mandate` |
| `src/bueroagent/tools/` | Tools (eigene Prozesse) |
| `src/bueroagent/model/` | Modell-Adapter (`mock`; echte folgen) |
| `tests/` | Tests, Trap-Pack-Ergebnisse |

Alle Daten im Repo sind fiktiv. Alle Domains sind Test- oder Beispiel-Domains.
