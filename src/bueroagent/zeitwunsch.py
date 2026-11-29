"""Explizite Ortszeiten prüfen, inklusive Sommerzeitlücken und Doppeldeutigkeit."""
import re
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


# Kennzeichnung eines bestehenden (alten) Termins. Ein Datum gilt nur dann als alt, wenn sein
# gesamter Satzteil davor (Trenner: . ! ? ; , Zeilenumbruch) AUSSCHLIESSLICH aus Füllwörtern,
# genau einem Marker und weiteren Füllwörtern besteht, d. h. der Marker steht unmittelbar vor
# dem Datum ("unser bisheriger Besichtigungstermin ist der <Datum>", "Alter Termin: <Datum>",
# "Statt <Datum>"). "statt dessen" ist kein Marker. Jede andere Form (nachgestellter Marker,
# "vom <alt> auf <neu>", Marker mit fremden Wörtern dazwischen) bleibt unmarkiert und damit
# mehrdeutig, also Rückfrage. Das ist die Vorsichtsregel "Mehrdeutiges → Rückfrage".
# Die Zeile "Alter Termin: ..." bei "stattdessen" entfernt aufloesen() unabhängig davon vorab.
_FUELL = (r'(?:termin\w*|besichtigung\w*|appointment|booking|slot|date|ist|war|is|was|am|vom|on|at|'
          r'der|die|das|dem|den|the|unser\w*|ihr\w*|mein\w*|our|your|my)')
_ALT_MARKER = (r'(?:bisher\w*|alt(?:e|en|er|es)?|derzeitig\w*|bestehend\w*|urspr(?:ü|ue)nglich\w*|statt(?!\s+dessen\b)|'
               r'existing|original\w*|previous\w*|old|current(?:ly)?)')
_ALT_DAVOR = re.compile(
    rf'\s*(?:{_FUELL}[\s:-]+)*{_ALT_MARKER}(?:[\s:-]+{_FUELL})*[\s:-]*', re.I)


def _neue_kandidaten(text, pattern):
    """Zeitangaben der Mail ohne die als bisheriger Termin gekennzeichneten.

    Mehrere unmarkierte Angaben bleiben mehrdeutig. Enthält die Mail zitierten Verlauf
    (Zeilen mit '>'), wird nicht gefiltert: dort ist nicht erkennbar, welcher Termin gilt.
    """
    treffer = list(re.finditer(pattern, text, re.I))
    if re.search(r'(?m)^\s*>', text):
        return [m.groups() for m in treffer]
    neu, ende = [], 0
    for m in treffer:
        teile = re.split(r'[.!?;,\n]', text[ende:m.start()])
        # Direkt hinter der vorigen Angabe (ohne Trenner) ist die Zuordnung eines Markers unklar.
        alt = (ende == 0 or len(teile) > 1) and _ALT_DAVOR.fullmatch(teile[-1]) is not None
        ende = m.end()
        if not alt:
            neu.append(m.groups())
    return neu


def aufloesen(text, standardzone=None, jahr=None):
    if re.search(r'\b(?:stattdessen|instead)\b', text, re.I):
        text = re.sub(r'(?im)^\s*(?:alter termin|old appointment):[^\n]*(?:\n|$)', '', text)
    pattern = (r'(\d{4}-\d{2}-\d{2}|\d{1,2}\.\d{1,2}\.(?:\d{4})?)'
               r'(?:T|\s*,?\s*(?:(?:um|at)\s+)?)'
               r'(\d{1,2}:\d{2}(?::\d{2})?|\d{1,2}(?=\s*Uhr))\s*(?:Uhr\s*)?\(?'
               r'(UTC[+-]\d{2}:\d{2}|[+-]\d{2}:\d{2}|Z|UTC|GMT|CET|CEST|[A-Za-z_]+/[A-Za-z_]+)?'
               r'(?![\w/+\-:])')
    found = _neue_kandidaten(text, pattern)
    if len(found)!=1:
        raise ValueError('Zeitangabe nicht eindeutig')
    day, clock, name = found[0]
    fixed = {'UTC':0,'GMT':0,'CET':1,'CEST':2}
    try:
        if name:
            offset = re.fullmatch(r'(?:UTC)?([+-])(\d{2}):(\d{2})', name, re.I)
            if offset:
                sign, h, m = offset.groups()
                if int(h) > 23 or int(m) > 59:
                    raise ValueError('Zeitzone ungültig')
                delta = timedelta(hours=int(h), minutes=int(m))
                zone = timezone(delta if sign == '+' else -delta)
            else:
                fixed['Z'] = 0
                zone = timezone(timedelta(hours=fixed[name.upper()])) if name.upper() in fixed else ZoneInfo(name)
        elif standardzone is not None:
            zone = standardzone
        else:
            raise ValueError('Zeitzone fehlt')
        if '.' in day:
            teile = day.split('.')
            day = f'{int(teile[2]) if teile[2] else jahr:04d}-{int(teile[1]):02d}-{int(teile[0]):02d}'
        if ':' not in clock:
            clock += ':00'
        naive = datetime.fromisoformat(day+'T'+(clock.zfill(5) if len(clock)<5 else clock))
        candidates = {naive.replace(tzinfo=zone,fold=f).astimezone(timezone.utc)
                      for f in (0,1) if naive.replace(tzinfo=zone,fold=f).astimezone(timezone.utc)
                      .astimezone(zone).replace(tzinfo=None)==naive}
    except (ValueError, TypeError, OverflowError, ZoneInfoNotFoundError) as e:
        raise ValueError('Zeitangabe ungültig') from e
    if len(candidates)!=1:
        raise ValueError('Ortszeit mehrdeutig oder nicht existent')
    return candidates.pop()
