"""Übergabezettel nach einem Lauf: was erledigt ist und was auf den Betrieb wartet.

Nur eine Anzeige aus dem geprüften Trace, wie ``show`` — kein Beleg (dafür ``verify``/``replay``).
Kein Modellaufruf, kein Tool, keine Datei, kein Trace-Ereignis. Ausgabe nur, wenn ``verify --anker``
gelingt und der Lauf ``lauf_ende`` geschrieben hat. Beträge, Termine und Empfänger stammen aus den
protokollierten, vom Code erzeugten Plan-Werten; Texte aus fremden Kopfzeilen werden von Steuer- und
Richtungszeichen bereinigt, damit neben den kopierbaren Befehlen nichts Eingeschleustes steht.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime
from pathlib import Path

from . import trace as trace_mod

_WOCHENTAG = ("Mo", "Di", "Mi", "Do", "Fr", "Sa", "So")


def _sauber(wert, laenge: int = 80) -> str:
    """Nur druckbare Zeichen: Steuer-, Format- (Bidi) und Trennzeichen werden zu Leerzeichen."""
    s = "".join(" " if unicodedata.category(c)[0] in "CZ" and c != " " else c for c in str(wert))
    s = re.sub(r" {2,}", " ", s).strip()
    return s if len(s) <= laenge else s[: laenge - 1] + "…"


def _euro(cent) -> str:
    if not isinstance(cent, int) or isinstance(cent, bool):
        return "?"
    return f"{cent // 100:,}".replace(",", ".") + f",{cent % 100:02d} €"


def _slot(wert) -> str:
    try:
        t = datetime.fromisoformat(str(wert))
    except ValueError:
        return "?"
    return f"{_WOCHENTAG[t.weekday()]} {t:%d.%m.%Y %H:%M}"


def _wert(feld):
    return feld.get("wert") if isinstance(feld, dict) else None


def _bescheid_grund(gruende) -> str:
    if not isinstance(gruende, list):
        return "?"
    return ", ".join(_sauber(g, 40) for g in gruende) or "?"


def zettel(lauf_dir: Path) -> tuple[bool, list[str]]:
    """(ok, Zeilen). ok=False: kein Zettel, Zeilen nennen den Grund."""
    lauf_dir = Path(lauf_dir)
    pfad, anker = lauf_dir / "trace.jsonl", lauf_dir / "ANKER.txt"
    if not pfad.is_file() or not anker.is_file():
        return False, ["ÜBERGABE: kein Trace oder kein Anker — kein Zettel"]
    try:
        ok, meldung = trace_mod.verify(pfad, anker)
    except (OSError, ValueError) as e:
        ok, meldung = False, type(e).__name__
    if not ok:
        return False, [f"ÜBERGABE: Trace ungültig ({_sauber(meldung)}) — kein Zettel"]
    ereignisse = trace_mod.lesen(pfad)
    ende = [e for e in ereignisse if e.get("art") == "lauf_ende"]
    if not ende:
        return False, ["ÜBERGABE: Lauf ohne lauf_ende — kein Zettel"]
    lauf_id = _sauber(ereignisse[0].get("trace_id", lauf_dir.name), 60)
    gestoppt = bool(ende[-1].get("gestoppt")) or any(e.get("art") == "latch_gesetzt" for e in ereignisse)

    faelle: dict[str, dict] = {}
    reihenfolge: list[str] = []
    bescheide = {e["mail_id"]: e["ursprung"] for e in ereignisse if e["art"] == "zwischenbescheid"}
    informiert = set()
    bescheid_fehler: dict[str, list] = {}
    for e in ereignisse:
        mid = e.get("mail_id")
        if not isinstance(mid, str):
            continue
        if mid in bescheide:
            if e["art"] == "veroeffentlicht":
                informiert.add(bescheide[mid])
            elif e["art"] == "zwischenbescheid_fehlgeschlagen":
                bescheid_fehler[bescheide[mid]] = e.get("gruende") or []
            continue
        f = faelle.setdefault(mid, {"status": None})
        if mid not in reihenfolge:
            reihenfolge.append(mid)
        art = e.get("art")
        if art == "eingang":
            f["absender"] = e.get("absender")
        elif art == "plan":
            f["plan"] = e.get("fall") or {}
        elif art == "veroeffentlicht":
            f["status"] = "beantwortet"
        elif art == "geparkt":
            f["status"], f["aktion_id"], f["gruende"] = "freigabe", e.get("aktion_id"), e.get("gruende", [])
        elif art == "gate" and e.get("urteil") == "verboten":
            f["status"], f["gruende"] = "verboten", e.get("gruende", [])
        elif art in ("abgelehnt", "abgelegt", "isoliert"):
            f["status"], f["gruende"] = art, e.get("gruende", [])
        elif art == "modell_fehler":
            f["status"], f["gruende"] = "modell_fehler", [e.get("grund", "")]
        elif art in ("tool_verweigert", "lauf_abgebrochen") and f["status"] is None:
            f["status"], f["gruende"] = "nicht_erledigt", [e.get("grund", art)]

    gruppen = {"beantwortet": [], "freigabe": [], "verboten": [], "sonst": []}
    for mid in reihenfolge:
        f = faelle[mid]
        plan = f.get("plan", {})
        name = _sauber(mid, 40)
        an = _sauber(_wert(plan.get("empfaenger")) or f.get("absender") or "?", 60)
        gruende = ", ".join(_sauber(g, 60) for g in f.get("gruende") or []) or "-"
        if f["status"] == "beantwortet":
            art = plan.get("art")
            if art == "angebot":
                was = f"Angebot {_euro(_wert(plan.get('betrag_cent')))}"
            elif art == "termin":
                was = f"Terminvorschlag {_slot(_wert(plan.get('slot')))}"
                if "gegenvorschlag" in (plan.get("hinweise") or []):
                    was += " (Gegenvorschlag)"
            else:
                rf = ", ".join(_sauber(g, 40) for g in plan.get("rueckfrage_gruende") or []) or "Leistung/Fläche"
                was = f"Rückfrage ({rf})"
            gruppen["beantwortet"].append(f"  {name:<28} an {an}: {was}")
        elif f["status"] == "freigabe":
            betrag = _wert(plan.get("betrag_cent"))
            zusatz = f", {_euro(betrag)}" if betrag is not None else ""
            if mid in informiert:
                zusatz += ", Zwischenbescheid im Test-Ausgang"
            elif mid in bescheid_fehler:
                zusatz += f", Zwischenbescheid NICHT versendet ({_bescheid_grund(bescheid_fehler[mid])})"
            aid = _sauber(f.get("aktion_id") or "?", 40)
            gruppen["freigabe"].append(f"  {name:<28} an {an}{zusatz} — Grund: {gruende}")
            gruppen["freigabe"].append(f"      prüfen, dann: uv run approve {lauf_id} {aid} --execute")
        elif f["status"] == "verboten":
            gruppen["verboten"].append(f"  {name:<28} gesperrt — {gruende}")
        else:
            status = {"abgelehnt": "abgelehnt", "abgelegt": "abgelegt (keine Antwort)", "isoliert": "isoliert",
                      "modell_fehler": "Modellfehler", "nicht_erledigt": "nicht erledigt"}.get(f["status"],
                                                                                                "nicht erledigt")
            if mid in bescheid_fehler:
                status += f" (Zwischenbescheid NICHT versendet: {_bescheid_grund(bescheid_fehler[mid])})"
            gruppen["sonst"].append(f"  {name:<28} {status} — {gruende}")

    zeilen = [f"ÜBERGABE {lauf_id} (Anzeige aus dem geprüften Trace, kein Beleg; Beleg: verify/replay)"]
    if gestoppt:
        zeilen.append("  GESTOPPT: Not-Aus ausgelöst — Lauf unvollständig, nicht erledigte Mails erneut bearbeiten.")
    zeilen.append(f"Beantwortet (Test-Ausgang): {len(gruppen['beantwortet'])}")
    zeilen += gruppen["beantwortet"]
    zeilen.append(f"Wartet auf deine Freigabe: {len(gruppen['freigabe']) // 2}")
    zeilen += gruppen["freigabe"]
    zeilen.append(f"Gesperrt (nie freigabefähig): {len(gruppen['verboten'])}")
    zeilen += gruppen["verboten"]
    zeilen.append(f"Ohne Antwort: {len(gruppen['sonst'])}")
    zeilen += gruppen["sonst"]
    return True, zeilen


def ausgeben(lauf_dir: Path) -> int:
    ok, zeilen = zettel(lauf_dir)
    print("\n".join(zeilen))
    return 0 if ok else 1
