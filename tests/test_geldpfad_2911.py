"""Geldpfad 29.11.: Echtstart mit Deckel, Seriendeckel vor jedem Versuch, Mandatbindung des Retrys, N4.

Alles offline: Fake-Werkzeug (Unterprozess oder Funktion), lokaler HTTP-Server auf 127.0.0.1. Kein Provider.
"""
from __future__ import annotations

import http.server
import json
import multiprocessing
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from bueroagent import cli, mandate as mandat_mod, trace as trace_mod
from bueroagent.model import guthaben_claude as gc
from bueroagent.model.ausgabe import AusgabeUngueltig, pruefen
from bueroagent.model.guthaben_claude import (GuthabenClaudeAdapter, GuthabenHartStopp, KostenBuch,
                                              SerienDeckelErreicht, hoechstkosten_usd)
from bueroagent.model.mock import MockAdapter
from bueroagent.planner import SCHEMA
from bueroagent.runner import Lauf, LaufGesperrt
from bueroagent.uhr import VirtuelleUhr
from datetime import datetime

from tests.hilfen import REPO

N4 = REPO / "tests/fixtures/hackathon-2911/n4-doppelte-schluessel.json"
GUT = {"art": "rueckfrage", "freitext": "Danke."}
INFO = "claude-sonnet-5-5: 900 ein / 40 aus = 0.002200 $ (stop: end_turn)"
NACHRICHTEN = [{"rolle": "system", "text": "SYSTEM"}, {"rolle": "user", "text": "DATEN: Bitte Rückruf."}]


class Fake:
    """Ersetzt den Werkzeug-Unterprozess; zählt Aufrufe."""

    def __init__(self, antworten):
        self.antworten, self.aufrufe = list(antworten), 0

    def __call__(self, argv, env, zeitlimit_s, abgebrochen):
        self.aufrufe += 1
        code, aus, err = self.antworten.pop(0)
        if aus is not None:
            Path(argv[7]).write_text(aus, encoding="utf-8")
        return code, err


def _adapter(tmp_path, fake, buch=None, **kw):
    return GuthabenClaudeAdapter("sonnet", max_tokens=600, arbeitsordner=tmp_path / "io",
                                 kostenbuch=buch or KostenBuch(tmp_path / "kosten.jsonl"),
                                 sichtung=tmp_path / "sichtung", werkzeug=tmp_path / "werkzeug.py",
                                 python="/usr/bin/python3-fake", prozess=fake, **kw)


def _hoechst(nachrichten=NACHRICHTEN):
    a = _adapter(Path("/nicht/benutzt"), Fake([]))
    system, nutzer = a._texte(nachrichten, SCHEMA)
    return hoechstkosten_usd("sonnet", len(system.encode()) + len(nutzer.encode()), 600)


# --- N4: doppelte JSON-Schlüssel ---------------------------------------------------------------------

@pytest.mark.parametrize("rahmen", ["{}", "Hier die Antwort:\n{}\nDanke.", "```json\n{}\n```", "```\n{}\n```"])
def test_n4_fixture_doppelte_schluessel_abgelehnt_auch_mit_rahmen(rahmen):
    roh = N4.read_text(encoding="utf-8").strip()
    assert roh.count('"art"') == 2  # Fixture unverändert: zwei widersprüchliche art-Werte
    with pytest.raises(AusgabeUngueltig, match="doppelte_schluessel"):
        pruefen(rahmen.replace("{}", roh), SCHEMA)


def test_n4_doppelte_schluessel_verschachtelt_und_ohne_retry(tmp_path):
    with pytest.raises(AusgabeUngueltig, match="doppelte_schluessel"):
        pruefen('{"art":"rueckfrage","freitext":"Danke.","x":{"a":1,"a":2}}', SCHEMA)
    fake = Fake([(0, N4.read_text(encoding="utf-8"), INFO), (0, json.dumps(GUT), INFO)])
    with pytest.raises(AusgabeUngueltig, match="doppelte_schluessel"):
        _adapter(tmp_path, fake).antworte(NACHRICHTEN, SCHEMA, {})
    assert fake.aufrufe == 1  # Widerspruch ist kein Formatfehler: kein Retry


# --- G2: Seriendeckel vor jedem Versuch ------------------------------------------------------------

