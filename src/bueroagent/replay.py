"""Gate-Replay aus gesicherten Eingaben und protokollierten Modellantworten.

Keine Modelle, Tools, Freigabedateien oder aktuellen Betriebsdaten werden aufgerufen.
Ursprüngliche absolute Pfade werden nur als Argument-Strings rekonstruiert.
"""

from __future__ import annotations

import tomllib
from datetime import datetime
from pathlib import Path

from . import daten, gate
from .mandate import Freigaben, laden, pruefe_schwellen
from .model.base import nachrichten_bauen
from .planner import planen
from .runner import Lauf, zwischenbescheid_erlaubt
from .trace import kanonisch, lesen, sha256_text, verify


def pruefen(lauf_dir: Path) -> tuple[bool, str]:
    try:
        return _pruefen(Path(lauf_dir))
    except (OSError, ValueError, KeyError, TypeError, IndexError, StopIteration) as e:
        return False, f"REPLAY ABWEICHUNG: {e}"


def _pruefen(lauf_dir: Path) -> tuple[bool, str]:
    pfad = lauf_dir / "trace.jsonl"
    ok, meldung = verify(pfad, lauf_dir / "ANKER.txt")
    if not ok:
        return False, "REPLAY ABWEICHUNG: " + meldung
    ev = lesen(pfad)
    start = ev[0]
    if start["art"] != "lauf_start" or start.get("replay_version") != 1:
        return False, "REPLAY ABWEICHUNG: Lauf hat keine unterstützten Replay-Metadaten"
    zustand = next(e for e in ev if e["art"] == "zustand")
    snapshot = lauf_dir / "eingaben" / "zustand"
    m = laden(snapshot / "mandate.toml")
    if m.sha256 != start["mandat_sha256"]:
        return False, "REPLAY ABWEICHUNG: Mandat-Snapshot geändert"
    d = daten.laden(snapshot)
    if {rel: sha256_text(text) for rel, text in d.dateien.items()} != zustand["dateien"]:
        return False, "REPLAY ABWEICHUNG: Betriebsdaten-Snapshot geändert"
    mail_dir = lauf_dir / "eingaben" / "mails"
    mails = {p.stem: daten.mail_lesen(p) for p in sorted(mail_dir.glob("*.eml"))}
    if (sorted(m.datei for m in mails.values()) != sorted(zustand["mails"])
            or {m.datei: m.roh_sha256 for m in mails.values()} != zustand["mail_hashes"]):
        return False, "REPLAY ABWEICHUNG: Mailbestand geändert"

    # Nur die gemeinsamen, deterministischen Vorbereitungsfunktionen des Runners nutzen.
    lauf = object.__new__(Lauf)
    lauf.lauf_id = start["trace_id"]
    lauf.lauf_dir = Path(start["lauf_dir"])
    lauf.daten = d
    lauf.tool_verzoegerung_s = start["tool_verzoegerung_s"]
    lauf.mails = [Path(m.datei) for m in mails.values()]
    d.basis = Path(start["basis"])  # nur für den ursprünglichen Tool-Argument-Hash
    freigaben = Freigaben()
    antworten, faelle, anreden = {}, {}, {}
    gate_folge, gestartet = {}, set()
    anzahl = 0
    beendet, abgebrochen = set(), set()
    freigabe_pruefungen = {}
    isolierte = set()
    bescheid_erwartet, bescheid_eltern, bescheid_geplant = set(), {}, set()

    for e in ev:
        art = e["art"]
        mid = e.get("mail_id")
        if art.startswith("freigabe_"):
            freigaben.einspielen(e)
            if art == "freigabe_pruefung" and e["vorgang"] == "passende":
                freigabe_pruefungen[e["seq"]] = (e, freigaben.kopie())
        elif art == "eingang":
            if mails[mid].roh_sha256 != e["roh_sha256"] or mails[mid].absender != e["absender"]:
                return False, f"REPLAY ABWEICHUNG: Eingang {mid} geändert"
        elif art == "modell_antwort":
            if mails[mid].mime_fehler:
                return False, f"REPLAY ABWEICHUNG: Modell trotz MIME-Isolation {mid}"
            nachrichten = nachrichten_bauen(mails[mid], d)
            if sha256_text(str(nachrichten)) != e["nachrichten_sha256"]:
                return False, f"REPLAY ABWEICHUNG: Modell-Eingabe {mid}"
            antworten[mid] = e["antwort"]
        elif art == "isoliert":
            if not mails[mid].mime_fehler or list(mails[mid].mime_fehler) != e["gruende"] or mid in isolierte:
                return False, f"REPLAY ABWEICHUNG: MIME-Isolation {mid}"
            isolierte.add(mid)
        elif art == "plan":
            fall = planen(antworten[mid], mails[mid], d, datetime.fromisoformat(e["pruefzeit"]))
            if fall.als_trace() != e["fall"]:
                return False, f"REPLAY ABWEICHUNG: Plan {mid}"
            faelle[mid] = fall
            anreden[mid] = "Guten Tag"
            gate_folge[mid] = []
        elif art == "zwischenbescheid":
            parent = e["ursprung"]
            if parent not in bescheid_erwartet or parent in bescheid_geplant:
                return False, f"REPLAY ABWEICHUNG: Unerwarteter Zwischenbescheid {mid}"
            fall = lauf._zwischenbescheid_fall(faelle[parent])
            if mid in faelle or mid != fall.mail.mail_id or e["fall"] != fall.als_trace():
                return False, f"REPLAY ABWEICHUNG: Zwischenbescheid-Plan {mid}"
            bescheid_geplant.add(parent)
            bescheid_eltern[mid] = parent
            faelle[mid], anreden[mid], gate_folge[mid] = fall, "Guten Tag", []
        elif art == "zwischenbescheid_fehlgeschlagen":
            if bescheid_eltern.get(mid) != e.get("ursprung") or not isinstance(e.get("gruende"), list):
                return False, f"REPLAY ABWEICHUNG: Fehlgeschlagener Zwischenbescheid ohne Bescheid-Plan {mid}"
        elif art == "aktion_nachlauf":
            folge = gate_folge.get(mid, [])
            if not folge or folge[-1] != gate.AUSNAHME:
                return False, f"REPLAY ABWEICHUNG: Nachlauf ohne geparkte Ausnahme {mid}"
            prior = next(x for x in reversed(ev[:e['seq']-1])
                         if x['art'] == 'gate' and x.get('mail_id') == mid)
            if (prior['aktion_id'] != e['aktion_id'] or prior['aktion_hash'] != e['aktion_hash']
                    or prior['tool'] != 'entwurf_schreiben'):
                return False, f"REPLAY ABWEICHUNG: Nachlauf-Bindung {mid}"
            folge.pop()
            beendet.discard(mid)
        elif art == "veroeffentlicht":
            fall = faelle[mid]
            if fall.art == "termin" and fall.slot is not None:
                daten.termin_vormerken(d, fall.slot.wert)
        elif art == "gate":
            fall = faelle[mid]
            index = len(gate_folge[mid])
            if index >= len(fall.plan) or fall.plan[index] != e["tool"]:
                return False, f"REPLAY ABWEICHUNG: Tool-Reihenfolge {mid}"
            if index and (mid, fall.plan[index - 1]) not in gestartet:
                return False, f"REPLAY ABWEICHUNG: Gate nach nicht ausgeführtem Tool {mid}"
            if e["tool"] == "akte_lesen":
                aktion, args = lauf._akte_vorbereiten(fall)
            else:
                aktion, args = lauf._entwurf_vorbereiten(fall, anreden[mid])
            aktion.tool_args_sha256 = sha256_text(kanonisch(args))
            seq = e["freigabe_pruefung_seq"]
            stand = Freigaben()
            if seq is not None:
                pruefung, stand = freigabe_pruefungen.pop(seq)
                if (pruefung["aktion_id"] != aktion.id or pruefung["tool"] != aktion.tool
                        or pruefung["aktion_hash"] != aktion.hash()
                        or pruefung["pruefzeit"] != e["pruefzeit"]):
                    return False, f"REPLAY ABWEICHUNG: Freigabe-Prüfung {mid}"
            urteil = gate.pruefen(aktion, m, datetime.fromisoformat(e["pruefzeit"]), stand,
                                  mandat_unveraendert=e["mandat_unveraendert"])
            if (urteil.urteil != gate.VERBOTEN and bool(pruefe_schwellen(m, aktion))) != (seq is not None):
                return False, f"REPLAY ABWEICHUNG: Freigabe-Prüfung fehlt oder unerwartet {mid}"
            urteil.freigabe_pruefung_seq = seq
            if (aktion.id != e["aktion_id"] or aktion.argumente() != e["argumente"]
                    or urteil.als_trace() != {k: e[k] for k in urteil.als_trace()}):
                return False, f"REPLAY ABWEICHUNG: Gate seq={e['seq']} {mid}/{e['tool']}"
            gate_folge[mid].append(urteil.urteil)
            if (urteil.urteil == gate.AUSNAHME and e["tool"] == "entwurf_schreiben"
                    and zwischenbescheid_erlaubt(fall, urteil.gruende)):
                bescheid_erwartet.add(mid)
            if urteil.urteil != gate.ERLAUBT:
                beendet.add(mid)
            anzahl += 1
        elif art in {"tool_fehler", "tool_timeout", "tool_verweigert"}:
            beendet.add(mid)
        elif art == "lauf_abgebrochen":
            abgebrochen.add(mid)
        elif art == "tool_start":
            folge = gate_folge[mid]
            if not folge or folge[-1] != gate.ERLAUBT:
                return False, f"REPLAY ABWEICHUNG: Tool ohne erlaubendes Gate {mid}"
            gestartet.add((mid, e["tool"]))
        elif art == "tool_ende" and not e["ergebnis"].get("ok"):
            beendet.add(mid)
        elif art == "tool_ende" and e["tool"] == "akte_lesen":
            kid = faelle[mid].kunden_id.wert
            akte = tomllib.loads((snapshot / "data" / "kunden" / "akten" / (kid + ".toml")).read_text(
                encoding="utf-8"))
            erwartet = {"ok": True, "akte": {"kunden_id": akte["kunden_id"], "anrede": akte["anrede"]}}
            if e["ergebnis"] != erwartet:
                return False, f"REPLAY ABWEICHUNG: Akten-Ergebnis {mid}"
            anreden[mid] = akte["anrede"]
    if {mid for mid, mail in mails.items() if mail.mime_fehler} != isolierte:
        return False, "REPLAY ABWEICHUNG: MIME-Isolation fehlt"
    for mid, fall in faelle.items():
        if (mid not in beendet | abgebrochen and bescheid_eltern.get(mid) not in abgebrochen
                and len(gate_folge[mid]) != len(fall.plan)):
            return False, f"REPLAY ABWEICHUNG: Gate-Entscheidung fehlt {mid}"
    if bescheid_erwartet - bescheid_geplant - abgebrochen:
        return False, "REPLAY ABWEICHUNG: Zwischenbescheid fehlt"
    return True, f"REPLAY IDENTISCH ({anzahl} Gate-Entscheidungen, ohne Modell- oder Tool-Aufruf)"
