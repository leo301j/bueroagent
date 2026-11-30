"""Explizite Ortszeiten prüfen, inklusive Sommerzeitlücken und Doppeldeutigkeit."""
import re
from bisect import bisect_right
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


# Hauptmuster. Linear (S3, 29.11.): zwischen Datum und Uhrzeit steht genau EIN `\s*` vor dem
# optionalen Komma, danach `\s*` nur NACH dem Komma. Das frühere `\s*,?\s*` hatte zwei benachbarte
# `\s*` und brauchte bei langen Leerzeichenfolgen quadratische Zeit (10.000 Leerzeichen 3,5 s).
# Gruppen: 1 Datum, 2 Trenner (T oder Leerraum/Komma/"um"), 3 Uhrzeit, 4 Zone.
# Uhrzeitformen: 11:00 · 11:00:00 · 11 Uhr 30 · 11.30 Uhr · 11 Uhr. Eine bloße Zone "-12:00"
# direkt vor "Uhr" ist keine Zone, sondern das Ende einer Spanne ("11:00-12:00 Uhr").
_TREFFER = re.compile(
    r'(\d{4}-\d{2}-\d{2}|\d{1,2}\.\d{1,2}\.(?:\d{4})?)'
    r'(T|\s*(?:,\s*)?(?:(?:um|at)\s+)?)'
    r'(\d{1,2}:\d{2}(?::\d{2})?|\d{1,2}[ \t]*Uhr[ \t]*\d{2}(?!\d)|\d{1,2}\.\d{2}(?=\s*Uhr)|\d{1,2}(?=\s*Uhr))'
    r'\s*(?:Uhr\s*)?\(?'
    r'(UTC[+-]\d{2}:\d{2}|[+-]\d{2}:\d{2}(?!\s*Uhr)|Z|UTC|GMT|CET|CEST|[A-Za-z_]+/[A-Za-z_]+)?'
    r'(?![\w/+\-:])', re.I)

# S1: Ablehnung/Absage. Steht sie in einer Mail mit genau EINER erkannten Angabe und ohne als
# alt gekennzeichneten Termin, ist diese Angabe sehr wahrscheinlich der abgelehnte Termin.
# STARK: eindeutige Wörter, gelten im ganzen Text (Betreff, zitierter Verlauf, andere Sätze).
# SATZ: schwächere Wendungen ("kann leider nicht"), nur im Satz der Angabe; die Angabe selbst ist
# durch DATUMZEIT ersetzt. Grund: "Früher geht bei mir leider nicht." in einem Folgesatz lehnt den
# genannten Termin nicht ab (Demo-Mail m06).
_ABLEHNUNG_STARK = re.compile(
    r'\b(?:(?:passt|passen|geht|gehen|klappt|funktioniert)\s+(?:(?:mir|uns|leider|dann|so|da|doch|auch)\s+)*nicht'
    r'|nicht\s+(?:mehr\s+)?(?:möglich|moeglich|machbar|verfügbar|verfuegbar)'
    r'|absag\w*|abgesagt|abzusagen|storn\w*|annullier\w*|cancel\w*|decline\w*|verschieb\w*|verleg\w*'
    r'|umbuch\w*|umplan\w*|reschedul\w*|postpon\w*|keine\s+zeit'
    r'|(?:does|do|did|will|would|is|are)(?:n\'t|\s+not)\s+(?:work|fit|suit\w*|possible)'
    r'|not\s+(?:possible|able|available))\b', re.I)
_ABLEHNUNG_SATZ = re.compile(
    r'\b(?:(?:kann|können|koennen|muss|müssen|muessen|will|wollen)\s+(?:\w+\s+){0,4}?(?:nicht|absagen|stornieren)'
    r'|leider\s+(?:\w+\s+){0,3}?nicht|nicht\s+(?:mehr|möglich|moeglich|machbar)|verhindert'
    r'|nicht\s+(?:\w+\s+){0,2}?DATUMZEIT|DATUMZEIT\W+(?:\w+\W+){0,5}?nicht'
    r'|bin\s+(?:\w+\s+){0,2}?nicht|can\'t|cannot|can\s+not|unable|won\'t'
    r'|not\s+(?:\w+\s+){0,2}?DATUMZEIT)\b', re.I)
