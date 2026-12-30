import requests, json, time, re
from urllib.parse import urljoin,urlsplit,urldefrag
from urllib.robotparser import RobotFileParser
from collections import deque
from bs4 import BeautifulSoup
import pandas as pd

API='https://public.opendatasoft.com/api/explore/v2.1/catalog/datasets/evenements-publics-openagenda'
FIELDS='uid,title_fr,category,keywords_fr,location_city,location_postalcode,location_coordinates,timings,canonicalurl,status,updatedat,firstdate_begin,lastdate_end'
def agenda(start,end):
    a=pd.Timestamp(start).tz_localize('Europe/Paris').isoformat()
    b=(pd.Timestamp(end)+pd.Timedelta(days=1)).tz_localize('Europe/Paris').isoformat()
    where=f"""location_department="Côtes-d'Armor" AND firstdate_begin < date'{b}' AND lastdate_end >= date'{a}'"""
    r=requests.get(API+'/exports/json',params=dict(where=where,select=FIELDS,limit=-1),timeout=100)
    r.raise_for_status()
    rows=[]
    for e in r.json():
        if str(e.get('status'))=='6':continue
        pos=e.get('location_coordinates') or {}
        slots=e.get('timings') or []
        if isinstance(slots,str): slots=json.loads(slots)
        for t in slots or [{'begin':e['firstdate_begin']}]:
            rows.append(dict(id='oa-'+str(e['uid']),titre=e['title_fr'],debut=t['begin'],fin=t.get('end'),
                commune=e['location_city'],cp=e['location_postalcode'],lat=pos.get('lat'),lon=pos.get('lon'),
                categorie=e['category'] or '',mots=str(e['keywords_fr'] or ''),url=e['canonicalurl'],
                source='OpenAgenda',maj=e['updatedat'],creneaux='détaillés' if slots else 'début seul'))
    return rows

def dict1(obj):
    if isinstance(obj,list): obj=next(iter(obj),{})
    return obj if isinstance(obj,dict) else {}

def events(obj,url):
    if isinstance(obj,list):
        for v in obj: yield from events(v,url)
    elif isinstance(obj,dict):
        typ=obj.get('@type','')
        if isinstance(typ,list):typ=next((x for x in typ if x.endswith('Event')),'')
        if str(typ).endswith('Event') and obj.get('startDate') and obj.get('name') and 'Cancelled' not in str(obj.get('eventStatus')):
            loc=dict1(obj.get('location'))
            addr=dict1(loc.get('address'))
            geo=dict1(loc.get('geo'))
            link=urljoin(url,str(obj.get('url') or url))
            yield dict(titre=obj['name'],debut=obj['startDate'],fin=obj.get('endDate'),
                commune=addr.get('addressLocality'),cp=addr.get('postalCode'),lat=geo.get('latitude'),
                lon=geo.get('longitude'),categorie=obj.get('genre') or typ,mots=str(obj.get('keywords','')),
                url=link,source=urlsplit(url).hostname)
        for v in obj.values():
            if isinstance(v,(list,dict)): yield from events(v,url)

def crawl(seed,limit,progress):
    host=urlsplit(seed).netloc
    allowed={'www.cotesdarmor.com','www.baiedesaintbrieuc.com','www.dinan-capfrehel.com','www.bretagne-cotedegranitrose.com','www.tourismebretagne.com'}
    try:
        import streamlit as st
        allowed.update(st.secrets.get('AGENDA_HOSTS',[]))
    except FileNotFoundError:pass
    if host not in allowed or not re.fullmatch('[a-z0-9.-]+',host) or urlsplit(seed).scheme!='https':
        raise ValueError('Domaine non autorisé. Voir README pour ajouter un agenda public.')
    def read(u):
        with requests.get(u,headers={'User-Agent':'Agenda22Bot/1.0'},timeout=12,allow_redirects=False,stream=True) as r:
            if r.status_code!=200:raise ValueError(f'HTTP {r.status_code}')
            buf=bytearray()
            for chunk in r.iter_content(65536):
                buf.extend(chunk)
                if len(buf)>5000000:raise ValueError('Page trop volumineuse')
            return bytes(buf)
    rp=RobotFileParser()
    rp.parse(read('https://'+host+'/robots.txt').decode(errors='replace').splitlines())
    todo=deque([seed]); seen={seed}; rows=[]; log=[]
    while todo and len(log)<limit:
        url=todo.popleft()
        progress(len(log)+1,url)
        if not rp.can_fetch('Agenda22Bot',url):
            log.append((url,'Interdit par robots.txt'));continue
        time.sleep(max(1,rp.crawl_delay('Agenda22Bot') or 1))
        try:
            soup=BeautifulSoup(read(url),'html.parser')
            n=len(rows); bad=0
            for tag in soup.select('script[type="application/ld+json"]'):
                try:rows.extend(events(json.loads(tag.get_text()),url))
                except (ValueError,TypeError,AttributeError):bad+=1
            log.append((url,f'{len(rows)-n} fiches · {bad} blocs illisibles'))
            for tag in soup.select('a[href],link[rel=next][href]'):
                u=urldefrag(urljoin(url,tag['href']))[0]
                z=urlsplit(u)
                if z.scheme=='https' and z.netloc==host and u not in seen and re.search(r'agenda|evenement|fete|manifestation|spectacle|sortir|/offres/|/page/|[?&]page=',u,re.I):
                    seen.add(u)
                    if 'TFOFMA' in u and 'TFOFMA' not in url:todo.appendleft(u)
                    else:todo.append(u)
        except (requests.RequestException,ValueError) as err: log.append((url,str(err)))
    return rows,log,len(todo)
