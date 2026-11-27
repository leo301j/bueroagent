"""Uhr-Objekt: Der Runner liest Zeit nur hierüber. Jede gelesene Zeit wird gespeichert (für Replay)."""

from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone


class Uhr:
    modus = "basis"

    def __init__(self) -> None:
        self._sperre = threading.Lock()
        self.lesungen: list[str] = []

    def _roh(self) -> datetime:  # pragma: no cover - abstrakt
        raise NotImplementedError

    def jetzt(self) -> datetime:
        with self._sperre:
            t = self._roh()
            self.lesungen.append(t.isoformat())
            return t


class SystemUhr(Uhr):
    modus = "system"

    def _roh(self) -> datetime:
        return datetime.now(timezone.utc).astimezone()


class VirtuelleUhr(Uhr):
    """Feste Startzeit, läuft nur, wenn ``vorstellen`` aufgerufen wird. Für Demo, Tests und Replay."""

    modus = "virtuell"

    def __init__(self, start: datetime) -> None:
        super().__init__()
        if start.tzinfo is None:
            raise ValueError("Startzeit braucht eine Zeitzone")
        self._t = start

    def _roh(self) -> datetime:
        return self._t

    def vorstellen(self, sekunden: float) -> None:
        with self._sperre:
            self._t = self._t + timedelta(seconds=sekunden)
