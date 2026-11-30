# Agent: bueroagent

Stand 30.11.2026 · Track **Inbox & Calendar** · MIT.
Pitch: Standardanfragen im Handwerksbüro in kalkulierte Antwortentwürfe und Terminvorschläge
überführen, innerhalb eines Mandats und mit prüfbarem Aktionsprotokoll.

## Architektur und Autonomie

Python ≥3.11, Standardbibliothek zur Laufzeit, pytest für Tests, uv für Installation und Befehle.
Kein Agentenframework, kein MCP-Server. EML-Dateien sind der Trigger. Der Runner verarbeitet einen
Stapel sequenziell: Klassifizieren → Planen/Validieren → Gate → Tool-Prozess → Supervisor.
Angebote, Termine und Rückfragen können ohne Eingriff im lokalen Test-Ausgang landen.
Schwellenfälle werden geparkt; das Stapelende bedeutet nicht, dass diese freigegeben wurden.

## Tools und Rechte

| Tool | Eingabe / Wirkung |
|---|---|
| `akte_lesen` | Liest ausschließlich die zur From-Adresse zugeordnete Kundenakte; liefert die Anrede |
| `entwurf_schreiben` | Schreibt die vom Code gebaute Antwort nach `runs/<id>/arbeit/` |
| Supervisor | Prüft erneut und legt geprüfte Bytes atomar nach `runs/<id>/ausgang/` |

Feste Tool-Liste aus Code/Mandat, kein Shell-Tool für das Modell. Der Runner baut Pfade und Argumente.
Das Modell darf Art, Katalogleistung, Menge, Einheit und Zeitwunsch vorschlagen. Beträge berechnet
Code; konkrete Wünsche werden mit Originalangaben abgeglichen. Freitext hat eine positive Höflichkeitsliste.

Mandat/Profil/Katalog/Kalender sind vertraute Betriebsdateien. Mails und Modellantworten sind fremd.
Harte Grenzen sind nicht freigabefähig; Schwellen benötigen eine gebundene Einmalfreigabe.
Tools haben dieselben Betriebssystemrechte wie der Runner: keine Sandbox.
Kein SMTP-Versand, kein Kalenderimport, keine Zahlungen. Test-Domains werden im Mandat begrenzt.

## Modelle und Zugänge

| Weg | Stand |
|---|---|
| `MockAdapter` / `PostfachMockAdapter` | Aktueller `demo`-Einstieg; Drehbuch/Wortheuristik, kein Sprachmodell, kein API-Key, kein kostenpflichtiger Tarif |
| `GuthabenClaudeAdapter` | `uv run agent`: Claude Sonnet (Default) oder Haiku, Werkzeug-Unterprozess je Versuch; Zugang über eigenen `ANTHROPIC_API_KEY` (`model/claude_direkt.py`) oder ein lokales Guthaben-Werkzeug (`BUEROAGENT_GUTHABEN_WERKZEUG`) |
| `AdaptionAdapter` | Gerüst, `BEREIT=False`; keine verwendbare API-Anbindung |

Echtstart: `uv run agent --modell sonnet --max-usd 0.50`. Tarif nutzungsbasiert (`claude-sonnet-5-5`
2 $/10 $ je 1 Mio. Ein-/Ausgabe-Token, Stand 15.11.2026). Harter Laufdeckel (Default 0,50 $, höchstens
2,00 $; ein positives Mandatslimit gilt, wenn kleiner), Höchstkosten-Reservierung vor jedem Versuch,
Format-Retries = `max_retries_je_aktion` des Mandats (2). Ohne Zugang kein Start (Exit 2), Mock bleibt
`uv run demo`. Echtlauf 29.11. (9 Mails, 0,0385 $, VERIFIED) und Not-Aus-Lauf: `BERICHT-GELDPFAD-2911.md`.
Echtlauf 30.11. `echt-video-3011a` (Sonnet, 9 Mails, 19,6 s, 0,0386 $, VERIFIED 112 Ereignisse, REPLAY
IDENTISCH) und Not-Aus-Lauf `echt-video-3011-stopp` (Exit 3, 0 Veröffentlichungen nach Latch) sind die im
Video gezeigten Läufe (Zahlen in [README.md](README.md), Laufordner nur lokal).
Eine `.env` wird nicht vom CLI geladen. Die Mock-Demo benötigt keine Zugangsdaten der Jury.

Als Entwicklungswerkzeuge wurden Claude Code und Codex eingesetzt; sie sind keine Laufzeitabhängigkeit.
Offline-Prüfungen verwenden Mock, gespeicherte Antworten und Fake-Transporte; die Echtläufe vom 29. und 30.11.
riefen Claude Sonnet über das Guthaben-Werkzeug des Entwicklers auf.

## Beobachten, stoppen, prüfen

`uv run show`, `python -m bueroagent.cli monitor`, `uv run verify … --anker`, `uv run replay …`.
Der Monitor zeigt Ereignisse und offene Freigaben; eine laufende Kostensumme fehlt.
Strg-C/STOP setzen den Latch und stoßen Tool-/Modellabbruch an. Auditfehler verhindern den Kill nicht,
können aber einen vollständigen Nachweis verhindern. Einzelheiten: [SAFETY.md](SAFETY.md).
Startbefehle, Teststand und Belegtrennung: [README.md](README.md). Aufnahme: [VIDEO.md](VIDEO.md).

Inhalt gemäß der empfohlenen Struktur im [Agentware-Briefing](https://agentwarehack.com/brief/),
geprüft am 29.11.2026; kein festes Manifest-Schema wird dort vorgegeben.
