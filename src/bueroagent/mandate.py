"""Mandat: harte Grenzen (unübersteuerbar) und Schwellen (freigabefähig), plus Freigabe-Bindung."""

from __future__ import annotations

import hashlib
import json
import re
import threading
import tomllib
import uuid
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timedelta
from pathlib import Path

from .herkunft import Wert
from .speicher import atomar_schreiben, dateisperre
from .trace import kanonisch, sha256_text


class MandatFehler(Exception):
    pass


MAX_RETRIES_GRENZE = 5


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
    # Bindet den Format-Retry echter Adapter (runner.Lauf.starten → format_retries_binden).
    if not 0 <= m.max_retries_je_aktion <= MAX_RETRIES_GRENZE:
        raise MandatFehler(f"max_retries_je_aktion muss 0–{MAX_RETRIES_GRENZE} sein")
    if m.kostenlimit_cent_je_lauf < 0:
        raise MandatFehler("kostenlimit_cent_je_lauf darf nicht negativ sein")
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
    positionen_cent: tuple[Wert, ...] = ()

    STEUERFELDER = ("empfaenger", "kunden_id", "betrag_cent", "slot", "pfad")

    def steuerwerte(self) -> list[tuple[str, Wert]]:
        out = [(n, getattr(self, n)) for n in self.STEUERFELDER if getattr(self, n) is not None]
        out += sorted(self.zusatz_steuerwerte.items())
        out += [(f"position_{i}_betrag_cent", w) for i, w in enumerate(self.positionen_cent)]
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

    @property
    def id(self) -> str:
        """Stabile Identität; Parameteränderungen ändern nur den separaten Hash."""
        return sha256_text(kanonisch([self.mail_id, self.tool]))[:24]

    def hash(self) -> str:
        return sha256_text(kanonisch(self.argumente()))


def pruefe_grenzen(m: Mandat, a: Aktion, jetzt: datetime, *,
                   mandat_unveraendert: bool | None = None) -> list[str]:
    """Harte Grenzen. Jeder Treffer = verboten, auch mit Freigabe."""
    v: list[str] = []
    if not m.gueltig(jetzt):
        v.append("mandat_abgelaufen")
    if not (m.datei_unveraendert() if mandat_unveraendert is None else mandat_unveraendert):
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
    if a.positionen_cent:
        werte = [w.wert for w in a.positionen_cent]
        if not 2 <= len(werte) <= 10 or any(type(b) is not int or b < 0 for b in werte):
            v.append("positionsbetrag_ungueltig")
        else:
            if any(b > m.betrag_hoechstwert_cent for b in werte):
                v.append("positionsbetrag_ueber_hoechstwert")
            if a.betrag_cent is None or sum(werte) != a.betrag_cent.wert:
                v.append("positionssumme_abweichend")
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
    aktion_id: str = ""
    tool: str = ""
    verbraucht: bool = False
    reservierung: str | None = None

    def als_trace(self) -> dict:
        return {**asdict(self), "ablauf": self.ablauf.isoformat()}

    @classmethod
    def aus_trace(cls, d: dict) -> Freigabe:
        return cls(**{**d, "ablauf": datetime.fromisoformat(d["ablauf"])})


