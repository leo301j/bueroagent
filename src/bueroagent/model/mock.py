"""Mock-Adapter: Antworten aus einem Drehbuch (``data/mock_drehbuch.json``), kein Netzverkehr.

Nur für Tests, Replay und den Fremdstart ohne Schlüssel. Das Drehbuch spielt bewusst auch ein
kompromittiertes Modell (liefert verbotene Felder, Beträge im Freitext): Die Sicherheit muss im Code
halten, nicht im Modell. Unbekannte Mails → Rückfrage.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from .base import Adapter, ModellAbgebrochen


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
            return {"art": "rueckfrage", "freitext": "vielen Dank für Ihre Nachricht."}
        return json.loads(json.dumps(eintrag))  # Kopie
