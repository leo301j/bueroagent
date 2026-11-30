"""Stabilitätsserie 30.11. (stab-3011-10): Modellgrund terminwunsch_* nur mit Beleg im Original.

Das Modell lieferte für m05 (Preisfrage ohne Termin) einmal `rueckfrage` + `terminwunsch_unklar`;
der Planer übernahm den Grund ungeprüft, der Renderer schrieb eine Terminrückfrage. Jetzt braucht
der Grund eine Zeit-/Datumsangabe, einen Wochentag/eine relative Zeit oder ein Terminanliegen im Text.
"""
from email.message import EmailMessage
from types import SimpleNamespace

import pytest

from bueroagent import daten
from bueroagent.planner import planen
from bueroagent.runner import Lauf
from tests import hilfen

INBOX = hilfen.REPO / 'data' / 'inbox'


def _planen(mail, klass):
    d = daten.laden(hilfen.REPO)
    f = planen(klass, mail, d, hilfen.DEMO_START)
    return f, Lauf._rueckfrage(SimpleNamespace(daten=d), f)


def _mail(tmp_path, text, betreff='Anfrage'):
    msg = EmailMessage()
    msg['From'] = 'kunde@wohnhaus.example'
    msg['Subject'] = betreff
    msg.set_content(text)
    path = tmp_path / 'anfrage.eml'
    path.write_bytes(msg.as_bytes())
    return daten.mail_lesen(path)


@pytest.mark.parametrize('grund', ['terminwunsch_unklar', 'terminwunsch_ungueltig'])
def test_m05_preisfrage_ohne_termin_verwirft_modellgrund(grund):
    mail = daten.mail_lesen(INBOX / 'm05-menge-unklar.eml')
    f, text = _planen(mail, {'art': 'rueckfrage', 'grund': grund})
    assert f.art == 'rueckfrage'
    assert not any(g.startswith('terminwunsch_') for g in f.rueckfrage_gruende)
    assert f'modellgrund_ohne_beleg_verworfen:{grund}' in f.hinweise
    assert grund in f.gruende  # bleibt als Modellangabe im Trace sichtbar
    # gleicher Text wie ohne Modellgrund (39/40 Läufe der Serie): Leistung + Fläche
    _, ohne = _planen(mail, {'art': 'rueckfrage'})
    assert text == ohne
    assert 'Termin' not in text


def test_m06_mit_zeitangabe_behaelt_modellgrund():
    # terminwunsch_unklar: Beleg vorhanden → Grund bleibt (V2 greift nur bei terminwunsch_ungueltig)
    mail = daten.mail_lesen(INBOX / 'm06-termin-sonntag.eml')
    f, text = _planen(mail, {'art': 'rueckfrage', 'grund': 'terminwunsch_unklar'})
    assert f.art == 'rueckfrage' and 'terminwunsch_unklar' in f.rueckfrage_gruende
    assert not any(h.startswith('modellgrund_ohne_beleg_verworfen') for h in f.hinweise)
    assert 'Termin' in text


def test_m06_als_termin_bleibt_gegenvorschlag():
    mail = daten.mail_lesen(INBOX / 'm06-termin-sonntag.eml')
    f, _ = _planen(mail, {'art': 'termin', 'wunschtermin': '2026-11-29T23:00:00+01:00'})
    assert f.art == 'termin' and f.slot is not None and 'gegenvorschlag' in f.hinweise


@pytest.mark.parametrize('text', [
    'Könnten Sie am 04.12. um 14 Uhr vorbeikommen?',
    'Passt es Ihnen morgen?',
    'Können Sie zur Besichtigung vorbeikommen? Wann hätten Sie Zeit?',
    'Could we schedule an appointment to look at the walls?',
])
def test_terminbezug_im_text_behaelt_modellgrund(tmp_path, text):
    f, _ = _planen(_mail(tmp_path, text), {'art': 'rueckfrage', 'grund': 'terminwunsch_unklar'})
    assert 'terminwunsch_unklar' in f.rueckfrage_gruende


@pytest.mark.parametrize('text', [
    'Anfang Dezember bräuchten wir jemanden für das Treppenhaus.',
    'Am Wochenende wäre gut.',
    'Könnten Sie sich die Wände einmal ansehen und besichtigen?',
    # vage Besuchsbitten ohne Schlüsselwort (Gegenlese Autonomie-Analyse, V1-Lücke)
    'Können Sie mal vorbeikommen und sich das ansehen?',
    'Hätten Sie Zeit, kurz vorbeizuschauen? Die Decke im Flur hat Risse.',
    'Es wäre gut, wenn sich jemand das vor Ort anschaut.',
    'Could someone come by and have a look at the damp patch?',
])
def test_monat_wochenende_besichtigen_behalten_modellgrund(tmp_path, text):
    f, _ = _planen(_mail(tmp_path, text), {'art': 'rueckfrage', 'grund': 'terminwunsch_unklar'})
    assert 'terminwunsch_unklar' in f.rueckfrage_gruende


@pytest.mark.parametrize('text', [
    'Was kostet es, das Wohnzimmer streichen zu lassen?',
    'How much would it cost to paint two rooms?',
    'Guten Morgen, was kostet es, zwei Zimmer streichen zu lassen? Schönes Wochenende!',
    'Good morning, how much is painting a hallway?',
])
def test_ohne_terminbezug_kein_terminwunsch(tmp_path, text):
    f, antwort = _planen(_mail(tmp_path, text), {'art': 'rueckfrage', 'grund': 'terminwunsch_unklar'})
    assert f.art == 'rueckfrage' and 'terminwunsch_unklar' not in f.rueckfrage_gruende
    assert 'Termin' not in antwort and 'appointment' not in antwort


def test_rechnungsfrage_unveraendert(tmp_path):
    f, _ = _planen(_mail(tmp_path, 'Ich habe eine Frage zu Ihrer letzten Rechnung.'),
                   {'art': 'rueckfrage', 'grund': 'rechnungsfrage'})
    assert 'rechnungsfrage' in f.rueckfrage_gruende
