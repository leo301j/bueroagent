"""Lokale, prozess- und threadsichere Dateitransaktionen (macOS/Linux)."""

from __future__ import annotations

import fcntl
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def dateisperre(pfad: Path):
    pfad.parent.mkdir(parents=True, exist_ok=True)
    # Pro Aufruf ein eigener Deskriptor: flock sperrt so auch konkurrierende Threads.
    with pfad.open("a+b") as datei:
        fcntl.flock(datei, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(datei, fcntl.LOCK_UN)


def atomar_schreiben(pfad: Path, text: str) -> None:
    fd, name = tempfile.mkstemp(prefix=".transaktion-", dir=pfad.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as datei:
            datei.write(text)
            datei.flush()
            os.fsync(datei.fileno())
        os.replace(name, pfad)
        verzeichnis = os.open(pfad.parent, os.O_RDONLY)
        try:
            os.fsync(verzeichnis)
        finally:
            os.close(verzeichnis)
    finally:
        if os.path.exists(name):
            os.unlink(name)
