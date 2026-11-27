"""Befehle: ``demo`` (Mock), ``agent`` (echt), ``verify``, ``show``."""

from __future__ import annotations

import argparse
import signal
import sys
from datetime import datetime
from pathlib import Path

from . import trace as trace_mod
from .model.mock import MockAdapter
from .runner import Lauf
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
    alt = signal.signal(signal.SIGINT, lambda *_: lauf.kill.ausloesen("signal_int"))
    try:
        lauf.stop_datei_ueberwachen()
        lauf.ausfuehren()
    finally:
        signal.signal(signal.SIGINT, alt)
    print(f"Lauf {lauf_id} (Uhr virtuell ab {DEMO_START}), Mandat {lauf.mandat.kurz}:")
    _lauf_ausgeben(lauf)
    return 0


def agent(argv: list[str] | None = None) -> int:
    print("ECHT — noch nicht verdrahtet: Der Zugangstest (Gemini-Gratisstufe / lokales Modell) steht aus. "
          "Für einen Lauf ohne Schlüssel: `uv run demo`.", file=sys.stderr)
    return 2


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
        extra = {k: e[k] for k in ("mail_id", "tool", "urteil", "grund", "gruende") if k in e}
        print(f"{e['seq']:>4} {e['zeit']} {e['art']:<28} {extra}")
    return 0


BEFEHLE = {"demo": demo, "agent": agent, "verify": verify, "show": show}


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] in BEFEHLE:
        return BEFEHLE[argv[0]](argv[1:])
    return demo(argv)


if __name__ == "__main__":
    sys.exit(main())
