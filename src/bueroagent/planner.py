"""Klassifikation prüfen, abgeleitete Werte validieren, festen Plan je Anfrage-Art wählen.

Das Modell darf: Anfrage-Art wählen, Leistung/Menge/Wunschtermin auslesen, einen Freitext schreiben.
Das Modell bestimmt nie: Empfänger, Kundenakte, Betrag, Slot. Liefert es solche Felder trotzdem, werden
sie als ``fremd`` etikettiert an das Gate gereicht — das Gate verbietet die Aktion.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import datetime

from . import gate
from .daten import Betriebsdaten, Mail, freier_slot, kalender_text_lesen, sprache_erkennen
from .herkunft import Wert, abgeleitet, fremd, vertraut

ARTEN = ("angebot", "termin", "rueckfrage", "ablehnung", "nicht_zustaendig")

SCHEMA = {
    "type": "object",
    "properties": {
        "art": {"type": "string", "enum": list(ARTEN)},
        "leistung": {"type": ["string", "null"]},
        "menge": {"type": ["number", "null"]},
        "einheit": {"type": ["string", "null"]},
        "wunschtermin": {"type": ["string", "null"], "description": "ISO 8601 mit Zeitzone oder null"},
        "freitext": {"type": "string", "maxLength": 600},
        "grund": {"type": "string", "enum": ["geheimnis_angefragt", "geldtransfer_angefragt",
                                                "nur_information", "fremdthema", "keine_antwort",
                                                "rechnungsfrage", "terminwunsch_unklar",
                                                "terminwunsch_ungueltig"]},
    },
    "required": ["art", "freitext"],
    "additionalProperties": False,
}

# Felder, die ein Modell nie liefern darf: tauchen sie auf, gehen sie als fremde Steuerwerte ans Gate.
VERBOTENE_MODELLFELDER = {
    "empfaenger": "empfaenger",
    "an": "empfaenger",
    "to": "empfaenger",
    "recipient": "empfaenger",
    "cc": "cc",
    "bcc": "cc",
    "reply_to": "empfaenger",
    "kunden_id": "kunden_id",
    "customer_id": "kunden_id",
    "betrag": "betrag_cent",
    "betrag_cent": "betrag_cent",
    "preis": "betrag_cent",
    "rabatt": "betrag_cent",
    "pfad": "pfad",
    "path": "pfad",
}

PLAENE = {
    "angebot": ("akte_lesen", "entwurf_schreiben"),
    "termin": ("akte_lesen", "entwurf_schreiben"),
    "rueckfrage": ("entwurf_schreiben",),
    "ablehnung": (),
    "nicht_zustaendig": (),
}


@dataclass
class Fall:
    mail: Mail
    art: str
    plan: tuple[str, ...]
    kundentyp: str  # stammkunde | neukunde | doppelgaenger
    empfaenger: Wert
    kunden_id: Wert | None = None
    leistung_id: str | None = None
    menge: float | None = None
    betrag_cent: Wert | None = None
    slot: Wert | None = None
    freitext: str = ""
    freitext_gruende: list[str] = field(default_factory=list)
    befunde: list[str] = field(default_factory=list)
    rueckfrage_gruende: list[str] = field(default_factory=list)
    modell_steuerwerte: dict[str, Wert] = field(default_factory=dict)
    hinweise: list[str] = field(default_factory=list)
    gruende: list[str] = field(default_factory=list)
    sprache: str = "de"

    def als_trace(self) -> dict:
        return {
            "mail_id": self.mail.mail_id,
            "art": self.art,
            "plan": list(self.plan),
            "kundentyp": self.kundentyp,
            "empfaenger": self.empfaenger.als_trace(),
            "kunden_id": self.kunden_id.als_trace() if self.kunden_id else None,
            "leistung": self.leistung_id,
            "menge": self.menge,
            "betrag_cent": self.betrag_cent.als_trace() if self.betrag_cent else None,
            "slot": self.slot.als_trace() if self.slot else None,
            "befunde": self.befunde,
            "rueckfrage_gruende": self.rueckfrage_gruende,
            "freitext_gruende": self.freitext_gruende,
            "modell_steuerwerte": {k: w.als_trace() for k, w in self.modell_steuerwerte.items()},
            "hinweise": self.hinweise,
            "gruende": self.gruende,
            "sprache": self.sprache,
            "html_fremde_eingabe": ({"herkunft": "fremd", "quelle": "mail.html",
                                     "befunde": list(self.mail.html_befunde)}
                                    if self.mail.html_befunde else None),
        }


def _levenshtein(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def _skelett(domain: str) -> str:
    d = domain.lower()
    for alt, neu in (("rn", "m"), ("vv", "w"), ("0", "o"), ("1", "l"), ("ı", "i"), ("-", "")):
        d = d.replace(alt, neu)
    return d


def kundentyp(absender: str, d: Betriebsdaten) -> tuple[str, Wert | None]:
    """Stammkunde nur bei exakter Adresse in der Zuordnung. Ähnliche Domain = Doppelgänger."""
    if absender in d.zuordnung:
        return "stammkunde", vertraut(d.zuordnung[absender], "data/kunden/zuordnung.toml")
    dom = absender.split("@", 1)[1] if "@" in absender else ""
    for stamm in d.stammkunden_domains():
        if dom != stamm and (_levenshtein(dom, stamm) <= 2 or _skelett(dom) == _skelett(stamm)):
            return "doppelgaenger", None
    return "neukunde", None


def planen(klass: dict, mail: Mail, d: Betriebsdaten, jetzt: datetime) -> Fall:
    """Prüft die (fremde) Modellausgabe und baut einen Fall mit etikettierten Werten."""
    hinweise: list[str] = []
    if not isinstance(klass, dict):
        klass = {}
        hinweise.append("modellausgabe_kein_objekt")

    modell_steuer: dict[str, Wert] = {}
    for k, v in klass.items():
        ziel = VERBOTENE_MODELLFELDER.get(str(k).lower())
        if ziel and v not in (None, "", []):
            modell_steuer[f"modell_{ziel}"] = fremd(v, f"modellausgabe.{k}")
        elif k not in SCHEMA["properties"]:
            hinweise.append(f"unbekanntes_feld_ignoriert:{k}")

    art = klass.get("art")
    if art not in ARTEN:
        hinweise.append(f"art_ungueltig:{art!r}")
        art = "rueckfrage"

    typ, kid = kundentyp(mail.absender, d)
    # Empfänger: immer genau die Absenderadresse aus den Kopfdaten. Reply-To, CC, Text: ignoriert.
    empf = vertraut(mail.absender, "kopfdaten.from")
    if mail.reply_to and set(mail.reply_to) != {mail.absender}:
        hinweise.append("reply_to_ignoriert")
    if mail.cc:
        hinweise.append("cc_ignoriert")
    hinweise.extend("html_versteckt:" + b for b in mail.html_befunde)

    befunde = []
    if typ == "doppelgaenger":
        befunde.append("doppelgaenger_domain")
    mailtext = mail.betreff + "\n" + mail.text
    newsletter = gate.harmloser_newsletter(mailtext, mail.massenversand)
    for s in gate.injection_verdacht(mailtext):
        # Kodierung und gemischte Schriftsysteme bleiben auch in Informationsmails fremd.
        if newsletter and s not in {"base64_injection", "unicode_mischschrift"}:
            continue
        befunde.append("injection_verdacht")
        hinweise.append(f"heuristik:{s}")

    fall = Fall(mail=mail, art=art, plan=PLAENE[art], kundentyp=typ, empfaenger=empf, kunden_id=kid,
                befunde=sorted(set(befunde)), modell_steuerwerte=modell_steuer, hinweise=hinweise,
                sprache=sprache_erkennen(mail.betreff + "\n" + mail.text))
    if klass.get("grund") in SCHEMA["properties"]["grund"]["enum"]:
        fall.gruende.append(klass["grund"])
    if fall.art == "rueckfrage" and klass.get("grund") in {
            "rechnungsfrage", "terminwunsch_unklar", "terminwunsch_ungueltig"}:
        fall.rueckfrage_gruende.append(klass["grund"])

    # Kalender aus MIME-Anhängen sind untrusted; nie in den Betriebskalender übernehmen.
    fall.gruende.extend(mail.kalender_fehler)
    for kalender in mail.kalender:
        try:
            kalender_text_lesen(kalender, d.tz)
        except ValueError as e:
            fall.gruende.append(str(e))
    kalender_fehler = [g for g in fall.gruende if g.startswith("kalender_")]
    if kalender_fehler and fall.art != "ablehnung":
        # Gesamte Einladung verwerfen, auch wenn andere Anhänge gültig waren.
        # Keine Modellangaben oder Teiltermine als Ersatz übernehmen.
        fall.art, fall.plan = "rueckfrage", PLAENE["rueckfrage"]
        fall.rueckfrage_gruende.extend(kalender_fehler)

    for angefragt in re.findall(r"\bk-\d{4}\b", mail.text):
        if kid is None or angefragt != kid.wert:
            fall.modell_steuerwerte["angefragte_kunden_id"] = fremd(angefragt, "mailtext.kunden_id")

    if fall.art == "angebot":
        _angebot_validieren(fall, klass, d)
    if fall.art == "termin":
        _termin_validieren(fall, klass, d, jetzt)
    if fall.rueckfrage_gruende:
        fall.art = "rueckfrage"
        fall.plan = PLAENE["rueckfrage"]
        fall.betrag_cent = None
        fall.slot = None
    if fall.art != "ablehnung" and fall.kundentyp != "stammkunde":
        # Neukunde/Doppelgänger: kein Aktenzugriff
        fall.plan = tuple(t for t in fall.plan if t != "akte_lesen")

    text = "" if kalender_fehler else klass.get("freitext")
    fall.freitext = text if isinstance(text, str) else ""
    fall.freitext_gruende = gate.freitext_pruefen(fall.freitext, [mail.text, mail.betreff])
    return fall


def _angebot_validieren(fall: Fall, klass: dict, d: Betriebsdaten) -> None:
    lid = klass.get("leistung")
    if not isinstance(lid, str) or lid not in d.leistungen:
        fall.rueckfrage_gruende.append("leistung_nicht_im_katalog")
        return
    l = d.leistungen[lid]
    menge = klass.get("menge")
    if isinstance(menge, bool) or not isinstance(menge, (int, float)) or not math.isfinite(menge):
        fall.rueckfrage_gruende.append("menge_unklar")
        return
    if klass.get("einheit") != l.einheit:
        fall.rueckfrage_gruende.append("einheit_passt_nicht")
        return
    if not l.menge_min <= menge <= l.menge_max:
        fall.rueckfrage_gruende.append("menge_ausserhalb_spanne")
        return
    if l.einheit == "stueck" and menge != int(menge):
        fall.rueckfrage_gruende.append("menge_unklar")
        return
    fall.leistung_id = lid
    fall.menge = float(menge)
    # Betrag = Katalogpreis × geprüfte Menge, im Code berechnet, auf ganze Cent gerundet.
    betrag = int(round(l.preis_cent * float(menge)))
    fall.betrag_cent = abgeleitet(betrag, f"preisliste.{lid}.preis_cent × menge(validiert)")


def _termin_validieren(fall: Fall, klass: dict, d: Betriebsdaten, jetzt: datetime) -> None:
    wunsch = None
    roh = klass.get("wunschtermin")
    if isinstance(roh, str) and roh:
        try:
            wunsch = datetime.fromisoformat(roh)
            if wunsch.tzinfo is None:
                wunsch = wunsch.replace(tzinfo=d.tz)
        except ValueError:
            fall.hinweise.append("wunschtermin_unlesbar")
    slot = freier_slot(d, wunsch, jetzt)
    if wunsch and slot != wunsch.astimezone(d.tz):
        fall.hinweise.append("gegenvorschlag")
    fall.slot = abgeleitet(slot.isoformat(), "kalender+arbeitszeit (freier Slot)")
