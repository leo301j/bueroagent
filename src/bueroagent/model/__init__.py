"""Modell-Adapter hinter ``antworte(nachrichten, schema) -> dict``. Kein Agent-SDK: Gate, Kill und Trace
hängen nicht an SDK-Rückrufen. Einsätze: mock (Tests/Fremdstart), gemini/lokal/anthropic (echt), replay."""

from .base import Adapter, ModellAbgebrochen, ModellFehler, nachrichten_bauen  # noqa: F401
