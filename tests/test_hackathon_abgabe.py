"""Abgabe-Artefakte müssen lokal prüfbar und im sicheren Modus verwendbar sein."""
import os
import re
import subprocess
import tomllib

from tests.hilfen import REPO


def test_p5_manifest_und_architektur_beschreiben_gleichen_track():
    manifest = tomllib.loads((REPO/'.agentware.toml').read_text())
    agent = (REPO/'AGENT.md').read_text()
    assert manifest['track'] == 'Inbox & Calendar'
    assert manifest['track'] in agent and manifest['pitch'].strip()
    for name in ('akte_lesen', 'entwurf_schreiben', 'MockAdapter', 'uv run agent', '--max-usd'):
        assert name in agent
    assert 'ECHTSTART-FOLGT' not in agent  # Geldpfad 29.11.: Marke durch echten Stand ersetzt


def test_p5_dokumentierter_mock_braucht_keine_env_oder_schluessel():
    text = (REPO/'.env.example').read_text()
    # Jede aktive Konfigurationszeile müsste vom CLI unterstützt werden.
    # Nur Kommentare: Mock braucht nichts, der Echtstart liest Variablen aus der Shell, nie aus .env.
    assert not [line for line in text.splitlines() if line.strip() and not line.lstrip().startswith('#')]
    readme = (REPO/'README.md').read_text()
    assert 'ECHTSTART-FOLGT' not in text and 'ECHTSTART-FOLGT' not in readme
    assert 'uv run agent' in text and '--max-usd' in text and 'uv run agent' in readme


def test_p6_aufnahme_ist_startbar_und_drehbuch_hoechstens_180_sekunden():
    script = REPO/'scripts/demo_aufnahme.sh'
    assert script.exists() and os.access(script, os.X_OK)
    assert subprocess.run(['bash', '-n', str(script)], capture_output=True).returncode == 0
    video = (REPO/'VIDEO.md').read_text()
    zeiten = [(int(a), int(b)) for a,b in re.findall(r'^\| (\d+)–(\d+) \|', video, re.M)]
    assert zeiten and zeiten[0][0] == 0 and zeiten[-1][1] <= 180
    assert all(a < b for a,b in zeiten)
    assert all(zeiten[i][1] == zeiten[i+1][0] for i in range(len(zeiten)-1))
    assert 'ECHTSTART-FOLGT' not in video and 'uv run agent' in video
