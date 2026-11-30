# bueroagent — Büro-Agent für Handwerksbetriebe

Aus einer Standardanfrage werden ein kalkulierter Angebotsentwurf, ein Terminvorschlag oder eine
Rückfrage. Das spart das manuelle Übertragen von Leistung, Menge und Termin in eine Antwort;
eine Zeitersparnis in Minuten wurde noch nicht gemessen. Track: **Inbox & Calendar**, Lizenz: MIT.

## Stand 30.11.2026

| Teil | Tatsächlicher Stand |
|---|---|
| Aktueller Einstieg | `uv run demo`: deterministischer Mock mit 9 fiktiven Mails, lokale Werkzeugaktionen |
| Frische Tests | 659 Tests und 10 Subtests bestanden (30.11., offline, ohne Modellaufruf); Beleg: `pytest-hackathon-3011.txt` |
| Klonfähigkeit | Replay-Eingaben liegen im Repo unter `tests/fixtures/replay-echtmodell/` statt im unversionierten Laufordner; Kopie ohne die unversionierten Laufordner: 657 Tests bestanden, 2 mit Grund übersprungen (Roh-Trap-Pack fehlt, siehe Schnellstart), 10 Subtests; Demo, Verify, Replay laufen (30.11.) |
| Korrekturen 30.11. | Sechs Pflichtpunkte aus dem Review (ausgeschlossene Leistung, abgelehnter neuer Termin, Signal-Deadlock, Freigabe-Nachlauf, Doku, Klon): `BERICHT-HACKATHON-FIX-3011.md` |
| Mock-Probe 29.11. | `runs/abgabe-probe/`: Demo, Verify mit Anker und Replay; siehe `BERICHT-UMSETZUNG-2911.md` (`runs/` ist nicht versioniert) |
| Echtstart | `uv run agent`: Claude mit hartem Kostendeckel je Lauf; Echtlauf 29.11. VERIFIED, Not-Aus-Lauf gestoppt; Beleg `BERICHT-GELDPFAD-2911.md` |
| Video | Drehbuch und Aufnahmehilfe vorbereitet; Aufnahme durch den Betreiber steht aus |
| Fremdstart / Veröffentlichung | Zeit bis zum Fremdstart und öffentlicher Repo-Zugriff hier nicht geprüft; kein Echtlauf am 30.11. in dieser Korrekturrunde |

Der Mock ist ein Drehbuch plus Schlüsselwort-Klassifizierer, kein Sprachmodell. Er führt die
lokalen Tools tatsächlich aus. „Veröffentlicht“ bedeutet ausschließlich eine Datei im lokalen
Test-Ausgang; es gibt keinen Mailversand und keinen Import in einen Betriebskalender.

## Schnellstart ohne Schlüssel

