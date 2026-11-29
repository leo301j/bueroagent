"""Neue Fachfälle N1–N3 vom Gegentest 29.11.; Originalmail als Fixture."""
from dataclasses import replace
from pathlib import Path

import pytest

from tests import hilfen
from bueroagent.daten import laden, mail_lesen, freier_slot
from bueroagent.planner import planen
from datetime import datetime

FIXTURES = Path(__file__).parent / 'fixtures/hackathon-2911'
ANGEBOT = dict(art='angebot', leistung='waende_streichen', menge=28, einheit='m2', freitext='Danke.')


def fall(name, klass, text=None):
    mail = mail_lesen(FIXTURES / (name + '.eml'))
    if text is not None:
        mail = replace(mail, text=text)
    return planen(klass, mail, laden(hilfen.REPO), hilfen.DEMO_START)


def test_n1_schimmelentfernung_ist_keine_streichleistung():
    f = fall('n1-schimmel', ANGEBOT)
    assert f.art == 'rueckfrage' and f.betrag_cent is None
    assert f.leistung_id is None and f.menge is None
    assert 'preisangaben_nicht_belegt' in f.rueckfrage_gruende


@pytest.mark.parametrize('text', [
    'Bitte Schimmel auf 28 m2 Wänden entfernen. Die Decke streichen wir selbst.',
    'Bitte 28 m2 Wände reinigen und die Decke streichen.',
    'Bitte 28 m2 Wände nicht streichen, sondern reinigen.',
    'Bitte 28 m2 Wände reinigen, später eventuell streichen.',
])
def test_n1_taetigkeit_objekt_menge_gehoeren_zusammen(text):
    f = fall('n1-schimmel', ANGEBOT, text)
    assert f.art == 'rueckfrage' and f.betrag_cent is None


@pytest.mark.parametrize('text', [
    'Bitte Besichtigung am 30.11.2026 um 09:00.',
    'Bitte Besichtigung am 30.11. um 09:00.',
    'Bitte Besichtigung 2026-11-30 um 09:00.',
])
def test_n2_modelltermin_darf_originalwunsch_nicht_ueberstimmen(text):
    f = fall('n2-termin', dict(art='termin', wunschtermin='2026-12-03T10:00:00+01:00', freitext='Danke.'), text)
    assert f.art == 'rueckfrage' and f.slot is None
    assert 'terminwunsch_unklar' in f.rueckfrage_gruende


def test_n2_originalzeit_ohne_modellwunsch_wird_verwendet():
    d = laden(hilfen.REPO)
    d.belegt.clear()
    f = planen(dict(art='termin', freitext='Danke.'), mail_lesen(FIXTURES/'n2-termin.eml'), d, hilfen.DEMO_START)
    assert f.art == 'termin' and f.slot.wert == '2026-11-30T09:00:00+01:00'


def test_n3_datumsueberlauf_wird_rueckfrage():
    f = fall('n3-ueberlauf', dict(art='termin', wunschtermin='9999-12-31T23:59:00+01:00', freitext='Danke.'))
    assert f.art == 'rueckfrage' and f.slot is None
    assert 'terminwunsch_ungueltig' in f.rueckfrage_gruende


def test_n3_slot_suche_begrenzt_planungshorizont():
    with pytest.raises(ValueError, match='planungshorizont'):
        freier_slot(laden(hilfen.REPO), datetime.fromisoformat('9999-12-31T23:59:00+01:00'), hilfen.DEMO_START)


def test_n3_slotsuche_bleibt_im_horizont_bei_spaetem_wunsch():
    from datetime import timedelta
    d = laden(hilfen.REPO)
    d.belegt = [(hilfen.DEMO_START, hilfen.DEMO_START + timedelta(days=22))]
    with pytest.raises(RuntimeError, match='kein freier Slot'):
        freier_slot(d, hilfen.DEMO_START + timedelta(days=20), hilfen.DEMO_START)
