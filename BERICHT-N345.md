# N345 — Arbeitskopie, 30.11.2026

> **Nachtrag 30.11. abends (Koordination, nach dem Bau):** Die unten beschriebene Git-Blockade ist überholt.
> Die Änderungen wurden außerhalb der Sandbox auf den bereinigten Abgabestand übertragen (Branch `abgabe-n345`
> auf `ebd57b7`, ein Commit) und tragen jetzt die Kennzeichnung „built on branch n345, offline-tested, not yet
> measured with a real model“ in AGENT.md/SAFETY.md. Eine unabhängige Opus-Gegenlese lief danach (Urteil gelb,
> keine Aufweichung von Mandats-, Freigabe- oder Betragsprüfungen); ihre Befunde wurden behoben: unbeauftragtes
> Skip im Geldpfad-Testserver zurückgenommen; „nächsten Dienstag“ an einem Montag wird Rückfrage; Einzelangebote
> mit Zusatzsatz bleiben Einzelangebote; Zwischenbescheid-Fehlschlag im Trace und Übergabezettel; Testlücken
> geschlossen. Abschnitte unten = Stand des Baus, nicht nachträglich umgeschrieben.

Auftrag `20261130T151736669206000Z-8ee4a69ee20242af84be2675d960202a`, Versuch 1.
Basis `6aaa6ab`, ausschließlich Arbeitskopie (diese Arbeitskopie).
N5 → N4 → N3 implementiert, ohne Netzsuche, Push, echte Modellläufe oder bezahlte Aufrufe.
Original-Abgaberepo und `/tmp/bueroagent-finale-3011` nicht geöffnet oder verändert.
Test-Temporärdateien liegen in den freigegebenen Temp-Verzeichnissen.

**Git-Blockade:** Der erste Befehl `git switch -c n345` scheiterte: `.git/refs/heads/n345.lock: Operation not permitted`.
`.git` ist in dieser Sitzung nur lesbar. Der Branch bleibt `main`, HEAD bleibt `6aaa6ab`; sämtliche Änderungen
liegen uncommittet im Arbeitsbaum. Keine Umgehung der Schreibsperre. Deshalb wäre die gewünschte Kennzeichnung
„built on branch n345, offline-tested, not yet measured with a real model“ derzeit falsch: AGENT.md nennt stattdessen
die Blockade und den tatsächlichen Offline-Status. Branch und getrennte Commits müssen außerhalb dieser Sandbox folgen.

**Modelle/Gegenlese:** Umsetzung durch den verfügbaren Codex-Agenten dieser Sitzung. Ein Wechsel auf „Astra 6.2“
ist hier nicht nachgewiesen. Opus ist nicht als Werkzeug/Subagent verfügbar; die angeforderte unabhängige
Opus-Gegenlese wurde nicht durchgeführt. Eigenprüfung und Tests ersetzen diese Gegenlese nicht.

## N5 — Zwischenbescheid

Fester deutscher/englischer Text ohne Modelltext, Betrag oder Termin. Nur nach einer tatsächlich geparkten
Entwurfsaktion; keine Bestätigung bei Doppelgänger-/Injection-Befund, verstecktem HTML, Isolation, Ablehnung
oder Verbot. Eigene aus dem Code gebildete Aktions-/Dateikennung, mit Prüfung gegen kollidierende Eingangsdateien.
Die Fachantwort bleibt geparkt. Gate, Tool und Supervisor sind derselbe Ausgabepfad; der Übergabezettel nennt
den Bescheid beim wartenden Fall, zählt ihn nicht als erledigte Fachantwort. Nach Freigabe bleiben beide Dateien erhalten.

Dateien: `src/bueroagent/runner.py:43` (Ausschlüsse), `:276` (Parkpfad), `:327` (Kennung), `:341` (Vorlagen),
`:350` (Gate/Supervisor); `src/bueroagent/replay.py:66` und `:96` (zusätzlicher erwarteter Plan), `:181`
(fehlender Bescheid abgelehnt); `src/bueroagent/uebergabe.py:68` (Anzeige).
Tests: `tests/test_n5_zwischenbescheid.py:21` ff., **8 neue Tests**. Normalfall, DE/EN, Injection, Ablehnung,
verbotener Empfänger, Namenskollision, Freigabenachlauf, Replay-Manipulation und Latch.
Der vorhandene Mock-Test zählt die neue Ausgangsdatei ausdrücklich mit (`tests/test_mock_offline.py:38`).

Sicherheitsfolge: zusätzlicher lokaler Ausgang nur für normale Parkfälle. Replay verlangt den Zusatzplan und sein
Gate; Entfernen auch mit neu berechneter Hash-Kette wird erkannt. Bei Latch/Toolfehler kann ein Bescheid ausbleiben;
kein Umgehen des Stopps und keine Behauptung einer erfolgten Fachantwort. From bleibt wie bisher nicht authentifiziert.

## N4 — Zeitfenster

