"""Exécuter depuis la racine de SecuriLog. Analyse locale de l'apprentissage uniquement."""
import csv,json,hashlib,os,sys,io,uuid
from datetime import datetime,timedelta,timezone
from pathlib import Path
from collections import Counter,defaultdict
os.umask(0o077)
root=Path.cwd()
d=root/'data/ml/securilog_auth_sessions/historique_v1/20261211T215102Z-c1f0489d'
def check(ok,msg):
    if not ok:sys.exit(msg)
def sha(b):return hashlib.sha256(b).hexdigest()
def read(p):return json.loads(p.read_bytes())
def date(t):return datetime.fromisoformat(t.replace('Z','+00:00')).astimezone(timezone.utc)
check((d/'manifest.json').is_file(),'Export historique introuvable. Vérifie le dossier du projet.')
m=read(d/'manifest.json')
for name in ['apprentissage.csv','traces.json']:
    check(sha((d/name).read_bytes())==m['fichiers'][name],'Export modifié '+name)
tr=read(d/'traces.json')
rows=list(csv.DictReader((d/'apprentissage.csv').read_text().splitlines()))
ids={}
for r in rows:
    t=tr[r['fenetre']]
    check(t['partition']=='apprentissage','Partition incorrecte')
    for i in t['ids']:
        check(i not in ids,'Événement partagé')
        ids[i]=None
with (root/'data/windows-real/windows-auth-live.jsonl').open('rb') as f:
    raw=f.read(m['lecture']['octets_snapshot'])
check(sha(raw)==m['source_sha256'],'Historique remplacé ou modifié. Arrêt sans export.')
for line in raw.decode('utf-8-sig').split('\n')[:-1]:
    if line.strip():
        e=json.loads(line)
        if e.get('event_id') in ids:ids[e['event_id']]=e
check(all(ids.values()),'Traces manquantes')
by=defaultdict(list)
windows=[]
for r in rows:
    t=tr[r['fenetre']]
    ev=[ids[i] for i in t['ids']]
    check(sha(json.dumps(ev,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode())==t['sha256'],'Trace incohérente')
    def key(e):return tuple(x.strip().casefold() for x in (e['host']['name'],e['user'].get('domain',''),e['user']['name']))
    k=key(ev[0])
    a=date(r['debut_utc'])
    b=a+timedelta(minutes=1)
    for e in ev:
        x=date(e['@timestamp'])
        check(key(e)==k and a<=x<b,'Compte ou date incohérents')
        by[k].append((x,str(e['event']['code'])))
    windows.append((r,k,b))
start=date('2026-11-27T13:17:00Z')
summary=[]
for k,events in by.items():
    c=Counter(code for x,code in events if start<=x<start+timedelta(minutes=3))
    if c:summary.append((c['4625'],c['4624']))
print('27 novembre, 13 h 17 à 13 h 20 UTC (fin exclue)')
for i,(fail,ok) in enumerate(summary,1):print('Groupe',i,'| échecs',fail,'| succès',ok)
if summary==[(7,0)]:print('Les sept échecs concernent le même poste, domaine et compte.')
else:print('Groupes avec échec',sum(f>0 for f,s in summary),'| échecs au total',sum(f for f,s in summary))
cols=['fenetre','debut_utc','tentatives','echecs']
extra=['succes','taux_echec','echecs_max_10s','echecs_5min','succes_5min','minutes_actives_5min']
for r,k,b in windows:
    past=[(x,c) for x,c in by[k] if b-timedelta(minutes=5)<=x<b]
    r.update(echecs_5min=sum(c=='4625' for x,c in past),succes_5min=sum(c=='4624' for x,c in past),minutes_actives_5min=len({x.replace(second=0,microsecond=0) for x,c in past}))
out=d.parent.parent/'preparation_auth'/uuid.uuid4().hex
out.mkdir(parents=True)
for name,fields in [('v1',cols),('v2',cols+extra),('suggestions',['fenetre','suggestion'])]:
    with (out/(name+'.csv')).open('x',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore')
        w.writeheader()
        w.writerows(rows)
meta=dict(source=d.name,manifest_source=sha((d/'manifest.json').read_bytes()),script=sha(Path(__file__).read_bytes()),utc=datetime.now(timezone.utc).isoformat(),variables={'v1':cols[2:],'v2':cols[2:]+extra},limite='Comptages sur les événements retenus en apprentissage, collecte potentiellement incomplète. Aucune étiquette confirmée.',fichiers={p.name:sha(p.read_bytes()) for p in out.iterdir()})
(out/'manifest.json').write_text(json.dumps(meta,indent=2,ensure_ascii=False))
print('V1 et V2 préparées pour',len(rows),'fenêtres chacune. Aucun entraînement.')
print(out)
