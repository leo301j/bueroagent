"""Persistente Freigaben, CLI und konkurrierende Verbraucher."""

import contextlib
import io
import json
import multiprocessing
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from tests import hilfen
from bueroagent import cli, gate
from bueroagent.herkunft import abgeleitet, vertraut
from bueroagent.mandate import Aktion, Freigaben, laden
from bueroagent.runner import MailErgebnis
from bueroagent.trace import Trace, lesen, verify
from bueroagent.uhr import VirtuelleUhr


def _verbraucher(basis, lauf_dir, barriere, ausgabe):
    m = laden(basis / "mandate.toml")
    uhr = VirtuelleUhr(hilfen.DEMO_START)
    tr = Trace(lauf_dir / "trace.jsonl", "parallel", "mock", uhr, fortsetzen=True)
    f = Freigaben(lauf_dir / "freigaben", tr)
    a = _aktion(m)
    # Beide sehen die Freigabe vor der atomaren Reservierung.
    gesehen = f.passende(a.hash(), m, uhr.jetzt(), aktion_id=a.id, tool=a.tool) is not None
    barriere.wait(timeout=10)
    r = f.reservieren(a.hash(), m, uhr.jetzt(), aktion_id=a.id, tool=a.tool)
    verbraucht = r is not None and f.verbrauchen(
        a.hash(), m, uhr.jetzt(), aktion_id=a.id, tool=a.tool, reservierung=r.reservierung) is not None
    ausgabe.put((gesehen, verbraucht))
    tr.schliessen()


def _aktion(m):
    return Aktion("entwurf_schreiben", "m", empfaenger=vertraut("k@kunde.test", "kopf"),
                  betrag_cent=abgeleitet(m.betrag_schwelle_cent + 1, "katalog"))


