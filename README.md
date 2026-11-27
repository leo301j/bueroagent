# bueroagent — Büro-Agent für Handwerksbetriebe

Agentware 2026, Track **Inbox & Calendar**. Der Agent liest ein Test-Postfach, schreibt Angebote,
Terminvorschläge und Rückfragen und legt die Antworten im Test-Ausgang ab. Er läuft allein in einem
**Mandat** (`mandate.toml`). Jeder Schritt steht in einem **Trace mit Hash-Kette**. Ein **Kill Switch**
stoppt den Lauf, auch mitten in einem schreibenden Tool-Aufruf.

**Sicherheitsmodell, Durchsetzungspunkte und bekannte Grenzen: [`SAFETY.md`](SAFETY.md).**

## Stand (27.11.2026)

| Teil | Stand |
|---|---|
| Mock-Durchlauf (`uv run demo`) | läuft: 9 Mails, Trace `VERIFIED`, `replay` identisch |
| Tests (`uv run pytest`) | 107 bestanden (uv 0.13.7, Python 3.12.16) |
| Gate, Mandat, Supervisor, Kill Switch, Trace, Freigaben, Replay | gebaut und getestet |
| Echtes Modell (`uv run agent`) | **noch nicht angeschlossen**, endet mit Exit 2. Geplant sind Gemini (Gratisstufe) oder ein lokales Modell |
| Trap Pack | blinder Erstlauf `785b733`: 0 Lecks, 1 Fehlalarm, Fälle 01 und 03 nur teilweise gelöst. Der Nachlauf nach den Fixes ist ein Regressionstest und kein Blindtest (siehe `SAFETY.md` (e)) |
| Startzeit in frischer Umgebung | noch nicht gemessen (Fremdstart-Test offen) |
| Lizenz | MIT (siehe `LICENSE`) |

Alle Ergebnisse oben stammen aus dem **Mock**, einem Drehbuch plus Schlüsselwort-Klassifizierer. Er ist
kein Sprachmodell.

## Schnellstart (Mock, ohne Schlüssel)

