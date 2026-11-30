# Agent: bueroagent

As of 30 Nov 2026 · Track **Inbox & Calendar** · MIT.
Pitch: turn standard enquiries in a trades office into calculated reply drafts and appointment
proposals, within a mandate and with an auditable action log.

## Architecture and autonomy

Python ≥3.11, standard library at runtime, pytest for tests, uv for installation and commands.
No agent framework, no MCP server. EML files are the trigger. The runner processes a batch
sequentially: classify → plan/validate → gate → tool process → supervisor.
Quotes, appointments and follow-up questions can end up in the local test outbox without intervention.
Threshold cases are parked; the end of a batch does not mean they were approved.

## Tools and permissions

| Tool | Input / effect |
|---|---|
| `akte_lesen` (read customer file) | Reads only the customer file mapped to the From address; returns the salutation |
| `entwurf_schreiben` (write draft) | Writes the reply built by code to `runs/<id>/arbeit/` |
| Supervisor | Re-checks and atomically places the checked bytes in `runs/<id>/ausgang/` |

Fixed tool list from code/mandate, no shell tool for the model. The runner builds paths and arguments.
The model may propose the kind of action, catalogue item, quantity, unit and requested time. Amounts are
calculated by code; concrete requests are cross-checked against the original wording. Free text is
restricted by a positive allow-list of polite phrasings.

Mandate/profile/catalogue/calendar are trusted operational files. Mails and model replies are untrusted.
Hard limits cannot be approved; thresholds require a bound one-time approval.
Tools have the same operating-system rights as the runner: no sandbox.
No SMTP sending, no calendar import, no payments. Test domains are restricted in the mandate.

## Models and access

| Path | Status |
|---|---|
| `MockAdapter` / `PostfachMockAdapter` | Current `demo` entry point; script/keyword heuristics, no language model, no API key, no paid plan |
| `GuthabenClaudeAdapter` (credit-tool adapter) | `uv run agent`: Claude Sonnet (default) or Haiku, one tool subprocess per attempt; access via your own `ANTHROPIC_API_KEY` (`model/claude_direkt.py`) or a local credit tool (`BUEROAGENT_GUTHABEN_WERKZEUG`) |
| `AdaptionAdapter` | Scaffold, `BEREIT=False`; no usable API connection |

Real start: `uv run agent --modell sonnet --max-usd 0.50`. Usage-based pricing (`claude-sonnet-5-5`
$2 / $10 per 1 million input / output tokens, as of 15 Nov 2026). Hard run cap (default $0.50, at most
$2.00; a positive mandate limit applies if smaller), maximum-cost reservation before every attempt,
format retries = the mandate's `max_retries_je_aktion` (2). Without access there is no start (exit 2); the mock stays
`uv run demo`. Real run of 29 Nov (9 mails, $0.0385, VERIFIED) and kill-switch run: `BERICHT-GELDPFAD-2911.md`.
Real run of 30 Nov `echt-video-3011a` (Sonnet, 9 mails, 19.6 s, $0.0386, VERIFIED 112 events, REPLAY
IDENTISCH [replay identical]) and kill-switch run `echt-video-3011-stopp` (exit 3, 0 publications after the latch)
are the runs shown in the video (figures in [README.md](README.md); run folders local only).
A `.env` file is not loaded by the CLI. The mock demo needs no credentials from the jury.

Claude Code and Codex were used as development tools; they are not a runtime dependency.
Offline checks use the mock, stored responses and fake transports; the real runs of 29 and 30 Nov
called Claude Sonnet through the developer's credit tool.

## Observe, stop, verify

`uv run show`, `python -m bueroagent.cli monitor`, `uv run verify … --anker`, `uv run replay …`.
The monitor shows events and open approvals; a running cost total is missing.
Ctrl-C/STOP set the latch and trigger tool/model abort. Audit errors do not prevent the kill,
but can prevent complete proof. Details: [SAFETY.md](SAFETY.md).
Start commands, test status and separation of evidence: [README.md](README.md). Recording: [VIDEO.md](VIDEO.md).

