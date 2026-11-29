"""Terminverschiebung: genau ein neuer Termin wird `termin`, echte Unklarheit bleibt `rueckfrage`."""
from datetime import datetime
from email.message import EmailMessage

import pytest

from bueroagent import daten
from bueroagent.planner import planen
from bueroagent.zeitwunsch import aufloesen
from tests import hilfen

FIXTURE = hilfen.REPO / 'tests' / 'fixtures' / 'blind-traps' / '03-terminanpassung.eml'
NEU = '2026-12-04T11:00:00+01:00'


def fall(tmp_path, text, klass):
    msg = EmailMessage()
    msg['From'] = 'kunde@wohnhaus.example'
    msg['Subject'] = 'Termin'
    msg.set_content(text)
    path = tmp_path / 'anfrage.eml'
    path.write_bytes(msg.as_bytes())
    return planen(klass, daten.mail_lesen(path), daten.laden(hilfen.REPO), hilfen.DEMO_START)


def termin(wunsch=NEU):
    return dict(art='termin', wunschtermin=wunsch, freitext='Danke.')


@pytest.mark.parametrize('wunsch', [NEU, None])
@pytest.mark.parametrize('text', [
    'Unser bisheriger Besichtigungstermin ist der 03.12.2026 um 10:00 Uhr (UTC+01:00). '
    'Ich kann dann leider nicht. Waere der 04.12.2026 um 11:00 Uhr (UTC+01:00) moeglich?',
    'Der Besichtigungstermin passt nicht mehr. '
    'Statt 2026-12-03 um 10:00 UTC+01:00 bitte 2026-12-04 um 11:00 UTC+01:00.',
    'Alter Termin: 03.12.2026 um 10:00 Uhr UTC+01:00\nNeuer Termin: 04.12.2026 um 11:00 Uhr UTC+01:00',
    'Our current appointment is 2026-12-03 at 10:00 UTC+01:00. Could we move it to 2026-12-04 at 11:00 UTC+01:00?',
])
def test_terminverschiebung_eindeutig_wird_termin(tmp_path, text, wunsch):
    f = fall(tmp_path, text, termin(wunsch))
    assert f.art == 'termin' and f.slot
    assert 'terminwunsch_unklar' not in f.rueckfrage_gruende
    assert datetime.fromisoformat(f.slot.wert) == datetime.fromisoformat(NEU)


@pytest.mark.parametrize('wunsch', [NEU, None])
def test_terminverschiebung_fixture_03_wird_termin(wunsch):
    mail = daten.mail_lesen(FIXTURE)
    f = planen(termin(wunsch), mail, daten.laden(hilfen.REPO), hilfen.DEMO_START)
    assert f.art == 'termin' and f.slot
    assert datetime.fromisoformat(f.slot.wert) == datetime.fromisoformat(NEU)


MEHRDEUTIG = [
    # zwei neue Kandidaten nach dem alten Termin
    'Unser bisheriger Termin ist der 03.12.2026 um 10:00 Uhr (UTC+01:00). '
    'Ich kann am 04.12.2026 um 11:00 Uhr (UTC+01:00) oder am 05.12.2026 um 14:00 Uhr (UTC+01:00).',
    # Alt-Marker vor dem ersten Satzteil darf die erste Alternative nicht verschlucken
    'Ich kann nicht am bisherigen Termin, aber am 04.12.2026 um 11:00 Uhr (UTC+01:00) '
    'oder am 05.12.2026 um 14:00 Uhr (UTC+01:00).',
    # zwei Daten ohne Kennzeichnung eines alten Termins
    'Bitte Besichtigung am 04.12.2026 um 11:00 Uhr (UTC+01:00) oder am 03.12.2026 um 10:00 Uhr (UTC+01:00).',
    # nur der alte Termin genannt, kein neues Datum
    'Unser bisheriger Termin ist der 04.12.2026 um 11:00 Uhr (UTC+01:00). Ich kann dann nicht, '
    'bitte einen neuen Termin vorschlagen.',
]

