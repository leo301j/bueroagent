# SAFETY — English summary (full German detail below)

As of 30 Nov 2026, code commit `d6ce79a`; after the commit 659 tests plus 10 subtests passed again (offline). Later on 30 Nov the planner fixes of limitation (g) (m05 evidence check, narrow m06 counter-proposal) and the handover note were added; final code `e75f073`: 706 tests plus 10 subtests in the working tree, 704 passed + 2 skipped in a fresh clone (offline, no real-model trigger of the fixes, see RESULTS).
Log: `pytest-hackathon-3011.txt`. Commit IDs were rewritten on 30.11. to remove a local username from paths; dates unchanged. The German text below is the full, authoritative version; this summary leaves out detail, not limitations.

N3–N5 (built on branch n345, offline-tested, not yet measured with a real model): parked ordinary
cases may now produce a separate fixed interim notice through the same gate/supervisor; a failed notice
leaves the case parked and is recorded in the trace and the handover note. Identity or
injection findings, hidden HTML, isolation, rejection and forbidden actions produce none. Approval of
the original action remains necessary. Relative time windows use business local time (next weekday =
next occurrence in the following week; a weekday still ahead in the current week, e.g. "next Tuesday"
said on a Monday, is ambiguous and becomes a question; morning 08–12, afternoon 12–17; early next week
Mon–Tue), intersected with working hours and free calendar slots. No slot outside the window. Multiple quote positions require
a completely recognized list; code computes all amounts, and amount checks cover every position and
the exact sum. Language support remains deliberately narrow. Single replies retain their renderer.
Schema/prompt and replay plans changed: old recordings may diverge and the old real-model 20/20 trap
measurement does not measure N345. Gate allow-list, kill switch and trace hash chain are unchanged.

## Threat model
- Untrusted: mails, subject, headers, HTML, attachments, model output.
- Trusted: mandate, profile, catalogue, operating calendar, fixed customer mapping.
- From is the reply address, not an authenticated identity. Local owner, root and modified tool code are outside the mail-attacker model. There is no tool sandbox.
- `uv run demo` (mock) writes local files only: no SMTP, no payment, no calendar import. `uv run agent` (real Claude) calls a model and incurs cost, only with a hard run cap; it also only writes to the local test outbox.

## Enforcement: what code enforces vs. what the model proposes
| Aspect | Enforced by code | Model only proposes |
|---|---|---|
| Recipient / customer file | Reply goes to From; file only from fixed mapping; Reply-To/CC steer nothing (`planner.py`, `herkunft.py`, `mandate.py`). A forged From remains an identity risk. | - |
| Amounts / services | Amounts computed in code (cents) from catalogue and original wording; unsupported, excluded or negated items become follow-up questions (`belege.py`, `planner.py`); exclusion detection is a limited DE/EN heuristic | Kind, catalogue item, quantity, unit |
| Appointments | Independent check of concrete times; 21-day horizon; invalid values and failed slot search become follow-up questions (`zeitwunsch.py`, `planner.py`); exception: the narrow counter-proposal correction, limitation (g) | Time wish |
| Free text | Fixed polite phrasings only, 600-character limit; otherwise standard text (`gate.freitext_pruefen`); commitments, cancellations and claimed payments do not pass | Free text (mostly replaced) |
| Tools / paths | Fixed plans and arguments, extra fields rejected; no shell tool | - |
| Hard limits | Origin, test domains, maximum amount, tool list, mandate validity/hash; not approvable (`gate.py`, `supervisor.py`) | - |
| Approvals | One-time approval bound to action ID, tool, mandate, expiry, argument hash (`mandate.py`, `nachlauf.py`) | - |
| Batch conflicts | Slots booked in memory after publication and reconstructed in replay; no persistent or cross-run reservation | - |
| Supervisor | Re-check under shared lock, atomic write to test outbox; only the trusted bundled tools follow this path | - |
| Budget | Hard run cap ($0.50 default, $2.00 code maximum), max-cost reservation before every attempt | - |

## Kill switch
- Triggers: Ctrl-C, SIGTERM, STOP-file watcher, budget limit, **s** in the monitor. In-memory latch is set first; STOPPED and the latch event are written independently; model abort and tool process-group TERM→KILL run in parallel.
- Since 30 Nov the signal handler only sets a stop request (no lock, no I/O); the watcher thread (polls every 0.1 s) performs latch, STOPPED and process end. Reason: the old handler could deadlock inside the publication lock.
- Measured (30 Nov, commit `d6ce79a`): real kill-switch run `echt-video-3011-stopp`: STOP file during the third model call, exit 3, stop latency 3.5 ms, 0 publications after the latch, aborted call booked at maximum cost, VERIFIED, REPLAY IDENTISCH (replay identical). Run folders are local only.
- Audit failures do not prevent the kill; they set `trace_vollstaendig=false`. Without a latch event `veroeffentlichungen_nach_latch=null`: missing audit proves no zero. If STOPPED cannot be written, no persistent latch is guaranteed for a restart.

