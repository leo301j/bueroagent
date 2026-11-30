"""Enger Codebeleg für vollständige Leistungslisten, ohne Teilangebote.

Die gesamte sichtbare Liste muss zur Grammatik passen. Freie Zusatzwünsche,
fehlende Mengen und unbekannte Tätigkeiten brauchen eine Rückfrage.
"""
import math
import re
import unicodedata

_OBJEKTE = {
    'waende_streichen': r'(?:wände|waende|wand|walls?)',
    'decke_streichen': r'(?:decken?|ceilings?)',
    'fassade_streichen': r'(?:fassaden?|facades?)',
    'tapezieren': r'(?:wände|waende|wand|walls?)',
    'lackieren_tuer': r'(?:türen?|tueren?|doors?)',
}
_TAT = {'waende_streichen': r'(?:streichen|paint(?:ing)?)',
        'decke_streichen': r'(?:streichen|paint(?:ing)?)',
        'fassade_streichen': r'(?:streichen|paint(?:ing)?)',
        'tapezieren': r'(?:tapezieren|wallpaper(?:ing)?)',
        'lackieren_tuer': r'(?:lackieren|paint(?:ing)?)'}
_EINHEIT = {'m2': r'(?:m2|qm|quadratmeter|square met(?:er|re)s)',
            'stueck': r'(?:stück|stueck|pieces?)'}
_MENGE = r'(?P<menge>\d+(?:[.,]\d+)?)'
_TRENNER = re.compile(r'\s+(?:und|and)\s+|;\s*|\n+|,\s+(?!\d)', re.I)


def _liste(text):
    text = unicodedata.normalize('NFKC', text).casefold().strip()
    # Nur vollständige, feste Gruß-/Betreffzeilen; kein Entfernen freier Satzreste.
    text = re.sub(r'(?m)^\s*(?:angebot|anfrage|quote|enquiry|guten tag|hallo|hello|hi|vielen dank|thank you)[!.,:]?\s*$', '', text).strip()
    text = re.sub(r'^(?:bitte\s+|please\s+)?(?:(?:ein\s+)?(?:angebot|quote|quotation|estimate)\s*(?:für|fuer|for)?\s*:?\s*)?', '', text)
    return text.strip().rstrip('.!?').strip()


# Zweiter Leistungs-/Mengenhinweis nach „und/and/;“: Ziffer, Katalog-Objekt/-Tätigkeit oder
# typisches Gewerk-/Raumwort. Bewusst breit: lieber Rückfrage als Teilangebot.
_LEISTUNGSHINWEIS = re.compile(
    r'\d|\b(?:wände|waende|wand|walls?|decken?|ceilings?|fassaden?|facades?|türen?|tueren?|doors?|'
    r'streich\w*|paint\w*|tapez\w*|wallpaper\w*|lackier\w*|lacquer\w*|varnish\w*|raufaser\w*|'
    r'böden|boden|boeden|floors?|fenster\w*|windows?|treppe\w*|stairs?|zarge\w*|frames?|'
    r'schleif\w*|sand\w*|spachtel\w*|verputz\w*|putz\w*|plaster\w*|fliese\w*|tiles?|'
    r'zimmer\w*|räume?|raeume?|raum|rooms?|küche\w*|kueche\w*|kitchen\w*|bad\w*|bathroom\w*|'
    r'flur\w*|hallway\w*|keller\w*|basement\w*|garage\w*|balkon\w*|balcon\w*|'
    r'außen\w*|aussen\w*|outside|exterior|innen\w*|inside|interior|'
    r'auch|ebenfalls|zusätzlich|zusaetzlich|außerdem|ausserdem|also|too|as\s+well|additionally|'
    r'm2|qm|quadratmeter|square|stück|stueck|pieces?)\b', re.I)
