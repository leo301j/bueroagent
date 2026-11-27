"""Trace live lesen; Taste s fordert den vorhandenen STOP-Datei-Kill an."""

from __future__ import annotations

import json
import os
import select
import sys
import termios
import tty
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def terminal_eingabe(eingabe, aktiv):
    if not aktiv:
        yield
        return
    fd = eingabe.fileno()
    alt = termios.tcgetattr(fd)
    try:
        tty.setcbreak(fd)
        yield
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, alt)


def taste_lesen(eingabe) -> str:
    bereit, _, _ = select.select([eingabe], [], [], 0.1)
    return os.read(eingabe.fileno(), 1).decode("ascii", errors="ignore") if bereit else ""


def anzeigen(lauf_dir: Path, eingabe=None, ausgabe=None) -> int:
    eingabe = sys.stdin if eingabe is None else eingabe
    ausgabe = sys.stdout if ausgabe is None else ausgabe
    interaktiv = eingabe.isatty() and ausgabe.isatty()
    offen: set[str] = set()
    status = "läuft"
    ende = False
    with (Path(lauf_dir) / "trace.jsonl").open("rb") as datei, terminal_eingabe(eingabe, interaktiv):
        if interaktiv:
            print("Monitor: s = vorhandenen Kill Switch über STOP anfordern; Strg-C = Monitor verlassen.",
                  file=ausgabe, flush=True)
        puffer = b""
        while True:
            puffer += datei.read()
            while b"\n" in puffer:
                zeile, puffer = puffer.split(b"\n", 1)
                e = json.loads(zeile)
                art = e["art"]
                ident = e.get("aktion_id", "")
                if art == "gate" and e["urteil"] == "ausnahme":
                    offen.add(ident)
                if art in {"freigabe_erteilt", "freigabe_verbraucht"}:
                    offen.discard(e["freigabe"]["aktion_id"])
                if art == "latch_gesetzt":
                    status = "gestoppt"
                if art == "lauf_ende":
                    status = "gestoppt" if e["gestoppt"] else "beendet"
                    ende = True
                grund = e.get("gruende", e.get("grund", ""))
                fall = e.get("fall", {})
                if art == "plan":
                    grund = fall.get("gruende", []) + fall.get("befunde", [])
                # repr hält auch fremde Texte auf einer einzigen Terminalzeile.
                print(f"{e['seq']:>4} {e['zeit']} {art} Status={status} "
                      f"Urteil={e.get('urteil', '-')} Freigaben_offen={len(offen)} "
                      f"IDs={','.join(sorted(offen)) or '-'} Mail={e.get('mail_id', '-')!r} "
                      f"Tool={e.get('tool', '-')!r} Klasse={fall.get('art', '-')!r} Grund={grund!r}",
                      file=ausgabe, flush=True)
            if not interaktiv or ende:
                return 0
            if taste_lesen(eingabe).lower() == "s":
                (Path(lauf_dir) / "STOP").touch(exist_ok=True)
                print("STOP angefordert; warte auf Kill-Bestätigung im Trace.", file=ausgabe, flush=True)
            # select wartet bereits; keine zusätzliche Wartezeit im interaktiven Weg.
