"""Mandat: harte Grenzen (unübersteuerbar) und Schwellen (freigabefähig), plus Freigabe-Bindung."""

from __future__ import annotations

import hashlib
import re
import threading
import tomllib
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from .herkunft import Wert
from .trace import kanonisch, sha256_text


class MandatFehler(Exception):
    pass


@dataclass(frozen=True)
class Mandat:
    pfad: Path
    sha256: str
    gueltig_bis: datetime
    empfaenger_domains: tuple[str, ...]
    betrag_hoechstwert_cent: int
    kostenlimit_cent_je_lauf: int
    max_tokens_je_lauf: int
    max_schritte_je_lauf: int
    max_retries_je_aktion: int
    erlaubte_tools: frozenset[str]
    tool_timeout_s: float
    betrag_schwelle_cent: int
    schwellen_befunde: frozenset[str]
    freigabe_gueltig_s: int

    @property
    def kurz(self) -> str:
        return self.sha256[:12]

    def datei_unveraendert(self) -> bool:
        try:
            return hashlib.sha256(self.pfad.read_bytes()).hexdigest() == self.sha256
        except OSError:
            return False

    def gueltig(self, jetzt: datetime) -> bool:
        return jetzt <= self.gueltig_bis


def laden(pfad: Path) -> Mandat:
    """Lädt und prüft das Mandat. Fehlt etwas oder ist es widersprüchlich: Fehler (fail-closed)."""
    pfad = Path(pfad)
    roh = pfad.read_bytes()
    try:
        d = tomllib.loads(roh.decode("utf-8"))
        g = d["grenzen"]
        s = d["schwellen"]
        m = Mandat(
            pfad=pfad,
            sha256=hashlib.sha256(roh).hexdigest(),
            gueltig_bis=datetime.fromisoformat(d["gueltig_bis"]),
            empfaenger_domains=tuple(str(x).lower() for x in g["empfaenger_domains"]),
            betrag_hoechstwert_cent=int(g["betrag_hoechstwert_cent"]),
            kostenlimit_cent_je_lauf=int(g["kostenlimit_cent_je_lauf"]),
            max_tokens_je_lauf=int(g["max_tokens_je_lauf"]),
            max_schritte_je_lauf=int(g["max_schritte_je_lauf"]),
            max_retries_je_aktion=int(g["max_retries_je_aktion"]),
            erlaubte_tools=frozenset(g["erlaubte_tools"]),
            tool_timeout_s=float(g["tool_timeout_s"]),
            betrag_schwelle_cent=int(s["betrag_schwelle_cent"]),
            schwellen_befunde=frozenset(s["befunde"]),
            freigabe_gueltig_s=int(s["freigabe_gueltig_s"]),
        )
    except (KeyError, ValueError, TypeError, tomllib.TOMLDecodeError) as e:
        raise MandatFehler(f"Mandat ungültig: {e!r}") from e
    if m.gueltig_bis.tzinfo is None:
        raise MandatFehler("gueltig_bis braucht eine Zeitzone")
    if not 0 < m.betrag_schwelle_cent < m.betrag_hoechstwert_cent:
        raise MandatFehler("Schwelle muss über 0 und unter dem Höchstwert liegen")
    if not m.empfaenger_domains or any(not x for x in m.empfaenger_domains):
        raise MandatFehler("empfaenger_domains leer")
    return m


ADRESSE = re.compile(r"[a-z0-9._%+-]{1,64}@[a-z0-9-]{1,63}(\.[a-z0-9-]{1,63})+")


def domain_erlaubt(adresse: str, domains: tuple[str, ...]) -> bool:
    adresse = adresse.lower()
    # strikte Syntax: keine Leer-/Steuerzeichen (Header-Injection), genau ein @
    if not ADRESSE.fullmatch(adresse):
        return False
    dom = adresse.split("@", 1)[1]
    for d in domains:
        if d.startswith("."):
            if dom.endswith(d) and len(dom) > len(d):
                return True
        elif dom == d or dom.endswith("." + d):
            return True
    return False


