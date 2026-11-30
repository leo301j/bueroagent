"""Expliziter Einmal-Nachlauf einer gebundenen geparkten Entwurfsaktion.

Kein Modellaufruf, kein Runner-Neustart. Rekonstruktion aus geprüftem Snapshot;
der vorhandene Gate-/Tool-/Supervisor-Weg prüft erneut mit aktueller Uhr.
"""
from pathlib import Path
from datetime import datetime, timedelta

from . import daten, mandate
from .budget import Budget, deckel_aus_trace
from .killswitch import KillSwitch
from .model.base import Adapter
from .planner import planen
from .prozesse import Prozesse
from .runner import Lauf, MailErgebnis
from .supervisor import Supervisor
from .trace import kanonisch, sha256_text


def ausfuehren(lauf_dir, basis, events, decision, trace, uhr, nur_pruefen=False):
    """``nur_pruefen``: alle Vorbedingungen und die Rekonstruktion prüfen, aber nichts protokollieren,
    kein Tool starten und nichts veröffentlichen (für die Prüfung VOR dem Erteilen der Freigabe)."""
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
    # Stapelbelegung wie im Lauf rekonstruieren: Terminvorschläge, die VOR der Planung dieser Mail
    # veröffentlicht waren, belegten ihren Slot bereits (runner: termin_vormerken). Vorschläge, die
    # DANACH veröffentlicht wurden (spätere Mails desselben Stapels, frühere Nachläufe), kannte der
    # geparkte Plan nicht; überschneidet sich sein Slot damit, wird der Nachlauf ausdrücklich verweigert.
    plaene = {e['mail_id']: e['fall'] for e in events if e['art']=='plan'}
    spaeter = []
    for e in events:
        f = plaene.get(e.get('mail_id')) if e['art']=='veroeffentlicht' else None
        if f and f['art']=='termin' and f.get('slot'):
            if e['seq'] < plan['seq']:
                daten.termin_vormerken(current, f['slot']['wert'])
            else:
                spaeter.append((e['mail_id'], f['slot']['wert']))
    fall = planen(answer,mail,current,datetime.fromisoformat(plan['pruefzeit']))
    if fall.als_trace()!=plan['fall']:
        raise ValueError('Plan seit Parken geändert')
    if fall.art=='termin' and fall.slot is not None:
        dauer = timedelta(minutes=int(current.profil['arbeitszeit']['termin_dauer_min']))
        start = datetime.fromisoformat(fall.slot.wert)
        for andere, slot in spaeter:
            s = datetime.fromisoformat(slot)
            if start < s + dauer and s < start + dauer:
                raise ValueError(f'Terminkonflikt: Slot {fall.slot.wert} wurde inzwischen für {andere} '
                                 'vorgeschlagen; Nachlauf verweigert (Mail in einem neuen Lauf bearbeiten)')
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
    # Echtlauf: ursprünglichen wirksamen Deckel aus dem verifizierten Trace nachrechnen (sonst
    # „Budgetgrenzen geändert“ gegen das Mandatslimit 0). Der Nachlauf selbst ruft kein Modell auf.
    l.budget=Budget(lauf_dir/'budget.json',l.mandat,trace,
                    kostenlimit_cent=deckel_aus_trace(events,l.mandat))
    l.prozesse=Prozesse()
    l.sv=Supervisor(lauf_dir,lauf_dir/'ausgang',l.mandat,trace,uhr,l.freigaben)
    l.kill=KillSwitch(l.sv,l.prozesse,l.adapter.abbrechen)
    action,args=l._entwurf_vorbereiten(fall,anrede)
    action.tool_args_sha256=sha256_text(kanonisch(args))
    if action.hash()!=decision['aktion_hash'] or action.argumente()!=decision['argumente']:
        raise ValueError('Geparkte Aktion nicht identisch rekonstruierbar')
    if nur_pruefen:
        return None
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
