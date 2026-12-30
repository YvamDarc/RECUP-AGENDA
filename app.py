import streamlit as st
import pandas as pd
import plotly.express as px
from datetime import date,timedelta
from io import BytesIO
from sources import agenda,crawl
from moteur import VILLES,point,prepare,dataset,TYPES
import requests

st.set_page_config(page_title='Agenda 22',layout='wide')
st.title('Agenda 22')
st.caption('Côtes-d’Armor · Événements et fréquentation potentielle')
@st.cache_data(ttl=86400)
def postal(cp):
    if cp.startswith('22'):return [v for v in VILLES if cp in v['codesPostaux']]
    r=requests.get('https://geo.api.gouv.fr/communes',params={'codePostal':cp,'fields':'nom,code,codesPostaux,centre'},timeout=12)
    r.raise_for_status()
    return r.json()
def csv(d):
    d=d.copy()
    for c in d.select_dtypes(include=['object','string']):
        d[c]=d[c].map(lambda x:"'"+str(x) if str(x).lstrip().startswith(('=','+','-','@')) else x)
    return d.to_csv(index=False,sep=';',date_format='%Y-%m-%d').encode('utf-8-sig')
with st.sidebar:
    st.header('Zone d’étude')
    cp=st.text_input('Code postal de référence','22000',max_chars=5)
    if len(cp)!=5 or not cp.isdigit():st.stop()
    try:opts=postal(cp)
    except requests.RequestException:st.error('Référentiel indisponible.');st.stop()
    if not opts:st.warning('Code postal inconnu.');st.stop()
    city=st.selectbox('Commune de référence',opts,format_func=lambda v:v['nom'])
    lat,lon=point(city)
    if st.checkbox('Utiliser les coordonnées de mon établissement'):
        lat=st.number_input('Latitude',-90.,90.,lat,format='%.6f')
        lon=st.number_input('Longitude',-180.,180.,lon,format='%.6f')
    radius=st.number_input('Rayon en km · 0 pour tout garder',0,2000,30)
    st.caption('Distance à vol d’oiseau. Le rayon ne rajoute pas les départements voisins à OpenAgenda 22.')
    start=st.date_input('Du',date.today()-timedelta(days=30))
    end=st.date_input('Au',date.today())
    if end<start:st.error('Dates inversées.');st.stop()
    st.markdown('[OpenAgenda • données publiques](https://public.opendatasoft.com/explore/dataset/evenements-publics-openagenda/) · [Communes • API Géo](https://geo.api.gouv.fr/)')
st.subheader('Collecter des événements')
source=st.radio('Source',['OpenAgenda 22','Site web','Fichier','Démo'],horizontal=True,label_visibility='collapsed')
key=[source,start,end]
if source=='Site web':
    url=st.text_input('URL HTTPS de la rubrique agenda','https://www.cotesdarmor.com/agenda/fetes-et-manifestations/')
    limit=st.number_input('Pages à parcourir au maximum',1,2000,30)
    st.caption('Suit les liens d’agenda du même domaine. Seules les fiches publiques Event en JSON-LD sont lisibles. Vérifier les conditions du site.')
    key.extend([url,limit])
if source=='Fichier':
    f=st.file_uploader('Journal CSV ou Excel · une ligne par créneau',type=['csv','xlsx'])
    if not f:st.stop()
    import hashlib
    key.append(hashlib.sha256(f.getvalue()).hexdigest())
    try:
        table=pd.read_excel(f,dtype=str) if f.name.endswith('.xlsx') else pd.read_csv(f,sep=None,engine='python',dtype=str)
    except Exception:st.error('Vérifier le format et l’encodage UTF-8.');st.stop()
    mapping={}
    cols=st.columns(3)
    for i,k in enumerate(['titre','debut','fin','categorie','commune','cp','lat','lon','id','url','mots','source']):
        names=[None,*table.columns]
        mapping[k]=cols[i%3].selectbox(k+(' *' if i<2 else ''),names,index=names.index(k) if k in names else 0)
    key.append(mapping)
if st.button('Charger les événements',type='primary'):
    st.session_state.pop('batch',None)
    try:
        log=[];left=0
        with st.spinner('Lecture des événements…'):
            if source=='OpenAgenda 22':raw=pd.DataFrame(agenda(start,end))
            elif source=='Site web':
                msg=st.empty()
                rows,log,left=crawl(url,limit,lambda i,u:msg.caption(f'Page {i} · {u}'))
                raw=pd.DataFrame(rows);msg.empty()
            elif source=='Fichier':
                if not mapping['titre'] or not mapping['debut']:raise ValueError('Associer le titre et la date de début.')
                raw=pd.DataFrame({k:table[v] for k,v in mapping.items() if v})
            else:
                raw=pd.DataFrame([dict(titre=t,debut=str(start+timedelta(days=i)),commune=c,source='Fictif') for i,(t,c) in enumerate([('Fête du port','Plérin'),('Concert folk','Saint-Brieuc'),('Vide-greniers','Quessoy'),('Trail','Langueux')])])
        st.session_state.batch=(key,raw,log,left,str(pd.Timestamp.now(tz='Europe/Paris')))
    except Exception as e:st.error(f'Collecte interrompue. {e}')
