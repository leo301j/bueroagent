"""Expliziter Einmal-Nachlauf einer gebundenen geparkten Entwurfsaktion.

Kein Modellaufruf, kein Runner-Neustart. Rekonstruktion aus geprüftem Snapshot;
der vorhandene Gate-/Tool-/Supervisor-Weg prüft erneut mit aktueller Uhr.
"""
from pathlib import Path
from datetime import datetime

from . import daten, mandate
from .budget import Budget
from .killswitch import KillSwitch
from .model.base import Adapter
from .planner import planen
from .prozesse import Prozesse
from .runner import Lauf, MailErgebnis
from .supervisor import Supervisor
from .trace import kanonisch, sha256_text


def ausfuehren(lauf_dir, basis, events, decision, trace, uhr):
    lauf_dir, basis = Path(lauf_dir), Path(basis)
    if decision['tool'] != 'entwurf_schreiben':
        raise ValueError('Nachlauf unterstützt nur geparkte Antwortentwürfe')
    if Path(events[0]['lauf_dir']).resolve() != lauf_dir.resolve() or Path(events[0]['basis']).resolve() != basis.resolve():
        raise ValueError('Laufpfad oder Basis weicht vom gebundenen Lauf ab')
    lauf_dir, basis = Path(events[0]['lauf_dir']), Path(events[0]['basis'])
    if any((p/name).exists() for p in (basis,lauf_dir) for name in ('STOP','STOPPED')):
        raise ValueError('Lauf bleibt gesperrt')
    if (lauf_dir/'ausgang'/f"{decision['mail_id']}.eml").exists():
        raise ValueError('Antwort bereits veröffentlicht')
    snapshot = lauf_dir/'eingaben/zustand'
    current, saved = daten.laden(basis), daten.laden(snapshot)
    if current.dateien != saved.dateien:
        raise ValueError('Betriebsdaten seit Parken geändert')
    mid = decision['mail_id']
    plan = next(e for e in events if e['art']=='plan' and e['mail_id']==mid)
    answer = next(e['antwort'] for e in events if e['art']=='modell_antwort' and e['mail_id']==mid)
    mail = daten.mail_lesen(lauf_dir/'eingaben/mails'/f'{mid}.eml')
    fall = planen(answer,mail,current,datetime.fromisoformat(plan['pruefzeit']))
    if fall.als_trace()!=plan['fall']:
        raise ValueError('Plan seit Parken geändert')
    anrede = 'Guten Tag'
    for e in events:
        if e['art']=='tool_ende' and e.get('mail_id')==mid and e['tool']=='akte_lesen' and e['ergebnis'].get('ok'):
            anrede=e['ergebnis']['akte']['anrede']
    l=Lauf(basis,lauf_dir.parent,lauf_dir.name,Adapter(),uhr,
           tool_verzoegerung_s=events[0]['tool_verzoegerung_s'])
    l.daten=current
    l.mandat=mandate.laden(basis/'mandate.toml')
    l.trace=trace
    l.freigaben=mandate.Freigaben(lauf_dir/'freigaben',trace)
    l.budget=Budget(lauf_dir/'budget.json',l.mandat,trace)
    l.prozesse=Prozesse()
    l.sv=Supervisor(lauf_dir,lauf_dir/'ausgang',l.mandat,trace,uhr,l.freigaben)
    l.kill=KillSwitch(l.sv,l.prozesse,l.adapter.abbrechen)
    action,args=l._entwurf_vorbereiten(fall,anrede)
    action.tool_args_sha256=sha256_text(kanonisch(args))
    if action.hash()!=decision['aktion_hash'] or action.argumente()!=decision['argumente']:
        raise ValueError('Geparkte Aktion nicht identisch rekonstruierbar')
    # Eine erneute Gate-Prüfung wird im Replay ausdrücklich derselben Aktion zugeordnet.
    trace.log('aktion_nachlauf',mail_id=mid,aktion_id=action.id,aktion_hash=action.hash())
    result=MailErgebnis(mid,art=fall.art)
    l.stop_datei_ueberwachen()
    reservation=None
    try:
        out=l._tool_mit_gate(action,args,result)
        if out is None:
            raise ValueError('Nachlauf verweigert: '+','.join(result.gruende))
        reservation=out.pop('_freigabe_reservierung',None)
        if out.get('sha256')!=action.inhalt_sha256:
            raise ValueError('Entwurf weicht von gebundener Aktion ab')
        publication=l.sv.veroeffentlichen(action,result.aktion_hash,Path(out['pfad']),
            sha256_text(f'{mail.message_id or mid}|{action.tool}|{action.hash()}'),
            reservierte_freigabe=reservation)
        if not publication.veroeffentlicht:
            raise ValueError('Veröffentlichung verweigert: '+publication.grund)
        return publication.ziel
    finally:
        if reservation is not None:l.freigaben.freigeben(reservation)
        if l._waechter:l._waechter.beenden()
