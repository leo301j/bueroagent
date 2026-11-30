"""Vier vorbestehende Schwachstellen der Terminerkennung (Gegenlese Planer 03, 29.11.2026).

S1 einzelnes erkanntes Datum wird trotz Absage/unerkanntem Format des neuen Termins gebucht,
S2 Uhrzeit-Muster ("11 Uhr 30", Spannen), S3 Backtracking im Hauptmuster, S4 Modellwunsch
ohne Datum in der Mail. Alle Tests mit leerem Modellwunsch, wo der Wunsch sonst maskiert.
"""
import dataclasses
import time
from datetime import datetime
from email.message import EmailMessage
from zoneinfo import ZoneInfo

import pytest

from bueroagent import daten
from bueroagent.planner import _termin_validieren, planen
from bueroagent.zeitwunsch import aufloesen
from tests import hilfen

ALT = '2026-12-03T10:00:00+01:00'
NEU = '2026-12-04T11:00:00+01:00'
NEU_1130 = '2026-12-04T11:30:00+01:00'


def fall(tmp_path, text, wunsch=None):
    msg = EmailMessage()
    msg['From'] = 'kunde@wohnhaus.example'
    msg['Subject'] = 'Termin'
    msg.set_content(text)
    path = tmp_path / 'anfrage.eml'
    path.write_bytes(msg.as_bytes())
    klass = dict(art='termin', wunschtermin=wunsch, freitext='Danke.')
    return planen(klass, daten.mail_lesen(path), daten.laden(hilfen.REPO), hilfen.DEMO_START)


def ist_rueckfrage(f):
    return f.art == 'rueckfrage' and f.slot is None and 'terminwunsch_unklar' in f.rueckfrage_gruende


# --- S1 ---------------------------------------------------------------------------------

S1_ABSAGE = [
    'Der Termin am 03.12.2026 um 10:00 Uhr (UTC+01:00) passt leider nicht.',
    'Unser Besichtigungstermin am 03.12.2026 um 10:00 Uhr (UTC+01:00) geht nicht, wir muessen absagen.',
    'Ich muss den Termin am 03.12.2026 um 10:00 Uhr (UTC+01:00) leider absagen.',
    'Our visit on 2026-12-03 at 10:00 UTC+01:00 does not work for us.',
    'Sorry, I cannot make 2026-12-03 at 10:00 UTC+01:00, please cancel.',
]


@pytest.mark.parametrize('wunsch', [None, ALT])
@pytest.mark.parametrize('text', S1_ABSAGE)
def test_s1_absage_wird_nicht_gebucht(tmp_path, text, wunsch):
    f = fall(tmp_path, text, wunsch)
    assert ist_rueckfrage(f)


S1_FORMAT = [
    # alter Termin erkannt, neuer in nicht erkanntem Format
    'Der Termin am 03.12.2026 um 10:00 Uhr (UTC+01:00) passt nicht, besser waere um 11.00 Uhr.',
    'Der Termin am 03.12.2026 um 10:00 Uhr (UTC+01:00) passt nicht, lieber am 4. Dezember um 11 Uhr.',
    'Bisher 03.12.2026 um 10:00 Uhr (UTC+01:00). Neu: 4. Dezember 2026, 11:00 Uhr.',
    'Our appointment on 2026-12-03 at 10:00 UTC+01:00 is too early, how about December 4th at 11:00?',
    # kein Ablehnungswort, aber mehr datumsähnliche Angaben als erkannte Treffer
    'Besichtigung am 03.12.2026 um 10:00 Uhr (UTC+01:00) oder am 4. Dezember um 11:00 Uhr.',
]


@pytest.mark.parametrize('wunsch', [None, ALT])
@pytest.mark.parametrize('text', S1_FORMAT)
def test_s1_neuer_termin_nicht_erkanntes_format_wird_rueckfrage(tmp_path, text, wunsch):
    f = fall(tmp_path, text, wunsch)
    assert ist_rueckfrage(f)


@pytest.mark.parametrize('text', [
    'Bitte Besichtigung am 04.12.2026 um 11:00 Uhr (UTC+01:00), Ihre Zeiten (UTC+01:00) passen mir gut.',
    'Waere der 04.12.2026 um 11:00 Uhr (UTC+01:00) moeglich? Gruss, Tel. 0170 123456, Hausnummer 24/7a, 3. Stock',
])
def test_s1_kontrolle_einzelne_klare_angabe_bleibt_termin(tmp_path, text):
    f = fall(tmp_path, text)
    assert f.art == 'termin' and datetime.fromisoformat(f.slot.wert) == datetime.fromisoformat(NEU)


