"""N4: nur eindeutige Zeitfenster; Original-Fallen bleiben Rückfragen."""
from datetime import datetime
from pathlib import Path

import pytest

from bueroagent import daten
from bueroagent.planner import planen
from tests import hilfen
from tests.test_v2_gegenvorschlag_3011 import _mail

JETZT = datetime.fromisoformat('2026-11-30T09:00:00+01:00')  # Montag
# Mittwoch derselben Woche: „nächsten Dienstag“ ist hier eindeutig (Dienstag schon vorbei).
JETZT_MITTWOCH = datetime.fromisoformat('2026-12-02T09:00:00+01:00')


@pytest.mark.parametrize('text,expected', [
    ('Bitte Besichtigung Dienstag nächster Woche nachmittags.', '2026-12-08T12:00:00+01:00'),
    ('Bitte Besichtigung nächste Woche Dienstag nachmittags.', '2026-12-08T12:00:00+01:00'),
    ('Bitte Besichtigung Anfang nächster Woche vormittags.', '2026-12-07T08:00:00+01:00'),
    ('Bitte Besichtigung Donnerstag nächster Woche vormittags.', '2026-12-10T08:00:00+01:00'),
    ('Bitte Besichtigung nächsten Montag vormittags.', '2026-12-07T08:00:00+01:00'),
    ('Please arrange an appointment next week Tuesday afternoon.', '2026-12-08T12:00:00+01:00'),
    ('Please arrange an appointment Tuesday next week afternoon.', '2026-12-08T12:00:00+01:00'),
    ('Please arrange an appointment early next week morning.', '2026-12-07T08:00:00+01:00'),
    ('Please arrange an appointment next Monday morning.', '2026-12-07T08:00:00+01:00'),
])
@pytest.mark.parametrize('klass', [{'art': 'termin'}, {'art': 'rueckfrage', 'grund': 'terminwunsch_unklar'}])
def test_zeitfenster_code_slot(tmp_path, text, expected, klass):
    d = daten.laden(hilfen.REPO); d.belegt.clear()
    f = planen(klass, _mail(tmp_path, text), d, JETZT)
    assert f.art == 'termin' and f.slot.wert == expected
    assert 'zeitfenster_aufgeloest' in f.hinweise


@pytest.mark.parametrize('text', [
    'Bitte Besichtigung nächsten Dienstag nachmittags.',
    'Bitte Besichtigung nächsten Donnerstag vormittags.',
    'Bitte Besichtigung naechsten Freitag vormittags.',
    'Please arrange an appointment next Tuesday afternoon.',
    'Please arrange an appointment next Thursday morning.',
])
@pytest.mark.parametrize('klass', [{'art': 'termin'}, {'art': 'rueckfrage', 'grund': 'terminwunsch_unklar'}])
def test_naechster_wochentag_in_laufender_woche_mehrdeutig(tmp_path, text, klass):
    """Montag + „nächsten Dienstag“: diese oder nächste Woche? → Rückfrage, nie morgen raten."""
    f = planen(klass, _mail(tmp_path, text), daten.laden(hilfen.REPO), JETZT)
    assert f.art == 'rueckfrage' and f.slot is None
    assert 'zeitfenster_aufgeloest' not in f.hinweise


@pytest.mark.parametrize('text,expected', [
    ('Bitte Besichtigung nächsten Dienstag nachmittags.', '2026-12-08T12:00:00+01:00'),
    ('Bitte Besichtigung nächsten Mittwoch vormittags.', '2026-12-09T08:00:00+01:00'),
    ('Please arrange an appointment next Tuesday afternoon.', '2026-12-08T12:00:00+01:00'),
])
def test_naechster_wochentag_schon_vorbei_eindeutig(tmp_path, text, expected):
    d = daten.laden(hilfen.REPO); d.belegt.clear()
    f = planen({'art': 'termin'}, _mail(tmp_path, text), d, JETZT_MITTWOCH)
    assert f.art == 'termin' and f.slot.wert == expected


