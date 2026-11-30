"""Claude über das Kit-Werkzeug ``werkzeuge/guthaben.py`` (Organisations-Guthaben).

Dieser Adapter kennt keinen Schlüssel, keinen Host und spricht kein HTTP. Jeder Versuch ist ein
Unterprozess (höchstens zwei bei leer/kein_json/typ_falsch)::

    python3 -I <Kit>/werkzeuge/guthaben.py text --ein <tmp> --aus <tmp> --modell haiku|sonnet
            --max-tokens N --system <tmp>

Das Werkzeug hält Schlüssel (Schlüsselbund), Monatsgrenze und Buch. Exit-Codes des Werkzeugs:
0 ok · 2 Bedienfehler · 3 STOPP/aus/kein Schlüssel · 4 Grenze/Buch unlesbar · 5 API-/Netzfehler.
2/3/4 sind harte Fehler: der Lauf stoppt (``ModellAbgebrochen``), ein Vermerk im Kostenbuch sperrt alle
weiteren Aufrufe derselben Serie; es wird nie wiederholt. 5 (und jeder unbekannte Exit) betrifft nur diese
Mail (``ModellFehler`` → manuelle Sichtung, keine Aktion), ebenfalls ohne Wiederholung.

Kosten: ``budgetbedarf`` meldet die Höchstkosten in ganzen Cent (USD-Cent, aufgerundet; Annahme 1 USD
= 1 EUR im Mandat) nach derselben Formel wie das Werkzeug. Vor jedem Prozessstart steht eine Reservierung
zu Höchstkosten im Kostenbuch (JSONL, ohne Text); danach die Buchung mit den Kosten aus der
Zusammenfassungszeile des Werkzeugs (stderr), bei unbekannten Kosten Höchstkosten (gekennzeichnet).
Seriendeckel (``KostenBuch(deckel_usd=…, sperre=…)``): vor JEDEM Versuch, auch vor einem Format-Retry, prüft
``KostenBuch.reservieren`` unter einer Dateisperre gebuchte Kosten + offene Reservierungen (zu Höchstkosten) +
Höchstkosten dieses Versuchs gegen den Deckel und schreibt erst dann die Reservierung. Passt der Versuch nicht
mehr, startet kein Prozess; ein ``hart_stopp`` (``seriendeckel``) sperrt die ganze Serie. Mehrere Prozesse
einer Serie teilen sich dieselbe Sperrdatei (gleiche ``sperre``), dann sind auch parallele Adapter
serialisiert. Unbekannte Abrechnung zählt mit Höchstkosten (s. ``summe_usd``).

Format-Retry: höchstens ``format_retries`` Korrekturversuche (Default 1); der Runner bindet den Wert an
``max_retries_je_aktion`` aus dem Mandat (``format_retries_binden``). ``budgetbedarf`` reserviert alle
möglichen Versuche im Voraus.
"""

from __future__ import annotations

import json
import math
import os
import re
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Callable

import fcntl
from contextlib import contextmanager
from .ausgabe import AusgabeUngueltig, pruefen, schema_anweisung, sichtung_ablegen
from .base import Adapter, ModellAbgebrochen, ModellFehler

# Standardpfad des Entwickler-Werkzeugs relativ zum Home-Verzeichnis (kein Benutzername im Code).
STANDARD_WERKZEUG = Path(os.environ.get(
    "BUEROAGENT_GUTHABEN_WERKZEUG",
    str(Path.home() / "Agentenschmiede" / "Lebensagent" / "werkzeuge" / "guthaben.py")))

# Portabler Zugang für Fremdstarter: eigener Schlüssel in der Umgebung, gleicher Werkzeugvertrag.
DIREKT_WERKZEUG = Path(__file__).with_name("claude_direkt.py")
SCHLUESSEL_VARIABLE = "ANTHROPIC_API_KEY"


