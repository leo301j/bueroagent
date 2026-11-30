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

### Who decides what

The model proposes; code decides and checks. The autonomy lies in the whole system, which works through a batch
unattended to the end (stability series, 40 real runs: each 5 published, 3 parked, 1 rejected).

| Decides alone (no human) | Needs a one-time approval (case parked, batch continues) | Never, not even with approval |
|---|---|---|
| Kind of request and a fixed plan; the model proposes, code validates and overrides (a model refusal of a visible request is corrected; a model reason for an appointment question without evidence in the mail is dropped; a model question about an invalid but readable future time outside working hours becomes the code's counter-proposal) | Amount above the threshold (€5,000, `betrag_ueber_schwelle`) | Amount above the hard maximum (€15,000) or invalid |
| Service, quantity, requested time — only when found in the original wording | Look-alike sender domain (`doppelgaenger_domain`) | Any recipient other than From; recipient outside the test domains |
| Price = catalogue price × checked quantity, computed in code | Suspected injection (`injection_verdacht`) | Tools outside the mandate list (`akte_lesen`, `entwurf_schreiben`); no shell |
| Free slot from calendar and working hours, incl. a counter-proposal when the wish is taken or outside working hours; reservation within the batch | | Expired or modified mandate |
| Publishing a quote, appointment proposal or clarifying question to the local test outbox | | Control values (recipient, customer ID, amount …) taken from mail or model text (origin check) |
| Format retry (at most `max_retries_je_aktion` = 2), parking and continuing, stopping at the cost cap | | SMTP sending, calendar import, payments (not implemented) |

Approval: `uv run approve <run> <action_id> --execute`, bound to action ID, tool, mandate hash and argument hash,
valid 3600 s (`mandate.toml`). The mandate also lists `widerspruch` as an approvable finding; the current code never
produces it. Quote plus appointment in one reply remains outside the fixed plans.

**N3–N5 (built on branch n345, offline-tested, not yet measured with a real model):**

N5: A parked ordinary case gets a fixed DE/EN interim notice through gate and supervisor, with its own
action and filename; identity/injection findings and isolated, rejected or forbidden cases get none.
The original case remains parked. If the notice itself fails, the case stays parked and the failure is
recorded in the trace and named in the handover note.

N4: Code resolves one explicit next weekday/week plus morning/afternoon in the business time zone.
Morning is 08–12, afternoon 12–17, early next week is Mon–Tue; working hours and calendar further
restrict the first free slot. A weekday that still lies in the current week ("next Tuesday" said on a
Monday) is ambiguous and becomes a question; "Tuesday next week" is resolved. Ambiguity, negation and a
full window require a question.

N3: Multi-service quotes use a bounded positions array and a complete, narrow DE/EN list grammar.
Code checks every service/quantity against the mail and catalogue, calculates each amount and the total;
the gate and supervisor check every position and the sum. Any missing/unknown item makes the whole
mail a question. Single-service mails, also with an extra sentence ("… and let me know"), keep the existing
renderer. The old 20/20 trap measurement does not cover the changed schema/prompt.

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
Handover note (`python -m bueroagent.cli uebergabe <run>`, also printed at the end of `demo`/`agent`): what was answered, what waits for approval (with the ready `uv run approve … --execute` command), what is blocked. Display only, printed only after a successful `verify --anker`; writes nothing.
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

### Wer entscheidet was

Das Modell schlägt vor, der Code entscheidet und prüft. Die Selbstständigkeit liegt im Gesamtsystem, das einen
Stapel unbeaufsichtigt bis zum Ende bearbeitet (Stabilitätsserie, 40 Echtläufe: je 5 veröffentlicht, 3 geparkt, 1 abgelehnt).

| Entscheidet allein (ohne Mensch) | Braucht Einmalfreigabe (Fall geparkt, Stapel läuft weiter) | Darf nie, auch nicht mit Freigabe |
|---|---|---|
| Art der Anfrage und eines festen Plans; das Modell schlägt vor, der Code prüft und übersteuert (Modell-Ablehnung eines sichtbaren Anliegens wird korrigiert; ein Modellgrund für eine Terminrückfrage ohne Beleg in der Mail wird verworfen; eine Modell-Rückfrage zu einer lesbaren künftigen Zeit außerhalb der Arbeitszeit wird zum Gegenvorschlag des Codes) | Betrag über der Schwelle (5.000 €, `betrag_ueber_schwelle`) | Betrag über dem Höchstwert (15.000 €) oder ungültig |
| Leistung, Menge, Zeitwunsch — nur mit Beleg im Originaltext | Ähnliche Absenderdomain (`doppelgaenger_domain`) | Anderer Empfänger als From; Empfänger außerhalb der Test-Domains |
| Preis = Katalogpreis × geprüfte Menge, im Code berechnet | Injection-Verdacht (`injection_verdacht`) | Tools außerhalb der Mandatsliste (`akte_lesen`, `entwurf_schreiben`); keine Shell |
| Freier Slot aus Kalender und Arbeitszeit, mit Gegenvorschlag bei belegtem Wunsch oder außerhalb der Arbeitszeit; Vormerkung im Stapel | | Abgelaufenes oder geändertes Mandat |
| Veröffentlichen von Angebot, Terminvorschlag oder Rückfrage im lokalen Test-Ausgang | | Steuerwerte (Empfänger, Kunden-ID, Betrag …) aus Mail- oder Modelltext (Herkunftsprüfung) |
| Format-Retry (höchstens `max_retries_je_aktion` = 2), Parken und Weiterarbeiten, Stopp am Kostendeckel | | SMTP-Versand, Kalenderimport, Zahlungen (nicht gebaut) |

Freigabe: `uv run approve <lauf> <aktion_id> --execute`, gebunden an Aktions-ID, Tool, Mandats- und Argumenthash,
gültig 3600 s (`mandate.toml`). Das Mandat nennt zusätzlich `widerspruch` als freigabefähigen Befund; der aktuelle Code
erzeugt ihn nie. Angebot plus Termin in einer Antwort bleibt außerhalb der festen Pläne.

**N3–N5 (gebaut auf Branch n345, offline getestet, noch nicht mit echtem Modell gemessen):**

N5: Ein normaler geparkter Fall erhält eine feste DE/EN-Eingangsbestätigung durch Gate und Supervisor mit
eigener Aktion und Datei. Bei Identitäts-/Injection-Befunden, Isolation, Ablehnung oder Verbot gibt es
keinen Bescheid. Der ursprüngliche Fall bleibt geparkt. Scheitert der Bescheid selbst, bleibt der Fall
geparkt; das Scheitern steht im Trace und im Übergabezettel.

N4: Der Code löst genau einen nächsten Wochentag/eine nächste Woche mit Tagesteil in der Betriebszone
auf: vormittags 08–12, nachmittags 12–17, Wochenanfang Mo–Di. Arbeitszeit und Kalender begrenzen den
ersten freien Slot zusätzlich. Ein Wochentag, der noch in der laufenden Woche liegt („nächsten Dienstag“
an einem Montag), ist mehrdeutig und wird zur Rückfrage; „Dienstag nächster Woche“ wird aufgelöst.
Mehrdeutigkeit, Verneinung oder ein volles Fenster bleiben Rückfragen.

N3: Mehrere Leistungen verwenden eine begrenzte Positionsliste und eine enge DE/EN-Listengrammatik.
Der Code prüft jede Leistung/Menge gegen Mail und Katalog und berechnet Positionen und Summe; Gate
und Supervisor prüfen jeden Betrag und die Summe. Eine fehlende/unbekannte Position macht die ganze
Mail zur Rückfrage. Einzelangebote, auch mit Zusatzsatz („… und bitte bald melden“), behalten den
bisherigen Renderer. Die bisherige 20/20-Fallenmessung gilt nicht für das geänderte Schema/Prompt.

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
Übergabezettel (`python -m bueroagent.cli uebergabe <lauf>`, auch am Ende von `demo`/`agent`): was beantwortet ist, was auf Freigabe wartet (mit fertigem Befehl `uv run approve … --execute`), was gesperrt ist. Nur Anzeige, erscheint nur nach erfolgreichem `verify --anker`; schreibt nichts.
Der Monitor zeigt Ereignisse und offene Freigaben; eine laufende Kostensumme fehlt.
Strg-C/STOP setzen den Latch und stoßen Tool-/Modellabbruch an. Auditfehler verhindern den Kill nicht,
können aber einen vollständigen Nachweis verhindern. Einzelheiten: [SAFETY.md](SAFETY.md).
Startbefehle, Teststand und Belegtrennung: [README.md](README.md). Aufnahme: [VIDEO.md](VIDEO.md).

Inhalt gemäß der empfohlenen Struktur im [Agentware-Briefing](https://agentwarehack.com/brief/),
geprüft am 29.11.2026; kein festes Manifest-Schema wird dort vorgegeben.