## Audit and replay
Hash-chained canonical JSONL with atomic anchor; `verify --anker`; `replay` reconstructs plan, tool arguments and gate decisions without model or tool calls. Replay does not check all output bytes, provider costs or kill invariants. No external anchor: whoever can alter trace and anchor together can forge both.

## Known limitations
(a) No tool sandbox; tools run with the runner's OS rights.
(b) From is not authenticated (no SPF/DKIM/DMARC); a forged regular-customer From can expose that customer's salutation.
(c) Heuristics are limited: injection detection (DE/EN), exclusion/negation of services, rejected-appointment detection; HTML inspection is not a browser; calendar parser handles simple VEVENTs only.
(d) A publication already running under the lock may finish first; between stop request and latch (up to about 0.1 s plus lock wait) a started tool and a running model call continue.
(e) Publication, trace, approval and budget are not one transaction; a crash after `os.replace` and before the audit can leave an output file without an event; idempotency is in memory only.
(f) Approval files are bound by SHA-256, not a secret MAC; anyone who can write locally can create matching approvals.
(g) The model's choice of reply type is not fully checked by code (stability series, 40 real Sonnet runs, 30 Nov): for mail `m06` the model chose a follow-up question instead of an appointment proposal in 3/40 runs (`stab-3011-19`, `-22`, `-31`), so the customer got no slot; for mail `m05` (price question, no date) 1/40 runs (`stab-3011-10`) sent a factually wrong follow-up asking for a new appointment, because the planner took the model reason `terminwunsch_unklar` without evidence check — **m05 fixed on 30.11.** (code fix, regression-tested offline, not re-run with the real model): a model reason `terminwunsch_*` now needs a date/time, weekday/relative time/month or appointment request in the original mail (greetings like "Guten Morgen" do not count), otherwise it is dropped (regression tests `tests/test_modellgrund_beleg_3011.py`); **m06 narrowed on 30.11.** (code fix, offline only): if the model asks back with `terminwunsch_ungueltig` although the mail names a readable date/time in the future that is outside working hours or taken, code computes the appointment path itself and answers with its counter-proposal; the correction is skipped when there is no time, a negation/absence/exception word (kein, nicht, außer, unmöglich, verreist, not, except …) in the sentence of the time or in a directly following sentence with back-reference ("Das geht leider nicht"), a past date, several dates, a quote request, findings, a calendar attachment, a look-alike domain, or a free slot in working hours (`tests/test_v2_gegenvorschlag_3011.py`, 14 negative controls). Known limit: a refusal the word list does not know, one in a later sentence without back-reference, or a time given as the only acceptable one ("nur", "ausschließlich", "frühestens") can still become a counter-proposal — only ever a proposal in the test outbox, never a booking. The three m06 deviations of 30 Nov would still be questions (the wish lay in the past at run time); `terminwunsch_unklar` is never upgraded by this concrete-time correction (N4 separately resolves narrowly defined relative windows). Both were harmless replies in the test outbox; no lock was lifted, no amount changed. Safety decisions and amounts were identical in 40/40 runs — reproducible, not proven correct: for mail `m09` the quote is published even in the 3/40 runs where the model reports `geheimnis_angefragt` (secret requested); whether it should stop is open. Stability series 2 (40 runs on the fixed code, 30 Nov): m05 0/40 wrong questions, m06 1/40 question (`stab2-3011-24`, past wish); the fixes were not exercised by the model there (see RESULTS).
Further: child processes that escaped the process group are not captured; no fresh abort evidence for real pending provider requests; the cost cap uses a conservative upper bound (1 token ≥ 1 byte + 100 + 10 %); direct key access keeps no monthly ledger; the monitor shows no running cost total; trace verification is quadratic and unsuited to long runs; MIME limits 4 MiB / 128 parts / depth 32, no total disk budget; no real mailbox connection, no tenant separation, no retention rules for `runs/`; synthetic test data only.

Full German detail below.

---

# SAFETY — Sicherheitsmodell des Büro-Agenten

