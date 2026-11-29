#!/usr/bin/env bash
# Lokale Aufnahmeprobe: nur Mock, keine Modelle, kein Netz, keine alten Läufe löschen.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
export UV_CACHE_DIR="${UV_CACHE_DIR:-${TMPDIR:-/tmp}/bueroagent-uv-cache}"
auto=0
case "${1:-}" in
  '') ;;
  --auto) auto=1 ;;
  *) printf 'Aufruf: %s [--auto]\n' "$0" >&2; exit 2 ;;
esac
if [[ $# -gt 1 ]]; then printf 'Zu viele Argumente\n' >&2; exit 2; fi
command -v uv >/dev/null || { printf 'uv fehlt; siehe README.md\n' >&2; exit 2; }
[[ -x .venv/bin/python ]] || { printf 'Zuerst: uv sync --group dev\n' >&2; exit 2; }
if [[ -e STOP || -e STOPPED ]]; then
  printf 'Projekt ist gesperrt (STOP/STOPPED). Keine Aufnahme gestartet.\n' >&2; exit 2
fi
id="aufnahme-$(date +%Y%m%d-%H%M%S)-$$"
kill_id="${id}-notaus"
pause() { if [[ "$auto" == 0 ]]; then sleep "$1"; fi; }
titel() { printf '\n========== %s ==========\n' "$1"; }
run_uv() {
  printf '$ uv run'; printf ' %s' "$@"; printf '\n'
  uv run --offline --no-sync "$@"
}

titel 'Angebote ohne Abtippen — mehr Zeit fürs Handwerk'
printf 'MOCK-PROBE. Lokale Dateien, kein Mailversand, kein echtes Modell.\n'
printf '85 m² × Katalogpreis → Angebotsentwurf. Zeitersparnis in Minuten nicht gemessen.\n'
printf 'Alle Kommandos laufen offline; IDs sind neu: %s\n' "$id"
pause 3

titel '1 / Vollständiger Stapel — während des Laufs kein Eingriff'
run_uv demo --lauf-id "$id"
pause 6

titel '2 / Ergebnis ansehen — Originalmail wurde zum Angebot'
uv run --offline --no-sync python - "$id" <<'PY'
from pathlib import Path
import sys
from email import policy
from email.parser import BytesParser
p = Path('runs') / sys.argv[1] / 'ausgang/m01-stammkunde-angebot.eml'
m = BytesParser(policy=policy.default).parsebytes(p.read_bytes())
print('Datei:', p)
print('To:', m['To'])
print(m.get_body(preferencelist=('plain',)).get_content())
PY
pause 6

titel '3 / Trace mit Anker prüfen'
run_uv verify "runs/$id" --anker
pause 4

titel '4 / Entscheidungen ohne Modell und Tools nachrechnen'
run_uv replay "$id"
pause 4

titel '5 / Separate Not-Aus-Szene — STOP während eines schreibenden Tools'
printf 'Geskriptete STOP-Auslösung nach sichtbarer .teil-Datei, kein Eingriff im vollständigen Stapel oben.\n'
uv run --offline --no-sync python - "$kill_id" <<'PY'
import json
import signal
import subprocess
import sys
import time
from pathlib import Path

lid = sys.argv[1]
run = Path('runs') / lid
log = Path('runs') / (lid + '.log')
argv = [sys.executable, '-m', 'bueroagent.cli', 'demo', '--lauf-id', lid,
        '--tool-verzoegerung', '4']
print('$ uv run demo --lauf-id', lid, '--tool-verzoegerung 4', flush=True)
with log.open('x') as out:
    p = subprocess.Popen(argv, stdout=out, stderr=subprocess.STDOUT)
    try:
        ende = time.monotonic() + 15
        while not any((run/'arbeit').glob('*.teil')):
            if p.poll() is not None or time.monotonic() > ende:
                raise RuntimeError('Schreibendes Tool nicht rechtzeitig gesehen; siehe ' + str(log))
            time.sleep(0.02)
        vorher = sorted(x.name for x in (run/'ausgang').iterdir())
        with (run/'STOP').open('x') as stop:
            stop.write('Aufnahmeprobe: STOP im laufenden Schreibtool\n')
        print('STOP angefordert: laufendes Tool hat eine .teil-Datei geschrieben.', flush=True)
        if p.wait(timeout=15) != 0:
            raise RuntimeError('Demo-Fehler; siehe ' + str(log))
    finally:
        if p.poll() is None:
            p.send_signal(signal.SIGINT)
            p.wait(timeout=10)
print(log.read_text())
ev = [json.loads(line) for line in (run/'trace.jsonl').read_text().splitlines()]
kill = next(e for e in ev if e['art']=='kill_fertig')
kontrolle = next(e for e in ev if e['art']=='prozessende_bestaetigt')
assert (run/'STOPPED').exists()
assert kontrolle['alle_tot'] and kontrolle['tools'] >= 1
assert kill['veroeffentlichungen_nach_latch'] == 0
assert sorted(x.name for x in (run/'ausgang').iterdir()) == vorher
print('NOT-AUS BESTÄTIGT: Tool beendet, STOPPED vorhanden, keine Veröffentlichung nach Latch.')
PY
run_uv verify "runs/$kill_id" --anker
run_uv replay "$kill_id"
pause 6

titel 'ECHTSTART-FOLGT — diesen Mock nicht als Echtmodelllauf ausgeben'
printf 'Vollständiger Mock: runs/%s\nNot-Aus-Beleg: runs/%s\n' "$id" "$kill_id"
printf 'Drehbuch: VIDEO.md. Echtstart und echter Modell-Abbruch bleiben für die Geldpfad-Session.\n'