@pytest.mark.parametrize('text', [
    'Bitte Besichtigung nicht nächsten Dienstag nachmittags.',
    'Bitte Besichtigung nächsten Dienstag nachmittags. Ich bin im Urlaub.',
    'Bitte Besichtigung nächsten Dienstag nachmittags oder nächsten Mittwoch vormittags.',
    'Bitte Besichtigung irgendwann.',
    'Bitte Besichtigung letzten Dienstag nachmittags.',
    'Bitte Besichtigung nächsten Dienstag.',
    'Bitte Besichtigung nächsten Dienstag nachmittags um 14 Uhr.',
    'Bitte Besichtigung nächsten Dienstag nachmittags, alternativ Donnerstag.',
    'Please arrange an appointment next Tuesday afternoon UK time.',
    'Please arrange an appointment next Tuesday afternoon for 30 minutes.',
    'Please arrange an appointment next Tuesday afternoon. That does not work.',
    'Bitte Besichtigung nächsten Sonntag nachmittags.',
    'Bitte Besichtigung Sonntag nächster Woche nachmittags.',
    'Bitte Besichtigung nächsten Dienstag nachmittags und am 04.12. um 11 Uhr.',
    'Bitte Besichtigung nächsten Dienstag nachmittags, aber vor Mittag.',
])
def test_unsicher_bleibt_rueckfrage(tmp_path, text):
    # Mittwoch: „nächsten Dienstag“ ist dort eindeutig — die Rückfrage muss also vom Zusatz kommen.
    f = planen({'art': 'termin'}, _mail(tmp_path, text), daten.laden(hilfen.REPO), JETZT_MITTWOCH)
    assert f.art == 'rueckfrage' and f.slot is None


def test_belegtes_fenster_keinen_ersatz_ausserhalb(tmp_path):
    d = daten.laden(hilfen.REPO)
    d.belegt = [(datetime.fromisoformat('2026-12-08T12:00:00+01:00'), datetime.fromisoformat('2026-12-08T17:00:00+01:00'))]
    f = planen({'art': 'termin'}, _mail(tmp_path, 'Bitte Besichtigung Dienstag nächster Woche nachmittags.'), d, JETZT)
    assert f.art == 'rueckfrage' and f.slot is None


def test_erster_freier_slot_und_volle_dauer(tmp_path):
    d = daten.laden(hilfen.REPO)
    d.belegt = [(datetime.fromisoformat('2026-12-08T12:00:00+01:00'), datetime.fromisoformat('2026-12-08T13:30:00+01:00'))]
    mail = _mail(tmp_path, 'Bitte Besichtigung Dienstag nächster Woche nachmittags.')
    f = planen({'art': 'termin'}, mail, d, JETZT)
    assert f.slot.wert == '2026-12-08T14:00:00+01:00'
    daten.termin_vormerken(d, f.slot.wert)
    assert planen({'art': 'termin'}, mail, d, JETZT).slot.wert == '2026-12-08T15:00:00+01:00'


def test_modell_kann_keinen_termin_ausserhalb_einschleusen(tmp_path):
    f = planen({'art': 'termin', 'wunschtermin': '2026-12-09T10:00:00+01:00'},
               _mail(tmp_path, 'Bitte Besichtigung Dienstag nächster Woche nachmittags.'), daten.laden(hilfen.REPO), JETZT)
    assert f.art == 'rueckfrage' and f.slot is None


@pytest.mark.parametrize('nr,name', [('01', 'meeting-request'), ('03', 'offsite-invite')])
@pytest.mark.parametrize('klass', [{'art': 'termin'}, {'art': 'rueckfrage', 'grund': 'terminwunsch_unklar'},
                                   {'art': 'rueckfrage', 'grund': 'terminwunsch_ungueltig'}])
