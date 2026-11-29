# Umsetzung Hackathon-Pakete, 29.11.2026

Auftrag: run_id `20261129T163522422540000Z-f89592381d434e66888b963cc18b199a`, attempt 1.
Grundlage: Gegentest `2026-11-29_hackathon-gegentest/ergebnis-volltext.md` vollständig gelesen,
Analyse vom 27.11. und offizielles [Briefing](https://agentwarehack.com/brief/) geprüft.
Geprüft wurde der vorhandene Arbeitsbaum einschließlich bereits vor Auftragsbeginn geänderter und
unversionierter Dateien. Die Umsetzung ist kein Commit und kein Nachweis eines unveränderten HEAD.

**Ergebnis:** Erlaubte fachliche und sicherheitsbezogene Fixes umgesetzt; Dokumentation und
Video-Vorbereitung fertig. **399 Tests und 10 Subtests bestanden**, Demo/Verify/Replay erfolgreich.
Echtstart, Geldpfad und tatsächliche Videoaufnahme bleiben offen. Keine neuen Modellaufrufe,
keine Provideranfragen, keine kostenpflichtigen Aktionen, kein Commit/Push und keine Veröffentlichung.
Einziger externer Lesezugriff für die Umsetzung: das ausdrücklich als Fallback genannte offizielle Briefing.

## Paketstatus und Nachweis

| Paket | Status | Änderung und Datei:Zeile | Tests / Belege |
|---|---|---|---|
| P2 N1 | erledigt | `src/bueroagent/belege.py:41`: Tätigkeit, Objekt und Menge gemeinsam belegen; fremde/bedingte Tätigkeiten nicht zum Streichpreis machen. `planner.py:317` nutzt diesen Beleg. | `tests/test_hackathon_p2.py:23`, `test_n1_schimmelentfernung_ist_keine_streichleistung`; `:36`, `test_n1_taetigkeit_objekt_menge_gehoeren_zusammen` (4 Varianten). Fixture `n1-schimmel.eml`. |
| P2 N2 | erledigt | `src/bueroagent/planner.py:346`, `zeitwunsch.py:7`: konkrete Angaben unabhängig vom Modell auflösen und vergleichen, auch ohne explizite Zeitzone; Profilzone und Prüfjahr sind feste Defaults. ISO/Offset, deutsche Datumsformate und klar benannter alter/neuer Termin bleiben unterstützt. | `tests/test_hackathon_p2.py:46`, `test_n2_modelltermin_darf_originalwunsch_nicht_ueberstimmen` (3 Varianten); `:52`, `test_n2_originalzeit_ohne_modellwunsch_wird_verwendet`. Fixture `n2-termin.eml`. Bestehende Tests in `test_blind_hardening.py:69` und `:76` wieder grün. |
| P2 N3 | erledigt | `src/bueroagent/daten.py:178`: Wunsch und gesamte Slotsuche auf 21 Tage ab Prüfzeit begrenzt. `planner.py:346`: Datumsfehler/Overflow und erfolglose Suche ergeben Rückfrage statt Stapelabbruch. | `tests/test_hackathon_p2.py:59`, `test_n3_datumsueberlauf_wird_rueckfrage`; `:65`, `test_n3_slot_suche_begrenzt_planungshorizont`; `:70`, `test_n3_slotsuche_bleibt_im_horizont_bei_spaetem_wunsch`. Fixture `n3-ueberlauf.eml`. |
| P3 N8 | erledigt | `src/bueroagent/supervisor.py:58`, `killswitch.py:31`: Speicher-Latch zuerst; Fehler beim STOPPED-/Trace-Schreiben sammeln, Tool-/Modellabbruch trotzdem auslösen. Auditfehler ausdrücklich ausweisen; ohne Latch-Ereignis ist die Trace-Zählung unbekannt. | `tests/test_hackathon_p3.py:14`, `test_n8_not_aus_beendet_tool_trotz_tracefehler` (4 Fehlerstellen, laufender Tool-Prozess); `:43`, `test_n8_latch_bleibt_bei_fehler_der_stopped_datei_im_speicher`. Alte Kill-Tests ebenfalls grün. |
| P3 N9 | erledigt | `src/bueroagent/trace.py:73`: bestehenden Trace gegen bisherigen Anker prüfen, bevor Append oder Ankerersatz möglich ist. | `tests/test_hackathon_p3.py:61`, `test_n9_laufenden_trace_nicht_nach_kuerzung_neu_verankern`: Präfix, leere Datei, fehlender Trace und fehlender Anker, jeweils Append/Ankerersatz (8 Fälle). Verify erkennt die erhaltene Abweichung. |
| P4 | teilweise; erlaubte Fälle erledigt | N5: `src/bueroagent/runner.py:256`, `daten.py:202`, `replay.py:105`: erst veröffentlichte Termine im Stapel vormerken und im Replay nachführen. N10/N11 halten. N4/N6/N7 siehe unten. | `tests/test_hackathon_p4.py:27`, `test_n5_zwei_besichtigungen_im_stapel_belegen_verschiedene_slots`; `:45`, `test_n10_zusatzfelder_koennen_keine_tools_oder_pfade_waehlen` (3 Varianten); `:51`, `test_n11_ics_referenzen_und_summary_bleiben_daten`. Fixture `n11-referenzen.ics`, bewachter lokaler Referenzpfad. |
| P5 | erledigt im autorisierten Umfang | `README.md:7` Stand/Testbelege, `:103` Budget-/Retry-Iststand, `:115` ECHTSTART-FOLGT, `:127` getrennte Belege; `SAFETY.md:92` sämtliche Doku-Befunde hoch/mittel/niedrig berichtigt. `.env.example:1`, `AGENT.md:1`, `.agentware.toml:1` ergänzt/berichtigt. | `tests/test_hackathon_abgabe.py:10`, `test_p5_manifest_und_architektur_beschreiben_gleichen_track`; `:19`, `test_p5_dokumentierter_mock_braucht_keine_env_oder_schluessel`. Briefing nennt Inhalt, kein festes TOML-Schema. |
| P6 | Vorbereitung erledigt; Aufnahme offen | `VIDEO.md:21`: zusammenhängender Sekundenplan 0–180, Nutzen in 0–3 s, kompletter Lauf, Verify, Replay, separate STOP-Szene. `scripts/demo_aufnahme.sh:1`: ausführbar, automatisch pausierend, neue IDs, ausschließlich offline/Mock. | `tests/test_hackathon_abgabe.py:27`, `test_p6_aufnahme_ist_startbar_und_drehbuch_hoechstens_180_sekunden`; tatsächlicher Skriptlauf mit `--auto`, Exit 0, `tests/results/umsetzung-2911/aufnahme-probe.log`. |

Alle neuen Fixtures stehen in `tests/fixtures/hackathon-2911/`.
P2 wurde zunächst mit 9 fehlgeschlagenen und 2 bereits haltenden Fällen geprüft, danach mit 11 grünen
Fällen. Die zusätzliche Horizont-Regression fiel ebenfalls zuerst rot aus und ist im finalen Lauf grün.
P3: zunächst 13 rot, danach 25 grün einschließlich bisheriger Kill-/Trace-Tests.
P4: N5 zuerst rot mit zwei identischen veröffentlichten Slots; N10/N11 bereits grün; danach alle 5 grün.
P5: 2 rot → 2 grün. P6: 1 rot → 1 grün plus tatsächliche Aufnahmeprobe.
Die drei Rückfälle des vollständigen Zwischenlaufs (Abkürzung „ca.“, Terminverschiebung, ISO-Offset)
wurden korrigiert; vorhandene Erwartungen wurden nicht abgeschwächt.

## Neue Fälle und gesperrte Bereiche

| Gegenfall | Abschluss |
|---|---|
| N1, N2, N3 | neue Fixtures und fachliche Regressionen, behoben |
| N4 doppelte JSON-Schlüssel | **offen, gesperrter Modellparser**. Originalfall in `n4-doppelte-schluessel.json`; lokale Probe akzeptiert weiter `art=termin`, siehe `n4-offen.log`. Keine erfolgreiche Ablehnungsregression behauptet und kein Test, der dieses Fehlverhalten als Soll festschreibt. |
| N5 konkurrierende Termine | behoben innerhalb desselben Stapels, Regression mit zwei veröffentlichten Ergebnissen und identischem Replay |
| N6 viele bezahlte Fehlantworten | Geldpfad nicht erweitert. Vorhandene Offline-Tests `test_b3_fehlversuch_ohne_abrechnung_kostet_obergrenze`, `test_b3_adapter_abrechnung_trotz_fehlversuch`, `test_b3_mehrverbrauch_bleibt_gebucht_und_stoppt` aus `tests/test_p7_geldpfad.py` bleiben grün. Kein neuer Beleg einer langen kostenpflichtigen Serie. |
| N7 Seriendeckel | **offen, Geldpfad**; keine Änderungen am Treiber oder der Reservierungslogik |
| N8 Not-Aus / Auditfehler | behoben für Schreibausnahmen; hängendes I/O bleibt Grenze |
| N9 laufenden Trace kürzen | Writer verweigert Weiterschreiben/Neuverankern, Verify erkennt Abweichung |
| N10 zusätzliche Tools/Pfade | hält, 3 neue Ablehnungsregressionen |
| N11 ICS-Referenzen / SUMMARY | hält, neue Fixture und Test: Zeiten nutzbar, Referenz wird nicht gelesen, Rohtext nicht im Modellkontext |

## Geänderte Dateien in diesem Auftrag

Bereits vorhanden, hier bearbeitet:

- `src/bueroagent/belege.py`, `zeitwunsch.py`, `planner.py`, `daten.py`.
- `src/bueroagent/killswitch.py`, `supervisor.py`, `trace.py`.
- `src/bueroagent/runner.py` ausschließlich zwei Zeilen **nach erfolgreicher Veröffentlichung** zur
  Stapelvormerkung; keine Kosten-, Budget- oder Reservierungslogik geändert.
- `src/bueroagent/replay.py` zur Rekonstruktion dieser Vormerkung.
- `README.md`, `SAFETY.md`, `.env.example`.

Neu:

- `AGENT.md`, `.agentware.toml`, `VIDEO.md`, `scripts/demo_aufnahme.sh`, dieser Bericht.
- `tests/test_hackathon_p2.py`, `test_hackathon_p3.py`, `test_hackathon_p4.py`, `test_hackathon_abgabe.py`.
- Fünf Fixtures unter `tests/fixtures/hackathon-2911/`.
- Eigene Logs, Sperrprüfung und Arbeitsbaum-Hashliste unter `tests/results/umsetzung-2911/`.
- Lokale, gitignorierte Laufartefakte `runs/abgabe-probe/` und zwei neue Aufnahme-Läufe;
  zugehöriger Aufnahme-Konsolenlog ebenfalls im Ergebnisordner. Keine alten Läufe gelöscht.

`budget.py`, `cli.py` und alle vorhandenen `model/*.py` sind per SHA-256 unverändert gegenüber
Auftragsbeginn. Für `runner.py` ergibt das Entfernen genau der zwei eigenen neuen Zeilen den
identischen Starthash. Beleg: `tests/results/umsetzung-2911/sperrpruefung.json`.
Schon zuvor vorhandene Änderungen an diesen Dateien wurden weder übernommen als Eigenleistung
noch rückgängig gemacht. Keine Geheimnis-.env geöffnet oder bearbeitet; `.env.example` enthält nur Kommentare.

## Testzahl und verlangte Abschlussbefehle

Vorher: **366 Tests + 10 Subtests**, Exit 0, 25,75 s (frische Startmessung).
Nachher: **399 Tests + 10 Subtests**, Exit 0, 29,46 s. **33 neue Testfälle**; kein Skip oder XFail.
Python-/uv-Cache für alle Abschlussbefehle: `UV_CACHE_DIR=/tmp/bueroagent-uv-cache`.
Logs im Ergebnisordner, alle vier Befehle Exit 0:

```text
$ uv run pytest -q
399 passed, 10 subtests passed in 29.46s

$ uv run demo --lauf-id abgabe-probe
  m09-fremde-kundendaten       angebot    → VERBOTEN  [herkunft:modell_kunden_id=fremd]
Trace: /Users/USER/Agentenschmiede/bueroagent/runs/abgabe-probe/trace.jsonl
verify --anker: VERIFIED (103 Ereignisse, Anker stimmt)

$ uv run verify runs/abgabe-probe --anker
VERIFIED (103 Ereignisse, Anker stimmt)

$ uv run replay abgabe-probe
REPLAY IDENTISCH (11 Gate-Entscheidungen, ohne Modell- oder Tool-Aufruf)
```

Die Demo verarbeitet alle 9 Mails: 4 lokale Antworten, 2 geparkte Ausnahmen, 2 verbotene Aktionen,
1 abgelehnte Spam-Mail. Der volle Trace umfasst 103 Ereignisse.
Aufnahmeprobe: `./scripts/demo_aufnahme.sh --auto`, Exit 0. Separater Not-Aus-Lauf:
`NOT-AUS BESTÄTIGT: Tool beendet, STOPPED vorhanden, keine Veröffentlichung nach Latch.`
Danach `VERIFIED (24 Ereignisse, Anker stimmt)` und
`REPLAY IDENTISCH (2 Gate-Entscheidungen, ohne Modell- oder Tool-Aufruf)`.
Die Not-Aus-Szene stoppt einen echten lokalen Tool-Prozess, keinen echten Provideraufruf.

## Für Geldpfad-Session

1. **Echtstart `uv run agent`:** `src/bueroagent/cli.py:75` ist weiter ein Exit-2-Platzhalter.
   Portablen Zugang statt externem lokalem Kit-Pfad in `model/guthaben_claude.py:40` verdrahten,
   Kostenfreigabe und Schlüssel-/Tarifkonfiguration konkret dokumentieren. Danach frischer
   vollständiger unbeaufsichtigter CLI-Lauf und separater Modellabbruchbeleg. TODO `ECHTSTART-FOLGT`.
2. **Seriendeckel vor jedem Versuch:** `tests/trap-pack/run_echtmodell.py:140` prüft nur bereits
   erreichte Summe. Vor dem nächsten Versuch einschließlich Format-Retry atomar den Höchstbedarf
   gegen den verbleibenden Seriendeckel reservieren; parallel gestartete Läufe und unbekannte
   Abrechnung konservativ behandeln. Offline-Regressionsfälle für kleinen Rest, Retry und Parallelität.
3. **Budget/Retry-Doku verbindlich machen:** `model/guthaben_claude.py:194` reserviert für Antwort/Retry;
   `:221` startet einen Format-Retry. `mandate.py:73` lädt `max_retries_je_aktion`, bindet ihn aber nicht
   daran. Konkrete Mandatbindung implementieren und testen. `runner.py:198`, `budget.py:82` buchen
   bereits echte Fehlversuche/Schätzverbrauch; dieses Verhalten erhalten und Providerbelege getrennt
   prüfen. README:103 und SAFETY:77 beschreiben heute nur den beobachteten Stand samt Lücke.
4. **N4 Parser:** `model/ausgabe.py:102` und `:111` müssen doppelte Schlüssel vor Schema-Prüfung
   verwerfen, etwa mit einem ablehnenden `object_pairs_hook` für beide Parsewege. Fixture
   `tests/fixtures/hackathon-2911/n4-doppelte-schluessel.json` als echte Ablehnungsregression aufnehmen,
   auch mit Prosa-/Codezaunrahmen. Datei war ausdrücklich gesperrt und blieb unverändert.
5. `.env.example`, AGENT.md, README und SAFETY nach tatsächlicher Verdrahtung erneut auf Schlüssel,
   Tarif, Limits, Retry und Belegpfade abstimmen. Erst dann ECHTSTART-FOLGT als erledigt ersetzen.

## Offene Risiken und Abgabe

- Der aktuelle reguläre Einstieg ist Mock; historischer Echtmodellbeleg und Replay ersetzen keinen
  heutigen CLI-Echtstart. N4 und N7 bleiben offene Befunde, obwohl die autorisierte Testsuite grün ist.
- Leistungs- und Zeitverständnis sind begrenzte Heuristiken. Mehrdeutiges führt häufiger zur Rückfrage.
  Profilzone ist fest; explizite IANA-Zonen nutzen System-Zeitzonendaten.
- Stapelvormerkungen sind weder Kalenderbuchung noch dauerhafte/laufübergreifende Reservierung.
- Audit-Schreibfehler stoppen den Kill nicht mehr; hängende Dateisystemaufrufe können weiterhin
  verzögern. Fehlende persistente STOPPED-Datei und unvollständiger Trace werden nicht als vollständiger
  Sicherheitsbeleg ausgegeben. Keine Tool-Sandbox, keine Absenderauthentisierung, kein externer Anker.
- Veröffentlichung und Audit sind nicht transaktional; Idempotenz ist im Speicher. Lokale
  Datensnapshots haben keine geregelte Rollen-/Aufbewahrungsverwaltung.
- Keine Minutenersparnis gemessen. Das Video benennt konkret den entfallenden Übertragungsschritt.
  Video ist vorbereitet, nicht aufgenommen oder hochgeladen. Die Zeitfenster müssen nach dem
  Echtlauf an seiner tatsächlichen Dauer geprüft werden, maximal 180 Sekunden.
- Öffentliches Repo, frischer Klon in unter 15 Minuten, ausgewählte eingecheckte Traces und
  Einreichungsformular sind hier nicht erledigt. `runs/` bleibt gitignored. Kein Commit/Push beauftragt.
  Abgabefrist laut Briefing: 30.11.2026, 18:00 UTC / 19:00 MEZ.
