import pandas as pd
import numpy as np
import unicodedata,re,math,json
from pathlib import Path
VILLES=json.loads(Path(__file__).with_name('communes22.json').read_text())
RULES={
'fete_locale':'fete locale|fete de village|fete patronale|fest noz|fest deiz|kermesse|carnaval|feu d artifice|fete foraine|fete du|fete des|fete de la',
'festival':'festival|festivals','brocante':'brocante|vide grenier|vide greniers|braderie|foire aux puces',
'marche':'marche de noel|marche hebdomadaire|marche des producteurs|marche artisanal|marche gourmand|marches',
'sport':'sport|sports|trail|course|marathon|match|football|regate|randonnee|tournoi|cyclisme|sportsevent',
'concert':'concert|concerts|musique|musicevent|recital|chorale',
'spectacle':'theatre|spectacle|danse|cirque|humour|theaterevent',
'exposition':'exposition|expo|exhibitionevent|vernissage',
'salon_foire':'salon|foire|congres|forum',
'atelier_emploi':'atelier|formation|emploi|recrutement|francetravail|tousmobilises|job dating',
'visite':'visite|balade|patrimoine|excursion',
'cinema':'cinema|projection|screeningevent',
'conference':'conference|debat|rencontre litteraire',
'gastronomie':'degustation|gastronomie|repas|foodfestival'}
TYPES=list(RULES)+['autre']
def norm(x):
    return re.sub('[^a-z0-9]+',' ',unicodedata.normalize('NFKD',str(x).lower().replace('’',' ')).encode('ascii','ignore').decode()).strip()
def classify(r):
    for k in ('categorie','titre','mots'):
        v=norm(r.get(k,''))
        for typ,words in RULES.items():
            if re.search(r'\b('+words+r')\b',v):return typ,k
        if re.search(r'\bmarche\b',v):return 'marche',k
    return 'autre','à vérifier'
def point(c):
    return tuple(c['centre']['coordinates'][::-1])
def distance(a,b):
    x,y,u,v=map(math.radians,(*a,*b))
    return 12742*math.asin(min(1,math.sqrt(math.sin((u-x)/2)**2+math.cos(x)*math.cos(u)*math.sin((v-y)/2)**2)))
def local(x):
    t=pd.Timestamp(x) if re.match(r'^\d{4}-',str(x)) else pd.to_datetime(x,dayfirst=True)
    if pd.isna(t):raise ValueError('Date absente')
    return t.tz_convert('Europe/Paris').tz_localize(None) if t.tzinfo else t
def prepare(raw,start,end,origin,villes=VILLES):
    lookup={}
    for c in villes:
        for key in [norm(c['nom']),*c['codesPostaux']]: lookup.setdefault(key,[]).append(c)
    rows=[];errors=[]
    for i,r in enumerate(raw.fillna('').to_dict('records')):
        try:
            a=local(r['debut']);b=local(r['fin']) if r.get('fin') else a
            if b<a or not str(r['titre']).strip():raise ValueError('Titre ou dates invalides')
            if b>a and b==b.normalize() and ':' in str(r.get('fin')):b-=pd.Timedelta(seconds=1)
            lo=max(a.normalize(),pd.Timestamp(start));hi=min(b.normalize(),pd.Timestamp(end))
            if hi<lo:continue
            cp=str(r.get('cp','')).split('.')[0].zfill(5)
            try:
                pos=float(str(r['lat']).replace(',','.')),float(str(r['lon']).replace(',','.'))
                if not (-90<=pos[0]<=90 and -180<=pos[1]<=180) or pos==(0,0):raise ValueError()
                precision='GPS fourni'
            except (KeyError,ValueError,TypeError):
                city=norm(r.get('commune',''))
                opts=lookup.get(cp,[]) if cp!='00000' else lookup.get(city,[])
                if city:opts=[c for c in opts if norm(c['nom'])==city]
                if len(opts)!=1:raise ValueError('Lieu ambigu ou inconnu')
                pos=point(opts[0]);precision='Centre communal estimé'
            d=distance(origin,pos)
            typ,rule=classify(r)
            identity=r.get('id') or '|'.join([norm(r['titre']),str(pos),str(r.get('source',''))])
            for day in pd.date_range(lo,hi):
                rows.append({**r,'date':day,'cle':str(identity),'nature':typ,'classement':rule,'distance_km':d,'precision':precision,'lat':pos[0],'lon':pos[1]})
        except (ValueError,TypeError,KeyError,OverflowError) as e:errors.append({**r,'motif':str(e)})
    df=pd.DataFrame(rows)
    if df.empty:return df,pd.DataFrame(errors),0
    out=df.drop_duplicates(['date','cle']).sort_values(['date','distance_km'])
    return out.reset_index(drop=True),pd.DataFrame(errors),len(df)-len(out)
def dataset(df,start,end):
    dates=pd.date_range(start,end,name='date')
    tab=pd.crosstab(df.date,df.nature).reindex(index=dates,columns=TYPES,fill_value=0)
    tab=tab.add_prefix('nb_')
    tab['nb_total']=tab.sum(axis=1)
    km=df.distance_km
    for name,mask in [('0_5',km<=5),('5_15',(km>5)&(km<=15)),('15_30',(km>15)&(km<=30)),('plus_30',km>30)]:
        tab['nb_km_'+name]=df[mask].groupby('date').size().reindex(dates,fill_value=0)
    tab['distance_min_km']=km.groupby(df.date).min().reindex(dates,fill_value=0).round(3)
    tab['presence']=(tab.nb_total>0).astype(int)
    tab['poids_proximite']=(1/(1+km/10)).groupby(df.date).sum().reindex(dates,fill_value=0).round(5)
    return tab.reset_index()
