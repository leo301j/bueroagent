"""Kill Switch: eine Aktion stoppt alles.

Ablauf: (1) Latch setzen unter der Veröffentlichungssperre → (2) parallel und unabhängig: Modellabbruch
(Frist) und Tool-Prozessgruppen TERM→KILL → (3) Endkontrolle → (4) Veröffentlichungen nach Latch aus dem
Trace zählen. Der Latch bleibt als ``runs/<id>/STOPPED`` liegen; ein gestoppter Lauf geht nie weiter.
Was vor dem Latch veröffentlicht war, bleibt veröffentlicht (nichts wird zurückgenommen).

Signale (Strg+C, SIGTERM) rufen ``ausloesen`` NICHT direkt: der Handler läuft im Hauptthread und kann
ihn mitten in der Veröffentlichungssperre, im Trace oder im Budget unterbrechen; ``ausloesen`` würde
dort auf Sperren warten, die derselbe Thread hält. Der Handler ruft nur ``anfordern`` (eine Zuweisung);
der Stop-Dateiwächter führt den Abbruch in seinem eigenen Thread aus.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Callable

from .prozesse import Prozesse
from .supervisor import Supervisor


class KillSwitch:
    def __init__(self, supervisor: Supervisor, prozesse: Prozesse, modell_abbrechen: Callable[[], None] | None = None,
                 term_frist: float = 1.0, modell_frist: float = 2.0) -> None:
        self.sv = supervisor
        self.prozesse = prozesse
        self.modell_abbrechen = modell_abbrechen or (lambda: None)
        self.term_frist = term_frist
        self.modell_frist = modell_frist
        self._ausgeloest = threading.Lock()
        self.bericht: dict | None = None

    def anfordern(self, grund: str) -> None:
        """Signal-sicher: nur die Stoppanforderung vormerken (keine Sperre, kein I/O, kein Thread)."""
        self.sv.stopp_anfordern(grund)

    def angeforderten_stopp_ausloesen(self) -> dict | None:
        """Führt eine vorgemerkte Stoppanforderung aus. Nie aus einem Signalhandler aufrufen."""
        grund = self.sv.stopp_angefordert
        return self.ausloesen(grund) if grund is not None else None

    def ausloesen(self, grund: str) -> dict:
        if not self._ausgeloest.acquire(blocking=False):
            # schon ausgelöst: warten, bis der erste Durchlauf fertig ist
            while self.bericht is None:
                time.sleep(0.01)
            return self.bericht
        t0 = time.monotonic()
        trace = self.sv.trace
        self.sv.latch_setzen(grund)
        fehler = list(self.sv.latch_fehler)

        def protokoll(art: str, **felder) -> None:
            try:
                trace.log(art, **felder)
            except Exception as e:
                fehler.append(art + ":" + type(e).__name__)

        protokoll("stop_angefordert", grund=grund)

        beendet: list = []

        def tools() -> None:
            beendet.extend(self.prozesse.sperren_und_alle_beenden(self.term_frist))

        def modell() -> None:
            try:
                self.modell_abbrechen()
            except Exception:  # Abbruch darf den Kill nie blockieren
                pass

        tt = threading.Thread(target=tools, daemon=True)
        tm = threading.Thread(target=modell, daemon=True)
        tt.start()
        tm.start()
        tm.join(timeout=self.modell_frist)
        tt.join(timeout=self.term_frist + 5)
        for b in beendet:
            if b.term:
                protokoll("tool_term", pid=b.pid, pgid=b.pgid)
            if b.kill:
                protokoll("tool_kill", pid=b.pid, pgid=b.pgid)
        # Nur bestätigt, wenn JEDER registrierte Prozess ein Ergebnis hat und tot ist (leere Ergebnisse ≠ tot)
        alle_tot = (not tt.is_alive() and len(beendet) == self.prozesse.letzte_erwartet
                    and all(b.tot for b in beendet))
        latenz_ms = round((time.monotonic() - t0) * 1000, 1)
        protokoll("prozessende_bestaetigt", tools=len(beendet), alle_tot=alle_tot, stopplatenz_ms=latenz_ms,
                  modell_abbruch_fertig=not tm.is_alive())
        nach = self.sv.veroeffentlichungen_nach_latch() if self.sv.latch_seq is not None else None
        protokoll("kill_fertig", grund=grund, veroeffentlichungen_nach_latch=nach)
        self.bericht = {"grund": grund, "tools": len(beendet), "alle_tot": alle_tot, "stopplatenz_ms": latenz_ms,
                        "veroeffentlichungen_nach_latch": nach, "stopped": str(self.sv.stopped_datei),
                        "protokoll_fehler": fehler, "trace_vollstaendig": not fehler}
        return self.bericht


class StopDateiWaechter(threading.Thread):
    """Löst den Kill Switch aus, sobald eine der STOP-Dateien existiert oder ein Stopp angefordert ist."""

    def __init__(self, pfade: list[Path], kill: KillSwitch, intervall: float = 0.1) -> None:
        super().__init__(daemon=True)
        self.pfade = [Path(p) for p in pfade]
        self.kill = kill
        self.intervall = intervall
        self._ende = threading.Event()

    def run(self) -> None:
        while not self._ende.is_set():
            if self.kill.angeforderten_stopp_ausloesen() is not None:
                return
            for p in self.pfade:
                if p.exists():
                    self.kill.ausloesen(f"stop_datei:{p.name}")
                    return
            self._ende.wait(self.intervall)
        # Anforderung kurz vor dem Beenden: noch ausführen, bevor der Aufrufer den Trace schließt.
        self.kill.angeforderten_stopp_ausloesen()

    def beenden(self) -> None:
        self._ende.set()
        if self.is_alive() and threading.current_thread() is not self:
            self.join()  # laufende Kill-Endkontrolle vor dem Schließen des Traces abschließen