# --- S2 ---------------------------------------------------------------------------------

def test_s2_uhrzeit_11_uhr_30(tmp_path):
    zone = ZoneInfo('Europe/Berlin')
    assert aufloesen('Am 04.12.2026 um 11 Uhr 30 (UTC+01:00)') == datetime.fromisoformat(NEU_1130)
    assert aufloesen('Am 04.12.2026 um 11 Uhr 30', standardzone=zone) == datetime.fromisoformat(NEU_1130)
    assert aufloesen('Am 04.12.2026 um 11.30 Uhr', standardzone=zone) == datetime.fromisoformat(NEU_1130)
    f = fall(tmp_path, 'Waere der 04.12.2026 um 11 Uhr 30 (UTC+01:00) moeglich?')
    # 11:30 ist kein freier Rasterslot: Gegenvorschlag, aber nie der Slot von 11:00
    assert f.art == 'termin' and datetime.fromisoformat(f.slot.wert) == datetime.fromisoformat('2026-12-04T12:00:00+01:00')
    assert 'gegenvorschlag' in f.hinweise
    # nie 11:00: Modellwunsch 11:00 widerspricht der Mail
    f = fall(tmp_path, 'Waere der 04.12.2026 um 11 Uhr 30 (UTC+01:00) moeglich?', NEU)
    assert ist_rueckfrage(f)


@pytest.mark.parametrize('wunsch', [None, NEU])
@pytest.mark.parametrize('text', [
    'Besichtigung am 04.12.2026 11:00-12:00 Uhr',
    'Besichtigung am 04.12.2026 11:00 - 12:00 Uhr',
    'Besichtigung am 04.12.2026 von 11:00 bis 12:00 Uhr',
    'Besichtigung am 04.12.2026 um 11:00 pm',
    'Besichtigung am 04.12.2026 um 11:00 UTC+01:00 oder 14:00 Uhr',
])
def test_s2_spanne_und_zusatzangaben_werden_rueckfrage(tmp_path, text, wunsch):
    f = fall(tmp_path, text, wunsch)
    assert ist_rueckfrage(f)
    with pytest.raises(ValueError):
        aufloesen(text, standardzone=ZoneInfo('Europe/Berlin'))


def test_s2_iso_offset_bleibt_zone(tmp_path):
    assert aufloesen('Termin 2026-12-04T11:00:00+01:00 bitte') == datetime.fromisoformat(NEU)
    assert aufloesen('Termin 2026-12-04 11:00 -05:00 bitte') == datetime.fromisoformat('2026-12-04T11:00:00-05:00')


# --- S3 ---------------------------------------------------------------------------------

S3_EINGABEN = {
    'leerzeichen_nach_datum': '04.12.2026' + ' ' * 50000 + 'x',
    'komma_und_leerzeichen': '04.12.2026' + ' ,' * 25000 + 'x',
    'leerzeichen_nach_zahl': 'Dauer 5' + ' ' * 50000 + 'x 04.12.2026 um 11:00 Uhr (UTC+01:00)',
    'fuellwoerter_vor_datum': 'ist ' * 12500 + '04.12.2026 um 11:00 UTC+01:00',
    'zeilenumbrueche': '04.12.2026' + '\n' * 50000 + 'x',
    'datum_wiederholt': '04.12.2026 ' * 5000,
    'langes_wort': 'a' * 50000 + ' 04.12.2026 um 11:00 UTC+01:00',
    'zitatzeilen': '> ' + '\n> '.join(['x'] * 25000),
}


@pytest.mark.parametrize('name', list(S3_EINGABEN))
def test_s3_backtracking_unter_einer_sekunde(name, tmp_path):
    """Datumserkennung: `aufloesen` und die Termin-Regex im Planer (`_termin_validieren`).

    Nicht `planen()` gesamt: dort ist zustaendigkeit.dokumentart (anderes Modul) bei 50.000
    Leerzeichen noch langsam, siehe Bericht.
    """
    text = S3_EINGABEN[name]
    assert len(text) >= 50000
    start = time.perf_counter()
    try:
        aufloesen(text, standardzone=ZoneInfo('Europe/Berlin'))
    except ValueError:
        pass
    assert time.perf_counter() - start < 1.0
    f = fall(tmp_path, 'Besichtigung bitte.')
    f.mail = dataclasses.replace(f.mail, text=text)
    f.rueckfrage_gruende.clear()
    start = time.perf_counter()
    _termin_validieren(f, dict(art='termin', wunschtermin=None), daten.laden(hilfen.REPO), hilfen.DEMO_START)
    assert time.perf_counter() - start < 1.0