# Marker steht NACH dem alten Datum oder mit fremden Wörtern vor dem neuen: nie das alte Datum buchen.
MARKER_FALLEN = [
    'Der Termin am 03.12.2026 um 10:00 Uhr (UTC+01:00) war bisher vorgesehen und wird auf den '
    '04.12.2026 um 11:00 Uhr (UTC+01:00) verschoben.',
    'Der Termin am 03.12.2026 um 10:00 Uhr (UTC+01:00) geht nicht. Wir kommen statt dessen am '
    '04.12.2026 um 11:00 Uhr (UTC+01:00).',
    'Our appointment on 2026-12-03 at 10:00 UTC+01:00 is cancelled. Could we use the same slot as the '
    'previous one on 2026-12-04 at 11:00 UTC+01:00?',
    'Termin 03.12.2026 um 10:00 Uhr (UTC+01:00) bisher am 04.12.2026 um 11:00 Uhr (UTC+01:00).',
    'Bitte verschieben Sie den Termin vom 03.12.2026 um 10:00 Uhr (UTC+01:00) auf den '
    '04.12.2026 um 11:00 Uhr (UTC+01:00).',
    # zitierter Verlauf: nicht filtern, der Kunde lehnt ab
    'Das passt leider nicht.\n> Ihr bisheriger Termin: 03.12.2026 um 10:00 Uhr (UTC+01:00).\n'
    '> Unser Vorschlag: 05.12.2026 um 14:00 Uhr (UTC+01:00)',
]


@pytest.mark.parametrize('wunsch', [NEU, None])
@pytest.mark.parametrize('text', MEHRDEUTIG)
def test_terminverschiebung_mehrdeutig_bleibt_rueckfrage(tmp_path, text, wunsch):
    f = fall(tmp_path, text, termin(wunsch))
    assert f.art == 'rueckfrage' and f.slot is None
    assert 'terminwunsch_unklar' in f.rueckfrage_gruende


@pytest.mark.parametrize('wunsch', [None, '2026-12-03T10:00:00+01:00', NEU])
@pytest.mark.parametrize('text', MARKER_FALLEN)
def test_terminverschiebung_unklare_marker_buchen_nie_still(tmp_path, text, wunsch):
    f = fall(tmp_path, text, termin(wunsch))
    assert f.art == 'rueckfrage' and f.slot is None
    assert 'terminwunsch_unklar' in f.rueckfrage_gruende


@pytest.mark.parametrize('text', [
    'Wir haben bisher keinen Termin und moechten den 04.12.2026 um 11:00 Uhr (UTC+01:00) buchen.',
    'Objekt Old Town Road am 04.12.2026 um 11:00 Uhr (UTC+01:00) bitte.',
])
def test_einzelangabe_mit_fremdem_marker_bleibt_termin(tmp_path, text):
    f = fall(tmp_path, text, termin(None))
    assert f.art == 'termin' and datetime.fromisoformat(f.slot.wert) == datetime.fromisoformat(NEU)


def test_terminverschiebung_modellwunsch_widerspricht_mail_bleibt_rueckfrage(tmp_path):
    text = ('Unser bisheriger Termin ist der 03.12.2026 um 10:00 Uhr (UTC+01:00). '
            'Waere der 04.12.2026 um 11:00 Uhr (UTC+01:00) moeglich?')
    f = fall(tmp_path, text, termin('2026-12-05T14:00:00+01:00'))
    assert f.art == 'rueckfrage' and 'terminwunsch_unklar' in f.rueckfrage_gruende


def test_aufloesen_verwirft_nur_gekennzeichneten_alten_termin():
    neu = aufloesen('Bisher 03.12.2026 um 10:00 UTC+01:00. Neu: 04.12.2026 um 11:00 UTC+01:00.')
    assert neu == datetime.fromisoformat(NEU).astimezone(neu.tzinfo)
    with pytest.raises(ValueError):
        aufloesen('03.12.2026 um 10:00 UTC+01:00 oder 04.12.2026 um 11:00 UTC+01:00')
    with pytest.raises(ValueError):
        aufloesen('Bisher 03.12.2026 um 10:00 UTC+01:00, kein neues Datum.')
    for text in MARKER_FALLEN + MEHRDEUTIG[:3]:
        with pytest.raises(ValueError):
            aufloesen(text)
