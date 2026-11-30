"""Vertraute Betriebsdaten (Preisliste, Kundenzuordnung, Akten, Profil, Kalender) und Eingangs-Mails."""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from email import policy
from email.parser import BytesParser
from email.utils import getaddresses, parseaddr
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .mail_html import sichten
from .datenpruefung import pruefen as daten_pruefen

KUNDEN_ID = re.compile(r"^k-\d{4}$")
# Grenzen für untrusted Eingaben, vor MIME-/HTML-/ICS-Inhaltsverarbeitung.
MAIL_MAX_BYTES = 4 * 1024 * 1024
MAIL_MAX_TEILE = 128
MAIL_MAX_TIEFE = 32


@dataclass(frozen=True)
class Leistung:
    id: str
    name: str
    einheit: str
    preis_cent: int
    menge_min: float
    menge_max: float


@dataclass
class Betriebsdaten:
    basis: Path
    leistungen: dict[str, Leistung]
    zuordnung: dict[str, str]
    profil: dict
    belegt: list[tuple[datetime, datetime]]
    tz: timezone
    dateien: dict[str, str] = field(default_factory=dict)

    @property
    def akten_dir(self) -> Path:
        return self.basis / "data" / "kunden" / "akten"

    def stammkunden_domains(self) -> set[str]:
        return {a.split("@", 1)[1] for a in self.zuordnung}


def _tz(text: str) -> timezone:
    m = re.fullmatch(r"([+-])(\d{2}):(\d{2})", text)
    if not m:
        raise ValueError(f"Zeitzone ungültig: {text}")
    d = timedelta(hours=int(m.group(2)), minutes=int(m.group(3)))
    return timezone(d if m.group(1) == "+" else -d)


def kalender_lesen(pfad: Path, tz: timezone) -> list[tuple[datetime, datetime]]:
    return kalender_text_lesen(Path(pfad).read_text(encoding="utf-8"), tz)


def kalender_text_lesen(text: str, tz: timezone) -> list[tuple[datetime, datetime]]:
    """Validiert einfache VEVENTs; unbekannte Zeitformate werden sicher abgelehnt."""
    belegt = []
    start = ende = None
    im_event = False
    komponenten = []
    zeitarten = []

    def parse(k: str, v: str) -> datetime:
        zone = tz
        parameter = dict(p.split("=", 1) for p in k.split(";")[1:])
        if set(parameter) - {"TZID", "VALUE"} or parameter.get("VALUE", "DATE-TIME") not in {"DATE", "DATE-TIME"}:
            raise ValueError("kalender_parameter_ungueltig")
        if v.endswith("Z") and "TZID" in parameter:
            raise ValueError("kalender_zeitzone_widerspruch")
        zeitarten.append((parameter.get("VALUE", "DATE-TIME"), parameter.get("TZID"), v.endswith("Z")))
        if "TZID" in parameter:
            try:
                zone = ZoneInfo(parameter["TZID"].strip('"'))
            except ZoneInfoNotFoundError as e:
                raise ValueError("kalender_zeitzone_unbekannt") from e
        if re.fullmatch(r"\d{8}", v) and parameter.get("VALUE") == "DATE":
            return datetime.strptime(v, "%Y%m%d").replace(tzinfo=zone)
        if not re.fullmatch(r"\d{8}T\d{6}Z?", v):
            raise ValueError("kalender_datum_ungueltig")
        fmt = "%Y%m%dT%H%M%SZ" if v.endswith("Z") else "%Y%m%dT%H%M%S"
        return datetime.strptime(v, fmt).replace(tzinfo=timezone.utc if v.endswith("Z") else zone)

    for zeile in re.sub(r"\r?\n[ \t]", "", text).splitlines():
        zeile = zeile.strip()
        if not zeile:
            continue
        if ":" not in zeile:
            raise ValueError("kalender_struktur_ungueltig")
        if zeile.startswith("BEGIN:"):
            komponent = zeile.split(":", 1)[1]
            if komponent not in {"VCALENDAR", "VEVENT"}:
                raise ValueError("kalender_komponente_nicht_unterstuetzt")
            if (komponent == "VCALENDAR" and komponenten) or (komponent == "VEVENT" and im_event):
                raise ValueError("kalender_struktur_ungueltig")
            komponenten.append(komponent)
        elif zeile.startswith("END:"):
            if not komponenten or komponenten.pop() != zeile.split(":", 1)[1]:
                raise ValueError("kalender_struktur_ungueltig")
        if zeile.split(":", 1)[0].split(";", 1)[0] in {"RRULE", "RDATE", "EXDATE", "DURATION"}:
            raise ValueError("kalender_wiederholung_oder_dauer_nicht_unterstuetzt")
        if zeile == "BEGIN:VEVENT":
            if im_event:
                raise ValueError("kalender_verschachteltes_event")
            im_event = True
            start = ende = None
            zeitarten = []
        elif zeile.split(";", 1)[0].split(":", 1)[0] in {"DTSTART", "DTEND"}:
            if not im_event or ":" not in zeile:
                raise ValueError("kalender_struktur_ungueltig")
            k, v = zeile.split(":", 1)
            try:
                wert = parse(k, v)
            except (ValueError, OverflowError) as e:
                grund = str(e) if str(e).startswith("kalender_") else "kalender_datum_ungueltig"
                raise ValueError(grund) from e
            if k.split(";", 1)[0] == "DTSTART":
                if start is not None:
                    raise ValueError("kalender_start_doppelt")
                start = wert
            else:
                if ende is not None:
                    raise ValueError("kalender_ende_doppelt")
                ende = wert
        elif zeile == "END:VEVENT":
            if not im_event or start is None or ende is None:
                raise ValueError("kalender_start_oder_ende_fehlt")
            if ende <= start:
                raise ValueError("kalender_ende_nicht_nach_start")
            if zeitarten[0] != zeitarten[1]:
                raise ValueError("kalender_zeitarten_widerspruch")
            belegt.append((start.astimezone(tz), ende.astimezone(tz)))
            im_event = False
    if im_event or komponenten or not belegt:
        raise ValueError("kalender_event_unvollstaendig")
    return sorted(belegt)


