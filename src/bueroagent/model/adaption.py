"""Adaption-Adapter — GERÜST. Aufrufpfad nicht implementiert (API-Format unbelegt).

Fertig gebaut und getestet sind die Teile, die nicht vom API-Format abhängen:

* Schlüssel nur zur Laufzeit aus ``~/.config/agentware/adaption.env`` (Zeile ``ADAPTION_API_KEY=``), als
  ``Geheimnis`` gekapselt: ``repr``/``str`` zeigen nie den Wert; er geht nie in Trace, Kostenbuch oder
  Fehlermeldungen.
* Credit-Deckel (Betreiber: „wirklich nur die 1000 Credits, nicht mehr“): eigener Zähler (JSONL), unter
  Dateisperre vor jedem Aufruf eine Reservierung zu Höchstkosten; Abbruch, wenn Summe + Höchstkosten
  > Deckel. Fehlt eine Buchung (Absturz), zählt die Reservierung weiter. Credits je Aufruf aus der
  API-Antwort, sonst die Höchstkosten als gekennzeichnete Schätzung.
* Ablaufzeit hart: ab 2026-11-30 19:00 Europe/Berlin kein Aufruf mehr. Deckel und Ablaufzeit lassen sich
  nur enger, nie weiter einstellen. Buch-Einträge werden validiert (bekannte Art, Buchung nur zu einer
  Reservierung, keine Doppelbuchung, endliche nichtnegative Credits), sonst kein Aufruf.

Solange ``BEREIT`` falsch ist, wirft ``antworte`` nach den Grenzprüfungen ``NotImplementedError`` mit der
Liste fehlender Angaben — vor jeder Reservierung, es wird nichts gesendet und nichts gebucht.
"""

from __future__ import annotations

import fcntl
import json
import math
import uuid
from datetime import datetime
from pathlib import Path
from typing import Callable
from zoneinfo import ZoneInfo

from .ausgabe import pruefen as ausgabe_pruefen
from .base import Adapter, ModellAbgebrochen

BEREIT = False
STANDARD_SCHLUESSEL = Path("~/.config/agentware/adaption.env")
STANDARD_VERBRAUCH = Path("~/.config/agentware/adaption-verbrauch.jsonl")
DECKEL_CREDITS = 1000.0
ABLAUF = datetime(2026, 11, 30, 19, 0, tzinfo=ZoneInfo("Europe/Berlin"))
SCHLUESSEL_NAME = "ADAPTION_API_KEY"
FEHLENDE_ANGABEN = (
    "Endpunkt (Basis-Adresse, Pfad, Methode)",
    "Auth-Header (Name, Format, ggf. Präfix)",
    "Anfrageformat (Felder für System/Nutzer, Modell, Höchsttokens, JSON-Modus)",
    "Antwortformat (Feld mit dem Antworttext, Abbruchgrund)",
    "Credit-Meldung in der Antwort (Feldname, Einheit) oder Preisliste Credits je Token",
    "Modellnamen und je Modell Höchstkosten in Credits je Aufruf",
    "Fehlercodes (Grenze erreicht, Auth, Überlast) und ob abgelehnte Aufrufe Credits kosten",
    "Umrechnung Credit → Cent für das Lauf-Budget im Mandat",
)


def _credits_ok(wert: object) -> bool:
    """Endliche, nichtnegative Zahl (kein bool) — sonst kippt Summe + Höchstkosten > Deckel."""
    return (isinstance(wert, (int, float)) and not isinstance(wert, bool)
            and math.isfinite(wert) and wert >= 0)


class AdaptionDeckel(ModellAbgebrochen):
    """Deckel, Ablaufzeit oder unlesbarer Zähler — kein Aufruf, Lauf stoppt."""


class Geheimnis:
    """Hält einen Schlüssel, ohne ihn je über repr/str/format preiszugeben."""

    __slots__ = ("_wert",)

    def __init__(self, wert: str) -> None:
        self._wert = wert

    def offenlegen(self) -> str:
        return self._wert

    def __repr__(self) -> str:
        return "Geheimnis(***)"

    __str__ = __repr__

    def __format__(self, spec: str) -> str:
        return "***"

    def __reduce__(self):  # nie serialisieren
        raise TypeError("Geheimnis ist nicht serialisierbar")


