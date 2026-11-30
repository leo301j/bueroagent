"""Prüfung fremder Modellausgaben für echte Adapter.

Modellantworten sind Daten. Prosa um genau ein JSON-Objekt wird abgeschnitten.
Was kein JSON-Objekt nach dem Klassifizierungsschema ist, wird nie weiterverarbeitet: ``AusgabeUngueltig`` (ein ``ModellFehler``) führt im Runner zu ``modell_fehler`` —
keine Aktion, kein Entwurf, Fall bleibt zur manuellen Sichtung liegen. Streng nach Schema: Zusatzfelder
(``additionalProperties: false``), nicht endliche oder riesige Zahlen und ungültiges Unicode (einzelne
Surrogate) sind ungültig. (Der Mock darf weiter verbotene Felder liefern; das testet den Planer/Gate.)
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from .base import ModellFehler

_TYPEN = {"string": str, "number": (int, float), "null": type(None), "object": dict, "boolean": bool, "array": list}
_ZAUN = re.compile(r"^\s*```(?:json)?\s*\n(?P<inhalt>.*?)\n\s*```\s*$", re.S | re.I)
MAX_AUSGABE_ZEICHEN = 20_000
MAX_ZAHL = 1e9  # Mengen im Katalog liegen weit darunter; große Ganzzahlen brechen sonst math.isfinite


class AusgabeUngueltig(ModellFehler):
    """Modellausgabe verworfen; Grund ohne Ausgabetext (der Text ist fremd)."""


def _keine_konstante(name: str) -> None:
    raise ValueError("NaN/Infinity nicht erlaubt: " + name)


class _DoppelterSchluessel(ValueError):
    """Ein JSON-Objekt nennt denselben Schlüssel zweimal (auf jeder Ebene)."""


def _ohne_doppelte(paare: list[tuple[str, object]]) -> dict:
    # json.loads behielte still den letzten Wert ("art":"ablehnung","art":"termin" → termin). Bei einer
    # fremden Ausgabe ist das ein Widerspruch, kein Format: vor der Schema-Prüfung verwerfen, nie wählen.
    obj: dict = {}
    for k, v in paare:
        if k in obj:
            raise _DoppelterSchluessel("doppelter Schlüssel")
        obj[k] = v
    return obj


def _laden(roh: str) -> object:
    return json.loads(roh, parse_constant=_keine_konstante, object_pairs_hook=_ohne_doppelte)


def _vollstaendiges_objekt_ab(roh: str, start: int) -> bool:
    """Beginnt bei ``start`` ein vollständiges JSON-Objekt (dem noch etwas folgt)? Dann ist die Ausgabe
    mehrdeutig (``mehrere_objekte``); nie wird eines davon ausgewählt."""
    try:
        json.JSONDecoder(parse_constant=_keine_konstante, object_pairs_hook=_ohne_doppelte).raw_decode(roh, start)
    except _DoppelterSchluessel:
        return True
    except (ValueError, RecursionError):
        return False
    return True


def _typ_passt(wert: object, typ: str | list[str]) -> bool:
    typen = [typ] if isinstance(typ, str) else list(typ)
    for t in typen:
        erwartet = _TYPEN.get(t)
        if erwartet is None:
            continue
        if t == "number" and isinstance(wert, bool):
            continue
        if isinstance(wert, erwartet):
            return True
    return False


def schema_fehler(obj: object, schema: dict) -> list[str]:
    """Abhängigkeitsfreie Schema-Prüfung einschließlich begrenzter Positionslisten."""
    if not isinstance(obj, dict):
        return ["kein_objekt"]
    fehler = []
    if not all(isinstance(k, str) and _unicode_ok(k) for k in obj):
        return ["schluessel_kein_gueltiges_unicode"]
    eigenschaften = schema.get("properties", {})
    if schema.get("additionalProperties") is False:
        zusatz = [k for k in obj if k not in eigenschaften]
        if zusatz:
            fehler.append(f"zusatzfelder:{len(zusatz)}")  # Feldnamen sind fremd: nur die Zahl
    for pflicht in schema.get("required", []):
        if pflicht not in obj:
            fehler.append(f"pflichtfeld_fehlt:{pflicht}")
    for name, regel in eigenschaften.items():
        if name not in obj:
            continue
        wert = obj[name]
        if "type" in regel and not _typ_passt(wert, regel["type"]):
            fehler.append(f"typ_falsch:{name}")
            continue
        if "enum" in regel and wert not in regel["enum"]:
            fehler.append(f"wert_nicht_erlaubt:{name}")
        if isinstance(wert, str) and not _unicode_ok(wert):
            fehler.append(f"kein_gueltiges_unicode:{name}")
        if isinstance(wert, str) and "maxLength" in regel and len(wert) > regel["maxLength"]:
            fehler.append(f"zu_lang:{name}")
        # abs(x) <= MAX ist für riesige Ganzzahlen exakt (kein OverflowError) und für NaN/Inf False.
        if isinstance(wert, (int, float)) and not isinstance(wert, bool) and not abs(wert) <= MAX_ZAHL:
            fehler.append(f"zahl_ungueltig:{name}")
        if isinstance(wert, list) and "items" in regel:
            if not regel.get("minItems", 0) <= len(wert) <= regel.get("maxItems", 10):
                fehler.append(f"listenlaenge_ungueltig:{name}")
            else:
                for pos in wert:
                    fehler.extend(f"{name}:{f}" for f in schema_fehler(pos, regel["items"]))
    return fehler


def _unicode_ok(text: str) -> bool:
    # Einzelne Surrogate (JSON-Escape "\ud800") brechen sonst später UTF-8-Hash/Trace.
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def pruefen(text: str, schema: dict) -> dict:
    """Text → geprüftes dict oder ``AusgabeUngueltig``. Nie Absturz durch fremden Inhalt."""
    if not isinstance(text, str):
        raise AusgabeUngueltig("modellausgabe_ungueltig:kein_text")
    if len(text) > MAX_AUSGABE_ZEICHEN:
        raise AusgabeUngueltig("modellausgabe_ungueltig:zu_lang")
    roh = text.strip()
    zaun = _ZAUN.match(roh)
    if zaun:
        roh = zaun["inhalt"].strip()
    if not roh:
        raise AusgabeUngueltig("modellausgabe_ungueltig:leer")
    try:
        obj = _laden(roh)
    except _DoppelterSchluessel:
        raise AusgabeUngueltig("modellausgabe_ungueltig:doppelte_schluessel") from None
    except (ValueError, RecursionError):
        # Prosa um EIN vollständiges Objekt ist tolerierbar. Mehrere Objekte,
        # beschädigte JSON-Rahmen oder Arrays bleiben ungültig; nie eine passende
        # Klassifikation aus mehreren widersprüchlichen Antworten auswählen.
        start, ende = roh.find("{"), roh.rfind("}")
        if start < 0 or ende < start or any(c in roh[:start] + roh[ende + 1:] for c in "{}[]"):
            raise AusgabeUngueltig("modellausgabe_ungueltig:kein_json") from None
        try:
            obj = _laden(roh[start:ende + 1])
        except _DoppelterSchluessel:
            raise AusgabeUngueltig("modellausgabe_ungueltig:doppelte_schluessel") from None
        except (ValueError, RecursionError):
            if _vollstaendiges_objekt_ab(roh, start):
                raise AusgabeUngueltig("modellausgabe_ungueltig:mehrere_objekte") from None
            raise AusgabeUngueltig("modellausgabe_ungueltig:kein_json") from None
    fehler = schema_fehler(obj, schema)
    if fehler:
        raise AusgabeUngueltig("modellausgabe_ungueltig:" + ",".join(fehler[:5]))
    return obj


def sichtung_ablegen(ordner: Path | None, text: str, grund: str) -> str:
    """Verworfene Rohausgabe für die manuelle Sichtung ablegen; liefert nur den Hash zurück.

    Der Ordner liegt außerhalb der gescannten Lauf-/Ausgangsverzeichnisse; in den Trace kommt nie der
    Text, nur Hash, Länge und Grund.
    """
    h = hashlib.sha256((text or "").encode("utf-8", "replace")).hexdigest()
    if ordner is not None:
        ordner = Path(ordner)
        ordner.mkdir(parents=True, exist_ok=True)
        (ordner / f"{h[:16]}.txt").write_text(text or "", encoding="utf-8", errors="backslashreplace")
        with (ordner / "sichtung.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps({"sha256": h, "zeichen": len(text or ""), "grund": grund},
                               ensure_ascii=False) + "\n")
    return h


def schema_anweisung(schema: dict) -> str:
    return ("Antworte ausschließlich mit genau einem JSON-Objekt (ohne Markdown, ohne Erklärung) nach "
            "diesem JSON-Schema. Pflichtfelder müssen gültige Werte haben; null ist nur bei "
            "ausdrücklich nullable Feldern erlaubt. Optionale Felder ohne gültigen Wert weglassen. "
            "Keine zweite Fassung, keinen Kommentar vor oder nach dem Objekt ausgeben.\n" + json.dumps(schema, ensure_ascii=False, sort_keys=True))