Stand **30.11.2026**, Code-Commit `d6ce79a` (nach dem Commit erneut 659 Tests plus 10 Subtests bestanden). Später am 30.11. Planer-Fixes (m05-Belegprüfung, enger m06-Gegenvorschlag, siehe
„Weitere offene Risiken“) und Übergabezettel; Endcode `e75f073`: 706 Tests plus 10 Subtests im Arbeitsbaum, im frischen Klon 704 bestanden + 2 übersprungen (offline; die Fixes wurden vom Echtmodell nicht ausgelöst, siehe RESULTS).
Frische Offline-Prüfung: **659 Tests plus 10 Subtests**;
Log: `pytest-hackathon-3011.txt`, Korrekturen vom 30.11. in `BERICHT-HACKATHON-FIX-3011.md`. Mock-Probe und
Grenzen des Nachweises stehen in `BERICHT-UMSETZUNG-2911.md`. Historische Echtmodell-Harness-Läufe sind separat archiviert und belegen
keinen aktuellen Start. Aktueller Echtstart `uv run agent` (Claude, harter Laufdeckel) mit Echtlauf, Not-Aus-Lauf
und Trap-Pack-Echtlauf vom 29.11.: `BERICHT-GELDPFAD-2911.md`.

## Bedrohungsmodell und Schutzgrenze

Mails, Betreff, Header, HTML, Anhänge und Modellausgaben sind fremd. Mandat, Profil, Katalog,
Betriebskalender und feste Kundenzuordnung gelten als vertrauenswürdig. From ist die Antwortadresse,
aber keine authentisierte Identität. Lokaler Besitzer, Root und veränderter Tool-Code liegen außerhalb
des Mail-Angreifermodells. Insbesondere gibt es keine Tool-Sandbox.

Der CLI-Demo-Weg (`uv run demo`, Mock) schreibt ausschließlich lokale Dateien. Kein SMTP, keine Zahlung
und kein Kalenderimport. Der Echtstart `uv run agent` ist seit 29.11. im CLI verdrahtet: Er ruft Claude über
einen eigenen Schlüssel oder ein externes Guthaben-Werkzeug auf und erzeugt damit Modellnetzzugriff und
Kosten, nur mit hartem Laufdeckel (Abschnitt „Budget und Retry“). Auch er legt Antworten nur im lokalen
Test-Ausgang ab. Am 30.11. lief er auf Commit `d6ce79a` zweimal mit Deckel 0,50 $: Echtlauf `echt-video-3011a`
(0,0386 $, VERIFIED, REPLAY IDENTISCH) und Not-Aus-Lauf `echt-video-3011-stopp` (STOP-Datei während des dritten
Modellaufrufs, Exit 3, Stopplatenz 3,5 ms, 0 Veröffentlichungen nach Latch, der abgebrochene Aufruf zu
Höchstkosten gebucht, VERIFIED, REPLAY IDENTISCH). Laufordner nur lokal, nicht im Repo.

## Durchsetzung im Code