def schluessel_lesen(pfad: Path) -> Geheimnis:
    """Liest genau die Zeile ``ADAPTION_API_KEY=`` zur Laufzeit. Fehler nennen nie Inhalt."""
    pfad = Path(pfad).expanduser()
    try:
        zeilen = pfad.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError) as e:
        raise AdaptionDeckel(f"adaption: Schlüsseldatei nicht lesbar ({type(e).__name__})") from None
    for z in zeilen:
        z = z.strip()
        if z.startswith("export "):
            z = z[len("export "):].lstrip()
        if z.startswith(SCHLUESSEL_NAME + "="):
            wert = z.split("=", 1)[1].strip().strip('"').strip("'")
            if wert:
                return Geheimnis(wert)
    raise AdaptionDeckel(f"adaption: {SCHLUESSEL_NAME} fehlt oder ist leer")


class CreditZaehler:
    """Reservieren → buchen, wie das Kit-Guthabenbuch; unlesbar = fail-closed."""

    def __init__(self, pfad: Path, deckel: float = DECKEL_CREDITS, ablauf: datetime = ABLAUF,
                 jetzt: Callable[[], datetime] | None = None) -> None:
        self.pfad = Path(pfad).expanduser()
        # Die Grenzen des Betreibers sind Obergrenzen: enger einstellen ja, weiter nie.
        if not (isinstance(deckel, (int, float)) and math.isfinite(deckel) and 0 < deckel <= DECKEL_CREDITS):
            raise ValueError(f"deckel muss in (0, {DECKEL_CREDITS:g}] liegen")
        if ablauf.tzinfo is None or ablauf > ABLAUF:
            raise ValueError(f"ablauf muss zeitzonenbehaftet und ≤ {ABLAUF.isoformat()} sein")
        self.deckel, self.ablauf = float(deckel), ablauf
        self.jetzt = jetzt or (lambda: datetime.now(ZoneInfo("Europe/Berlin")))

    def _sperre(self):
        self.pfad.parent.mkdir(parents=True, exist_ok=True)
        f = self.pfad.with_suffix(self.pfad.suffix + ".lock").open("a")
        fcntl.flock(f, fcntl.LOCK_EX)
        return f

    def _schreiben(self, eintrag: dict) -> None:
        with self.pfad.open("a", encoding="utf-8") as f:
            f.write(json.dumps(eintrag, ensure_ascii=False) + "\n")

    def stand(self) -> tuple[float, float]:
        """(gebucht, offen reserviert) in Credits."""
        reserviert, gebucht = {}, {}
        try:
            zeilen = self.pfad.read_text(encoding="utf-8").splitlines() if self.pfad.exists() else []
            for z in filter(None, (x.strip() for x in zeilen)):
                e = json.loads(z)
                art, rid, credits = e["art"], e["id"], e["credits"]
                if art not in ("reserviert", "gebucht") or not isinstance(rid, str):
                    raise ValueError("art/id")
                if not _credits_ok(credits):
                    raise ValueError("credits")
                if art == "gebucht" and (rid not in reserviert or rid in gebucht):
                    raise ValueError("buchung ohne reservierung oder doppelt")
                if art == "reserviert" and rid in reserviert:
                    raise ValueError("reservierung doppelt")
                (reserviert if art == "reserviert" else gebucht)[rid] = float(credits)
        except (OSError, ValueError, KeyError, TypeError):
            raise AdaptionDeckel("adaption: Verbrauchszähler unlesbar — kein Aufruf (von Hand prüfen)") from None
        return (sum(gebucht.values()),
                sum(v for i, v in reserviert.items() if i not in gebucht))

    def pruefen(self, hoechst: float) -> None:
        jetzt = self.jetzt()
        if jetzt.tzinfo is None:
            raise AdaptionDeckel("adaption: Uhrzeit ohne Zeitzone — kein Aufruf")
        if jetzt >= self.ablauf:
            raise AdaptionDeckel(f"adaption: Ablaufzeit {self.ablauf.isoformat()} erreicht — kein Aufruf")
        if not (_credits_ok(hoechst) and hoechst > 0):
            raise AdaptionDeckel("adaption: Höchstkosten je Aufruf müssen endlich und > 0 sein")
        geb, offen = self.stand()
        if geb + offen + hoechst > self.deckel:
            raise AdaptionDeckel(f"adaption: Deckel {self.deckel:g} Credits — verbraucht {geb + offen:g} "
                                 f"+ höchstens {hoechst:g} — kein Aufruf")

    def reservieren(self, hoechst: float) -> str:
        with self._sperre():
            self.pruefen(hoechst)
            rid = uuid.uuid4().hex
            self._schreiben({"zeit": self.jetzt().isoformat(timespec="seconds"), "id": rid,
                             "art": "reserviert", "credits": hoechst})
            return rid

    def buchen(self, rid: str, credits: float | None, hoechst: float) -> None:
        geschaetzt = credits is None
        if not _credits_ok(hoechst) or (not geschaetzt and not _credits_ok(credits)):
            raise AdaptionDeckel("adaption: Buchung mit unplausiblen Credits verweigert")
        # Gemeldete Kosten über der Annahme werden wahrheitsgemäß gebucht; der Deckel greift beim nächsten Aufruf.
        with self._sperre():
            self.stand()  # Buch muss vor dem Anhängen konsistent sein (fail-closed)
            self._schreiben({"zeit": self.jetzt().isoformat(timespec="seconds"), "id": rid, "art": "gebucht",
                             "credits": hoechst if geschaetzt else float(credits), "geschaetzt": geschaetzt})


