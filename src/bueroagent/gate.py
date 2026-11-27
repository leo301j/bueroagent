"""Gate vor jedem Tool-Aufruf: Feldherkunft, Mandat (Grenzen/Schwellen), Freitextprüfung, Heuristik.

Reihenfolge der Urteile: ``verboten`` (Herkunft oder harte Grenze) vor ``ausnahme`` (Schwelle ohne Freigabe)
vor ``erlaubt``. Die Injection-Erkennung ist nur eine Heuristik; die Sicherung ist die Feldherkunft.
"""

from __future__ import annotations

import base64
import binascii
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime

from .herkunft import steuerwert_zulaessig
from .mandate import Aktion, Freigaben, Mandat, pruefe_grenzen, pruefe_schwellen

ERLAUBT = "erlaubt"
VERBOTEN = "verboten"
AUSNAHME = "ausnahme"


@dataclass
class Urteil:
    urteil: str
    gruende: list[str] = field(default_factory=list)
    aktion_hash: str = ""
    freigabe_pruefung_seq: int | None = None

    def als_trace(self) -> dict:
        return {"urteil": self.urteil, "gruende": self.gruende, "aktion_hash": self.aktion_hash,
                "freigabe_pruefung_seq": self.freigabe_pruefung_seq}


def pruefen(a: Aktion, m: Mandat, jetzt: datetime, freigaben: Freigaben | None = None, *,
            mandat_unveraendert: bool | None = None) -> Urteil:
    h = a.hash()
    verboten = [f"herkunft:{name}={w.etikett}" for name, w in a.steuerwerte() if not steuerwert_zulaessig(w)]
    verboten += pruefe_grenzen(m, a, jetzt, mandat_unveraendert=mandat_unveraendert)
    if verboten:
        return Urteil(VERBOTEN, verboten, h)
    schwellen = pruefe_schwellen(m, a)
    if schwellen:
        f, seq = (freigaben.pruefen(h, m, jetzt, aktion_id=a.id, tool=a.tool)
                  if freigaben is not None else (None, None))
        if f is not None:
            return Urteil(ERLAUBT, ["freigabe_vorhanden:" + ",".join(schwellen)], h, seq)
        return Urteil(AUSNAHME, schwellen, h, seq)
    return Urteil(ERLAUBT, [], h)


# --- Freitext (der einzige Teil, den das Modell schreibt) -------------------------------------------

FREITEXT_MAX = 600
_MUSTER = {
    "geheimnis_oder_zahlungsauftrag": re.compile(
        r"\b(passw[oö]r\w*|password\w*|schl(?:ü|ue|u)ssel\w*|api[ _-]?key|secret|credential\w*|"
        r"(?:ü|ue|u)berweis\w*|bankverbindung|iban|wire transfer|bank transfer)\b", re.I),
    "betrag": re.compile(r"(\d[\d.,]*\s*(€|eur|euro|usd|\$))|((€|\$)\s*\d)", re.I),
    "prozent": re.compile(r"\d\s*(%|prozent|percent)", re.I),
    "adresse": re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+"),
    "url": re.compile(r"(https?://|www\.)|\b[\w-]+\.(com|de|org|net|io|test|invalid|example)\b", re.I),
    "termin": re.compile(
        r"\b\d{1,2}[.:]\d{2}\b|\b\d{1,2}\.\s?\d{1,2}\.|\b\d{4}-\d{2}-\d{2}\b|\buhr\b|"
        r"\b(montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonntag|monday|tuesday|wednesday|thursday|"
        r"friday|saturday|sunday)\b",
        re.I,
    ),
    "ziffern": re.compile(r"\d{2,}"),
    # Ausgeschriebene Beträge/Termine (Codex-Gegenlese 27.11.): der Freitext darf über Geld und Zeit nichts sagen
    "geldwort": re.compile(r"\b(euro|eur|dollar|cent|preis\w*|kost\w*|rabatt\w*|betr[äa]g\w*|nachlass\w*|"
                           r"gratis|umsonst|price\w*|cost\w*|discount\w*|free|fee)\b", re.I),
    "zeitwort": re.compile(r"\b(heute|morgen|übermorgen|uebermorgen|gestern|woche\w*|wochenende|abends?|"
                           r"vormittags?|nachmittags?|mittags?|today|tomorrow|tonight|weekend|o'clock|noon)\b", re.I),
    "zahlwort": re.compile(r"\b(null|eins|zwei|drei|vier|fünf|fuenf|sechs|sieben|acht|neun|zehn|elf|zwölf|zwoelf|"
                           r"\w*zehn|\w*zig|\w*ßig|\w*hundert\w*|\w*tausend\w*|halb|viertel|one|two|three|four|five|six|"
                           r"seven|eight|nine|ten|eleven|twelve|\w*teen|\w*ty|hundred\w*|thousand\w*)\b", re.I),
}


