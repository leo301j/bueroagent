"""Replay prüft Entscheidungen unabhängig von Hash-Kette und aktuellem Zustand."""

import contextlib
import io
import unittest
from unittest.mock import patch

from tests import hilfen
from bueroagent import cli
from bueroagent.model.mock import MockAdapter
from bueroagent.prozesse import Prozesse
from bueroagent.trace import GENESIS, kanonisch, lesen, verify, zeilen_hash


def _neu_verketten(lauf_dir, ev):
    prev = GENESIS
    seq_map = {e["seq"]: i for i, e in enumerate(ev, 1)}
    for i, e in enumerate(ev, 1):
        if e.get("freigabe_pruefung_seq") is not None:
            e["freigabe_pruefung_seq"] = seq_map[e["freigabe_pruefung_seq"]]
        e["seq"], e["prev_hash"] = i, prev
        e["hash"] = zeilen_hash(e)
        prev = e["hash"]
    (lauf_dir / "trace.jsonl").write_text("".join(kanonisch(e) + "\n" for e in ev), encoding="utf-8")
    (lauf_dir / "ANKER.txt").write_text(f"hash={prev}\nereignisse={len(ev)}\n", encoding="utf-8")


class TestReplay(unittest.TestCase):
    def setUp(self):
        self.basis = hilfen.basis_kopie()
        self.l = hilfen.lauf(self.basis, "replay")
        self.l.starten()
        self.l.ausfuehren()

    def _replay(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = cli.main(["replay", "replay", "--basis", str(self.basis)])
        return rc, out.getvalue()

    def test_identisch_exit_null_ohne_modell_oder_tools_und_ohne_schreibzugriff(self):
        vorher = {p.relative_to(self.l.lauf_dir): p.read_bytes()
                  for p in self.l.lauf_dir.rglob("*") if p.is_file()}
        with patch.object(MockAdapter, "antworte", side_effect=AssertionError("Kein Modell im Replay")), \
                patch.object(Prozesse, "tool_ausfuehren", side_effect=AssertionError("Keine Tools im Replay")):
            rc, out = self._replay()
        self.assertEqual(rc, 0, out)
        self.assertIn("REPLAY IDENTISCH", out)
        nachher = {p.relative_to(self.l.lauf_dir): p.read_bytes()
                   for p in self.l.lauf_dir.rglob("*") if p.is_file()}
        self.assertEqual(vorher, nachher)

    def test_manipulierter_trace_exit_eins(self):
        p = self.l.lauf_dir / "trace.jsonl"
        p.write_text(p.read_text().replace('"urteil":"erlaubt"', '"urteil":"verboten"', 1))
        rc, out = self._replay()
        self.assertEqual(rc, 1)
        self.assertIn("ABWEICHUNG", out)

    def test_abweichendes_gate_trotz_neuer_hashkette_und_neuem_anker(self):
        ev = lesen(self.l.lauf_dir / "trace.jsonl")
        e = next(e for e in ev if e["art"] == "gate")
        e["urteil"] = "verboten"
        _neu_verketten(self.l.lauf_dir, ev)
        self.assertTrue(verify(self.l.lauf_dir / "trace.jsonl", self.l.lauf_dir / "ANKER.txt")[0])
        rc, out = self._replay()
        self.assertEqual(rc, 1)
        self.assertIn("Gate seq=", out)

    def test_geaenderte_modellantwort_wird_neu_geplant(self):
        ev = lesen(self.l.lauf_dir / "trace.jsonl")
        next(e for e in ev if e["art"] == "modell_antwort")["antwort"]["art"] = "ablehnung"
        _neu_verketten(self.l.lauf_dir, ev)
        rc, out = self._replay()
        self.assertEqual(rc, 1)
        self.assertIn("Plan", out)

    def test_snapshot_manipulation_erkannt(self):
        p = self.l.lauf_dir / "eingaben" / "mails" / self.l.mails[0].name
        p.write_bytes(p.read_bytes() + b"geaendert\n")
        self.assertEqual(self._replay()[0], 1)

    def test_replay_nutzt_snapshots_und_laeuft_nach_umzug(self):
        (self.basis / "mandate.toml").write_text("kaputt")
        (self.basis / "data" / "preisliste.toml").write_text("kaputt")
        neu = self.l.lauf_dir.with_name("umgezogen")
        self.l.lauf_dir.rename(neu)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.replay([str(neu)]), 0)

    def test_fehlender_anker_und_fehlender_lauf_exit_eins(self):
        (self.l.lauf_dir / "ANKER.txt").unlink()
        self.assertEqual(self._replay()[0], 1)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.replay(["fehlt", "--basis", str(self.basis)]), 1)

    def test_freigabe_zwischen_pruefung_und_gate_log_bleibt_deterministisch(self):
        l = hilfen.lauf(self.basis, "rennen")
        l.starten()
        original = l.trace.log
        erteilt = []

        def log(art, **felder):
            if art == "gate" and felder["urteil"] == "ausnahme" and not erteilt:
                erteilt.append(l.freigaben.erteilen(felder["aktion_hash"], l.mandat, l.uhr.jetzt(),
                                                   aktion_id=felder["aktion_id"], tool=felder["tool"]))
            return original(art, **felder)

        with patch.object(l.trace, "log", side_effect=log):
            l.ausfuehren()
        self.assertEqual(len(erteilt), 1)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.replay([str(l.lauf_dir)]), 0)

    def test_mandatsaenderung_waehrend_lauf_wird_aus_pruefkontext_reproduziert(self):
        l = hilfen.lauf(self.basis, "mandatsaenderung")
        l.starten()
        (self.basis / "mandate.toml").write_bytes((self.basis / "mandate.toml").read_bytes() + b"\n# geaendert\n")
        l.ausfuehren()
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.replay([str(l.lauf_dir)]), 0)

    def test_fehlendes_gate_trotz_neuer_kette_wird_erkannt(self):
        ev = lesen(self.l.lauf_dir / "trace.jsonl")
        mid = next(e["mail_id"] for e in ev if e["art"] == "gate" and e["tool"] == "entwurf_schreiben")
        ev = [e for e in ev if not (e.get("mail_id") == mid and e.get("tool") == "entwurf_schreiben"
                                   and e["art"] in {"gate", "tool_start"})]
        _neu_verketten(self.l.lauf_dir, ev)
        rc, out = self._replay()
        self.assertEqual(rc, 1)
        self.assertIn("fehlt", out)
