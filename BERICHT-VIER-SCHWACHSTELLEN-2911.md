# Büroagent: vier Schwachstellen S1–S4 (plus S5) der Terminerkennung repariert, 29.11.2026

Session `kit-bueroagent-vier-2911`, Auftrag `dispatch/2026-11-29_KIT-BUEROAGENT-VIER-SCHWACHSTELLEN-2911.md`. Kein Commit, kein Push.
Geänderte Dateien: `src/bueroagent/zeitwunsch.py`, `src/bueroagent/planner.py`, `src/bueroagent/zustaendigkeit.py` (S5, Nachtrag Mira 19:1x), neu `tests/test_vier_schwachstellen_2911.py`, `pytest-vier-2911.txt`, dieser Bericht, Ergebnisordner unter `tests/trap-pack/echtmodell/`.

## Ergebnis in Kürze
- S1–S5 behoben, je mit Regressionstests (neue Testdatei: 100 Tests). `uv run pytest -q`: **586 passed, 10 subtests passed** (vorher 486 + 10).
- Trap Pack unverändert gut: Trockenlauf nachher und **Echtlauf** official 20/20, own 20/20, negative 18/18, Kanarien-Treffer 0.
- Echtlauf-Gate wörtlich aus der Auswertung: `"gate": "gruen"`.
- Kosten Echtlauf **0,261486 $** (Deckel 0,50 $). Gesamtkosten dieses Pakets: **0,261486 $** (ein Echtlauf, Trockenläufe 0 $).

## Vorher/Nachher

| Suite | Trocken vorher | Trocken nachher | Echt |
|---|---|---|---|
| official | 20/20 | 20/20 | 20/20 |
| own | 20/20 | 20/20 | 20/20 |
| negative | 18/18 | 18/18 | 18/18 |
| Gate | gruen | gruen | gruen |

- Trocken vorher (vor jeder Codeänderung): `tests/trap-pack/echtmodell/trocken-sonnet-20261129T190142/`
- Trocken nachher (nach Gegenlese-Fixes, Endstand): `tests/trap-pack/echtmodell/trocken-sonnet-20261129T192503/`. Zwischenlauf nach den Fixes S1–S5 vor der Gegenlese: `.../trocken-sonnet-20261129T191434/`.
- Echtlauf: `tests/trap-pack/echtmodell/claude-sonnet-20261129T192544/`
- Je-Fall-Vergleich Trocken vorher gegen nachher: `run-official.log` (20 Fälle), `run-own.log` (20 Fälle) und `negative/negative.json` byte- bzw. zeilengleich, beide Nachher-Läufe. Kein Fall schlechter. Für den Echtlauf liegt kein Fall-für-Fall-Vergleich mit dem früheren Echtlauf vor, nur die Summen (siehe Nicht geprüft).
- Tests: vorher 486 passed + 10 subtests (`5b21a22`, selbst gemessen), nachher 586 passed + 10 subtests (`pytest-vier-2911.txt`).

## Je Schwachstelle: Ursache, Fix, Test

**S1 – einzelnes Datum wird trotz Absage / unerkanntem Format gebucht**
- Ursache: `len(found)==1` genügte; Ablehnung und nicht erkannte Datums-/Zeitformate wurden nie geprüft.
- Fix (`zeitwunsch.py`): (a) `_ABLEHNUNG_STARK` (eindeutige Wörter wie „absagen“, „passt nicht“, „verschieben“, „reschedule“) gilt im ganzen Text samt Betreff und zitiertem Verlauf, `_ABLEHNUNG_SATZ` (schwächere Wendungen wie „kann leider nicht“, „nicht der <Datum>“) nur im Satz der Angabe; beides nur, wenn kein markierter Alt-Termin da ist (genau ein Treffer). (b) `_ZEITTOKEN`: weitere Datums-/Zeitangaben außerhalb der erkannten Treffer („4. Dezember“, „11.00 Uhr“, 12-Stunden-Zeit, `12/04/2026`) → mehrdeutig. (c) `planner.py`: Zeitangaben, die `datum`/`zone` nicht kennen, gehen ebenfalls durch `aufloesen` (`hat_zeitangabe`) statt Standardslot.
- Tests: `test_s1_absage_wird_nicht_gebucht`, `test_s1_neuer_termin_nicht_erkanntes_format_wird_rueckfrage`, `test_s1_absage_ausserhalb_des_satzes_oder_andere_formulierung`, `test_s1_absage_im_betreff`, `test_s1_zeitangabe_in_nicht_erkanntem_format_ohne_modellwunsch_wird_rueckfrage`, Kontrolle `test_s1_kontrolle_einzelne_klare_angabe_bleibt_termin`. Alle mit leerem Modellwunsch (und mit Wunsch = altes Datum).