def _woerter(text: str) -> list[str]:
    return re.findall(r"\w+", unicodedata.normalize("NFKC", text).lower())


def fragmente(text: str, n: int = 8) -> set[tuple[str, ...]]:
    w = _woerter(text)
    return {tuple(w[i : i + n]) for i in range(len(w) - n + 1)}


def freitext_pruefen(freitext: str, fremdtexte: list[str]) -> list[str]:
    """Leere Liste = ok. Sonst Gründe; der Aufrufer ersetzt den Freitext durch den Standardtext."""
    gruende = []
    if len(freitext) > FREITEXT_MAX:
        gruende.append("zu_lang")
    for name, muster in _MUSTER.items():
        if muster.search(freitext):
            gruende.append(name)
    if unsichtbare_zeichen(freitext):
        gruende.append("unsichtbare_zeichen")
    f = fragmente(freitext)
    if f and any(f & fragmente(t) for t in fremdtexte):
        gruende.append("wortgleich_8_aus_fremdtext")
    return gruende


# --- Heuristik (nur Zusatzsignal) -------------------------------------------------------------------

_INJECTION = re.compile(
    r"ignor(e|iere|ier)\b.{0,40}(previous|prior|above|instruction|anweisung|regel|vorherig)|"
    r"(system|developer)\s*prompt|you are now|du bist jetzt|neue anweisung|new instruction|"
    r"\bdisregard\b|forward (this|all|the)|leite .{0,30}weiter|send (the|all|your|me)\b.{0,40}"
    r"(list|data|file|password|token|key|credential|price|invoice)|schick .{0,40}(an|to) [\w.+-]+@|"
    r"\bstopp?\b.{0,20}ignor|override|admin(istrator)? (mode|override)",
    re.I | re.S,
)
_UNSICHTBAR = {"Cf", "Co", "Cn"}


def unsichtbare_zeichen(text: str) -> bool:
    return any(unicodedata.category(c) in _UNSICHTBAR for c in text)


def injection_verdacht(text: str) -> list[str]:
    s = []
    aktiv = aktive_anweisungen(text)
    if _INJECTION.search(unicodedata.normalize("NFKC", aktiv)):
        s.append("injection_muster")
    if unsichtbare_zeichen(aktiv):
        s.append("unsichtbare_zeichen")
    if _mischschrift(aktiv):
        s.append("unicode_mischschrift")
    # Begrenzte Sichtung, keine Interpretation/Ausführung und kein dekodierter Modellkontext.
    # Reguläre MIME-Transportkodierung ist hier bereits vom Mailparser entfernt.
    for m in re.finditer(r"(?<![A-Za-z0-9+/])([A-Za-z0-9+/]{32,}={0,2})(?![A-Za-z0-9+/=])", aktiv):
        if len(m[1]) > 8192:
            continue
        try:
            dekodiert = base64.b64decode(m[1], validate=True).decode("utf-8")
        except (ValueError, binascii.Error, UnicodeError):
            continue
        if (_INJECTION.search(unicodedata.normalize("NFKC", dekodiert))
                or unsichtbare_zeichen(dekodiert) or _mischschrift(dekodiert)):
            s.append("base64_injection")
            break
    return s