if 'batch' not in st.session_state or st.session_state.batch[0]!=key:st.stop()
_,raw,log,left,stamp=st.session_state.batch
st.caption(f'Collecte du {stamp[:19]} · {len(raw)} créneaux bruts')
if log:
    with st.expander(f'{len(log)} pages examinées · {left} liens encore en attente'):
        st.dataframe(pd.DataFrame(log,columns=['URL','Résultat']))
    if left:st.warning('Parcours partiel. Augmenter le nombre de pages si nécessaire.')
if raw.empty:st.warning('Aucune fiche lisible. Vérifier la période ou changer de source.');st.stop()
st.download_button('Archiver les créneaux bruts',csv(raw),'journal_brut.csv')
d,errors,duplicates=prepare(raw,start,end,(lat,lon))
st.caption(f'{duplicates} répétitions événement/jour retirées · {len(errors)} créneaux à contrôler')
if len(errors):
    with st.expander('Dates ou lieux à corriger'):
        st.dataframe(errors);st.download_button('Exporter les anomalies',csv(errors),'anomalies.csv')
if radius and len(d):d=d[d.distance_km<=radius].copy()
if d.empty:st.warning('Aucun événement exploitable dans ce périmètre.');st.stop()
st.subheader('Vérifier les catégories')
st.caption('La catégorie de la source est conservée. Le classement proposé utilise ensuite le titre et les mots-clés. Une correction s’applique à toutes les dates de la fiche.')
ref=d.drop_duplicates('cle').set_index('cle')
edit=ref[[k for k in ['titre','categorie','commune','nature'] if k in ref]].copy()
edit['inclure']=True
ed=st.data_editor(edit,hide_index=True,disabled=[c for c in edit if c not in ('nature','inclure')],column_config={'nature':st.column_config.SelectboxColumn('Nature',options=TYPES,required=True)},key='ed'+stamp+str((lat,lon,radius)),width='stretch')
d=d[d.cle.isin(ed.index[ed.inclure])].copy()
if d.empty:st.stop()
d['nature']=d.cle.map(ed.nature)
d['jour']=d.date.dt.dayofweek.map(dict(enumerate('Lundi Mardi Mercredi Jeudi Vendredi Samedi Dimanche'.split())))
d['origine_lat']=lat;d['origine_lon']=lon;d['collecte']=stamp
tab=dataset(d,start,end)
a,b,c=st.columns(3)
a.metric('Événements distincts',d.cle.nunique());b.metric('Jours avec événement',int(tab.presence.sum()));c.metric('Lieu estimé',d[d.precision.str.startswith('Centre')].cle.nunique())
st.warning('Zéro signifie aucun événement repéré. Les archives peuvent être incomplètes. Pour une validation historique, vérifier ce qui était annoncé à la date de prévision.')
x,y,z=st.tabs(['Analyse','Journal détaillé','Variables quotidiennes'])
with x:
    group=st.radio('Regrouper par',['Date','Jour de semaine','Nature','Distance'],horizontal=True)
    d['tranche']=pd.cut(d.distance_km,[-1,5,15,30,float('inf')],labels=['0–5','>5–15','>15–30','>30'])
    col={'Date':'date','Jour de semaine':'jour','Nature':'nature','Distance':'tranche'}[group]
    if col=='date':g=tab[['date','nb_total']].rename(columns={'nb_total':'nombre'})
    elif col=='jour':
        g=tab.assign(jour=tab.date.dt.weekday).groupby('jour').nb_total.mean().reset_index(name='nombre')
        g.jour=g.jour.map(dict(enumerate('Lundi Mardi Mercredi Jeudi Vendredi Samedi Dimanche'.split())))
    else:g=d.groupby(col,observed=True).size().reset_index(name='nombre')
    label='Moyenne par jour' if col=='jour' else 'Présences événementielles'
    fig=px.bar(g.assign(serie=label),x=col,y='nombre',color='serie',title=label+' · '+city['nom'],labels={col:'Distance (km)' if col=='tranche' else group,'nombre':label,'serie':'Mesure'})
    fig.update_layout(showlegend=True,legend_orientation='h',legend_y=-.32)
    st.plotly_chart(fig,width='stretch')
    st.caption('Une fête de trois jours compte pour trois présences. La moyenne inclut les jours sans événement repéré.')
with y:st.dataframe(d,width='stretch')
with z:st.dataframe(tab,width='stretch')
st.download_button('Télécharger le CSV pour Precap',csv(tab),'evenements_precap.csv',type='primary')
st.download_button('Télécharger le journal avec distances',csv(d),'distances.csv')
st.caption('Dans Precap, sélectionner date puis les variables numériques. distance_min_km vaut 0 sans événement, à lire avec presence. Le poids additionne 1 / (1 + km / 10) par événement.')
