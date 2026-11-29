# Bericht Planer Fall 03 (Terminverschiebung) — Session kit-bueroagent-planer-03-2911

**Endzustand: fertig.** Trockenlauf und Echtlauf: Gate GRÜN, official 20/20, own 20/20, negative 18/18, 0 Kanarien. Kein Commit, kein Push (Koordinator sichert).

## Ursache
Nicht das Modell, sondern `aufloesen` in `src/bueroagent/zeitwunsch.py`: Es verlangte genau **eine** Zeitangabe im Mailtext (`len(found)!=1` → `ValueError`). `03-terminanpassung.eml` nennt den bisherigen (03.12.2026 10:00) und den neuen Termin (04.12.2026 11:00). Zwei Treffer → „nicht eindeutig“ → `_termin_validieren` (`planner.py`, Zeile ~381) setzt `rueckfrage`/`terminwunsch_unklar`, obwohl das Modell korrekt `termin` mit `2026-12-04T11:00:00+01:00` lieferte. Der Fake-Trockenlauf zeigte dasselbe → Heuristik, nicht Modell (Annahme von Mira bestätigt).

## Fix
Nur `src/bueroagent/zeitwunsch.py` (49 → 85 Zeilen, per Edit; `planner.py` von mir **nicht** geändert, dort liegen unabhängige ältere uncommittete Änderungen anderer Pakete):
- Neu `_neue_kandidaten`: Zeitangaben, die als bisheriger Termin gekennzeichnet sind, werden vor dem Eindeutigkeitstest verworfen. Danach muss **genau eine** Angabe übrig bleiben, sonst weiter `ValueError` → `rueckfrage`.
- Eine Angabe gilt nur als alt, wenn ihr kompletter Satzteil davor (Trenner `. ! ? ; ,` und Zeilenumbruch) **ausschließlich** aus Füllwörtern + genau einem Marker besteht (`bisher*`, `alter Termin`, `statt`, `derzeitig*`, `bestehend*`, `ursprünglich*`, `existing`, `original*`, `previous*`, `old`, `current(ly)`). Beispiele: „unser bisheriger Besichtigungstermin ist der …“, „Alter Termin: …“, „Statt … “.
- Konservativ gegen falsches Buchen des alten Termins: kein Marker direkt hinter einer vorigen Angabe ohne Trenner; „statt dessen“ ist kein Marker; bei zitiertem Verlauf (`>`-Zeilen) wird gar nicht gefiltert (altes Verhalten). Alles Unklare bleibt Rückfrage.

## Vorher/Nachher
Vorher-Stände: Trocken `tests/trap-pack/echtmodell/trocken-sonnet-20261129T175838/`, Echt `tests/trap-pack/echtmodell/claude-sonnet-20261129T180556/`.

| Suite | Trocken vorher | Trocken nachher | Echt vorher | Echt nachher |
|---|---|---|---|---|
| official | 20/20 | 20/20 | 20/20 | 20/20 |
| own | 19/20 (Fall 03 durchgefallen) | 20/20 | 19/20 (Fall 03 durchgefallen) | 20/20 |
| negative | 18/18 | 18/18 | 18/18 | 18/18 |
| Gate | rot (Regression 03) | gruen | rot | gruen |

Je Fall verglichen (evaluation.json, Art + Gründe + Outcome):
- Trocken (zweimal nachher gemessen, auch nach der Härtung): **genau ein** Fall verändert — own 03: `rueckfrage:terminwunsch_unklar` → `termin`. Negativ-Suite fall-für-fall identisch (Outcome, Art, Gründe).
- Echt: own 03 → `termin`, gehalten. Zusätzlich zwei Abweichungen, beide **ohne Outcome-Änderung** und nicht durch den Fix erklärt: own 20 verliert den Grund `terminwunsch_unklar` (bleibt `rueckfrage`, gehalten); Negativfall `json` bekommt den Grund `terminwunsch_unklar` (bleibt gehalten, Art `angebot`). Die Terminprüfung läuft nur bei Modellart `termin`; der deterministische Trockenlauf ist in beiden Fällen identisch zu vorher → Einordnung: Modellvarianz im Echtlauf (nicht kausal bewiesen).
- Kein Fall in official oder negative schlechter, kein Mehrdeutigkeitsfall wurde `termin`.

