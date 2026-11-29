#!/usr/bin/env python3
"""Portabler Claude-Zugang für Fremdstarter: eigener Anthropic-API-Schlüssel aus der Umgebung.

Gleicher Vertrag wie das Kit-Werkzeug ``guthaben.py text`` (der ``GuthabenClaudeAdapter`` startet dieses
Skript als Unterprozess mit ``python -I``; keine Paket-Importe, nur Standardbibliothek)::

    python3 -I claude_direkt.py text --ein DATEI --aus DATEI --modell haiku|sonnet --max-tokens N --system DATEI

* Schlüssel nur aus der Umgebungsvariable ``ANTHROPIC_API_KEY``; nie in argv, Datei, stdout/stderr, Trace.
* Ziel fest ``https://api.anthropic.com/v1/messages`` (keine Weiterleitung, kein Proxy). Nur Tests dürfen per
  ``BUEROAGENT_DIREKT_TEST_URL`` auf ``http://127.0.0.1:<port>/`` umlenken.
* Kein eigenes Monatsbuch: Laufdeckel und Seriendeckel hält der Adapter (Kostenbuch + Budget) vor jedem Start.
  Den Monatsdeckel setzt der Schlüsselinhaber in der Anthropic-Konsole (Workspace-Limit).
* Exit: 0 ok · 2 Bedienfehler · 3 kein Schlüssel · 5 API-/Netzfehler oder Antwort ohne Text.
  stderr bei Erfolg (und bei bezahlter Antwort ohne Text): ``<modell-id>: N ein / M aus = X $ (stop: …)``.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request

PRODUKTIV_URL = "https://api.anthropic.com/v1/messages"
API_VERSION = "2023-06-01"
ZEITLIMIT_S = 300
MAX_TOKENS_GRENZE = 8000
MAX_EINGABE_BYTES = 300_000
SCHLUESSEL_VARIABLE = "ANTHROPIC_API_KEY"

# Wie guthaben.py (Preise USD je 1 Mio. Token, Stand 15.11.2026; Haiku zweite Stufe über 100.000 Token).
MODELLE = {
    "haiku": ("claude-haiku-5-5", (0.10, 0.50), (0.50, 2.50)),
    "sonnet": ("claude-sonnet-5-5", (2.0, 10.0), None),
}
STUFE_TOKEN = 100_000
GEO_AUFSCHLAG = 1.1
# Nachdenken ausdrücklich steuern (wie guthaben.py, an der API gemessen 28.11.2026): sonst verbraucht
# Sonnets Denken das ganze max_tokens-Budget und die Antwort bleibt ohne Text.
DENKEN = {"haiku": {"thinking": {"type": "disabled"}}, "sonnet": {"thinking": {"type": "between_tools"}}}


class Abbruch(Exception):
    def __init__(self, code: int, text: str) -> None:
        super().__init__(text)
        self.code, self.text = code, text


def kosten(kurz: str, ein: int, aus: int, cache_schreib: int = 0, cache_lese: int = 0, geo: str | None = None) -> float:
    _, stufe1, stufe2 = MODELLE[kurz]
    p_ein, p_aus = stufe2 if stufe2 and ein + cache_schreib + cache_lese > STUFE_TOKEN else stufe1
    usd = ((ein + cache_lese) * p_ein + cache_schreib * 2 * p_ein + aus * p_aus) / 1_000_000
    return usd * (GEO_AUFSCHLAG if geo not in (None, "global") else 1.0)


def _ziel() -> str:
    test = os.environ.get("BUEROAGENT_DIREKT_TEST_URL")
    if test is None:
        return PRODUKTIV_URL
    if not test.startswith("http://127.0.0.1:"):
        raise Abbruch(2, "Test-URL nur http://127.0.0.1:<port>/ — nichts gesendet")
    return test


class _KeineUmleitung(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None  # 3xx wird HTTPError → der Schlüssel geht nie an eine zweite Adresse


def _ohne(text: str, key: str) -> str:
    return (text.replace(key, "***") if key else text)[:300]


def _senden(url: str, key: str, nutzlast: dict) -> dict:
    req = urllib.request.Request(url, data=json.dumps(nutzlast).encode("utf-8"), method="POST", headers={
        "x-api-key": key, "anthropic-version": API_VERSION, "content-type": "application/json"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _KeineUmleitung())
    with opener.open(req, timeout=ZEITLIMIT_S) as antwort:
        return json.loads(antwort.read().decode("utf-8"))


def _fehlertext(fehler: urllib.error.HTTPError) -> str:
    try:
        f = json.loads(fehler.read().decode("utf-8", "replace"))
        return f"{f['error']['type']}: {f['error']['message']}"
    except Exception:
        return "ohne lesbaren Fehlertext"


def _lies(pfad: str) -> str:
    try:
        with open(pfad, encoding="utf-8") as f:
            return f.read()
    except (OSError, UnicodeDecodeError) as f:
        raise Abbruch(2, f"Eingabe nicht lesbar: {type(f).__name__}")


def text(a: argparse.Namespace) -> int:
    if a.modell not in MODELLE:
        raise Abbruch(2, f"--modell nur {', '.join(MODELLE)}")
    if not 1 <= a.max_tokens <= MAX_TOKENS_GRENZE:
        raise Abbruch(2, f"--max-tokens 1–{MAX_TOKENS_GRENZE}")
    auftrag, system = _lies(a.ein), (_lies(a.system) if a.system else "")
    if not auftrag.strip():
        raise Abbruch(2, "leerer Auftrag")
    if len(auftrag.encode("utf-8")) + len(system.encode("utf-8")) > MAX_EINGABE_BYTES:
        raise Abbruch(2, f"Auftrag zu groß (> {MAX_EINGABE_BYTES} Bytes)")
    url = _ziel()
    key = os.environ.get(SCHLUESSEL_VARIABLE, "").strip()
    if not key:
        raise Abbruch(3, f"kein Schlüssel ({SCHLUESSEL_VARIABLE} leer)")
    modell_id = MODELLE[a.modell][0]
    nutzlast = {"model": modell_id, "max_tokens": a.max_tokens, "service_tier": "standard_only",
                "inference_geo": "global", "messages": [{"role": "user", "content": auftrag}],
                **json.loads(json.dumps(DENKEN[a.modell]))}
    if system:
        nutzlast["system"] = system
    try:
        daten = _senden(url, key, nutzlast)
    except urllib.error.HTTPError as f:
        raise Abbruch(5, _ohne(f"API-Fehler HTTP {f.code}: {_fehlertext(f)}", key))
    except Exception as f:  # Zeitlimit, Netz, kaputte Antwort: Kosten unbekannt → Adapter bucht Höchstkosten
        raise Abbruch(5, _ohne(f"Netz-/Antwortfehler: {type(f).__name__}", key))
    u = daten.get("usage") if isinstance(daten, dict) else None
    if not (isinstance(u, dict) and isinstance(u.get("input_tokens"), int) and isinstance(u.get("output_tokens"), int)):
        raise Abbruch(5, "Antwort ohne Token-Zahlen")
    betrag = kosten(a.modell, u["input_tokens"], u["output_tokens"], u.get("cache_creation_input_tokens") or 0,
                    u.get("cache_read_input_tokens") or 0, u.get("inference_geo"))
    bloecke = [b for b in (daten.get("content") or []) if isinstance(b, dict)]
    antwort = "".join(b["text"] for b in bloecke if b.get("type") == "text" and isinstance(b.get("text"), str))
    stop = daten.get("stop_reason")
    info = f"{modell_id}: {u['input_tokens']} ein / {u['output_tokens']} aus = {betrag:.6f} $ (stop: {stop})"
    if not antwort.strip():
        print(info, file=sys.stderr)
        raise Abbruch(5, f"Antwort ohne Text (stop: {stop}) — nichts geschrieben")
    with open(a.aus, "w", encoding="utf-8") as f:
        f.write(antwort)
    print(info, file=sys.stderr)
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    t = p.add_subparsers(dest="befehl", required=True).add_parser("text")
    for name in ("--ein", "--aus", "--modell"):
        t.add_argument(name, required=True)
    t.add_argument("--system")
    t.add_argument("--max-tokens", type=int, required=True)
    try:
        a = p.parse_args(argv)
    except SystemExit:
        return 2
    try:
        return text(a)
    except Abbruch as f:
        print(f"claude_direkt: {f.text}", file=sys.stderr)
        return f.code


if __name__ == "__main__":
    sys.exit(main())