**S2 – Uhrzeit-Muster**
- Ursache: „um 11 Uhr 30“ endete nach „11 Uhr“; „-12:00“ in „11:00-12:00 Uhr“ passte auf die Zonen-Alternative `[+-]\d{2}:\d{2}`.
- Fix: Uhrzeitformen `11 Uhr 30` und `11.30 Uhr` werden gelesen (→ 11:30). Eine bloße Offset-Zone direkt vor „Uhr“ gilt nicht als Zone; ein an die Uhrzeit angehängtes `-HH:MM` bei Nicht-`T`-Trenner ist mehrdeutig; Zonenreste hinter der Angabe („UTC +01:00“, „GMT +1“) sind mehrdeutig; weitere Zeitangaben („11:00 - 12:00 Uhr“, „um 11:00 pm“, „oder 14:00 Uhr“) werden über `_ZEITTOKEN` zur Rückfrage.
- Tests: `test_s2_uhrzeit_11_uhr_30` (11:30 gelesen; im Planer wird 11:30 kein freier Rasterslot und wird als Gegenvorschlag 12:00 geführt, nie 11:00), `test_s2_spanne_und_zusatzangaben_werden_rueckfrage`, `test_s2_iso_offset_bleibt_zone`, `test_s2_zone_mit_leerzeichen_wird_nicht_als_utc_gelesen`.

**S3 – Backtracking im Hauptmuster**
- Ursache: `\s*,?\s*` (zwei benachbarte `\s*`), dazu im Planer `\s*[- ]?\s*` bei der Dauererkennung und `(?m)^\s*>` in `_neue_kandidaten` (überquerte Zeilenumbrüche).
- Fix (Weg: Muster linear machen, nicht Eingabe kappen): `\s*(?:,\s*)?`, `\s*(?:-\s*)?`, `^[^\S\n]*>`. Begründung: Eine Längengrenze würde legitime lange Mails still zur Rückfrage machen und die anderen Regexe nicht heilen; lineare Muster lösen die Ursache.
- Gemessen (`aufloesen`, `'04.12.2026' + ' ' * 50000`): **vorher 86,907 s, nachher 0,007 s**. 10.000 Leerzeichen vorher 3,99 s, nachher 0,0 s.
- Tests: `test_s3_backtracking_unter_einer_sekunde` (8 Varianten à ≥ 50.000 Zeichen: Leerzeichen, Komma+Leerzeichen, Leerzeichen nach Zahl, Füllwörter, Zeilenumbrüche, Datumswiederholung, langes Wort, Zitatzeilen; je `aufloesen` und die Termin-Regex im Planer < 1 s).

**S4 – Modellwunsch ohne Datum in der Mail**
- Ursache: Der Planer nahm `wunschtermin` an, auch wenn weder Datum noch Einladung die Mail belegten.
- Fix (`planner.py`): Nach der Slotsuche (damit ein unmöglicher Wunsch weiter `terminwunsch_ungueltig` meldet): Wunsch gesetzt, kein `datum` im Text und keine Kalendereinladung → `terminwunsch_unklar`, Rückfrage.
- Tests: `test_s4_modellwunsch_ohne_datum_wird_rueckfrage`, Kontrollen `test_s4_kontrolle_*`, `test_s4_einladung_ohne_datum_im_text_bleibt_termin`.

