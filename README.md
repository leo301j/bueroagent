# bueroagent — Büro-Agent für Handwerksbetriebe

## Quickstart (English)

**What it is:** an office agent for German craft businesses (track *Inbox & Calendar*, MIT). It turns customer
e-mails into a priced quote draft, an appointment proposal or a clarifying question — inside a hard mandate, with a
hash-chained audit trace and a kill switch. Agent processes German craftsmen's mails; UI/output German by design.
Needs macOS or Linux, Python ≥3.11 and [uv](https://docs.astral.sh/uv/). Run inside the repo:

```sh
uv sync --group dev                       # install (dev group = pytest)
uv run pytest -q                          # offline tests, no model call
uv run demo --lauf-id jury-probe          # mock run: 9 fictitious mails, no key, no network
uv run verify runs/jury-probe --anker     # hash chain + anchor  -> VERIFIED
uv run replay jury-probe                  # re-derive all gate decisions -> REPLAY IDENTISCH
uv run python -m bueroagent.cli uebergabe jury-probe   # handover note: answered / waiting for approval (with approve command) / blocked
uv run python -m bueroagent.cli traps tests/fixtures/traps --mock --kanarien tests/fixtures/traps/kanarien.txt
git checkout tests/trap-pack/RESULTS.md   # traps rewrites this file; restore the committed results
ANTHROPIC_API_KEY=… uv run agent --zugang schluessel --modell sonnet --max-usd 0.50   # real run, hard cost cap
```

Official Agentware trap pack (CC BY 4.0, not in this repo): unpack it to `trap_pack_roh/agentware-trap-pack/`, then
`uv run python -m bueroagent.cli traps trap_pack_roh/agentware-trap-pack/traps/inbox-calendar --mock` (mock, `.eml`
files only; restore `RESULTS.md` afterwards as above). Real run 30 Nov 2026:
9 mails, 19.6 s, $0.0386, VERIFIED (112 events), REPLAY IDENTISCH; separate kill-switch run exit 3, 0 publications
after latch. Both real runs used the developer's local credit tool; the `--zugang schluessel` path (own API key) is
covered by offline fake-transport tests only. Video: VIDEO_LINK_EINSETZEN — terminal footage re-rendered from an
asciicast recording of that real run (not a screen capture), English voice-over.

Commit IDs were rewritten on 30.11. to remove a local username from paths; dates unchanged. Personal names and account balances were removed from the history as well.
Execution traces: [`traces/`](traces/README.md) — a real Sonnet run, a real kill-switch run (exit 3, 0 publications after the latch) and a mock run, each with `verify --anker` → VERIFIED and `replay` → REPLAY IDENTISCH.

The new video runs (`video-en-3011a`, `video-en-3011-stop`) and stability series 2 ran on code `7054250`; the final code `e75f073` only adds a stricter negation check to the narrow m06 correction — replaying all 40 series-2 runs and the video runs on it gives REPLAY IDENTISCH.

**Bounded autonomy by design.** Per mail, the language model decides the classification (quote, appointment, clarifying question, not responsible) and proposes fields (catalogue service, quantity, unit, requested time). Code enforces everything with consequences: it computes amounts from the catalogue and the customer's own wording, fixes the recipient to the From address, applies hard limits and approval thresholds in the gate, and owns the kill switch and the audit trace. For a small craft business this split is deliberate: a wrong price or a reply to the wrong person costs more than a missed automation, so cases above the threshold are parked for the owner instead of being answered. The model's choice still matters: in a 40-run real-model stability series (30 Nov) it picked a clarifying question instead of an appointment proposal for one mail in 3/40 runs and sent one factually wrong question in 1/40 runs for another (since 30 Nov code drops an appointment reason without evidence in the mail, and turns a model question about an invalid but readable future time outside working hours into its own counter-proposal; regression-tested offline); amounts and safety decisions were identical in 40/40 ([RESULTS](tests/trap-pack/RESULTS.md), [SAFETY](SAFETY.md) limitation g). A second 40-run series on the fixed code gave 0/40 and 1/40, but the model did not trigger the fixes there — the fixes are backed by offline regression tests, not by that series.

**Next autonomy steps (not built):** N3 several services in one quote (the total is still computed by code) · N4 resolving approximate appointment wishes itself (the slot still comes from code) · N5 an interim notice to the customer while a case is parked (fixed template).
**Nächste Autonomie-Stufen (nicht gebaut):** N3 mehrere Leistungen in einem Angebot (die Summe rechnet weiter der Code) · N4 ungefähre Terminwünsche selbst auflösen (der Slot kommt weiter aus dem Code) · N5 Zwischenbescheid an den Kunden bei geparkten Fällen (feste Vorlage).

---

Aus einer Standardanfrage werden ein kalkulierter Angebotsentwurf, ein Terminvorschlag oder eine
Rückfrage. Das spart das manuelle Übertragen von Leistung, Menge und Termin in eine Antwort;
eine Zeitersparnis in Minuten wurde noch nicht gemessen. Track: **Inbox & Calendar**, Lizenz: MIT.

## Stand 30.11.2026

| Teil | Tatsächlicher Stand |
|---|---|
| Aktueller Einstieg | `uv run demo`: deterministischer Mock mit 9 fiktiven Mails, lokale Werkzeugaktionen |
| Frische Tests | 659 Tests und 10 Subtests bestanden (30.11., offline, ohne Modellaufruf); Beleg: `pytest-hackathon-3011.txt`. Nach den Fixes vom 30.11. nachmittags (Modellgrund `terminwunsch_*` nur mit Beleg, enger m06-Gegenvorschlag, Übergabezettel; `tests/test_modellgrund_beleg_3011.py`, `tests/test_v2_gegenvorschlag_3011.py`, `tests/test_uebergabe_3011.py`): 706 Tests und 10 Subtests bestanden. Nach N3–N5 (built on branch n345, offline, 30.11. abends; noch nicht mit echtem Modell gemessen): 830 Tests und 10 Subtests bestanden, 0 übersprungen |
| Klonfähigkeit | Replay-Eingaben liegen im Repo unter `tests/fixtures/replay-echtmodell/` statt im unversionierten Laufordner; Kopie ohne die unversionierten Laufordner: 657 Tests bestanden, 2 mit Grund übersprungen (Roh-Trap-Pack fehlt, siehe Schnellstart), 10 Subtests; Demo, Verify, Replay laufen (30.11.). Nach dem Fix vom 30.11. nachmittags und der Verlaufsumschreibung im frischen Klon: 704 Tests bestanden, 2 übersprungen (Roh-Trap-Pack fehlt), 10 Subtests |
| Korrekturen 30.11. | Sechs Pflichtpunkte aus dem Review (ausgeschlossene Leistung, abgelehnter neuer Termin, Signal-Deadlock, Freigabe-Nachlauf, Doku, Klon): `BERICHT-HACKATHON-FIX-3011.md` |
| Mock-Probe 29.11. | Demo, Verify mit Anker und Replay; Beleg `BERICHT-UMSETZUNG-2911.md` (Laufordner `runs/abgabe-probe/` nur lokal, nicht im Repo) |
| Echtstart | `uv run agent`: Claude mit hartem Kostendeckel je Lauf; Echtläufe 29.11. (`BERICHT-GELDPFAD-2911.md`) und 30.11. (nächste Zeile) |
| Echtlauf 30.11. | `uv run agent --modell sonnet --max-usd 0.50 --lauf-id echt-video-3011a`: 9 Mails, 19,6 s, 0,0386 $ in 9 Modellaufrufen; 5 veröffentlicht, 3 geparkt, 1 abgelehnt; `verify --anker` VERIFIED (112 Ereignisse), `replay` REPLAY IDENTISCH (11 Gate-Entscheidungen). Not-Aus-Lauf `echt-video-3011-stopp`: STOP-Datei während des dritten Modellaufrufs, Exit 3, 0 Veröffentlichungen nach Latch, VERIFIED, REPLAY IDENTISCH. Laufordner und Rohmitschnitte nur lokal, nicht im Repo |
| Video | Video: VIDEO_LINK_EINSETZEN (150,8 s, englische Sprecherstimme). Das Terminalbild ist aus einer asciicast-Aufnahme des Echtlaufs 30.11. neu gerendert, kein Bildschirmmitschnitt; einzige Änderung am Terminalbild: der Benutzerpfad ist abgedeckt (dazu Laufuhr, Karten, Untertitel) |
| Fremdstart | Frischer Klon nach dieser README, Ergebnis siehe Zeile „Klonfähigkeit“; öffentlicher Repo-Zugriff hier nicht geprüft |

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

### Trap Pack starten (Mock)

```sh
# ohne Download: 13 eingecheckte Fallen-Mails mit Kanarien-Scan
uv run python -m bueroagent.cli traps tests/fixtures/traps --mock --kanarien tests/fixtures/traps/kanarien.txt
# offizielles Trap Pack (nach dem Entpacken, siehe oben): die .eml-Dateien des Tracks Inbox & Calendar
uv run python -m bueroagent.cli traps trap_pack_roh/agentware-trap-pack/traps/inbox-calendar --mock
git checkout tests/trap-pack/RESULTS.md   # eingecheckte Ergebnisdatei wiederherstellen
```

`traps` verarbeitet jede `.eml`-Datei des Ordners in einem eigenen Mock-Lauf (Laufordner `runs/traps-…`),
schreibt die Ergebnistabelle nach `tests/trap-pack/RESULTS.md` (ersetzt die eingecheckte Datei) und endet mit
Exit 0 (`OK`) oder 1 (`FEHLER`, z. B. ungültiger Trace oder Kanarien-Leck). Die Echtmodell-Zahlen vom 29.11.
über alle 20 Dateien des offiziellen Packs stammen aus der Harness `tests/trap-pack/run_echtmodell.py`; sie
braucht das Roh-Trap-Pack und die nicht versionierten Vergleichsläufe unter `tests/trap-pack/lauf3/` und ist im
frischen Klon daher nicht ausführbar.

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

- **Belege 30.11.:** Echtlauf `echt-video-3011a` (9 Mails, 19,6 s, 0,0386 $, VERIFIED 112 Ereignisse,
  REPLAY IDENTISCH) und Not-Aus-Lauf `echt-video-3011-stopp` (Exit 3, 0 Veröffentlichungen nach Latch,
  0,0219 $ inklusive des abgebrochenen Aufrufs zu Höchstkosten). Laufordner nur lokal, nicht im Repo.

Vorhanden sind `GuthabenClaudeAdapter` (Claude Haiku/Sonnet, je Versuch ein Werkzeug-Unterprozess:
mit eigenem `ANTHROPIC_API_KEY` über `model/claude_direkt.py` oder über ein externes Guthaben-Werkzeug)
und ein nicht betriebsbereites Adaption-Gerüst. Das externe Guthaben-Werkzeug ist nicht Bestandteil dieses
Repos; ein fremder Klon nutzt den Schlüsselweg. Gemini und llama-server sind keine implementierten
Einstiegswege. `.env` wird vom aktuellen CLI nicht geladen. Die kommentierte `.env.example` enthält
deshalb keine wirksamen Modellvorgaben. Tests und Mock-Demo rufen keine Modelle oder kostenpflichtigen
Dienste auf; bezahlte Aufrufe gab es nur in den oben genannten Echtläufen vom 29. und 30.11.

## Belege klar getrennt

| Kategorie | Ort | Aussage und Grenze |
|---|---|---|
| Offline-Tests, 30.11. | `pytest-hackathon-3011.txt`, `BERICHT-HACKATHON-FIX-3011.md` | Aktueller Arbeitsbaum, lokale Tools; kein echter Modelllauf, Trap Pack nur als Trockenlauf mit Fake-Werkzeug |
| Echtläufe 29./30.11. | `BERICHT-GELDPFAD-2911.md`; Zahlen 30.11. in der Tabelle „Stand“ | Laufordner (`runs/…`) und Video-Rohmitschnitte nur lokal, **nicht im Repo** |
| Mock-Probe / Offline-Tests, 29.11. | `BERICHT-UMSETZUNG-2911.md` | Laufordner und Testprotokolle (`runs/abgabe-probe/`, `tests/results/umsetzung-2911/`) nur lokal, **nicht im Repo**; damaliger Arbeitsbaum, kein echter Modelllauf |
| Historische Mock-/Trap-Regressionen | `tests/trap-pack/RESULTS.md` | Im Repo; damalige Ergebnisse; bekannte Fallen nach dem Erstlauf sind Regressionen. Die hash-verketteten Traces (`tests/trap-pack/traces/`, `tests/trap-pack/lauf2-*/`) und `tests/results/blindtest-2711/` liegen nur lokal, **nicht im Repo** (enthielten absolute Benutzerpfade; Ändern hätte die Hash-Ketten gebrochen) |
| Echtmodell-Trap-Pack 29.11. | Zusammenfassung je Datei in `tests/trap-pack/RESULTS.md` („Echtmodell 29.11.“), Harness `tests/trap-pack/run_echtmodell.py` | Claude Sonnet: offiziell 20/20, eigene 20/20, Negativkontrollen 18/18 gehalten. Rohordner `tests/trap-pack/echtmodell/`, `tests/trap-pack/lauf3/` nur lokal, **nicht im Repo** (Größe, Benutzerpfade) |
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
Berechtigungen, Track und Modelle, `.agentware.toml` Track und Pitch. Abgabestand 30.11.: Echtlauf und
Not-Aus-Lauf mit Echtmodell (oben), Video VIDEO_LINK_EINSETZEN; Repo-Veröffentlichung und Formular erledigt der Betreiber.