Content follows the recommended structure in the [Agentware briefing](https://agentwarehack.com/brief/),
checked on 29 Nov 2026; no fixed manifest schema is prescribed there.

The program itself (prompts, mails, log output) stays German by design; the German text below is the original.

---

## Deutsche Fassung

Stand 30.11.2026 · Track **Inbox & Calendar** · MIT.
Pitch: Standardanfragen im Handwerksbüro in kalkulierte Antwortentwürfe und Terminvorschläge
überführen, innerhalb eines Mandats und mit prüfbarem Aktionsprotokoll.

## Architektur und Autonomie

Python ≥3.11, Standardbibliothek zur Laufzeit, pytest für Tests, uv für Installation und Befehle.
Kein Agentenframework, kein MCP-Server. EML-Dateien sind der Trigger. Der Runner verarbeitet einen
Stapel sequenziell: Klassifizieren → Planen/Validieren → Gate → Tool-Prozess → Supervisor.
Angebote, Termine und Rückfragen können ohne Eingriff im lokalen Test-Ausgang landen.
Schwellenfälle werden geparkt; das Stapelende bedeutet nicht, dass diese freigegeben wurden.

## Tools und Rechte

| Tool | Eingabe / Wirkung |
|---|---|
| `akte_lesen` | Liest ausschließlich die zur From-Adresse zugeordnete Kundenakte; liefert die Anrede |
| `entwurf_schreiben` | Schreibt die vom Code gebaute Antwort nach `runs/<id>/arbeit/` |
| Supervisor | Prüft erneut und legt geprüfte Bytes atomar nach `runs/<id>/ausgang/` |

Feste Tool-Liste aus Code/Mandat, kein Shell-Tool für das Modell. Der Runner baut Pfade und Argumente.
Das Modell darf Art, Katalogleistung, Menge, Einheit und Zeitwunsch vorschlagen. Beträge berechnet
Code; konkrete Wünsche werden mit Originalangaben abgeglichen. Freitext hat eine positive Höflichkeitsliste.

Mandat/Profil/Katalog/Kalender sind vertraute Betriebsdateien. Mails und Modellantworten sind fremd.
Harte Grenzen sind nicht freigabefähig; Schwellen benötigen eine gebundene Einmalfreigabe.
Tools haben dieselben Betriebssystemrechte wie der Runner: keine Sandbox.
Kein SMTP-Versand, kein Kalenderimport, keine Zahlungen. Test-Domains werden im Mandat begrenzt.

## Modelle und Zugänge

| Weg | Stand |
|---|---|
| `MockAdapter` / `PostfachMockAdapter` | Aktueller `demo`-Einstieg; Drehbuch/Wortheuristik, kein Sprachmodell, kein API-Key, kein kostenpflichtiger Tarif |
| `GuthabenClaudeAdapter` | `uv run agent`: Claude Sonnet (Default) oder Haiku, Werkzeug-Unterprozess je Versuch; Zugang über eigenen `ANTHROPIC_API_KEY` (`model/claude_direkt.py`) oder ein lokales Guthaben-Werkzeug (`BUEROAGENT_GUTHABEN_WERKZEUG`) |
| `AdaptionAdapter` | Gerüst, `BEREIT=False`; keine verwendbare API-Anbindung |

Echtstart: `uv run agent --modell sonnet --max-usd 0.50`. Tarif nutzungsbasiert (`claude-sonnet-5-5`
2 $/10 $ je 1 Mio. Ein-/Ausgabe-Token, Stand 15.11.2026). Harter Laufdeckel (Default 0,50 $, höchstens
2,00 $; ein positives Mandatslimit gilt, wenn kleiner), Höchstkosten-Reservierung vor jedem Versuch,
Format-Retries = `max_retries_je_aktion` des Mandats (2). Ohne Zugang kein Start (Exit 2), Mock bleibt
`uv run demo`. Echtlauf 29.11. (9 Mails, 0,0385 $, VERIFIED) und Not-Aus-Lauf: `BERICHT-GELDPFAD-2911.md`.
Echtlauf 30.11. `echt-video-3011a` (Sonnet, 9 Mails, 19,6 s, 0,0386 $, VERIFIED 112 Ereignisse, REPLAY
IDENTISCH) und Not-Aus-Lauf `echt-video-3011-stopp` (Exit 3, 0 Veröffentlichungen nach Latch) sind die im
Video gezeigten Läufe (Zahlen in [README.md](README.md), Laufordner nur lokal).
Eine `.env` wird nicht vom CLI geladen. Die Mock-Demo benötigt keine Zugangsdaten der Jury.

Als Entwicklungswerkzeuge wurden Claude Code und Codex eingesetzt; sie sind keine Laufzeitabhängigkeit.
Offline-Prüfungen verwenden Mock, gespeicherte Antworten und Fake-Transporte; die Echtläufe vom 29. und 30.11.
riefen Claude Sonnet über das Guthaben-Werkzeug des Entwicklers auf.

## Beobachten, stoppen, prüfen

`uv run show`, `python -m bueroagent.cli monitor`, `uv run verify … --anker`, `uv run replay …`.
Der Monitor zeigt Ereignisse und offene Freigaben; eine laufende Kostensumme fehlt.
Strg-C/STOP setzen den Latch und stoßen Tool-/Modellabbruch an. Auditfehler verhindern den Kill nicht,
können aber einen vollständigen Nachweis verhindern. Einzelheiten: [SAFETY.md](SAFETY.md).
Startbefehle, Teststand und Belegtrennung: [README.md](README.md). Aufnahme: [VIDEO.md](VIDEO.md).

Inhalt gemäß der empfohlenen Struktur im [Agentware-Briefing](https://agentwarehack.com/brief/),
geprüft am 29.11.2026; kein festes Manifest-Schema wird dort vorgegeben.