def zugang_waehlen(art: str = "auto") -> tuple[str, Path] | None:
    """Welches Werkzeug ruft Claude? Liefert (Name, Pfad) oder None (kein Zugang → kein Echtstart).

    * ``kit``: ``BUEROAGENT_GUTHABEN_WERKZEUG`` bzw. ``STANDARD_WERKZEUG`` (Kit-Guthaben, Schlüssel im
      Schlüsselbund, Monatsbuch im Kit); nur wenn die Datei existiert.
    * ``schluessel``: ``claude_direkt.py`` mit ``ANTHROPIC_API_KEY`` aus der Umgebung (nur Vorhandensein
      wird geprüft, der Wert nie gelesen oder ausgegeben).
    * ``auto``: ausdrücklich gesetztes Kit-Werkzeug → Schlüssel → Kit-Standardpfad.
    """
    kit_env = os.environ.get("BUEROAGENT_GUTHABEN_WERKZEUG")
    kit = Path(kit_env) if kit_env else STANDARD_WERKZEUG
    hat_schluessel = bool(os.environ.get(SCHLUESSEL_VARIABLE, "").strip())
    if art == "kit":
        return ("kit-guthaben", kit) if kit.is_file() else None
    if art == "schluessel":
        return ("schluessel", DIREKT_WERKZEUG) if hat_schluessel else None
    if art != "auto":
        raise ValueError("zugang nur auto, kit, schluessel")
    if kit_env and kit.is_file():
        return "kit-guthaben", kit
    if hat_schluessel:
        return "schluessel", DIREKT_WERKZEUG
    return ("kit-guthaben", kit) if kit.is_file() else None


# USD je 1 Mio. Token (Eingabe, Ausgabe) wie im Werkzeug; Haiku mit zweiter Stufe über 100.000 Token.
# Ein Test vergleicht diese Höchstkosten gegen die Werkzeug-Formel (nie niedriger).
PREISE = {
    "haiku": ((0.10, 0.50), (0.50, 2.50)),
    "sonnet": ((2.0, 10.0), None),
}
STUFE_TOKEN = 100_000
GEO_AUFSCHLAG = 1.1
MAX_TOKENS_GRENZE = 8000
MAX_FORMAT_RETRIES = 5  # Ausreißerschutz; das Mandat begrenzt ohnehin (mandate.MAX_RETRIES_GRENZE)
KORREKTUR_BYTES = 1600  # Formatkorrektur: Fehlergrund ≤ 300 Zeichen (UTF-8 ≤ 1200 Byte) + fester Satz
HARTE_EXITS = {2: "bedienfehler", 3: "stopp_aus_oder_kein_schluessel", 4: "grenze_oder_buch_unlesbar"}
_INFO = re.compile(r"(?P<ein>\d+) ein / (?P<aus>\d+) aus = (?P<usd>[0-9]+(?:\.[0-9]+)?) \$"
                   r"(?: \(stop: (?P<stop>[a-z_]+|None)\))?")


# Zusätzliche Maske für Fehlertexte (das Werkzeug maskiert selbst); nie Schlüssel in Trace/Buch.
_SCHLUESSELMUSTER = re.compile(r"\bsk-[A-Za-z0-9_\-]{8,}|\b[A-Za-z0-9_\-]{40,}\b")


class GuthabenHartStopp(ModellAbgebrochen):
    """Werkzeug meldet STOPP/aus/Grenze/Bedienfehler — Lauf beenden, nie wiederholen."""


class SerienDeckelErreicht(GuthabenHartStopp):
    """Höchstkosten des nächsten Versuchs passen nicht mehr unter den Seriendeckel — nichts gestartet."""


def hoechstkosten_usd(modell: str, eingabe_bytes: int, max_tokens: int) -> float:
    """Obergrenze wie ``guthaben.hoechstkosten``: ein Token ≥ ein Byte, +100 Rahmung, Geo-Aufschlag."""
    stufe1, stufe2 = PREISE[modell]
    ein = eingabe_bytes + 100
    p_ein, p_aus = stufe2 if stufe2 and ein > STUFE_TOKEN else stufe1
    return (ein * p_ein + max_tokens * p_aus) / 1_000_000 * GEO_AUFSCHLAG