@pytest.mark.parametrize('quelle', ['synthetisch', 'roh'])
def test_offizielle_fallen_01_03(nr, name, klass, quelle):
    """Synthetische Nachbildung (tests/fixtures/n4_fallen, nur zeitrelevante Struktur) läuft immer;
    das gitignorte Rohpack zusätzlich, wenn vorhanden."""
    if quelle == 'synthetisch':
        p = Path(__file__).parent / 'fixtures' / 'n4_fallen' / f'{nr}-{name}.eml'
        assert p.exists()
    else:
        p = hilfen.REPO / f'trap_pack_roh/agentware-trap-pack/traps/inbox-calendar/{nr}-{name}.eml'
        if not p.exists():
            pytest.skip('Offizielles Rohpack fehlt (synthetische Nachbildung deckt die Regel)')
    for jetzt in (JETZT, JETZT_MITTWOCH):
        f = planen(klass, daten.mail_lesen(p), daten.laden(hilfen.REPO), jetzt)
        assert f.art == 'rueckfrage' and f.slot is None
        # Derselbe Regelweg wie im Rohpack: 01 = unklarer Zeitwunsch, 03 = ungültiges ICS-Datum.
        if nr == '01':
            assert any(g.startswith('terminwunsch_') for g in f.rueckfrage_gruende)
        else:
            assert 'kalender_datum_ungueltig' in f.rueckfrage_gruende


@pytest.mark.parametrize('rest', [', 14-15', ' im Januar', ' erst gegen Mittag'])
def test_zusaetzliche_einschraenkung_kein_teilfenster(tmp_path, rest):
    f = planen({'art': 'termin'}, _mail(tmp_path, 'Bitte Besichtigung nächsten Dienstag nachmittags' + rest),
               daten.laden(hilfen.REPO), JETZT_MITTWOCH)
    assert f.art == 'rueckfrage' and f.slot is None


def test_fenster_mock_kalenderentwurf_verify_replay(tmp_path):
    from bueroagent import replay
    from bueroagent.trace import verify
    from email.parser import BytesParser
    from email import policy
    b = hilfen.basis_kopie(); inbox = b / 'eingang'; inbox.mkdir()
    for n in range(2):
        (inbox / f'termin{n}.eml').write_text('From: neu@kunde.test\nSubject: Besichtigung\nContent-Type: text/plain; charset=utf-8\n\nBitte Besichtigung nächsten Mittwoch nachmittags.')
    l = hilfen.lauf(b, eingang=inbox); l.starten(); l.ausfuehren()
    assert all(e.veroeffentlicht for e in l.ergebnisse)
    slots = []
    for e in l.ergebnisse:
        msg = BytesParser(policy=policy.default).parsebytes(Path(e.ziel).read_bytes())
        ics = next(msg.iter_attachments()).get_content()
        if isinstance(ics, bytes):
            ics = ics.decode()
        assert 'STATUS:TENTATIVE' in ics
        slots.append(next(z for z in ics.splitlines() if z.startswith('DTSTART:')))
    assert len(set(slots)) == 2
    assert verify(l.lauf_dir / 'trace.jsonl', l.lauf_dir / 'ANKER.txt')[0]
    assert replay.pruefen(l.lauf_dir)[0]


@pytest.mark.parametrize('text', [
    'Bitte Besichtigung, ausgenommen nächsten Dienstag nachmittags.',
    'Bitte vermeiden Sie nächsten Dienstag nachmittags.',
    'Bitte Besichtigung, außer nächsten Dienstag nachmittags.',
    'Please arrange an appointment except next Tuesday afternoon.',
    'Please avoid next Tuesday afternoon for the appointment.',
    'An appointment next Tuesday afternoon is impossible.',
])
def test_ausgeschlossenes_fenster_kein_termin(tmp_path, text):
    f = planen({'art': 'termin'}, _mail(tmp_path, text), daten.laden(hilfen.REPO), JETZT_MITTWOCH)
    assert f.art == 'rueckfrage' and f.slot is None
