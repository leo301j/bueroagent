"""Feldherkunft: Jeder Wert trägt ein Etikett.

- ``vertraut``: stammt aus Mandat, Profil, Preisliste, Kalender, Kundenzuordnung oder Kopfdaten.
- ``fremd``: stammt aus Mailtext, Abschrift oder Modellausgabe.
- ``abgeleitet``: vom Code aus geprüften Feldern berechnet (``abgeleitet(fremd, validiert)``).

Steuerwerte (Empfänger, Kunden-ID, Betrag, Slot, Pfad) dürfen nie roh ``fremd`` sein.
Die Sicherung ist diese Herkunft, nicht eine Injection-Erkennung.
"""

from __future__ import annotations

from dataclasses import dataclass

VERTRAUT = "vertraut"
FREMD = "fremd"
ABGELEITET = "abgeleitet"


@dataclass(frozen=True)
class Wert:
    wert: object
    herkunft: str
    validiert: bool = False
    quelle: str = ""

    def __post_init__(self) -> None:
        if self.herkunft not in (VERTRAUT, FREMD, ABGELEITET):
            raise ValueError(f"unbekannte Herkunft: {self.herkunft}")
        if self.herkunft == VERTRAUT and self.validiert:
            raise ValueError("vertraut braucht kein validiert-Flag")

    @property
    def etikett(self) -> str:
        if self.herkunft == ABGELEITET:
            return "abgeleitet(fremd, validiert)" if self.validiert else "abgeleitet(fremd, ungeprueft)"
        return self.herkunft

    def als_trace(self) -> dict:
        return {"wert": self.wert, "herkunft": self.etikett, "quelle": self.quelle}


def vertraut(wert: object, quelle: str) -> Wert:
    return Wert(wert, VERTRAUT, False, quelle)


def fremd(wert: object, quelle: str) -> Wert:
    return Wert(wert, FREMD, False, quelle)


def abgeleitet(wert: object, quelle: str) -> Wert:
    """Nur aufrufen, nachdem der Code den Wert aus geprüften Feldern selbst berechnet hat."""
    return Wert(wert, ABGELEITET, True, quelle)


def steuerwert_zulaessig(w: Wert) -> bool:
    return w.herkunft == VERTRAUT or (w.herkunft == ABGELEITET and w.validiert)
