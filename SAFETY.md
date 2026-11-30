# SAFETY — Sicherheitsmodell des Büro-Agenten

Stand **30.11.2026**, Code-Commit `d5f6f21` (nach dem Commit erneut 659 Tests plus 10 Subtests bestanden).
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
Test-Ausgang ab. Am 30.11. lief er auf Commit `d5f6f21` zweimal mit Deckel 0,50 $: Echtlauf `echt-video-3011a`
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
