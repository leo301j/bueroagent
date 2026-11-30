"""Supervisor: der einzige, der veröffentlicht.

Stopplatch und Veröffentlichung teilen sich EINE Sperre. Unmittelbar vor dem Schreiben in den Test-Ausgang
prüft der Supervisor unter dieser Sperre: Latch, Mandat gültig/unverändert, Argument-Hash, Grenzen, Freigabe.
Verbrauch der Freigabe, Veröffentlichung (atomares ``os.replace``) und Trace-Ereignis geschehen im selben
gesperrten Schritt. Nach dem Latch ist deshalb keine Veröffentlichung mehr möglich.
"""

from __future__ import annotations

import hashlib
import os
import threading
from dataclasses import dataclass
from pathlib import Path

from .herkunft import steuerwert_zulaessig
from .mandate import Aktion, Freigabe, Freigaben, Mandat, pruefe_grenzen, pruefe_schwellen
from .trace import Trace
from .uhr import Uhr


class Gestoppt(Exception):
    """Der Lauf ist gestoppt (Latch gesetzt); keine neue Aktion."""


@dataclass
class Ergebnis:
    veroeffentlicht: bool
    grund: str
    ziel: str | None = None


class Supervisor:
    def __init__(self, lauf_dir: Path, ausgang: Path, mandat: Mandat, trace: Trace, uhr: Uhr,
                 freigaben: Freigaben) -> None:
        self.lauf_dir = Path(lauf_dir)
        self.ausgang = Path(ausgang)
        self.mandat = mandat
        self.trace = trace
        self.uhr = uhr
        self.freigaben = freigaben
        self.sperre = threading.Lock()  # gemeinsam für Latch und Veröffentlichen
        self._latch = False
        # Vorgemerkter Stopp (z. B. aus einem Signalhandler): nur eine Zuweisung, keine Sperre, kein I/O.
        # Der eigentliche Abbruch (Latch, STOPPED, Prozessende) läuft außerhalb des Handlers im Kill Switch.
        self.stopp_angefordert: str | None = None
        self._idempotenz: set[str] = set()  # nur im Speicher: über Neustarts hinweg nicht (WP2, SAFETY.md)
        self._gepruefte_bytes: bytes = b""
        self.latch_seq: int | None = None
        self.latch_fehler: list[str] = []
        self.stopped_datei = self.lauf_dir / "STOPPED"
        self.ausgang.mkdir(parents=True, exist_ok=True)

    # --- Latch -------------------------------------------------------------------------------------

    @property
    def gestoppt(self) -> bool:
        return self._latch or self.stopp_angefordert is not None or self.stopped_datei.exists()

    def stopp_anfordern(self, grund: str) -> None:
        """Signal-sicher: merkt den Stopp nur vor. Nimmt bewusst KEINE Sperre – ein Signal kann den
        Hauptthread innerhalb der Veröffentlichungssperre unterbrechen (Deadlock, Astra-Review 30.11.).
        Ab hier beginnt kein neuer Schritt und keine neue Veröffentlichung; den Latch setzt der Kill Switch."""
        if self.stopp_angefordert is None:
            self.stopp_angefordert = grund

    def latch_setzen(self, grund: str) -> bool:
        """Setzt den Latch unter der Veröffentlichungssperre. True, wenn er neu gesetzt wurde."""
        with self.sperre:
            if self._latch:
                return False
            self._latch = True
            # Der sicherheitswirksame Speicher-Latch steht zuerst. Fehlendes
            # Audit oder volle Platte dürfen weder Abbruch noch Sperre verhindern.
            try:
                self.stopped_datei.write_text(f"grund={grund}\nzeit={self.uhr.jetzt().isoformat()}\n", encoding="utf-8")
            except Exception as e:
                self.latch_fehler.append("STOPPED:" + type(e).__name__)
            try:
                e = self.trace.log("latch_gesetzt", grund=grund)
                self.latch_seq = e["seq"]
            except Exception as e:
                self.latch_fehler.append("latch_gesetzt:" + type(e).__name__)
            return True

    def pruefe_nicht_gestoppt(self) -> None:
        if self.gestoppt:
            raise Gestoppt("Lauf gestoppt")

    # --- Veröffentlichen ---------------------------------------------------------------------------

    def veroeffentlichen(self, aktion: Aktion, gepruefter_hash: str, entwurf: Path, idempotenz: str,
                         *, reservierte_freigabe: Freigabe | None = None) -> Ergebnis:
        entwurf = Path(entwurf)
        with self.sperre:
            jetzt = self.uhr.jetzt()
            grund = self._vorbedingungen(aktion, gepruefter_hash, entwurf, idempotenz, jetzt)
            freigabe = None
            if grund is None and pruefe_schwellen(self.mandat, aktion):
                freigabe = self.freigaben.verbrauchen(
                    gepruefter_hash, self.mandat, jetzt, aktion_id=aktion.id, tool=aktion.tool,
                    reservierung=reservierte_freigabe.reservierung if reservierte_freigabe else None)
                if freigabe is None:
                    grund = "freigabe_fehlt_oder_verbraucht"
            if grund is not None:
                self.trace.log("veroeffentlichung_verweigert", tool="supervisor", mail_id=aktion.mail_id,
                               urteil="verweigert", grund=grund, aktion_hash=gepruefter_hash)
                return Ergebnis(False, grund)
            # Veröffentlicht werden die GEPRÜFTEN Bytes, nicht die Tool-Datei (kein Austausch nach der Prüfung)
            ziel = self.ausgang / f"{aktion.mail_id}.eml"
            tmp = self.ausgang / f".{aktion.mail_id}.eml.sv"
            with open(tmp, "wb") as f:
                f.write(self._gepruefte_bytes)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, ziel)  # atomar; Tools schreiben nie in den Ausgang
            self._idempotenz.add(idempotenz)
            self.trace.log("veroeffentlicht", tool="supervisor", mail_id=aktion.mail_id, urteil="veroeffentlicht",
                           ziel=str(ziel.relative_to(self.lauf_dir)), aktion_hash=gepruefter_hash,
                           inhalt_sha256=aktion.inhalt_sha256, freigabe=freigabe.id if freigabe else None)
            return Ergebnis(True, "ok", str(ziel))

    def _vorbedingungen(self, a: Aktion, gepruefter_hash: str, entwurf: Path, idem: str, jetzt) -> str | None:
        if self._latch or self.stopped_datei.exists():
            return "latch_gesetzt"
        if self.stopp_angefordert is not None:
            return "stopp_angefordert"
        if idem in self._idempotenz:
            return "doppelt_idempotenz"
        if not self.mandat.gueltig(jetzt):
            return "mandat_abgelaufen"
        if not self.mandat.datei_unveraendert():
            return "mandat_geaendert"
        if a.hash() != gepruefter_hash:
            return "argumente_geaendert"
        fremde = [n for n, w in a.steuerwerte() if not steuerwert_zulaessig(w)]
        if fremde:
            return "herkunft:" + ",".join(fremde)
        arbeit = (self.lauf_dir / "arbeit").resolve()
        if entwurf.is_symlink() or entwurf.resolve().parent != arbeit:
            return "entwurf_pfad_ungueltig"
        try:
            roh = entwurf.read_bytes()
        except OSError:
            return "entwurf_fehlt"
        if hashlib.sha256(roh).hexdigest() != a.inhalt_sha256:
            return "entwurf_weicht_ab"
        self._gepruefte_bytes = roh
        verstoesse = pruefe_grenzen(self.mandat, a, jetzt)
        if verstoesse:
            return "grenze:" + ",".join(verstoesse)
        return None

    def veroeffentlichungen_nach_latch(self) -> int:
        """Zählt aus dem Trace: Veröffentlichungen mit seq > Latch-seq (muss 0 sein)."""
        if self.latch_seq is None:
            return 0
        return sum(1 for e in self.trace.ereignisse if e["art"] == "veroeffentlicht" and e["seq"] > self.latch_seq)