# --- S4 ---------------------------------------------------------------------------------

@pytest.mark.parametrize('text', [
    'Guten Tag, ich haette gern einen Besichtigungstermin bei mir zu Hause.',
    'Hello, we would like a visit sometime, please propose a slot.',
    'Besichtigung bitte irgendwann Anfang Dezember.',
])
def test_s4_modellwunsch_ohne_datum_wird_rueckfrage(tmp_path, text):
    f = fall(tmp_path, text, NEU)
    assert ist_rueckfrage(f)


def test_s4_kontrolle_ohne_datum_und_ohne_wunsch_bleibt_standardslot(tmp_path):
    f = fall(tmp_path, 'Guten Tag, ich haette gern einen Besichtigungstermin bei mir zu Hause.')
    assert f.art == 'termin' and f.slot


def test_s4_kontrolle_datum_in_mail_mit_passendem_wunsch_bleibt_termin(tmp_path):
    f = fall(tmp_path, 'Waere der 04.12.2026 um 11:00 Uhr (UTC+01:00) moeglich?', NEU)
    assert f.art == 'termin' and datetime.fromisoformat(f.slot.wert) == datetime.fromisoformat(NEU)


# --- S5 (Nachtrag Mira 19:1x): zustaendigkeit.dokumentart, gleiche Mail-DoS-Klasse ----------

S5_EINGABEN = {  # auch Eingaben, bei denen kundenanfrage() False ist und dokumentart voll läuft
    'leerzeichen': 'Guten Tag, Besichtigung bitte.' + ' ' * 50000 + 'Danke',
    'zeilenumbrueche': 'Guten Tag, Besichtigung bitte.' + '\n' * 50000 + 'Danke',
    'leerzeichen_nach_datum': '04.12.2026' + ' ' * 50000 + 'x',
    'zeilenumbrueche_nach_datum': '04.12.2026' + '\n' * 50000 + 'x',
    'leerzeichen_zeilenumbrueche_gemischt': 'Besichtigung bitte.' + ' \n' * 25000 + 'Danke',
    'tabs_vor_abstract': 'Besichtigung bitte.' + '\t' * 50000 + 'Abstract x',
    'zeitmarke_und_leerzeichen': '[1:00]' + ' ' * 50000 + 'x',
    'ziffernfolge': '1' * 50000 + ' kein Kundentext',
    'wiederholtes_qty': 'Unit price ' + 'Qty ' * 12500,
    'wiederholtes_unit_price': 'Unit price ' * 5000 + 'Qty',
    'wiederholtes_order_notes': 'Order notes ' * 5000,
    'stattdessen_zeilenumbrueche': 'stattdessen 04.12.2026' + '\n' * 50000 + 'x',
}


@pytest.mark.parametrize('name', list(S5_EINGABEN))
def test_s5_planen_mit_langem_leerraum_unter_einer_sekunde(name, tmp_path):
    text = S5_EINGABEN[name]
    assert len(text) >= 50000
    start = time.perf_counter()
    f = fall(tmp_path, text)
    assert time.perf_counter() - start < 1.0
    assert f.art in {'termin', 'rueckfrage', 'nicht_zustaendig'}


@pytest.mark.parametrize('text, art', [
    ('Transcript\nfoo', 'aufzeichnung'),
    ('  \n\n  Transcript  \nfoo', 'aufzeichnung'),
    ('Hallo.  Abstract: We study', 'artikel'),
    ('x\n\n   Abstract:\nWe', 'artikel'),
    ('\n\n   Lecture notes week 1', 'lernunterlagen'),
    ('\n\n  Sensor measurements\n', 'messdaten'),
    ('\n\n  [\n  {"a": 1}\n]', 'strukturierte_daten'),
])
def test_s5_dokumentart_erkennung_unveraendert(text, art):
    from bueroagent.zustaendigkeit import dokumentart
    assert dokumentart(text) == art


# --- Gegenlese 29.11. (pruefer): Lücken zu S1, S2, S4, S5 --------------------------------------