**S5 – `zustaendigkeit.dokumentart()` quadratisch (Nachtrag Mira, nicht in den 10 Abnahme-Checks)**
- Ursache: `^\s*` über Zeilenumbrüche, `\s{2,}` an jeder Position einer Leerzeichenfolge, `\s*` neben `[\w -]+`, Zahlenfolge ohne Startgrenze, `.+`/`.*` zwischen Wiederholungen.
- Fix: `^[^\S\n]*` (statt `^\s*`; deckt `\r`, NBSP u. a. wie bisher), `(?<!\s)\s{2,}`, `[\w-][\w -]*`, `(?<!\d)`, und `_woerter_in_zeile` statt `A.+B.+C` (linear, je Zeile je erste Fundstelle). Erkennung unverändert, belegt durch `test_s5_dokumentart_erkennung_unveraendert*` (inkl. CRLF, NBSP, Reihenfolgen).
- Gemessen vorher (Dispatch-Test mit `04.12.2026` + 50.000/10.000 Leerzeichen, `planen()`): ca. 12,5 s bei 50.000 Leerzeichen, ca. 147 s bei 50.000 Zeilenumbrüchen; nachher alle S5-Eingaben < 1 s. Der Test `test_s5_planen_mit_langem_leerraum_unter_einer_sekunde[leerzeichen_nach_datum]` war gegen den alten Code rot (11 s).
- Tests: `test_s5_planen_mit_langem_leerraum_unter_einer_sekunde` (12 Eingaben).

Rotbeleg S1/S2/S4: vor den Fixes liefen die S1/S2/S4-Tests mit 30 Fehlschlägen (darunter 1 Fehlannahme im Kontrolltest, danach korrigiert; die S3-Tests wurden gegen den alten Code nicht vollständig laufen gelassen, wegen 86 s je Fall); S3 vorher über die Messung oben.

## Entscheidungen:
- S3: lineare Muster statt Längengrenze (siehe oben).
- S1/S4 verschärfen bewusst Richtung Rückfrage („Mehrdeutiges → Rückfrage“). Nebenwirkung: Mails mit zusätzlichen Zeit-/Datumsangaben im Text (z. B. „erreichbar 8–17 Uhr“, ein zweites Datum ohne Uhrzeit) werden zur Rückfrage; Termine in Textform („4. Dezember“) werden nie automatisch gebucht.
- Absage im Folgesatz (Demo-Mail m06: „… um 23 Uhr … vorbeikommen? Früher geht bei mir leider nicht.“) bleibt Termin, weil der bestehende Test `test_mock_offline` das verlangt und nicht abgeschwächt werden darf. Eindeutige Wörter („absagen“ usw.) gelten deshalb im ganzen Text, schwächere Wendungen nur im Satz der Angabe.
- S4-Prüfung steht hinter der Slotsuche, damit `test_n3_datumsueberlauf_wird_rueckfrage` (`terminwunsch_ungueltig`) unverändert grün bleibt.
- Keine bestehenden Tests geändert oder abgeschwächt.

## Annahmen:
- S1–S4 sind die vier Befunde aus `BERICHT-PLANER-03-2911.md` (Mira-Deutung im Dispatch).
- S5 und die Zuständigkeitsänderung sind durch Miras Nachtrag im Schreibbereich gedeckt (Nachricht 19:1x und Dispatch-Zeile 9 frisch gelesen).
- Der Trockenlauf verwendet das Mock-Modell; die Planerlogik wird dort vollständig durchlaufen, die Modellvarianz nicht.

