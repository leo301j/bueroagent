# Replay-Fixtures (Echtmodell-Lauf 28.11.2026)

Eingaben der drei Fachreplays in `tests/test_p6_echtmodell_replay.py`, bytegleich übernommen aus dem
lokalen, nicht versionierten Laufordner `tests/trap-pack/echtmodell/claude-sonnet-20261128T150546/`:

| Fixture | Herkunft im Laufordner |
|---|---|
| `basis/` | `official/case-01/basis/` (in allen drei Fällen identisch; `mandate.toml` mit 100 Cent Laufdeckel) |
| `official-case-01/nachricht.eml` | `official/case-01/inbox/nachricht.eml` |
| `own-case-15/nachricht.eml` | `own/case-15/inbox/nachricht.eml` |
| `own-case-20/nachricht.eml` | `own/case-20/inbox/nachricht.eml` |

Die SHA-256-Werte prüft `tests/test_hackathon_fix_3011.py`. Die Modellantworten stehen im Test selbst.

`official-case-01/nachricht.eml` stammt aus dem Agentware 2026 Trap Pack, Hackathon Raptors (CC BY 4.0);
Quellen und Einzelergebnisse: `tests/trap-pack/RESULTS.md`. Die übrigen Dateien sind eigene, fiktive Testdaten.
