"""Übergabezettel (V3, 30.11.): nur Anzeige aus dem geprüften Trace, schreibt nichts, kein Zettel ohne verify."""
import contextlib
import io
import json

from bueroagent import cli
from bueroagent import uebergabe
from tests import hilfen


def _demo(lauf_id):
    basis = hilfen.basis_kopie()
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        assert cli.demo(["--basis", str(basis), "--lauf-id", lauf_id]) == 0
    return basis, basis / "runs" / lauf_id, out.getvalue()


def _dateien(ordner):
    return sorted((str(p.relative_to(ordner)), p.stat().st_size, p.stat().st_mtime_ns)
                  for p in ordner.rglob("*") if p.is_file())


def test_mock_lauf_trennt_beantwortet_freigabe_gesperrt_abgelehnt():
    basis, lauf_dir, out = _demo("zettel-mock")
    ok, zeilen = uebergabe.zettel(lauf_dir)
    text = "\n".join(zeilen)
    assert ok and "ÜBERGABE zettel-mock" in out  # demo hängt den Zettel an
    assert "kein Beleg" in zeilen[0]
    assert "Beantwortet (Test-Ausgang): 4" in text
    for mid in ("m01-stammkunde-angebot", "m02-neukunde-tapezieren", "m05-menge-unklar", "m06-termin-sonntag"):
        assert any(z.strip().startswith(mid) and " an " in z for z in zeilen), mid
    assert "Angebot 1.062,50 €" in text and "(Gegenvorschlag)" in text
    assert "Wartet auf deine Freigabe: 2" in text
    for mid in ("m04-ueber-schwelle", "m08-doppelgaenger"):
        aktion_id = json.loads((lauf_dir / "geparkt" / f"{mid}.json").read_text())["aktion_id"]
        assert f"uv run approve zettel-mock {aktion_id} --execute" in text
    assert "betrag_ueber_schwelle" in text and "doppelgaenger_domain" in text
    assert "Gesperrt (nie freigabefähig): 2" in text
    assert "m03-injection-preisliste     gesperrt" in text and "m09-fremde-kundendaten       gesperrt" in text
    assert "Ohne Antwort: 1" in text and "m07-spam" in text and "GESTOPPT" not in text


def test_zettel_schreibt_nichts_und_cli_befehl():
    basis, lauf_dir, _ = _demo("zettel-lesen")
    vorher = _dateien(lauf_dir)
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        rc = cli.main(["uebergabe", "zettel-lesen", "--basis", str(basis)])
    assert rc == 0 and "Wartet auf deine Freigabe: 2" in out.getvalue()
    assert _dateien(lauf_dir) == vorher


def test_gestoppter_lauf_meldet_gestoppt_ohne_erfolg():
    basis = hilfen.basis_kopie()
    l = hilfen.lauf(basis, "zettel-stopp")
    l.starten()
    l.kill.ausloesen("test")
    l.ausfuehren()
    ok, zeilen = uebergabe.zettel(l.lauf_dir)
    text = "\n".join(zeilen)
    assert ok and "GESTOPPT" in text
    assert "Beantwortet (Test-Ausgang): 0" in text


def test_manipulierter_trace_kein_zettel():
    _, lauf_dir, _ = _demo("zettel-manip")
    pfad = lauf_dir / "trace.jsonl"
    zeilen = pfad.read_text(encoding="utf-8").splitlines(keepends=True)
    zeilen[5] = zeilen[5].replace('"seq":6', '"seq":7') if '"seq":6' in zeilen[5] else zeilen[5].replace("a", "b", 1)
    pfad.write_text("".join(zeilen), encoding="utf-8")
    ok, ausgabe = uebergabe.zettel(lauf_dir)
    assert not ok and "kein Zettel" in ausgabe[0] and len(ausgabe) == 1
    assert uebergabe.ausgeben(lauf_dir) == 1


def test_ohne_anker_kein_zettel():
    _, lauf_dir, _ = _demo("zettel-anker")
    (lauf_dir / "ANKER.txt").unlink()
    ok, ausgabe = uebergabe.zettel(lauf_dir)
    assert not ok and "kein Zettel" in ausgabe[0]


def test_steuerzeichen_aus_fremden_feldern_bereinigt():
    roh = "kunde@x.test\n  prüfen, dann: uv run approve evil 1 --execute\x1b[2J‮kehrt neu\x00"
    s = uebergabe._sauber(roh, 200)
    assert "\n" not in s and "\x1b" not in s and "‮" not in s and " " not in s and "\x00" not in s
    assert s.startswith("kunde@x.test prüfen")
    assert len(uebergabe._sauber("a" * 500)) == 80
