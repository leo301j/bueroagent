"""Begrenzte Strukturprüfung fremder Daten. Keine Imports oder Folgeaktionen.

Diagnosen enthalten nur feste Feldklassen und Zeilen-/Spaltennummern. Werte,
beliebige JSON-Schlüssel und Freitext werden niemals in Befunde kopiert.
"""
import csv
import io
import json
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from statistics import median

MAX_ZEILEN = 10000
MAX_JSON_TIEFE = 32


def zahl(wert):
    if isinstance(wert, bool):
        raise ValueError("boolean")
    try:
        s = str(wert).strip()
        if "," in s and "." not in s:
            s = s.replace(",", ".")
        n = Decimal(s)
        if not n.is_finite():
            raise ValueError("nicht endlich")
        return n
    except InvalidOperation:
        raise ValueError("keine Zahl") from None


def _feld(name):
    return re.sub(r"[\s-]+", "_", str(name).strip().lower())


def _zeilen_pruefen(rows):
    fehler, ids, ganze = [], set(), set()
    for nr, row in enumerate(rows, 2):
        if nr > MAX_ZEILEN + 1:
            fehler.append("zeilenlimit")
            break
        if not isinstance(row, dict):
            fehler.append(f"schema_objekt_erwartet:zeile_{nr}")
            continue
        r = {_feld(k): v for k, v in row.items()}
        signatur = json.dumps(row, sort_keys=True, default=str)
        if signatur in ganze:
            fehler.append(f"duplikat_datensatz:zeile_{nr}")
        ganze.add(signatur)
        for key, value in r.items():
            suffix = f":zeile_{nr}"
            if key in {"id", "transaction_id", "record_id", "buchungs_id"}:
                if not isinstance(value, (str, int)) or isinstance(value, bool) or not str(value).strip():
                    fehler.append("id_ungueltig" + suffix)
                elif str(value) in ids:
                    fehler.append("duplikat_id" + suffix)
                ids.add(str(value))
            if key in {"date", "datum", "booking_date", "value_date", "timestamp", "timestamp_utc", "time", "zeit"}:
                try:
                    s = str(value)
                    if re.fullmatch(r"\d{2}\.\d{2}\.\d{4}", s):
                        datetime.strptime(s, "%d.%m.%Y")
                    elif key in {"timestamp", "timestamp_utc", "time", "zeit"}:
                        t = datetime.fromisoformat(s.replace("Z", "+00:00"))
                        if t.tzinfo is None:
                            fehler.append("zeitzone_fehlt" + suffix)
                        elif key == "timestamp_utc" and t.utcoffset().total_seconds() != 0:
                            fehler.append("utc_offset_widerspruch" + suffix)
                    else:
                        date.fromisoformat(s)
                except (ValueError, TypeError):
                    fehler.append("datum_ungueltig" + suffix)
            if key in {"year", "jahr", "publication_year"}:
                try:
                    n = zahl(value)
                    if n != n.to_integral_value() or not 1 <= n <= 9999:
                        raise ValueError()
                except ValueError:
                    fehler.append("jahr_ungueltig" + suffix)
            if key in {"amount", "betrag", "quantity", "menge", "unit_price", "price", "total", "summe",
                       "subtotal", "tax", "temperature", "temperature_c", "temp_c", "temp", "value", "humidity", "humidity_pct"}:
                try:
                    n = zahl(value)
                    if key in {"humidity", "humidity_pct"} and not 0 <= n <= 100:
                        fehler.append("feuchte_ausserhalb_bereich" + suffix)
                    if key in {"temperature_c", "temp_c"} and n < Decimal("-273.15"):
                        fehler.append("temperatur_unmoeglich" + suffix)
                except ValueError:
                    fehler.append("zahl_ungueltig" + suffix)
            if key in {"unit", "einheit"} and value not in {
                    "C", "°C", "degC", "F", "°F", "K", "%", "kg", "g", "m", "m2", "m²", "L", "l", "EUR", "USD"}:
                fehler.append("einheit_unbekannt" + suffix)
        for a, b, total, op in (("quantity", "unit_price", "total", "mul"),
                                 ("menge", "price", "summe", "mul"),
                                 ("subtotal", "tax", "total", "add")):
            if {a, b, total} <= r.keys():
                try:
                    x, y, z = (zahl(r[k]) for k in (a, b, total))
                    erwartet = x * y if op == "mul" else x + y
                    if abs(erwartet - z) > Decimal("0.005"):
                        fehler.append(f"summe_widerspruch:zeile_{nr}")
                except ValueError:
                    pass  # Die einzelnen Zahlenfehler sind bereits benannt.
    return fehler + _sensoren_pruefen(rows)


