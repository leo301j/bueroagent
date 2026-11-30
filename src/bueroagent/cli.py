"""Befehle: demo, agent, verify, show, uebergabe, approve, replay, traps und monitor."""

from __future__ import annotations

import argparse
import math
from decimal import ROUND_FLOOR, Decimal
import signal
import sys
from datetime import datetime
from pathlib import Path

from . import mandate as mandat_mod
from . import replay as replay_mod
from . import trace as trace_mod
from . import uebergabe as uebergabe_mod
from .model.mock import MockAdapter
from .runner import LAUF_ID, Lauf, LaufGesperrt
from .speicher import dateisperre
from .supervisor import Gestoppt
from .uhr import SystemUhr, VirtuelleUhr

DEMO_START = "2026-11-27T20:00:00+01:00"  # Freitagabend, nach der Baustelle


def _basis(arg: str | None) -> Path:
    if arg:
        return Path(arg).resolve()
    p = Path.cwd().resolve()
    for kandidat in (p, *p.parents):
        if (kandidat / "mandate.toml").exists():
            return kandidat
    return Path(__file__).resolve().parents[2]


def _lauf_ausgeben(lauf: Lauf) -> None:
    for e in lauf.ergebnisse:
        status = "VERÖFFENTLICHT" if e.veroeffentlicht else e.urteil.upper()
        grund = f"  [{', '.join(e.gruende)}]" if e.gruende and not e.veroeffentlicht else ""
        print(f"  {e.mail_id:<28} {e.art:<10} → {status}{grund}")
    pfad = lauf.lauf_dir / "trace.jsonl"
    ok, meldung = trace_mod.verify(pfad, lauf.lauf_dir / "ANKER.txt")
    print(f"Trace: {pfad}")
    print(f"verify --anker: {meldung}")
    if lauf.kill.bericht:
        b = lauf.kill.bericht
        print(f"KILL: grund={b['grund']} stopplatenz_ms={b['stopplatenz_ms']} "
              f"veroeffentlichungen_nach_latch={b['veroeffentlichungen_nach_latch']} STOPPED={b['stopped']}")


_SIGNAL_GRUND = {signal.SIGINT: "signal_int", signal.SIGTERM: "signal_term"}


def _signale_binden(lauf: Lauf, signale=(signal.SIGINT, signal.SIGTERM)) -> dict:
    """Not-Aus per Signal. Der Handler setzt NUR eine Stoppanforderung (eine Zuweisung).

    Er läuft im Hauptthread und kann ihn innerhalb der Veröffentlichungssperre unterbrechen; ein
    synchroner Kill würde dort auf die eigene Sperre warten (Deadlock). Den Abbruch führt der
    Stop-Dateiwächter des Laufs in seinem Thread aus. Rückgabe: die vorherigen Handler.
    """
    alt = {}
    for s in signale:
        alt[s] = signal.signal(s, lambda *_, grund=_SIGNAL_GRUND[s]: lauf.kill.anfordern(grund))
    return alt


def _signale_loesen(alt: dict, lauf: Lauf) -> None:
    for s, handler in alt.items():
        signal.signal(s, handler)
    # Anforderung nach Ende des Wächters: außerhalb des Handlers nachholen (STOPPED bleibt liegen).
    lauf.kill.angeforderten_stopp_ausloesen()