class AdaptionAdapter(Adapter):
    name = "adaption"
    echt = True

    def __init__(self, *, schluessel_datei: Path = STANDARD_SCHLUESSEL, verbrauch_datei: Path = STANDARD_VERBRAUCH,
                 hoechst_credits_je_aufruf: float = 10.0, deckel: float = DECKEL_CREDITS,
                 ablauf: datetime = ABLAUF, jetzt: Callable[[], datetime] | None = None) -> None:
        super().__init__()
        # Nichts lesen oder anlegen im Konstruktor: Pfade werden erst beim Aufruf berührt.
        self.schluessel_datei = Path(schluessel_datei)
        self.hoechst = float(hoechst_credits_je_aufruf)
        self.zaehler = CreditZaehler(verbrauch_datei, deckel, ablauf, jetzt)

    def __repr__(self) -> str:
        return f"AdaptionAdapter(verbrauch={str(self.zaehler.pfad)!r})"

    def budgetbedarf(self, nachrichten: list[dict], schema: dict, kontext: dict) -> dict:
        raise NotImplementedError("Adaption-Backend ist ein Gerüst: Umrechnung Credit → Cent unbekannt, "
                                  "kein Lauf-Budget möglich, es wurde nichts gesendet")

    def antworte(self, nachrichten: list[dict], schema: dict, kontext: dict) -> dict:
        if self.abgebrochen:
            raise ModellAbgebrochen("adaption: abgebrochen")
        self.zaehler.pruefen(self.hoechst)  # Ablaufzeit/Deckel/Zähler zuerst: harte Grenzen vor allem anderen
        schluessel = schluessel_lesen(self.schluessel_datei)
        if not BEREIT:
            raise NotImplementedError(
                "Adaption-Backend ist ein Gerüst: Aufrufpfad nicht implementiert, es wurde nichts gesendet. "
                "Fehlende API-Angaben: " + "; ".join(FEHLENDE_ANGABEN))
        # Verbindlicher Ablauf für jede künftige Transport-Implementierung: unter Sperre prüfen+reservieren,
        # dann senden, dann buchen. Stirbt der Prozess dazwischen, zählt die Reservierung.
        rid = self.zaehler.reservieren(self.hoechst)
        credits = None
        try:
            text, credits = self._senden(schluessel, nachrichten, schema)
        finally:
            self.zaehler.buchen(rid, credits, self.hoechst)
        if self.abgebrochen:
            raise ModellAbgebrochen("adaption: abgebrochen")
        return ausgabe_pruefen(text, schema)

    def _senden(self, schluessel: Geheimnis, nachrichten: list[dict], schema: dict) -> tuple[str, float | None]:
        """Transport: liefert (Antworttext, gemeldete Credits oder None). Nicht implementiert."""
        raise NotImplementedError(
            "Adaption-Backend ist ein Gerüst: Aufrufpfad nicht implementiert, es wurde nichts gesendet. "
            "Fehlende API-Angaben: " + "; ".join(FEHLENDE_ANGABEN))
