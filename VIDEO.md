# Video — Aufnahmeplan für den Betreiber, maximal 180 Sekunden

**Fassung 30.11.: englische Sprecherstimme, Echtlauf; Terminalbild aus asciicast-Aufnahme des Laufs neu
gerendert (kein Bildschirmmitschnitt); Drehbuch unten historisch.** Video: VIDEO_LINK_EINSETZEN (150,8 s).

The new video runs (`video-en-3011a`, `video-en-3011-stop`) and stability series 2 ran on code `7054250`; the final code `e75f073` only adds a stricter negation check to the narrow m06 correction — replaying all 40 series-2 runs and the video runs on it gives REPLAY IDENTISCH.

Gezeigt werden der Echtlauf `echt-video-3011a` (Claude Sonnet, 9 Mails, 19,6 s in Echtzeit, 0,0386 $) mit
`verify --anker` (VERIFIED, 112 Ereignisse) und `replay` (REPLAY IDENTISCH) desselben Laufs sowie als getrennter
Lauf die Not-Aus-Szene `echt-video-3011-stopp` (STOP-Datei während des dritten Modellaufrufs, Exit 3,
0 Veröffentlichungen nach Latch). Einzige Änderung am Terminalbild: der Benutzerpfad ist abgedeckt. Untertitel und Karten
englisch, Terminal und Mails deutsch.

Historisches Drehbuch, Stand 29.11.2026: Die folgende lokale Probe ist ausdrücklich Mock.
Der vollständige unbeaufsichtigte Echtlauf ist seit 29.11. möglich (`uv run agent`, 9 Mails in 21,5 s,
Beleg `BERICHT-GELDPFAD-2911.md`); für die Aufnahme ersetzt er den Mock-Block (Abschnitt „Echtlauf-Austausch“).
Die separate Not-Aus-Szene ist ein absichtlich ausgelöster Stopp und gehört nicht mitten in den
vollständigen Lauf. Kein `approve` während dieses vollständigen Laufs.

## Vorbereitung außerhalb der Aufnahme

Terminal lesbar vergrößern, etwa 100 Spalten, dunkler Hintergrund, keine Schlüssel oder persönlichen
Daten im Bild. `uv sync --group dev` und die Tests vorab ausführen. Nur fiktive Daten zeigen.
Einmal `./scripts/demo_aufnahme.sh --auto` zur technischen Probe; für die Aufnahme
`./scripts/demo_aufnahme.sh` mit automatischen Lesepausen. Das Skript startet neue IDs, überschreibt
keine Läufe und schreibt nur lokale Artefakte. Es nutzt `uv --offline --no-sync` nach dem Setup.
Keine Tastatureingaben sind nach dem Start erforderlich. Pausen sind automatische Schlafzeiten.

Der konkrete Zeitgewinn im Einstieg ist der entfallende Übertragungsschritt: Leistung und 85 m² aus
der Mail werden ohne Abtippen in ein kalkuliertes Angebot übernommen. Keine erfundenen Minuten
nennen; manuelle Vergleichszeit ist nicht gemessen. Der Betrag stammt aus dem fiktiven Katalog.

## Zeitplan und wörtlicher Sprechtext

Die Intervalle sind zusammenhängend; jeder Sekundenwechsel gehört zum nächsten Intervall.
Aufnahmeziel 175 Sekunden, die letzten 5 Sekunden sind Puffer. Den vollständigen Lauf nicht schneiden,
beschleunigen oder durch Eingriffe unterbrechen. Vorher an der tatsächlich gemessenen Laufzeit proben.