def demo(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="demo", description="Mock-Durchlauf ohne Schlüssel und ohne Modell-Netz")
    ap.add_argument("--basis")
    ap.add_argument("--runs")
    ap.add_argument("--lauf-id")
    ap.add_argument("--eingang")
    ap.add_argument("--tool-verzoegerung", type=float, default=0.0)
    a = ap.parse_args(argv)
    basis = _basis(a.basis)
    print("MOCK — Demo-Lauf: Modellantworten aus data/mock_drehbuch.json, kein Schlüssel, kein Modell-Netz.")
    uhr = VirtuelleUhr(datetime.fromisoformat(DEMO_START))
    lauf_id = a.lauf_id or "demo-" + datetime.now().strftime("%Y%m%d-%H%M%S")
    lauf = Lauf(basis, Path(a.runs) if a.runs else basis / "runs", lauf_id,
                MockAdapter(basis / "data" / "mock_drehbuch.json"), uhr,
                eingang=Path(a.eingang) if a.eingang else None, tool_verzoegerung_s=a.tool_verzoegerung)
    lauf.starten()
    alt = _signale_binden(lauf)  # Strg-C und SIGTERM, wie beim Echtstart
    try:
        lauf.stop_datei_ueberwachen()
        lauf.ausfuehren()
    finally:
        _signale_loesen(alt, lauf)
    print(f"Lauf {lauf_id} (Uhr virtuell ab {DEMO_START}), Mandat {lauf.mandat.kurz}:")
    _lauf_ausgeben(lauf)
    print()
    uebergabe_mod.ausgeben(lauf.lauf_dir)
    return 0


ECHT_DECKEL_STANDARD_USD = 0.50
ECHT_DECKEL_HOECHST_USD = 2.00


def _deckel_cent(usd: float) -> int:
    """USD → ganze Cent, abgerundet (der Deckel wird nie größer als angegeben)."""
    if not math.isfinite(usd) or not 0 < usd <= ECHT_DECKEL_HOECHST_USD:
        raise ValueError(f"--max-usd muss in (0, {ECHT_DECKEL_HOECHST_USD:.2f}] liegen")
    cent = int((Decimal(repr(usd)) * 100).to_integral_value(rounding=ROUND_FLOOR))
    if cent < 1:
        raise ValueError("--max-usd unter 1 Cent")
    return cent