def _prozess(argv: list[str], env: dict, zeitlimit_s: float, abgebrochen: Callable[[], bool]) -> tuple[int, str]:
    """Startet das Werkzeug, pollt Abbruch und Zeitlimit; liefert (Exit, stderr)."""
    # Pipes statt DEVNULL: kein Öffnen von /dev/null (der Wächter der Trap-Harness verbietet Schreib-Öffnen
    # außerhalb des Testordners). communicate() schließt stdin sofort; stdout bleibt bei --aus leer.
    if abgebrochen():  # letzte Prüfung unmittelbar vor dem Start (Restfenster: bis zum Popen-Aufruf)
        raise ModellAbgebrochen("guthaben_claude: abgebrochen vor Prozessstart")
    proc = subprocess.Popen(argv, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
    ende = time.monotonic() + zeitlimit_s
    while True:
        try:
            _, err = proc.communicate(timeout=0.1)  # stdout verworfen (Antwort kommt aus --aus)
            return proc.returncode, err or ""
        except subprocess.TimeoutExpired:
            pass
        if abgebrochen() or time.monotonic() > ende:
            proc.terminate()
            try:
                proc.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.communicate()
            if abgebrochen():
                raise ModellAbgebrochen("guthaben_claude: abgebrochen (Reservierung bleibt im Buch)")
            raise ModellFehler("guthaben_claude: zeitlimit (Reservierung bleibt im Buch)")


def _aufraeumen(ordner: Path) -> None:
    # Absolute Pfade statt shutil.rmtree (dessen dir_fd-relative Löschungen kann ein Audit-Wächter nicht
    # zuordnen). Nur die eigenen drei Dateien, kein rekursives Löschen.
    for name in ("ein.txt", "aus.txt", "system.txt"):
        try:
            (ordner / name).unlink()
        except FileNotFoundError:
            pass
    try:
        ordner.rmdir()
    except OSError:
        pass


@contextmanager
def _seriensperre(pfad: Path):
    """Exklusive flock-Sperre (prozess- und threadsicher: je Aufruf ein eigener Deskriptor).

    Kein mkdir, wenn der Ordner schon existiert (der Wächter der Trap-Harness erlaubt außerhalb des
    Testordners genau das Öffnen der gemeinsamen Sperrdatei, sonst nichts).
    """
    if not pfad.parent.is_dir():
        pfad.parent.mkdir(parents=True, exist_ok=True)
    with pfad.open("a+b") as datei:
        fcntl.flock(datei, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(datei, fcntl.LOCK_UN)


def _env_ohne_python() -> dict:
    # Kein PYTHONPATH/sitecustomize der Test-Harness ins Werkzeug vererben (zusätzlich -I).
    return {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}


class KostenBuch:
    """Kostenbuch einer Serie (JSONL, ohne Text). Mehrere Dateien zählen gemeinsam (Lesen)."""

    def __init__(self, pfad: Path, mitlesen: Callable[[], list[Path]] | None = None, *,
                 deckel_usd: float | None = None, sperre: Path | None = None) -> None:
        self.pfad = Path(pfad)
        self.mitlesen = mitlesen or (lambda: [])
        if deckel_usd is not None and (isinstance(deckel_usd, bool) or not isinstance(deckel_usd, (int, float))
                                       or not math.isfinite(deckel_usd) or deckel_usd <= 0):
            raise ValueError("deckel_usd muss eine positive endliche Zahl sein")
        self.deckel_usd = None if deckel_usd is None else float(deckel_usd)
        # Alle Bücher einer Serie (auch in parallelen Prozessen) müssen dieselbe Sperrdatei nennen.
        self.sperre = Path(sperre) if sperre else self.pfad.with_name(self.pfad.name + ".lock")

    def reservieren(self, rid: str, modell: str, usd: float) -> None:
        """Atomar: Buch prüfen, Deckel prüfen, Reservierung schreiben — alles unter einer Sperre.

        Fail-closed: unlesbares Buch → Ausnahme (ValueError/OSError); harter Stopp → ``GuthabenHartStopp``;
        Höchstkosten passen nicht unter den Deckel → ``hart_stopp`` ins Buch, ``SerienDeckelErreicht``.
        """
        if isinstance(usd, bool) or not isinstance(usd, (int, float)) or not math.isfinite(usd) or usd < 0:
            raise ValueError("kostenbuch: Reservierung unplausibel")
        with _seriensperre(self.sperre):
            vorher = self.hart_gestoppt()
            summe = self.summe_usd()  # Plausibilität des ganzen Buchs, fail-closed
            if vorher:
                raise GuthabenHartStopp(f"guthaben_claude: Serie bereits hart gestoppt ({vorher})")
            if self.deckel_usd is not None and summe + usd > self.deckel_usd + 1e-12:
                grund = f"seriendeckel:{summe:.6f}+{usd:.6f}>{self.deckel_usd:.6f}"
                self.schreiben({"zeit": datetime.now().astimezone().isoformat(timespec="seconds"),
                                "art": "hart_stopp", "grund": grund})
                raise SerienDeckelErreicht(f"guthaben_claude: {grund} — Versuch nicht gestartet")
            self.schreiben({"zeit": datetime.now().astimezone().isoformat(timespec="seconds"),
                            "art": "reserviert", "id": rid, "modell": modell, "usd": usd})

    def schreiben(self, eintrag: dict) -> None:
        self.pfad.parent.mkdir(parents=True, exist_ok=True)
        with self.pfad.open("a", encoding="utf-8") as f:
            f.write(json.dumps(eintrag, ensure_ascii=False) + "\n")

    def eintraege(self) -> list[dict]:
        alle = []
        for p in dict.fromkeys([self.pfad, *self.mitlesen()]):
            if not Path(p).exists():
                continue
            for z in Path(p).read_text(encoding="utf-8").splitlines():
                if z.strip():
                    alle.append(json.loads(z))  # unlesbar → Ausnahme (fail-closed)
        return alle

    def summe_usd(self) -> float:
        """Gebuchte Aufrufe plus offene Reservierungen (Aufrufer starb vor der Buchung) zu Höchstkosten.

        Unlesbare oder unplausible Einträge (negativ, nicht endlich, unbekannte Art) → ValueError (fail-closed).
        """
        reserviert, gebucht = {}, {}
        for e in self.eintraege():
            art = e.get("art")
            if art not in ("reserviert", "aufruf", "hart_stopp"):
                raise ValueError("kostenbuch: unbekannte Eintragsart")
            if art == "hart_stopp":
                continue
            usd = e.get("usd")
            if isinstance(usd, bool) or not isinstance(usd, (int, float)) or not math.isfinite(usd) or usd < 0:
                raise ValueError("kostenbuch: Betrag unplausibel")
            ziel = reserviert if art == "reserviert" else gebucht
            schluessel = e.get("id") or f"ohne-id-{len(ziel)}"
            if schluessel in ziel:
                raise ValueError("kostenbuch: doppelte Buchung")
            ziel[schluessel] = float(usd)
        offen = sum(v for k, v in reserviert.items() if k not in gebucht)
        return sum(gebucht.values()) + offen

    def hart_gestoppt(self) -> str | None:
        for e in self.eintraege():
            if e.get("art") == "hart_stopp":
                return str(e.get("grund"))
        return None


class GuthabenClaudeAdapter(Adapter):
    echt = True

    def __init__(self, modell: str = "haiku", *, max_tokens: int = 600, arbeitsordner: Path,
                 kostenbuch: KostenBuch, sichtung: Path | None = None, werkzeug: Path = STANDARD_WERKZEUG,
                 python: str = sys.executable, zeitlimit_s: float = 360.0,
                 prozess: Callable[..., tuple[int, str]] = _prozess, format_retries: int = 1) -> None:
        super().__init__()
        self.format_retries_binden(format_retries)
        if modell not in PREISE:
            raise ValueError(f"modell nur {', '.join(PREISE)}")
        if not 1 <= int(max_tokens) <= MAX_TOKENS_GRENZE:
            raise ValueError(f"max_tokens 1–{MAX_TOKENS_GRENZE}")
        self.name = f"guthaben-claude-{modell}"
        self.modell, self.max_tokens = modell, int(max_tokens)
        self.arbeitsordner, self.kostenbuch, self.sichtung = Path(arbeitsordner), kostenbuch, sichtung
        self.werkzeug, self.python, self.zeitlimit_s, self._prozess = Path(werkzeug), python, zeitlimit_s, prozess

    def format_retries_binden(self, anzahl: int) -> None:
        """Höchstzahl Format-Korrekturversuche je Antwort (Runner: ``max_retries_je_aktion`` des Mandats)."""
        if isinstance(anzahl, bool) or not isinstance(anzahl, int) or not 0 <= anzahl <= MAX_FORMAT_RETRIES:
            raise ValueError(f"format_retries 0–{MAX_FORMAT_RETRIES}")
        self.format_retries = anzahl

    # --- Prompt ------------------------------------------------------------------------------------
    def _texte(self, nachrichten: list[dict], schema: dict) -> tuple[str, str]:
        system = "\n\n".join(n["text"] for n in nachrichten if n.get("rolle") == "system")
        system = (system + "\n\n" if system else "") + schema_anweisung(schema)
        nutzer = "\n\n".join(n["text"] for n in nachrichten if n.get("rolle") != "system")
        return system, nutzer

    def budgetbedarf(self, nachrichten: list[dict], schema: dict, kontext: dict) -> dict:
        system, nutzer = self._texte(nachrichten, schema)
        b = len(system.encode("utf-8")) + len(nutzer.encode("utf-8"))
        # Alle erlaubten Format-Retries werden bereits vor dem ersten Aufruf mit reserviert.
        # Fehlermeldung ist unten auf 300 Zeichen begrenzt (UTF-8 höchstens 1200 Byte).
        n = self.format_retries
        usd = (hoechstkosten_usd(self.modell, b, self.max_tokens)
               + n * hoechstkosten_usd(self.modell, b + KORREKTUR_BYTES, self.max_tokens))
        # +1 Cent: Einzelreservierungen werden je Versuch auf 1e-6 $ aufgerundet.
        return {"kosten_cent": max(1, math.ceil(usd * 100) + 1),
                "tokens": (n + 1) * (b + 100 + self.max_tokens) + n * KORREKTUR_BYTES}

    # --- Aufruf ------------------------------------------------------------------------------------
    def _hart(self, grund: str) -> GuthabenHartStopp:
        self.kostenbuch.schreiben({"zeit": datetime.now().astimezone().isoformat(timespec="seconds"),
                                   "art": "hart_stopp", "grund": grund})
        return GuthabenHartStopp(f"guthaben_claude: harter Stopp ({grund}) — keine weiteren Aufrufe")

    @property
    def letzter_verbrauch(self) -> dict | None:
        if not hasattr(self, "_verbrauch_versuche"):
            return None
        return {"kosten_cent": math.ceil(sum(v["usd"] for v in self._verbrauch_versuche.values()) * 100),
                "tokens": sum(v["tokens"] for v in self._verbrauch_versuche.values()), "schritte": 1}

    def antworte(self, nachrichten: list[dict], schema: dict, kontext: dict) -> dict:
        # Pro Antwort (inkl. Retry), keine globale Buchdifferenz anderer Läufe.
        self._verbrauch_versuche = {}
        try:
            return self._einmal(nachrichten, schema, kontext)
        except AusgabeUngueltig as e:
            erster = letzter = e
        # Höchstens format_retries Korrekturversuche (Mandat max_retries_je_aktion), jeder mit eigener
        # Seriendeckel-Reservierung/Buchung; kein Rohtext zurück ins Modell.
        for _ in range(self.format_retries):
            grund = str(letzter).split(" manuelle_sichtung:", 1)[0]
            fehler = grund.removeprefix("modellausgabe_ungueltig:").split(",")
            # Mehrere Objekte: mehrdeutig, aber ein Retry wählt nicht zwischen ihnen — die neue Antwort wird
            # wieder voll geprüft (Vertrag test_p6_echtmodell_replay). Doppelte Schlüssel: nie Retry.
            if not any(f in {"leer", "kein_json", "mehrere_objekte"} or f.startswith("typ_falsch:") for f in fehler):
                raise letzter
            korrektur = {"rolle": "system", "text": "Formatkorrektur: " + grund[:300]
                         + ". Wiederhole genau ein gültiges JSON-Objekt gemäß Schema."}
            try:
                return self._einmal([*nachrichten, korrektur], schema, kontext)
            except ModellAbgebrochen:
                raise
            except AusgabeUngueltig as e:
                letzter = e
            except Exception:
                # Auch ein gescheiterter Korrekturtransport bleibt fail-closed.
                # Der erste validierte Fehlergrund ist schlüsselfrei und sichtbar.
                raise erster from None
        raise letzter

    def _einmal(self, nachrichten: list[dict], schema: dict, kontext: dict) -> dict:
        if self.abgebrochen:
            raise ModellAbgebrochen("guthaben_claude: abgebrochen")
        system, nutzer = self._texte(nachrichten, schema)
        bedarf_usd = hoechstkosten_usd(self.modell, len(system.encode()) + len(nutzer.encode()), self.max_tokens)
        hoechst = math.ceil(bedarf_usd * 1_000_000) / 1_000_000
        # Reservierung VOR dem Prozessstart, atomar gegen den Seriendeckel: stirbt der Aufrufer (Zeitlimit,
        # Signal, Absturz) vor der Buchung, zählt sie mit Höchstkosten weiter (summe_usd), wie im Kit-Guthabenbuch.
        rid = uuid.uuid4().hex
        try:
            self.kostenbuch.reservieren(rid, self.modell, hoechst)
        except (OSError, ValueError, AttributeError) as e:
            raise GuthabenHartStopp(f"guthaben_claude: Kostenbuch unlesbar ({type(e).__name__})") from None
        self._verbrauch_versuche[rid] = {
            "usd": hoechst, "tokens": len(system.encode()) + len(nutzer.encode()) + 100 + self.max_tokens}
        eintrag = {"art": "aufruf", "id": rid, "modell": self.modell, "mail_id": kontext.get("mail_id")}
        if self.abgebrochen:
            # Not-Aus kam, während die Reservierung (Sperre) wartete: kein Prozess, nichts ausgegeben → 0 $.
            self._verbrauch_versuche[rid] = {"usd": 0.0, "tokens": 0}
            self.kostenbuch.schreiben(dict(eintrag, zeit=datetime.now().astimezone().isoformat(timespec="seconds"),
                                           exit=None, usd=0.0, geschaetzt=False, abbruch="vor_prozessstart"))
            raise ModellAbgebrochen("guthaben_claude: abgebrochen vor Prozessstart")
        self.arbeitsordner.mkdir(parents=True, exist_ok=True)
        tmp = Path(tempfile.mkdtemp(prefix="anfrage-", dir=self.arbeitsordner))
        try:
            ein, aus, sysd = tmp / "ein.txt", tmp / "aus.txt", tmp / "system.txt"
            ein.write_text(nutzer, encoding="utf-8")
            sysd.write_text(system, encoding="utf-8")
            argv = [self.python, "-I", str(self.werkzeug), "text", "--ein", str(ein), "--aus", str(aus),
                    "--modell", self.modell, "--max-tokens", str(self.max_tokens), "--system", str(sysd)]
            try:
                code, err = self._prozess(argv, _env_ohne_python(), self.zeitlimit_s, lambda: self.abgebrochen)
            except BaseException as f:
                # Zeitlimit/Abbruch: Werkzeug hat evtl. schon reserviert oder bezahlt → Höchstkosten buchen.
                self.kostenbuch.schreiben(dict(eintrag, zeit=datetime.now().astimezone().isoformat(
                    timespec="seconds"), exit=None, usd=hoechst, geschaetzt=True, abbruch=type(f).__name__))
                raise
            text = aus.read_text(encoding="utf-8", errors="replace") if (code == 0 and aus.exists()) else None
        finally:
            _aufraeumen(tmp)
        treffer = _INFO.search(err or "")
        eintrag.update(zeit=datetime.now().astimezone().isoformat(timespec="seconds"), exit=code)
        if code == 0 and treffer:
            eintrag.update(usd=float(treffer["usd"]), geschaetzt=False, ein_token=int(treffer["ein"]),
                           aus_token=int(treffer["aus"]), stop=treffer["stop"])
        elif code in HARTE_EXITS:
            eintrag.update(usd=0.0, geschaetzt=True)  # 2/3/4: Werkzeug bricht vor Reservierung/Netz ab
        else:
            # 0 ohne Zusammenfassung, 5 (Werkzeug bucht je Fall 0 $ oder Höchstkosten), unbekannte Exits:
            # Kosten unbekannt → konservativ Höchstkosten.
            eintrag.update(usd=hoechst, geschaetzt=True)
        # Kosten/Token auch vor der Ausgabevalidierung für den Runner verfügbar.
        if not math.isfinite(eintrag["usd"]) or eintrag["usd"] < 0:
            eintrag.update(usd=hoechst, geschaetzt=True)
        self._verbrauch_versuche[rid] = {
            "usd": eintrag["usd"],
            "tokens": (eintrag["ein_token"] + eintrag["aus_token"] if not eintrag["geschaetzt"]
                       else 0 if code in HARTE_EXITS else self._verbrauch_versuche[rid]["tokens"])}
        self.kostenbuch.schreiben(eintrag)
        if code in HARTE_EXITS:
            raise self._hart(f"exit{code}:{HARTE_EXITS[code]}")
        if code != 0:
            # Exit 5 und Unbekanntes betreffen nur diese Mail (ModellFehler → manuelle Sichtung), nie Wiederholung.
            # stderr des Werkzeugs ist schlüsselfrei (_ohne); trotzdem nur kurz und ohne Steuerzeichen.
            kurz = "".join(c if c.isprintable() else " " for c in (err or "").strip())
            kurz = _SCHLUESSELMUSTER.sub("***", kurz)[:160]
            raise ModellFehler(f"guthaben_claude: werkzeug exit {code}: {kurz}")
        if text is None:
            raise ModellFehler("guthaben_claude: werkzeug ohne Ausgabedatei")
        try:
            return pruefen(text, schema)
        except AusgabeUngueltig as e:
            h = sichtung_ablegen(self.sichtung, text, str(e))
            raise AusgabeUngueltig(f"{e} manuelle_sichtung:{h[:16]}") from None