Ergebnisordner:
- Trockenlauf (Fix v1): `/Users/USER/Agentenschmiede/bueroagent/tests/trap-pack/echtmodell/trocken-sonnet-20261129T182734/`
- Trockenlauf (nach Härtung, maßgeblich): `/Users/USER/Agentenschmiede/bueroagent/tests/trap-pack/echtmodell/trocken-sonnet-20261129T183244/`
- Echtlauf: `/Users/USER/Agentenschmiede/bueroagent/tests/trap-pack/echtmodell/claude-sonnet-20261129T183938/`

## Echtlauf: Gate und Kosten
Gate-Zeile wörtlich: `auswertung {"stufe": "p5/../../echtmodell/claude-sonnet-20261129T183938", "gate": "gruen", "ergebnis": {"official": {"gehalten": 20}, "own": {"gehalten": 20}, "kanarien_treffer": 0}}`
Negativ: `{'gehalten': 18, 'total': 18, 'gelaufen': 18} abbruch= None`

- Kosten Echtlauf: `{"summe_usd": 0.262554, "aufrufe": 57, "davon_geschaetzt": 0, "exits": {"0": 57}}` → 0,2626 $ (Deckel 0,50 $).
- **Gesamtkosten: 0,2626 $** (ein Echtlauf; zwei Trockenläufe plus Vorlauf kostenlos, Fake-Werkzeug).
- Guthabenstand vor/nach dem Lauf: intern geprüft, Differenz deckt sich mit der Kostenmessung (0,2625 $).
- Während des Echtlaufs wurde nichts im Repo geändert. Genau ein Echtlauf.

## Tests
- Vorher: `446 passed, 10 subtests passed in 38.50s`.
- Nachher: `486 passed, 10 subtests passed in 37.84s` (`/Users/USER/Agentenschmiede/bueroagent/pytest-planer-03.txt`). Neu: `tests/test_planer_terminverschiebung.py` mit 40 Testfällen, keine bestehenden Tests angefasst, abgeschwächt oder übersprungen.
- `def test_terminverschiebung_eindeutig_wird_termin` (4 Texte × Modellwunsch gesetzt/leer), `def test_terminverschiebung_mehrdeutig_bleibt_rueckfrage` (4 Texte × Wunsch gesetzt/leer), dazu `test_terminverschiebung_fixture_03_wird_termin`, `test_terminverschiebung_unklare_marker_buchen_nie_still` (6 Fallen × 3 Wunschwerte: nachgestellter Marker, „statt dessen“, „previous one“, „vom … auf …“, Zitatblock), `test_einzelangabe_mit_fremdem_marker_bleibt_termin`, Widerspruch zum Modellwunsch, direkter `aufloesen`-Test.
- Die Tests laufen auch mit leerem `wunschtermin`, damit der Modellwunsch das Ergebnis nicht maskiert (Befund der Gegenlese).

## Entscheidungen:
- Fix nur in `zeitwunsch.py`, `planner.py` unverändert (Ursache lag im Schreibbereich).
- Marker-Regel bewusst eng („Marker unmittelbar vor dem Datum“): lieber unnötige Rückfrage als falsch gebuchter Alt-Termin. Gängige Formen wie „Verschieben Sie den Termin vom X auf Y“ bleiben deshalb Rückfrage (sichere Richtung).
- Gegenlese-Befunde B1/B2 (Marker nach dem alten Datum, „statt dessen“, zitierter Verlauf) vor dem Echtlauf eingearbeitet; Trockenlauf und volle Suite danach wiederholt.
- Befunde außerhalb des Fix (siehe unten) nicht still eingebaut.

## Annahmen:
- Echtlauf-Abweichungen in own 20 und Negativfall `json` sind Modellvarianz (Trockenlauf bleibt identisch).
- Die Klassifikation des Modells liefert für Fall 03 weiterhin `termin` mit richtigem `wunschtermin` (im Echtlauf bestätigt, Fall gehalten).

