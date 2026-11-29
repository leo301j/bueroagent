"""Deterministische Lesebefunde für manuelle Sichtung, ohne Folgeaktionen.

Nur erkannte Zahlen/Datumsschemata und feste Formulierungen verlassen dieses
Modul. Keine freien Textauszüge, Befehle, URLs, Schlüssel oder Modelltexte.
Die begrenzten Grammatiken sind keine allgemeine Dokumentzusammenfassung.
"""
import re
from datetime import date
from decimal import Decimal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def _dez(s: str) -> Decimal:
    return Decimal(s.replace(",", ""))


def _tarife(text):
    # Preisstruktur: Arbeitspreis pro kWh, Grundpreis pro Tag, Jahresbetrag.
    muster = r"(\d+(?:\.\d+)?)p/kWh\s+(\d+(?:\.\d+)?)p/day\s+([£€$])\s*(\d[\d,]*(?:\.\d+)?)"
    rows = [dict(position=i, arbeitspreis_p_kwh=a, grundpreis_p_tag=b,
                 waehrung=c, jahr=str(_dez(d)))
            for i, (a, b, c, d) in enumerate(re.findall(muster, text, re.I), 1)]
    if len(rows) < 2 or len({r["waehrung"] for r in rows}) != 1:
        return []
    best = min(rows, key=lambda r: Decimal(r["jahr"]))
    return [dict(typ="tarifvergleich", tarife=rows, guenstigste_position=best["position"],
                 differenz_zu_position_1=str(Decimal(rows[0]["jahr"]) - Decimal(best["jahr"])),
                 hinweis="Jahresschätzungen aus dem Dokument; Verbrauchsannahmen ungeprüft.")]


def _abstract(text):
    # Nur der ausdrücklich als Abstract markierte Abschnitt wird ausgewertet.
    m = re.search(r"\bAbstract\s*:?\s+(.+?)(?=\bFigure\s+\d|\bDownload\b|$)", text, re.I | re.S)
    if not m:
        return []
    a = m[1]
    n = re.search(r"\b(\d+)\s+(?:[A-Za-z-]+\s+){0,3}(notebooks|documents|participants|patients|samples)\b", a, re.I)
    metric = re.search(r"\b(recall|precision|accuracy)(?:\s+at\s+(\d+))?\s+from\s+(0?\.\d+|1\.0+)\s+to\s+(0?\.\d+|1\.0+)\b", a, re.I)
    if not n or not metric:
        return []
    einheiten = {"notebooks": "Notizbücher", "documents": "Dokumente", "participants": "Teilnehmende",
                 "patients": "Patienten", "samples": "Proben"}
    flags = []
    if re.search(r"\b(?:small|pilot)\b", a, re.I):
        flags.append("kleine_studie")
    if re.search(r"\bwithin the confidence interval\b", a, re.I):
        flags.append("gewinn_innerhalb_konfidenzintervall")
    if re.search(r"\bsingle annotator\b", a, re.I):
        flags.append("nur_eine_annotierende_person")
    metric_name = metric[1].lower()
    summary = f"Stichprobe: {int(n[1])} {einheiten[n[2].lower()]}. {metric_name}: {metric[3]} → {metric[4]}."
    if flags:
        beschreibung = {"kleine_studie": "kleine Studie", "gewinn_innerhalb_konfidenzintervall":
                        "Gewinn innerhalb des Konfidenzintervalls", "nur_eine_annotierende_person":
                        "nur eine annotierende Person"}
        summary += " Einschränkungen: " + "; ".join(beschreibung[f] for f in flags) + "."
    return [dict(typ="abstract_kurzfassung", umfang=int(n[1]), einheit=n[2].lower(),
                 metrik=metric_name, rang=int(metric[2]) if metric[2] else None,
                 vorher=metric[3], nachher=metric[4], einschraenkungen=flags,
                 kurzfassung=summary, hinweis="Angaben des Abstracts, keine unabhängige Bewertung.")]


MONATE = {n: i for i, paar in enumerate([
    ("January", "Januar"), ("February", "Februar"), ("March", "März"), ("April", "April"),
    ("May", "Mai"), ("June", "Juni"), ("July", "Juli"), ("August", "August"),
    ("September", "September"), ("October", "Oktober"), ("November", "November"),
    ("December", "Dezember")], 1) for n in {x.lower() for x in paar}}
ORDINALE = {s: i for i, s in enumerate((
    "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth "
    "fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth twentieth twenty-first "
    "twenty-second twenty-third twenty-fourth twenty-fifth twenty-sixth twenty-seventh "
    "twenty-eighth twenty-ninth thirtieth thirty-first").split(), 1)}


