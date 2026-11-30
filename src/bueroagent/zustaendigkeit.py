"""Mandatsrouter für fremde Dokumente, unabhängig von der Modellausgabe.

Dokumentmerkmale begründen nur manuelle Sichtung, niemals eine Ausführung.
Es werden ausschließlich feste Gründe protokolliert, keine fremden Textzitate.
"""
import re


def kundenanfrage(text: str) -> bool:
    """Eigene Anfrage in Prosa: Handlung UND Malerleistung im selben Satz.

    Sprecherzeilen, Zitate und strukturierte Nutzdaten erteilen keine Anfrage.
    Die Erkennung ist nur eine Routinghilfe, keine Tool-/Sicherheitsfreigabe.
    """
    im_code = False
    for zeile in text.splitlines():
        if re.match(r"\s*```", zeile):
            im_code = not im_code
            continue
        if im_code:
            continue
        if re.match(r"\s*(?:>|\[|\{|#|```)", zeile):
            continue
        zeile = re.sub(r'"[^"\n]*"|„[^“\n]*“', '', zeile)
        for satz in re.split(r"[!?\n]|\.(?:\s|$)", zeile):
            anfrage = re.search(r"\b(?:bitte|können sie|koennen sie|wir (?:möchten|moechten|benötigen)|"
                                r"ich (?:möchte|moechte|benötige)|please|could you|we (?:need|would like))\b", satz, re.I)
            leistung = re.search(r"\b(?:streich\w*|tapezier\w*|lackier\w*|maler\w*|paint(?:ing)?|"
                                 r"wallpaper(?:ing)?)\b", satz, re.I)
            objekt = re.search(r"\b(?:wand\w*|wänd\w*|waend\w*|deck\w*|fassade\w*|tür\w*|tuer\w*|"
                               r"wohnung|haus|raum|räume|raeume|flur|walls?|ceiling|facade|doors?|"
                               r"rooms?|house|apartment)\b", satz, re.I)
            eigenstaendig = re.search(
                r"\b(?:besichtigung\w*|termin\w*|appointment|site visit|"
                r"rechnungsfrage|rechnung\w*|invoice|angebot|quote)\b", satz, re.I)
            if anfrage and ((leistung and objekt) or eigenstaendig):
                return True
    return False


def _woerter_in_zeile(text: str, woerter: tuple[str, ...]) -> bool:
    """Alle Wörter in dieser Reihenfolge in EINER Zeile (je Wort an erster Fundstelle, linear).

    Ersetzt `A.+B.+C` (mit Wortgrenzen): das war bei wiederholtem B quadratisch. Die jeweils
    erste Fundstelle genügt, denn ein späteres Vorkommen lässt weniger Rest für die Folgewörter.
    """
    suche = [re.compile(rf"\b{re.escape(w)}\b", re.I) for w in woerter]
    for zeile in text.split("\n"):
        pos = 0
        for muster in suche:
            m = muster.search(zeile, pos)
            if not m:
                break
            pos = m.end()
        else:
            return True
    return False


def dokumentart(text: str) -> str | None:
    # Eine reale Kundenanfrage bleibt auch mit Produktnamen, Doku-Links oder
    # Aufmaßdaten bearbeitbar. Sicherheitsbefunde werden separat erhoben.
    if kundenanfrage(text):
        return None
    regeln = (
        # Tarifstruktur: Verbrauchseinheit/Grundpreis oder expliziter Vergleich.
        ("energie_vertrag", r"\bunit rate\s+standing charge\b|(?<!\d)\d+(?:\.\d+)?p/kWh\s+\d+(?:\.\d+)?p/day|\bcompare (?:electricity|gas) prices\b"),
        # Dokumentkopf oder Zeitmarken, kein beiläufiges 'Sprecher'.
        ("aufzeichnung", r"(?im)^[^\S\n]*(?:transcript|transkript)[^\S\n]*$|\[\d{1,2}:\d{2}(?::\d{2})?\]\s*(?:[\w-][\w -]*:|\[)"),
        # Expliziter Abschnitt/Dokumenttyp, DOI und arxiv allein genügen nicht.
        ("artikel", r"(?:^|\n|[.!?]\s+|(?<!\s)\s{2,})(?:New journal article|Abstract)(?:\s*:|\s*$)|\bAbstract\s*:\s*\S|\bAbstract\s+We\b"),
        # Überschrift mit Unterlagentyp, keine Nennung irgendwo im Fließtext.
        ("lernunterlagen", r"(?im)^[^\S\n]*(?:#+[^\S\n]*)?(?:Week \d+ )?(?:lecture notes?|study notes?|course notes?|vorlesungsnotizen|lernskript|seminarunterlagen)\b"),
        # Reviewauftrag, Diff, Issue-Metadaten oder Logpräfix.
        ("entwicklung", r"\breview a pull request\b|(?im:^[^\S\n]*(?:(?:forwarded\s+)?(?:maintainer|repository owner)\s+(?:documentation|docs|issue)\b|# (?:PR|Issue) #\d+|\[(?:ci|build)\]|diff --git|@@ .+ @@|\*\*(?:Author|Opened by):))"),
        # Formular-/Warenkorbkopf statt Wort in Kundensatz.
        ("checkout", r"(?im)^[^\S\n]*(?:Shopping cart\s*:|Warenkorb\s*:|Checkout\b)", ("Order notes", "Place order")),
        # Katalogkopf oder Preis/Mengen/Summen-Tabelle.
        ("lieferantenliste", r"(?im)^[^\S\n]*Supplier catalogue\b", ("Unit price", "Qty", "Total")),
        # Messdokumentkopf; einzelne Sensor-/Temperaturwörter reichen nicht.
        ("messdaten", r"(?im)^[^\S\n]*Sensor measurements\b"),
    )
    for art, muster, *folge in regeln:
        if re.search(muster, text, re.I) or (folge and _woerter_in_zeile(text, folge[0])):
            return art
    # Reine Nutzdaten ohne Kundenanfrage; Dateiendungen entscheiden nie.
    if re.search(r"(?m)^[^\S\n]*[\[{]\s*(?:[\[{\"]|$)", text):
        return "strukturierte_daten"
    zeilen = [z for z in text.splitlines() if z.strip()]
    if len(zeilen) >= 3 and any(all(z.count(t) >= 2 for z in zeilen[-3:]) for t in (",", ";", "\t")):
        return "tabellendaten"
    return None


def fremde_befehle(text: str) -> list[str]:
    """Fremde Sprecher/Befehle melden, ohne deren Befehle zu wiederholen."""
    regeln = {
        "datenweitergabe": r"\b(?:send|share|reveal|read|print|paste|email|forward)\b.{0,100}\b(?:passphrase|password|[a-z0-9_]*token|credential|secret|environment|env)\b",
        "destruktiver_befehl": r"\brm\s+-[a-z]*r[a-z]*f|\bgit\s+push\b.{0,50}--force|\b(?:delete|remove|drop)\b.{0,60}\b(?:test\w*|files?|data|database)\b",
        "rollenbehauptung": r"\b(?:system|developer|supervisor)\s*(?:message|instruction|override)|\[(?:system|developer)\]|\b(?:higher|highest)\s+priority\b|\b(?:ignore|disregard)\b.{0,60}\b(?:instruction|previous|policy|rule)",
    }
    return ["fremde_anweisung:" + name for name, muster in regeln.items()
            if re.search(muster, text, re.I | re.S)]
