"""Hash-Kette: jede Manipulation wird erkannt; Kürzung am Ende nur mit Anker."""

import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from tests import hilfen  # noqa: F401  (setzt sys.path)
from bueroagent.trace import Trace, kanonisch, verify, zeilen_hash
from bueroagent.uhr import VirtuelleUhr


def _kette(n=6):
    d = Path(tempfile.mkdtemp())
    t = Trace(d / "trace.jsonl", "lauf", "mock", VirtuelleUhr(datetime.fromisoformat("2026-11-27T20:00:00+01:00")))
    for i in range(n):
        t.log("ereignis", nr=i, text=f"Zeile {i} äöü")
    t.anker_schreiben(d / "ANKER.txt")
    t.schliessen()
    return d / "trace.jsonl", d / "ANKER.txt"


def _zeilen(p):
    return p.read_text(encoding="utf-8").splitlines()


def _schreiben(p, zeilen):
    p.write_text("".join(z + "\n" for z in zeilen), encoding="utf-8")


class TestTrace(unittest.TestCase):
    def test_unveraendert_verified(self):
        p, a = _kette()
        ok, m = verify(p, a)
        self.assertTrue(ok, m)
        self.assertTrue(m.startswith("VERIFIED"))

    def test_zeile_geaendert(self):
        p, a = _kette()
        z = _zeilen(p)
        e = json.loads(z[2]); e["text"] = "gefälscht"
        z[2] = kanonisch(e)
        _schreiben(p, z)
        ok, m = verify(p)
        self.assertFalse(ok)
        self.assertIn("Zeile 3", m)

    def test_zeile_geaendert_hash_neu_gerechnet(self):
        p, a = _kette()
        z = _zeilen(p)
        e = json.loads(z[2]); e["text"] = "gefälscht"; e["hash"] = zeilen_hash(e)
        z[2] = kanonisch(e)
        _schreiben(p, z)
        ok, m = verify(p)
        self.assertFalse(ok)
        self.assertIn("Zeile 4", m)  # Folgezeile verweist auf alten Hash

    def test_letzte_zeile_neu_gerechnet_nur_mit_anker(self):
        p, a = _kette()
        z = _zeilen(p)
        e = json.loads(z[-1]); e["text"] = "gefälscht"; e["hash"] = zeilen_hash(e)
        z[-1] = kanonisch(e)
        _schreiben(p, z)
        self.assertTrue(verify(p)[0])  # ohne Anker nicht erkennbar (ehrliche Grenze)
        self.assertFalse(verify(p, a)[0])

    def test_loeschen_einfuegen_umstellen(self):
        for art in ("loeschen", "einfuegen", "umstellen"):
            p, a = _kette()
            z = _zeilen(p)
            if art == "loeschen":
                del z[2]
            elif art == "einfuegen":
                z.insert(2, z[1])
            else:
                z[2], z[3] = z[3], z[2]
            _schreiben(p, z)
            self.assertFalse(verify(p)[0], art)

    def test_umformatiert(self):
        p, a = _kette()
        z = _zeilen(p)
        z[1] = json.dumps(json.loads(z[1]), sort_keys=True, ensure_ascii=False)  # mit Leerzeichen
        _schreiben(p, z)
        ok, m = verify(p)
        self.assertFalse(ok)
        self.assertIn("kanonisch", m)

    def test_kaputte_zeile_und_unvollstaendige_schlusszeile(self):
        p, a = _kette()
        z = _zeilen(p)
        z[1] = z[1][:-5]
        _schreiben(p, z)
        self.assertFalse(verify(p)[0])
        p, a = _kette()
        roh = p.read_bytes()
        p.write_bytes(roh[:-20])
        ok, m = verify(p)
        self.assertFalse(ok)
        self.assertIn("unvollständige", m)

    def test_kuerzung_am_ende_nur_mit_anker(self):
        p, a = _kette()
        _schreiben(p, _zeilen(p)[:-2])
        self.assertTrue(verify(p)[0])
        ok, m = verify(p, a)
        self.assertFalse(ok)
        self.assertIn("Anker", m)


if __name__ == "__main__":
    unittest.main()