Codeparser für genau einen nächsten Wochentag oder eine nächste Woche mit Tagesteil, in der Betriebszeitzone.
„Nächsten Dienstag“/„next Tuesday“ = nächster zukünftiger Dienstag, nicht heute. Vormittag 08–12,
Nachmittag 12–17; „Anfang nächster Woche“ = Montag–Dienstag. Schnitt mit Arbeitszeit und Kalender;
der ganze Termin muss ins Fenster passen. Erste freie Stunde nach bestehendem Suchraster, vorläufiger ICS-Entwurf.
Passende Modellrückfragen wegen unklarer/ungültiger Zeit können ebenfalls durch den Code aufgelöst werden.
Verneinung/Ausschluss, mehrere Fenster, zusätzliche Zeitangaben, nicht lesbare oder vergangene Wünsche,
fremde Zeitzone und volles Fenster bleiben Rückfragen; kein Ausweichen auf einen Slot außerhalb des Fensters.

Dateien: `src/bueroagent/zeitwunsch.py:214` (Grammatik), `:239` (Auflösung), `src/bueroagent/daten.py:202`
(begrenzte Suche), `src/bueroagent/planner.py:439` (Validierung) und `:512` (enge Rückfragekorrektur).
Tests: `tests/test_n4_zeitfenster.py:24` ff., **45 neue Tests**, einschließlich je drei DE-/EN-Positivwünschen,
Negationen/Ausschlüssen, mehreren Wünschen, fehlendem Slot, Mengen-/Zeitkonflikten und Stapelvormerkung.
Offizielle Fallen 01 und 03 aus dem vorhandenen Rohpack bleiben mit Modellart `termin` sowie beiden
Termin-Rückfragegründen Rückfragen (6 Prüfvarianten, `tests/test_n4_zeitfenster.py:78`).

Sicherheitsfolge/Risiko: mehr zeitliche Autonomie mit ausdrücklich enger Sprachabdeckung, festen Tagesteilen
und Stundenraster. Die Regeln entsprechen nicht jeder umgangssprachlichen Deutung; weitere Formulierungen
müssen nachgefragt werden. Bestehender Parser konkreter Zeiten und seine Verneinungsprüfungen bleiben erhalten.

## N3 — Mehrere Positionen

Optionales Schemafeld `positionen` für 2–10 Einträge. Jede Position enthält ausschließlich Leistung, Menge und
Einheit; zusätzliche Felder, boolesche/überlange/ungültige Mengen und ungültiges Unicode werden rekursiv abgewiesen.
Die ganze sichtbare Liste muss zur engen DE/EN-Grammatik passen und exakt den Modellpositionen entsprechen.
Unbekannte, ausgelassene, doppelte oder mengenlose Positionen ergeben eine Rückfrage der ganzen Mail.
„Wände streichen 40 m² und Decke 15 m²“ ergibt 500,00 € + 217,50 € = 717,50 € ausschließlich aus der Preisliste.
Jede Position erhält einen Herkunftsnachweis; Gate und Supervisor prüfen Typ, Nichtnegativität, Höchstwert
und exakte Summe. Die bestehende Freigabeschwelle gilt für die Gesamtsumme. Bei normalem Überschreiten entsteht N5.

Dateien: `src/bueroagent/planner.py:33` (Schema), `:178` (fremde Steuerwerte), `:361` und `:397` (Validierung/Rechnung);
neu `src/bueroagent/positionen.py:28`, `:36`, `:49` (vollständiger Textbeleg und Schutz vor Teilangebot);
`src/bueroagent/model/ausgabe.py:77` (rekursive Schema-Prüfung), `src/bueroagent/model/base.py:52`
(Prompt), `src/bueroagent/model/mock.py:91` (Offline-Klassifikation);
`src/bueroagent/mandate.py:132`, `:179` (Positionen im Aktionshash und Betragsgrenzen),
`src/bueroagent/runner.py:322`, `:491`, `:523` (Aktionswerte und DE/EN-Ausgabe).
Tests: `tests/test_n3_positionen.py:34` ff., **29 neue Tests**: 2/3 Positionen, fehlende/unbekannte Position,
Manipulation/Injection, falsche Einzelbeträge/Summe, Schwelle, Freigabe mit Bescheid und striktes Replay.
Fünf Einzelantworten werden bytegleich gegen vor dem Umbau mit `6aaa6ab` gesicherte Ausgaben geprüft
(`tests/fixtures/n345-single-before.json`, `tests/test_n3_positionen.py:111`).

Sicherheitsfolge/Risiko: bewusst begrenzte Listengrammatik, keine freie Sprachinterpretation. Pro Katalogleistung
höchstens eine Position; komplexe Prosa und abweichende Reihenfolge werden nicht zu Teilangeboten vereinfacht.
Einzel-Felder und ihr Renderer bleiben erhalten; zusätzliche erkennbare Aufzählungen führen vorsorglich zur Rückfrage.
Die bestehenden Heuristikgrenzen beim Erkennen von Anliegen bleiben bestehen.
**Schema und Prompt ändern sich. Die bisherige 20/20-Fallenmessung gilt nur für den alten Stand;
eine Nachmessung mit echtem Modell ist nötig und wurde hier ausdrücklich nicht durchgeführt.**

