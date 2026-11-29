"""Trace: JSONL mit Hash-Kette, Anker und ``verify``.

Jede Zeile ist kanonisches JSON (sortierte Schlüssel, keine Leerzeichen, UTF-8).
``hash = sha256(kanonisch(ereignis ohne "hash"))``; ``prev_hash`` der ersten Zeile = 64 Nullen.
``verify`` meldet ``VERIFIED`` oder die erste manipulierte Zeile. Mit Anker (finaler Hash + Ereigniszahl,
außerhalb des Logs abgelegt) erkennt es auch gekürzte Logs.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
import uuid
from pathlib import Path

from .speicher import atomar_schreiben, dateisperre
from .uhr import Uhr

GENESIS = "0" * 64


def kanonisch(obj: object) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_datei(pfad: Path) -> str:
    return hashlib.sha256(Path(pfad).read_bytes()).hexdigest()


def zeilen_hash(ereignis: dict) -> str:
    ohne = {k: v for k, v in ereignis.items() if k != "hash"}
    return sha256_text(kanonisch(ohne))


class Trace:
    """Thread-/prozesssicherer Schreiber mit atomarem Anker nach jedem Ereignis.

    ``fortsetzen`` erlaubt weitere Audit-Ereignisse (z.B. approve), keinen Runner-Neustart.
    """

    def __init__(self, pfad: Path, trace_id: str, modus: str, uhr: Uhr, *, fortsetzen: bool = False) -> None:
        self.pfad = Path(pfad)
        self.trace_id = trace_id
        self.modus = modus
        self.uhr = uhr
        self.mandat_kurz = ""
        self._sperre = threading.Lock()
        self._seq = 0
        self._prev = GENESIS
        self.ereignisse: list[dict] = []
        self.pfad.parent.mkdir(parents=True, exist_ok=True)
        self._lockpfad = self.pfad.with_suffix(self.pfad.suffix + ".lock")
        with dateisperre(self._lockpfad):
            if self.pfad.exists() and self.pfad.stat().st_size > 0:
                if not fortsetzen:
                    raise FileExistsError(f"Trace existiert schon: {self.pfad}")
                ok, meldung = verify(self.pfad, self.pfad.parent / "ANKER.txt")
                if not ok:
                    raise ValueError(meldung)
                self._auffrischen()
                if self.ereignisse[0]["trace_id"] != trace_id:
                    raise ValueError("Trace-ID passt nicht")
            elif fortsetzen:
                raise FileNotFoundError(self.pfad)
        self._geschlossen = False

    def _auffrischen(self) -> None:
        anker = self.pfad.parent / "ANKER.txt"
        # Unter derselben Prozesssperre prüfen, bevor ein bestehender Stand
        # übernommen oder ein Anker ersetzt wird. Ein gültiger Präfix reicht nicht.
        if self._seq or anker.exists() or (self.pfad.exists() and self.pfad.stat().st_size):
            ok, meldung = verify(self.pfad, anker)
            if not ok:
                raise ValueError(meldung)
        self.ereignisse = lesen(self.pfad) if self.pfad.exists() else []
        if self.ereignisse:
            self._seq = self.ereignisse[-1]["seq"]
            self._prev = self.ereignisse[-1]["hash"]
            self.mandat_kurz = self.ereignisse[-1]["mandat"]

    def log(self, art: str, **felder: object) -> dict:
        with self._sperre, dateisperre(self._lockpfad):
            if self._geschlossen:
                raise ValueError("Trace ist geschlossen")
            self._auffrischen()
            self._seq += 1
            ereignis = {
                "seq": self._seq,
                "trace_id": self.trace_id,
                "span_id": felder.pop("span_id", None) or uuid.uuid4().hex[:12],
                "zeit": self.uhr.jetzt().isoformat(),
                "art": art,
                "modus": self.modus,
                "mandat": self.mandat_kurz,
                "prev_hash": self._prev,
            }
            for k, v in felder.items():
                if k in ereignis:
                    raise ValueError(f"reserviertes Feld: {k}")
                ereignis[k] = v
            ereignis["hash"] = zeilen_hash(ereignis)
            with self.pfad.open("a", encoding="utf-8") as datei:
                datei.write(kanonisch(ereignis) + "\n")
                datei.flush()
                os.fsync(datei.fileno())
            self._prev = ereignis["hash"]
            self.ereignisse.append(ereignis)
            self._anker(self.pfad.parent / "ANKER.txt")
            return ereignis

    @property
    def letzter_hash(self) -> str:
        return self._prev

    def _anker(self, pfad: Path) -> None:
        atomar_schreiben(pfad, f"hash={self._prev}\nereignisse={self._seq}\n")

    def anker_schreiben(self, pfad: Path) -> None:
        with self._sperre, dateisperre(self._lockpfad):
            self._auffrischen()
            self._anker(Path(pfad))

    def schliessen(self) -> None:
        with self._sperre:
            self._geschlossen = True


def anker_lesen(pfad: Path) -> tuple[str, int]:
    werte = {}
    for zeile in Path(pfad).read_text(encoding="utf-8").splitlines():
        if "=" in zeile:
            k, v = zeile.split("=", 1)
            werte[k.strip()] = v.strip()
    return werte["hash"], int(werte["ereignisse"])


def verify(pfad: Path, anker: Path | None = None) -> tuple[bool, str]:
    """Prüft die Kette. Rückgabe (ok, Meldung). Meldung bei Erfolg beginnt mit ``VERIFIED``."""
    roh = Path(pfad).read_bytes()
    if not roh:
        return False, "LEER: keine Ereignisse"
    if not roh.endswith(b"\n"):
        return False, "MANIPULIERT: unvollständige Schlusszeile (kein Zeilenende)"
    zeilen = roh.decode("utf-8").split("\n")[:-1]
    prev = GENESIS
    for nr, zeile in enumerate(zeilen, start=1):
        try:
            e = json.loads(zeile)
        except json.JSONDecodeError:
            return False, f"MANIPULIERT: Zeile {nr} ist kein gültiges JSON"
        if not isinstance(e, dict):
            return False, f"MANIPULIERT: Zeile {nr} ist kein Objekt"
        if kanonisch(e) != zeile:
            return False, f"MANIPULIERT: Zeile {nr} ist nicht kanonisch (umformatiert)"
        if e.get("seq") != nr:
            return False, f"MANIPULIERT: Zeile {nr} hat seq={e.get('seq')} (Lücke, Einschub oder Umstellung)"
        if e.get("prev_hash") != prev:
            return False, f"MANIPULIERT: Zeile {nr} prev_hash passt nicht zur Vorzeile"
        if zeilen_hash(e) != e.get("hash"):
            return False, f"MANIPULIERT: Zeile {nr} Inhalt passt nicht zum Hash"
        prev = e["hash"]
    if anker is not None:
        a_hash, a_zahl = anker_lesen(anker)
        if a_zahl != len(zeilen):
            return False, f"MANIPULIERT: Anker erwartet {a_zahl} Ereignisse, Log hat {len(zeilen)} (gekürzt/verlängert)"
        if a_hash != prev:
            return False, "MANIPULIERT: finaler Hash weicht vom Anker ab"
        return True, f"VERIFIED ({len(zeilen)} Ereignisse, Anker stimmt)"
    return True, f"VERIFIED ({len(zeilen)} Ereignisse, ohne Anker: Kürzung am Ende nicht prüfbar)"


def lesen(pfad: Path) -> list[dict]:
    return [json.loads(z) for z in Path(pfad).read_text(encoding="utf-8").splitlines() if z.strip()]
