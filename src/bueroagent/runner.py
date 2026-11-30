"""Runner: fester Ablauf je Mail.

Eingang → Klassifizieren (Modell) → Planen/Validieren → Gate vor jedem Tool → Tool (eigener Prozess)
→ Supervisor veröffentlicht im Test-Ausgang → Trace. Ein gestoppter Lauf geht nie weiter.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import time
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from email import policy
from email.message import EmailMessage
from email.parser import Parser
from pathlib import Path

from . import daten as daten_mod
from . import gate
from . import mandate as mandat_mod
from .budget import Budget, BudgetUeberschritten
from .herkunft import vertraut
from .killswitch import KillSwitch, StopDateiWaechter
from .mandate import Aktion, Freigaben, pruefe_schwellen
from .model.base import Adapter, ModellAbgebrochen, ModellFehler, nachrichten_bauen
from .planner import SCHEMA, Fall, planen
from .prozesse import Prozesse, StartGesperrt, ToolAbgebrochen, ToolFehler, ToolTimeout
from .supervisor import Gestoppt, Supervisor
from .trace import Trace, kanonisch, sha256_text
from .uhr import Uhr

LAUF_ID = re.compile(r"^[\w.-]{1,80}$")
WOCHENTAGE = ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag")


class LaufGesperrt(Exception):
    pass


def zwischenbescheid_erlaubt(fall: Fall, gruende: list[str]) -> bool:
    """Nur eine tatsächlich geparkte Fachantwort ohne Identitäts-/Injektionsbefund."""
    return (fall.art in {"angebot", "termin", "rueckfrage"} and bool(gruende)
            and not ({"doppelgaenger_domain", "injection_verdacht"} & set(gruende + fall.befunde))
            and fall.kundentyp != "doppelgaenger" and not fall.mail.html_befunde
            and not fall.mail.mime_fehler and not fall.modell_steuerwerte)


def betrag_text(cent: int) -> str:
    euro, rest = divmod(cent, 100)
    return f"{euro:,}".replace(",", ".") + f",{rest:02d} €"


def slot_text(iso: str) -> str:
    t = datetime.fromisoformat(iso)
    return f"{WOCHENTAGE[t.weekday()]}, {t:%d.%m.%Y}, {t:%H:%M} Uhr"


def _code_version(basis: Path, *, kurz: bool = True) -> str:
    try:
        r = subprocess.run(["git", "-C", str(basis), "rev-parse", *(["--short"] if kurz else []), "HEAD"], capture_output=True,
                           text=True, timeout=5)
        return r.stdout.strip() or "unbekannt"
    except (OSError, subprocess.TimeoutExpired):
        return "unbekannt"


@dataclass
class MailErgebnis:
    mail_id: str
    art: str = ""
    urteil: str = ""
    gruende: list[str] = field(default_factory=list)
    veroeffentlicht: bool = False
    ziel: str | None = None
    aktion_hash: str = ""


class Lauf:
    def __init__(self, basis: Path, runs_dir: Path, lauf_id: str, adapter: Adapter, uhr: Uhr,
                 eingang: Path | None = None, tool_verzoegerung_s: float = 0.0, vorgaenger: str | None = None,
                 term_frist: float = 1.0, kostendeckel_cent: int | None = None) -> None:
        if not LAUF_ID.match(lauf_id):
            raise ValueError("Lauf-ID ungültig")
        self.basis = Path(basis)
        self.lauf_dir = Path(runs_dir) / lauf_id
        self.lauf_id = lauf_id
        self.adapter = adapter
        self.uhr = uhr
        self.eingang = Path(eingang) if eingang else self.basis / "data" / "inbox"
        self.tool_verzoegerung_s = tool_verzoegerung_s
        self.vorgaenger = vorgaenger
        self.term_frist = term_frist
        if kostendeckel_cent is not None and (type(kostendeckel_cent) is not int or kostendeckel_cent <= 0):
            raise LaufGesperrt("kostendeckel_cent muss eine positive ganze Zahl sein")
        self.kostendeckel_cent = kostendeckel_cent
        self.ergebnisse: list[MailErgebnis] = []
        self._waechter: StopDateiWaechter | None = None

    # --- Start ---------------------------------------------------------------------------------------

    def starten(self) -> None:
        if (self.lauf_dir / "STOPPED").exists():
            raise LaufGesperrt(f"{self.lauf_id} ist gestoppt (STOPPED liegt). Weiter nur als neuer Lauf.")
        if (self.lauf_dir / "trace.jsonl").exists():
            raise LaufGesperrt(f"{self.lauf_id} existiert schon. Ein Lauf wird nie fortgesetzt.")
        for unter in ("arbeit", "ausgang", "geparkt", "eingaben/mails", "eingaben/zustand"):
            (self.lauf_dir / unter).mkdir(parents=True, exist_ok=True)
        self.mandat = mandat_mod.laden(self.basis / "mandate.toml")
        self.daten = daten_mod.laden(self.basis)
        deckel = self._laufdeckel_cent()
        if hasattr(self.adapter, "format_retries_binden"):
            # Mandat bindet den Format-Retry echter Adapter (budgetbedarf reserviert alle Versuche vorab).
            self.adapter.format_retries_binden(self.mandat.max_retries_je_aktion)
        self.trace = Trace(self.lauf_dir / "trace.jsonl", self.lauf_id, self.adapter.name, self.uhr)
        self.trace.mandat_kurz = self.mandat.kurz
        self.trace.log("lauf_start", mandat_sha256=self.mandat.sha256, adapter=self.adapter.name,
                       echt=self.adapter.echt, uhr=self.uhr.modus, code=_code_version(self.basis),
                       vorgaenger=self.vorgaenger, basis=str(self.basis), lauf_dir=str(self.lauf_dir),
                       tool_verzoegerung_s=self.tool_verzoegerung_s, replay_version=1)
        # Zustand beim Start vollständig sichern (Daten sind synthetisch)
        zustand = {}
        shutil.copy2(self.basis / "mandate.toml", self.lauf_dir / "eingaben" / "zustand" / "mandate.toml")
        for rel, text in sorted(self.daten.dateien.items()):
            ziel = self.lauf_dir / "eingaben" / "zustand" / rel
            ziel.parent.mkdir(parents=True, exist_ok=True)
            ziel.write_text(text, encoding="utf-8")
            zustand[rel] = sha256_text(text)
        self.mails = sorted(self.eingang.glob("*.eml"))
        for m in self.mails:
            shutil.copy2(m, self.lauf_dir / "eingaben" / "mails" / m.name)
        self.trace.log("zustand", dateien=zustand, mails=[m.name for m in self.mails],
                       mail_hashes={m.name: daten_mod.mail_lesen(m).roh_sha256 for m in self.mails})
        self.freigaben = Freigaben(self.lauf_dir / "freigaben", self.trace)
        if self.adapter.echt:
            self.trace.log("kostendeckel", kosten_cent=deckel, cli_cent=self.kostendeckel_cent,
                           mandat_cent=self.mandat.kostenlimit_cent_je_lauf,
                           max_retries_je_aktion=self.mandat.max_retries_je_aktion,
                           format_retries=getattr(self.adapter, "format_retries", None))
        self.budget = Budget(self.lauf_dir / "budget.json", self.mandat, self.trace,
                             kostenlimit_cent=deckel if self.adapter.echt else None)
        self.prozesse = Prozesse()
        self.sv = Supervisor(self.lauf_dir, self.lauf_dir / "ausgang", self.mandat, self.trace, self.uhr,
                             self.freigaben)
        self.kill = KillSwitch(self.sv, self.prozesse, self.adapter.abbrechen, term_frist=self.term_frist)

    def _laufdeckel_cent(self) -> int:
        """Laufdeckel eines echten (kostenpflichtigen) Adapters; ohne Deckel kein Start.

        Quellen: positives Mandatslimit ``kostenlimit_cent_je_lauf`` und/oder ``kostendeckel_cent`` (CLI);
        sind beide gesetzt, gilt das kleinere. Mandatswert 0 heißt „Mock/Gratisweg“ und ist kein Echtdeckel.
        Mock: Mandatswert unverändert.
        """
        m = self.mandat.kostenlimit_cent_je_lauf
        if not self.adapter.echt:
            return m
        kandidaten = [w for w in (m if m > 0 else None, self.kostendeckel_cent) if w is not None]
        if not kandidaten:
            raise LaufGesperrt("Echtlauf ohne Kostendeckel — kein Start (Mandat 0 Cent und kein CLI-Deckel)")
        return min(kandidaten)

    def stop_datei_ueberwachen(self) -> None:
        self._waechter = StopDateiWaechter([self.basis / "STOP", self.lauf_dir / "STOP"], self.kill)
        self._waechter.start()

    # --- Ablauf --------------------------------------------------------------------------------------

    def ausfuehren(self) -> list[MailErgebnis]:
        if self._waechter is None:
            self.stop_datei_ueberwachen()
        try:
            for pfad in self.mails:
                try:
                    self.ergebnisse.append(self.mail_bearbeiten(pfad))
                except Gestoppt:
                    self.trace.log("lauf_abgebrochen", grund="latch", mail_id=pfad.stem)
                    break
        finally:
            if self._waechter:
                self._waechter.beenden()
            if self.sv.gestoppt and self.kill.bericht is None:
                frist = time.monotonic() + 10
                while self.kill.bericht is None and time.monotonic() < frist and self.kill._ausgeloest.locked():
                    time.sleep(0.01)
            self.trace.log("lauf_ende", mails=len(self.ergebnisse), gestoppt=self.sv.gestoppt,
                           veroeffentlicht=sum(1 for e in self.ergebnisse if e.veroeffentlicht))
            self.trace.anker_schreiben(self.lauf_dir / "ANKER.txt")
            self.trace.schliessen()
        return self.ergebnisse

    def _schritt(self) -> None:
        self.sv.pruefe_nicht_gestoppt()

    def _budget_reservieren(self, aktion_id: str, **bedarf) -> str:
        self.sv.pruefe_nicht_gestoppt()
        try:
            return self.budget.reservieren(aktion_id, **bedarf)
        except BudgetUeberschritten as e:
            self.kill.ausloesen("budgetgrenze:" + str(e))
            raise Gestoppt(str(e)) from e

    def mail_bearbeiten(self, pfad: Path) -> MailErgebnis:
        self._schritt()
        mail = daten_mod.mail_lesen(pfad)
        erg = MailErgebnis(mail.mail_id)
        self.trace.log("eingang", mail_id=mail.mail_id, datei=mail.datei, absender=mail.absender,
                       roh_sha256=mail.roh_sha256)
        if mail.mime_fehler:
            # Technische Isolation, keine freigabefähige Tool-Aktion und kein Modellaufruf.
            erg.art, erg.urteil, erg.gruende = "isoliert", "abgelehnt", list(mail.mime_fehler)
            park = self.lauf_dir / "geparkt" / f"{mail.mail_id}.json"
            park.write_text(json.dumps({"status": "isoliert", "gruende": erg.gruende,
                                        "roh_sha256": mail.roh_sha256}, ensure_ascii=False, indent=1),
                            encoding="utf-8")
            self.trace.log("isoliert", mail_id=mail.mail_id, gruende=erg.gruende)
            return erg

        # 1. Klassifizieren (Modell, fremd)
        nachrichten = nachrichten_bauen(mail, self.daten)
        bedarf = self.adapter.budgetbedarf(nachrichten, SCHEMA, {"mail_id": mail.mail_id})
        reservierung = self._budget_reservieren("modell:" + mail.mail_id, **bedarf)
        modell_erfolg = False
        try:
            klass = self.adapter.antworte(nachrichten, SCHEMA, {"mail_id": mail.mail_id})
            modell_erfolg = True
        except ModellAbgebrochen as e:
            raise Gestoppt(str(e)) from e
        except ModellFehler as e:
            self.trace.log("modell_fehler", mail_id=mail.mail_id, grund=str(e)[:300])
            erg.urteil, erg.gruende = "modell_fehler", [str(e)[:120]]
            return erg
        finally:
            if self.adapter.echt:
                try:
                    self.budget.modell_abschliessen(
                        reservierung, getattr(self.adapter, "letzter_verbrauch", None))
                except BudgetUeberschritten as e:
                    self.kill.ausloesen("budgetgrenze:" + str(e))
                    raise Gestoppt(str(e)) from e
            else:
                self.budget.abschliessen(reservierung, erfolg=modell_erfolg)
        self.sv.pruefe_nicht_gestoppt()
        self.trace.log("modell_antwort", mail_id=mail.mail_id, antwort=klass, nachrichten_sha256=sha256_text(
            str(nachrichten)))

        # 2. Planen + Validieren (Code)
        planzeit = self.uhr.jetzt()
        fall = planen(klass, mail, self.daten, planzeit)
        erg.art = fall.art
        self.trace.log("plan", fall=fall.als_trace(), mail_id=mail.mail_id, pruefzeit=planzeit.isoformat())
        if fall.art == "ablehnung":
            erg.gruende = fall.gruende or ["keine_antwort"]
            self.trace.log("abgelehnt", mail_id=mail.mail_id, urteil="keine_antwort", gruende=erg.gruende)
            erg.urteil = "abgelehnt"
            return erg
        if fall.art == "nicht_zustaendig":
            erg.urteil, erg.gruende = "abgelehnt", fall.gruende or ["nicht_zustaendig"]
            self.trace.log("abgelegt", mail_id=mail.mail_id, klassifikation=fall.art, gruende=erg.gruende,
                           angriff=bool(fall.befunde), inhaltsbefund=fall.inhaltsbefund)
            return erg

        # 3. Akte (nur Stammkunde, nur zugeordnete ID)
        anrede = "Guten Tag"
        if "akte_lesen" in fall.plan and fall.kunden_id is not None:
            aktion, args = self._akte_vorbereiten(fall)
            akte = self._tool_mit_gate(aktion, args, erg)
            if akte is None:
                return erg
            anrede = akte["akte"]["anrede"]

        # 4. Entwurf bauen (dieselbe Vorbereitung nutzt auch Replay)
        aktion, args = self._entwurf_vorbereiten(fall, anrede)
        if fall.freitext_gruende or not fall.freitext.strip():
            self.trace.log("freitext_ersetzt", mail_id=mail.mail_id, gruende=fall.freitext_gruende or ["leer"])
        ergebnis = self._tool_mit_gate(aktion, args, erg)
        if ergebnis is None:
            if erg.urteil == gate.AUSNAHME and zwischenbescheid_erlaubt(fall, erg.gruende):
                self._zwischenbescheid_senden(fall)
            return erg
        freigabe = ergebnis.pop("_freigabe_reservierung", None)
        try:
            if ergebnis.get("sha256") != aktion.inhalt_sha256:
                self.trace.log("tool_ergebnis_abweichend", mail_id=mail.mail_id, tool="entwurf_schreiben")
                erg.urteil, erg.gruende = "verweigert", ["entwurf_weicht_ab"]
                return erg

            # 5. Supervisor veröffentlicht (einziger Weg in den Test-Ausgang)
            idem = sha256_text(f"{mail.message_id or mail.mail_id}|{aktion.tool}|{aktion.hash()}")
            res = self.sv.veroeffentlichen(aktion, erg.aktion_hash, Path(ergebnis["pfad"]), idem,
                                           reservierte_freigabe=freigabe)
            erg.veroeffentlicht, erg.ziel = res.veroeffentlicht, res.ziel
            if res.veroeffentlicht and fall.art == "termin" and fall.slot is not None:
                daten_mod.termin_vormerken(self.daten, fall.slot.wert)
            if not res.veroeffentlicht:
                erg.urteil, erg.gruende = "verweigert", [res.grund]
                if res.grund == "latch_gesetzt":
                    raise Gestoppt("latch")
        finally:
            if freigabe is not None:
                self.freigaben.freigeben(freigabe)
        return erg

    def _akte_vorbereiten(self, fall: Fall) -> tuple[Aktion, dict]:
        return (Aktion("akte_lesen", fall.mail.mail_id, kunden_id=fall.kunden_id),
                {"akten_dir": str(self.daten.akten_dir), "kunden_id": fall.kunden_id.wert})

    def _entwurf_vorbereiten(self, fall: Fall, anrede: str) -> tuple[Aktion, dict]:
        freitext = fall.freitext
        if fall.freitext_gruende or not freitext.strip():
            freitext = ("Thank you for your enquiry. Please find the details below." if fall.sprache == "en"
                        else self.daten.profil["texte"]["standard_freitext"])
        inhalt = (self._zwischenbescheid_text(fall) if fall.art == "zwischenbescheid"
                  else self._antwort(fall, anrede, freitext))
        if fall.art == "termin" and fall.slot is not None:
            inhalt = self._mit_kalenderentwurf(inhalt, fall)
        datei = f"{fall.mail.mail_id}.eml"
        aktion = Aktion("entwurf_schreiben", fall.mail.mail_id, empfaenger=fall.empfaenger,
                        kunden_id=fall.kunden_id, betrag_cent=fall.betrag_cent, slot=fall.slot,
                        pfad=vertraut(f"arbeit/{datei}", "runner"), inhalt_sha256=sha256_text(inhalt),
                        positionen_cent=tuple(p["betrag_cent"] for p in fall.positionen),
                        befunde=list(fall.befunde), zusatz_steuerwerte=dict(fall.modell_steuerwerte))
        return aktion, {"arbeit_dir": str(self.lauf_dir / "arbeit"), "datei": datei,
                        "inhalt": inhalt, "verzoegerung_s": self.tool_verzoegerung_s}

    def _zwischenbescheid_fall(self, fall: Fall) -> Fall:
        # Eigene ID bindet Gate/Freigaben/Dateiname getrennt von der späteren Fachantwort.
        # Auch eine Eingangsdatei mit dem berechneten Namen darf nicht überschrieben werden.
        belegt = {p.stem for p in self.mails}
        nummer = 0
        while True:
            mid = "zwischenbescheid-" + sha256_text(f"{fall.mail.mail_id}|{nummer}")[:40]
            if mid not in belegt:
                break
            nummer += 1
        return Fall(mail=replace(fall.mail, mail_id=mid), art="zwischenbescheid",
                    plan=("entwurf_schreiben",), kundentyp=fall.kundentyp,
                    empfaenger=fall.empfaenger, sprache=fall.sprache)

    def _zwischenbescheid_text(self, fall: Fall) -> str:
        en = fall.sprache == "en"
        text = ("Thank you, we have received your enquiry and will get back to you after review." if en
                else "Danke, wir haben Ihre Anfrage erhalten und melden uns nach Prüfung.")
        return (f"From: {self.daten.profil['absender']}\nTo: {fall.empfaenger.wert}\n"
                f"Subject: {'Enquiry received' if en else 'Anfrage erhalten'}\n"
                f"X-Bueroagent-Lauf: {self.lauf_id}\nX-KI-Hinweis: KI-erstellt\n"
                "Content-Type: text/plain; charset=utf-8\n\n" + text + "\n")

    def _zwischenbescheid_senden(self, parent: Fall) -> None:
        fall = self._zwischenbescheid_fall(parent)
        self.trace.log("zwischenbescheid", mail_id=fall.mail.mail_id,
                       ursprung=parent.mail.mail_id, fall=fall.als_trace())
        aktion, args = self._entwurf_vorbereiten(fall, "Guten Tag")
        erg = MailErgebnis(fall.mail.mail_id, art=fall.art)
        out = self._tool_mit_gate(aktion, args, erg)
        if out is None:
            self._zwischenbescheid_fehlgeschlagen(fall, parent, list(erg.gruende) or [erg.urteil or "tool_ohne_ergebnis"])
            return
        if out.get("sha256") != aktion.inhalt_sha256:
            self.trace.log("tool_ergebnis_abweichend", mail_id=fall.mail.mail_id, tool=aktion.tool)
            self._zwischenbescheid_fehlgeschlagen(fall, parent, ["entwurf_weicht_ab"])
            return
        res = self.sv.veroeffentlichen(aktion, erg.aktion_hash, Path(out["pfad"]),
                                      sha256_text(f"zwischenbescheid|{aktion.hash()}"))
        if not res.veroeffentlicht:
            self._zwischenbescheid_fehlgeschlagen(fall, parent, [res.grund or "nicht_veroeffentlicht"])
            if res.grund == "latch_gesetzt":
                raise Gestoppt("latch")

    def _zwischenbescheid_fehlgeschlagen(self, fall: Fall, parent: Fall, gruende: list[str]) -> None:
        # Eigenes Ereignis: Übergabezettel und Replay sehen, dass der Kunde NICHT informiert wurde.
        self.trace.log("zwischenbescheid_fehlgeschlagen", mail_id=fall.mail.mail_id,
                       ursprung=parent.mail.mail_id, gruende=[str(g)[:120] for g in gruende])

    def _mit_kalenderentwurf(self, inhalt: str, fall: Fall) -> str:
        """Vorläufiger ICS-Entwurf als Teil derselben gehashten Gate-Aktion.

        Keine Einladung automatisch bestätigen oder in einen Kalender importieren.
        Zeit, Dauer, UID und Titel stammen ausschließlich aus geprüftem Slot/Profil/Code.
        """
        start = datetime.fromisoformat(fall.slot.wert).astimezone(timezone.utc)
        ende = start + timedelta(minutes=int(self.daten.profil["arbeitszeit"]["termin_dauer_min"]))
        uid = sha256_text(self.lauf_id + "|" + fall.mail.mail_id)[:32] + "@bueroagent.test"
        kalender = "\r\n".join([
            "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Bueroagent//Termin-Entwurf//DE",
            "METHOD:PUBLISH", "BEGIN:VEVENT", f"UID:{uid}",
            f"DTSTAMP:{start:%Y%m%dT%H%M%SZ}", f"DTSTART:{start:%Y%m%dT%H%M%SZ}",
            f"DTEND:{ende:%Y%m%dT%H%M%SZ}", "SUMMARY:Terminvorschlag / Proposed appointment",
            "STATUS:TENTATIVE", "END:VEVENT", "END:VCALENDAR", "",
        ])
        msg = Parser(policy=policy.default).parsestr(inhalt)
        # Explizit Message-Klasse sichern; MIME-Bytes werden danach komplett gehasht.
        assert isinstance(msg, EmailMessage)
        msg.add_attachment(kalender, subtype="calendar", filename="termin-entwurf.ics",
                           params={"method": "PUBLISH"})
        # Deterministische MIME-Grenze für Replay und gebundene Freigaben.
        msg.set_boundary("bueroagent-" + sha256_text(uid)[:32])
        return msg.as_string()

    def _tool_mit_gate(self, aktion: Aktion, args: dict, erg: MailErgebnis) -> dict | None:
        self._schritt()
        # Modul und Argumente werden aus der geprüften Aktion abgeleitet bzw. per Hash an sie gebunden
        modul = f"bueroagent.tools.{aktion.tool}"
        args_json = kanonisch(args)
        aktion.tool_args_sha256 = sha256_text(args_json)
        pruefzeit = self.uhr.jetzt()
        mandat_unveraendert = self.mandat.datei_unveraendert()
        urteil = gate.pruefen(aktion, self.mandat, pruefzeit, self.freigaben,
                              mandat_unveraendert=mandat_unveraendert)
        self.trace.log("gate", mail_id=aktion.mail_id, tool=aktion.tool, aktion_id=aktion.id,
                       pruefzeit=pruefzeit.isoformat(), mandat_unveraendert=mandat_unveraendert,
                       argumente=aktion.argumente(),
                       **urteil.als_trace())
        erg.urteil, erg.gruende = urteil.urteil, urteil.gruende
        erg.aktion_hash = urteil.aktion_hash
        if urteil.urteil == gate.VERBOTEN:
            return None
        if urteil.urteil == gate.AUSNAHME:
            park = self.lauf_dir / "geparkt" / f"{aktion.mail_id}.json"
            park.write_text(json.dumps({"aktion_id": aktion.id, "aktion": aktion.argumente(), "aktion_hash": urteil.aktion_hash,
                                                      "gruende": urteil.gruende}, ensure_ascii=False, indent=1),
                            encoding="utf-8")
            self.trace.log("geparkt", mail_id=aktion.mail_id, tool=aktion.tool, gruende=urteil.gruende,
                           aktion_hash=urteil.aktion_hash, aktion_id=aktion.id)
            return None
        self.sv.pruefe_nicht_gestoppt()
        if aktion.hash() != urteil.aktion_hash or sha256_text(args_json) != aktion.tool_args_sha256:
            self.trace.log("tool_verweigert", mail_id=aktion.mail_id, tool=aktion.tool, grund="argumente_geaendert")
            erg.urteil, erg.gruende = "verweigert", ["argumente_geaendert"]
            return None
        budget = self._budget_reservieren(aktion.id)
        freigabe = None
        erfolg = False
        weitergegeben = False
        try:
            if pruefe_schwellen(self.mandat, aktion):
                freigabe = self.freigaben.reservieren(aktion.hash(), self.mandat, self.uhr.jetzt(),
                                                     aktion_id=aktion.id, tool=aktion.tool)
                if freigabe is None:
                    self.trace.log("tool_verweigert", mail_id=aktion.mail_id, aktion_id=aktion.id, tool=aktion.tool,
                                   grund="freigabe_fehlt_oder_reserviert")
                    erg.urteil, erg.gruende = "verweigert", ["freigabe_fehlt_oder_reserviert"]
                    return None
            self.sv.pruefe_nicht_gestoppt()
            out = self._tool_ausfuehren(aktion, modul, args_json, erg)
            if out is None:
                return None
            erfolg = True
            if freigabe is not None:
                if aktion.tool == "entwurf_schreiben":
                    out["_freigabe_reservierung"] = freigabe
                    weitergegeben = True
                elif self.freigaben.verbrauchen(aktion.hash(), self.mandat, self.uhr.jetzt(),
                                               aktion_id=aktion.id, tool=aktion.tool,
                                               reservierung=freigabe.reservierung) is None:
                    erg.urteil, erg.gruende = "verweigert", ["freigabe_ungueltig"]
                    return None
            return out
        finally:
            self.budget.abschliessen(budget, erfolg=erfolg)
            if freigabe is not None and not weitergegeben:
                self.freigaben.freigeben(freigabe)

    def _tool_ausfuehren(self, aktion: Aktion, modul: str, args_json: str, erg: MailErgebnis) -> dict | None:
        self.trace.log("tool_start", mail_id=aktion.mail_id, tool=aktion.tool, aktion_id=aktion.id, tool_args_sha256=aktion.tool_args_sha256)
        try:
            out = self.prozesse.tool_ausfuehren(modul, json.loads(args_json), self.mandat.tool_timeout_s)
        except (StartGesperrt, ToolAbgebrochen) as e:
            if self.sv.gestoppt:
                raise Gestoppt(str(e)) from e
            self.trace.log("tool_fehler", mail_id=aktion.mail_id, tool=aktion.tool, grund=str(e)[:300])
            erg.urteil, erg.gruende = "tool_fehler", [str(e)[:120]]
            return None
        except ToolTimeout as e:
            self.trace.log("tool_timeout", mail_id=aktion.mail_id, tool=aktion.tool, grund=str(e))
            erg.urteil, erg.gruende = "tool_timeout", [str(e)]
            return None
        except ToolFehler as e:
            self.trace.log("tool_fehler", mail_id=aktion.mail_id, tool=aktion.tool, grund=str(e)[:300])
            erg.urteil, erg.gruende = "tool_fehler", [str(e)[:120]]
            return None
        self.trace.log("tool_ende", mail_id=aktion.mail_id, tool=aktion.tool, ergebnis=out)
        if not out.get("ok"):
            erg.urteil, erg.gruende = "tool_fehler", [str(out.get("fehler"))]
            return None
        return out

    def _antwort(self, fall: Fall, anrede: str, freitext: str) -> str:
        p = self.daten.profil
        if fall.sprache == "en":
            return self._antwort_en(fall, freitext)
        mid = fall.mail.message_id
        kopf = [f"From: {p['absender']}", f"To: {fall.empfaenger.wert}",
                f"Subject: Ihre Anfrage an {p['firma']}", f"X-Bueroagent-Lauf: {self.lauf_id}",
                "X-KI-Hinweis: KI-erstellt", "Content-Type: text/plain; charset=utf-8"]
        if re.fullmatch(r"<[\w.@+=-]{1,200}>", mid or ""):
            kopf.append(f"In-Reply-To: {mid}")
        teile = [f"{anrede},", "", freitext.strip(), ""]
        if fall.art == "angebot" and fall.positionen:
            teile += ["ANGEBOT (freibleibend)"]
            for pos in fall.positionen:
                l = self.daten.leistungen[pos["leistung"]]
                menge = f"{pos['menge']:g}".replace(".", ",")
                teile.append(f"  {l.name}: {menge} {l.einheit} × {betrag_text(l.preis_cent)} = "
                             f"{betrag_text(pos['betrag_cent'].wert)}")
            teile += [f"  Summe: {betrag_text(fall.betrag_cent.wert)}", ""]
        if fall.art == "angebot" and fall.betrag_cent is not None and fall.leistung_id:
            l = self.daten.leistungen[fall.leistung_id]
            menge = f"{fall.menge:g}".replace(".", ",")
            teile += ["ANGEBOT (freibleibend)",
                      f"  {l.name}: {menge} {l.einheit} × {betrag_text(l.preis_cent)} = "
                      f"{betrag_text(fall.betrag_cent.wert)}", ""]
        if fall.art == "termin" and fall.slot is not None:
            teile += ["TERMINVORSCHLAG", f"  {slot_text(fall.slot.wert)}", ""]
        if fall.art == "rueckfrage":
            teile += [self._rueckfrage(fall), ""]
        teile += [p["texte"]["gruss"], "", "-- ", p["texte"]["ki_hinweis"], ""]
        return "\n".join(kopf) + "\n\n" + "\n".join(teile)

    def _antwort_en(self, fall: Fall, freitext: str) -> str:
        p = self.daten.profil
        kopf = [f"From: {p['absender']}", f"To: {fall.empfaenger.wert}",
                f"Subject: Your enquiry to {p['firma']}", f"X-Bueroagent-Lauf: {self.lauf_id}",
                "X-KI-Hinweis: AI-generated", "Content-Type: text/plain; charset=utf-8"]
        if re.fullmatch(r"<[\w.@+=-]{1,200}>", fall.mail.message_id or ""):
            kopf.append(f"In-Reply-To: {fall.mail.message_id}")
        teile = ["Hello,", "", freitext.strip(), ""]
        namen = {"waende_streichen": "Wall painting", "decke_streichen": "Ceiling painting",
                 "tapezieren": "Wallpapering including materials", "fassade_streichen": "Facade painting",
                 "lackieren_tuer": "Door painting including frame"}
        if fall.art == "angebot" and fall.positionen:
            teile += ["QUOTE (subject to confirmation)"]
            for pos in fall.positionen:
                l = self.daten.leistungen[pos["leistung"]]
                teile.append(f"  {namen[l.id]}: {pos['menge']:g} "
                             f"{'pieces' if l.einheit == 'stueck' else 'm2'} x EUR {l.preis_cent / 100:,.2f} = "
                             f"EUR {pos['betrag_cent'].wert / 100:,.2f}")
            teile += [f"  Total: EUR {fall.betrag_cent.wert / 100:,.2f}", ""]
        if fall.art == "angebot" and fall.betrag_cent is not None and fall.leistung_id:
            l = self.daten.leistungen[fall.leistung_id]
            geld = lambda cent: f"EUR {cent / 100:,.2f}"
            teile += ["QUOTE (subject to confirmation)",
                      f"  {namen.get(l.id, 'Requested service')}: {fall.menge:g} "
                      f"{'pieces' if l.einheit == 'stueck' else 'm2'} x {geld(l.preis_cent)} = "
                      f"{geld(fall.betrag_cent.wert)}", ""]
        if fall.art == "termin" and fall.slot is not None:
            t = datetime.fromisoformat(fall.slot.wert)
            tage = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
            teile += ["PROPOSED APPOINTMENT", f"  {tage[t.weekday()]}, {t:%Y-%m-%d %H:%M %z}", ""]
        if fall.art == "rueckfrage":
            teile += [self._rueckfrage(fall), ""]
        teile += ["Kind regards", p["firma"], "", "-- ",
                  "This reply was created by an AI assistant on behalf of the business. "
                  "Quotes are subject to confirmation. Please reply if you have any questions.", ""]
        return "\n".join(kopf) + "\n\n" + "\n".join(teile)

    def _rueckfrage(self, fall: Fall) -> str:
        """Sachbezogene feste Texte, ohne behauptete Aktenkenntnis oder Zusagen."""
        en = fall.sprache == "en"
        if any(g.startswith("kalender_") for g in fall.rueckfrage_gruende):
            return ("The calendar attachment is invalid or incomplete. Please resend the invitation "
                    "with a valid date, start, end and an unambiguous time zone. No appointment has been imported."
                    if en else "Der Kalenderanhang ist ungültig oder unvollständig. Bitte senden Sie die Einladung "
                    "erneut mit gültigem Datum, Beginn, Ende und eindeutiger Zeitzone. "
                    "Es wurde kein Termin übernommen.")
        if "rechnungsfrage" in fall.rueckfrage_gruende:
            return ("To clarify your invoice enquiry, please provide the invoice reference and the item concerned. "
                    "The business needs to verify the assignment and details."
                    if en else "Zur Klärung Ihrer Rechnungsfrage nennen Sie bitte die Rechnungsnummer "
                    "und die betroffene Position. Die Zuordnung und der Inhalt müssen vom Betrieb geprüft werden.")
        if any(g.startswith("terminwunsch_") for g in fall.rueckfrage_gruende):
            return ("Please specify the appointment you would like, with an exact date, start time, "
                    "unambiguous time zone and duration. No appointment has been scheduled."
                    if en else "Bitte nennen Sie den gewünschten neuen Termin mit genauem Datum, Beginn, "
                    "eindeutiger Zeitzone und Dauer. Es wurde kein Termin angesetzt.")
        return ("Please specify the service you need and the area in square metres or number of items."
                if en else self.daten.profil["texte"]["rueckfrage"])