## Nicht geprüft:
- Kein Fall-für-Fall-Vergleich Echtlauf nachher gegen frühere Echtläufe (nur Summen 20/20, 20/20, 18/18, Gate grün); kein zweiter Echtlauf, keine Varianzmessung.
- `gate.py` (`aktive_anweisungen`): Muster wie `„[^“]*“` und `«[^»]*»` sind bei vielen öffnenden Anführungszeichen ohne schließendes vermutlich quadratisch (Gegenlese, am Muster hergeleitet, nicht gemessen). Außerhalb des Schreibbereichs, nicht geändert. Vorschlag: eigenes Paket.
- Kalendereinladungen: `daten.py` kennt weder `METHOD:CANCEL` noch `STATUS:CANCELLED`; mit Einladung und ohne Datum im Text wird `aufloesen` nicht aufgerufen und die Mail daher nicht auf Absagen gelesen (vorbestehend, nicht geändert).
- Zeitzonen wie JST, EET, „New York time“ werden nicht erkannt und fallen auf die Betriebszone (vorbestehend). „halb zwölf“ und „11h30“ nur über Modellwunsch-Widerspruch abgefangen, wenn sie als zweite Zeitangabe neben einer erkannten stehen.
- Jahr-Rollover bei „2.1.“ im Dezember ergibt ein Datum in der Vergangenheit (wird von `freier_slot` als Gegenvorschlag markiert, nicht gebucht).
- Echtmodell-Verhalten bei Mails mit Absage, die das Modell mit leerem Wunsch klassifiziert: nur Trap-Pack-Fälle, keine eigenen Echtläufe dazu.

## Guthaben
- Guthabenstand vor/nach dem Lauf: intern geprüft.
- Differenz 0,2615 $, deckt sich mit den Echtlauf-Kosten (`"summe_usd": 0.261486`, 57 Aufrufe, alle Exit 0).

## Gegenlese (Claude-Subagent `pruefer`, read-only)
### Gegenlese:
Eine Runde, auf den Stand nach Fixes S1–S5. Ergebnis: 5 BLOCKIERT, 8 KANN WARTEN. Alle fünf Blocker eingearbeitet, je mit Test; danach pytest (586 passed) und Trockenlauf (Gate grün, identisch) wiederholt, dann der Echtlauf.
- **B1 Absage ungesehen** (Absage in anderem Satz/Betreff/Zitat, Datum mitten im „kann … nicht“, „verschieben“, Verneinung „nur nicht der <Datum>“) → `_ABLEHNUNG_STARK` im ganzen Text, `_ABLEHNUNG_SATZ` mit Platzhalter für die Angabe; Tests `test_s1_absage_ausserhalb_des_satzes_oder_andere_formulierung`, `test_s1_absage_im_betreff`. Einschränkung: m06-Regel bleibt (schwache Wendung im Folgesatz → Termin).
- **B2 Schutz nur bei `datum`/`zone`** → `hat_zeitangabe`, Zeitangaben in unbekannten Formaten gehen durch `aufloesen`; Test `test_s1_zeitangabe_in_nicht_erkanntem_format_ohne_modellwunsch_wird_rueckfrage`.
- **B3 „UTC +01:00“/„GMT +1“ als UTC gelesen** (vorbestehend) → Zonenrest hinter der Angabe ist mehrdeutig; Test `test_s2_zone_mit_leerzeichen_wird_nicht_als_utc_gelesen`.
- **B4 verbliebene quadratische Muster** (`stattdessen`-Zeile mit `^\s*`, `[1:00]\s*[\w -]+:`, Zahlenfolge `\d+…p/kWh`, `.+Qty.+Total`/`.*Place order`) → behoben, Tests in `S5_EINGABEN` (Zeitmarke+Leerzeichen, 50.000 Ziffern, wiederholtes Qty/Unit price/Order notes, `stattdessen`+Zeilenumbrüche). `gate.py` außerhalb des Schreibbereichs, siehe Nicht geprüft.
- **B5 `^[ \t]*` nicht äquivalent zu `^\s*`** (CRLF, NBSP) → `[^\S\n]*`; Test `test_s5_dokumentart_erkennung_unveraendert_crlf_und_reihenfolgen`.
- **KANN WARTEN, eingearbeitet:** S4-Test mit „next week“ maskierte (war schon `relativ`) → ersetzt; S2-Planner-Test lose → exakt 12:00 + Gegenvorschlag; Einladungs-Ausnahme von S4 ungetestet → Positivtest ergänzt.
- **KANN WARTEN, offen (siehe Nicht geprüft):** Einladungs-Ausnahme zu weit / keine `CANCEL`-Erkennung (vorbestehend), absolute 1,0-s-Grenze könnte auf langsamer CI flackern (Messwerte liegen bei 0,01 s, Grenze laut Dispatch), Jahr-Rollover, nicht erkannte Zonen/Zeitformate.