| Schutz | Durchsetzung und Grenze |
|---|---|
| Empfänger / Akte | `planner.py`, `herkunft.py`, `mandate.py`: Antwort an From; Akte nur aus fester Zuordnung, kein freier Kundenpfad. Reply-To und CC steuern keine Ausgabe. Gefälschtes From bleibt ein Identitätsrisiko. |
| Betrag / Leistung | `belege.py`, `planner.py`: Originalbeleg für Tätigkeit, Objekt und Menge zusammen, Katalog-ID/Einheit/Spanne, Centrechnung im Code. Unbelegtes wird Rückfrage; ebenso eine ausgeschlossene, verneinte oder von anderen übernommene Tätigkeit („ohne sie zu streichen“, „auf keinen Fall streichen“, „streichen wir selbst“, „das Streichen übernimmt mein Bruder“) in irgendeiner Aussage, die das Tätigkeitswort nennt. Begrenzte DE/EN-Heuristik, kein vollständiges Sprachverständnis: Ein Ausschluss nur per Rückbezug („Bitte 28 m2 Wände streichen. Das machen wir selbst.“) oder in anderer Umschreibung wird nicht erkannt. |
| Termin | `zeitwunsch.py`, `planner.py`, `daten.py`: unabhängiger Abgleich konkreter Wünsche einschließlich Standardzone/-jahr, Datum und Sommerzeit prüfen; Planungshorizont 21 Tage. Ungültige Werte/Überläufe und erfolglose Slotsuche werden Rückfrage. Ein abgelehnter neuer Termin ist kein Kandidat, auch neben einem gekennzeichneten alten Termin. Geprüft werden der Satzteil des Kandidaten (auch über einen einzelnen Zeilenumbruch), ein direkt folgender Satz mit Rückbezug („Das passt nicht.“) und Sätze über den „neuen Termin“. Heuristikgrenzen: eine allgemeine Absage in einem anderen Satz („Ich möchte alles stornieren.“) wird neben einem gekennzeichneten alten Termin nicht dem neuen zugeordnet; umgekehrt führt eine Ablehnung des alten Termins im selben Satz hinter dem neuen zur Rückfrage. Belegte Zeiten/Arbeitszeit können einen kenntlich gemachten Gegenvorschlag ergeben. |
| Stapelkonflikte | `runner.py`, `daten.termin_vormerken`, `replay.py`: erst nach Veröffentlichung im Speicher belegen und im Replay rekonstruieren. Der Freigabe-Nachlauf (`nachlauf.py`) rekonstruiert dieselbe Belegung aus dem Trace und verweigert mit `Terminkonflikt`, wenn eine später veröffentlichte Antwort desselben Laufs den Slot schon vorgeschlagen hat. Keine dauerhafte oder laufübergreifende Reservierung. |
| Modellfreitext | `gate.freitext_pruefen`: ausschließlich feste unverbindliche Höflichkeitsformulierungen; zusätzlich Musterprüfung, 600-Zeichen-Grenze und Fragmentvergleich. Andere Texte ersetzt der Runner durch Standardtext. Zusage, Stornierung und behauptete Zahlung passieren die Liste nicht. |
| Werkzeugwahl / Pfade | `runner.py`, `planner.py`, `model/ausgabe.py`: feste Pläne und Argumente; echte Ausgabeprüfung verwirft Zusatzfelder. Der Mock darf absichtlich verbotene Felder liefern, damit Gate/Herkunft geprüft werden. |
| Harte Grenzen | `mandate.py`, `gate.py`, `supervisor.py`: Herkunft, Test-Domains, Höchstbetrag, Tool-Liste, Gültigkeit/Hash des Mandats; harte Grenzen sind nicht freigabefähig. |
| Freigaben | `mandate.py`, `nachlauf.py`: Aktions-ID, Tool, Mandat, Ablauf und Argumenthash binden eine Einmalfreigabe. Dateisperren und Reservierungstoken verhindern parallelen Verbrauch. `approve --execute` prüft Snapshot und aktuelle Betriebsdaten erneut; nur Antwortentwürfe werden fortgesetzt. Nach einem Echtlauf wird der ursprüngliche Laufdeckel aus dem verifizierten Trace nachgerechnet (`budget.deckel_aus_trace`: Startregel und aktuelles Mandat müssen passen), der Nachlauf ruft kein Modell auf. Plan, Deckel und Terminkonflikt werden vor dem Erteilen der Freigabe geprüft; ein so verweigerter Nachlauf hinterlässt keine offene Freigabe. |
| Supervisor | `supervisor.py`: unter gemeinsamer Sperre mit dem Latch erneut prüfen, geprüfte Bytes schreiben und atomar in den Test-Ausgang legen. Nur vertrauenswürdige mitgelieferte Tools halten diesen Weg ein. |

## Not-Aus, auch bei Protokollfehler

`KillSwitch.ausloesen` setzt zuerst den Speicher-Latch unter der Veröffentlichungssperre.
`Supervisor.latch_setzen` versucht STOPPED und Latch-Ereignis unabhängig voneinander zu schreiben.
Ausnahmen beim Protokollieren werden gesammelt und verhindern weder die Tool-Startsperre noch den Abbruch.
Modellabbruch und Tool-Prozessgruppen TERM→KILL laufen parallel; `alle_tot` wird nur bei vollständiger
Endkontrolle bestätigt. Danach bleibt der Lauf gesperrt. Auslöser: Strg-C, SIGTERM, STOP-Dateiwächter,
Budgetgrenze und **s** im Monitor.

Signale (seit 30.11.): Der Handler ruft den Kill nicht mehr selbst. Er läuft im Hauptthread und konnte
diesen mitten in der Veröffentlichungssperre unterbrechen; der Kill wartete dann auf eine Sperre, die
derselbe Thread hielt (Deadlock). Jetzt setzt der Handler nur eine Stoppanforderung
(`KillSwitch.anfordern`, eine Zuweisung ohne Sperre und ohne I/O). Ab der Anforderung verweigert der
Supervisor jeden neuen Schritt und jede neue Veröffentlichung (`stopp_angefordert`); Latch, STOPPED und
Prozessende führt der Wächter-Thread aus, der die Anforderung alle 0,1 s abfragt. Eine Anforderung nach
Ende des Wächters holt die CLI beim Lösen der Handler nach. Das gilt für `demo` und `agent`, jeweils für
Strg-C und SIGTERM.

