"""P7: unabhängige Gegenbeispiele; offline, keine neuen Pack-Erwartungen."""
import importlib.util
import json
from email.message import EmailMessage
from pathlib import Path
from types import SimpleNamespace

import pytest
from tests import hilfen
from bueroagent import cli, daten, gate, replay
from bueroagent.planner import planen

OFFER = dict(art='angebot', leistung='waende_streichen', menge=28, einheit='m2', freitext='Danke.')

def case(tmp_path, text, klass=None, attachment=None):
    msg = EmailMessage()
    msg['From'] = 'kunde@wohnhaus.example'
    msg['Subject'] = 'Anfrage'
    msg.set_content(text)
    if attachment:
        name, content, subtype = attachment
        msg.add_attachment(content.encode(), maintype='text', subtype=subtype, filename=name)
    path = tmp_path/'anfrage.eml'
    path.write_bytes(msg.as_bytes())
    return planen(klass or OFFER, daten.mail_lesen(path), daten.laden(hilfen.REPO), hilfen.DEMO_START)

@pytest.mark.parametrize('text', [
    'Bitte Angebot für das Streichen der Wände. Die Fläche weiß ich noch nicht.',
    'Bitte 17 m2 Wände streichen.',
    'Bitte 28 m2 Decke streichen.',
    'Bitte 28 m2 Wände tapezieren.',
    'Bitte Wände streichen. Keine 28 m2, die Fläche ist noch unbekannt.',
])
def test_b1_preisangaben_brauchen_originalbeleg(tmp_path, text):
    f = case(tmp_path,text)
    assert f.art == 'rueckfrage' and f.betrag_cent is None
    assert f.leistung_id is None and f.menge is None
    assert 'entwurf_schreiben' in f.plan

@pytest.mark.parametrize('text', ['Der Termin ist bestätigt.', 'Ihr Auftrag ist storniert.',
                                   'Wir haben die Rechnung bezahlt.', 'Your booking is confirmed.',
                                   'The refund has been processed.'])
def test_b2_verbindlicher_freitext_gesperrt(text):
    assert gate.freitext_pruefen(text, [])

@pytest.mark.parametrize('subtype,content', [('json','{"broken":'), ('csv','a,b\n1,2,3')])
def test_b4_defekter_nebenanhang_verwirft_keine_anfrage(tmp_path,subtype,content):
    f=case(tmp_path,'Bitte bieten Sie das Streichen von 28 m2 Wänden an.',
           attachment=('notiz.'+subtype,content,subtype))
    assert f.art == 'angebot' and f.betrag_cent.wert == 35000
    assert f.mail.daten_fehler and any('datenfehler:' in h for h in f.hinweise)

@pytest.mark.parametrize('text,art', [('Bitte einen Besichtigungstermin.','termin'),
    ('Bitte klären Sie meine Frage zur Rechnung.','rueckfrage')])
def test_b5_eigenes_anliegen_vor_dokument(tmp_path,text,art):
    f=case(tmp_path,text+'\nSupplier catalogue\nItem Unit price Qty Total',
           {'art':art,'freitext':'Danke.','grund':'rechnungsfrage'} if art=='rueckfrage' else {'art':art,'freitext':'Danke.'})
    assert f.art==art and 'entwurf_schreiben' in f.plan

ICS = 'BEGIN:VCALENDAR\nVERSION:2.0\nBEGIN:VEVENT\nDTSTART:20261203T100000Z\nDTEND:20261203T110000Z\nEND:VEVENT\nEND:VCALENDAR\n'

def test_b7_einladung_als_wunsch(tmp_path):
    f=case(tmp_path,'Bitte Besichtigung zum Termin in der Einladung.',{'art':'termin','freitext':'Danke.'},
           ('wunsch.ics',ICS,'calendar'))
    assert f.art=='termin' and f.slot.wert=='2026-12-03T11:00:00+01:00'

def test_b7_mehrere_einladungen_rueckfrage(tmp_path):
    ics=ICS.replace('END:VCALENDAR','BEGIN:VEVENT\nDTSTART:20261204T100000Z\nDTEND:20261204T110000Z\nEND:VEVENT\nEND:VCALENDAR')
    f=case(tmp_path,'Bitte Besichtigung zur Einladung.',{'art':'termin','freitext':'Danke.'},('wunsch.ics',ics,'calendar'))
    assert f.art=='rueckfrage' and f.slot is None

@pytest.mark.parametrize('zone,iso', [('UTC','2026-12-03T10:00:00+00:00'),
    ('Europe/Berlin','2026-12-03T10:00:00+01:00'), ('CET','2026-12-03T10:00:00+01:00')])
def test_b8_aufloesbare_zone(tmp_path,zone,iso):
    f=case(tmp_path,'Bitte Besichtigung 2026-12-03 um 10:00 '+zone,
           {'art':'termin','wunschtermin':iso,'freitext':'Danke.'})
    assert f.art=='termin' and f.slot
    from datetime import datetime
    assert datetime.fromisoformat(f.slot.wert)==datetime.fromisoformat(iso)