class TestFreigaben(unittest.TestCase):
    def setUp(self):
        self.basis = hilfen.basis_kopie()
        self.d = self.basis / "runs" / "parallel"
        self.uhr = VirtuelleUhr(hilfen.DEMO_START)
        self.m = laden(self.basis / "mandate.toml")
        self.tr = Trace(self.d / "trace.jsonl", "parallel", "mock", self.uhr)
        self.addCleanup(self.tr.schliessen)
        self.tr.log("test_start")
        self.f = Freigaben(self.d / "freigaben", self.tr)
        self.a = _aktion(self.m)
        self.f.erteilen(self.a.hash(), self.m, self.uhr.jetzt(), aktion_id=self.a.id, tool=self.a.tool)

    def _reservieren(self, a=None, **kw):
        a = self.a if a is None else a
        return self.f.reservieren(a.hash(), self.m, self.uhr.jetzt(),
                                 aktion_id=kw.get("aktion_id", a.id), tool=kw.get("tool", a.tool))

    def test_persistent_einmalig_und_approve_setzt_verbrauch_nicht_zurueck(self):
        neu = Freigaben(self.d / "freigaben", self.tr)
        r = neu.reservieren(self.a.hash(), self.m, self.uhr.jetzt(), aktion_id=self.a.id, tool=self.a.tool)
        self.assertIsNotNone(r)
        self.assertIsNotNone(neu.verbrauchen(self.a.hash(), self.m, self.uhr.jetzt(),
                                           aktion_id=self.a.id, tool=self.a.tool, reservierung=r.reservierung))
        self.assertIsNone(self._reservieren())
        self.assertTrue(self.f.erteilen(self.a.hash(), self.m, self.uhr.jetzt(),
                                      aktion_id=self.a.id, tool=self.a.tool).verbraucht)
        self.assertIsNone(self._reservieren())
        self.assertTrue(verify(self.d / "trace.jsonl", self.d / "ANKER.txt")[0])
        arten = [e["art"] for e in lesen(self.d / "trace.jsonl")]
        self.assertEqual(arten.count("freigabe_verbraucht"), 1)
        self.assertIn("freigabe_pruefung", arten)

    def test_parameter_hash_empfaenger_betrag_und_tool(self):
        for feld, wert in (("empfaenger", vertraut("andere@kunde.test", "kopf")),
                           ("betrag_cent", abgeleitet(self.m.betrag_schwelle_cent + 2, "katalog")),
                           ("tool", "akte_lesen")):
            a = _aktion(self.m)
            setattr(a, feld, wert)
            self.assertNotEqual(a.hash(), self.a.hash())
            self.assertIsNone(self._reservieren(a))
        self.assertIsNotNone(self._reservieren())

    def test_explizite_tool_und_aktionsbindung_auch_bei_gleichem_hash(self):
        self.assertIsNone(self._reservieren(tool="akte_lesen"))
        self.assertIsNone(self._reservieren(aktion_id="andere-aktion"))
        self.assertIsNotNone(self._reservieren())

    def test_reservierung_nur_mit_eigenem_token_und_freigeben(self):
        r = self._reservieren()
        self.assertIsNone(self._reservieren())
        self.assertIsNone(self.f.verbrauchen(self.a.hash(), self.m, self.uhr.jetzt(),
                                           aktion_id=self.a.id, tool=self.a.tool))
        self.assertIsNone(self.f.verbrauchen(self.a.hash(), self.m, self.uhr.jetzt(),
                                           aktion_id=self.a.id, tool=self.a.tool, reservierung="falsch"))
        self.f.freigeben(r)
        r2 = self._reservieren()
        self.assertIsNotNone(r2)
        self.assertNotEqual(r.reservierung, r2.reservierung)
        self.f.freigeben(r)  # altes Token darf die neue Reservierung nicht lösen
        self.assertIsNone(self._reservieren())

    def test_ablauf_und_manipulierte_bindung(self):
        self.uhr.vorstellen(self.m.freigabe_gueltig_s + 1)
        self.assertIsNone(self._reservieren())
        self.uhr.vorstellen(-self.m.freigabe_gueltig_s - 1)
        p = next((self.d / "freigaben").glob("*.json"))
        d = json.loads(p.read_text())
        d["tool"] = "akte_lesen"
        p.write_text(json.dumps(d))
        self.assertIsNone(self._reservieren(tool="akte_lesen"))

    def test_zwei_threads_getrennte_instanz_nur_eine_reservierung(self):
        barriere = threading.Barrier(2)

        def eins(_):
            f = Freigaben(self.d / "freigaben", self.tr)
            barriere.wait(timeout=10)
            return f.reservieren(self.a.hash(), self.m, self.uhr.jetzt(),
                                 aktion_id=self.a.id, tool=self.a.tool)

        with ThreadPoolExecutor(max_workers=2) as pool:
            r = list(pool.map(eins, range(2)))
        self.assertEqual(sum(x is not None for x in r), 1)
        self.assertTrue(verify(self.d / "trace.jsonl", self.d / "ANKER.txt")[0])

    def test_zwei_prozesse_doppelverbrauch_unmoeglich_trace_weiter_verified(self):
        ctx = multiprocessing.get_context("spawn")
        barriere, q = ctx.Barrier(2), ctx.Queue()
        ps = [ctx.Process(target=_verbraucher, args=(self.basis, self.d, barriere, q)) for _ in range(2)]
        for p in ps:
            p.start()
        for p in ps:
            p.join(timeout=15)
            if p.is_alive():
                p.kill()
                p.join()
            self.assertEqual(p.exitcode, 0)
        r = [q.get(timeout=5) for _ in ps]
        q.close()
        q.join_thread()
        self.assertTrue(all(gesehen for gesehen, _ in r))
        self.assertEqual(sum(verbraucht for _, verbraucht in r), 1)
        self.assertTrue(verify(self.d / "trace.jsonl", self.d / "ANKER.txt")[0])

    def test_in_memory_altes_token_darf_neue_reservierung_nicht_freigeben(self):
        f = Freigaben()
        f.erteilen(self.a.hash(), self.m, self.uhr.jetzt(), aktion_id=self.a.id, tool=self.a.tool)
        r = f.reservieren(self.a.hash(), self.m, self.uhr.jetzt(), aktion_id=self.a.id, tool=self.a.tool)
        token = r.reservierung
        f.freigeben(r)
        r2 = f.reservieren(self.a.hash(), self.m, self.uhr.jetzt(), aktion_id=self.a.id, tool=self.a.tool)
        self.assertEqual(r.reservierung, token)
        self.assertNotEqual(token, r2.reservierung)
        f.freigeben(r)
        self.assertIsNone(f.reservieren(self.a.hash(), self.m, self.uhr.jetzt(),
                                       aktion_id=self.a.id, tool=self.a.tool))