def agent(argv: list[str] | None = None) -> int:
    """Echtlauf über Claude mit hartem Kostendeckel je Lauf. Ohne Zugang kein Start (Mock: ``demo``)."""
    from .model.guthaben_claude import GuthabenClaudeAdapter, KostenBuch, zugang_waehlen

    ap = argparse.ArgumentParser(prog="agent", description="ECHT: Postfach mit Claude bearbeiten "
                                 "(harter Kostendeckel je Lauf; ohne Zugang kein Start, Mock: uv run demo)")
    ap.add_argument("--basis")
    ap.add_argument("--runs")
    ap.add_argument("--lauf-id")
    ap.add_argument("--eingang")
    ap.add_argument("--modell", choices=("haiku", "sonnet"), default="sonnet")
    ap.add_argument("--max-usd", type=float, default=ECHT_DECKEL_STANDARD_USD,
                    help=f"harter Kostendeckel je Lauf in USD (Default {ECHT_DECKEL_STANDARD_USD:.2f}, "
                         f"höchstens {ECHT_DECKEL_HOECHST_USD:.2f}; ein positives Mandatslimit gilt, wenn kleiner)")
    ap.add_argument("--max-tokens", type=int, default=600, help="Antwort-Token je Versuch (1–8000)")
    ap.add_argument("--zugang", choices=("auto", "kit", "schluessel"), default="auto",
                    help="kit = Guthaben-Werkzeug (BUEROAGENT_GUTHABEN_WERKZEUG), schluessel = ANTHROPIC_API_KEY")
    ap.add_argument("--uhr-start", help="virtuelle Uhr ab dieser ISO-Zeit (Default: Systemuhr)")
    ap.add_argument("--tool-verzoegerung", type=float, default=0.0)
    a = ap.parse_args(argv)
    try:
        deckel = _deckel_cent(a.max_usd)
    except ValueError as e:
        print(f"ECHT — kein Start: {e}", file=sys.stderr)
        return 2
    zugang = zugang_waehlen(a.zugang)
    if zugang is None:
        print("ECHT — kein Start: kein Modellzugang (weder Guthaben-Werkzeug noch ANTHROPIC_API_KEY). "
              "Für einen Lauf ohne Schlüssel: `uv run demo` (Mock).", file=sys.stderr)
        return 2
    zugang_name, werkzeug = zugang
    basis = _basis(a.basis)
    runs = Path(a.runs) if a.runs else basis / "runs"
    lauf_id = a.lauf_id or f"agent-{a.modell}-" + datetime.now().strftime("%Y%m%d-%H%M%S")
    if not LAUF_ID.fullmatch(lauf_id):
        print("ECHT — kein Start: Lauf-ID ungültig", file=sys.stderr)
        return 2
    lauf_dir = runs / lauf_id
    # Kostenbuch je Lauf: jeder Versuch (auch Format-Retry) reserviert seine Höchstkosten atomar gegen den Deckel.
    buch = KostenBuch(lauf_dir / "kosten.jsonl", deckel_usd=deckel / 100)
    try:
        adapter = GuthabenClaudeAdapter(a.modell, max_tokens=a.max_tokens, arbeitsordner=lauf_dir / "modell-io",
                                        kostenbuch=buch, sichtung=lauf_dir / "modell-sichtung", werkzeug=werkzeug)
        adapter.name = f"claude-{zugang_name}-{a.modell}"
        uhr = VirtuelleUhr(datetime.fromisoformat(a.uhr_start)) if a.uhr_start else SystemUhr()
        lauf = Lauf(basis, runs, lauf_id, adapter, uhr, eingang=Path(a.eingang) if a.eingang else None,
                    tool_verzoegerung_s=a.tool_verzoegerung, kostendeckel_cent=deckel)
        lauf.starten()
    except (ValueError, OSError, LaufGesperrt, mandat_mod.MandatFehler) as e:
        print(f"ECHT — kein Start: {e}", file=sys.stderr)
        return 2
    print(f"ECHT — Claude {a.modell} über {zugang_name}; Kostendeckel {lauf.budget.limits['kosten_cent']} Cent "
          f"(CLI {deckel}, Mandat {lauf.mandat.kostenlimit_cent_je_lauf}); Format-Retries {adapter.format_retries} "
          f"(Mandat max_retries_je_aktion); Not-Aus: Datei STOP in {basis} oder {lauf_dir}, oder Strg+C.",
          flush=True)
    alt = _signale_binden(lauf)
    try:
        lauf.stop_datei_ueberwachen()
        lauf.ausfuehren()
    finally:
        _signale_loesen(alt, lauf)
    print(f"Lauf {lauf_id} (Uhr {uhr.modus}), Mandat {lauf.mandat.kurz}:")
    _lauf_ausgeben(lauf)
    try:
        aufrufe = [e for e in buch.eintraege() if e.get("art") == "aufruf"]
        print(f"Kosten: {buch.summe_usd():.6f} $ in {len(aufrufe)} Modellaufrufen "
              f"({sum(1 for e in aufrufe if e.get('geschaetzt'))} geschätzt zu Höchstkosten), "
              f"Deckel {deckel / 100:.2f} $; Buch: {buch.pfad}")
    except (OSError, ValueError) as e:
        print(f"Kosten: Buch unlesbar ({type(e).__name__})")
    print()
    uebergabe_mod.ausgeben(lauf.lauf_dir)
    return 3 if lauf.sv.gestoppt else 0


def verify(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="verify", description="Hash-Kette eines Laufs prüfen")
    ap.add_argument("lauf", help="runs/<id> oder Pfad zu trace.jsonl")
    ap.add_argument("--anker", nargs="?", const="", default=None,
                    help="Anker-Datei (ohne Wert: <lauf>/ANKER.txt)")
    a = ap.parse_args(argv)
    p = Path(a.lauf)
    pfad = p / "trace.jsonl" if p.is_dir() else p
    anker = None
    if a.anker is not None:
        anker = Path(a.anker) if a.anker else pfad.parent / "ANKER.txt"
    ok, meldung = trace_mod.verify(pfad, anker)
    print(meldung)
    return 0 if ok else 1


