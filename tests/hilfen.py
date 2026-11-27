"""Gemeinsame Test-Hilfen: frische Kopie der Betriebsdaten in einem Temp-Ordner."""

from __future__ import annotations

import shutil
import sys
import tempfile
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO / "src") not in sys.path:
    sys.path.insert(0, str(REPO / "src"))

from bueroagent.model.mock import MockAdapter  # noqa: E402
from bueroagent.runner import Lauf  # noqa: E402
from bueroagent.uhr import VirtuelleUhr  # noqa: E402

DEMO_START = datetime.fromisoformat("2026-11-27T20:00:00+01:00")


def basis_kopie() -> Path:
    ziel = Path(tempfile.mkdtemp(prefix="bueroagent-test-"))
    for name in ("mandate.toml", "profil.example.toml"):
        shutil.copy2(REPO / name, ziel / name)
    shutil.copytree(REPO / "data", ziel / "data")
    return ziel


def lauf(basis: Path, lauf_id: str = "t1", **kw) -> Lauf:
    return Lauf(basis, basis / "runs", lauf_id, MockAdapter(basis / "data" / "mock_drehbuch.json"),
                VirtuelleUhr(DEMO_START), **kw)
