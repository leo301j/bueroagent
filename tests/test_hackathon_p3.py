"""Not-Aus darf nicht vom Audit-I/O abhängen; laufender Trace darf nicht rückwärts gehen."""
import sys
from pathlib import Path

import pytest

from tests import hilfen
from bueroagent.prozesse import StartGesperrt
from bueroagent.trace import Trace, verify
from bueroagent.uhr import VirtuelleUhr


@pytest.mark.parametrize('fehlerart', ['alles', 'latch_gesetzt', 'tool_term', 'kill_fertig'])
def test_n8_not_aus_beendet_tool_trotz_tracefehler(tmp_path, monkeypatch, fehlerart):
    l = hilfen.lauf(hilfen.basis_kopie(), 'audit-fehler', term_frist=0.2)
    l.starten()
    p = l.prozesse.starten([sys.executable, '-u', '-c', 'import time; print("bereit"); time.sleep(30)'])
    assert p.stdout.readline().strip() == b'bereit'
    original = l.trace.log
    def kaputt(art, **kw):
        if fehlerart == 'alles' or art == fehlerart:
            raise OSError('Platte voll')
        return original(art, **kw)
    monkeypatch.setattr(l.trace, 'log', kaputt)
    try:
        bericht = l.kill.ausloesen('test-audit-fehler')
        assert l.sv.gestoppt and l.sv.stopped_datei.exists()
        assert bericht['alle_tot'] and p.poll() is not None
        assert bericht['protokoll_fehler'] and not bericht['trace_vollstaendig']
        assert l.kill.ausloesen('nochmal') == bericht
        with pytest.raises(StartGesperrt):
            l.prozesse.starten([sys.executable, '-c', 'pass'])
        from bueroagent.supervisor import Gestoppt
        with pytest.raises(Gestoppt):
            l.sv.pruefe_nicht_gestoppt()
    finally:
        l.prozesse.sperren_und_alle_beenden(0.1)
        for f in (p.stdin, p.stdout, p.stderr):
            f.close()
        l.trace.schliessen()


def test_n8_latch_bleibt_bei_fehler_der_stopped_datei_im_speicher(tmp_path, monkeypatch):
    l = hilfen.lauf(hilfen.basis_kopie(), 'latch-io'); l.starten()
    original = Path.write_text
    def kaputt(p, *a, **kw):
        if p == l.sv.stopped_datei:
            raise OSError('kein Platz')
        return original(p, *a, **kw)
    monkeypatch.setattr(Path, 'write_text', kaputt)
    try:
        b = l.kill.ausloesen('test')
        assert l.sv.gestoppt and b['alle_tot']
        assert b['protokoll_fehler'] and not b['trace_vollstaendig']
    finally:
        l.trace.schliessen()


@pytest.mark.parametrize('art', ['praefix', 'leer', 'weg', 'anker_weg'])
@pytest.mark.parametrize('operation', ['append', 'anker'])
def test_n9_laufenden_trace_nicht_nach_kuerzung_neu_verankern(tmp_path, art, operation):
    p, a = tmp_path/'trace.jsonl', tmp_path/'ANKER.txt'
    tr = Trace(p, 'laufend', 'mock', VirtuelleUhr(hilfen.DEMO_START))
    for i in range(3): tr.log('vorher', nr=i)
    anker = a.read_bytes()
    if art == 'praefix': p.write_bytes(p.read_bytes().splitlines(keepends=True)[0])
    elif art == 'leer': p.write_bytes(b'')
    elif art == 'weg': p.unlink()  # ausschließlich eigene neue Testdatei
    else: a.unlink()
    with pytest.raises((ValueError, OSError)):
        tr.log('nachher') if operation == 'append' else tr.anker_schreiben(a)
    if a.exists():
        assert a.read_bytes() == anker
    if p.exists() and a.exists():
        assert not verify(p, a)[0]
    tr.schliessen()