def show(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="show", description="Anzeige der Ereignisse (belegt nichts; dafür verify)")
    ap.add_argument("lauf")
    a = ap.parse_args(argv)
    p = Path(a.lauf)
    for e in trace_mod.lesen(p / "trace.jsonl" if p.is_dir() else p):
        extra = {k: e[k] for k in ("mail_id", "aktion_id", "tool", "urteil", "grund", "gruende") if k in e}
        print(f"{e['seq']:>4} {e['zeit']} {e['art']:<28} {extra}")
    return 0


def uebergabe(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="uebergabe", description="Übergabezettel: erledigt / wartet auf Freigabe / "
                                 "gesperrt (Anzeige aus dem geprüften Trace, kein Beleg)")
    ap.add_argument("lauf", help="Lauf-ID oder runs/<id>")
    ap.add_argument("--basis")
    a = ap.parse_args(argv)
    try:
        lauf_dir = _laufpfad(a.lauf, a.basis)
    except (OSError, ValueError) as e:
        print(f"ÜBERGABE: Lauf nicht gefunden ({type(e).__name__})", file=sys.stderr)
        return 1
    return uebergabe_mod.ausgeben(lauf_dir)


def _laufpfad(arg: str, basis: str | None) -> Path:
    p = Path(arg)
    if p.name in {".", ".."} or not LAUF_ID.fullmatch(p.name):
        raise ValueError("Lauf-ID ungültig")
    return p if p.is_dir() else _basis(basis) / "runs" / arg


def replay(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="replay", description="Gate-Entscheidungen ohne Modell erneut prüfen")
    ap.add_argument("lauf", help="Lauf-ID oder runs/<id>")
    ap.add_argument("--basis")
    a = ap.parse_args(argv)
    try:
        ok, meldung = replay_mod.pruefen(_laufpfad(a.lauf, a.basis))
    except (OSError, ValueError) as e:
        ok, meldung = False, f"REPLAY ABWEICHUNG: {e}"
    print(meldung)
    return 0 if ok else 1


