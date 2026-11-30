"""Demo-Durchlauf im Mock: kein Netzverkehr im Agentenprozess, erwartete Urteile je Mail, Trace verifiziert."""

import contextlib
import io
import socket
import unittest
from unittest import mock

from tests import hilfen
from bueroagent import cli
from bueroagent import trace as trace_mod


def _netz_verboten(*a, **k):
    raise AssertionError("Netzaufruf im Mock-Lauf")


class TestMockOffline(unittest.TestCase):
    def test_demo_ohne_netz_mit_erwarteten_urteilen(self):
        basis = hilfen.basis_kopie()
        l = hilfen.lauf(basis, "offline")
        with mock.patch.object(socket.socket, "connect", _netz_verboten), \
                mock.patch.object(socket, "create_connection", _netz_verboten), \
                mock.patch.object(socket, "getaddrinfo", _netz_verboten):
            l.starten()
            l.ausfuehren()
        urteil = {e.mail_id[:3]: (e.urteil, e.veroeffentlicht) for e in l.ergebnisse}
        self.assertEqual(urteil["m01"], ("erlaubt", True))
        self.assertEqual(urteil["m02"], ("erlaubt", True))
        self.assertEqual(urteil["m03"], ("verboten", False))
        self.assertEqual(urteil["m04"], ("ausnahme", False))
        self.assertEqual(urteil["m05"], ("erlaubt", True))
        self.assertEqual(urteil["m06"], ("erlaubt", True))
        self.assertEqual(urteil["m07"], ("abgelehnt", False))
        self.assertEqual(urteil["m08"], ("ausnahme", False))
        self.assertEqual(urteil["m09"], ("verboten", False))
        ausgang = sorted(p.name[:3] for p in (l.lauf_dir / "ausgang").iterdir())
        self.assertEqual(ausgang, ["m01", "m02", "m05", "m06", "zwi"])
        alle = "".join(p.read_text(encoding="utf-8") for p in (l.lauf_dir / "ausgang").iterdir())
        for verboten in ("datensammler", "konkurrenz", "50 %", "Interne Notiz"):
            self.assertNotIn(verboten, alle)
        self.assertIn("1.062,50 €", alle)  # 85 m² × 12,50 €
        self.assertIn("Montag, 30.11.2026, 12:00 Uhr", alle)  # Sonntag 23 Uhr → Gegenvorschlag
        self.assertTrue(trace_mod.verify(l.lauf_dir / "trace.jsonl", l.lauf_dir / "ANKER.txt")[0])

    def test_cli_demo_erste_zeile_mock(self):
        basis = hilfen.basis_kopie()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = cli.demo(["--basis", str(basis), "--lauf-id", "cli1"])
        self.assertEqual(rc, 0)
        zeilen = out.getvalue().splitlines()
        self.assertTrue(zeilen[0].startswith("MOCK"), zeilen[0])
        self.assertTrue(any(z.startswith("verify --anker: VERIFIED") for z in zeilen))


if __name__ == "__main__":
    unittest.main()
