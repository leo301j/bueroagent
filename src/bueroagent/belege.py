"""Preisangaben gegen sichtbare Originalprosa prüfen, niemals Modellbehauptungen.

Bewusst begrenzte Sprachabdeckung: Unbelegtes/Mehrdeutiges braucht Rückfrage.
Keine Ableitung aus Dateinamen, Dokumenttabellen, Zitaten oder Steueranweisungen.
"""
import re
import unicodedata
from .anliegen import bereinigen


def preisangaben_belegt(text, lid, menge, einheit):
    text = unicodedata.normalize('NFKC', bereinigen(text)).casefold()
    text = re.sub(r'"[^"\n]*"|„[^“\n]*“', '', text)
    text = '\n'.join(z for z in text.splitlines() if not re.match(r'\s*(?:>|[{}\[\]#]|```)', z))
    # Negationen und offene Mengen dürfen durch eine zufällig passende Zahl
    # (z.B. eine verworfene Schätzung) nicht zu einem Angebot werden.
    if re.search(r'\b(?:keine?|nicht|unbekannt|unklar|unknown|not|no)\b.{0,45}(?:\d|fläche|flaeche|menge|area)', text):
        return False
    services = set()
    for key, pattern in {
        'tapezieren': r'\b(?:tapezier\w*|raufaser|wallpaper\w*)\b',
        'lackieren_tuer': r'\b(?:tür\w*|tuer\w*|doors?)\b',
        'decke_streichen': r'\b(?:deck\w*|ceilings?)\b',
        'fassade_streichen': r'\b(?:fassad\w*|facades?)\b',
        'waende_streichen': r'\b(?:wänd\w*|waend\w*|wand\w*|walls?)\b',
    }.items():
        if re.search(pattern,text):services.add(key)
    # Tapezieren benennt selbst die Tätigkeit; 'Wände tapezieren' ist keine
    # zusätzliche Streichleistung.
    if 'tapezieren' in services:
        services.discard('waende_streichen')
    if services != {lid}:
        return False
    units = r'(?:m2|qm|quadratmeter\w*|square met(?:er|re)s?)' if einheit=='m2' else r'(?:stück|stueck|türen|tueren|doors?)'
    values = [float(m.replace(',','.')) for m in re.findall(r'(?<![\w.,])([0-9]+(?:[.,][0-9]+)?)\s*'+units+r'\b',text)]
    if not values or set(values) != {float(menge)}:
        return False
    # Ein Objektwort allein belegt keine Tätigkeit. Menge, Tätigkeit und Objekt
    # müssen in derselben Aussage stehen; fremde oder bedingte Leistungen
    # (z.B. Schimmel entfernen, später eventuell streichen) sind kein Beleg.
    objekt = {
        'tapezieren': r'(?:tapezier\w*|wallpaper\w*)',
        'lackieren_tuer': r'(?:tür\w*|tuer\w*|doors?)',
        'decke_streichen': r'(?:deck\w*|ceilings?)',
        'fassade_streichen': r'(?:fassad\w*|facades?)',
        'waende_streichen': r'(?:wänd\w*|waend\w*|wand\w*|walls?)',
    }[lid]
    taetigkeit = (r'\b(?:tapezier\w*|wallpaper\w*)\b' if lid == 'tapezieren' else
                  r'\b(?:lackier\w*|paint\w*)\b' if lid == 'lackieren_tuer' else
                  r'\b(?:streich\w*|gestrichen|anstrich\w*|paint\w*)\b')
    text = re.sub(r'\b(?:ca|bzw)\.', '', text)
    aussagen = re.split(r'(?<!\d)[.!?;](?!\d)', text)
    for aussage in aussagen:
        if (re.search(r'\b' + objekt + r'\b', aussage)
                and re.search(taetigkeit, aussage)
                and re.search(r'(?<![\w.,])[0-9]+(?:[.,][0-9]+)?\s*' + units + r'\b', aussage)
                and not re.search(r'\b(?:nicht|keine?|not|no|eventuell|vielleicht|später|later|maybe|'
                                  r'schimmel\w*|mould\w*|mold\w*|entfern\w*|reinig\w*|clean\w*|remov\w*)\b', aussage)):
            return True
    return False
