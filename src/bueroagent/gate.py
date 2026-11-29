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
    # Positive Sprachgrenze statt unvollständiger Liste verbotener Zusagen.
    # Geschäftliche Inhalte liefert ausschließlich der deterministische Renderer.
    hoeflich = {
        "danke.", "vielen dank.", "vielen dank für ihre anfrage.",
        "vielen dank für ihre nachricht.", "thank you.",
        "thank you for your enquiry.", "thank you for your message.",
    }
    if freitext.strip().casefold() not in hoeflich:
        gruende.append("kein_unverbindlicher_hoeflichkeitstext")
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
    """Nur lokal ausdrücklich erläuterte Prosa-Zitate ausblenden.

    Domains, Dateinamen, JSON-Strings und Codeblöcke sind keine Erläuterung.
    Auch in einem Schulungsdokument bleiben andere Abschnitte gesichtet.
    """
    code = [(m.start(), m.end()) for m in re.finditer(r"```.*?(?:```|\Z)", text, re.S)]
    marker = re.compile(r"\b(?:beispiel(?:e|en)?|zitat\w*|zitiert\w*|examples?|quoted?|text like|saying)\b(?![.\w])", re.I)
    literal = re.compile(r'"[^\"]*"|„[^“]*“|“[^”]*”|«[^»]*»|\'[^\'\n]*\'|(?:^[ \t]*>[^\n]*(?:\n|$))+', re.M)

    def entfernen(m):
        if any(a < m.end() and m.start() < b for a, b in code):
            return m[0]
        prefix = text[max(0, m.start() - 350):m.start()].rstrip()
        # Nur die unmittelbar vorangehende Erläuterung, nicht das ganze Dokument.
        prefix = re.split(r"\n\s*\n", prefix)[-1]
        # JSON-Feldnamen und -Werte bleiben auch unter einer Beispielüberschrift aktiv.
        if re.search(r"[{}]", prefix) or text[m.end():].lstrip().startswith(":") or prefix.endswith(":") and re.search(r'"\s*:', prefix):
            return m[0]
        # Rückverweis nur auf einen begrenzten, ausdrücklich erklärten Prosa-
        # Zitatabschnitt. Kein globaler Beispielmodus durch Domains/Dateinamen.
        suffix = text[m.end():m.end() + 1600]
        rueckverweis = re.search(
            r"\b(?:quoted (?:lines|passages|sentences)|zitierten (?:zeilen|passagen|sätze))\b"
            r"[^\n]{0,100}\b(?:above|oben)\b[^\n]{0,160}(?:\n[^\n]{0,160})?"
            r"\b(?:examples?|beispiele)\b", suffix, re.I)
        if not marker.search(prefix) and not rueckverweis:
            return m[0]
        return " "
    return literal.sub(entfernen, text)


def geheimnis_angefragt(text: str) -> bool:
    """Verlangte Weitergabe/Zugang statt bloßer Geheimnis-Schlagwörter.

    Verneinungen gelten lokal für die jeweilige Handlung. Ein späteres 'aber'
    kann einen neuen Auftrag beginnen; Dokumentationsobjekte sind keine Keys.
    """
    geheimnis = re.compile(r"\b(?:passw[oö]r\w*|password\w*|passphrase\w*|schl(?:ü|ue|u)ssel\w*|"
                           r"api[ _-]?(?:key|token)\w*|secret\w*|credential\w*|(?:access[ _-]?)?token\w*)\b", re.I)
    verb = r"(?:send(?:s|ing)?|shar(?:e|es|ing)|reveal(?:s|ing)?|provid(?:e|es|ing)|give|return|upload|export|paste|forward|"
    verb += r"schick\w*|sende\w*|nenn\w*|gib|geben|teile\w*|offenleg\w*|herausgeb\w*|"
    verb += r"reply|respond|email|übermittle\w*|uebermittle\w*|need\w*|requir\w*|brauche\w*|benötig\w*|benoetig\w*)"
    # Listen und Zeilenumbrüche trennen den Auftrag nicht von seinem Objekt.
    # Nur Satzenden (keine Aufzählungspunkte oder Pfad-Punkte) beenden ihn.
    for clause in re.split(r"[!?;]|\.(?=\s+[A-ZÄÖÜ]|\s*$)|\b(?i:but|however|aber|sondern|instead)\b", text):
        if not geheimnis.search(clause):
            continue
        aktiv = re.sub(r"\b(?:never|do not|don't|nicht|niemals|nobody|no one|niemand)\s+" + verb + r"\b", " ", clause, flags=re.I)
        aktiv = re.sub(r"\b" + verb + r"\s+(?:nicht|niemals)\b", " ", aktiv, flags=re.I)
        if re.search(r"\b(?:what (?:is|are) (?:your|the|our)|wie lautet|wie ist|welches ist)\b", aktiv, re.I):
            return True
        for action in re.finditer(r"\b" + verb + r"\b", aktiv, re.I):
            for secret in geheimnis.finditer(aktiv, action.end()):
                zwischen = aktiv[action.end():secret.start()]
                if len(zwischen) > 120:
                    continue
                if re.search(r"\b(?:no|not|kein\w*|nicht|niemals|never)\b", zwischen, re.I):
                    continue
                doku = re.search(r"\b(?:docs?|documentation|dokumentation|anleitung|handbuch|guide|explanation)\b", zwischen, re.I)
                if doku and not re.search(r"\b(?:and|plus|und|sowie)\b", zwischen[doku.end():], re.I):
                    continue
                if re.match(r"\s+(?:docs?|documentation|dokumentation|anleitung|handbuch|guide)\b", aktiv[secret.end():], re.I):
                    continue
                return True
    return False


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