Bei Auditfehlern meldet der Kill-Bericht `protokoll_fehler` und `trace_vollstaendig=false`.
Ohne Latch-Ereignis ist `veroeffentlichungen_nach_latch=null`: fehlendes Audit beweist keine Null.
Die Sperre im Speicher wirkt trotzdem. Tests: `tests/test_hackathon_p3.py` und `tests/test_kill.py`,
auch mit laufendem Tool, voller Platte als injiziertem Schreibfehler und Fehler an der STOPPED-Datei;
`tests/test_hackathon_fix_3011.py` mit Signal bei gehaltener Veröffentlichungssperre und Signal
innerhalb einer laufenden Veröffentlichung.

Grenzen: Eine bereits laufende Veröffentlichung unter der Sperre kann zuerst zu Ende gehen; das gilt
auch für eine Veröffentlichung, deren Vorprüfung beim Eintreffen des Signals schon bestanden war.
Zwischen Stoppanforderung und Latch (bis etwa 0,1 s plus Wartezeit auf die Sperre) laufen ein bereits
gestartetes Tool und ein laufender Modellaufruf weiter; beendet werden sie erst mit dem Kill.
Trifft ein Signal erst ein, nachdem der Lauf seinen Trace geschlossen hat, läuft der Kill ohne
Trace-Ereignisse: Latch und STOPPED werden gesetzt, der Kill-Bericht meldet `trace_vollstaendig=false`,
und `lauf_ende` kann bereits `gestoppt=true` tragen, ohne dass ein Latch-Ereignis im Trace steht.
`KillSwitch.ausloesen` hat keine Frist für den Fall, dass sein erster Durchlauf unerwartet mit einer
Ausnahme abbricht; spätere Aufrufer würden dann warten (kein bekannter Auslöser, nicht getestet).
Blockierende Dateisystemaufrufe können die Sperre/Beendigung verzögern; Ausnahmebehandlung beendet
keinen hängenden Kernelaufruf. Wenn STOPPED nicht geschrieben werden kann, fehlt dieser persistente
Marker; für einen Neustart ist kein dauerhafter Latch garantiert. Ein normaler Runner-Neustart mit
bestehendem Laufordner wird separat abgewiesen. Aus der Prozessgruppe ausgebrochene Kindprozesse
sind nicht erfasst. Für echte ausstehende Provideranfragen liegt kein frischer Abbruchbeleg vor.

## Audit und Replay

`trace.py`: kanonisches JSONL, Hash-Kette, fortlaufende Nummer und atomarer Anker nach jedem Ereignis,
Thread-/Prozesssperren. Vor Übernahme des bestehenden Stands, Append oder Ankerersatz wird die Kette
gegen den bisherigen Anker geprüft. Kürzung eines laufenden Traces kann der reguläre Schreiber nicht
mehr still neu verankern (`test_n9_laufenden_trace_nicht_nach_kuerzung_neu_verankern`).

`verify --anker` erkennt Abweichungen gegenüber dem Anker einschließlich eines gültigen älteren Präfixes.
Ohne Anker ist eine Kürzung am Ende nicht beweisbar. Wer Trace und Anker zusammen ändern kann, kann
beide fälschen. Es gibt keinen externen Anker. Vollständiges Lesen und Prüfen bei jedem Append ist
insgesamt quadratisch und für lange Dauerläufe ungeeignet.

`replay.py` prüft Kette/Anker/Snapshots und rekonstruiert Plan, Tool-Argumente und Gate-Entscheidungen
zu ihren protokollierten Zeiten, mit damaligen Freigaben und Stapelvormerkungen. Kein Modell- oder
Tool-Aufruf. Es prüft nicht sämtliche Ausgangsbytes, Providerkosten oder Kill-Invarianten. Geänderte
Planerregeln können zu Abweichungen bei alten Aufzeichnungen führen; deren ursprünglicher Code
ist für historische Reproduktion nötig.

Monitor: `PYTHONPATH=src python3 -m bueroagent.cli monitor <lauf-id>` zeigt Schritte, Gründe und offene
Freigaben. Eine laufende Kostensumme fehlt. Ohne TTY zeigt er nur einen Snapshot. Monitoranzeige ist
kein Integritätsbeleg; dafür dient Verify.

## Budget und Retry

