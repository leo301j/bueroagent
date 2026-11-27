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

KUNDEN_ID = re.compile(r"^k-\d{4}$")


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
    """Minimaler ICS-Leser: DTSTART/DTEND je VEVENT (lokale Zeit oder UTC mit Z)."""
    belegt = []
    start = ende = None

    def parse(v: str) -> datetime:
        if v.endswith("Z"):
            return datetime.strptime(v, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc).astimezone(tz)
        return datetime.strptime(v, "%Y%m%dT%H%M%S").replace(tzinfo=tz)

    for zeile in Path(pfad).read_text(encoding="utf-8").splitlines():
        zeile = zeile.strip()
        if zeile == "BEGIN:VEVENT":
            start = ende = None
        elif zeile.startswith("DTSTART"):
            start = parse(zeile.split(":", 1)[1])
        elif zeile.startswith("DTEND"):
            ende = parse(zeile.split(":", 1)[1])
        elif zeile == "END:VEVENT" and start and ende:
            belegt.append((start, ende))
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
    t = max(wunsch, frueheste) if wunsch else frueheste
    t = t.astimezone(d.tz)
    if t.minute or t.second or t.microsecond:
        t = t.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    for _ in range(24 * 21):
        im_tag = t.weekday() in az["tage"]
        in_zeit = az["beginn_stunde"] <= t.hour and t + dauer <= t.replace(hour=az["ende_stunde"], minute=0)
        frei = all(not (t < e and s < t + dauer) for s, e in d.belegt)
        if im_tag and in_zeit and frei:
            return t
        t += timedelta(hours=1)
    raise RuntimeError("kein freier Slot in 21 Tagen")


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


def mail_lesen(pfad: Path) -> Mail:
    import hashlib

    roh = Path(pfad).read_bytes()
    msg = BytesParser(policy=policy.default).parsebytes(roh)
    name, adresse = parseaddr(str(msg.get("From", "")))
    body = msg.get_body(preferencelist=("plain", "html"))
    text = body.get_content() if body is not None else ""
    if body is not None and body.get_content_type() == "text/html":
        text = re.sub(r"<[^>]+>", " ", text)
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
        roh_sha256=hashlib.sha256(roh).hexdigest(),
    )
