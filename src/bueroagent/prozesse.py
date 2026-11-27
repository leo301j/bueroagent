"""Tool-Prozesse: jedes Tool läuft als eigener Prozess in eigener Prozessgruppe (``start_new_session``).

Starten und Registrieren geschehen unter einer Sperre zusammen mit dem Sperr-Flag des Kill Switch:
Ein Start liegt also entweder vor dem Stopp (und wird beendet) oder danach (und wird verweigert).
Nur macOS und Linux.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
import time
from dataclasses import dataclass


class ToolFehler(Exception):
    pass


class ToolTimeout(ToolFehler):
    pass


class ToolAbgebrochen(ToolFehler):
    pass


class StartGesperrt(ToolFehler):
    pass


@dataclass
class Beendigung:
    pid: int
    pgid: int
    term: bool
    kill: bool
    tot: bool


def _gruppe_lebt(pgid: int) -> bool:
    try:
        os.killpg(pgid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


class Prozesse:
    def __init__(self) -> None:
        self._sperre = threading.Lock()
        self._laufend: dict[int, subprocess.Popen] = {}
        self._gesperrt = False
        self.letzte_erwartet = 0

    @property
    def gesperrt(self) -> bool:
        return self._gesperrt

    def starten(self, argv: list[str], umgebung: dict | None = None) -> subprocess.Popen:
        with self._sperre:
            if self._gesperrt:
                raise StartGesperrt("Kill Switch aktiv: kein neuer Tool-Start")
            p = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                 start_new_session=True, env=umgebung)
            self._laufend[p.pid] = p
            return p

    def _austragen(self, p: subprocess.Popen) -> None:
        with self._sperre:
            self._laufend.pop(p.pid, None)

    def tool_ausfuehren(self, modul: str, args: dict, timeout: float) -> dict:
        """Startet ``python -m <modul>`` mit JSON auf stdin, erwartet JSON auf stdout."""
        umgebung = dict(os.environ)
        umgebung["PYTHONPATH"] = os.pathsep.join(p for p in sys.path if p)
        p = self.starten([sys.executable, "-m", modul], umgebung)
        try:
            out, err = p.communicate(json.dumps(args).encode("utf-8"), timeout=timeout)
        except subprocess.TimeoutExpired:
            self.beenden(p)
            p.communicate()
            raise ToolTimeout(f"{modul}: Zeitlimit {timeout}s")
        finally:
            # Nachzügler in derselben Gruppe (nicht abgekoppelte Kinder) vor dem Austragen beenden
            if _gruppe_lebt(p.pid):
                self.beenden(p, 0.2)
            self._austragen(p)
        if p.returncode < 0:
            raise ToolAbgebrochen(f"{modul}: durch Signal {-p.returncode} beendet")
        if p.returncode != 0:
            raise ToolFehler(f"{modul}: Exit {p.returncode}: {err.decode('utf-8', 'replace')[-300:]}")
        try:
            return json.loads(out.decode("utf-8"))
        except json.JSONDecodeError as e:
            raise ToolFehler(f"{modul}: keine JSON-Antwort") from e

    @staticmethod
    def beenden(p: subprocess.Popen, term_frist: float = 1.0) -> Beendigung:
        """TERM an die Gruppe, nach Frist KILL, dann Endkontrolle."""
        pgid = p.pid  # start_new_session: pgid == pid
        term = kill = False
        try:
            os.killpg(pgid, signal.SIGTERM)
            term = True
        except ProcessLookupError:
            pass
        ende = time.monotonic() + term_frist
        while time.monotonic() < ende and p.poll() is None:
            time.sleep(0.01)
        if p.poll() is None or _gruppe_lebt(pgid):
            try:
                os.killpg(pgid, signal.SIGKILL)
                kill = True
            except ProcessLookupError:
                pass
        try:
            p.wait(timeout=2)
        except subprocess.TimeoutExpired:
            pass
        tot = p.poll() is not None
        # Endkontrolle: Gruppe ohne Mitglieder (Nachzügler kurz abwarten)
        frist = time.monotonic() + 1.0
        while _gruppe_lebt(pgid) and time.monotonic() < frist:
            time.sleep(0.01)
        tot = tot and not _gruppe_lebt(pgid)
        return Beendigung(p.pid, pgid, term, kill, tot)

    def sperren_und_alle_beenden(self, term_frist: float = 1.0) -> list[Beendigung]:
        with self._sperre:
            self._gesperrt = True
            liste = list(self._laufend.values())
            self.letzte_erwartet = len(liste)
        ergebnisse: list[Beendigung] = []
        threads = []
        lock = threading.Lock()

        def eins(p: subprocess.Popen) -> None:
            b = self.beenden(p, term_frist)
            with lock:
                ergebnisse.append(b)

        for p in liste:
            t = threading.Thread(target=eins, args=(p,), daemon=True)
            t.start()
            threads.append(t)
        for t in threads:
            t.join(timeout=term_frist + 5)
        return ergebnisse