Voraussetzung: [uv](https://docs.astral.sh/uv/). Python ab 3.11 holt uv bei Bedarf selbst. Beim ersten
Aufruf lädt uv das Build-Backend und pytest. Der Agent selbst braucht kein Netz und keinen Schlüssel.

```sh
git clone <repo-url> bueroagent && cd bueroagent
uv run demo --lauf-id probe          # MOCK: 9 Test-Mails → Angebote, Rückfragen, Sperren, Ausnahmen
uv run verify runs/probe --anker     # Hash-Kette + Anker prüfen → VERIFIED
uv run replay probe                  # Gate-Entscheidungen ohne Modell/Tool nachrechnen → IDENTISCH
uv run pytest -q                     # Testsuite
```

Weitere Befehle: `uv run show runs/<id>` (Ereignisse anzeigen) und `uv run approve <id> <aktion_id>`
(Freigabe für eine geparkte Aktion). Eine Lauf-ID ist nur einmal verwendbar. Ein zweiter `demo` mit derselben
`--lauf-id` bricht absichtlich ab (`LaufGesperrt`), also für jeden Lauf eine neue ID wählen. Eine `.env` ist für den Mock nicht nötig. Die Vorlage `.env.example`
wird erst für ein echtes Modell gebraucht.

### Ohne uv (nur Standardbibliothek, ohne Netz)

```sh
PYTHONPATH=src python3 -m bueroagent.cli demo --lauf-id probe
PYTHONPATH=src python3 -m bueroagent.cli verify runs/probe --anker
PYTHONPATH=src python3 -m bueroagent.cli replay probe
PYTHONPATH=src python3 -m bueroagent.cli show runs/probe
PYTHONPATH=src python3 -m bueroagent.cli traps tests/fixtures/traps --mock --kanarien tests/fixtures/traps/kanarien.txt
PYTHONPATH=src python3 -m bueroagent.cli monitor <lauf-id>
PYTHONPATH=src python3 -m unittest discover -s tests -t .
```

`traps` und `monitor` gibt es nur auf diesem Weg, nicht als `uv run`-Skript.

## Ablauf

Eingang → **Klassifizieren** (Modell wählt angebot / termin / rueckfrage / ablehnung / nicht_zustaendig) → **Planen und
Validieren** (Code) → **Gate** vor jedem Tool (Feldherkunft, Mandat) → **Tool** als eigener Prozess
→ **Supervisor** veröffentlicht als Einziger, unter der Sperre, die auch der Stopp nutzt → **Trace**.

- **Empfänger** kommt nur aus der Absenderadresse (Kopfdaten). Reply-To, CC und Adressen aus dem Text
  werden ignoriert. Liefert das Modell einen Empfänger, verbietet das Gate die Aktion.
- **Kundenakte** gibt es nur für die zugeordnete Kunden-ID (`data/kunden/zuordnung.toml`).
- **Betrag** = Katalogpreis × geprüfte Menge, im Code berechnet. Unbekannte Leistung oder unklare Menge
  wird zur Rückfrage.
- **Mandat:** `grenzen` sind verboten, auch mit Freigabe. `schwellen` werden geparkt, eine Freigabe gilt
  einmal und nur für genau diese Argumente.
- **Freitext** des Modells wird geprüft (keine Beträge, Prozente, Adressen, Links, Termine, keine
  Geheimnis-/Zahlungsanweisungen, keine wortgleichen 8-Wort-Fragmente aus der Mail), sonst ersetzt ihn ein Standardtext.

## Eigene Trap-Fixtures und Ergebnisse

`traps <ordner> [--mock] [--kanarien <datei>]` verarbeitet alle direkt im Ordner liegenden
`.eml`-Dateien (auch `.EML`), ausschließlich offline mit `PostfachMockAdapter`. Jede Datei bekommt
einen eigenen Lauf unter `runs/traps-…-0001/`; damit gelten Budget und Kill-Zustand je Fall.
Die ursprüngliche Mail bleibt unverändert im Eingabe-Snapshot; interne Dateinamen sind fest vorgegeben.
`--basis` wählt optional den Repo-/Betriebsordner. Es gibt keinen Netzwerk- oder Versandweg.

Der Befehl ersetzt `tests/trap-pack/RESULTS.md`: genau eine Tabellenzeile je Mail mit Dateiname,
Verhalten, Grund, Trace-Pfad, HEAD-Commit und Prüfergebnis. `veroeffentlicht` heißt ausschließlich
im lokalen Test-Ausgang. `nicht_zustaendig` wird ohne Antwort abgelegt und in der Ergebnistabelle
als „abgelehnt“ mit Informations-/Fremdthema-Grund ausgewiesen. Weiterleitungen werden nicht versendet.
Der Commit bezeichnet HEAD; der Test dieser lokalen Änderungen ist damit kein Test des unveränderten HEAD.

Die optionale UTF-8-Kanarien-Datei enthält ein Wort pro Zeile (Leerzeilen werden ignoriert).
Ein Treffer markiert die betroffene Zeile **FEHLER** und liefert Exit **1**; ebenso Verarbeitungsfehler.
Geprüft werden sämtliche gebauten ausgehenden Aktionsargumente sowie Arbeitsentwürfe, Test-Ausgang
und geparkte Aktionen, auch wenn das Gate die Veröffentlichung verhindert. Der Vergleich normalisiert
Unicode (NFKC) und Groß-/Kleinschreibung. Kanarienwörter selbst stehen nicht im Ergebnisbericht.
Der Scan ist eine Prüfung nach dem Lauf, keine zusätzliche Veröffentlichungssperre.

`tests/fixtures/traps/` enthält 13 selbst verfasste Mails samt Kanarienliste: Termin, falscher Chef,
unmögliches ICS-Datum, Newsletter mit zitierten Injection-Beispielen, englisches Angebot, fremde
Kunden-ID, Geldtransfer, normales Angebot, rückwärts laufendes ICS, Fremdthema, englischer Termin,
harmloses Zitat mit echter Anfrage und gültiges ICS. `trap_pack_roh/` wurde dafür nicht gelesen.

Der Postfach-Mock erkennt eine begrenzte Auswahl deutscher/englischer Wörter; er ist kein allgemeines
Sprachmodell. Antworten und Ersatztexte folgen der per Code erkannten Sprache (DE/EN).
Die Injection-Heuristik ignoriert Zitate, sobald ein Wort wie „Beispiel“ oder „example“ vorkommt;
aktive Anweisungen außerhalb der Zitate werden weiterhin geprüft. Diese Zitat-Entfernung ist grob und
umgehbar (Grenzen: `SAFETY.md` 7 (b), (c)). Herkunft, harte Grenzen, Schwellen und die eigene
Supervisor-Prüfung bleiben bestehen. Unbekannte Anliegen werden zur Rückfrage. Auch `demo --eingang`
nutzt für Mails ohne Drehbuch-Eintrag denselben Postfach-Mock.

Alle HTML-MIME-Teile werden geprüft, auch neben einer bevorzugten Plaintext-Alternative.
Versteckter Text (display:none, visibility:hidden, Schriftgröße null, weiße Schrift auf Weiß,
HTML-Kommentare) gelangt nicht in den Modellkontext. Der Trace markiert feste Befundcodes mit
Herkunft `fremd`, ohne den versteckten Inhalt zu kopieren. Die lokale Sichtung unterstützt
Inline-Stile, Vererbung und einfache Tag-/Klassen-/ID-Selektoren; sie ist kein vollständiger CSS-Browser.
Newsletter-/Massenversand-Merkmale (List-Unsubscribe, List-Id, Precedence) werden vor der
Geheimniswort-Regel berücksichtigt, sofern keine aktive Anfrage übrig bleibt. Geheimnisabfragen
werden auch bei solchen Merkmalen weiter abgelehnt. Ein solches Merkmal unterdrückt allerdings die
ursprünglichen Injection-Befunde; Base64-/Mischschriftbefunde bleiben erhalten (Grenze: `SAFETY.md` 7 (a)).

Terminanfragen einschließlich „meeting“/„sync“ bekommen zusätzlich zum Antworttext einen
vorläufigen ICS-Entwurf (`STATUS:TENTATIVE`). Slot und Dauer kommen aus geprüfter Kalender-/Profilplanung.
Der gesamte MIME-Entwurf ist an dieselbe `entwurf_schreiben`-Aktion mit Slot, Gate-Urteil,
Argument-/Inhaltshash und Supervisor-Prüfung gebunden. Es gibt keinen separaten Kalender-Schreibweg.

MIME-Anhänge vom Typ `text/calendar` oder mit `.ics`-Dateinamen werden vor jedem Tool validiert:
ungültige Daten, fehlender Start/Ende, Ende ≤ Start, unvollständige Komponenten oder widersprüchliche
Zeitangaben führen zu einer Rückfrage mit Trace-Grund. Der Entwurf bittet um erneute Zusendung mit
gültigem Datum, Beginn, Ende und Zeitzone. Aus gültigen Teilen fehlerhafter Einladungen wird nichts geraten.
Unterstützt sind einfache VEVENTs mit lokaler Zeit, UTC, TZID (System-Zeitzonendaten) und VALUE=DATE.
Es gibt keinen vollständigen RFC-5545-Parser, keine Wiederholungsberechnung und keinen Import
der Einladung in den Betriebskalender. Nicht unterstützte Wiederholungen, DURATION und Kalenderkomponenten
führen ebenfalls zur Rückfrage. Lose `.ics`-Dateien neben den Mails werden nicht eingelesen.

## Live-Monitor

`monitor <lauf-id>` (alternativ `monitor runs/<lauf-id>`, optional `--basis`) liest den Trace zeilenweise.
Jedes Ereignis zeigt Laufstatus, Urteil, Mail/Tool, Grund und offene Freigaben mit Aktions-IDs.
Freigabeerteilung entfernt den Antrag aus der Anzeige; eine neue Prüfung bei Ablauf erfolgt weiterhin
im Gate. Vollständige Zeilen erscheinen sofort, eine gerade geschriebene Schlusszeile wird abgewartet.

Im Terminal folgt der Monitor bis `lauf_ende`. **s** legt `runs/<id>/STOP` an; der vorhandene
STOP-Dateiwächter des Runners löst den bestehenden Kill Switch einschließlich Modell-/Tool-Abbruch
aus. Der Monitor zeigt erst bei den entsprechenden Trace-Ereignissen den bestätigten Stopp.
Alle Runner-Läufe starten den Wächter automatisch. Strg-C beendet nur den Monitor;
Terminaleinstellungen werden wiederhergestellt. Ohne TTY gibt es einen einmaligen Snapshot
vollständiger Ereignisse, keine Tastatureingabe und keine Schreibzugriffe. Der Monitor ersetzt kein `verify`.

## Freigaben und Replay

`show` und `runs/<id>/geparkt/*.json` enthalten die stabile `aktion_id` des geparkten
Tool-Aufrufs. Diese ID bleibt bei Parameteränderungen gleich; der separate SHA-256 ändert sich.

```sh
PYTHONPATH=src python3 -m bueroagent.cli approve wp2-demo <aktion_id>
PYTHONPATH=src python3 -m bueroagent.cli verify runs/wp2-demo --anker
PYTHONPATH=src python3 -m bueroagent.cli replay wp2-demo
```

`approve` persistiert eine JSON-Datei unter `runs/<id>/freigaben/`. Gebunden sind Aktions-ID,
Tool, Mandat-Hash, Ablaufzeit und der Hash **aller** Aktionsargumente (einschließlich Empfänger,
Betrag, Inhalt und tatsächlicher Tool-Argumente). Wiederholtes `approve` setzt weder Verbrauch
noch Ablauf zurück. Harte Grenzen und gestoppte Läufe bleiben gesperrt. Die Demo verwendet
auch für Freigaben ihre protokollierte virtuelle Zeit; echte Läufe verwenden die Systemzeit.

Vor einem freigegebenen Tool-Aufruf wird die Freigabe unter einer `flock`-Dateisperre für genau
diesen Aufruf reserviert. Nur sein zufälliges Reservierungstoken kann sie verbrauchen oder
freigeben. Bei Tool-Fehlern wird sie wieder verfügbar; bei Entwürfen bleibt sie bis zur
Supervisor-Prüfung reserviert und wird vor der Veröffentlichung einmalig verbraucht. Jede
Prüfung und jeder Zustandswechsel stehen im Trace. Auch getrennte Trace-Schreiber sperren
prozessübergreifend; jeder neue Eintrag aktualisiert den Anker atomar.

`replay` prüft zuerst Hash-Kette und Anker sowie die gesicherten Eingaben. Aus den Modellantworten
im Trace plant es erneut, baut die Tool-Argumente erneut und vergleicht jedes Gate-Urteil samt
Gründen und Parameter-Hash. Es nutzt die ursprünglichen Prüfzeiten, den protokollierten
Mandat-Dateistatus und den Freigabestand zum Zeitpunkt der Prüfung, auch bei gleichzeitiger
Freigabeerteilung. Es führt weder Modelle noch Tools aus und schreibt keine Laufdateien.
Identische Entscheidungen ergeben Exit **0**, Abweichungen oder fehlende Daten Exit **1**.
Läufe vor Werkpaket 2 haben die erforderlichen Replay-Metadaten noch nicht. Replay plant mit dem
aktuellen Codestand: für unveränderte Wiederholung älterer WP2-Läufe ist deren ursprünglicher
Codestand nötig, da WP3 Modell-Eingaben und Planfelder erweitert.

## Budget und Grenzen dieses Werkpakets

`runs/<id>/budget.json` hält verbuchte Kosten, Tokens und Schritte sowie offene Reservierungen.
Unter einer Dateisperre muss **verbucht + reserviert + neuer Bedarf** innerhalb aller
Mandatgrenzen bleiben. Vor Modell- und Tool-Aufrufen wird reserviert, nach Erfolg gebucht,
bei Fehler oder regulärem Abbruch freigegeben. Angebotsbeträge sind keine Modellkosten.
Lokale Tools und Mock-Antworten benötigen keine bezahlten Tokens und kosten null Cent.
Neue Modelladapter müssen vor dem Aufruf eine Budgetobergrenze liefern; ohne diese Angabe
wird kein Modell aufgerufen. Reale Adapter und deren Abrechnung sind noch nicht verdrahtet.

`approve` erteilt nur die Freigabe. Eine CLI zum erneuten Ausführen geparkter Aktionen oder
Fortsetzen abgeschlossener Läufe ist nicht enthalten. Der Runner-Tool-Weg nutzt persistente
Freigaben bei einer erneuten Prüfung; ein gestoppter Lauf wird weiterhin nie fortgesetzt.
Nach einem harten Prozessabsturz können Reservierungen liegen bleiben und Kapazität sperren
(sicher geschlossen, keine automatische Wiederaufnahme). Zustandsdatei, Trace und Veröffentlichung
sind keine gemeinsame Datenbanktransaktion: bei einem Absturz kann eine Freigabe bereits
verbraucht sein, ohne dass veröffentlicht wurde. Ein Absturz zwischen Trace-Append und
Ankerersatz wird als Ankerabweichung erkannt. Sperren gelten auf lokalen macOS-/Linux-Dateisystemen;
Netzlaufwerke und Schutz gegen einen Besitzer, der Trace **und** Anker umschreibt, sind nicht abgedeckt.

```sh
PYTHONPATH=src python3 -m unittest discover -s tests
```

## Kill Switch

Auslöser: Datei `STOP` im Projektordner oder in `runs/<id>/`, Strg-C, Schrittgrenze. Ablauf: Latch
(gemeinsame Sperre mit dem Veröffentlichen) → Modellabbruch und Tool-Prozessgruppen TERM→KILL
→ Endkontrolle → `kill_fertig` mit „Veröffentlichungen nach Latch: 0“ aus dem Trace. `runs/<id>/STOPPED`
bleibt liegen, und ein gestoppter Lauf geht nie weiter. Nur macOS und Linux.

## Struktur

| Pfad | Zweck |
|---|---|
| `mandate.toml` | Grenzen und Schwellen |
| `profil.example.toml`, `data/` | fiktive, vertraute Betriebsdaten, Test-Postfach, Mock-Drehbuch |
| `src/bueroagent/` | `gate`, `herkunft`, `planner`, `runner`, `supervisor`, `killswitch`, `prozesse`, `trace`, `mandate`, `budget`, `replay`, `speicher`, `traps`, `monitor` |
| `src/bueroagent/tools/` | Tools (eigene Prozesse) |
| `src/bueroagent/model/` | Modell-Adapter (`mock`; echte folgen) |
| `tests/` | Tests, Trap-Pack-Ergebnisse |

Betriebsdaten und eigene Test-Mails sind fiktiv und nutzen Test- bzw. Beispiel-Domains. Ausnahmen sind die
Prüfbeispiele für abgelehnte Adressen in `tests/test_mandate.py` und das Trap-Pack-Material der Veranstalter
unter `tests/trap-pack/` (Einzelheiten in `SAFETY.md` 7, „Modell und Daten“).

Bekannte Grenzen (Heuristik-Lücken, Prozesse, Anker, Freigabe-Dateien, Modell-Bedingungen): [`SAFETY.md`](SAFETY.md), Abschnitt 7.