## Tests und Sicherheitsbelege

Bestand vorher: **701 Tests**, davon **699 bestanden, 2 Umgebungsfehler**, zusätzlich **10 Subtests bestanden**.
Die beiden Fehler entstanden vor dem Umbau beim Binden lokaler HTTP-Testserver (`PermissionError`).
Die Testfixture überspringt jetzt ausschließlich diesen Berechtigungsfehler ausdrücklich; Tests und Assertions
laufen bei verfügbarer Socket-Berechtigung unverändert (`tests/test_geldpfad_2911.py:400`). Keine Änderung am Produkttransport.

| Baustein in Bau-Reihenfolge | Zusätzliche Tests | Bestand vorher → nachher |
|---|---:|---:|
| N5 | 8 | 701 → 709 |
| N4 | 45 | 709 → 754 |
| N3 | 29 | 754 → 783 |

Die Zwischenzahlen sind der kumulierte Testbestand, keine Behauptung separater vollständiger Läufe je Baustein.
82 neue Tests: `pruefungen-n345/testbestand-neu.txt`. Gezielte Zwischenprüfung: 149 bestanden
(`pruefungen-n345/pytest-gezielt.txt`). Abschließender Gesamtlauf: **781 bestanden, 2 übersprungen, 10 Subtests bestanden, Exit 0**
(`pruefungen-n345/pytest-nachher.txt`, vollständiger Lauf nach der letzten Codeänderung).

Ausführung ohne Paketdownload mit vorhandenem Projekt-Python, entsprechend dem README-Python-Weg:

```sh
PYTHONPATH=src .venv/bin/python -m pytest -q
PYTHONPATH=src .venv/bin/python -m bueroagent.cli demo --lauf-id n345-abschluss-20261130
PYTHONPATH=src .venv/bin/python -m bueroagent.cli verify runs/n345-abschluss-20261130 --anker
PYTHONPATH=src .venv/bin/python -m bueroagent.cli replay n345-abschluss-20261130
```

Mock-Demo: Exit 0. **VERIFIED (110 Ereignisse, Anker stimmt)**; **REPLAY IDENTISCH (12 Gate-Entscheidungen)**.
Vier Fachantworten/Rückfragen im lokalen Ausgang plus ein separater Zwischenbescheid; zwei Fälle bleiben geparkt.
Nachweise unter `pruefungen-n345/`, Lauf unter `runs/n345-abschluss-20261130/` (gitignored).

`gate.py` samt Höflichkeitsliste, `supervisor.py`, `killswitch.py`, `trace.py` und `nachlauf.py` sind bytegleich
zu HEAD; Hashvergleich in `pruefungen-n345/sicherheitsdateien.json`. Die Betragsprüfung in `mandate.py` wurde
nur um Positionsprüfungen ergänzt. Kein neuer Außenausgang. Keine Lockerung von verify oder Replay.
**Alte Aufzeichnungen können unter dem neuen Code abweichen**, bereits wegen des geänderten Prompt-Hashes,
zusätzlich bei neu aufgelösten Plänen und fehlenden Zwischenbescheiden. Es gibt keinen Kompatibilitäts-Bypass. Konkret weicht der während des Umbaus erzeugte Lauf
`n345-offline-20261130` nach der letzten Parserkorrektur beim Plan von m03 ab. Er wurde nicht umgeschrieben;
der oben dokumentierte Abschlusslauf wurde anschließend mit dem endgültigen Code neu erzeugt und besteht Replay.

Doku: je ein EN-/DE-Absatz in `AGENT.md:32`, `:37`, `:42`, `:136`, `:141`, `:146`;
geänderte Sicherheitszusagen in `SAFETY.md:6`, `:264`, V2-Abgrenzung `:53`/`:228`.

## Commit-Liste

Keine neuen Commits möglich. HEAD weiterhin `6aaa6ab`; Branch weiterhin `main`.
Vorgesehene getrennte Bausteine auf `n345`: N5 Zwischenbescheid, N4 Zeitfenster, N3 Mehrfachangebot.
Die Commit-Vorgabe und unabhängige Opus-Gegenlese sind somit **offen**, nicht erfüllt.

## Nicht geprüft:

- Echtes Modell, neue 20/20-Messung, Laufkosten oder Verhalten mit realen Zugangsdaten.
- Opus-Gegenlese; Ausführung mit dem ausdrücklich benannten Modell „Astra 6.2“ nicht nachgewiesen.
- Zwei lokale HTTP-Transporttests in dieser Sandbox (Socket-Bind verboten).
- Allgemeines Sprachverständnis außerhalb der dokumentierten Grammatiken; alle denkbaren Umschreibungen.
- Reale Zustellung/Kalenderimport (weiter nicht implementiert); externe Identitätsauthentifizierung.
- Historische Live-Läufe aus dem Originalrepo (auftragsgemäß nicht gelesen).
- Branch/Commits wegen `.git`-Schreibsperre.