# Astra 2 (30.11.): Bleibt nach dem Herausfiltern alter Termine genau EIN neuer Termin übrig, kann
# dieser selbst abgelehnt sein ("Neuer Termin: <Datum> passt nicht."). Geprüft wird nur der Satzteil
# des Kandidaten: davor bis zum letzten Komma/Satzanfang/vorigen Termin, danach bis zum Satzende oder
# nächsten Termin. Verschiebe-Wörter (verschieben, umbuchen …) begleiten eine echte Verschiebung und
# zählen hier NICHT als Ablehnung; eine Ablehnung des ALTEN Termins in einem anderen Satzteil auch nicht.
# Nach dem Kandidaten zählt ein einzelner Zeilenumbruch nicht als Satzende (hart umbrochene Mails:
# "… 11:00 Uhr passt\nnicht."), und ein direkt folgender Satz mit Rückbezug ("Das passt nicht.") zählt mit.
_SATZENDE_HART = re.compile(r'[.!?;](?=\s|$)|\n[^\S\n]*\n')
_RUECKBEZUG = re.compile(r'\s*(?:das|der|dieser|diese|dies|that|this|it)\b', re.I)
_ABL_KERN = (r'(?:(?:passt|passen|geht|gehen|klappt|funktioniert)\s+(?:(?:mir|uns|leider|dann|so|da|doch|auch|bei|aber)\s+)*nicht'
             r'|nicht\s+(?:mehr\s+)?(?:möglich|moeglich|machbar|verfügbar|verfuegbar)|keine\s+zeit'
             r'|(?:does|do|did|will|would|is|are)(?:n\'t|\s+not)\s+(?:work|fit|suit\w*|possible)'
             r'|not\s+(?:possible|able|available))')
_ABLEHNUNG_NEU = re.compile(r'\b' + _ABL_KERN + r'\b', re.I)
_ABSAGE_DANACH = re.compile(r'\b(?:absag\w*|abgesagt|abzusagen|storn\w*|annullier\w*|cancel\w*|decline\w*)\b', re.I)
# Ablehnung in einem eigenen Satz, der sich ausdrücklich auf den neuen/vorgeschlagenen Termin bezieht.
_NEU_ABGELEHNT = re.compile(
    r'\b(?:neu\w*|vorgeschlagen\w*|new|proposed)\s+(?:termin\w*|appointment|date|slot|zeit\w*|time)\b'
    r'(?:\W+\w+){0,6}?\W+(?:' + _ABL_KERN + r'|absag\w*|abgesagt|storn\w*|cancel\w*|decline\w*)\b', re.I)
# Reste einer Zone hinter der erkannten Angabe: "11:00 UTC +01:00", "11:00 GMT +1" → mehrdeutig.
_ZONENREST = re.compile(r'[ \t]*[+-][ \t]*\d')

_SATZENDE = re.compile(r'[.!?;](?=\s|$)|\n')

# S1/S2: Datums- und Zeitangaben, die das Hauptmuster NICHT als Treffer erfasst. Bleibt eine davon
# außerhalb aller Treffer, gibt es mehr datumsähnliche Angaben als erkannte Treffer → mehrdeutig.
_MONAT = (r'(?:januar|jänner|februar|märz|maerz|april|mai|juni|juli|august|september|oktober|november|'
          r'dezember|jan|feb|mär|mar|apr|may|jun|jul|aug|sept?|okt|oct|nov|dez|dec)')
_ZEITTOKEN = re.compile(
    r'\d{4}-\d{2}-\d{2}'
    r'|(?<![\d.])\d{1,2}\.\s?\d{1,2}\.(?:\d{2,4})?(?!\d)'
    rf'|(?<![\d.])\d{{1,2}}(?:st|nd|rd|th)?\.?[ \t]*(?:of[ \t]+)?{_MONAT}\b'
    rf'|\b{_MONAT}\.?[ \t]+\d{{1,2}}(?:st|nd|rd|th)?\b'
    r'|(?<![\d./])\d{1,2}/\d{1,2}/\d{2,4}'
    r'|(?<![\d.:+\-])\d{1,2}(?:[:.]\d{2})?[ \t]*[ap]\.?m\b\.?'
    r'|(?<![\d.:+\-])\d{1,2}(?:[.:]\d{2})?[ \t]*Uhr\b'
    r'|(?<![\w+\-:.])\d{1,2}:\d{2}(?::\d{2})?(?![\d:])', re.I)


def hat_zeitangabe(text):
    """True, wenn der Text eine Datums-/Zeitangabe enthält (auch in nicht lesbaren Formaten)."""
    return _ZEITTOKEN.search(text) is not None


def _neue_kandidaten(text, treffer):
    """Zeitangaben der Mail ohne die als bisheriger Termin gekennzeichneten (Match-Objekte).

    Mehrere unmarkierte Angaben bleiben mehrdeutig. Enthält die Mail zitierten Verlauf
    (Zeilen mit '>'), wird nicht gefiltert: dort ist nicht erkennbar, welcher Termin gilt.
    """
    if re.search(r'(?m)^[^\S\n]*>', text):  # nicht `\s*`: das lief über Zeilenumbrüche, quadratisch
        return list(treffer)
    neu, ende = [], 0
    for m in treffer:
        teile = re.split(r'[.!?;,\n]', text[ende:m.start()])
        # Direkt hinter der vorigen Angabe (ohne Trenner) ist die Zuordnung eines Markers unklar.
        alt = (ende == 0 or len(teile) > 1) and _ALT_DAVOR.fullmatch(teile[-1]) is not None
        ende = m.end()
        if not alt:
            neu.append(m)
    return neu