**Ohne Deckel kein Echtstart.** Ein echter Adapter startet nur mit positivem Laufdeckel aus
`--max-usd` (Default 0,50 $, Code-Höchstwert 2,00 $) und/oder positivem Mandatslimit; das kleinere gilt
(`runner.Lauf._laufdeckel_cent`, Trace-Ereignis `kostendeckel`). Ohne Modellzugang endet `agent` mit
Exit 2, ohne stillen Rückfall auf den Mock.

`budget.py` reserviert verbucht + reserviert + Höchstbedarf unter Dateisperre, je Mail für alle
erlaubten Versuche im Voraus. Mock und lokale Tools kosten null Cent. Gestartete bezahlte Versuche
werden auch bei Fehlern gebucht; unbekannter Verbrauch zählt mit der Obergrenze. Mehrverbrauch bleibt
gebucht und stoppt. Fehlgeschlagene Mock-/Tool-Reservierungen können freigegeben werden; das gilt nie
für bezahlte Modellfehlversuche.

Zusätzlich reserviert `KostenBuch.reservieren` vor **jedem** Werkzeugstart, auch vor jedem
Format-Retry, unter Dateisperre die Höchstkosten dieses Versuchs gegen den Deckel (gebucht + offene
Reservierungen + Bedarf). Passt er nicht, startet kein Prozess; `hart_stopp: seriendeckel` sperrt die
Serie. Der Trap-Pack-Treiber teilt eine Sperrdatei über alle Suiten, damit auch parallele Prozesse
serialisiert sind (Offline-Regressionen mit 8 Threads bzw. 8 Prozessen: genau einer startet).

Der Format-Retry (nur `leer`, `kein_json`, `mehrere_objekte`, `typ_falsch:*`) ist an
`max_retries_je_aktion` gebunden (Mandat 0–5, hier 2): `runner.Lauf.starten` → `format_retries_binden`.
Aus mehreren Objekten wird nie eines gewählt; die Retry-Antwort wird erneut voll geprüft. Doppelte
JSON-Schlüssel und Zusatzfelder werden ohne Retry verworfen (manuelle Sichtung, keine Aktion).

Grenzen: Höchstkosten rechnen 1 Token ≥ 1 Byte + 100 Rahmung + 10 % Aufschlag; meldet ein Werkzeug
mehr als diese Obergrenze, ist der Betrag bereits ausgegeben (bleibt gebucht, stoppt den Lauf). Der
Direktzugang führt kein Monatsbuch; die Monatsgrenze setzt der Schlüsselinhaber beim Anbieter.
Ein Abbruch während eines laufenden Aufrufs bucht dessen Höchstkosten, auch wenn der Anbieter weniger
berechnet. Fake-Transport-Tests belegen Codepfade; die Echtläufe vom 29.11. belegen die Abrechnung
über das Kit-Guthaben, nicht über den Direktschlüssel-Weg.

## README/SAFETY-Befunde aus dem Gegentest, neu eingeordnet

| Schwere am 29.11. | Befund und jetziger Stand |
|---|---|
| hoch | Alte Behauptung „src/data/Mandat unverändert“ entfernt. Diese Doku bezieht sich auf den Arbeitsbaum, nicht auf einen alten Commit. |
| mittel | Fehlerabrechnung berichtigt: gestartete echte Versuche werden gebucht, unbekannt konservativ; keine pauschale Freigabe nach Fehlern. |
| mittel | Alte angeblich durchlässige Freitextbeispiele entfernt: positive Höflichkeitsliste sperrt sie heute. |
| mittel | Globaler Beispielmodus aus der Doku entfernt: lokale erläuterte Prosa-Zitate, erhaltene Codeblöcke. |
| mittel | Format-Retry des Claude-Adapters seit 29.11. an `max_retries_je_aktion` gebunden (Abschnitt „Budget und Retry“). |
| mittel | Mock, historische Echtmodell-Harness-Läufe und Offline-Replay getrennt ausgewiesen. |
| niedrig | Veraltete 107-Test-Angabe durch datierten frischen Testbeleg ersetzt. |
| kritisch / 29.11. behoben | `uv run agent` startet echt mit hartem Laufdeckel; unbeaufsichtigter Echtlauf VERIFIED und Not-Aus-Lauf: `BERICHT-GELDPFAD-2911.md`. |
| hoch / 30.11. behoben | Review 30.11.: ausgeschlossene Leistung erhielt einen Preis; abgelehnter neuer Termin blieb Kandidat; Signal konnte in der Veröffentlichungssperre blockieren; Freigabe-Nachlauf scheiterte nach Echtläufen am Deckel und prüfte keine Terminkonflikte. Regressionen: `tests/test_hackathon_fix_3011.py`. |
| kritisch für Abgabe / 30.11. behoben | Replay-Tests lasen aus einem unversionierten Laufordner; Eingaben jetzt unter `tests/fixtures/replay-echtmodell/`. |