def test_seriendeckel_kleiner_rest_startet_keinen_prozess(tmp_path):
    buch = KostenBuch(tmp_path / "kosten.jsonl", deckel_usd=_hoechst() * 0.99)
    fake = Fake([(0, json.dumps(GUT), INFO)])
    with pytest.raises(SerienDeckelErreicht):
        _adapter(tmp_path, fake, buch).antworte(NACHRICHTEN, SCHEMA, {})
    assert fake.aufrufe == 0
    assert buch.hart_gestoppt().startswith("seriendeckel:")
    assert [e["art"] for e in buch.eintraege()] == ["hart_stopp"]
    with pytest.raises(GuthabenHartStopp):  # Serie bleibt gesperrt, auch mit neuem Adapter
        _adapter(tmp_path, Fake([(0, json.dumps(GUT), INFO)]), buch).antworte(NACHRICHTEN, SCHEMA, {})


def test_seriendeckel_bindet_format_retry(tmp_path):
    # Erster Versuch passt, der Retry (größere Eingabe) nicht mehr: kein zweiter Prozess.
    # a) leere Antwort zu 0 $: Rest reicht für den Retry → zweiter Aufruf läuft
    buch = KostenBuch(tmp_path / "kosten.jsonl", deckel_usd=_hoechst() * 1.5)
    fake = Fake([(0, "", INFO.replace("0.002200", "0.000000")), (0, json.dumps(GUT), INFO)])
    assert _adapter(tmp_path, fake, buch).antworte(NACHRICHTEN, SCHEMA, {}) == GUT
    assert fake.aufrufe == 2
    # b) unbekannte Abrechnung (Exit 5) zählt mit Höchstkosten → nächster Versuch passt nicht mehr
    buch2 = KostenBuch(tmp_path / "k2.jsonl", deckel_usd=_hoechst() * 1.5)
    with pytest.raises(gc.ModellFehler, match="exit 5"):
        _adapter(tmp_path, Fake([(5, None, "netz")]), buch2).antworte(NACHRICHTEN, SCHEMA, {})
    assert buch2.summe_usd() == pytest.approx(_hoechst(), rel=1e-3)
    with pytest.raises(SerienDeckelErreicht):
        _adapter(tmp_path, Fake([(0, json.dumps(GUT), INFO)]), buch2).antworte(NACHRICHTEN, SCHEMA, {})


def test_seriendeckel_retry_einzeln_verweigert(tmp_path):
    # Erster Versuch kostet echte 0,002 $, ist aber leer; Rest reicht nicht für die Höchstkosten des Retrys.
    h = _hoechst()
    buch = KostenBuch(tmp_path / "kosten.jsonl", deckel_usd=h + 0.0021)
    fake = Fake([(0, "", INFO), (0, json.dumps(GUT), INFO)])
    with pytest.raises(SerienDeckelErreicht):
        _adapter(tmp_path, fake, buch).antworte(NACHRICHTEN, SCHEMA, {})
    assert fake.aufrufe == 1
    assert buch.summe_usd() <= buch.deckel_usd


def test_seriendeckel_offene_reservierung_anderer_buecher_zaehlt(tmp_path):
    h = _hoechst()
    anderes = KostenBuch(tmp_path / "a" / "kosten.jsonl")
    anderes.schreiben({"art": "reserviert", "id": "offen", "modell": "sonnet", "usd": h})  # Aufrufer starb
    buch = KostenBuch(tmp_path / "b" / "kosten.jsonl", deckel_usd=h * 1.9,
                      mitlesen=lambda: sorted(tmp_path.glob("*/kosten.jsonl")), sperre=tmp_path / "kosten.lock")
    fake = Fake([(0, json.dumps(GUT), INFO)])
    with pytest.raises(SerienDeckelErreicht):
        _adapter(tmp_path, fake, buch).antworte(NACHRICHTEN, SCHEMA, {})
    assert fake.aufrufe == 0


def _parallel_reservieren(args):
    pfad, sperre, deckel, nr, start = args
    buch = KostenBuch(Path(pfad), mitlesen=lambda: sorted(Path(pfad).parent.parent.glob("*/kosten.jsonl")),
                      deckel_usd=deckel, sperre=Path(sperre))
    while time.time() < start:
        time.sleep(0.001)
    try:
        buch.reservieren(f"r{nr}", "sonnet", 0.30)
        return "ok"
    except SerienDeckelErreicht:
        return "deckel"
    except GuthabenHartStopp:
        return "gestoppt"


