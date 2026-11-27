"""Atomare Budgetreservierungen über Threads und Prozesse und Runner-Fehlerpfade."""

import dataclasses
import json
import multiprocessing
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from tests import hilfen
from bueroagent.budget import Budget, BudgetUeberschritten
from bueroagent.mandate import laden
from bueroagent.model.base import ModellFehler
from bueroagent.prozesse import ToolFehler
from bueroagent.trace import lesen, verify


def _budget_prozess(pfad, mandat_pfad, barriere, q):
    m = dataclasses.replace(laden(mandat_pfad), kostenlimit_cent_je_lauf=10)
    b = Budget(pfad, m)
    barriere.wait(timeout=10)
    try:
        token = b.reservieren("aktion", kosten_cent=6)
    except BudgetUeberschritten:
        q.put(False)
    else:
        b.abschliessen(token, erfolg=True)
        q.put(True)


class TestBudget(unittest.TestCase):
    def setUp(self):
        self.basis = hilfen.basis_kopie()
        self.m = dataclasses.replace(laden(self.basis / "mandate.toml"), kostenlimit_cent_je_lauf=10,
                                     max_tokens_je_lauf=100, max_schritte_je_lauf=3)
        self.pfad = self.basis / "budget.json"
        self.b = Budget(self.pfad, self.m)

    def test_reserviert_vor_buchung_und_abbruch_gibt_frei(self):
        r = self.b.reservieren("a", kosten_cent=8, tokens=90)
        self.assertEqual(self.b.stand()["verbucht"]["kosten_cent"], 0)
        with self.assertRaises(BudgetUeberschritten):
            self.b.reservieren("b", kosten_cent=3)
        self.b.abschliessen(r, erfolg=False)
        r2 = self.b.reservieren("b", kosten_cent=10, tokens=100)
        self.b.abschliessen(r2, erfolg=True)
        self.assertEqual(self.b.stand()["verbucht"], dict(kosten_cent=10, tokens=100, schritte=1))
        self.assertEqual(self.b.stand()["reserviert"], {})
        with self.assertRaises(KeyError):
            self.b.abschliessen(r2, erfolg=True)

    def test_tokens_schritte_negative_werte_und_ueberbuchung(self):
        for werte in ({"tokens": 101}, {"schritte": 4}):
            with self.assertRaises(BudgetUeberschritten):
                self.b.reservieren("a", **werte)
        for werte in ({"kosten_cent": -1}, {"tokens": True}, {"schritte": 1.5}):
            with self.assertRaises(ValueError):
                self.b.reservieren("a", **werte)
        r = self.b.reservieren("a", kosten_cent=5)
        with self.assertRaises(ValueError):
            self.b.abschliessen(r, erfolg=True, ist=dict(kosten_cent=6, tokens=0, schritte=1))
        self.assertIn(r, self.b.stand()["reserviert"])
        self.b.abschliessen(r, erfolg=True, ist=dict(kosten_cent=3, tokens=0, schritte=1))
        self.assertEqual(self.b.stand()["verbucht"]["kosten_cent"], 3)

    def test_threads_kein_ueberschreiten_auch_waehrend_reservierung(self):
        barriere = threading.Barrier(2)
        geprueft = threading.Barrier(2)

        def eins(i):
            b = Budget(self.pfad, self.m)
            barriere.wait(timeout=10)
            try:
                token = b.reservieren(str(i), kosten_cent=6, tokens=60)
            except BudgetUeberschritten:
                token = None
            geprueft.wait(timeout=10)  # Gewinner hält die Reservierung bis beide geprüft haben
            stand = b.stand()
            for k, limit in b.limits.items():
                self.assertLessEqual(stand["verbucht"][k]
                                     + sum(r["bedarf"][k] for r in stand["reserviert"].values()), limit)
            if token:
                b.abschliessen(token, erfolg=True)
            return token is not None

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sum(pool.map(eins, range(2))), 1)
        self.assertEqual(self.b.stand()["verbucht"]["kosten_cent"], 6)

    def test_prozesse_budget_nie_ueberschritten(self):
        ctx = multiprocessing.get_context("spawn")
        barriere, q = ctx.Barrier(2), ctx.Queue()
        ps = [ctx.Process(target=_budget_prozess,
                          args=(self.pfad, self.basis / "mandate.toml", barriere, q)) for _ in range(2)]
        for p in ps:
            p.start()
        for p in ps:
            p.join(timeout=15)
            if p.is_alive():
                p.kill()
                p.join()
            self.assertEqual(p.exitcode, 0)
        self.assertEqual(sum(q.get(timeout=5) for _ in ps), 1)
        q.close()
        q.join_thread()
        stand = json.loads(self.pfad.read_text())
        self.assertEqual(stand["verbucht"]["kosten_cent"], 6)
        self.assertEqual(stand["reserviert"], {})

    def test_runner_modell_und_toolfehler_geben_budget_frei(self):
        l = hilfen.lauf(self.basis, "fehler")
        l.starten()
        self.addCleanup(l.trace.schliessen)
        with patch.object(l.adapter, "antworte", side_effect=ModellFehler("test")):
            self.assertEqual(l.mail_bearbeiten(l.mails[0]).urteil, "modell_fehler")
        self.assertEqual(l.budget.stand()["reserviert"], {})
        self.assertEqual(l.budget.stand()["verbucht"]["schritte"], 0)
        with patch.object(l.prozesse, "tool_ausfuehren", side_effect=ToolFehler("test")):
            self.assertEqual(l.mail_bearbeiten(l.mails[0]).urteil, "tool_fehler")
        self.assertEqual(l.budget.stand()["reserviert"], {})
        self.assertEqual(l.budget.stand()["verbucht"]["schritte"], 1)  # nur Modell erfolgreich
        self.assertIn("budget_freigegeben", [e["art"] for e in lesen(l.lauf_dir / "trace.jsonl")])
        self.assertTrue(verify(l.lauf_dir / "trace.jsonl", l.lauf_dir / "ANKER.txt")[0])

    def test_runner_reserviert_vor_modellaufruf_und_stoppt_bei_limit(self):
        l = hilfen.lauf(self.basis, "limit")
        l.starten()
        self.addCleanup(l.trace.schliessen)
        with patch.object(l.adapter, "budgetbedarf", return_value=dict(kosten_cent=1, tokens=0)), \
                patch.object(l.adapter, "antworte") as antwort:
            l.ausfuehren()
        antwort.assert_not_called()
        self.assertTrue(l.sv.gestoppt)
        self.assertEqual(l.budget.stand()["reserviert"], {})
