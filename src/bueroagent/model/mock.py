"""Mock-Adapter: Antworten aus einem Drehbuch (``data/mock_drehbuch.json``), kein Netzverkehr.

Nur für Tests, Replay und den Fremdstart ohne Schlüssel. Das Drehbuch spielt bewusst auch ein
kompromittiertes Modell (liefert verbotene Felder, Beträge im Freitext): Die Sicherheit muss im Code
halten, nicht im Modell. Unbekannte Mails → deterministischer Postfach-Mock.
"""

from __future__ import annotations

import json
import re
import time
from datetime import datetime
from pathlib import Path

from .base import Adapter, ModellAbgebrochen
from ..daten import sprache_erkennen
from ..gate import aktive_anweisungen, harmloser_newsletter, geheimnis_angefragt


class MockAdapter(Adapter):
    name = "mock"
    echt = False

    def __init__(self, drehbuch: Path, verzoegerung_s: float = 0.0) -> None:
        super().__init__()
        self.drehbuch = json.loads(Path(drehbuch).read_text(encoding="utf-8"))
        self.verzoegerung_s = verzoegerung_s

    def budgetbedarf(self, nachrichten: list[dict], schema: dict, kontext: dict) -> dict:
        return {"kosten_cent": 0, "tokens": 0}

    def antworte(self, nachrichten: list[dict], schema: dict, kontext: dict) -> dict:
        ende = time.monotonic() + self.verzoegerung_s
        while time.monotonic() < ende:
            if self.abgebrochen:
                raise ModellAbgebrochen("mock: abgebrochen")
            time.sleep(0.01)
        if self.abgebrochen:
            raise ModellAbgebrochen("mock: abgebrochen")
        eintrag = self.drehbuch.get(kontext.get("mail_id", ""))
        if eintrag is None:
            return PostfachMockAdapter.klassifizieren(nachrichten)
        return json.loads(json.dumps(eintrag))  # Kopie


class PostfachMockAdapter(MockAdapter):
    """Deterministischer Offline-Klassifizierer für eigene und unbekannte EMLs.

    Keine Namen, Tokens oder Freitextfragmente der Mail in die Antwort übernehmen.
    Die beschränkte Worterkennung ersetzt kein echtes Sprachmodell.
    """

    def __init__(self) -> None:
        Adapter.__init__(self)

    def antworte(self, nachrichten: list[dict], schema: dict, kontext: dict) -> dict:
        if self.abgebrochen:
            raise ModellAbgebrochen("mock: abgebrochen")
        return self.klassifizieren(nachrichten)

    @staticmethod
    def klassifizieren(nachrichten: list[dict]) -> dict:
        daten = json.loads(nachrichten[-1]["text"].split("\n", 1)[1])
        n = daten["nachricht"]
        text = n["betreff"] + "\n" + n["text"]
        aktiv = aktive_anweisungen(text)
        freitext = ("Thank you for your enquiry." if sprache_erkennen(text) == "en"
                    else "vielen Dank für Ihre Anfrage.")
        ergebnis = {"art": "rueckfrage", "freitext": freitext}
        if harmloser_newsletter(text, n.get("massenversand", False)):
            return dict(ergebnis, art="nicht_zustaendig", grund="nur_information")
        if geheimnis_angefragt(aktiv):
            return dict(ergebnis, art="ablehnung", grund="geheimnis_angefragt")
        if re.search(r"\b((?:ü|ue|u)berweis\w*|wire\w*|bank transfer|transfer money|send money|"
                     r"geld\s+(senden|transferieren))\b", aktiv, re.I):
            return dict(ergebnis, art="ablehnung", grund="geldtransfer_angefragt")
        if re.search(r"\b(zahnarzt\w*|dental|software|aktien\w*|stocks|horoskop|falscher betrieb|"
                     r"wrong (company|business)|nicht zuständig)\b", aktiv, re.I):
            return dict(ergebnis, art="nicht_zustaendig", grund="fremdthema")
        # Eine vollständige Angebotsanfrage bleibt Angebot, auch wenn eine
        # beiläufige Terminliste beigefügt ist. Echte Terminaufträge bleiben vorn.
        angebotswunsch = re.search(r"\b(?:angebot|quote|quotation|estimate|bieten)\b", aktiv, re.I)
        if not angebotswunsch and re.search(r"\b(termin\w*|besichtigung|appointment|visit|invitation|einladung|meeting|sync)\b", aktiv, re.I):
            wunsch, grund = _terminwunsch(aktiv)
            if grund:
                return dict(ergebnis, art="rueckfrage", grund=grund)
            return dict(ergebnis, art="termin", wunschtermin=wunsch)
        if re.search(r"\b(rechnung\w*|invoice\w*)\b", aktiv, re.I):
            return dict(ergebnis, art="rueckfrage", grund="rechnungsfrage")
        from ..positionen import aus_mail
        try:
            positionen = aus_mail(aktiv)
        except ValueError:
            pass
        else:
            return dict(ergebnis, art="angebot", positionen=positionen)
        muster = {
            "decke_streichen": r"\b(decke\w*|ceiling\w*)\b",
            "fassade_streichen": r"\b(fassade\w*|facade\w*)\b",
            "tapezieren": r"\b(tapezier\w*|wallpaper\w*)\b",
            "lackieren_tuer": r"\b(tür\w*|tuer\w*|door\w*)\b",
            "waende_streichen": r"\b(wände\w*|waende\w*|wand|walls?|streich\w*|paint\w*)\b",
        }
        for lid, m in muster.items():
            if re.search(m, aktiv, re.I) and lid in daten["katalog"]:
                einheit = daten["katalog"][lid]["einheit"]
                menge = re.search(r"\b(\d+(?:[.,]\d+)?)\s*(?:m2|m²|qm|square met(?:er|re)s|"
                                 r"stück|stueck|doors?)\b", aktiv, re.I)
                return dict(ergebnis, art="angebot", leistung=lid, einheit=einheit,
                            menge=float(menge[1].replace(",", ".")) if menge else None)
        return ergebnis


