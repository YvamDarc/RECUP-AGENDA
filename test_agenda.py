from moteur import *
from sources import events
from streamlit.testing.v1 import AppTest
def test_geo():
    assert 111<distance((0,0),(0,1))<112
    assert classify({'titre':'Fête du port'})[0]=='fete_locale'
def test_days():
    r=dict(titre='Concert',debut='2026-03-01',fin='2026-03-03',lat=48,lon=-2)
    d,e,n=prepare(pd.DataFrame([r,r,dict(r,lat='',lon='')]),'2026-03-02','2026-03-04',(48,-2))
    t=dataset(d,'2026-03-02','2026-03-04')
    assert n==2 and len(e)==1 and t.nb_concert.tolist()==[1,1,0]
    assert t.nb_km_0_5.tolist()==[1,1,0]
def test_web():
    assert len(list(events({'@graph':[{'@type':'MusicEvent','name':'Concert','startDate':'2026-01-02'}]},'https://example.org')))==1
def test_demo():
    a=AppTest.from_file('app.py',default_timeout=30).run()
    a.radio[0].set_value('Démo').run()
    a.button[0].click().run()
    assert not a.error and not a.exception and a.metric[0].value=='4'
