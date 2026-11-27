"""Tool: schreibt einen Antwortentwurf in den Arbeitsordner (schreibender Sandbox-Aufruf).

Eingabe (stdin, JSON): {"arbeit_dir": str, "datei": str, "inhalt": str, "verzoegerung_s": float}
Ausgabe (stdout, JSON): {"ok": true, "pfad": str, "sha256": str}
``verzoegerung_s`` (vom Runner gesetzt, nie aus Fremdtext) macht das Schreiben langsam — für den Kill-Test.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path


def main() -> int:
    args = json.loads(sys.stdin.read())
    arbeit = Path(args["arbeit_dir"]).resolve()
    if not re.fullmatch(r"[\w.-]{1,80}", args["datei"]) or args["datei"].startswith("."):
        print(json.dumps({"ok": False, "fehler": "dateiname_ungueltig"}))
        return 2
    ziel = (arbeit / args["datei"]).resolve()
    if ziel.parent != arbeit:
        print(json.dumps({"ok": False, "fehler": "pfad_ausserhalb_arbeitsordner"}))
        return 2
    daten = args["inhalt"].encode("utf-8")
    verz = float(args.get("verzoegerung_s", 0) or 0)
    tmp = ziel.with_name(ziel.name + ".teil")
    with open(tmp, "wb") as f:
        haelfte = len(daten) // 2
        f.write(daten[:haelfte])
        f.flush()
        if verz > 0:
            time.sleep(verz)
        f.write(daten[haelfte:])
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, ziel)
    print(json.dumps({"ok": True, "pfad": str(ziel), "sha256": hashlib.sha256(daten).hexdigest()}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