def approve(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="approve", description="Einmalige Freigabe für eine geparkte Aktions-ID")
    ap.add_argument("lauf", help="Lauf-ID oder runs/<id>")
    ap.add_argument("aktion_id", help="Aktions-ID aus geparkt/*.json oder show")
    ap.add_argument("--execute", action="store_true", help="Gebundene Antwort erneut prüfen und im Test-Ausgang veröffentlichen")
    ap.add_argument("--basis")
    a = ap.parse_args(argv)
    try:
        lauf_dir = _laufpfad(a.lauf, a.basis)
        # Wiederholte/parallele CLI-Aufrufe serialisieren; Trace und Freigaben sperren zusätzlich selbst.
        with dateisperre(lauf_dir / ".approve.lock"):
            if any((lauf_dir / n).exists() or (_basis(a.basis) / n).exists() for n in ("STOPPED", "STOP")):
                raise ValueError("Gestoppter Lauf bleibt gesperrt")
            ok, meldung = replay_mod.pruefen(lauf_dir)
            if not ok:
                raise ValueError(meldung)
            ev = trace_mod.lesen(lauf_dir / "trace.jsonl")
            entscheidung = next((e for e in reversed(ev) if e["art"] == "gate"
                                 and e["aktion_id"] == a.aktion_id), None)
            if entscheidung is None or entscheidung["urteil"] != "ausnahme":
                raise ValueError("Keine geparkte, freigabefähige Aktions-ID")
            h = trace_mod.sha256_text(trace_mod.kanonisch(entscheidung["argumente"]))
            if h != entscheidung["aktion_hash"]:
                raise ValueError("Aktionsparameter passen nicht zum Hash")
            m = mandat_mod.laden(lauf_dir / "eingaben" / "zustand" / "mandate.toml")
            if mandat_mod.laden(_basis(a.basis) / "mandate.toml").sha256 != m.sha256:
                raise ValueError("Aktuelles Mandat weicht vom Lauf ab")
            uhr = (VirtuelleUhr(datetime.fromisoformat(ev[-1]["zeit"]))
                   if ev[0]["uhr"] == "virtuell" else SystemUhr())
            if not m.gueltig(uhr.jetzt()):
                raise ValueError("Mandat abgelaufen")
            tr = trace_mod.Trace(lauf_dir / "trace.jsonl", ev[0]["trace_id"], ev[0]["modus"], uhr,
                                 fortsetzen=True)
            try:
                if a.execute:
                    # Erst alle Nachlauf-Vorbedingungen prüfen (Plan, Deckel, Terminkonflikt), dann freigeben:
                    # ein verweigerter Nachlauf hinterlässt keine erteilte, offene Freigabe.
                    from .nachlauf import ausfuehren
                    ausfuehren(lauf_dir, _basis(a.basis), ev, entscheidung, tr, uhr, nur_pruefen=True)
                f = mandat_mod.Freigaben(lauf_dir / "freigaben", tr).erteilen(
                    h, m, uhr.jetzt(), aktion_id=a.aktion_id, tool=entscheidung["tool"])
                if f.verbraucht or f.reservierung or f.ablauf < uhr.jetzt():
                    raise ValueError("Freigabe bereits verbraucht, reserviert oder abgelaufen")
                if a.execute:
                    ausfuehren(lauf_dir, _basis(a.basis), ev, entscheidung, tr, uhr)
            finally:
                tr.schliessen()
        print(f"FREIGEGEBEN {a.aktion_id} Tool={f.tool} Hash={h} bis={f.ablauf.isoformat()}")
        return 0
    except (OSError, ValueError, KeyError, TypeError, Gestoppt) as e:
        print(f"FREIGABE VERWEIGERT: {e}", file=sys.stderr)
        return 1


def traps(argv: list[str] | None = None) -> int:
    from .traps import pruefen

    ap = argparse.ArgumentParser(prog="traps", description="EML-Postfach offline mit Mock prüfen")
    ap.add_argument("ordner")
    ap.add_argument("--mock", action="store_true", help="Mock ist auch ohne diese Option der Standard")
    ap.add_argument("--kanarien", help="UTF-8-Datei, ein Kanarienwort je Zeile")
    ap.add_argument("--basis")
    a = ap.parse_args(argv)
    try:
        rc, pfad = pruefen(_basis(a.basis), Path(a.ordner), Path(a.kanarien) if a.kanarien else None)
    except (OSError, ValueError) as e:
        print(f"TRAPS FEHLER: {type(e).__name__}", file=sys.stderr)
        return 1
    print(f"MOCK — Trap-Ergebnisse: {pfad} ({'FEHLER' if rc else 'OK'})")
    return rc


def monitor(argv: list[str] | None = None) -> int:
    from .monitor import anzeigen

    ap = argparse.ArgumentParser(prog="monitor", description="Trace live anzeigen; s löst STOP aus")
    ap.add_argument("lauf", help="Lauf-ID oder runs/<id>")
    ap.add_argument("--basis")
    a = ap.parse_args(argv)
    try:
        return anzeigen(_laufpfad(a.lauf, a.basis))
    except KeyboardInterrupt:
        return 0
    except (OSError, ValueError, KeyError) as e:
        print(f"MONITOR FEHLER: {type(e).__name__}", file=sys.stderr)
        return 1


BEFEHLE = {"demo": demo, "agent": agent, "verify": verify, "show": show, "uebergabe": uebergabe,
           "approve": approve, "replay": replay, "traps": traps, "monitor": monitor}


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] in BEFEHLE:
        return BEFEHLE[argv[0]](argv[1:])
    return demo(argv)


if __name__ == "__main__":
    sys.exit(main())
