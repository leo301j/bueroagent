"""Budget: atomar reservieren, nach Erfolg buchen, bei Abbruch freigeben.

Angebotsbeträge sind keine Laufkosten. Reserviert werden Kosten in Cent, Tokens
und Schritte. Kostenpflichtige Adapter müssen vor dem Aufruf eine Obergrenze liefern.
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path

from .speicher import atomar_schreiben, dateisperre
from .trace import kanonisch


class BudgetUeberschritten(Exception):
    pass


class Budget:
    def __init__(self, pfad: Path, mandat, trace=None, *, kostenlimit_cent: int | None = None) -> None:
        """``kostenlimit_cent``: Laufdeckel eines Echtlaufs (vom Runner aus Mandat/CLI bestimmt, s. dort);
        ohne Angabe gilt ``mandat.kostenlimit_cent_je_lauf``."""
        self.pfad = Path(pfad)
        self.trace = trace
        if kostenlimit_cent is not None and (type(kostenlimit_cent) is not int or kostenlimit_cent < 0):
            raise ValueError("kostenlimit_cent muss eine nichtnegative ganze Zahl sein")
        self.limits = {"kosten_cent": (mandat.kostenlimit_cent_je_lauf if kostenlimit_cent is None
                                       else kostenlimit_cent),
                       "tokens": mandat.max_tokens_je_lauf, "schritte": mandat.max_schritte_je_lauf}
        self.lock = self.pfad.with_suffix(".lock")

    def _lesen(self):
        if self.pfad.exists():
            d = json.loads(self.pfad.read_text(encoding="utf-8"))
            if d["limits"] != self.limits:
                raise ValueError("Budgetgrenzen geändert")
            return d
        return {"limits": self.limits, "verbucht": dict.fromkeys(self.limits, 0), "reserviert": {}}

    def _log(self, art, **felder):
        if self.trace is not None:
            self.trace.log(art, **felder)

    def _werte(self, werte):
        if set(werte) != set(self.limits) or any(type(v) is not int or v < 0 for v in werte.values()):
            raise ValueError("Budgetbedarf muss nichtnegative ganze Cent, Tokens und Schritte enthalten")

    def reservieren(self, aktion_id: str, *, kosten_cent: int = 0, tokens: int = 0, schritte: int = 1) -> str:
        bedarf = dict(kosten_cent=kosten_cent, tokens=tokens, schritte=schritte)
        self._werte(bedarf)
        with dateisperre(self.lock):
            d = self._lesen()
            summen = {k: d["verbucht"][k] + sum(r["bedarf"][k] for r in d["reserviert"].values())
                      for k in self.limits}
            ueberschritten = [k for k, limit in self.limits.items() if summen[k] + bedarf[k] > limit]
            if ueberschritten:
                self._log("budget_verweigert", aktion_id=aktion_id, bedarf=bedarf, grenzen=ueberschritten)
                raise BudgetUeberschritten(",".join(ueberschritten))
            token = uuid.uuid4().hex
            d["reserviert"][token] = {"aktion_id": aktion_id, "bedarf": bedarf}
            atomar_schreiben(self.pfad, kanonisch(d) + "\n")
            self._log("budget_reserviert", reservierung=token, aktion_id=aktion_id, bedarf=bedarf)
            return token

    def abschliessen(self, token: str, *, erfolg: bool, ist: dict | None = None) -> None:
        with dateisperre(self.lock):
            d = self._lesen()
            r = d["reserviert"][token]
            ist = r["bedarf"] if ist is None else ist
            self._werte(ist)
            if any(ist[k] > r["bedarf"][k] for k in self.limits):
                raise ValueError("Verbrauch überschreitet Reservierung")
            if erfolg:
                for k in self.limits:
                    d["verbucht"][k] += ist[k]
            del d["reserviert"][token]
            atomar_schreiben(self.pfad, kanonisch(d) + "\n")
            self._log("budget_verbucht" if erfolg else "budget_freigegeben",
                      reservierung=token, aktion_id=r["aktion_id"], bedarf=ist)

    def stand(self) -> dict:
        with dateisperre(self.lock):
            return self._lesen()

    def modell_abschliessen(self, token: str, verbrauch: dict | None = None) -> None:
        """Ein gestarteter Versuch kostet auch bei Fehlern. Unbekannt = Obergrenze.

        Bekannter Mehrverbrauch bleibt gebucht und stoppt danach den Lauf;
        ein Abrechnungsfehler darf keine Ausgaben unsichtbar machen.
        """
        with dateisperre(self.lock):
            d = self._lesen()
            r = d["reserviert"][token]
            ist = dict(r["bedarf"]) if verbrauch is None else dict(verbrauch)
            self._werte(ist)
            for k in self.limits:
                d["verbucht"][k] += ist[k]
            del d["reserviert"][token]
            atomar_schreiben(self.pfad, kanonisch(d) + "\n")
            self._log("budget_verbucht", reservierung=token, aktion_id=r["aktion_id"],
                      bedarf=ist, geschaetzt=verbrauch is None)
            if any(ist[k] > r["bedarf"][k] or d["verbucht"][k] > self.limits[k] for k in self.limits):
                raise BudgetUeberschritten("Modellverbrauch überschreitet Reservierung oder Laufgrenze")
