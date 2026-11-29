"""Geldpfad ausschließlich offline: Fake-Transport, keine Schlüssel/Netzaufrufe."""
import json
from dataclasses import replace
from pathlib import Path
import pytest
from tests import hilfen
from bueroagent.budget import Budget, BudgetUeberschritten
from bueroagent.mandate import laden
from bueroagent.model.base import Adapter, ModellFehler, ModellAbgebrochen
from bueroagent.model.guthaben_claude import GuthabenClaudeAdapter,KostenBuch
from bueroagent.model.ausgabe import AusgabeUngueltig
from bueroagent.planner import SCHEMA
from bueroagent.runner import Lauf
from bueroagent.uhr import VirtuelleUhr

@pytest.mark.parametrize('error',[ModellFehler,ModellAbgebrochen])
def test_b3_fehlversuch_ohne_abrechnung_kostet_obergrenze(tmp_path,error):
    class Paid(Adapter):
        echt=True
        def budgetbedarf(self,*a):return {'kosten_cent':3,'tokens':20}
        def antworte(self,*a):raise error('offline fake')
    basis=hilfen.basis_kopie()
    m=basis/'mandate.toml'
    m.write_text(m.read_text().replace('kostenlimit_cent_je_lauf = 0','kostenlimit_cent_je_lauf = 100'))
    inbox=tmp_path/'in';inbox.mkdir()
    (inbox/'m.eml').write_text('From: test@haus.test\n\nHallo')
    l=Lauf(basis,tmp_path/'runs','paid-failure',Paid(),VirtuelleUhr(hilfen.DEMO_START),eingang=inbox)
    l.starten();l.ausfuehren()
    assert l.budget.stand()['verbucht']=={'kosten_cent':3,'tokens':20,'schritte':1}
    assert not l.budget.stand()['reserviert']

@pytest.mark.parametrize('mode',['format','transport','abort','success'])
def test_b3_adapter_abrechnung_trotz_fehlversuch(tmp_path,mode):
    calls=[]
    def transport(argv,env,limit,abort):
        calls.append(1)
        if mode=='abort':raise ModellAbgebrochen('fake abort')
        if mode=='transport':return 5,'unknown'
        Path(argv[7]).write_text('' if mode=='format' else '{"art":"rueckfrage","freitext":"Danke."}')
        return 0,'fake: 100 ein / 20 aus = 0.000100 $ (stop: end_turn)'
    a=GuthabenClaudeAdapter(arbeitsordner=tmp_path/'io',kostenbuch=KostenBuch(tmp_path/'kosten.jsonl'),
        sichtung=tmp_path/'sichtung',werkzeug=tmp_path/'does-not-exist',prozess=transport)
    b=Budget(tmp_path/'budget.json',replace(laden(hilfen.REPO/'mandate.toml'),kostenlimit_cent_je_lauf=100))
    rid=b.reservieren('model',**a.budgetbedarf([],SCHEMA,{}))
    try:
        a.antworte([],SCHEMA,{})
        assert mode=='success'
    except ModellFehler:
        assert mode!='success'
    finally:b.modell_abschliessen(rid,a.letzter_verbrauch)
    spent=b.stand()['verbucht']
    assert spent['kosten_cent']>=1 and spent['tokens']>=120
    if mode=='format':assert spent['tokens']==240 and len(calls)==2
    if mode=='success':assert spent['tokens']==120 and len(calls)==1
    assert not b.stand()['reserviert']


def test_b3_mehrverbrauch_bleibt_gebucht_und_stoppt(tmp_path):
    b=Budget(tmp_path/'b.json',replace(laden(hilfen.REPO/'mandate.toml'),kostenlimit_cent_je_lauf=100))
    rid=b.reservieren('model',kosten_cent=1,tokens=10)
    with pytest.raises(BudgetUeberschritten):
        b.modell_abschliessen(rid,{'kosten_cent':2,'tokens':11,'schritte':1})
    assert b.stand()['verbucht']['kosten_cent']==2 and not b.stand()['reserviert']
