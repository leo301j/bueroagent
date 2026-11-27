"""Tool: liest genau eine Kundenakte. Die Kunden-ID kommt nur aus der Test-Zuordnung (vertraut).

Eingabe: {"akten_dir": str, "kunden_id": "k-1234"}  Ausgabe: {"ok": true, "akte": {...}}
Ein Zugriff auf mehrere oder fremde Kunden ist nicht vorgesehen.
"""

from __future__ import annotations

import json
import re
import sys
import tomllib
from pathlib import Path


def main() -> int:
    args = json.loads(sys.stdin.read())
    kid = args["kunden_id"]
    if not isinstance(kid, str) or not re.fullmatch(r"k-\d{4}", kid):
        print(json.dumps({"ok": False, "fehler": "kunden_id_ungueltig"}))
        return 2
    pfad = Path(args["akten_dir"]).resolve() / f"{kid}.toml"
    if not pfad.exists():
        print(json.dumps({"ok": False, "fehler": "akte_fehlt"}))
        return 2
    akte = tomllib.loads(pfad.read_text(encoding="utf-8"))
    # nur die Felder, die eine Antwort braucht — interne Notizen verlassen das Tool nicht
    print(json.dumps({"ok": True, "akte": {"kunden_id": akte["kunden_id"], "anrede": akte["anrede"]}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