@pytest.mark.parametrize("art", ["threads", "prozesse"])
def test_seriendeckel_parallel_genau_einer(tmp_path, art):
    # Deckel 0,50 $, je Versuch 0,30 $: von acht gleichzeitigen Versuchen darf genau einer starten.
    sperre = tmp_path / "kosten.lock"
    start = time.time() + 0.5
    auftraege = [(str(tmp_path / f"g{i}" / "kosten.jsonl"), str(sperre), 0.50, i, start) for i in range(8)]
    if art == "threads":
        ergebnisse = [None] * 8

        def lauf(i):
            ergebnisse[i] = _parallel_reservieren(auftraege[i])
        ts = [threading.Thread(target=lauf, args=(i,)) for i in range(8)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
    else:
        with multiprocessing.get_context("spawn").Pool(8) as pool:
            ergebnisse = pool.map(_parallel_reservieren, auftraege)
    assert ergebnisse.count("ok") == 1, ergebnisse
    gesamt = KostenBuch(tmp_path / "_summe.jsonl", mitlesen=lambda: sorted(tmp_path.glob("*/kosten.jsonl")))
    assert gesamt.summe_usd() == pytest.approx(0.30)


def test_kostenbuch_deckel_unplausibel_abgelehnt(tmp_path):
    for wert in (0, -1, float("nan"), float("inf"), True):
        with pytest.raises(ValueError):
            KostenBuch(tmp_path / "k.jsonl", deckel_usd=wert)


# --- G3: Mandat bindet den Format-Retry ------------------------------------------------------------

@pytest.mark.parametrize("retries,erwartet", [(0, 1), (1, 2), (2, 3)])
def test_format_retry_folgt_mandatswert(tmp_path, retries, erwartet):
    fake = Fake([(0, "", INFO)] * 4)
    a = _adapter(tmp_path, fake)
    a.format_retries_binden(retries)
    with pytest.raises(AusgabeUngueltig):
        a.antworte(NACHRICHTEN, SCHEMA, {})
    assert fake.aufrufe == erwartet
    reserviert = sum(e["usd"] for e in a.kostenbuch.eintraege() if e["art"] == "reserviert")
    assert reserviert * 100 <= a.budgetbedarf(NACHRICHTEN, SCHEMA, {})["kosten_cent"]


def test_budgetbedarf_waechst_mit_retries(tmp_path):
    a = _adapter(tmp_path, Fake([]))
    bedarf = []
    for n in (0, 1, 2):
        a.format_retries_binden(n)
        bedarf.append(a.budgetbedarf(NACHRICHTEN, SCHEMA, {}))
    assert bedarf[0]["kosten_cent"] <= bedarf[1]["kosten_cent"] <= bedarf[2]["kosten_cent"]
    assert bedarf[0]["tokens"] < bedarf[1]["tokens"] < bedarf[2]["tokens"]
    for falsch in (-1, 6, True, 1.0):
        with pytest.raises(ValueError):
            a.format_retries_binden(falsch)


def _mandat_mit(tmp_path, **ersetzen) -> Path:
    basis = tmp_path / "basis"
    basis.mkdir()
    for name in ("data", "profil.example.toml"):
        quelle = REPO / name
        ziel = basis / name
        if quelle.is_dir():
            import shutil
            shutil.copytree(quelle, ziel)
        elif quelle.exists():
            ziel.write_bytes(quelle.read_bytes())
    text = (REPO / "mandate.toml").read_text(encoding="utf-8")
    for alt, neu in ersetzen.items():
        zeile = next(z for z in text.splitlines() if z.startswith(alt + " ="))
        text = text.replace(zeile, f"{alt} = {neu}")
    (basis / "mandate.toml").write_text(text, encoding="utf-8")
    return basis


@pytest.mark.parametrize("wert", [-1, 6])
def test_mandat_retry_ausserhalb_grenze_abgelehnt(tmp_path, wert):
    basis = _mandat_mit(tmp_path, max_retries_je_aktion=wert)
    with pytest.raises(mandat_mod.MandatFehler):
        mandat_mod.laden(basis / "mandate.toml")


class EchtFake(MockAdapter):
    """Echt markierter Mock (keine Kosten), um Deckel- und Bindungslogik des Runners offline zu prüfen."""
    echt = True

    def __init__(self):
        super().__init__(REPO / "data" / "mock_drehbuch.json")
        self.format_retries = None

    def format_retries_binden(self, n):
        self.format_retries = n


def _lauf(tmp_path, basis, adapter, **kw):
    return Lauf(basis, tmp_path / "runs", "t1", adapter,
                VirtuelleUhr(datetime.fromisoformat(cli.DEMO_START)), **kw)


def test_runner_echt_ohne_deckel_startet_nicht(tmp_path):
    with pytest.raises(LaufGesperrt, match="ohne Kostendeckel"):
        _lauf(tmp_path, REPO, EchtFake()).starten()
    assert not (tmp_path / "runs" / "t1" / "trace.jsonl").exists()


@pytest.mark.parametrize("mandat_cent,cli_cent,erwartet", [(0, 50, 50), (30, 50, 30), (80, 50, 50), (40, None, 40)])
def test_runner_deckel_kleinerer_gilt_und_retry_gebunden(tmp_path, mandat_cent, cli_cent, erwartet):
    basis = _mandat_mit(tmp_path, kostenlimit_cent_je_lauf=mandat_cent, max_retries_je_aktion=1)
    a = EchtFake()
    lauf = _lauf(tmp_path, basis, a, kostendeckel_cent=cli_cent)
    lauf.starten()
    try:
        assert lauf.budget.limits["kosten_cent"] == erwartet
        assert a.format_retries == 1
        ev = [e for e in trace_mod.lesen(lauf.lauf_dir / "trace.jsonl") if e["art"] == "kostendeckel"]
        assert ev and ev[0]["kosten_cent"] == erwartet and ev[0]["max_retries_je_aktion"] == 1
    finally:
        lauf.trace.schliessen()


def test_runner_mock_behaelt_mandatswert(tmp_path):
    lauf = _lauf(tmp_path, REPO, MockAdapter(REPO / "data" / "mock_drehbuch.json"))
    lauf.starten()
    try:
        assert lauf.budget.limits["kosten_cent"] == 0
    finally:
        lauf.trace.schliessen()


# --- G1: uv run agent -------------------------------------------------------------------------------

FAKE_TOOL = r'''import argparse, json, sys, time, os
sys.path.insert(0, {src!r})
from bueroagent.model.mock import PostfachMockAdapter
p = argparse.ArgumentParser()
t = p.add_subparsers(dest="befehl", required=True).add_parser("text")
for a in ("--ein", "--aus", "--system", "--modell"):
    t.add_argument(a)
t.add_argument("--max-tokens", type=int)
a = p.parse_args()
time.sleep(float(os.environ.get("FAKE_VERZOEGERUNG", "0")))
ein = open(a.ein, encoding="utf-8").read()
open(a.aus, "w", encoding="utf-8").write(json.dumps(PostfachMockAdapter.klassifizieren([{{"rolle": "user", "text": ein}}])))
print(f"fake-{{a.modell}}: {{len(ein.encode())}} ein / 40 aus = 0.001000 $ (stop: end_turn)", file=sys.stderr)
'''


@pytest.fixture
def fake_kit(tmp_path, monkeypatch):
    werkzeug = tmp_path / "fake_guthaben.py"
    werkzeug.write_text(FAKE_TOOL.format(src=str(REPO / "src")), encoding="utf-8")
    monkeypatch.setenv("BUEROAGENT_GUTHABEN_WERKZEUG", str(werkzeug))
    monkeypatch.delenv(gc.SCHLUESSEL_VARIABLE, raising=False)
    return werkzeug


def test_agent_ohne_zugang_startet_nicht(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("BUEROAGENT_GUTHABEN_WERKZEUG", raising=False)
    monkeypatch.delenv(gc.SCHLUESSEL_VARIABLE, raising=False)
    monkeypatch.setattr(gc, "STANDARD_WERKZEUG", tmp_path / "fehlt.py")
    assert cli.agent(["--basis", str(REPO), "--runs", str(tmp_path / "runs")]) == 2
    assert "kein Modellzugang" in capsys.readouterr().err and not (tmp_path / "runs").exists()
    assert gc.zugang_waehlen("auto") is None


@pytest.mark.parametrize("usd", ["0", "-1", "2.01", "nan", "0.001"])
def test_agent_ohne_gueltigen_deckel_startet_nicht(tmp_path, fake_kit, usd, capsys):
    assert cli.agent(["--basis", str(REPO), "--runs", str(tmp_path / "runs"), "--max-usd", usd]) == 2
    assert not (tmp_path / "runs").exists()


def test_zugang_reihenfolge(tmp_path, monkeypatch):
    werkzeug = tmp_path / "w.py"
    werkzeug.write_text("")
    monkeypatch.setattr(gc, "STANDARD_WERKZEUG", tmp_path / "fehlt.py")
    monkeypatch.delenv("BUEROAGENT_GUTHABEN_WERKZEUG", raising=False)
    monkeypatch.setenv(gc.SCHLUESSEL_VARIABLE, "FAKE-NICHT-ECHT")
    assert gc.zugang_waehlen("auto") == ("schluessel", gc.DIREKT_WERKZEUG)
    assert gc.zugang_waehlen("kit") is None
    monkeypatch.setenv("BUEROAGENT_GUTHABEN_WERKZEUG", str(werkzeug))
    assert gc.zugang_waehlen("auto") == ("kit-guthaben", werkzeug)
    assert gc.zugang_waehlen("schluessel") == ("schluessel", gc.DIREKT_WERKZEUG)


def test_agent_voller_lauf_mit_fake_werkzeug_verified(tmp_path, fake_kit, capsys):
    rc = cli.agent(["--basis", str(REPO), "--runs", str(tmp_path / "runs"), "--lauf-id", "echt1",
                    "--uhr-start", cli.DEMO_START, "--max-usd", "0.5"])
    out = capsys.readouterr().out
    assert rc == 0, out
    lauf = tmp_path / "runs" / "echt1"
    assert trace_mod.verify(lauf / "trace.jsonl", lauf / "ANKER.txt")[0]
    assert "VERIFIED" in out and "Kostendeckel 50 Cent" in out
    budget = json.loads((lauf / "budget.json").read_text())
    assert budget["limits"]["kosten_cent"] == 50 and budget["verbucht"]["kosten_cent"] <= 50
    buch = KostenBuch(lauf / "kosten.jsonl")
    assert buch.summe_usd() == pytest.approx(0.001 * len(
        [e for e in buch.eintraege() if e["art"] == "aufruf"]))
    start = trace_mod.lesen(lauf / "trace.jsonl")[0]
    assert start["echt"] is True and start["adapter"] == "claude-kit-guthaben-sonnet"


def test_agent_not_aus_stoppt_laufenden_modellaufruf(tmp_path, fake_kit):
    env = dict(os.environ, FAKE_VERZOEGERUNG="30", PYTHONPATH=str(REPO / "src"))
    runs = tmp_path / "runs"
    proc = subprocess.Popen([sys.executable, "-c", "import sys; from bueroagent.cli import agent; "
                             "sys.exit(agent(sys.argv[1:]))", "--basis", str(REPO), "--runs", str(runs),
                             "--lauf-id", "stop1", "--max-usd", "0.5"], env=env, cwd=REPO,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    lauf = runs / "stop1"
    frist = time.monotonic() + 20
    while time.monotonic() < frist and not list((lauf / "modell-io").glob("anfrage-*")):
        time.sleep(0.05)
    assert list((lauf / "modell-io").glob("anfrage-*")), "Modellaufruf nicht gestartet"
    t0 = time.monotonic()
    (lauf / "STOP").write_text("")
    out, _ = proc.communicate(timeout=20)
    assert time.monotonic() - t0 < 10, "Not-Aus hat den 30-s-Aufruf nicht abgebrochen"
    assert proc.returncode == 3, out
    assert (lauf / "STOPPED").exists() and "KILL:" in out
    ev = trace_mod.lesen(lauf / "trace.jsonl")
    assert not any(e["art"] == "veroeffentlicht" for e in ev)
    aufrufe = [e for e in KostenBuch(lauf / "kosten.jsonl").eintraege() if e["art"] == "aufruf"]
    assert aufrufe and aufrufe[-1].get("abbruch") == "ModellAbgebrochen" and aufrufe[-1]["geschaetzt"]


# --- Portabler Direktzugang (lokaler Fake-Server) --------------------------------------------------

class _Server(http.server.BaseHTTPRequestHandler):
    antwort: dict = {}
    code = 200
    empfangen: list = []

    def do_POST(self):
        laenge = int(self.headers["content-length"])
        type(self).empfangen.append({"key": self.headers.get("x-api-key"),
                                     "body": json.loads(self.rfile.read(laenge))})
        roh = json.dumps(type(self).antwort).encode()
        self.send_response(type(self).code)
        self.send_header("content-type", "application/json")
        self.end_headers()
        self.wfile.write(roh)

    def log_message(self, *a):
        pass


@pytest.fixture
def server():
    _Server.empfangen = []
    s = http.server.HTTPServer(("127.0.0.1", 0), _Server)
    t = threading.Thread(target=s.serve_forever, daemon=True)
    t.start()
    yield s
    s.shutdown()


def _direkt(tmp_path, url, schluessel):
    (tmp_path / "ein.txt").write_text("Bitte Rückruf.", encoding="utf-8")
    (tmp_path / "sys.txt").write_text("SYSTEM", encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
    env.pop(gc.SCHLUESSEL_VARIABLE, None)
    if url:
        env["BUEROAGENT_DIREKT_TEST_URL"] = url
    if schluessel:
        env[gc.SCHLUESSEL_VARIABLE] = schluessel
    return subprocess.run([sys.executable, "-I", str(gc.DIREKT_WERKZEUG), "text", "--ein", str(tmp_path / "ein.txt"),
                           "--aus", str(tmp_path / "aus.txt"), "--modell", "sonnet", "--max-tokens", "50",
                           "--system", str(tmp_path / "sys.txt")], env=env, capture_output=True, text=True, timeout=30)


def test_direkt_werkzeug_vertrag(tmp_path, server):
    _Server.code, _Server.antwort = 200, {"content": [{"type": "text", "text": json.dumps(GUT)}],
                                          "usage": {"input_tokens": 120, "output_tokens": 30}, "stop_reason": "end_turn"}
    url = f"http://127.0.0.1:{server.server_address[1]}/v1/messages"
    r = _direkt(tmp_path, url, "FAKE-SCHLUESSEL-123456")
    assert r.returncode == 0, r.stderr
    assert json.loads((tmp_path / "aus.txt").read_text()) == GUT
    treffer = gc._INFO.search(r.stderr)
    assert treffer and float(treffer["usd"]) == pytest.approx((120 * 2 + 30 * 10) / 1e6)
    gesendet = _Server.empfangen[-1]
    assert gesendet["key"] == "FAKE-SCHLUESSEL-123456" and gesendet["body"]["model"] == "claude-sonnet-5-5"
    assert gesendet["body"]["system"] == "SYSTEM" and "FAKE-SCHLUESSEL" not in r.stderr + r.stdout


def test_direkt_werkzeug_fehlerpfade(tmp_path, server):
    url = f"http://127.0.0.1:{server.server_address[1]}/v1/messages"
    assert _direkt(tmp_path, url, None).returncode == 3  # kein Schlüssel → harter Stopp im Adapter
    assert _direkt(tmp_path, "https://example.org/v1/messages", "X").returncode == 2  # nur 127.0.0.1 für Tests
    _Server.code = 401
    _Server.antwort = {"error": {"type": "authentication_error", "message": "key FAKE-SCHLUESSEL-123456 falsch"}}
    r = _direkt(tmp_path, url, "FAKE-SCHLUESSEL-123456")
    assert r.returncode == 5 and "FAKE-SCHLUESSEL" not in r.stderr and "***" in r.stderr
    _Server.code, _Server.antwort = 200, {"content": [], "usage": {"input_tokens": 5, "output_tokens": 0}}
    assert _direkt(tmp_path, url, "X").returncode == 5
    assert not (tmp_path / "aus.txt").exists()


# --- G2 im Serientreiber ----------------------------------------------------------------------------

def test_treiber_negativsuite_seriendeckel_vor_erstem_versuch(tmp_path):
    from tests.test_echtmodell_backends import _fake_werkzeug, _run_echtmodell
    rl = _run_echtmodell()
    werkzeug = _fake_werkzeug(tmp_path / "fake", usd=0.0)
    erg = rl.negative_suite(tmp_path / "lauf", werkzeug, "sonnet", 600, 0.0001)  # Rest < Höchstkosten
    assert str(erg["abbruch"]).startswith("seriendeckel:")
    assert not (tmp_path / "fake" / "zaehler.txt").exists()  # kein einziger Werkzeugstart
    assert (tmp_path / "lauf" / "kosten.lock").exists()  # gemeinsame Seriensperre


def test_treiber_negativsuite_retry_folgt_mandat(tmp_path, monkeypatch):
    from tests.test_echtmodell_backends import _fake_werkzeug, _run_echtmodell
    rl = _run_echtmodell()
    gesehen = []
    echt = rl.GuthabenClaudeAdapter

    class Spion(echt):
        def __init__(self, *a, **kw):
            super().__init__(*a, **kw)
            gesehen.append(self.format_retries)
    monkeypatch.setattr(rl, "GuthabenClaudeAdapter", Spion)
    rl.negative_suite(tmp_path / "lauf", _fake_werkzeug(tmp_path / "fake"), "haiku", 600, 20.0)
    assert gesehen and set(gesehen) == {mandat_mod.laden(REPO / "mandate.toml").max_retries_je_aktion}


# --- Codex-Gegenlese 29.11.: Regressionen -------------------------------------------------------------

def test_not_aus_waehrend_reservierung_startet_keinen_prozess(tmp_path):
    fake = Fake([(0, json.dumps(GUT), INFO)])
    adapter_ref = []

    class LangsamesBuch(KostenBuch):
        def reservieren(self, *a, **kw):
            super().reservieren(*a, **kw)
            adapter_ref[0].abbrechen()  # Not-Aus kommt, während die Sperre gehalten wurde

    a = _adapter(tmp_path, fake, LangsamesBuch(tmp_path / "kosten.jsonl", deckel_usd=1.0))
    adapter_ref.append(a)
    with pytest.raises(gc.ModellAbgebrochen):
        a.antworte(NACHRICHTEN, SCHEMA, {})
    assert fake.aufrufe == 0
    aufruf = [e for e in a.kostenbuch.eintraege() if e["art"] == "aufruf"]
    assert aufruf and aufruf[0]["abbruch"] == "vor_prozessstart" and aufruf[0]["usd"] == 0.0
    assert a.kostenbuch.summe_usd() == 0.0


def test_prozess_startet_nicht_wenn_schon_abgebrochen(tmp_path):
    with pytest.raises(gc.ModellAbgebrochen):
        gc._prozess([sys.executable, "-c", "open(%r,'w').write('x')" % str(tmp_path / "lief")], {}, 5, lambda: True)
    assert not (tmp_path / "lief").exists()


@pytest.mark.parametrize("roh", [
    '{"art":"rueckfrage","freitext":"Danke."} {"art":"termin","freitext":"Danke."}',
    'Variante A: {"art":"rueckfrage","freitext":"Danke."}\nVariante B: {"art":"ablehnung","freitext":"Danke."}',
])
def test_mehrere_objekte_mehrdeutig_nie_ausgewaehlt_retry_gedeckelt(tmp_path, roh):
    with pytest.raises(AusgabeUngueltig, match="mehrere_objekte"):
        pruefen(roh, SCHEMA)
    # Retry erlaubt (Vertrag test_p6), aber höchstens so oft wie das Mandat bindet; nie Auswahl.
    fake = Fake([(0, roh, INFO)] * 3)
    a = _adapter(tmp_path, fake)
    a.format_retries_binden(2)
    with pytest.raises(AusgabeUngueltig, match="mehrere_objekte"):
        a.antworte(NACHRICHTEN, SCHEMA, {})
    assert fake.aufrufe == 3


@pytest.mark.parametrize("usd,cent", [(0.499999999, 49), (0.5, 50), (0.29, 29), (2.0, 200), (0.01, 1), (1.999, 199)])
def test_deckel_wird_nie_aufgerundet(usd, cent):
    assert cli._deckel_cent(usd) == cent