# Reiner Begleitsatz nach „und/and“ (Kontakt-/Dankesformel) ohne jeden Leistungshinweis.
_BEGLEITSATZ = re.compile(
    r'(?:bitte|please|kindly|danke\w*|vielen\s+dank|thank\w*|many\s+thanks|'
    r'let\s+me\s+know|get\s+back\s+to\s+(?:me|us)|melden\s+sie\s+sich|geben\s+sie\s+(?:mir\s+)?bescheid|'
    r'rufen\s+sie\s+(?:mich|uns)|call\s+(?:me|us)|contact\s+(?:me|us)|'
    r'(?:ich|wir)\s+freu\w*|(?:i|we)\s+look\s+forward|beste\s+grüße|beste\s+gruesse|best\s+regards)\b', re.I)


def _zweiter_wunsch(rest):
    """Rest nach einem „und/and/;“ hinter einer Menge, bis Satzende.

    Mehrfach-Verdacht bei echtem zweiten Leistungs-/Mengenhinweis. Ein bloßer Begleitsatz
    („und bitte bald melden“, „and let me know“) ist kein zweiter Wunsch. Unbekannter Rest
    ohne Begleitsatz-Anfang bleibt konservativ Verdacht (Rückfrage statt Teilangebot).
    """
    rest = re.split(r'(?<!\d)[.!?](?!\d)|\n', rest)[0].strip()
    if not rest or _LEISTUNGSHINWEIS.search(rest):
        return bool(rest)
    return not _BEGLEITSATZ.match(rest)


def mehrere_angedeutet(text):
    text = _liste(text)
    menge = r'\d\s*(?:m2|qm|stück|stueck|pieces?)\b'
    # Explizite Aufzählung nach einer Menge, auch wenn der zweite Wunsch unlesbar ist —
    # außer der Rest ist ein reiner Begleitsatz ohne Leistungs-/Mengenhinweis.
    # Ein Komma/Zeilenumbruch allein kann dagegen einen normalen Begleitsatz einleiten.
    for trenner in re.finditer(r'\s+(?:und|and)\s+|;', text):
        davor = re.split(r'(?<!\d)[.!?](?!\d)|\n', text[:trenner.start()])[-1]
        if re.search(menge, davor) and _zweiter_wunsch(text[trenner.end():]):
            return True
    teile = _TRENNER.split(text)
    return sum(bool(re.search(menge, teil)) for teil in teile) > 1


def aus_mail(text):
    teile = _TRENNER.split(_liste(text))
    if not 2 <= len(teile) <= 10:
        raise ValueError('positionen_unklar')
    out = []
    vorher_streichen = False
    for teil in teile:
        # Satzende direkt hinter der Einheit („… Decke 15 m². Und …“) ist kein Zusatztext.
        teil = re.sub(r'(\b(?:m2|qm|quadratmeter|square met(?:er|re)s|stück|stueck|pieces?))[.!]$', r'\1', teil.strip())
        gefunden = []
        for lid, objekt in _OBJEKTE.items():
            einheit = 'stueck' if lid == 'lackieren_tuer' else 'm2'
            tat = _TAT[lid]
            menge = _MENGE + r'\s*' + _EINHEIT[einheit]
            # Tätigkeit darf vor/nach dem Objekt stehen; Menge davor oder danach.
            leistung = rf'(?:{objekt}\s+{tat}|{tat}\s+{objekt})'
            muster = [rf'{leistung}\s+{menge}', rf'{menge}\s+{leistung}', rf'{objekt}\s+{menge}\s+{tat}']
            if vorher_streichen and lid in {'waende_streichen', 'decke_streichen', 'fassade_streichen'}:
                muster += [rf'{objekt}\s+{menge}', rf'{menge}\s+{objekt}']
            for pattern in muster:
                m = re.fullmatch(pattern, teil.strip())
                if m:
                    n = float(m['menge'].replace(',', '.'))
                    if not math.isfinite(n):
                        raise ValueError('menge_unklar')
                    gefunden.append({'leistung': lid, 'menge': n, 'einheit': einheit})
                    break
        if len(gefunden) != 1:
            raise ValueError('position_nicht_vollstaendig_belegt')
        pos = gefunden[0]
        vorher_streichen = pos['leistung'] in {'waende_streichen', 'decke_streichen', 'fassade_streichen'}
        out.append(pos)
    if len({p['leistung'] for p in out}) != len(out):
        raise ValueError('position_doppelt')
    return out
