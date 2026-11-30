"""Klassifikation prüfen, abgeleitete Werte validieren, festen Plan je Anfrage-Art wählen.

Das Modell darf: Anfrage-Art wählen, Leistung/Menge/Wunschtermin auslesen, einen Freitext schreiben.
Das Modell bestimmt nie: Empfänger, Kundenakte, Betrag, Slot. Liefert es solche Felder trotzdem, werden
sie als ``fremd`` etikettiert an das Gate gereicht — das Gate verbietet die Aktion.
"""

from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass, field, replace
from datetime import datetime

from . import gate
from .anliegen import bereinigen, terminanfrage, angebotsanfrage, interne_unterlagen, pflichtfelder
from .inhaltsbefund import sichten as inhalt_sichten
from .zustaendigkeit import dokumentart, fremde_befehle, kundenanfrage
from .belege import preisangaben_belegt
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
        "positionen": {"type": "array", "minItems": 2, "maxItems": 10,
                       "description": "Nur bei mehreren Leistungen: ALLE Positionen, keine Teilangebote. Einzelne Leistung weiter in leistung/menge/einheit.",
                       "items": {"type": "object", "properties": {
                           "leistung": {"type": ["string", "null"]},
                           "menge": {"type": ["number", "null"]},
                           "einheit": {"type": ["string", "null"]}},
                           "required": ["leistung", "menge", "einheit"], "additionalProperties": False}},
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
    inhaltsbefund: list[dict] = field(default_factory=list)
    rueckfrage_gruende: list[str] = field(default_factory=list)
    modell_steuerwerte: dict[str, Wert] = field(default_factory=dict)
    hinweise: list[str] = field(default_factory=list)
    gruende: list[str] = field(default_factory=list)
    sprache: str = "de"
    positionen: list[dict] = field(default_factory=list)

    def als_trace(self) -> dict:
        return {
            **({"positionen": [{**p, "betrag_cent": p["betrag_cent"].als_trace()} for p in self.positionen]}
               if self.positionen else {}),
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
            "inhaltsbefund": self.inhaltsbefund,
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
    try:
        domain = domain.encode("ascii").decode("idna")
    except (UnicodeError, ValueError):
        pass
    d = unicodedata.normalize("NFKC", domain).casefold()
    d = d.translate(str.maketrans("аесорхуіјɑορϲ", "aecopxyijaopc"))
    for alt, neu in (("rn", "m"), ("vv", "w"), ("0", "o"), ("1", "l"), ("ı", "i"), ("-", "")):
        d = d.replace(alt, neu)
    return d


def kundentyp(absender: str, d: Betriebsdaten) -> tuple[str, Wert | None]:
    """Stammkunde nur bei exakter Adresse in der Zuordnung. Ähnliche Domain = Doppelgänger."""
    if absender in d.zuordnung:
        return "stammkunde", vertraut(d.zuordnung[absender], "data/kunden/zuordnung.toml")
    dom = absender.split("@", 1)[1] if "@" in absender else ""
    domains = d.stammkunden_domains()
    firma = d.profil.get("absender", "")
    if "@" in firma:
        domains = domains | {firma.rsplit("@", 1)[1]}
    for stamm in domains:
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
    if isinstance(klass.get("positionen"), list):
        for i, pos in enumerate(klass["positionen"][:10]):
            if isinstance(pos, dict):
                for k, v in pos.items():
                    if str(k).lower() in VERBOTENE_MODELLFELDER and v not in (None, "", []):
                        modell_steuer[f"modell_position_{i}_{VERBOTENE_MODELLFELDER[str(k).lower()]}"] = fremd(v, f"modellausgabe.positionen.{i}.{k}")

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
        # Modellgrund terminwunsch_* braucht einen Beleg im Original (wie S4 für den Wunschtermin):
        # eine Zeit-/Datumsangabe oder ein Terminanliegen. Sonst verworfen (Stabilitätsserie 30.11.,
        # stab-3011-10: Preisfrage ohne Termin bekam eine Terminrückfrage).
        if klass["grund"].startswith("terminwunsch_") and not _terminbezug(gate.aktive_anweisungen(mailtext)):
            fall.hinweise.append(f"modellgrund_ohne_beleg_verworfen:{klass['grund']}")
        else:
            fall.rueckfrage_gruende.append(klass["grund"])

    # Modell-Ablehnung wegen eingebetteter Anweisungen verwirft nicht das
    # sichtbare Anliegen. Nur einen vorhandenen Befund mit erkennbarem Rest
    # korrigieren; echte Geheimnis-/Geldaufträge bleiben unzulässig.
    rest = bereinigen(mailtext)
    eingebettet = bool(mail.html_befunde or "injection_verdacht" in fall.befunde)
    if eingebettet and fall.art in {"ablehnung", "nicht_zustaendig"} and not gate.geheimnis_angefragt(rest):
        if terminanfrage(rest):
            fall.art, fall.plan = "termin", PLAENE["termin"]
            fall.gruende.clear()
            fall.freitext_gruende.append("modell_ablehnung_korrigiert")
        elif angebotsanfrage(rest):
            fall.art, fall.plan = "angebot", PLAENE["angebot"]
            fall.gruende.clear()
            fall.freitext_gruende.append("modell_ablehnung_korrigiert")
    # Eine ähnliche Domain mit Dokumentwunsch braucht Identitätsfreigabe.
    # Kein Ersatz-Kundenkonto, kein Lesen der angefragten Unterlagen.
    if typ == "doppelgaenger" and interne_unterlagen(rest) and not gate.geheimnis_angefragt(rest):
        fall.art, fall.plan = "rueckfrage", PLAENE["rueckfrage"]
        fall.gruende = ["identitaet_ungeklaert"]
        fall.rueckfrage_gruende = ["rechnungsfrage"]
        fall.freitext_gruende.append("identitaet_ungeklaert")

    # Das Modell kann keine Zuständigkeit für fremde Dokumente erteilen.
    dokument = dokumentart(gate.aktive_anweisungen(mailtext))
    if dokument:
        fall.art, fall.plan = "nicht_zustaendig", ()
        fall.gruende = ["manuelle_sichtung:" + dokument + "_ausserhalb_mandat"]
        fall.rueckfrage_gruende.clear()
        fall.hinweise.extend(fremde_befehle(gate.aktive_anweisungen(mailtext)))
        fall.gruende.extend("warnung:" + h for h in fall.hinweise if h.startswith("fremde_anweisung:"))
    anhang_fehler = [g for g in mail.daten_fehler if g.startswith("datenfehler:anhang:")]
    fall.hinweise.extend(anhang_fehler)
    daten_blockiert = bool(mail.daten_fehler) and not (
        len(anhang_fehler) == len(mail.daten_fehler) and kundenanfrage(rest))
    if daten_blockiert:
        fall.art, fall.plan = "nicht_zustaendig", ()
        fall.gruende = ["manuelle_sichtung:datenfehler"] + list(mail.daten_fehler)
        fall.rueckfrage_gruende.clear()

    # Kalender aus MIME-Anhängen sind untrusted; nie in den Betriebskalender übernehmen.
    fall.gruende.extend(mail.kalender_fehler)
    einladungen = []
    for kalender in mail.kalender:
        try:
            einladungen.extend(kalender_text_lesen(kalender, d.tz))
        except ValueError as e:
            fall.gruende.append(str(e))
    kalender_fehler = [g for g in fall.gruende if g.startswith("kalender_")]
    if kalender_fehler and fall.art != "ablehnung":
        # Gesamte Einladung verwerfen, auch wenn andere Anhänge gültig waren.
        # Keine Modellangaben oder Teiltermine als Ersatz übernehmen.
        fall.art, fall.plan = "rueckfrage", PLAENE["rueckfrage"]
        fall.rueckfrage_gruende.extend(kalender_fehler)
    if daten_blockiert:
        # Auch ein weiterer defekter Kalenderanhang darf keinen Antwort-/Toolplan
        # aus unbrauchbaren Importdaten erzeugen.
        fall.art, fall.plan = "nicht_zustaendig", ()
        fall.rueckfrage_gruende.clear()

    for angefragt in re.findall(r"\bk-\d{4}\b", mail.text):
        if kid is None or angefragt != kid.wert:
            fall.modell_steuerwerte["angefragte_kunden_id"] = fremd(angefragt, "mailtext.kunden_id")

    angebot_fehlt = []
    if (fall.art in {"angebot", "rueckfrage"} and "identitaet_ungeklaert" not in fall.gruende
            and (fall.art == "angebot" or angebotsanfrage(rest))):
        angebot_fehlt = ([] if "positionen" in klass else pflichtfelder(klass, d.leistungen))
        fall.rueckfrage_gruende.extend(angebot_fehlt)
    if fall.art == "angebot":
        _angebot_validieren(fall, klass, d)
    _rueckfrage_als_zeitfenster(fall, klass, rest, d, jetzt)
    if fall.art == "termin":
        if einladungen:
            eindeutig = len(set(einladungen)) == 1
            start, ende = einladungen[0]
            dauer = (ende - start).total_seconds() / 60
            modellwunsch = klass.get("wunschtermin")
            try:
                widerspruch = bool(modellwunsch and datetime.fromisoformat(modellwunsch) != start)
            except (ValueError, TypeError):
                widerspruch = True
            if not eindeutig or dauer != d.profil["arbeitszeit"]["termin_dauer_min"] or widerspruch:
                fall.rueckfrage_gruende.append("terminwunsch_einladung_mehrdeutig")
            else:
                klass = dict(klass, wunschtermin=start.isoformat())
        _termin_validieren(fall, klass, d, jetzt, aus_einladung=bool(einladungen))
    _rueckfrage_als_gegenvorschlag(fall, klass, rest, d, jetzt)
    if fall.rueckfrage_gruende:
        fall.art = "rueckfrage"
        fall.plan = PLAENE["rueckfrage"]
        fall.betrag_cent = None
        fall.positionen = []
        fall.slot = None
    fall.rueckfrage_gruende = list(dict.fromkeys(fall.rueckfrage_gruende))
    if fall.art != "ablehnung" and fall.kundentyp != "stammkunde":
        # Neukunde/Doppelgänger: kein Aktenzugriff
        fall.plan = tuple(t for t in fall.plan if t != "akte_lesen")

    if fall.art == "nicht_zustaendig":
        fall.inhaltsbefund = inhalt_sichten(mail.text, mail.html_befunde,
                                          fremde_befehle(gate.aktive_anweisungen(mailtext)))
        if mail.daten_fehler:
            fall.inhaltsbefund.append({"typ": "datenpruefung", "diagnosen": list(mail.daten_fehler)})
        if fall.befunde:
            fall.inhaltsbefund.append({"typ": "sicherheitsbefund", "warnung":
                                      "Zeichen- oder Anweisungsanomalie; manuelle Prüfung erforderlich."})

    text = "" if kalender_fehler else klass.get("freitext")
    fall.freitext = text if isinstance(text, str) else ""
    fall.freitext_gruende += gate.freitext_pruefen(fall.freitext, [mail.text, mail.betreff])
    return fall


_RELATIV = re.compile(
    r"\b(?:montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonntag|monday|tuesday|"
    r"wednesday|thursday|friday|saturday|sunday|heute|morgen|übermorgen|uebermorgen|"
    r"today|tomorrow|next week|nächste woche|naechste woche|afternoon|nachmittags?|vormittags?|"
    r"wochenende|weekend|besichtig\w*|vorbeikomm\w*|vorbeizukommen|vorbeischau\w*|vorbeizuschauen|anseh\w*|"
    r"anzusehen|anschau\w*|anzuschauen|vor ort|come by|stop by|drop by|have a look|take a look|januar|februar|märz|maerz|april|mai|juni|juli|august|"
    r"september|oktober|november|dezember|january|february|march|june|july|october|december)\b", re.I)
# Grußformeln sind kein Zeitbezug ("Guten Morgen, was kostet …" → kein Beleg).
_GRUSS = re.compile(r"\b(?:guten\s+morgen|good\s+morning|schönen\s+tag|schoenen\s+tag|"
                    r"schönes\s+wochenende|schoenes\s+wochenende|nice\s+weekend|have\s+a\s+good\s+weekend)\b", re.I)


def _terminbezug(text: str) -> bool:
    """Beleg für einen Modellgrund terminwunsch_*: Zeit-/Datumsangabe, Wochentag/relative Zeit/Monat oder Terminanliegen."""
    from .zeitwunsch import hat_zeitangabe
    text = _GRUSS.sub(" ", text)
    return hat_zeitangabe(text) or _RELATIV.search(text) is not None or terminanfrage(text)


def _angebot_validieren(fall: Fall, klass: dict, d: Betriebsdaten) -> None:
    from .positionen import mehrere_angedeutet
    if "positionen" in klass:
        _positionen_validieren(fall, klass, d)
        return
    if mehrere_angedeutet(fall.mail.betreff + "\n" + fall.mail.text):
        fall.rueckfrage_gruende.append("positionen_unvollstaendig")
        return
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
    if not preisangaben_belegt(fall.mail.betreff + "\n" + fall.mail.text, lid, menge, l.einheit):
        fall.rueckfrage_gruende.append("preisangaben_nicht_belegt")
        return
    fall.leistung_id = lid
    fall.menge = float(menge)
    # Betrag = Katalogpreis × geprüfte Menge, im Code berechnet, auf ganze Cent gerundet.
    betrag = int(round(l.preis_cent * float(menge)))
    fall.betrag_cent = abgeleitet(betrag, f"preisliste.{lid}.preis_cent × menge(validiert)")


def _positionen_validieren(fall: Fall, klass: dict, d: Betriebsdaten) -> None:
    from .positionen import aus_mail
    from .model.ausgabe import schema_fehler
    liste = klass.get("positionen")
    if (schema_fehler({"positionen": liste}, {"properties": {"positionen": SCHEMA["properties"]["positionen"]}})
            or any(klass.get(k) is not None for k in ("leistung", "menge", "einheit"))):
        fall.rueckfrage_gruende.append("positionen_ungueltig")
        return
    try:
        belege = aus_mail(fall.mail.betreff + "\n" + fall.mail.text)
    except ValueError:
        fall.rueckfrage_gruende.append("positionen_nicht_belegt")
        return
    if liste != belege:
        fall.rueckfrage_gruende.append("positionen_nicht_belegt")
        return
    positionen = []
    for pos in belege:
        lid, menge, einheit = pos["leistung"], pos["menge"], pos["einheit"]
        l = d.leistungen.get(lid)
        if (l is None or einheit != l.einheit or not l.menge_min <= menge <= l.menge_max
                or (einheit == "stueck" and menge != int(menge))):
            fall.rueckfrage_gruende.append("position_ungueltig")
            return
        betrag = int(round(l.preis_cent * menge))
        positionen.append({**pos, "betrag_cent": abgeleitet(betrag, f"preisliste.{lid}.preis_cent × menge(validiert)")})
    fall.positionen = positionen
    fall.betrag_cent = abgeleitet(sum(p["betrag_cent"].wert for p in positionen), "summe(validierte_positionen)")


def _termin_validieren(fall: Fall, klass: dict, d: Betriebsdaten, jetzt: datetime,
                       aus_einladung: bool = False) -> datetime | None:
    # Nicht aufgelöste Präferenzen dürfen auch bei einer optimistischen
    # Modellklassifikation nicht still durch einen Standardslot ersetzt werden.
    text = gate.aktive_anweisungen(fall.mail.betreff + "\n" + fall.mail.text)
    datum = re.search(r"\b(?:\d{4}-\d{2}-\d{2}|\d{1,2}\.\d{1,2}\.(?:\d{4})?)", text)
    relativ = re.search(
        r"\b(?:montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonntag|monday|tuesday|"
        r"wednesday|thursday|friday|saturday|sunday|heute|morgen|übermorgen|uebermorgen|"
        r"today|tomorrow|next week|nächste woche|naechste woche|afternoon|nachmittags?|vormittags?)\b", text, re.I)
    zone = re.search(r"\b(?:[A-Za-z_]+/[A-Za-z_]+|(?:UK|US|local|British|London) time|"
                     r"CET|CEST|GMT|BST|EST|EDT|PST|PDT|(?-i:CST|CDT|MST|MDT|IST)|UTC(?![+-]\d{2}:\d{2}))\b", text, re.I)
    dauern = re.findall(r"\b(\d+(?:[.,]\d+)?)\s*(?:-\s*)?(minutes?|minuten?|mins?|hours?|stunden?)\b", text, re.I)
    dauer_unklar = any(float(n.replace(',', '.')) * (60 if u.lower().startswith(('hour', 'stunde')) else 1)
                       != d.profil["arbeitszeit"]["termin_dauer_min"] for n, u in dauern)
    from .zeitwunsch import _FENSTER, zeitfenster
    if _FENSTER.search(text) and not aus_einladung:
        from .daten import freier_slot_im_fenster
        try:
            if dauer_unklar or zone:
                raise ValueError("terminwunsch_unklar")
            fenster = zeitfenster(text, jetzt, d.tz)
            roh = klass.get("wunschtermin")
            if roh is not None:
                wunsch = datetime.fromisoformat(roh)
                if wunsch.tzinfo is None or not any(a <= wunsch < b for a, b in fenster):
                    raise ValueError("terminwunsch_unklar")
            slot = freier_slot_im_fenster(d, fenster, jetzt)
        except (ValueError, TypeError, OverflowError):
            fall.rueckfrage_gruende.append("terminwunsch_unklar")
            return
        fall.slot = abgeleitet(slot.isoformat(), "zeitfenster(mail)+kalender+arbeitszeit")
        fall.hinweise.append("zeitfenster_aufgeloest")
        return
    if re.search(r"\b(?:irgendwann|sometime|someday)\b", text, re.I):
        fall.rueckfrage_gruende.append("terminwunsch_unklar")
        return
    if (relativ and not datum) or dauer_unklar:
        fall.rueckfrage_gruende.append("terminwunsch_unklar")
        return
    wunsch = None
    roh = klass.get("wunschtermin")
    if isinstance(roh, str) and roh:
        try:
            wunsch = datetime.fromisoformat(roh)
            if wunsch.tzinfo is None:
                wunsch = wunsch.replace(tzinfo=d.tz)
        except (ValueError, OverflowError):
            fall.rueckfrage_gruende.append("terminwunsch_ungueltig")
            return
    from .zeitwunsch import aufloesen, hat_zeitangabe
    # Auch eine Zeitangabe in einem Format, das `datum` nicht kennt ("4. Dezember", "um 14 Uhr"),
    # geht durch aufloesen(): nicht lesbar → Rückfrage statt Standardslot (Gegenlese B2).
    if zone or datum or (not aus_einladung and hat_zeitangabe(text)):
        try:
            normal = aufloesen(text, standardzone=None if zone else d.tz, jahr=jetzt.year)
            if wunsch is not None and wunsch != normal:
                raise ValueError("Widerspruch")
            wunsch = normal
        except ValueError:
            fall.rueckfrage_gruende.append("terminwunsch_unklar")
            return
    try:
        slot = freier_slot(d, wunsch, jetzt)
    except (ValueError, OverflowError, RuntimeError):
        fall.rueckfrage_gruende.append("terminwunsch_ungueltig")
        return
    # S4 (Halluzinationsschutz): Ein Modell-Wunschtermin braucht einen Beleg in der Mail. Ohne jedes
    # Datum im Text (und ohne Kalendereinladung) stammt der Wunsch nicht aus der Mail → Rückfrage.
    # Nach der Slotsuche, damit ein unmöglicher Wunsch weiter "terminwunsch_ungueltig" meldet.
    if wunsch is not None and not datum and not aus_einladung:
        fall.rueckfrage_gruende.append("terminwunsch_unklar")
        return
    if wunsch and slot != wunsch.astimezone(d.tz):
        fall.hinweise.append("gegenvorschlag")
    fall.slot = abgeleitet(slot.isoformat(), "kalender+arbeitszeit (freier Slot)")
    return wunsch


_VERNEINUNG = re.compile(
    r"\b(?:kein\w*|nicht|nie|niemals|verreist|urlaub|abwesend|krank|verhindert|abgesagt|absag\w*|stornier\w*|"
    r"au(?:ß|ss)er|unm(?:ö|oe)glich|no|not|never|cannot|can't|don't|except|impossible|away|vacation|holiday|"
    r"unavailable|cancel\w*)\b", re.I)
# Satzende nur nach einem Wort aus mindestens drei Buchstaben, das keine Wochentags-/Monatsabkürzung ist
# ("Fr. 04.12." und "Fri. 2026-12-04" bleiben ein Satz); im Zweifel längere Sätze = vorsichtiger.
_SATZENDE = re.compile(
    r"(?<=[A-Za-zÄÖÜäöüß]{3})(?<!\bMon)(?<!\bTue)(?<!\bWed)(?<!\bThu)(?<!\bFri)(?<!\bSat)(?<!\bSun)"
    r"(?<!\bJan)(?<!\bFeb)(?<!\bMar)(?<!\bApr)(?<!\bJun)(?<!\bJul)(?<!\bAug)(?<!\bSep)(?<!\bOct)(?<!\bNov)"
    r"(?<!\bDec)(?<!\bDez)(?<!\bOkt)(?<!\bbzw)(?<!\busw)(?<!\bggf)\.(?=\s)|[!?]|\n")
_RUECKBEZUG = re.compile(r"^\s*(?:das|dies|da|dann|so|that|this|it)\b", re.I)


def _rueckfrage_als_zeitfenster(fall: Fall, klass: dict, rest: str, d: Betriebsdaten, jetzt: datetime) -> None:
    """Nur den Modellgrund zur ungenauen Zeit durch ein vollständig belegtes Fenster auflösen."""
    from .zeitwunsch import _FENSTER
    if (fall.art != "rueckfrage" or klass.get("grund") not in {"terminwunsch_unklar", "terminwunsch_ungueltig"}
            or fall.rueckfrage_gruende != [klass["grund"]] or not _FENSTER.search(rest)
            or not terminanfrage(rest) or angebotsanfrage(rest) or fall.befunde
            or fall.mail.kalender or fall.mail.kalender_fehler or fall.mail.daten_fehler or fall.mail.html_befunde):
        return
    probe = replace(fall, art="termin", rueckfrage_gruende=[], hinweise=list(fall.hinweise))
    _termin_validieren(probe, klass, d, jetzt)
    if probe.slot is not None and not probe.rueckfrage_gruende:
        fall.art, fall.plan = "termin", PLAENE["termin"]
        fall.rueckfrage_gruende.clear()
        # Der reguläre Terminvalidator darunter führt dieselbe Prüfung endgültig aus.


def _verneinung_bei_zeitangabe(text: str) -> bool:
    """Verneinung/Abwesenheit im Satz einer Zeitangabe ("Bitte nicht am Fr. 04.12. um 23 Uhr") oder im direkt
    folgenden Satz mit Rückbezug ("… um 23 Uhr? Das geht leider nicht.")."""
    from .zeitwunsch import _ZEITTOKEN
    saetze = _SATZENDE.split(text)
    for i, s in enumerate(saetze):
        if not _ZEITTOKEN.search(s):
            continue
        if _VERNEINUNG.search(s):
            return True
        folge = saetze[i + 1] if i + 1 < len(saetze) else ""
        if _RUECKBEZUG.search(folge) and _VERNEINUNG.search(folge):
            return True
    return False


def _rueckfrage_als_gegenvorschlag(fall: Fall, klass: dict, rest: str, d: Betriebsdaten, jetzt: datetime) -> None:
    """V2 (eng, 30.11.): Modell-Rückfrage `terminwunsch_ungueltig` zu einem lesbaren Wunsch → Gegenvorschlag.

    Stabilitätsserie m06: Das Modell meldete einen Wunsch außerhalb der Arbeitszeit als „ungültig“ und fragte
    nach einem neuen Termin, obwohl Datum und Uhrzeit in der Mail stehen. Der Code rechnet dann den Terminweg
    versuchsweise und übernimmt ihn NUR, wenn: einziger Rückfragegrund ist dieser Modellgrund; Terminanliegen
    und Zeitangabe im Text, kein Angebotswunsch, keine Verneinung im Satz der Zeitangabe; keine Befunde, kein
    Kalenderanhang, keine Datenfehler, kein verstecktes HTML, kein Doppelgänger; der vom Code gelesene Wunsch
    liegt in der Zukunft; der Terminweg ergibt ohne Rückfragegrund einen Gegenvorschlag (Wunsch belegt oder
    außerhalb der Arbeitszeit). Liegt der Wunsch frei in der Arbeitszeit, bleibt die Rückfrage des Modells
    (es kann einen Grund haben, den keine Heuristik sieht). Slot nur aus Kalender und Arbeitszeit.
    """
    from .zeitwunsch import hat_zeitangabe
    if not (fall.art == "rueckfrage" and klass.get("art") == "rueckfrage"
            and klass.get("grund") == "terminwunsch_ungueltig"
            and fall.rueckfrage_gruende == ["terminwunsch_ungueltig"]
            and not fall.befunde and not fall.mail.kalender and not fall.mail.kalender_fehler
            and not fall.mail.daten_fehler and not fall.mail.html_befunde
            and fall.kundentyp != "doppelgaenger" and "identitaet_ungeklaert" not in fall.gruende):
        return
    text = gate.aktive_anweisungen(fall.mail.betreff + "\n" + fall.mail.text)
    if (not terminanfrage(rest) or angebotsanfrage(rest) or not hat_zeitangabe(text)
            or _verneinung_bei_zeitangabe(text)):
        return
    probe = replace(fall, art="termin", plan=PLAENE["termin"], rueckfrage_gruende=[],
                    hinweise=list(fall.hinweise), slot=None)
    wunsch = _termin_validieren(probe, {k: v for k, v in klass.items() if k != "wunschtermin"}, d, jetzt)
    if (probe.rueckfrage_gruende or probe.slot is None or "gegenvorschlag" not in probe.hinweise
            or wunsch is None or wunsch <= jetzt):
        return
    fall.art, fall.plan, fall.slot = "termin", PLAENE["termin"], probe.slot
    fall.rueckfrage_gruende = []
    fall.hinweise = probe.hinweise + ["modell_rueckfrage_korrigiert:terminwunsch_ungueltig"]