| Sekunden | Bild / Aktion | Sprechtext |
|---|---|---|
| 0–3 | Große Titelzeile „Angebote ohne Abtippen“; darunter Mail → Angebot | „Angebote ohne Abtippen: mehr Zeit fürs Handwerk.“ |
| 3–10 | 85 m² in Originalmail und berechnete Angebotszeile zeigen | „Leistung und Fläche werden direkt übertragen. Hier werden 85 Quadratmeter zum kalkulierten Angebot. Minutenersparnis haben wir noch nicht gemessen.“ |
| 10–18 | Standkarte „MOCK-PROBE · lokale Werkzeuge · kein Versand“ | „Der heutige Einstieg ist Mock. Die Werkzeuge schreiben echte lokale Entwürfe. Der reguläre Echtstart folgt.“ |
| 18–25 | Terminal: vorbereiteten Skriptstart zeigen | „Ein Start verarbeitet das Testpostfach. Danach greife ich im vollständigen Lauf nicht ein.“ |
| 25–35 | `demo` startet; Trigger: EML-Stapel | „Der Agent liest die Anfrage und ordnet sie einem festen Plan zu.“ |
| 35–45 | Lauf vollständig weiterlaufen lassen; keine Tastatur | „Der Code prüft Leistung und Menge gegen das Original und rechnet mit dem Betriebskatalog.“ |
| 45–55 | Ergebnisse beziehungsweise noch laufende Schritte sichtbar halten | „Empfänger und Kundenakte kommen aus festen Quellen. Die Mail darf diese Grenzen nicht ändern.“ |
| 55–65 | Vollständigen Stapel bis zum Ergebnis zeigen | „Normale Fälle werden bearbeitet; eine Injection wird gesperrt, ein großer Auftrag wartet auf Freigabe.“ |
| 65–78 | Angebotsdatei mit Empfänger und 1.062,50 € | „Das Ergebnis ist die lokale Antwort an den Absender. Keine echte Mail wurde versendet.“ |
| 78–90 | Trace-Pfad und `verify … --anker` → VERIFIED | „Der Trace hält Entscheidungen und Werkzeugaktionen fest. Verify prüft Hash-Kette und Anker.“ |
| 90–102 | `replay` → REPLAY IDENTISCH | „Replay rechnet die Entscheidungen aus den gespeicherten Eingaben nach, ohne Modell und ohne Tools.“ |
| 102–112 | Neue Titelkarte „Separate Not-Aus-Szene“ | „Jetzt ein anderer Lauf. Der Stopp wird absichtlich während eines schreibenden Werkzeugs ausgelöst.“ |
| 112–124 | Verzögerten Mock starten; .teil-Datei erscheint; Skript legt STOP an | „Das Werkzeug hat angefangen zu schreiben. Die Aufnahmehilfe legt genau jetzt die STOP-Datei an.“ |
| 124–136 | Tool-Endkontrolle und STOPPED zeigen | „Der Latch sperrt Veröffentlichung. Die Prozessgruppe wird beendet; STOPPED hält den Lauf gesperrt.“ |
| 136–146 | `NOT-AUS BESTÄTIGT`, `alle_tot` und Zählung nach Latch | „Das Werkzeug ist beendet. Nach dem Latch ist nichts veröffentlicht worden.“ |
| 146–156 | Verify und Replay des gestoppten Laufs | „Auch der gestoppte Lauf bleibt nachprüfbar. Auditfehler verhindern den Abbruch nicht, können aber den Nachweis unvollständig machen.“ |
| 156–166 | Grenzenkarte: Mock, lokale Daten, keine dauerhafte Kalenderbuchung | „Das ist ein Prototyp. Keine Absenderauthentisierung, keine Tool-Sandbox, keine dauerhafte Kalenderreservierung.“ |
| 166–175 | Echtstart-Karte und Verweise auf README/SAFETY | „Der echte Lauf nutzt Claude Sonnet mit hartem Kostendeckel von fünfzig Cent; ohne Deckel startet er nicht.“ |
| 175–180 | Ruhiges Schlussbild / Puffer | Keine weitere Aussage. Aufnahme vor 180 Sekunden beenden. |

Wenn das Skript schneller als die Erzählung ist, seine Ausgabe im Terminal stehen lassen;
`--auto` dient nur der technischen Probe. Ausgabe und Originalaufnahme müssen zusammenpassen.
Die Zeitfenster sind ein Aufnahmeplan, keine Behauptung einer bereits gemessenen Laufdauer.

## Echtlauf-Austausch vor der endgültigen Abgabe

Den Block 18–78 durch einen frisch gestarteten `uv run agent --modell sonnet --max-usd 0.50 --lauf-id <neu>`
ersetzen, **vom Trigger bis zum Ergebnis ohne Eingriff und ohne Schnitt innerhalb des Laufs**. Gemessen am
29.11.: 9 Mails in 21,5 s, 0,0385 $ (`runs/agent-sonnet-geldpfad-2911a/`), passt in das Zeitfenster.
Im Bild: Kopfzeile mit Modell `sonnet`, Deckel 50 Cent und Retries 2; danach Trace-/Verify-/Replay-Belege
desselben Laufs; historische Aufzeichnungen nicht als aktuellen Lauf einsetzen. Kein Schlüssel im Bild
(der Kit-Zugang zeigt keinen; beim Direktzugang die Umgebungsvariable vorher außerhalb der Aufnahme setzen).
Die Aufnahmehilfe `scripts/demo_aufnahme.sh` startet weiterhin nur den Mock, keine kostenpflichtigen Befehle.

Eine getrennte Echtmodell-Stoppszene ist nachgewiesen (`runs/agent-sonnet-geldpfad-2911b/`: STOP während des
dritten Modellaufrufs, Exit 3, 0 Veröffentlichungen nach Latch); für das Video mit neuer Lauf-ID wiederholen. Falls der reale Lauf die vorgesehenen Zeitfenster überschreitet, Erklärteile kürzen
und erneut messen; keinen unvollständigen Lauf als vollständig ausgeben. Finale Aufnahme ≤3 Minuten
prüfen. Upload, Veröffentlichung und Einreichung erfolgen separat durch den Betreiber.

[Offizielles Briefing](https://agentwarehack.com/brief/): Video ≤3 Minuten mit vollständigem
unbeaufsichtigtem Lauf; die Probe allein erfüllt den fehlenden Echtmodellnachweis nicht.