def _pruefe_neuer_termin_nicht_abgelehnt(text, treffer, m):
    """Mehrere Angaben, `m` ist der einzige nicht als alt markierte Termin; ValueError = abgelehnt."""
    vor = list(_SATZENDE.finditer(text, 0, m.start()))
    nach = _SATZENDE_HART.search(text, m.end())
    a, b = (vor[-1].end() if vor else 0), (nach.start() if nach else len(text))
    naechster = len(text)
    for t in treffer:
        if t.end() <= m.start():
            a = max(a, t.end())
        elif t.start() >= m.end():
            naechster = min(naechster, t.start())
    a = max(a, text.rfind(',', a, m.start()) + 1)
    davor, danach = text[a:m.start()], text[m.end():min(b, naechster)]
    teil = davor + ' DATUMZEIT ' + danach
    if _ABLEHNUNG_NEU.search(teil) or _ABLEHNUNG_SATZ.search(teil) or _ABSAGE_DANACH.search(danach):
        raise ValueError('Zeitangabe nicht eindeutig (neuer Termin abgelehnt)')
    if nach and b < naechster:
        # Folgesatz direkt hinter dem Satz des Kandidaten, nur bei Rückbezug auf ihn.
        folge_ende = _SATZENDE_HART.search(text, nach.end())
        folge = text[nach.end():min(folge_ende.start() if folge_ende else len(text), naechster)]
        if _RUECKBEZUG.match(folge) and (_ABLEHNUNG_NEU.search(folge) or _ABSAGE_DANACH.search(folge)):
            raise ValueError('Zeitangabe nicht eindeutig (neuer Termin abgelehnt)')
    ende = 0
    for grenze in [*_SATZENDE.finditer(text), None]:
        satz = text[ende:grenze.start() if grenze else len(text)]
        ende = grenze.end() if grenze else len(text)
        if _NEU_ABGELEHNT.search(satz):
            raise ValueError('Zeitangabe nicht eindeutig (neuer Termin abgelehnt)')


def _pruefe_eindeutig(text, treffer, m):
    """Zusatzprüfungen für die EINE erkannte Angabe `m`; ValueError = mehrdeutig (→ Rückfrage)."""
    if len(treffer) == 1:
        vor = list(_SATZENDE.finditer(text, 0, m.start()))
        nach = _SATZENDE.search(text, m.end())
        a, b = (vor[-1].end() if vor else 0), (nach.start() if nach else len(text))
        satz = text[a:m.start()] + ' DATUMZEIT ' + text[m.end():b]
        if _ABLEHNUNG_STARK.search(text) or _ABLEHNUNG_SATZ.search(satz):
            raise ValueError('Zeitangabe nicht eindeutig (Ablehnung ohne markierten alten Termin)')
    else:
        _pruefe_neuer_termin_nicht_abgelehnt(text, treffer, m)
    if _ZONENREST.match(text, m.end()):
        raise ValueError('Zeitangabe nicht eindeutig (Zonenrest hinter der Angabe)')
    if (m.group(2).upper() != 'T' and m.group(4) and m.group(4)[0] == '-'
            and re.fullmatch(r'-\d{2}:\d{2}', m.group(4)) and text[m.start(4) - 1].isdigit()):
        raise ValueError('Zeitangabe nicht eindeutig (Spanne statt Zone)')
    starts = [t.start() for t in treffer]
    for tok in _ZEITTOKEN.finditer(text):
        i = bisect_right(starts, tok.start()) - 1
        if i < 0 or treffer[i].end() < tok.end():
            raise ValueError('Zeitangabe nicht eindeutig (weitere Datums-/Zeitangabe)')


def aufloesen(text, standardzone=None, jahr=None):
    if re.search(r'\b(?:stattdessen|instead)\b', text, re.I):
        text = re.sub(r'(?im)^[^\S\n]*(?:alter termin|old appointment):[^\n]*(?:\n|$)', '', text)
    treffer = list(_TREFFER.finditer(text))
    found = _neue_kandidaten(text, treffer)
    if len(found)!=1:
        raise ValueError('Zeitangabe nicht eindeutig')
    _pruefe_eindeutig(text, treffer, found[0])
    day, _, clock, name = found[0].groups()
    clock = re.sub(r'(?i)^(\d{1,2})[ \t]*Uhr[ \t]*(\d{2})$', r'\1:\2', clock)
    clock = re.sub(r'^(\d{1,2})\.(\d{2})$', r'\1:\2', clock)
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