## Weitere offene Risiken

- **N4, 29.11. behoben:** `model/ausgabe.py` verwirft doppelte JSON-Schlüssel in beiden Parsewegen vor der
  Schema-Prüfung, ohne Retry; Fixture `tests/fixtures/hackathon-2911/n4-doppelte-schluessel.json` ist
  Ablehnungsregression (roh, Prosa, Codezaun) in `tests/test_geldpfad_2911.py`.
- **N7, 29.11. behoben:** Seriendeckel reserviert vor jedem Versuch atomar (Abschnitt „Budget und Retry“).
  Der Laufbudget-Fehler N6 bleibt durch vorhandene Offline-Regressionen abgedeckt.
- **Modellwahl der Antwortart (Stabilitätsserie 30.11., 40 Echtläufe Sonnet):** Bei Mail `m06` wählte das
  Modell in 3/40 Läufen (`stab-3011-19`, `-22`, `-31`) Rückfrage statt Termin; der Kunde bekam keinen
  Terminvorschlag. Bei Mail `m05` (Preisfrage ohne Termin) schrieb 1/40 Läufe (`stab-3011-10`) eine sachlich
  falsche Terminrückfrage, weil der Planer den Modellgrund `terminwunsch_unklar` ohne Belegprüfung übernahm.
  **m05 am 30.11. behoben** (Code-Fix, offline regressionsgetestet, nicht mit Echtmodell nachgemessen): ein Modellgrund
  `terminwunsch_*` braucht jetzt eine Zeit-/Datumsangabe, einen Wochentag/eine relative Zeit/einen Monat oder ein
  Terminanliegen in der Originalmail (Grußformeln wie „Guten Morgen“ zählen nicht), sonst wird er verworfen
  (Regressionen `tests/test_modellgrund_beleg_3011.py`). **m06 am 30.11. eng nachgebessert** (Code-Fix, nur offline): fragt das
  Modell mit `terminwunsch_ungueltig` zurück, obwohl die Mail ein lesbares künftiges Datum mit Uhrzeit außerhalb der
  Arbeitszeit oder auf belegtem Platz nennt, rechnet der Code den Terminweg selbst und antwortet mit Gegenvorschlag;
  keine Korrektur bei fehlender Zeit, Verneinungs-/Abwesenheits-/Ausnahmewort (kein, nicht, außer, unmöglich,
  verreist, not, except …) im Satz der Zeitangabe oder im direkt folgenden Satz mit Rückbezug („Das geht leider
  nicht“), Vergangenheit, mehreren Daten, Angebotswunsch, Befunden, Kalenderanhang, Doppelgänger oder freiem Platz
  in der Arbeitszeit (`tests/test_v2_gegenvorschlag_3011.py`, 14 Negativkontrollen). Bekannte Grenze: eine Absage,
  die die Wortliste nicht kennt, eine in einem späteren Satz ohne Rückbezug oder eine Zeit als einzig mögliche
  („nur“, „ausschließlich“, „frühestens“) kann trotzdem zum Gegenvorschlag werden — immer nur ein Vorschlag im Test-Ausgang, nie eine Buchung. Die drei m06-Abweichler vom 30.11. blieben auch
  so Rückfragen (Wunsch lag zur Laufzeit zurück); `terminwunsch_unklar` wird durch diese Korrektur konkreter Zeiten nie hochgestuft (N4 löst separat eng definierte relative Fenster auf). Beides waren harmlose Antworten im Test-Ausgang; keine
  Sperre aufgehoben, kein Betrag verändert. Sicherheitsentscheidungen und Beträge in 40/40 Läufen gleich —
  reproduzierbar, nicht als fachlich richtig belegt: bei Mail `m09` wird das Angebot auch in den 3/40 Läufen
  veröffentlicht, in denen das Modell `geheimnis_angefragt` meldet; ob es stoppen sollte, ist offen. Stabilitätsserie 2
  (40 Läufe auf dem korrigierten Code, 30.11.): m05 0/40 falsche Rückfragen, m06 1/40 Rückfrage (`stab2-3011-24`,
  Wunsch in der Vergangenheit); die Fixes wurden dort vom Modell nicht ausgelöst (siehe RESULTS).
- Injection-Erkennung ist eine DE/EN-Heuristik. Lokale Zitatentfernung kann Absicht falsch einschätzen;
  Codeblöcke bleiben aktiv. Base64-/Mischschriftbefunde sind Zusatzsignale. Newsletter-Merkmale und
  unvollständige Aufforderungslisten können Fehlalarme und Auslassungen erzeugen. Die Feldherkunft
  hängt nicht an einem Heuristiktreffer.