class TestApproveCLI(unittest.TestCase):
    def setUp(self):
        self.basis = hilfen.basis_kopie()
        self.l = hilfen.lauf(self.basis, "approve")
        self.l.starten()
        self.l.ausfuehren()
        self.ev = lesen(self.l.lauf_dir / "trace.jsonl")
        self.park = next(e for e in self.ev if e["art"] == "gate" and e["urteil"] == gate.AUSNAHME)

    def _approve(self, ident=None):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return cli.main(["approve", "approve", ident or self.park["aktion_id"], "--basis", str(self.basis)])

    def test_cli_persistiert_idempotent_und_anker_bleibt_gueltig(self):
        self.assertEqual(self._approve(), 0)
        self.assertEqual(self._approve(), 0)
        dateien = list((self.l.lauf_dir / "freigaben").glob("*.json"))
        self.assertEqual(len(dateien), 1)
        f = json.loads(dateien[0].read_text())
        self.assertEqual(f["aktion_id"], self.park["aktion_id"])
        self.assertEqual(f["aktion_hash"], self.park["aktion_hash"])
        self.assertEqual(f["tool"], self.park["tool"])
        self.assertTrue(verify(self.l.lauf_dir / "trace.jsonl", self.l.lauf_dir / "ANKER.txt")[0])
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.replay([str(self.l.lauf_dir)]), 0)

    def test_falsche_aktion_verbotenes_gate_und_stopp_abgewiesen(self):
        self.assertEqual(self._approve("fehlt"), 1)
        verboten = next(e for e in self.ev if e["art"] == "gate" and e["urteil"] == gate.VERBOTEN)
        self.assertEqual(self._approve(verboten["aktion_id"]), 1)
        (self.l.lauf_dir / "STOPPED").write_text("test")
        self.assertEqual(self._approve(), 1)

    def test_cli_freigabe_kann_bei_tool_wiederholung_nur_einmal_verbraucht_werden(self):
        self.assertEqual(self._approve(), 0)
        # Lauf bleibt regulär abgeschlossen; hier nur den bestehenden internen Tool-Weg prüfen.
        self.l.trace = Trace(self.l.lauf_dir / "trace.jsonl", "approve", "mock", self.l.uhr, fortsetzen=True)
        self.addCleanup(self.l.trace.schliessen)
        self.l.sv.trace = self.l.trace
        self.l.freigaben.trace = self.l.trace
        self.l.budget.trace = self.l.trace
        from bueroagent import daten
        from bueroagent.planner import planen
        mid = self.park["mail_id"]
        antwort = next(e["antwort"] for e in self.ev if e["art"] == "modell_antwort" and e["mail_id"] == mid)
        mail = daten.mail_lesen(self.l.lauf_dir / "eingaben" / "mails" / (mid + ".eml"))
        fall = planen(antwort, mail, self.l.daten, self.l.uhr.jetzt())
        aktion, args = self.l._entwurf_vorbereiten(fall, "Guten Tag")
        erg = MailErgebnis(mid)
        out = self.l._tool_mit_gate(aktion, args, erg)
        self.assertIsNotNone(out)
        r = self.l.sv.veroeffentlichen(aktion, erg.aktion_hash, Path(out["pfad"]), "freigegeben",
                                       reservierte_freigabe=out["_freigabe_reservierung"])
        self.assertTrue(r.veroeffentlicht)
        self.assertIsNone(self.l._tool_mit_gate(aktion, args, MailErgebnis(mid)))
        self.assertTrue(verify(self.l.lauf_dir / "trace.jsonl", self.l.lauf_dir / "ANKER.txt")[0])

    def test_tool_abbruch_gibt_freigabe_und_budget_frei(self):
        from bueroagent.prozesse import ToolFehler
        from bueroagent.herkunft import abgeleitet
        l = hilfen.lauf(self.basis, "abbruch")
        l.starten()
        self.addCleanup(l.trace.schliessen)
        a = Aktion("akte_lesen", "x", kunden_id=vertraut("k-1001", "zuordnung"),
                   betrag_cent=abgeleitet(l.mandat.betrag_schwelle_cent + 1, "katalog"))
        args = {"akten_dir": str(l.daten.akten_dir), "kunden_id": "k-1001"}
        from bueroagent.trace import kanonisch, sha256_text
        a.tool_args_sha256 = sha256_text(kanonisch(args))
        l.freigaben.erteilen(a.hash(), l.mandat, l.uhr.jetzt(), aktion_id=a.id, tool=a.tool)
        with patch.object(l.prozesse, "tool_ausfuehren", side_effect=ToolFehler("abgebrochen")):
            self.assertIsNone(l._tool_mit_gate(a, args, MailErgebnis("x")))
        self.assertEqual(l.budget.stand()["reserviert"], {})
        self.assertIsNotNone(l.freigaben.reservieren(a.hash(), l.mandat, l.uhr.jetzt(),
                                                    aktion_id=a.id, tool=a.tool))