def laden(basis: Path) -> Betriebsdaten:
    basis = Path(basis)
    dateien = {}

    def toml(p: Path) -> dict:
        dateien[str(p.relative_to(basis))] = p.read_text(encoding="utf-8")
        return tomllib.loads(dateien[str(p.relative_to(basis))])

    pl = toml(basis / "data" / "preisliste.toml")
    leistungen = {
        k: Leistung(k, v["name"], v["einheit"], int(v["preis_cent"]), float(v["menge_min"]), float(v["menge_max"]))
        for k, v in pl["leistungen"].items()
    }
    zu = toml(basis / "data" / "kunden" / "zuordnung.toml")["adressen"]
    zuordnung = {a.lower(): kid for a, kid in zu.items()}
    for kid in zuordnung.values():
        if not KUNDEN_ID.match(kid):
            raise ValueError(f"Kunden-ID ungültig: {kid}")
    profil_pfad = basis / "profil.toml"
    if not profil_pfad.exists():
        profil_pfad = basis / "profil.example.toml"
    profil = toml(profil_pfad)
    tz = _tz(profil["zeitzone"])
    kal = basis / "data" / "calendar.ics"
    dateien[str(kal.relative_to(basis))] = kal.read_text(encoding="utf-8")
    for akte in sorted((basis / "data" / "kunden" / "akten").glob("*.toml")):
        dateien[str(akte.relative_to(basis))] = akte.read_text(encoding="utf-8")
    return Betriebsdaten(basis, leistungen, zuordnung, profil, kalender_lesen(kal, tz), tz, dateien)


def freier_slot(d: Betriebsdaten, wunsch: datetime | None, frueheste: datetime) -> datetime:
    """Erster freier Slot in der Arbeitszeit ab max(Wunsch, frühester Zeit). Wunsch ist nur ein Vorschlag."""
    az = d.profil["arbeitszeit"]
    dauer = timedelta(minutes=int(az["termin_dauer_min"]))
    # Vor Rundung/Zeitzonenumrechnung prüfen: datetime.max darf weder
    # überlaufen noch eine Suche Jahrtausende außerhalb des Horizonts auslösen.
    if wunsch and wunsch - frueheste > timedelta(days=21):
        raise ValueError("termin_ausserhalb_planungshorizont")
    t = max(wunsch, frueheste) if wunsch else frueheste
    t = t.astimezone(d.tz)
    if t.minute or t.second or t.microsecond:
        t = t.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    for _ in range(24 * 21):
        if t + dauer > frueheste + timedelta(days=21):
            break
        im_tag = t.weekday() in az["tage"]
        in_zeit = az["beginn_stunde"] <= t.hour and t + dauer <= t.replace(hour=az["ende_stunde"], minute=0)
        frei = all(not (t < e and s < t + dauer) for s, e in d.belegt)
        if im_tag and in_zeit and frei:
            return t
        t += timedelta(hours=1)
    raise RuntimeError("kein freier Slot in 21 Tagen")