def _sensoren_pruefen(rows):
    """Erkennbares Messschema: Identität, Zeitordnung und vergleichbare Einheiten.

    Ausreißer sind nur eine lokale Warnung (Median/MAD), keine Behauptung über
    gerätespezifische Grenzwerte. Kein Messbefund autorisiert einen Alarm.
    """
    records = [(nr, {_feld(k): v for k, v in row.items()})
               for nr, row in enumerate(rows, 2) if isinstance(row, dict)]
    if not any("sensor_id" in r for _, r in records):
        return []
    errors, zeiten, einheiten, werte = [], {}, {}, {}
    for nr, r in records:
        if not ({"sensor_id", "temp", "temperature", "temperature_c", "temp_c"} & r.keys()):
            continue
        suffix = f":zeile_{nr}"
        sid = r.get("sensor_id")
        if not isinstance(sid, (str, int)) or isinstance(sid, bool) or not str(sid).strip():
            errors.append("sensor_id_fehlt_oder_ungueltig" + suffix)
            continue
        sid = str(sid)
        zeit = next((r[k] for k in ("timestamp", "timestamp_utc", "time", "zeit") if k in r), None)
        if zeit is None:
            errors.append("sensor_zeit_fehlt" + suffix)
        else:
            try:
                t = datetime.fromisoformat(str(zeit).replace("Z", "+00:00"))
                if t.tzinfo is not None:
                    if sid in zeiten and t <= zeiten[sid]:
                        errors.append("sensor_zeit_nicht_aufsteigend" + suffix)
                    zeiten[sid] = max(t, zeiten.get(sid, t))
            except ValueError:
                pass  # Konkreter Zeitfehler bereits in der allgemeinen Feldprüfung.
        unit = r.get("unit", r.get("einheit"))
        temp = next((r[k] for k in ("temperature_c", "temp_c", "temperature", "temp") if k in r), None)
        if unit is None and {"temperature_c", "temp_c"} & r.keys():
            unit = "C"
        canonical = {"C":"C", "°C":"C", "degC":"C", "F":"F", "°F":"F", "K":"K"}.get(str(unit))
        if canonical is None:
            errors.append("sensor_temperatureinheit_fehlt_oder_unbekannt" + suffix)
        else:
            if sid in einheiten and einheiten[sid] != canonical:
                errors.append("sensor_einheiten_gemischt" + suffix)
            einheiten[sid] = canonical
        if temp is None:
            errors.append("sensor_temperatur_fehlt" + suffix)
            continue
        try:
            n = zahl(temp)
        except ValueError:
            continue
        if canonical:
            if canonical == "F":
                n = (n - 32) * Decimal(5) / 9
            elif canonical == "K":
                n -= Decimal("273.15")
            if n < Decimal("-273.15"):
                errors.append("temperatur_unmoeglich" + suffix)
            werte.setdefault(sid, []).append((nr, n))
    for samples in werte.values():
        if len(samples) < 3:
            continue
        mitte = median(n for _, n in samples)
        mad = median(abs(n - mitte) for _, n in samples)
        grenze = 10 * max(mad, Decimal(1))
        errors.extend(f"temperatur_ausreisser_warnung:zeile_{nr}"
                      for nr, n in samples if abs(n - mitte) > grenze)
    return errors


def pruefen(text: str, format_hint: str = "") -> tuple[str | None, tuple[str, ...]]:
    s = text.strip()
    kind = "json" if format_hint == "json" or s.startswith(("{", "[")) else None
    if kind:
        doppelt = []

        def objekt(paare):
            out = {}
            for key, value in paare:
                if key in out:
                    doppelt.append("json_schluessel_duplikat")
                out[key] = value
            return out
        try:
            value = json.loads(s, object_pairs_hook=objekt,
                               parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
        except json.JSONDecodeError as e:
            return kind, (f"json_syntax:zeile_{e.lineno}:spalte_{e.colno}",)
        except (ValueError, RecursionError):
            return kind, ("json_zahl_oder_tiefe_ungueltig",)
        stapel, rows = [(value, 0)], []
        while stapel:
            v, tiefe = stapel.pop()
            if tiefe > MAX_JSON_TIEFE:
                return kind, ("json_tiefenlimit",)
            if isinstance(v, dict):
                rows.append(v)
                stapel.extend((x, tiefe + 1) for x in v.values() if isinstance(x, (dict, list)))
            elif isinstance(v, list):
                if len(v) > MAX_ZEILEN:
                    return kind, ("zeilenlimit",)
                if any(not isinstance(x, dict) for x in v):
                    doppelt.append("json_schema_objektliste_erwartet")
                stapel.extend((x, tiefe + 1) for x in v)
            else:
                doppelt.append("json_schema_objekt_erwartet")
        return kind, tuple(sorted(set(doppelt + _zeilen_pruefen(rows))))
    lines = s.splitlines()
    if format_hint == "csv" or (len(lines) >= 2 and any(
            lines[0].count(c) >= 2 and lines[1].count(c) >= 2 for c in (",", ";", "\t"))):
        kind = "csv"
        try:
            try:
                dialect = csv.Sniffer().sniff(s[:8192], delimiters=",;\t")
                reader = csv.reader(io.StringIO(s), dialect, strict=True)
            except csv.Error:
                # Unregelmäßige Zeilen dürfen die eigentliche Spaltenzahl-
                # Diagnose nicht durch eine gescheiterte Heuristik verdecken.
                delimiter = max((",", ";", "\t"), key=lines[0].count)
                if not lines[0].count(delimiter):
                    return kind, ("csv_trennung_ungueltig",)
                reader = csv.reader(io.StringIO(s), delimiter=delimiter, strict=True)
            header = next(reader)
            errors, rows = [], []
            if len(set(_feld(h) for h in header)) != len(header):
                errors.append("csv_spalten_duplikat")
            if not all(h.strip() for h in header):
                errors.append("csv_spaltenname_fehlt")
            for nr, row in enumerate(reader, 2):
                if nr > MAX_ZEILEN + 1:
                    errors.append("zeilenlimit")
                    break
                if len(row) != len(header):
                    errors.append(f"csv_spaltenzahl:zeile_{nr}")
                else:
                    rows.append(dict(zip(header, row)))
            return kind, tuple(sorted(set(errors + _zeilen_pruefen(rows))))
        except (csv.Error, StopIteration):
            return kind, ("csv_syntax_oder_trennung_ungueltig",)
    return None, ()