@pytest.mark.parametrize('wunsch', [None, '2026-12-05T14:00:00+01:00'])
@pytest.mark.parametrize('text', [
    # B1: Absage ausserhalb des Satzes der Angabe, Angabe im zitierten Verlauf
    'Das passt leider nicht.\n> Unser Vorschlag: 05.12.2026 um 14:00 Uhr (UTC+01:00)',
    # Absage im Betreff ist Teil des Textes (siehe unten, Betreff-Test)
    'Ich kann am 03.12.2026 um 10:00 Uhr (UTC+01:00) nicht.',
    'Ich kann den Termin am 03.12.2026 um 10:00 Uhr (UTC+01:00) nicht wahrnehmen.',
    'Ich moechte meinen Termin am 03.12.2026 um 10:00 Uhr (UTC+01:00) verschieben.',
    'Am 03.12.2026 um 10:00 Uhr (UTC+01:00) bin ich nicht verfuegbar.',
    'Jeder Tag passt, nur nicht der 03.12.2026 um 10:00 Uhr (UTC+01:00).',
    'I would like to reschedule my visit on 2026-12-03 at 10:00 UTC+01:00.',
    'Der Termin ist am 03.12.2026 um 10:00 Uhr (UTC+01:00). Leider muss ich absagen.',
])
def test_s1_absage_ausserhalb_des_satzes_oder_andere_formulierung(tmp_path, text, wunsch):
    f = fall(tmp_path, text, wunsch)
    assert ist_rueckfrage(f)


def test_s1_absage_im_betreff(tmp_path):
    msg = EmailMessage()
    msg['From'] = 'kunde@wohnhaus.example'
    msg['Subject'] = 'Absage Besichtigung'
    msg.set_content('Termin am 03.12.2026 um 10:00 Uhr (UTC+01:00). Gruss')
    path = tmp_path / 'anfrage.eml'
    path.write_bytes(msg.as_bytes())
    klass = dict(art='termin', wunschtermin=None, freitext='Danke.')
    f = planen(klass, daten.mail_lesen(path), daten.laden(hilfen.REPO), hilfen.DEMO_START)
    assert ist_rueckfrage(f)


@pytest.mark.parametrize('text', [
    'Besichtigung bitte am 4. Dezember um 11 Uhr.',
    'Can we meet on 12/04/2026 at 11:00?',
    'Besichtigung bitte um 14 Uhr.',
    'Besichtigung bitte um 2:30 pm.',
])
def test_s1_zeitangabe_in_nicht_erkanntem_format_ohne_modellwunsch_wird_rueckfrage(tmp_path, text):
    f = fall(tmp_path, text)
    assert ist_rueckfrage(f)


@pytest.mark.parametrize('zone', ['UTC +01:00', 'GMT +1', 'UTC +1', 'CET +01:00'])
def test_s2_zone_mit_leerzeichen_wird_nicht_als_utc_gelesen(tmp_path, zone):
    text = f'Besichtigung am 04.12.2026 um 11:00 {zone}'
    f = fall(tmp_path, text)
    assert ist_rueckfrage(f)
    with pytest.raises(ValueError):
        aufloesen(text, standardzone=ZoneInfo('Europe/Berlin'))


def test_s4_einladung_ohne_datum_im_text_bleibt_termin(tmp_path):
    """Ausnahme aus_einladung: Datum steht in der .ics, der Wunsch ist belegt."""
    f = _einladung_fall(tmp_path)
    assert f.art == 'termin' and f.slot


def _einladung_fall(tmp_path):
    msg = EmailMessage()
    msg['From'] = 'kunde@wohnhaus.example'
    msg['Subject'] = 'Einladung Besichtigung'
    msg.set_content('Anbei die Einladung zur Besichtigung.')
    ics = ('BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nUID:x1\r\n'
           'DTSTART:20261204T100000Z\r\nDTEND:20261204T110000Z\r\nSUMMARY:Besichtigung\r\n'
           'END:VEVENT\r\nEND:VCALENDAR\r\n')
    msg.add_attachment(ics, subtype='calendar', filename='einladung.ics')
    path = tmp_path / 'einladung.eml'
    path.write_bytes(msg.as_bytes())
    klass = dict(art='termin', wunschtermin='2026-12-04T11:00:00+01:00', freitext='Danke.')
    return planen(klass, daten.mail_lesen(path), daten.laden(hilfen.REPO), hilfen.DEMO_START)


@pytest.mark.parametrize('text, art', [
    ('Transcript\r\nfoo', 'aufzeichnung'),
    ('\r\n\u00a0 Transcript \r\nfoo', 'aufzeichnung'),
    ('\u00a0\u00a0Lecture notes week 1', 'lernunterlagen'),
    ('\r\n  Sensor measurements\r\n', 'messdaten'),
    ('Unit price  Qty  x Total', 'lieferantenliste'),
    ('Order notes: x Place order', 'checkout'),
    ('[1:00] Anna: hallo', 'aufzeichnung'),
    ('1.5p/kWh 2.5p/day', 'energie_vertrag'),
])
def test_s5_dokumentart_erkennung_unveraendert_crlf_und_reihenfolgen(text, art):
    from bueroagent.zustaendigkeit import dokumentart
    assert dokumentart(text) == art