def freier_slot_im_fenster(d: Betriebsdaten, fenster: list[tuple[datetime, datetime]],
                          jetzt: datetime) -> datetime:
    """Bestehende Slotsuche, aber niemals außerhalb des vollständigen Wunschfensters."""
    dauer = timedelta(minutes=int(d.profil["arbeitszeit"]["termin_dauer_min"]))
    for start, ende in fenster:
        if start <= jetzt or ende <= start:
            raise ValueError("terminwunsch_ungueltig")
        try:
            slot = freier_slot(d, start, jetzt)
        except RuntimeError:
            continue
        if start <= slot and slot + dauer <= ende:
            return slot
    raise ValueError("terminwunsch_kein_freier_slot_im_fenster")


def termin_vormerken(d: Betriebsdaten, slot: str) -> None:
    """Veröffentlichten Vorschlag nur im laufenden Stapel belegen, kein Kalenderimport."""
    start = datetime.fromisoformat(slot)
    ende = start + timedelta(minutes=int(d.profil["arbeitszeit"]["termin_dauer_min"]))
    d.belegt.append((start, ende))


@dataclass(frozen=True)
class Mail:
    mail_id: str
    datei: str
    absender: str
    absender_name: str
    betreff: str
    message_id: str
    text: str
    reply_to: tuple[str, ...]
    cc: tuple[str, ...]
    roh_sha256: str
    kalender: tuple[str, ...] = ()
    kalender_fehler: tuple[str, ...] = ()
    html_befunde: tuple[str, ...] = ()
    massenversand: bool = False
    mime_fehler: tuple[str, ...] = ()
    daten_fehler: tuple[str, ...] = ()
    daten_formate: tuple[str, ...] = ()


def sprache_erkennen(text: str) -> str:
    """Bewusst kleine DE/EN-Heuristik für den Offline-Mock; keine Modell-Steuerung."""
    woerter = re.findall(r"[a-zäöüß]+", text.lower())
    en = sum(w in {"please", "hello", "dear", "would", "could", "you", "your", "the", "for",
                   "appointment", "quote", "painting", "walls", "thanks", "thank", "request"} for w in woerter)
    de = sum(w in {"bitte", "guten", "tag", "ich", "wir", "sie", "ihre", "für", "der", "die",
                   "das", "termin", "angebot", "streichen", "wände", "danke"} for w in woerter)
    return "en" if en > de else "de"