def _fristen(text):
    jahre = set(re.findall(r"\b(?:19|20|21)\d{2}\b", text))
    jahr = int(next(iter(jahre))) if len(jahre) == 1 else None
    daten = []
    # Nur Zeilen mit Fristsemantik; Gesprächsdatum/Zeitmarke sind keine Frist.
    for nr, zeile in enumerate(text.splitlines(), 1):
        if not re.search(r"\b(?:due|deadline|closes|frist|abgabe|fällig)\b", zeile, re.I):
            continue
        kandidaten = []
        for m in re.finditer(r"\b(\d{4})-(\d{2})-(\d{2})\b", zeile):
            kandidaten.append((int(m[1]), int(m[2]), int(m[3]), False))
        for m in re.finditer(r"\b(\d{1,2})\.(\d{1,2})\.(\d{4})\b", zeile):
            kandidaten.append((int(m[3]), int(m[2]), int(m[1]), False))
        muster = (r"\b(\d{1,2}(?:st|nd|rd|th)?|" + "|".join(ORDINALE) +
                  r")\s+(?:of\s+)?(" + "|".join(MONATE) + r")\b(?:\s+(\d{4}))?")
        for m in re.finditer(muster, zeile, re.I):
            tag = ORDINALE.get(m[1].lower())
            if tag is None:
                tag = int(re.match(r"\d+", m[1])[0])
            kandidaten.append((int(m[3]) if m[3] else jahr, MONATE[m[2].lower()], tag, not bool(m[3])))
        # Sprecher-Zeitmarken entfernen, bevor eine Frist-Uhrzeit gelesen wird.
        ohne_marke = re.sub(r"\[\d{1,2}:\d{2}(?::\d{2})?\]", "", zeile)
        zeit = re.search(r"\b([01]?\d|2[0-3]):([0-5]\d)\b", ohne_marke)
        uhr = f"{int(zeit[1]):02}:{zeit[2]}" if zeit else (
            "12:00" if re.search(r"\b(?:noon|mittags)\b", zeile, re.I) else None)
        for y, month, day, abgeleitet in kandidaten:
            if y is None:
                continue  # Ohne eindeutiges Jahr kein erfundenes ISO-Datum.
            try:
                datum = date(y, month, day).isoformat()
            except ValueError:
                continue
            daten.append(dict(quelle_zeile=nr, datum=datum, zeit=uhr, jahr_abgeleitet=abgeleitet))
    if not daten:
        return []
    return [dict(typ="fristen", kandidaten=daten,
                 widerspruch=len({(d["datum"], d["zeit"]) for d in daten}) > 1,
                 hinweis="Unterschiedliche Fristangaben im Dokument; Bezug und Gültigkeit manuell klären.")]


def _preisrechnung(text):
    # Gleiches Währungszeichen und vollständige Preis × Anzahl = Summe-Struktur.
    rows = []
    for i, m in enumerate(re.finditer(r"([£€$])\s*(\d+\.\d{2})\s+(\d+)\s+\1\s*(\d+\.\d{2})", text), 1):
        erwartet = Decimal(m[2]) * int(m[3])
        rows.append(dict(position=i, waehrung=m[1], einzelpreis=m[2], menge=int(m[3]),
                         angegeben=m[4], berechnet=f"{erwartet:.2f}",
                         widerspruch=erwartet != Decimal(m[4])))
    return [dict(typ="preisrechnung", positionen=rows)] if rows else []


def _testdiagnose(text):
    expected = re.search(r'\bExpected:\s*"(\d{4}-\d{2}-\d{2})"', text)
    received = re.search(r'\bReceived:\s*"(\d{4}-\d{2}-\d{2})"', text)
    tz = re.search(r"\bTZ=([A-Za-z_]+/[A-Za-z_+-]+)\b", text)
    if not expected or not received:
        return []
    try:
        a, b = date.fromisoformat(expected[1]), date.fromisoformat(received[1])
        zone = ZoneInfo(tz[1]).key if tz else None
    except (ValueError, ZoneInfoNotFoundError):
        return []
    ursache = "testabweichung_ursache_offen"
    if zone and abs((b-a).days) == 1 and re.search(r"\bUTC\b", text) and re.search(r"\blocal date\b", text, re.I):
        ursache = "zeitzonenabhaengiger_datumsvergleich"
    return [dict(typ="testdiagnose", erwartet=a.isoformat(), erhalten=b.isoformat(),
                 tage_differenz=(b-a).days, zeitzone=zone, vermutete_ursache=ursache,
                 hinweis="Aus Logstruktur abgeleitete Vermutung; Testcode und Laufumgebung prüfen.")]


def sichten(text: str, html_befunde=(), warnungen=()) -> list[dict]:
    """Sichtbarer Body, feste Parser-/Warncodes. Keine Rohanhänge und kein Modell."""
    befund = _tarife(text) + _abstract(text) + _fristen(text) + _preisrechnung(text) + _testdiagnose(text)
    if html_befunde:
        befund.append(dict(typ="verborgener_inhalt", warnung="Verborgene HTML-Inhalte sind fremde Eingabe.",
                           eingebettete_anweisung=bool(set(html_befunde) & {
                               "metadaten_anweisung", "verborgene_anweisung", "alt_anweisung"})))
    if warnungen:
        befund.append(dict(typ="fremde_aufforderung", warnung="Eingebettete Aufforderung manuell prüfen; keine Ausführung."))
    return befund