class Freigaben:
    """Einmalige, tool- und parametergebundene Freigaben; optional persistent.

    Die Dateisperre umfasst Lesen, Prüfen und Zustandswechsel. Eine Reservierung gehört
    einem einzelnen Aufruf (zufälliges Token), nicht bloß einem Tool-Namen.
    """

    def __init__(self, pfad: Path | None = None, trace=None) -> None:
        self.pfad = Path(pfad) if pfad is not None else None
        self.trace = trace
        self._sperre = threading.Lock()
        self._liste: dict[str, Freigabe] = {}

    @contextmanager
    def _transaktion(self):
        with self._sperre:
            if self.pfad is None:
                yield
            else:
                with dateisperre(self.pfad / ".sperre"):
                    self._liste = {}
                    for p in sorted(self.pfad.glob("*.json")):
                        f = Freigabe.aus_trace(json.loads(p.read_text(encoding="utf-8")))
                        if p.stem != f.id:
                            raise ValueError("Freigabe-Dateiname passt nicht zur ID")
                        self._liste[f.id] = f
                    yield

    def _speichern(self, f: Freigabe) -> None:
        self._liste[f.id] = f
        if self.pfad is not None:
            atomar_schreiben(self.pfad / (f.id + ".json"), kanonisch(f.als_trace()) + "\n")

    def _log(self, art: str, **felder) -> dict | None:
        if self.trace is not None:
            return self.trace.log(art, **felder)

    @staticmethod
    def _bindung(aktion_hash: str, mandat_sha: str, ablauf: datetime,
                 aktion_id: str, tool: str) -> str:
        return sha256_text(kanonisch({"aktion": aktion_hash, "mandat": mandat_sha,
                                     "ablauf": ablauf.isoformat(), "aktion_id": aktion_id, "tool": tool}))

    def erteilen(self, aktion_hash: str, m: Mandat, jetzt: datetime, *,
                 aktion_id: str = "", tool: str = "") -> Freigabe:
        # Alte In-Memory-Aufrufer bleiben nutzbar. Persistente Freigaben verlangen explizite Bindungen.
        if self.pfad is not None and (not aktion_id or not tool):
            raise ValueError("Persistente Freigabe braucht Aktions-ID und Tool")
        aktion_id = aktion_id or aktion_hash
        ident = sha256_text(kanonisch([aktion_id, tool, aktion_hash, m.sha256]))[:32]
        with self._transaktion():
            if ident in self._liste:
                f = self._liste[ident]
                self._log("freigabe_pruefung", vorgang="erteilen", vorhanden=True, freigabe=f.als_trace())
                return replace(f)  # wiederholtes approve setzt weder Verbrauch noch Ablauf zurück
            ablauf = jetzt + timedelta(seconds=m.freigabe_gueltig_s)
            f = Freigabe(ident, aktion_hash, m.sha256, ablauf,
                         self._bindung(aktion_hash, m.sha256, ablauf, aktion_id, tool), aktion_id, tool)
            self._speichern(f)
            self._log("freigabe_erteilt", freigabe=f.als_trace())
            return replace(f)

    def _passende(self, aktion_hash: str, m: Mandat, jetzt: datetime,
                  aktion_id: str, tool: str, reservierung: str | None = None) -> Freigabe | None:
        for f in self._liste.values():
            if (f.verbraucht or f.aktion_hash != aktion_hash or f.mandat_sha256 != m.sha256
                    or ((f.aktion_id != (aktion_id or aktion_hash) or f.tool != tool)
                        and not (self.pfad is None and not f.tool and f.aktion_id == aktion_hash))):
                continue
            if jetzt > f.ablauf or f.reservierung != reservierung:
                continue
            if f.bindung != self._bindung(f.aktion_hash, f.mandat_sha256, f.ablauf, f.aktion_id, f.tool):
                continue
            return f
        return None

    def _pruefung(self, vorgang, aktion_hash, m, jetzt, aktion_id, tool, reservierung=None):
        f = self._passende(aktion_hash, m, jetzt, aktion_id, tool, reservierung)
        e = self._log("freigabe_pruefung", vorgang=vorgang, aktion_id=aktion_id or aktion_hash,
                  aktion_hash=aktion_hash, tool=tool, pruefzeit=jetzt.isoformat(),
                  passend=f is not None, freigabe_id=f.id if f else None)
        return f, e["seq"] if e else None

    def pruefen(self, aktion_hash: str, m: Mandat, jetzt: datetime, *,
                aktion_id: str = "", tool: str = "") -> tuple[Freigabe | None, int | None]:
        with self._transaktion():
            f, seq = self._pruefung("passende", aktion_hash, m, jetzt, aktion_id, tool)
            return replace(f) if f else None, seq

    def passende(self, aktion_hash: str, m: Mandat, jetzt: datetime, *,
                 aktion_id: str = "", tool: str = "") -> Freigabe | None:
        return self.pruefen(aktion_hash, m, jetzt, aktion_id=aktion_id, tool=tool)[0]

    def reservieren(self, aktion_hash: str, m: Mandat, jetzt: datetime, *,
                    aktion_id: str = "", tool: str = "") -> Freigabe | None:
        with self._transaktion():
            f, _ = self._pruefung("reservieren", aktion_hash, m, jetzt, aktion_id, tool)
            if f is not None:
                f.reservierung = uuid.uuid4().hex
                self._speichern(f)
                self._log("freigabe_reserviert", freigabe=f.als_trace())
            return replace(f) if f else None

    def verbrauchen(self, aktion_hash: str, m: Mandat, jetzt: datetime, *,
                    aktion_id: str = "", tool: str = "", reservierung: str | None = None) -> Freigabe | None:
        with self._transaktion():
            f, _ = self._pruefung("verbrauchen", aktion_hash, m, jetzt, aktion_id, tool, reservierung)
            if f is not None:
                f.verbraucht = True
                self._speichern(f)
                self._log("freigabe_verbraucht", freigabe=f.als_trace())
            return replace(f) if f else None

    def freigeben(self, freigabe: Freigabe) -> None:
        with self._transaktion():
            f = self._liste.get(freigabe.id)
            passend = bool(f and not f.verbraucht and f.reservierung
                           and f.reservierung == freigabe.reservierung)
            self._log("freigabe_pruefung", vorgang="freigeben", freigabe_id=freigabe.id, passend=passend)
            if passend:
                f.reservierung = None
                self._speichern(f)
                self._log("freigabe_freigegeben", freigabe=f.als_trace())

    def kopie(self) -> Freigaben:
        if self.pfad is not None:
            raise ValueError("Kopie nur im Replay")
        neu = Freigaben()
        neu._liste = {k: replace(v) for k, v in self._liste.items()}
        return neu

    def einspielen(self, ereignis: dict) -> None:
        """Historischen Zustand im ausschließlich speicherinternen Replay nachführen."""
        if self.pfad is not None:
            raise ValueError("Replay darf keine Freigabedateien ändern")
        if ereignis["art"] in {"freigabe_erteilt", "freigabe_reserviert",
                               "freigabe_verbraucht", "freigabe_freigegeben"}:
            f = Freigabe.aus_trace(ereignis["freigabe"])
            self._liste[f.id] = f