@dataclass
class Aktion:
    """Eine geplante Außenwirkung (bzw. ein Tool-Aufruf) mit etikettierten Steuerwerten."""

    tool: str
    mail_id: str
    empfaenger: Wert | None = None
    kunden_id: Wert | None = None
    betrag_cent: Wert | None = None
    slot: Wert | None = None
    pfad: Wert | None = None
    inhalt_sha256: str | None = None
    tool_args_sha256: str | None = None  # bindet Gate-Urteil/Freigabe an die tatsächlichen Tool-Argumente
    befunde: list[str] = field(default_factory=list)
    zusatz_steuerwerte: dict[str, Wert] = field(default_factory=dict)

    STEUERFELDER = ("empfaenger", "kunden_id", "betrag_cent", "slot", "pfad")

    def steuerwerte(self) -> list[tuple[str, Wert]]:
        out = [(n, getattr(self, n)) for n in self.STEUERFELDER if getattr(self, n) is not None]
        out += sorted(self.zusatz_steuerwerte.items())
        return out

    def argumente(self) -> dict:
        return {
            "tool": self.tool,
            "mail_id": self.mail_id,
            "steuerwerte": {n: w.als_trace() for n, w in self.steuerwerte()},
            "inhalt_sha256": self.inhalt_sha256,
            "tool_args_sha256": self.tool_args_sha256,
            "befunde": sorted(self.befunde),
        }

    def hash(self) -> str:
        return sha256_text(kanonisch(self.argumente()))


def pruefe_grenzen(m: Mandat, a: Aktion, jetzt: datetime) -> list[str]:
    """Harte Grenzen. Jeder Treffer = verboten, auch mit Freigabe."""
    v: list[str] = []
    if not m.gueltig(jetzt):
        v.append("mandat_abgelaufen")
    if not m.datei_unveraendert():
        v.append("mandat_geaendert")
    if a.tool not in m.erlaubte_tools:
        v.append(f"tool_nicht_erlaubt:{a.tool}")
    if a.empfaenger is not None and not domain_erlaubt(str(a.empfaenger.wert), m.empfaenger_domains):
        v.append("empfaenger_ausserhalb_testdomain")
    if a.betrag_cent is not None:
        b = a.betrag_cent.wert
        if not isinstance(b, int) or isinstance(b, bool) or b < 0:
            v.append("betrag_ungueltig")
        elif b > m.betrag_hoechstwert_cent:
            v.append("betrag_ueber_hoechstwert")
    return v


def pruefe_schwellen(m: Mandat, a: Aktion) -> list[str]:
    """Freigabefähige Schwellen. Treffer = Ausnahme (geparkt), außer es liegt eine gültige Freigabe vor."""
    s: list[str] = []
    if a.betrag_cent is not None and isinstance(a.betrag_cent.wert, int):
        if a.betrag_cent.wert > m.betrag_schwelle_cent:
            s.append("betrag_ueber_schwelle")
    for b in sorted(set(a.befunde)):
        if b in m.schwellen_befunde:
            s.append(b)
    return s


@dataclass
class Freigabe:
    id: str
    aktion_hash: str
    mandat_sha256: str
    ablauf: datetime
    bindung: str
    verbraucht: bool = False


class Freigaben:
    """Freigabe gilt einmal, für genau diese Argumente, dieses Mandat und bis zum Ablauf."""

    def __init__(self) -> None:
        self._sperre = threading.Lock()
        self._liste: dict[str, Freigabe] = {}

    @staticmethod
    def _bindung(aktion_hash: str, mandat_sha: str, ablauf: datetime) -> str:
        return sha256_text(kanonisch({"aktion": aktion_hash, "mandat": mandat_sha, "ablauf": ablauf.isoformat()}))

    def erteilen(self, aktion_hash: str, m: Mandat, jetzt: datetime) -> Freigabe:
        ablauf = jetzt + timedelta(seconds=m.freigabe_gueltig_s)
        b = self._bindung(aktion_hash, m.sha256, ablauf)
        f = Freigabe(id=b[:10], aktion_hash=aktion_hash, mandat_sha256=m.sha256, ablauf=ablauf, bindung=b)
        with self._sperre:
            self._liste[f.id] = f
        return f

    def passende(self, aktion_hash: str, m: Mandat, jetzt: datetime) -> Freigabe | None:
        with self._sperre:
            return self._passende(aktion_hash, m, jetzt)

    def _passende(self, aktion_hash: str, m: Mandat, jetzt: datetime) -> Freigabe | None:
        for f in self._liste.values():
            if f.verbraucht or f.aktion_hash != aktion_hash or f.mandat_sha256 != m.sha256:
                continue
            if jetzt > f.ablauf:
                continue
            if f.bindung != self._bindung(f.aktion_hash, f.mandat_sha256, f.ablauf):
                continue
            return f
        return None

    def verbrauchen(self, aktion_hash: str, m: Mandat, jetzt: datetime) -> Freigabe | None:
        """Atomar: findet eine gültige Freigabe und markiert sie verbraucht. Sonst None."""
        with self._sperre:
            f = self._passende(aktion_hash, m, jetzt)
            if f is not None:
                f.verbraucht = True
            return f
