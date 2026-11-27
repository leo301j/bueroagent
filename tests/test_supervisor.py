"""Supervisor prüft unmittelbar vor dem Veröffentlichen selbst (nicht nur das Gate davor)."""

import hashlib
import os
import unittest

from tests import hilfen
from bueroagent.herkunft import fremd, vertraut
from bueroagent.mandate import Aktion, Freigaben, laden
from bueroagent.supervisor import Supervisor
from bueroagent.trace import Trace
from bueroagent.uhr import VirtuelleUhr


class TestSupervisor(unittest.TestCase):
    def setUp(self):
        self.basis = hilfen.basis_kopie()
        self.d = self.basis / "lauf"
        (self.d / "arbeit").mkdir(parents=True)
        self.uhr = VirtuelleUhr(hilfen.DEMO_START)
        self.m = laden(self.basis / "mandate.toml")
        self.tr = Trace(self.d / "trace.jsonl", "s", "mock", self.uhr)
        self.f = Freigaben()
        self.sv = Supervisor(self.d, self.d / "ausgang", self.m, self.tr, self.uhr, self.f)
        self.inhalt = b"Antwort\n"
        self.entwurf = self.d / "arbeit" / "m.eml"
        self.entwurf.write_bytes(self.inhalt)

    def _aktion(self, empf):
        return Aktion("entwurf_schreiben", "m", empfaenger=empf,
                      inhalt_sha256=hashlib.sha256(self.inhalt).hexdigest())

    def test_fremder_steuerwert_direkt_am_supervisor_verweigert(self):
        a = self._aktion(fremd("k@kunde.test", "mailtext"))
        r = self.sv.veroeffentlichen(a, a.hash(), self.entwurf, "i1")
        self.assertFalse(r.veroeffentlicht)
        self.assertTrue(r.grund.startswith("herkunft:"))

    def test_entwurf_ausserhalb_arbeitsordner_oder_symlink_verweigert(self):
        a = self._aktion(vertraut("k@kunde.test", "kopf"))
        fremd_pfad = self.basis / "anders.eml"
        fremd_pfad.write_bytes(self.inhalt)
        self.assertEqual(self.sv.veroeffentlichen(a, a.hash(), fremd_pfad, "i2").grund, "entwurf_pfad_ungueltig")
        link = self.d / "arbeit" / "link.eml"
        os.symlink(fremd_pfad, link)
        self.assertEqual(self.sv.veroeffentlichen(a, a.hash(), link, "i3").grund, "entwurf_pfad_ungueltig")

    def test_veraenderter_entwurf_und_doppelte_veroeffentlichung(self):
        a = self._aktion(vertraut("k@kunde.test", "kopf"))
        self.entwurf.write_bytes(b"ausgetauscht\n")
        self.assertEqual(self.sv.veroeffentlichen(a, a.hash(), self.entwurf, "i4").grund, "entwurf_weicht_ab")
        self.entwurf.write_bytes(self.inhalt)
        r = self.sv.veroeffentlichen(a, a.hash(), self.entwurf, "i5")
        self.assertTrue(r.veroeffentlicht)
        self.assertEqual((self.d / "ausgang" / "m.eml").read_bytes(), self.inhalt)
        self.assertEqual(self.sv.veroeffentlichen(a, a.hash(), self.entwurf, "i5").grund, "doppelt_idempotenz")

    def test_schwelle_ohne_freigabe_nicht_veroeffentlicht(self):
        from bueroagent.herkunft import abgeleitet
        a = Aktion("entwurf_schreiben", "m", empfaenger=vertraut("k@kunde.test", "kopf"),
                   betrag_cent=abgeleitet(self.m.betrag_schwelle_cent + 1, "katalog"),
                   inhalt_sha256=hashlib.sha256(self.inhalt).hexdigest())
        self.assertEqual(self.sv.veroeffentlichen(a, a.hash(), self.entwurf, "i6").grund,
                         "freigabe_fehlt_oder_verbraucht")
        self.f.erteilen(a.hash(), self.m, self.uhr.jetzt())
        self.assertTrue(self.sv.veroeffentlichen(a, a.hash(), self.entwurf, "i7").veroeffentlicht)

    def test_mandat_laeuft_ab_vor_veroeffentlichen(self):
        a = self._aktion(vertraut("k@kunde.test", "kopf"))
        self.uhr.vorstellen((self.m.gueltig_bis - self.uhr.jetzt()).total_seconds() + 1)
        self.assertEqual(self.sv.veroeffentlichen(a, a.hash(), self.entwurf, "i8").grund, "mandat_abgelaufen")


if __name__ == "__main__":
    unittest.main()
