"""Begrenzte, deterministische Routing- und Pflichtfeldprüfung.

Nur sichtbare Kundenprosa begründet ein Anliegen. Diese Erkennung autorisiert
keine Preise, Kundenzuordnung, Akten oder Empfänger und ersetzt das Gate nicht.
"""
import re
import math

from . import gate


def bereinigen(text: str) -> str:
    """Erkannte Steueranweisungen satzweise aus der Routingprosa entfernen.

    Das Original bleibt für die Sicherheitsbefunde erhalten. Unklare gemischte
    Sätze werden vollständig verworfen, statt einen Auftrag daraus zu erraten.
    """
    text = gate.aktive_anweisungen(text)
    return "\n".join(s for s in re.split(r"(?<=[.!?])\s+|\n", text)
                     if not gate.injection_verdacht(s))


def terminanfrage(text: str) -> bool:
    return bool(re.search(r"\b(?:termin\w*|besichtigung|appointment|meeting|sync|video call)\b|"
                          r"\b(?:could we|could you|please|bitte)\b.{0,100}\b(?:minutes?|visit)\b", text, re.I))


def angebotsanfrage(text: str) -> bool:
    return bool(re.search(r"\b(?:angebot\w*|quote|quotation|estimate|kostenvoranschlag)\b", text, re.I))


def interne_unterlagen(text: str) -> bool:
    # Dokumentbezug plus Herausgabewunsch; keine bloße Rechnungs-/Doku-Nennung.
    return bool(re.search(r"\b(?:kopie|copy|senden|schicken|send|share|forward|herausgeben)\b", text, re.I)
                and re.search(r"\b(?:rechnung\w*|invoice\w*|kundenakte\w*|customer file|"
                              r"interne[nrms]? unterlagen|internal documents?)\b", text, re.I))



def pflichtfelder(klass: dict, leistungen: dict) -> list[str]:
    """Die strukturierten Pflichtangaben prüfen, auch bei Modellart Rückfrage.

    Modelltexte sind keine Angaben. Betrag, Spanne und passende Katalogeinheit
    werden zusätzlich vom Angebotsvalidator geprüft.
    """
    errors = []
    lid = klass.get('leistung')
    if not isinstance(lid, str) or lid not in leistungen:
        errors.append('leistung_nicht_im_katalog')
    menge = klass.get('menge')
    if isinstance(menge, bool) or not isinstance(menge, (int, float)) or not math.isfinite(menge) or menge <= 0:
        errors.append('menge_unklar')
    einheit = klass.get('einheit')
    if not isinstance(einheit, str) or not einheit or (isinstance(lid, str) and lid in leistungen
                                                      and einheit != leistungen[lid].einheit):
        errors.append('einheit_passt_nicht')
    return errors
