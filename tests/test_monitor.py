"""Monitor: reine Ausgabe ohne TTY, live Nachlesen und s über den bestehenden Kill-Weg."""

import contextlib
import io
import os
import pty
import select
import shutil
import subprocess
import sys
import termios
import threading
import time
import unittest

from tests import hilfen
from bueroagent import cli, monitor
from bueroagent.trace import lesen, verify


class TestMonitor(unittest.TestCase):
    def setUp(self):
        self.basis = hilfen.basis_kopie()
        self.addCleanup(shutil.rmtree, self.basis)

    def test_ohne_tty_snapshot_mit_status_offenen_freigaben_ohne_mutation(self):
        l = hilfen.lauf(self.basis, "monitor-snapshot")
        l.starten()
        l.ausfuehren()
        ev = lesen(l.lauf_dir / "trace.jsonl")
        vorher = {p.relative_to(l.lauf_dir): p.read_bytes() for p in l.lauf_dir.rglob("*") if p.is_file()}
        ausgabe = io.StringIO()
        self.assertEqual(monitor.anzeigen(l.lauf_dir, io.StringIO("s"), ausgabe), 0)
        zeilen = ausgabe.getvalue().splitlines()
        self.assertEqual(len(zeilen), len(ev))
        self.assertIn("Status=beendet", zeilen[-1])
        self.assertIn("Freigaben_offen=2", zeilen[-1])
        self.assertIn("herkunft:modell_empfaenger=fremd", ausgabe.getvalue())
        nachher = {p.relative_to(l.lauf_dir): p.read_bytes() for p in l.lauf_dir.rglob("*") if p.is_file()}
        self.assertEqual(vorher, nachher)

    def test_erteilte_freigabe_nicht_mehr_offen(self):
        l = hilfen.lauf(self.basis, "monitor-freigabe")
        l.starten()
        l.ausfuehren()
        park = next(e for e in lesen(l.lauf_dir / "trace.jsonl")
                    if e["art"] == "gate" and e["urteil"] == "ausnahme")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.approve([str(l.lauf_dir), park["aktion_id"], "--basis", str(self.basis)]), 0)
        ausgabe = io.StringIO()
        monitor.anzeigen(l.lauf_dir, io.StringIO(), ausgabe)
        self.assertIn("Freigaben_offen=1", ausgabe.getvalue().splitlines()[-1])

    def test_unvollstaendige_live_schlusszeile_ohne_tty_nicht_geparst(self):
        l = hilfen.lauf(self.basis, "monitor-teil")
        l.starten()
        l.trace.schliessen()
        with (l.lauf_dir / "trace.jsonl").open("ab") as f:
            f.write(b'{"seq":')
        ausgabe = io.StringIO()
        self.assertEqual(monitor.anzeigen(l.lauf_dir, io.StringIO(), ausgabe), 0)
        self.assertEqual(len(ausgabe.getvalue().splitlines()), 2)

    def test_cli_fehlender_lauf_exit_eins(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cli.main(["monitor", "fehlt", "--basis", str(self.basis)]), 1)

    def test_taste_s_killt_schreibendes_tool_live_und_stellt_terminal_wieder_her(self):
        l = hilfen.lauf(self.basis, "monitor-live", tool_verzoegerung_s=5.0, term_frist=0.2)
        l.starten()
        fehler = []

        def ausfuehren():
            try:
                l.ausfuehren()
            except Exception as e:
                fehler.append(e)

        lauf_thread = threading.Thread(target=ausfuehren)
        lauf_thread.start()
        master, slave = pty.openpty()
        alt = termios.tcgetattr(slave)
        env = dict(os.environ, PYTHONPATH=str(hilfen.REPO / "src"))
        p = subprocess.Popen([sys.executable, "-m", "bueroagent.cli", "monitor", str(l.lauf_dir)],
                             stdin=slave, stdout=slave, stderr=slave, env=env)
        daten = b""
        gesendet = False
        frist = time.monotonic() + 8
        try:
            while time.monotonic() < frist:
                bereit, _, _ = select.select([master], [], [], 0.02)
                if bereit:
                    daten += os.read(master, 65536)
                if not gesendet and b"Monitor:" in daten and any((l.lauf_dir / "arbeit").glob("*.teil")):
                    os.write(master, b"s")
                    gesendet = True
                if p.poll() is not None:
                    break
            self.assertTrue(gesendet, daten.decode(errors="replace"))
            self.assertEqual(p.wait(timeout=2), 0)
            lauf_thread.join(timeout=3)
            self.assertFalse(lauf_thread.is_alive())
            self.assertEqual(fehler, [])
            neu = termios.tcgetattr(slave)
            # macOS kann beim Wiederherstellen zusätzlich das dynamische PENDIN-Bit setzen.
            neu[3] &= ~getattr(termios, "PENDIN", 0)
            alt[3] &= ~getattr(termios, "PENDIN", 0)
            self.assertEqual(neu, alt)
            self.assertTrue((l.lauf_dir / "STOP").exists())
            self.assertTrue((l.lauf_dir / "STOPPED").exists())
            ev = lesen(l.lauf_dir / "trace.jsonl")
            kill = next(e for e in ev if e["art"] == "kill_fertig")
            self.assertEqual(kill["grund"], "stop_datei:STOP")
            self.assertEqual(kill["veroeffentlichungen_nach_latch"], 0)
            self.assertEqual(list((l.lauf_dir / "ausgang").iterdir()), [])
            self.assertTrue(verify(l.lauf_dir / "trace.jsonl", l.lauf_dir / "ANKER.txt")[0])
            self.assertIn(b"kill_fertig", daten)
            self.assertIn(b"Status=gestoppt", daten)
        finally:
            if p.poll() is None:
                p.kill()
                p.wait()
            os.close(master)
            os.close(slave)
            if lauf_thread.is_alive():
                l.kill.ausloesen("test_cleanup")
                lauf_thread.join(timeout=5)