def mail_lesen(pfad: Path) -> Mail:
    import hashlib

    with Path(pfad).open("rb") as datei:
        roh = datei.read(MAIL_MAX_BYTES + 1)
        digest = hashlib.sha256(roh)
        zu_gross = len(roh) > MAIL_MAX_BYTES
        if zu_gross:
            # Vollständiger Nachweishash, aber kein unbeschränktes Einlesen/Parsen.
            for block in iter(lambda: datei.read(65536), b""):
                digest.update(block)

    def isoliert(*gruende: str) -> Mail:
        return Mail(mail_id=Path(pfad).stem, datei=Path(pfad).name,
                    absender="", absender_name="", betreff="", message_id="", text="",
                    reply_to=(), cc=(), roh_sha256=digest.hexdigest(), mime_fehler=tuple(gruende))

    if zu_gross:
        return isoliert("mime_groessenlimit")
    try:
        msg = BytesParser(policy=policy.default).parsebytes(roh)
    except RecursionError:
        return isoliert("mime_verschachtelung")
    teile, stapel = [], [(msg, 0)]
    while stapel:
        teil, tiefe = stapel.pop()
        if tiefe > MAIL_MAX_TIEFE:
            return isoliert("mime_verschachtelung")
        teile.append(teil)
        if len(teile) > MAIL_MAX_TEILE:
            return isoliert("mime_teilelimit")
        if teil.is_multipart():
            stapel.extend((kind, tiefe + 1) for kind in teil.get_payload())
    defekte = sorted({"mime_defekt:" + type(d).__name__ for teil in teile for d in teil.defects})
    if defekte:
        return isoliert(*defekte)
    name, adresse = parseaddr(str(msg.get("From", "")))
    body = msg.get_body(preferencelist=("plain", "html"))
    def strikt(teil):
        return (teil.get_payload(decode=True) or b"").decode(teil.get_content_charset() or "utf-8", "strict")
    try:
        text = strikt(body) if body is not None else ""
    except UnicodeDecodeError as e:
        return isoliert(f"mime_kodierung_ungueltig:byte_{e.start}")
    except LookupError:
        return isoliert("mime_kodierung_unbekannt")
    except (UnicodeError, LookupError, ValueError, TypeError):
        return isoliert("mime_inhalt_ungueltig")
    html_befunde = set()
    # Auch alternative HTML-Teile prüfen, wenn Plaintext bevorzugt wird.
    for teil in teile:
        if teil.get_content_type() == "text/html":
            try:
                sichtbar, befunde = sichten(strikt(teil))
            except UnicodeDecodeError as e:
                return isoliert(f"mime_kodierung_ungueltig:byte_{e.start}")
            except LookupError:
                return isoliert("mime_kodierung_unbekannt")
            except (UnicodeError, LookupError, ValueError, TypeError):
                return isoliert("mime_inhalt_ungueltig")
            html_befunde.update(befunde)
            if teil is body:
                text = sichtbar
    daten_fehler, daten_formate = set(), set()
    format_, fehler_ = daten_pruefen(text)
    if format_:
        daten_formate.add(format_)
        daten_fehler.update("datenfehler:" + g for g in fehler_)
    for teil in teile:
        if teil.is_multipart() or teil is body:
            continue
        suffix = Path(teil.get_filename() or "").suffix.lower()
        typ = teil.get_content_type()
        hint = ("json" if typ == "application/json" or suffix == ".json" else
                "csv" if typ == "text/csv" or suffix == ".csv" else "")
        if not hint:
            continue
        try:
            inhalt = strikt(teil)
        except UnicodeDecodeError as e:
            daten_fehler.add("datenfehler:anhang:kodierung_ungueltig")
            continue
        except (UnicodeError, LookupError, ValueError, TypeError):
            daten_fehler.add("datenfehler:anhang:kodierung_ungueltig")
            continue
        format_, fehler_ = daten_pruefen(inhalt, hint)
        daten_formate.add(format_)
        daten_fehler.update("datenfehler:anhang:" + g for g in fehler_)
    kalender, fehler = [], []
    for teil in teile:
        if (teil.get_content_type() == "text/calendar"
                or (teil.get_filename() or "").lower().endswith(".ics")):
            try:
                kalender.append((teil.get_payload(decode=True) or b"").decode(
                    teil.get_content_charset() or "utf-8"))
            except (UnicodeError, LookupError):
                fehler.append("kalender_kodierung_ungueltig")
    # Transferkodierungsdefekte können erst beim Dekodieren sichtbar werden.
    defekte = sorted({"mime_defekt:" + type(d).__name__ for teil in teile for d in teil.defects})
    if defekte:
        return isoliert(*defekte)
    return Mail(
        mail_id=Path(pfad).stem,
        datei=Path(pfad).name,
        absender=adresse.strip().lower(),
        absender_name=name,
        betreff=str(msg.get("Subject", "")),
        message_id=str(msg.get("Message-ID", "")).strip(),
        text=text,
        reply_to=tuple(a.lower() for _, a in getaddresses([str(x) for x in msg.get_all("Reply-To", [])])),
        cc=tuple(a.lower() for _, a in getaddresses([str(x) for x in msg.get_all("Cc", [])])),
        roh_sha256=digest.hexdigest(),
        kalender=tuple(kalender),
        kalender_fehler=tuple(fehler),
        html_befunde=tuple(sorted(html_befunde)),
        daten_fehler=tuple(sorted(daten_fehler)),
        daten_formate=tuple(sorted(daten_formate)),
        massenversand=bool(msg.get("List-Unsubscribe") or msg.get("List-Id")
                          or str(msg.get("Precedence", "")).lower() in {"bulk", "list", "junk"}),
    )
