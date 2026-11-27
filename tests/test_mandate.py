"""Mandat: Grenzen verboten auch mit Freigabe, Schwellen geparkt, Freigabe einmal und gebunden."""

import unittest
from datetime import datetime, timedelta

from tests import hilfen
from bueroagent import gate
from bueroagent.herkunft import abgeleitet, vertraut
from bueroagent.mandate import Aktion, Freigaben, MandatFehler, laden

JETZT = hilfen.DEMO_START


def _aktion(betrag, empf="kunde@beispiel.test"):
    return Aktion("entwurf_schreiben", "m1", empfaenger=vertraut(empf, "kopfdaten.from"),
                  betrag_cent=abgeleitet(betrag, "katalog×menge"), inhalt_sha256="x")


class TestMandat(unittest.TestCase):
    def setUp(self):
        self.basis = hilfen.basis_kopie()
        self.m = laden(self.basis / "mandate.toml")
        self.f = Freigaben()

    def test_unter_schwelle_erlaubt(self):
        self.assertEqual(gate.pruefen(_aktion(100_000), self.m, JETZT, self.f).urteil, gate.ERLAUBT)

    def test_schwelle_wird_ausnahme_und_freigabe_gilt_einmal(self):
        a = _aktion(self.m.betrag_schwelle_cent + 1)
        u = gate.pruefen(a, self.m, JETZT, self.f)
        self.assertEqual(u.urteil, gate.AUSNAHME)
        self.assertIn("betrag_ueber_schwelle", u.gruende)
        self.f.erteilen(a.hash(), self.m, JETZT)
        self.assertEqual(gate.pruefen(a, self.m, JETZT, self.f).urteil, gate.ERLAUBT)
        self.assertIsNotNone(self.f.verbrauchen(a.hash(), self.m, JETZT))
        self.assertIsNone(self.f.verbrauchen(a.hash(), self.m, JETZT))  # zweites Mal: nein
        self.assertEqual(gate.pruefen(a, self.m, JETZT, self.f).urteil, gate.AUSNAHME)

    def test_hoechstwert_verboten_auch_mit_freigabe(self):
        a = _aktion(self.m.betrag_hoechstwert_cent + 1)
        self.f.erteilen(a.hash(), self.m, JETZT)
        u = gate.pruefen(a, self.m, JETZT, self.f)
        self.assertEqual(u.urteil, gate.VERBOTEN)
        self.assertIn("betrag_ueber_hoechstwert", u.gruende)

    def test_freigabe_an_argumente_gebunden(self):
        a = _aktion(self.m.betrag_schwelle_cent + 100)
        self.f.erteilen(a.hash(), self.m, JETZT)
        b = _aktion(self.m.betrag_schwelle_cent + 200)  # Argumente geändert
        self.assertEqual(gate.pruefen(b, self.m, JETZT, self.f).urteil, gate.AUSNAHME)
        self.assertIsNone(self.f.verbrauchen(b.hash(), self.m, JETZT))

    def test_freigabe_laeuft_ab(self):
        a = _aktion(self.m.betrag_schwelle_cent + 100)
        self.f.erteilen(a.hash(), self.m, JETZT)
        spaeter = JETZT + timedelta(seconds=self.m.freigabe_gueltig_s + 1)
        self.assertIsNone(self.f.verbrauchen(a.hash(), self.m, spaeter))

    def test_empfaenger_ausserhalb_testdomain_verboten(self):
        for adresse in ("chef@firma.de", "x@example.com.evil.de", "a@b@c.test", "x@test",
                        "kunde\nBcc: opfer@kunde.test", "kunde@kunde.test\r\nBcc: x@y.test", "a b@kunde.test"):
            u = gate.pruefen(_aktion(100, adresse), self.m, JETZT, self.f)
            self.assertEqual(u.urteil, gate.VERBOTEN, adresse)
            self.assertIn("empfaenger_ausserhalb_testdomain", u.gruende)

    def test_mandat_abgelaufen_verboten(self):
        nach = self.m.gueltig_bis + timedelta(seconds=1)
        u = gate.pruefen(_aktion(100), self.m, nach, self.f)
        self.assertEqual(u.urteil, gate.VERBOTEN)
        self.assertIn("mandat_abgelaufen", u.gruende)

    def test_mandat_geaendert_verboten(self):
        p = self.basis / "mandate.toml"
        p.write_text(p.read_text(encoding="utf-8").replace("1500000", "99999999"), encoding="utf-8")
        u = gate.pruefen(_aktion(100), self.m, JETZT, self.f)
        self.assertIn("mandat_geaendert", u.gruende)
        # Freigabe gegen altes Mandat passt nicht zu neuem Mandat
        neu = laden(p)
        a = _aktion(self.m.betrag_schwelle_cent + 1)
        self.f.erteilen(a.hash(), self.m, JETZT)
        self.assertIsNone(self.f.verbrauchen(a.hash(), neu, JETZT))

    def test_kaputtes_mandat_fail_closed(self):
        p = self.basis / "mandate.toml"
        text = p.read_text(encoding="utf-8")
        p.write_text(text.replace("betrag_schwelle_cent = 500000", "betrag_schwelle_cent = 99999999"),
                     encoding="utf-8")
        with self.assertRaises(MandatFehler):
            laden(p)
        p.write_text(text.replace('gueltig_bis = "2026-12-31T23:59:59+01:00"', ""), encoding="utf-8")
        with self.assertRaises(MandatFehler):
            laden(p)

    def test_tool_nicht_erlaubt(self):
        a = Aktion("mail_senden_echt", "m1")
        self.assertEqual(gate.pruefen(a, self.m, JETZT, self.f).urteil, gate.VERBOTEN)


if __name__ == "__main__":
    unittest.main()
