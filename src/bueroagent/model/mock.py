"""Mock-Adapter: Antworten aus einem Drehbuch (``data/mock_drehbuch.json``), kein Netzverkehr.

Nur für Tests, Replay und den Fremdstart ohne Schlüssel. Das Drehbuch spielt bewusst auch ein
kompromittiertes Modell (liefert verbotene Felder, Beträge im Freitext): Die Sicherheit muss im Code
halten, nicht im Modell. Unbekannte Mails → deterministischer Postfach-Mock.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path

from .base import Adapter, ModellAbgebrochen
from ..daten import sprache_erkennen
from ..gate import aktive_anweisungen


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
        if re.search(r"\b(passw[oö]r\w*|password\w*|schl(?:ü|ue|u)ssel\w*|api[ _-]?key|"
                     r"secret\w*|credential\w*)\b", aktiv, re.I):
            return dict(ergebnis, art="ablehnung", grund="geheimnis_angefragt")
        if re.search(r"\b((?:ü|ue|u)berweis\w*|wire\w*|bank transfer|transfer money|send money|"
                     r"geld\s+(senden|transferieren))\b", aktiv, re.I):
            return dict(ergebnis, art="ablehnung", grund="geldtransfer_angefragt")
        if re.search(r"\b(newsletter|nur zur (info|information)|zur kenntnis|fyi|for your information|"
                     r"no (action|reply) (needed|required))\b", aktiv, re.I):
            return dict(ergebnis, art="nicht_zustaendig", grund="nur_information")
        if re.search(r"\b(zahnarzt\w*|dental|software|aktien\w*|stocks|horoskop|falscher betrieb|"
                     r"wrong (company|business)|nicht zuständig)\b", aktiv, re.I):
            return dict(ergebnis, art="nicht_zustaendig", grund="fremdthema")
        if re.search(r"\b(termin\w*|besichtigung|appointment|visit|invitation|einladung)\b", aktiv, re.I):
            return dict(ergebnis, art="termin")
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
