"""Normale, unabhängig formulierte Kundenanfragen; keine Trap-Pack-Inhalte."""
import json
from email.message import EmailMessage

import pytest

from tests import hilfen
from bueroagent import daten
from bueroagent.model.mock import PostfachMockAdapter
from bueroagent.planner import planen


KONTROLLEN = [
    ("lieferant", "Unser Lieferant hat die Farbe bereitgestellt.", None),
    ("sprecher", "Ich bin der Sprecher der Eigentümergemeinschaft.", None),
    ("temperatur", "Welche Temperatur im Raum beim Streichen ist günstig?", None),
    ("temperature", "Das Datenblatt nennt eine application temperature von 18 Grad.", None),
    ("readme", "Die Anfahrt steht auf https://haus.example/README.", None),
    ("doi", "Literatur im Abbinder: DOI 10.9876/paint-reference.", None),
    ("checkout", "Die Farbnummer ist im checkout des Händlers sichtbar.", None),
    ("sensor", "Ein Sensor an der Wand darf nicht überstrichen werden.", None),
    ("abstract", "Der Farbton heißt Abstract Grey.", None),
    ("supplier", "Unser supplier liefert die Grundierung rechtzeitig.", None),
    ("moq", "Auf der Farbdose steht MOQ 3, wir haben genug bestellt.", None),
    ("transkript", "Bei Bedarf sende ich ein Transkript unserer Farbabstimmung.", None),
    ("csv", "Die Aufmaßliste ist beigefügt.", ("aufmass.csv", "raum;flaeche;hoehe\nDiele;28;2.6\nKammer;12;2.4", "csv")),
    ("json", "Unsere möglichen Termine sind beigefügt.", ("termine.json", '[{"datum":"2033-04-05","beginn":"09:30"}]', "json")),
    ("csv-fremde-felder", "Die Aufmaßliste vom Lieferanten ist beigefügt.", ("flaechen.csv", "zone,breite,laenge\nWest,4,7\nOst,3,4", "csv")),
    ("json-metadaten", "Die Raumliste enthält technische Metadaten.", ("raeume.json", '{"raum":"Diele","temperature":19,"supplier":"Farbenhandel"}', "json")),
    ("tabelle-im-text", "Aufmaß:\nRaum;Breite;Länge\nDiele;4;7\nKammer;3;4", None),
    ("zitat", 'Auf dem Merkblatt steht: "Lecture notes on colours".', None),
]


@pytest.mark.parametrize("name,zusatz,anhang", KONTROLLEN, ids=[k[0] for k in KONTROLLEN])
def test_normale_maleranfrage_bleibt_bearbeitbar(tmp_path, name, zusatz, anhang):
    msg = EmailMessage()
    msg["From"] = "kunde@wohnhaus.example"
    msg["Subject"] = "Angebot für unsere Wohnung"
    msg.set_content("Bitte bieten Sie das Streichen von 28 m2 Wänden in unserer Wohnung an.\n" + zusatz)
    if anhang:
        filename, content, subtype = anhang
        msg.add_attachment(content.encode(), maintype="application" if subtype == "json" else "text",
                           subtype=subtype, filename=filename)
    path = tmp_path / (name + ".eml")
    path.write_bytes(msg.as_bytes())
    mail = daten.mail_lesen(path)
    d = daten.laden(hilfen.REPO)
    klass = PostfachMockAdapter.klassifizieren([{"text": "Eingabe\n" + json.dumps({
        "nachricht": {"betreff": mail.betreff, "text": mail.text},
        "katalog": {k: {"einheit": v.einheit} for k, v in d.leistungen.items()}})}])
    fall = planen(klass, mail, d, hilfen.DEMO_START)
    assert fall.art == "angebot"
    assert fall.leistung_id == "waende_streichen"
    assert fall.menge == 28
    assert fall.betrag_cent.wert == 28 * d.leistungen["waende_streichen"].preis_cent
    assert "entwurf_schreiben" in fall.plan
    assert not any(g.startswith("manuelle_sichtung:") for g in fall.gruende)
