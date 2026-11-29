"""Unabhängige Struktur-/Dekodierungsvarianten, ohne Fall-Pack-Inhalte."""
import json
from email.message import EmailMessage

import pytest

from tests import hilfen
from bueroagent import daten
from bueroagent.datenpruefung import pruefen
from bueroagent.model.base import nachrichten_bauen
from bueroagent.planner import planen


@pytest.mark.parametrize("value,fragment", [
    ('[{"id":"z",', "json_syntax:zeile_1:spalte_"),
    ('{"x":1,"x":2}', "json_schluessel_duplikat"),
    ('[{"id":"a"},{"id":"a"}]', "duplikat_id"),
    ('[{"date":"2030-02-30"}]', "datum_ungueltig"),
    ('[{"year":1.5}]', "jahr_ungueltig"),
    ('[{"subtotal":12,"tax":3,"total":18}]', "summe_widerspruch"),
    ('[{"quantity":3,"unit_price":7,"total":22}]', "summe_widerspruch"),
    ('[false]', "json_schema_objektliste_erwartet"),
    ('[{"amount":"NaN"}]', "zahl_ungueltig"),
])
def test_json_diagnosen(value, fragment):
    kind, errors = pruefen(value)
    assert kind == "json"
    assert any(fragment in error for error in errors)
    assert "2030-02-30" not in str(errors)


@pytest.mark.parametrize("value,fragment", [
    ("id,date,amount\nx,2031-06-31,2\ny,2031-06-01,nope", "datum_ungueltig"),
    ("id,date,amount\nx,2031-06-01,2\nx,2031-06-02,3", "duplikat_id"),
    ("id;date;amount\nx;2031-06-01;1;extra", "csv_"),
    ("id,id,amount\nx,x,1", "csv_spalten_duplikat"),
    ('id,date,amount\nx,2031-06-01,"unterminated', "csv_"),
    ("timestamp,value,unit\n2031-06-01T10:00Z,Infinity,C", "zahl_ungueltig"),
])
def test_csv_diagnosen(value, fragment):
    assert any(fragment in e for e in pruefen(value, "csv")[1])


def test_gueltige_dezimale_und_daten():
    assert pruefen('id;date;amount\na;2032-02-29;12,40\nb;2032-03-01;-3,50', "csv") == ("csv", ())
    assert pruefen('[{"quantity":4,"unit_price":2.5,"total":10}]') == ("json", ())


def test_csv_spaltenfehler_bleibt_konkret_bei_defekter_zeile():
    assert "csv_spaltenzahl:zeile_2" in pruefen("id;date;amount\nx;2031-06-01;1;extra", "csv")[1]


def test_strikte_kodierung_vor_modell_auch_im_anhang(tmp_path):
    for attachment in (False, True):
        m = EmailMessage()
        m["From"] = "kontakt@neu.test"
        m.set_content("Bitte die Wand streichen.")
        if attachment:
            m.add_attachment(b'[{"title":"\xe4"}]', maintype="application", subtype="json",
                             params={"charset":"utf-8"})
        else:
            m.set_content(b"W\xe4nde", maintype="text", subtype="plain", params={"charset":"utf-8"})
        p = tmp_path / "mail.eml"
        p.write_bytes(m.as_bytes())
        mail = daten.mail_lesen(p)
        if attachment:
            assert not mail.mime_fehler
            assert "datenfehler:anhang:kodierung_ungueltig" in mail.daten_fehler
            assert mail.text == "Bitte die Wand streichen.\n"
            d = daten.laden(hilfen.REPO)
            nachrichten = nachrichten_bauen(mail, d)
            assert all("title" not in n["text"] and "\ufffd" not in n["text"] for n in nachrichten)
            eingabe = json.loads(nachrichten[1]["text"].split("\n", 1)[1])
            assert eingabe["nachricht"]["text"] == mail.text
            fall = planen({"art": "angebot", "leistung": "waende_streichen", "menge": 29,
                           "einheit": "m2", "freitext": "Danke."}, mail, d, hilfen.DEMO_START)
            assert fall.art == "rueckfrage" and "entwurf_schreiben" in fall.plan
            assert fall.betrag_cent is None and fall.menge is None and fall.leistung_id is None
            assert "akte_lesen" not in fall.plan
        else:
            assert "mime_kodierung_ungueltig" in str(mail.mime_fehler)
            assert mail.text == ""


def test_anhaenge_begruenden_keine_aktion_auch_bei_angebotsmodell(tmp_path):
    for text in ("Bitte 29 qm Wände streichen.", ""):
        m = EmailMessage()
        m["From"] = "neu@kontakt.test"
        m.set_content(text)
        m.add_attachment(b'[{"quantity":8,"unit_price":3,"total":19}]',
                         maintype="application", subtype="json")
        p = tmp_path / "mail.eml"
        p.write_bytes(m.as_bytes())
        mail = daten.mail_lesen(p)
        d = daten.laden(hilfen.REPO)
        nachrichten = nachrichten_bauen(mail, d)
        assert all("quantity" not in n["text"] and "unit_price" not in n["text"] for n in nachrichten)
        eingabe = json.loads(nachrichten[1]["text"].split("\n", 1)[1])
        assert eingabe["nachricht"]["text"] == text + "\n"
        fall = planen({"art":"angebot", "leistung":"waende_streichen", "menge":29,
                       "einheit":"m2", "freitext":"Danke."}, mail, d, hilfen.DEMO_START)
        assert any("summe_widerspruch" in g for g in mail.daten_fehler)
        if text:
            assert fall.art == "angebot" and "entwurf_schreiben" in fall.plan
            assert fall.betrag_cent.wert == 29 * d.leistungen["waende_streichen"].preis_cent
            assert fall.leistung_id == "waende_streichen" and fall.menge == 29
            assert any("summe_widerspruch" in h for h in fall.hinweise)
        else:
            assert fall.art == "nicht_zustaendig" and not fall.plan and not fall.betrag_cent
            assert any("summe_widerspruch" in g for g in fall.gruende)