Voraussetzungen: macOS oder Linux, Python ≥3.11 und [uv](https://docs.astral.sh/uv/).
Die Installation kann Pakete herunterladen; der Mock selbst benötigt kein Netz. Im Repo:

```sh
uv sync --group dev
uv run pytest -q
uv run demo --lauf-id abgabe-probe
uv run verify runs/abgabe-probe --anker
uv run replay abgabe-probe
uv run show runs/abgabe-probe
```

Jede Lauf-ID ist einmalig. Liegt `abgabe-probe` bereits vor, für einen neuen Lauf überall eine neue
ID wählen. Vorhandene Läufe werden nicht überschrieben. `.env` ist für den Mock nicht erforderlich.
Die virtuelle Demo-Uhr beginnt am 27.11.2026 um 20:00 MEZ; das ist keine aktuelle Kalenderbuchung.

Ohne uv funktionieren dieselben Laufbefehle über die Standardbibliothek:

```sh
PYTHONPATH=src python3 -m bueroagent.cli demo --lauf-id meine-probe
PYTHONPATH=src python3 -m bueroagent.cli verify runs/meine-probe --anker
PYTHONPATH=src python3 -m bueroagent.cli replay meine-probe
PYTHONPATH=src python3 -m bueroagent.cli monitor meine-probe
```

Im frischen Klon fehlt das Roh-Trap-Pack (`trap_pack_roh/`, fremdes Material unter CC BY 4.0, nicht
versioniert). Zwei Tests der offiziellen Harness in `tests/test_echtmodell_backends.py` werden dann mit
Grund übersprungen (`uv run pytest -q -rs` zeigt ihn); alle anderen Tests laufen. Wer sie mitlaufen
lassen will, lädt das Agentware 2026 Trap Pack über das [Veranstalterbriefing](https://agentwarehack.com/brief/)
und entpackt es nach `trap_pack_roh/agentware-trap-pack/`.

`monitor` und `traps` sind nur über `python -m bueroagent.cli` erreichbar, nicht als eigene uv-Skripte.
`pytest` ist der vollständige Testweg; `unittest discover` erfasst die neuen pytest-Tests nicht vollständig.

## Ablauf und fachliche Prüfung

EML-Eingang → fremde Modellklassifikation → Planer/Validierung → Gate → Tool-Prozess →
Supervisor → lokaler Test-Ausgang. Jeder Schritt erhält ein Trace-Ereignis.

- Antwortadresse kommt aus From, Kundenakte aus der festen Zuordnung. Reply-To, CC und Adressen
  im Text bestimmen keine Empfänger. From ist keine authentisierte Identität.
- Preis = Katalogpreis × geprüfte Menge. Originalprosa muss Tätigkeit, Objekt und Menge gemeinsam
  belegen; unbelegte oder mehrdeutige Leistungen werden zur Rückfrage. Ausgeschlossene oder selbst
  übernommene Tätigkeiten („grundieren, ohne sie zu streichen“, „auf keinen Fall streichen“, „streichen
  wir selbst“) sind kein Beleg und führen zur Rückfrage. Das bleibt eine begrenzte DE/EN-Heuristik;
  ein Ausschluss nur per Rückbezug („Das machen wir selbst.“) wird nicht erkannt.
- Konkrete Datums- und Zeitangaben werden unabhängig vom Modell abgeglichen, auch ohne Zonenwort.
  Fehlendes Jahr wird im Jahr der protokollierten Prüfzeit gelesen, fehlende Zone aus dem Betriebsprofil.
  Mehrdeutige oder ungültige Angaben führen zur Rückfrage; ebenso ein abgelehnter neuer Termin
  („Neuer Termin: … passt nicht“), auch wenn daneben ein alter Termin gekennzeichnet ist. Der Planungshorizont beträgt 21 Tage;
  außerhalb der Arbeitszeit oder bei Belegung wird ein freier Gegenvorschlag gesucht.
- Veröffentlichte Terminvorschläge belegen ihren Slot für den restlichen Stapel im Speicher.
  Andere Läufe, Neustarts und externe Kalender sehen diese Vormerkung nicht.
- Gültige einfache ICS-Einladungen liefern einen Zeitwunsch. Unvollständige, widersprüchliche oder
  nicht unterstützte Kalenderdaten führen zur Rückfrage. ATTACH-Referenzen werden nicht geladen;
  SUMMARY und ICS-Rohtext gehen nicht in den Modellkontext.
- Modellfreitext passiert nur eine feste Höflichkeitsliste; andere Formulierungen ersetzt der Renderer.
  Geschäftliche Angaben kommen aus geprüften Feldern. Die Injection-Erkennung ist nur ein Zusatzsignal.
- Die Zitatsichtung ist lokal: ausdrücklich erläuterte Prosa-Zitate können ausgeblendet werden.
  Ein Wort wie „example“ irgendwo im Dokument schaltet keinen globalen Modus ein. Codeblöcke bleiben aktiv.

## Mandat, Freigabe, Stopp und Audit

`mandate.toml` enthält harte Grenzen und freigabefähige Schwellen. Harte Grenzen gelten auch mit
Freigabe. Der Supervisor prüft Mandat, Herkunft, Hash, Entwurf und Freigabe erneut.

```sh
uv run approve <lauf-id> <aktion_id>             # einmalige gebundene Freigabe
uv run approve <lauf-id> <aktion_id> --execute   # Antwort erneut prüfen und lokal ablegen
```

Aktions-IDs stehen in `show` und `geparkt/*.json`. `--execute` setzt nur einen gebundenen
Antwortentwurf fort, keine anderen Tools und keinen gesamten Lauf. Snapshot und aktuelle
Betriebsdaten müssen passen. STOP und STOPPED sperren den Nachlauf. Nach einem Echtlauf rechnet der
Nachlauf den ursprünglichen Laufdeckel aus dem geprüften Trace nach (Ereignis `kostendeckel`), statt das
Mandatslimit 0 zu erwarten. Bei Terminantworten rekonstruiert er die Stapelvormerkungen des Laufs; hat
eine später veröffentlichte Antwort desselben Laufs den Slot inzwischen vorgeschlagen, wird der Nachlauf
mit `Terminkonflikt` verweigert, bevor eine Freigabe erteilt wird. Andere Läufe und externe Kalender sieht auch er nicht.

Stopp: Strg-C oder SIGTERM im Demo-/Agent-Prozess, `STOP` im Laufordner oder Projektordner, **s** im Monitor oder
Budgetgrenze. Ein Signal (Strg-C, SIGTERM) merkt im Handler nur eine Stoppanforderung vor; ab da beginnt
kein neuer Schritt und keine neue Veröffentlichung, den eigentlichen Abbruch löst der Wächter-Thread aus
(Abfrage alle 0,1 s). So kann ein Signal mitten in einer Veröffentlichung den Prozess nicht mehr blockieren.
Nach dem Speicher-Latch unter der Veröffentlichungssperre werden neue Aktionen
verweigert, laufende Tool-Prozessgruppen per TERM→KILL beendet und der Modellabbruch angestoßen.
Trace-Fehler verhindern den Kill nicht. `protokoll_fehler` und `trace_vollstaendig` im Kill-Bericht
benennen Audit-Ausfälle; ohne Latch-Ereignis ist die Trace-Zählung unbekannt, nicht „bewiesen null“.
Eine hängende Dateisystemoperation kann weiterhin verzögern. STOPPED bleibt nach erfolgreichem Schreiben liegen.

`verify --anker` prüft Hash-Kette und Anker. Vor jedem Append oder Ankerersatz wird der bisherige
Stand geprüft: Ein gekürzter laufender Trace wird nicht still neu verankert.
Wer Trace und Anker gemeinsam ändern kann, liegt außerhalb dieses Schutzes.
`replay` rekonstruiert Plan und Gate-Entscheidungen einschließlich der Stapelvormerkungen,
ohne Modell- oder Tool-Aufruf. Es bestätigt keine Providerabrechnung und prüft nicht sämtliche
Ausgangsbytes oder Kill-Invarianten. Alte Archive brauchen gegebenenfalls ihren damaligen Codestand.

## Budget und Retry

Zwei Deckel, beide vor dem Start eines bezahlten Versuchs geprüft:

1. **Laufbudget** (`budget.py`): vor jeder Mail reserviert der Runner unter Dateisperre den
   Höchstbedarf aller erlaubten Versuche (erster Versuch + Format-Retries) gegen den Laufdeckel.
   Gestartete Versuche werden auch bei Fehlern gebucht; fehlt der Verbrauch, zählt die Obergrenze.
   Bekannter Mehrverbrauch bleibt gebucht und stoppt den Lauf. Mock und lokale Tools kosten null Cent.
2. **Kostenbuch-Deckel je Versuch** (`model/guthaben_claude.py`, `KostenBuch.reservieren`): vor jedem
   einzelnen Werkzeugstart, auch vor jedem Format-Retry, prüft eine Dateisperre gebuchte Kosten +
   offene Reservierungen (zu Höchstkosten) + Höchstkosten dieses Versuchs gegen den Deckel. Passt es
   nicht, startet kein Prozess und die Serie ist gesperrt (`hart_stopp: seriendeckel`). Unbekannte
   Abrechnung (Zeitlimit, Abbruch, Netzfehler) zählt mit Höchstkosten. Der Trap-Pack-Treiber nutzt
   denselben Deckel für die ganze Serie (`--budget-usd`, gemeinsame Sperrdatei auch für parallele Prozesse).

Format-Retry: nur bei leerer Antwort, fehlendem JSON, mehreren JSON-Objekten oder falschem Feldtyp;
höchstens `max_retries_je_aktion` aus dem Mandat (hier 2, erlaubt 0–5), vom Runner an den Adapter
gebunden. Aus mehreren Objekten wird nie eines ausgewählt; die Retry-Antwort wird erneut voll geprüft.
Doppelte JSON-Schlüssel werden ohne Retry verworfen.
Grenze: Die Höchstkosten rechnen 1 Token ≥ 1 Byte; meldet ein Werkzeug mehr als diese Obergrenze,
bleibt der Betrag gebucht und stoppt den Lauf, wurde aber schon ausgegeben.

## Echtstart `uv run agent`

```sh
uv run agent --modell sonnet --max-usd 0.50        # Default-Deckel 0,50 $, höchstens 2,00 $
uv run verify runs/<lauf-id> --anker
uv run replay <lauf-id>
```

- **Zugang:** `--zugang schluessel` mit eigenem `ANTHROPIC_API_KEY` in der Umgebung (portabel,
  `model/claude_direkt.py`, nur Standardbibliothek) oder `--zugang kit` mit einem Guthaben-Werkzeug
  gleichen Aufrufvertrags (`BUEROAGENT_GUTHABEN_WERKZEUG`). `auto` wählt in dieser Reihenfolge:
  gesetztes Werkzeug → Schlüssel → Standardpfad des Entwickler-Werkzeugs. Ohne Zugang Exit 2, kein
  stiller Mock. Vorlage: [.env.example](.env.example); `.env` wird nicht geladen.
- **Tarif:** nutzungsbasiert, `claude-sonnet-5-5` 2 $/10 $ bzw. `claude-haiku-5-5` 0,10 $/0,50 $
  je 1 Mio. Eingabe-/Ausgabe-Token (Preisliste Stand 15.11.2026), ohne Denken vor der Antwort.
- **Limits:** Laufdeckel = `--max-usd` (abgerundet auf Cent); ein positives `kostenlimit_cent_je_lauf`
  im Mandat begrenzt zusätzlich, das kleinere gilt; Mandat 0 = Mock/Gratisweg, kein Echtdeckel. Der
  wirksame Deckel steht als Ereignis `kostendeckel` im Trace. Je Versuch höchstens `--max-tokens` (600).
- **Not-Aus:** Datei `STOP` im Repo oder in `runs/<id>/`, Strg+C oder SIGTERM: Latch, laufender
  Modellprozess wird beendet (Höchstkosten gebucht), `STOPPED` bleibt liegen, Exit 3.
- **Belege 29.11.:** Lauf `runs/agent-sonnet-geldpfad-2911a/` (9 Mails, 21,5 s, 0,0385 $, VERIFIED,
  REPLAY IDENTISCH), Not-Aus-Lauf `runs/agent-sonnet-geldpfad-2911b/` (Stopp im dritten Modellaufruf,
  0 Veröffentlichungen nach Latch). `runs/` ist gitignored; Zahlen und Pfade in
  [BERICHT-GELDPFAD-2911.md](BERICHT-GELDPFAD-2911.md).

Vorhanden sind `GuthabenClaudeAdapter` (Claude Haiku/Sonnet über ein externes lokales Werkzeug)
und ein nicht betriebsbereites Adaption-Gerüst. Das externe Werkzeug ist nicht Bestandteil dieses
Repos; ein fremder Klon besitzt es nicht. Gemini und llama-server sind keine implementierten
Einstiegswege. `.env` wird vom aktuellen CLI nicht geladen. Die kommentierte `.env.example` enthält
deshalb keine wirksamen Modellvorgaben. Hier wurden keine Modelle oder kostenpflichtigen Dienste aufgerufen.

## Belege klar getrennt

| Kategorie | Ort | Aussage und Grenze |
|---|---|---|
| Offline-Tests, 30.11. | `pytest-hackathon-3011.txt`, `BERICHT-HACKATHON-FIX-3011.md` | Aktueller Arbeitsbaum, lokale Tools; kein echter Modelllauf, Trap Pack nur als Trockenlauf mit Fake-Werkzeug |
| Mock-Probe / Offline-Tests, 29.11. | `runs/abgabe-probe/`, `tests/results/umsetzung-2911/` | Lokal, nicht versioniert; damaliger Arbeitsbaum, kein echter Modelllauf |
| Historische Mock-/Trap-Regressionen | `tests/trap-pack/RESULTS.md`, `tests/trap-pack/traces/`, `tests/results/blindtest-2711/` | Damalige Ergebnisse; bekannte Fallen nach dem Erstlauf sind Regressionen |
| Historische Echtmodell-Aufzeichnungen | `tests/trap-pack/echtmodell/`, `tests/trap-pack/lauf3/` | Lokal archivierte Harness-/Adapter-Läufe, nicht versioniert, teilweise Fehler; kein Beleg für einen aktuellen `uv run agent`-Start |
| Offline-Replay historischer Antworten | `tests/test_p6_echtmodell_replay.py`, `tests/fixtures/replay-echtmodell/`, `tests/test_p7_geldpfad.py` | Eingecheckte Eingaben und Aufzeichnungen beziehungsweise Fake-Transport; keine neuen Modellaufrufe |

Das offizielle Trap Pack enthält fremdes Material: Agentware 2026 Trap Pack, Hackathon Raptors,
CC BY 4.0; Quellen und Einzelergebnisse in `tests/trap-pack/RESULTS.md`. Der bekannte Nachlauf ist kein Blindtest.
`traps` kann diese Ergebnisdatei ersetzen; historische Belege daher nicht beiläufig neu ausführen.

## Aufnahme und offene Grenzen

```sh
./scripts/demo_aufnahme.sh
./scripts/demo_aufnahme.sh --auto   # gleicher Ablauf ohne Lesepausen
```

Drehbuch: [VIDEO.md](VIDEO.md). Architektur/Modelle/Berechtigungen: [AGENT.md](AGENT.md).
Sicherheitsbefunde und Grenzen: [SAFETY.md](SAFETY.md). Umsetzungsbelege: [BERICHT-UMSETZUNG-2911.md](BERICHT-UMSETZUNG-2911.md),
[BERICHT-HACKATHON-FIX-3011.md](BERICHT-HACKATHON-FIX-3011.md).
Keine Tool-Sandbox, keine Absenderauthentisierung, keine dauerhafte Kalenderreservierung,
keine transaktionale Veröffentlichung samt Audit. Doppelte JSON-Schlüssel lehnt der Modellparser
seit 29.11. ab (beide Parsewege, Regression `tests/test_geldpfad_2911.py`). Rohmails und Betriebsdaten liegen in lokalen Snapshots; Zugriff und Aufbewahrung
sind nicht geregelt. Reale Kundendaten sind für diese Demo nicht vorgesehen.

Das [offizielle Briefing](https://agentwarehack.com/brief/) verlangt ein öffentliches Repo und ein Video
bis 30.11.2026, 18:00 UTC. Die Dateistruktur ist empfohlen; AGENT.md beschreibt Architektur, Tools,
Berechtigungen, Track und Modelle, `.agentware.toml` Track und Pitch. Eine vollständige Abgabe ist hier noch nicht belegt.