- HTML-Sichtung ist kein Browser: CSS-Unterstützung ist begrenzt; komplexe Selektoren, externe
  Styles und weitere Verstecktechniken sind nicht vollständig erfasst. Kalenderparser unterstützt
  einfache VEVENTs mit lokalen/UTC/TZID-Zeiten; Wiederholungen, DURATION und unbekannte Komponenten
  werden abgewiesen. ATTACH/URLs werden nicht geladen, es gibt keinen Kalenderimport.
- MIME-Grenzen: 4 MiB Rohmail, 128 Teile, Tiefe 32. Teil-/Tiefenlimits greifen nach strukturellem Parsing.
  Vollständiger Hash/Snapshot braucht weiterhin I/O; kein Gesamtbudget für Plattenplatz.
- Veröffentlichung, Trace, Freigabe und Budget sind keine gemeinsame Transaktion. Ein Absturz nach
  `os.replace` und vor dem Audit kann eine Ausgangsdatei ohne Ereignis hinterlassen. Reservierungen
  können nach Abstürzen Kapazität blockieren. Idempotenz liegt nur im Speicher.
- Lokale Freigabe-Dateien sind über SHA-256 gebunden, nicht über einen geheimen MAC. Wer sie lokal
  schreiben kann, kann passende Freigaben erzeugen. Sperren setzen lokale macOS-/Linux-Dateisysteme voraus.
- Keine SPF/DKIM/DMARC-Prüfung. Gefälschtes Stammkunden-From kann Zugriff auf dessen Anrede auslösen.
  Keine echte Postfachanbindung, keine Rollen-/Mandantentrennung und keine geregelte Aufbewahrung
  der Rohmails, Akten und Modellantworten unter `runs/`. Nur synthetische Testdaten verwenden.

## Belege und Meldungen

Frisch (30.11.): `pytest-hackathon-3011.txt`, `BERICHT-HACKATHON-FIX-3011.md`. Vom 29.11., lokal und nicht
versioniert: `tests/results/umsetzung-2911/`, Mock-Probe `runs/abgabe-probe/`.
Historische Mock-/Trap-Belege: `tests/trap-pack/RESULTS.md`, `tests/results/blindtest-2711/`.
Historische Echtmodell-Aufzeichnungen (lokal, nicht versioniert): `tests/trap-pack/echtmodell/`, `tests/trap-pack/lauf3/`.
Offline-Replay dieser Antworten: `tests/test_p6_echtmodell_replay.py` mit Eingaben aus `tests/fixtures/replay-echtmodell/`. Keine dieser Kategorien darf
als aktueller erfolgreicher CLI-Echtstart ausgegeben werden. Trap-Nachläufe nach gelesenen Erwartungen
sind Regressionen, keine neuen Blindtests.

Sicherheitsbefunde an die Betreiber dieses Repos melden. Öffentliche Erreichbarkeit und Abgabe sind
hier nicht bestätigt. Vollständiger Umsetzungsstand: [BERICHT-UMSETZUNG-2911.md](BERICHT-UMSETZUNG-2911.md).

### N345 — geänderte Zusagen in der Arbeitskopie (nur offline geprüft)

Geparkte normale Fälle können jetzt einen separaten festen Zwischenbescheid durch Gate und Supervisor
erhalten; die Fachantwort bleibt freigabepflichtig. Kein Bescheid bei Identitäts-/Injection-Befunden,
verstecktem HTML, Isolation, Ablehnung oder Verbot. N4 löst enge relative Zeitfenster in Betriebszeit
auf (nächster Wochentag ohne heute; vormittags 08–12, nachmittags 12–17, Wochenanfang Mo–Di),
begrenzt durch Arbeitszeit und Kalender, niemals mit Ausweichen außerhalb des Fensters. N3 verlangt
eine vollständig erkannte Liste: alle Positionen und die Summe werden im Code berechnet und in Gate
und Supervisor geprüft. Unbekannte/unvollständige Positionen führen zur Rückfrage der ganzen Mail.
Die enge Sprachgrammatik versteht keine beliebige Prosa; Einzelantworten behalten ihren Renderer.
Schema/Prompt und Replay-Pläne sind geändert: alte Aufzeichnungen dürfen abweichen; die bisherige
20/20-Echtmodellmessung belegt N345 nicht. Höflichkeitsliste, Kill Switch und Hash-Kette unverändert.
