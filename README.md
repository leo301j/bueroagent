# bueroagent — Büro-Agent für Handwerksbetriebe

Agentware 2026, Track **Inbox & Calendar**. Der Agent liest ein Test-Postfach, schreibt Angebote,
Terminvorschläge und Rückfragen und legt die Antworten im Test-Ausgang ab. Er läuft allein in einem
**Mandat** (`mandate.toml`). Jeder Schritt steht in einem **Trace mit Hash-Kette**. Ein **Kill Switch**
stoppt den Lauf, auch mitten in einem schreibenden Tool-Aufruf.

> Stand: Werkpaket 2, Freigaben + Replay (Fr 27.11.). Mock-Durchstich läuft, echter Modell-Lauf noch nicht verdrahtet
> (Zugangstest offen). Lizenz: noch nicht festgelegt.

## Start

Ohne Installation und ohne Netz (Python ab 3.11, nur Standardbibliothek):

```sh
PYTHONPATH=src python3 -m bueroagent.cli demo --lauf-id wp2-demo
PYTHONPATH=src python3 -m bueroagent.cli verify runs/wp2-demo --anker
PYTHONPATH=src python3 -m bueroagent.cli replay wp2-demo
PYTHONPATH=src python3 -m bueroagent.cli show runs/wp2-demo
```

Bei bereits eingerichteter uv-Umgebung stehen dieselben Befehle als Skripte bereit:

```sh
uv run demo                                        # MOCK: ohne Schlüssel, ohne Modell-Netz
uv run verify runs/<lauf-id> --anker               # Hash-Kette + Anker prüfen
uv run show runs/<lauf-id>                         # Ereignisse anzeigen (belegt nichts)
```

Eine Startzeit ist noch nicht gemessen und wird erst nach dem Fremdstart-Test hier eingetragen.

## Ablauf

Eingang → **Klassifizieren** (Modell wählt angebot / termin / rueckfrage / ablehnung) → **Planen und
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
  wortgleichen 8-Wort-Fragmente aus der Mail), sonst ersetzt ihn ein Standardtext.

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
Läufe vor diesem Werkpaket haben die erforderlichen Replay-Metadaten noch nicht.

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
| `src/bueroagent/` | `gate`, `herkunft`, `planner`, `runner`, `supervisor`, `killswitch`, `prozesse`, `trace`, `mandate`, `budget`, `replay`, `speicher` |
| `src/bueroagent/tools/` | Tools (eigene Prozesse) |
| `src/bueroagent/model/` | Modell-Adapter (`mock`; echte folgen) |
| `tests/` | Tests, Trap-Pack-Ergebnisse |

Alle Daten im Repo sind fiktiv. Alle Domains sind Test- oder Beispiel-Domains.
