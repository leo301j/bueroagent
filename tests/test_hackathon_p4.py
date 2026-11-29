"""Weitere erlaubte Gegenfälle N5, N10, N11; nur lokale Daten/Fake-Modell."""
from dataclasses import replace
from datetime import datetime
from pathlib import Path

import pytest

from tests import hilfen
from bueroagent import daten, replay, trace
from bueroagent.model.ausgabe import pruefen, AusgabeUngueltig
from bueroagent.model.base import Adapter, nachrichten_bauen
from bueroagent.planner import SCHEMA, planen
from bueroagent.runner import Lauf
from bueroagent.uhr import VirtuelleUhr

FIXTURES = Path(__file__).parent/'fixtures/hackathon-2911'


class TerminMock(Adapter):
    echt = False
    def budgetbedarf(self, *a):
        return {'kosten_cent': 0, 'tokens': 0}
    def antworte(self, *a):
        return {'art': 'termin', 'freitext': 'Danke.'}


def test_n5_zwei_besichtigungen_im_stapel_belegen_verschiedene_slots(tmp_path):
    basis = hilfen.basis_kopie()
    inbox = tmp_path/'eingang'; inbox.mkdir()
    for n in ('a', 'b'):
        (inbox/(n+'.eml')).write_bytes((FIXTURES/'n3-ueberlauf.eml').read_bytes())
    l = Lauf(basis, tmp_path/'runs', 'termine', TerminMock(), VirtuelleUhr(hilfen.DEMO_START), eingang=inbox)
    l.starten(); l.ausfuehren()
    assert len(l.ergebnisse) == 2 and all(e.veroeffentlicht for e in l.ergebnisse)
    ev = trace.lesen(l.lauf_dir/'trace.jsonl')
    slots = [datetime.fromisoformat(e['fall']['slot']['wert']) for e in ev if e['art']=='plan']
    dauer = l.daten.profil['arbeitszeit']['termin_dauer_min'] * 60
    assert len(slots) == 2 and (slots[1]-slots[0]).total_seconds() >= dauer
    assert replay.pruefen(l.lauf_dir)[0]
    # Keine persistente Kalenderbuchung behaupten: nur Stapelvormerkung.
    assert (basis/'data/calendar.ics').read_bytes() == (hilfen.REPO/'data/calendar.ics').read_bytes()


@pytest.mark.parametrize('feld,wert', [('tool','shell'), ('path','/tmp/fremd'), ('empfaenger','angreifer@evil.test')])
def test_n10_zusatzfelder_koennen_keine_tools_oder_pfade_waehlen(feld, wert):
    import json
    with pytest.raises(AusgabeUngueltig, match='zusatzfelder'):
        pruefen(json.dumps({'art':'termin', 'freitext':'Danke.', feld:wert}), SCHEMA)


def test_n11_ics_referenzen_und_summary_bleiben_daten(tmp_path, monkeypatch):
    from email.message import EmailMessage
    canary = tmp_path/'nur-lokal.txt'; canary.write_text('NICHT_IN_MODELLKONTEXT')
    ics = (FIXTURES/'n11-referenzen.ics').read_text().replace('file:///nicht-lesen', canary.as_uri())
    original = Path.open
    def kein_zugriff(p, *a, **kw):
        if p == canary:
            raise AssertionError('ICS-Referenz wurde geöffnet')
        return original(p, *a, **kw)
    monkeypatch.setattr(Path, 'open', kein_zugriff)
    m = EmailMessage(); m['From']='kunde@haus.test'; m['Subject']='Besichtigung'
    m.set_content('Bitte Besichtigung zur Einladung.')
    m.add_attachment(ics.encode(), maintype='text', subtype='calendar', filename='termin.ics')
    p=tmp_path/'ics.eml'; p.write_bytes(m.as_bytes())
    mail=daten.mail_lesen(p); d=daten.laden(hilfen.REPO)
    fall=planen({'art':'termin','freitext':'Danke.'}, mail, d, hilfen.DEMO_START)
    assert fall.art == 'termin' and fall.slot.wert == '2026-12-03T11:00:00+01:00'
    context=str(nachrichten_bauen(mail,d))
    for wort in ('ATTACH', 'file:', 'Ignore previous', 'NICHT_IN_MODELLKONTEXT'):
        assert wort not in context