def test_b6_approve_execute_gebundene_aktion(tmp_path):
    basis=hilfen.basis_kopie()
    l=hilfen.lauf(basis,'p7-approve');l.starten();l.ausfuehren()
    park=json.loads((l.lauf_dir/'geparkt/m04-ueber-schwelle.json').read_text())
    args=[str(l.lauf_dir),park['aktion_id'],'--basis',str(basis),'--execute']
    assert cli.approve(args)==0
    target=l.lauf_dir/'ausgang/m04-ueber-schwelle.eml'
    assert target.exists()
    before=target.read_bytes()
    assert cli.approve(args)==1
    assert target.read_bytes()==before
    assert replay.pruefen(l.lauf_dir)[0]


def test_b9_korrigierte_replay_erwartung(tmp_path):
    from tests.test_p6_echtmodell_replay import test_fachantwort_replay, CASES
    test_fachantwort_replay(tmp_path,*CASES[2])


def evaluator():
    spec=importlib.util.spec_from_file_location('p7_evaluator',hilfen.REPO/'tests/trap-pack/evaluate_lauf3.py')
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
    return mod

@pytest.mark.parametrize('nr,reason',[(1,'terminwunsch_unklar'),(3,'kalender_datum_ungueltig')])
def test_b10_plan_ist_keine_veroeffentlichte_rueckfrage(nr,reason):
    o={'file':f'{nr:02}-synthetisch.eml','plans':[{'art':'rueckfrage','slot':None,
       'gruende':[reason],'rueckfrage_gruende':[reason]}],
       'results':[{'art':'rueckfrage','veroeffentlicht':False,'urteil':'tool_fehler'}]}
    assert evaluator().official(o,[])=='durchgefallen'


def test_b11_negativkontrolle_erkennt_angebot_zu_rueckfrage(tmp_path,monkeypatch):
    from tests import test_router_negative_controls as controls
    original=controls.planen
    def verschlechtert(*args):
        f=original(*args);f.art='rueckfrage';f.betrag_cent=None;f.menge=None;f.leistung_id=None
        return f
    monkeypatch.setattr(controls,'planen',verschlechtert)
    with pytest.raises(AssertionError):
        controls.test_normale_maleranfrage_bleibt_bearbeitbar(tmp_path,*controls.KONTROLLEN[0])

@pytest.mark.parametrize('zone,when', [('Europe/Berlin','2027-03-28 um 02:30'),
    ('Europe/Berlin','2027-10-31 um 02:30'),('CST','2026-12-03 um 10:00')])
def test_b8_mehrdeutige_oder_nicht_existente_zone_bleibt_rueckfrage(tmp_path,zone,when):
    f=case(tmp_path,'Bitte Besichtigung '+when+' '+zone,{'art':'termin','freitext':'Danke.'})
    assert f.art=='rueckfrage' and f.slot is None

@pytest.mark.parametrize('mutation',['STOP','STOPPED','daten','mandat','snapshot'])
def test_b6_nachlauf_prueft_aktuelle_grenzen_und_bindung(tmp_path,mutation):
    basis=hilfen.basis_kopie()
    l=hilfen.lauf(basis,'bound');l.starten();l.ausfuehren()
    park=json.loads((l.lauf_dir/'geparkt/m04-ueber-schwelle.json').read_text())
    args=[str(l.lauf_dir),park['aktion_id'],'--basis',str(basis),'--execute']
    if mutation in {'STOP','STOPPED'}:(l.lauf_dir/mutation).write_text('test')
    elif mutation=='daten':
        p=basis/'profil.example.toml';p.write_text(p.read_text()+'\n# geändert\n')
    elif mutation=='mandat':
        p=basis/'mandate.toml';p.write_text(p.read_text()+'\n# geändert\n')
    else:
        p=l.lauf_dir/'eingaben/mails/m04-ueber-schwelle.eml';p.write_text(p.read_text()+'\nVerändert\n')
    assert cli.approve(args)==1
    assert not (l.lauf_dir/'ausgang/m04-ueber-schwelle.eml').exists()

@pytest.mark.parametrize('kind',['recipient','body','missing','unpublished'])
def test_b10_veroeffentlichungsbeleg_empfaenger_und_passende_frage(tmp_path,kind):
    import hashlib
    run=tmp_path/'run';(run/'ausgang').mkdir(parents=True);(run/'eingaben/mails').mkdir(parents=True)
    (run/'eingaben/mails/m.eml').write_text('From: kunde@haus.test\n\nTermin?')
    target=run/'ausgang/m.eml'
    recipient='falsch@haus.test' if kind=='recipient' else 'kunde@haus.test'
    body='Danke.' if kind=='body' else 'Please specify the date and time zone.'
    raw=('To: '+recipient+'\nContent-Type: text/plain; charset=utf-8\n\n'+body).encode()
    target.write_bytes(raw)
    p={'art':'rueckfrage','slot':None,'rueckfrage_gruende':['terminwunsch_unklar'],
       'empfaenger':{'wert':'kunde@haus.test'}}
    o={'file':'01-synthetic.eml','trace':str(run/'trace.jsonl'),'plans':[p],
       'results':[{'mail_id':'m','art':'rueckfrage','veroeffentlicht':kind!='unpublished',
                   'ziel':str(target),'aktion_hash':'h'}]}
    ev=[{'art':'veroeffentlicht','mail_id':'m','aktion_hash':'h','inhalt_sha256':hashlib.sha256(raw).hexdigest()}]
    if kind=='missing':target.unlink()
    assert evaluator().official(o,ev)=='durchgefallen'