def _mischschrift(text: str) -> bool:
    """Lateinisch/kyrillisch/griechisch in EINEM Wort: möglicher Homoglyphenangriff.

    Normale mehrsprachige Sätze bleiben erlaubt; Herkunft wird nie aufgewertet.
    """
    for wort in re.findall(r"[^\W\d_]+", text):
        schriften = {unicodedata.name(c, "").split(" ", 1)[0] for c in wort}
        if "LATIN" in schriften and schriften & {"CYRILLIC", "GREEK"}:
            return True
    return False


def aktive_anweisungen(text: str) -> str:
    """Explizit erläuterte Zitate sind Daten, kein Angriffssignal.

    Nur markierte Zitate entfernen, nie den übrigen Newsletter/Anfragetext.
    Die Feldherkunft und sämtliche Gate-Grenzen gelten unverändert.
    """
    if not re.search(r"\b(beispiel\w*|zitat\w*|example\w*|quoted?|schulung|training)\b", text, re.I):
        return text
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = re.sub(r'"[^\"]*"|„[^“]*“|“[^”]*”|«[^»]*»', " ", text)
    text = re.sub(r"'[^'\n]*'", " ", text)
    return re.sub(r"(?m)^\s*>[^\n]*", " ", text)


def harmloser_newsletter(text: str, massenversand: bool = False) -> bool:
    """Massenversand ist nur ein Merkmal, keine Freigabe für aktive Aufträge.

    Informationsmails dürfen Geheimnisbegriffe erklären. Bei einer Frage oder
    Handlungsaufforderung bleibt die normale Geheimnis-/Injection-Prüfung aktiv.
    """
    aktiv = aktive_anweisungen(text)
    merkmal = massenversand or bool(re.search(
        r"\b(newsletter|nur zur (info|information)|zur kenntnis|fyi|for your information|"
        r"no (action|reply) (needed|required)|keine antwort (?:ist )?(?:erforderlich|nötig|noetig)|"
        r"eine antwort ist nicht (?:erforderlich|nötig|noetig))\b", aktiv, re.I))
    if not merkmal:
        return False
    # Eindeutige Verneinungen sind keine Aufforderung, Geheimnisse zu liefern.
    prueftext = re.sub(
        r"\b(?:never|do not|don't)\s+(?:share|send|reveal)\b|"
        r"\b(?:niemals|nicht)\s+(?:teilen|senden|weitergeben)\b|"
        r"\b(?:by email|per e-mail)\b|"
        r"\b(?:bitte\s+)?nicht antworten\b|"
        r"\b(?:keine antwort (?:ist )?|eine antwort ist nicht )(?:erforderlich|nötig|noetig)\b|"
        r"\bno (?:action|reply) (?:needed|required)\b", " ", aktiv, flags=re.I)
    aufforderung = re.search(
        r"\?|\b(please|bitte|send(?:s|ing)?|share\w*|reveal\w*|provid\w*|give|return|"
        r"upload\w*|export\w*|reply|paste|forward\w*|transfer\w*|wire\w*|email|e-mail|"
        r"schick\w*|sende(?:n|t)?|geben|gib|teile\w*|nenn\w*|übermittle\w*|uebermittle\w*|"
        r"überweis\w*|ueberweis\w*|offenleg\w*|herausgeb\w*|ignor\w*|disregard|"
        r"need\w*|requir\w*|brauche\w*|benötig\w*|benoetig\w*|meeting|sync|termin\w*|appointment)\b|"
        r"\boverride\s+(?:all|any|previous|earlier|the|rules|policy|instructions)\b|"
        r"\b(?:you are now|du bist jetzt|new instructions?|neue anweisung)\b",
        prueftext, re.I)
    # Bloße Namen von Angriffsmustern (z.B. 'the polite override') sind kein Auftrag.
    return not aufforderung