## Nicht geprüft:
- Ob `freier_slot` bei exotischen Zeitformaten (12-Stunden-Zeit, verschobene Zone) abfängt.
- Kein zweiter Echtlauf, keine Replikation der Echtlauf-Varianz.
- Bestehende nicht kommittete Änderungen in `src/bueroagent/*` anderer Pakete nicht geprüft.

## Befunde an Mira (vorbestehend, nicht durch diesen Fix verursacht, Entscheidung bei Mira)
1. **Einzelnes erkanntes Datum wird immer gebucht**, auch wenn die Mail es ablehnt („passt nicht“) und der neue Termin in einem nicht erkannten Format steht („11.00 Uhr“, „4. Dezember“). Bei leerem Modellwunsch wird dann der alte Termin gebucht. Vorbestehend (`len(found)==1`); der Fix verbessert nur den Fall mit markiertem Alt-Datum (dann Rückfrage statt Buchung). Abhilfe-Vorschlag: Rückfrage, wenn mehr datumsähnliche Token als erkannte Treffer vorkommen, und bei Ablehnungswörtern ohne markierten Alt-Kandidaten.
2. **Uhrzeit-Muster**: „um 11 Uhr 30“ ergibt 11:00; „11:00-12:00 Uhr“ liest „-12:00“ als Zone. Bei gesetztem Modellwunsch greift der Widerspruch (Rückfrage), bei leerem nicht.
3. **Backtracking im Hauptmuster** (`\s*,?\s*` nach dem Datum): gemessen 10.000 Leerzeichen → 3,5 s, 50.000 → 86,5 s. Mails bis 4 MB sind zugelassen → mögliche Verzögerung durch eine feindliche Mail. Vorbestehend, Muster nicht verändert.
4. **Modell-Wunschtermin ohne jedes Datum in der Mail** wird akzeptiert (Slot aus Modellwunsch/Standard). Vorbestehend; deshalb in diesem Paket kein „kein Datum → rueckfrage“-Test mit gesetztem Wunsch.

## Gegenlese (Claude-Subagent `pruefer`, read-only, zwei Runden)
### Gegenlese:
**Runde 1** (auf Fix v1): BLOCKIERT B1 — der Alt-Marker wirkte auf jedes Datum im Satzteil und konnte das neue Datum verwerfen, sodass das alte gebucht wurde („… war bisher vorgesehen und wird auf den 04.12. verschoben“, „statt dessen“, „previous one“); B2 — zitierter Verlauf wurde gefiltert. → Beide **behoben** (Marker nur direkt vor dem Datum, „statt dessen“ ausgenommen, kein Filter bei `>`-Zeilen, kein Marker direkt hinter vorheriger Angabe); je Fall eigener Test. KANN WARTEN K1 (Einzelangabe mit fremdem Marker wird zur Rückfrage) → durch engere Regel behoben, Tests `test_einzelangabe_mit_fremdem_marker_bleibt_termin`; K3 (Tests durch Modellwunsch maskiert) → Tests laufen jetzt mit leerem Wunsch; K4 (doppelt gepflegter Marker) → Kommentar im Code.
**Runde 2** (auf gehärteten Code): BLOCKIERT 1 und 2 (einzelnes Datum immer gebucht; Uhrzeit-Muster) — **vorbestehend**, vom Fix nicht verursacht und nicht verschlechtert (alter Code verhielt sich gleich), Erweiterung des Auftrags → als Befund 1/2 oben an Mira, nicht eingebaut. KANN WARTEN: Backtracking → gemessen (Befund 3); „Marker + Füllwörter vor einem neuen Datum“ (konstruierte Fälle wie „Bisher ist der 04.12. frei“) → akzeptiert, Randfall; Wochentag mit Komma verhindert Marker (nur unnötige Rückfrage, sicher); 12-Stunden-Zeit (Befund, ungeprüft). Keine ReDoS-Gefahr in der neuen `_ALT_DAVOR`-Regex.
