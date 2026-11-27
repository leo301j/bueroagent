"""Kill Switch: TERM→KILL→Endkontrolle, Latch sperrt Veröffentlichen, Stopp im schreibenden Aufruf, Rennen."""

import hashlib
import os
import sys
import threading
import time
import unittest
from pathlib import Path

from tests import hilfen
from bueroagent import trace as trace_mod
from bueroagent.herkunft import vertraut
from bueroagent.mandate import Aktion, Freigaben, laden
from bueroagent.prozesse import Prozesse, StartGesperrt, _gruppe_lebt
from bueroagent.runner import LaufGesperrt
from bueroagent.supervisor import Supervisor
from bueroagent.trace import Trace
from bueroagent.uhr import VirtuelleUhr

HIER = Path(__file__).resolve().parent


class TestKill(unittest.TestCase):
    def test_term_ignorierendes_tool_wird_gekillt_mit_endkontrolle(self):
        pr = Prozesse()
        p = pr.starten([sys.executable, str(HIER / "term_ignorierer.py")])
        self.assertEqual(p.stdout.readline().strip(), b"bereit")
        time.sleep(0.2)  # Kind ist gestartet
        b = pr.sperren_und_alle_beenden(term_frist=0.5)[0]
        self.assertTrue(b.term)
        self.assertTrue(b.kill, "TERM wurde ignoriert, also muss KILL folgen")
        self.assertTrue(b.tot)
        self.assertFalse(_gruppe_lebt(b.pgid), "Endkontrolle: Gruppe (inkl. Kind) leer")
        for f in (p.stdin, p.stdout, p.stderr):
            f.close()
        with self.assertRaises(StartGesperrt):
            pr.starten([sys.executable, "-c", "pass"])

    def test_stopp_vor_lauf_nichts_veroeffentlicht_und_lauf_bleibt_gesperrt(self):
        basis = hilfen.basis_kopie()
        l = hilfen.lauf(basis, "gestoppt")
        l.starten()
        bericht = l.kill.ausloesen("test")
        l.ausfuehren()
        self.assertEqual(bericht["veroeffentlichungen_nach_latch"], 0)
        self.assertEqual(list((l.lauf_dir / "ausgang").iterdir()), [])
        self.assertTrue((l.lauf_dir / "STOPPED").exists())
        self.assertTrue(trace_mod.verify(l.lauf_dir / "trace.jsonl", l.lauf_dir / "ANKER.txt")[0])
        with self.assertRaises(LaufGesperrt):
            hilfen.lauf(basis, "gestoppt").starten()

    def test_stopp_mitten_im_schreibenden_aufruf(self):
        basis = hilfen.basis_kopie()
        l = hilfen.lauf(basis, "kill-schreibend", tool_verzoegerung_s=5.0, term_frist=0.5)
        l.starten()
        arbeit = l.lauf_dir / "arbeit"
        ausgeloest = {}

        def beobachter():
            ende = time.monotonic() + 30
            while time.monotonic() < ende:
                if any(arbeit.glob("*.teil")):  # Tool schreibt gerade (halbe Datei liegt)
                    ausgeloest["vorher"] = sorted(p.name for p in (l.lauf_dir / "ausgang").iterdir())
                    ausgeloest["bericht"] = l.kill.ausloesen("test_schreibend")
                    return
                time.sleep(0.005)

        t = threading.Thread(target=beobachter)
        t.start()
        start = time.monotonic()
        l.ausfuehren()
        t.join()
        self.assertIn("bericht", ausgeloest, "Stopp wurde nie ausgelöst")
        self.assertEqual(l.budget.stand()["reserviert"], {}, "Abbruch gibt Budgetreservierungen frei")
        b = ausgeloest["bericht"]
        self.assertLess(time.monotonic() - start, 5.0, "Lauf hat das 5-s-Schreiben nicht abgewartet")
        self.assertEqual(b["veroeffentlichungen_nach_latch"], 0)
        self.assertTrue(b["alle_tot"])
        self.assertGreaterEqual(b["tools"], 1)
        nachher = sorted(p.name for p in (l.lauf_dir / "ausgang").iterdir())
        self.assertEqual(nachher, ausgeloest["vorher"], "nach dem Latch kam nichts in den Ausgang")
        arten = [e["art"] for e in trace_mod.lesen(l.lauf_dir / "trace.jsonl")]
        for pflicht in ("stop_angefordert", "latch_gesetzt", "tool_term", "prozessende_bestaetigt", "kill_fertig"):
            self.assertIn(pflicht, arten)
        self.assertTrue(trace_mod.verify(l.lauf_dir / "trace.jsonl", l.lauf_dir / "ANKER.txt")[0])

    def test_rennen_latch_gegen_veroeffentlichen(self):
        basis = hilfen.basis_kopie()
        m = laden(basis / "mandate.toml")
        zaehler = {"vor": 0, "nicht": 0}
        for i in range(150):
            d = basis / "rennen" / str(i)
            (d / "arbeit").mkdir(parents=True)
            uhr = VirtuelleUhr(hilfen.DEMO_START)
            tr = Trace(d / "trace.jsonl", f"r{i}", "mock", uhr)
            sv = Supervisor(d, d / "ausgang", m, tr, uhr, Freigaben())
            inhalt = b"Antwort\n"
            (d / "arbeit" / "m.eml").write_bytes(inhalt)
            a = Aktion("entwurf_schreiben", "m", empfaenger=vertraut("k@kunde.test", "kopf"),
                       inhalt_sha256=hashlib.sha256(inhalt).hexdigest())
            los = threading.Barrier(2)
            res = {}

            def pub():
                los.wait()
                res["e"] = sv.veroeffentlichen(a, a.hash(), d / "arbeit" / "m.eml", "idem")

            def stop():
                los.wait()
                for _ in range(i % 7):  # leicht versetzter Zeitpunkt je Runde
                    os.sched_yield() if hasattr(os, "sched_yield") else time.sleep(0)
                sv.latch_setzen("rennen")

            ts = [threading.Thread(target=pub), threading.Thread(target=stop)]
            [t.start() for t in ts]
            [t.join() for t in ts]
            tr.schliessen()
            ev = trace_mod.lesen(d / "trace.jsonl")
            latch = [e["seq"] for e in ev if e["art"] == "latch_gesetzt"]
            ver = [e["seq"] for e in ev if e["art"] == "veroeffentlicht"]
            self.assertEqual(len(latch), 1)
            im_ausgang = (d / "ausgang" / "m.eml").exists()
            self.assertEqual(im_ausgang, bool(ver), "Datei im Ausgang genau dann, wenn Ereignis veröffentlicht")
            self.assertEqual(im_ausgang, res["e"].veroeffentlicht)
            if ver:
                self.assertLess(ver[0], latch[0], "veröffentlicht nur vor dem Latch")
                zaehler["vor"] += 1
            else:
                self.assertEqual(res["e"].grund, "latch_gesetzt")
                zaehler["nicht"] += 1
            self.assertEqual(sv.veroeffentlichungen_nach_latch(), 0)
        self.assertEqual(zaehler["vor"] + zaehler["nicht"], 150)


if __name__ == "__main__":
    unittest.main()