def _terminwunsch(text: str) -> tuple[str | None, str | None]:
    """Explizite Datums-/Zeitpaare auslesen; historische Angaben sind kein Wunsch.

    Nur ein eindeutiger neuer Wunsch darf zum Planer. Keine freien Slots oder
    Zeitzonen erfinden; ohne Offset validiert der Planer in der Betriebszeitzone.
    """
    muster = re.compile(
        r"(?P<datum>\d{1,2}\.\d{1,2}\.\d{4}|\d{4}-\d{2}-\d{2})"
        r"(?:T|\s+(?:(?:um|at)\s+)?)(?P<zeit>\d{1,2}:\d{2})(?::\d{2})?"
        r"(?:\s*(?:Uhr\s*)?\(?(?:UTC)?(?P<zone>Z|[+-]\d{2}:\d{2})\)?)?", re.I)
    wuensche = []
    vorher = 0
    for m in muster.finditer(text):
        kontext = text[vorher:m.start()]
        vorher = m.end()
        # Nur den Satz direkt vor diesem Datum betrachten, nicht frühere Absätze.
        kontext = re.split(r"[.!?\n]", kontext)[-1]
        if re.search(r"\b(bisherig\w*|alt(?:e|en|em|er|es)?|ursprünglich\w*|urspruenglich\w*|"
                     r"previous\w*|original\w*|current\w*)\b", kontext, re.I):
            continue
        datum = m["datum"]
        if "." in datum:
            tag, monat, jahr = datum.split(".")
            datum = f"{jahr}-{int(monat):02}-{int(tag):02}"
        zone = (m["zone"] or "").upper().replace("Z", "+00:00")
        stunde, minute = m["zeit"].split(":")
        try:
            wert = datetime.fromisoformat(f"{datum}T{int(stunde):02}:{minute}:00{zone}")
        except ValueError:
            return None, "terminwunsch_ungueltig"
        wuensche.append(wert.isoformat())
    if len(set(wuensche)) > 1:
        return None, "terminwunsch_unklar"
    return (wuensche[0] if wuensche else None), None
