"""SecuriLog. Simulation hors ligne de séquences d'authentification, apprentissage uniquement."""
import csv, json, hashlib, random, os, sys, tempfile
from collections import Counter
from datetime import datetime, timezone, timedelta
from pathlib import Path

BASE=Path('data/ml/securilog_auth_sessions')
SOURCE='d2a4c08a16f74eefbdc0ed70f51351be'
SEED=20261211
V1=['tentatives','echecs']
V2=V1+['succes','taux_echec','echecs_max_10s','echecs_5min','succes_5min','minutes_actives_5min']
SCENARIOS={'habituel':'normale','erreur_occasionnelle':'normale',
           'pic_inhabituel':'anomalie_simulee','repetition_repartie':'anomalie_simulee'}

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def check(ok,msg):
    if not ok: raise SystemExit(msg)

def sequence(r,scenario,volumes):
    # Les secondes 240 à 299 constituent la minute à classer.
    events=[]
    def add(minute,n,fail,burst=False):
        start=r.randrange(49) if burst else 0
        for t in r.sample(range(start,start+12 if burst else 60),n):
            events.append((minute*60+t,fail))
    def background():
        for minute in range(4):
            if r.random()<.18:add(minute,1,False)
    if scenario=='habituel':
        background()
        add(4,r.choice(volumes),False)
    elif scenario=='erreur_occasionnelle':
        background()
        add(4,r.choice([1,1,2,3]),True)
        add(4,r.choice([0,1,1,2]),False)
    elif scenario=='pic_inhabituel':
        background()
        add(4,r.randint(3,8),True,True)
        add(4,r.choice([0,0,1]),False)
    else:
        for minute in r.sample(range(4),r.randint(2,4)):
            add(minute,r.randint(1,3),True)
        add(4,r.randint(1,3),True)
        add(4,r.choice([0,0,1]),False)
    return sorted(events)

def features(events):
    current=[(t,f) for t,f in events if 240<=t<300]
    failures=[t for t,f in current if f]
    peak=max((sum(t<=s<t+10 for s in failures) for t in failures),default=0)
    n=len(current)
    k=len(failures)
    total=sum(f for t,f in events)
    return dict(zip(V2,[n,k,n-k,k/n,peak,total,len(events)-total,len({t//60 for t,f in events})]))

def main():
    os.umask(0o077)
    source=BASE/'preparation_auth'/SOURCE
    manifest=source/'manifest.json'
    check(manifest.is_file(),'Préparation V1/V2 introuvable. Lancer depuis ~/securilog-bigdata.')
    meta=json.loads(manifest.read_bytes())
    check(meta['variables']=={'v1':V1,'v2':V2},'Variables incompatibles.')
    inputs={}
    for name in ['v1','v2']:
        path=source/(name+'.csv')
        check(sha(path)==meta['fichiers'][path.name],'Empreinte incorrecte '+path.name)
        with path.open(encoding='utf-8-sig') as f:inputs[name]=list(csv.DictReader(f))
    rows=inputs['v2']
    check(len(rows)==len(inputs['v1'])==53 and len({x['fenetre'] for x in rows})==53,'53 fenêtres distinctes attendues.')
    check(all(all(x[k]==y[k] for k in ['fenetre','debut_utc']+V1) for x,y in zip(rows,inputs['v1'])),'V1 et V2 non alignées.')
    volumes=sorted(int(x['tentatives']) for x in rows if int(x['echecs'])==0 and 1<=int(x['tentatives'])<=60)
    check(volumes,'Aucune minute sans échec exploitable.')
    script=sha(Path(__file__))
    ref=sha(manifest)
    key=hashlib.sha256(f'{script}|{ref}|{SEED}|{sys.version}'.encode()).hexdigest()[:16]
    parent=BASE/'synthetique_v1'
    parent.mkdir(parents=True,exist_ok=True)
    out=parent/key
    if out.exists():
        info=json.loads((out/'manifest.json').read_bytes())
        check(all(sha(out/name)==digest for name,digest in info['fichiers'].items()),'Export existant modifié.')
        print('Lot déjà généré et vérifié. Ne pas le compter deux fois.',out)
        return
    r=random.Random(SEED)
    batch=[]
    # Chaque bloc de dix contient les quatre scénarios pour les futurs paliers.
    for i in range(10):
        block=list(SCENARIOS)*2+[list(SCENARIOS)[i%2],list(SCENARIOS)[2+i%2]]
        r.shuffle(block)
        batch.extend(block)
    labels=Counter()
    distinct=set()
    with tempfile.TemporaryDirectory(dir=parent) as temp:
        folder=Path(temp)/'lot'
        folder.mkdir()
        with (folder/'v1.csv').open('w',newline='') as one,(folder/'v2.csv').open('w',newline='') as two,(folder/'scenarios.csv').open('w',newline='') as trace,(folder/'evenements.jsonl').open('w') as logs:
            writers=[csv.writer(f) for f in [one,two,trace]]
            w1,w2,wt=writers
            for w,cols in [(w1,V1),(w2,V2)]:w.writerow(['fenetre']+cols+['etiquette','origine'])
            wt.writerow(['fenetre','scenario','debut_minute_cible_utc','palier_entree_pct'])
            for i,scenario in enumerate(batch):
                sid=f'sim-{key}-{i:03d}'
                label=SCENARIOS[scenario]
                labels[label]+=1
                start=datetime(2000,1,1,tzinfo=timezone.utc)+timedelta(minutes=10*i)
                ev=sequence(r,scenario,volumes)
                x=features(ev)
                distinct.add(tuple(x.values()))
                for w,cols in [(w1,V1),(w2,V2)]:w.writerow([sid]+[x[c] for c in cols]+[label,'simulated'])
                wt.writerow([sid,scenario,(start+timedelta(minutes=4)).isoformat(),10*(1+i//10)])
                for j,(t,fail) in enumerate(ev):
                    doc={'@timestamp':(start+timedelta(seconds=t)).isoformat(),'event_id':f'{sid}-{j}','service':'windows','data_origin':'simulated','host':{'name':'poste-fictif'},'user':{'name':sid,'domain':'simulation'},'winlog':{'logon_type':'2'},'event':{'category':'authentication','code':'4625' if fail else '4624','outcome':'failure' if fail else 'success'}}
                    print(json.dumps(doc),file=logs)
        info=dict(version=1,creation_utc=datetime.now(timezone.utc).isoformat(),graine=SEED,python=sys.version,script_sha256=script,source=SOURCE,manifest_source_sha256=ref,variables={'v1':V1,'v2':V2},classes=dict(labels),scenarios=dict(Counter(batch)),profils_distincts_v2=len(distinct),usage='Apprentissage uniquement. Ne pas fusionner avec les logs live. Seules les variables listées sont des entrées.',hypotheses='Dates fictives. Volumes habituels tirés des minutes sans échec de l’apprentissage. Autres distributions et proportions choisies pour la simulation. Étiquette donnée par scénario. Aucun score réel.',fichiers={p.name:sha(p) for p in folder.iterdir()})
        (folder/'manifest.json').write_text(json.dumps(info,ensure_ascii=False,indent=2))
        folder.rename(out)
    print('Séquences simulées',len(batch),dict(labels))
    print('Profils V2 distincts',len(distinct))
    print('Dossier',out)
    print('Aucun modèle entraîné.')
if __name__=='__main__':main()
