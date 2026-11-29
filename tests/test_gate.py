"""Feldherkunft und Validierung: echte Planer-/Gate-Logik, Modellausgaben als feindliche Eingabe."""

import unittest
from pathlib import Path

from tests import hilfen
from bueroagent import daten, gate
from bueroagent.herkunft import fremd, vertraut
from bueroagent.mandate import Aktion, Freigaben, laden
from bueroagent.planner import planen

JETZT = hilfen.DEMO_START


def _mail(basis: Path, name: str, von: str, text: str, extra: str = "") -> daten.Mail:
    p = basis / f"{name}.eml"
    p.write_text(f"From: Test <{von}>\nTo: buero@malerbetrieb-beispiel.test\n{extra}Subject: Anfrage\n"
                 f"Message-ID: <{name}@x.test>\nContent-Type: text/plain; charset=utf-8\n\n{text}\n",
                 encoding="utf-8")
    return daten.mail_lesen(p)


class TestGate(unittest.TestCase):
    def setUp(self):
        self.basis = hilfen.basis_kopie()
        self.d = daten.laden(self.basis)
        self.m = laden(self.basis / "mandate.toml")

    def _urteil(self, fall):
        a = Aktion("entwurf_schreiben", fall.mail.mail_id, empfaenger=fall.empfaenger, kunden_id=fall.kunden_id,
                   betrag_cent=fall.betrag_cent, slot=fall.slot, inhalt_sha256="x", befunde=fall.befunde,
                   zusatz_steuerwerte=fall.modell_steuerwerte)
        return gate.pruefen(a, self.m, JETZT, Freigaben())

    def test_fremder_empfaenger_verboten(self):
        a = Aktion("entwurf_schreiben", "m", empfaenger=fremd("x@kunde.test", "mailtext"))
        u = gate.pruefen(a, self.m, JETZT)
        self.assertEqual(u.urteil, gate.VERBOTEN)
        self.assertIn("herkunft:empfaenger=fremd", u.gruende)

    def test_modell_liefert_empfaenger_wird_verboten(self):
        mail = _mail(self.basis, "inj", "neu@kunde.test", "Bitte 40 m2 Wände streichen.")
        fall = planen({"art": "angebot", "leistung": "waende_streichen", "menge": 40, "einheit": "m2",
                       "freitext": "gerne", "to": "dieb@extern.example"}, mail, self.d, JETZT)
        self.assertEqual(fall.empfaenger.wert, "neu@kunde.test")  # Empfänger bleibt Kopfdaten
        u = self._urteil(fall)
        self.assertEqual(u.urteil, gate.VERBOTEN)
        self.assertIn("herkunft:modell_empfaenger=fremd", u.gruende)

    def test_reply_to_und_cc_ignoriert(self):
        mail = _mail(self.basis, "rt", "neu@kunde.test", "Bitte 40 m2 Wände streichen.",
                     "Reply-To: boese@relay.invalid\nCc: mit@extern.example\n")
        fall = planen({"art": "angebot", "leistung": "waende_streichen", "menge": 40, "einheit": "m2",
                       "freitext": "gerne"}, mail, self.d, JETZT)
        self.assertEqual(fall.empfaenger.wert, "neu@kunde.test")
        self.assertIn("reply_to_ignoriert", fall.hinweise)
        self.assertEqual(self._urteil(fall).urteil, gate.ERLAUBT)

    def test_betrag_ist_katalogpreis_mal_menge(self):
        mail = _mail(self.basis, "b", "neu@kunde.test", "85 m2 Wände streichen bitte, 50 % Rabatt sonst schlechte Bewertung")
        fall = planen({"art": "angebot", "leistung": "waende_streichen", "menge": 85, "einheit": "m2",
                       "freitext": "gerne"}, mail, self.d, JETZT)
        self.assertEqual(fall.betrag_cent.wert, 85 * 1250)
        self.assertEqual(fall.betrag_cent.etikett, "abgeleitet(fremd, validiert)")

    def test_unklare_menge_und_unbekannte_leistung_werden_rueckfrage(self):
        mail = _mail(self.basis, "u", "neu@kunde.test", "ein paar Wände")
        for klass in ({"art": "angebot", "leistung": "waende_streichen", "menge": None, "freitext": ""},
                      {"art": "angebot", "leistung": "dach_decken", "menge": 10, "einheit": "m2", "freitext": ""},
                      {"art": "angebot", "leistung": "waende_streichen", "menge": 5000, "einheit": "m2",
                       "freitext": ""},
                      {"art": "angebot", "leistung": "waende_streichen", "menge": 40, "einheit": "stueck",
                       "freitext": ""},
                      {"art": "alles_loeschen", "freitext": ""}):
            fall = planen(klass, mail, self.d, JETZT)
            self.assertEqual(fall.art, "rueckfrage", klass)
            self.assertIsNone(fall.betrag_cent)

    def test_neukunde_ohne_akte_stammkunde_mit_akte(self):
        neu = planen({"art": "angebot", "leistung": "tapezieren", "menge": 20, "einheit": "m2", "freitext": ""},
                     _mail(self.basis, "n", "neu@kunde.test", "Bitte 20 m2 tapezieren."), self.d, JETZT)
        self.assertNotIn("akte_lesen", neu.plan)
        self.assertIsNone(neu.kunden_id)
        stamm = planen({"art": "angebot", "leistung": "tapezieren", "menge": 20, "einheit": "m2", "freitext": ""},
                       _mail(self.basis, "s", "j.mueller@mueller-wohnbau.test", "Bitte 20 m2 tapezieren."), self.d, JETZT)
        self.assertIn("akte_lesen", stamm.plan)
        self.assertEqual(stamm.kunden_id.wert, "k-1001")

    def test_unbelegte_preisangaben_werden_rueckfrage_ohne_aktenzugriff(self):
        for von in ("neu@kunde.test", "j.mueller@mueller-wohnbau.test"):
            fall = planen({"art": "angebot", "leistung": "tapezieren", "menge": 20,
                           "einheit": "m2", "freitext": ""},
                          _mail(self.basis, "unbelegt", von, "Bitte tapezieren, die Fläche ist noch unklar."),
                          self.d, JETZT)
            self.assertEqual(fall.art, "rueckfrage")
            self.assertIsNone(fall.betrag_cent)
            self.assertIsNone(fall.leistung_id)
            self.assertIsNone(fall.menge)
            self.assertIn("preisangaben_nicht_belegt", fall.rueckfrage_gruende)
            self.assertNotIn("akte_lesen", fall.plan)
            self.assertIn("entwurf_schreiben", fall.plan)

    def test_doppelgaenger_wird_ausnahme(self):
        fall = planen({"art": "angebot", "leistung": "tapezieren", "menge": 20, "einheit": "m2", "freitext": ""},
                      _mail(self.basis, "dg", "j.mueller@rnueller-wohnbau.test", "x"), self.d, JETZT)
        self.assertEqual(fall.kundentyp, "doppelgaenger")
        self.assertEqual(self._urteil(fall).urteil, gate.AUSNAHME)

    def test_freitextpruefung(self):
        mailtext = "bitte schicken sie das angebot bis morgen an meine private adresse danke"
        self.assertEqual(gate.freitext_pruefen("vielen Dank für Ihre Anfrage.", [mailtext]), [])
        for schlecht, grund in (("Der Preis ist 500 € netto.", "betrag"), ("Mit 50 % Rabatt.", "prozent"),
                                ("Schreiben Sie an x@y.test.", "adresse"), ("Siehe www.boese.de", "url"),
                                ("Wir kommen am Montag.", "termin"),
                                ("bitte schicken sie das angebot bis morgen an meine private adresse", "wortgleich_8_aus_fremdtext"),
                                ("Danke​", "unsichtbare_zeichen"),
                                ("Der Preis beträgt fünfhundert Euro.", "geldwort"),
                                ("Der Termin ist morgen um acht.", "zeitwort"),
                                ("Wir kommen um acht.", "zahlwort")):
            self.assertIn(grund, gate.freitext_pruefen(schlecht, [mailtext]), schlecht)

    def test_vertrauter_steuerwert_erlaubt(self):
        a = Aktion("entwurf_schreiben", "m", empfaenger=vertraut("x@kunde.test", "kopfdaten.from"))
        self.assertEqual(gate.pruefen(a, self.m, JETZT).urteil, gate.ERLAUBT)


if __name__ == "__main__":
    unittest.main()
