"""SecuriLog. Comparaison hors ligne des arbres à 100 % sur les trois sessions contrôlées et la validation historique."""
import csv,json,hashlib,os,sys,uuid,io
from datetime import datetime,timezone,timedelta
from pathlib import Path
from collections import Counter
import joblib,sklearn
from sklearn.metrics import confusion_matrix
os.umask(0o077)
base=Path('data/ml/securilog_auth_sessions')
run=base/'experiences_simulation/20261211T220814Z-09b3fa8b'
hist=base/'historique_v1/20261211T215102Z-c1f0489d'
campaign='campagne-6af72a7517034af99b41a4b18e7c710e'
ids=['session-'+x for x in ['9381043a4e3f4d97abaa6cd3f361ab46','bea5954c7b95400689827d941fb22847','d45b7c52c6324c909ba782d1c7b40025']]
def check(ok,msg):
    if not ok:sys.exit(msg)
def sha(b):return hashlib.sha256(b).hexdigest()
def data(p,h=None):
    check(p.is_file(),'Fichier introuvable '+str(p))
    b=p.read_bytes()
    check(h is None or sha(b)==h,'Empreinte différente '+str(p))
    return b
def read(p,h=None):return json.loads(data(p,h))
def write(p,rows):
    with p.open('x',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
def main():
    helper=Path('scripts/sessions_ml_securilog.py')
    data(helper,'d429ac37f926f4c278fd46eb3829143389fac37424b153ca1cfc4254f97a3e6d')
    sys.path.insert(0,str(helper.parent.resolve()))
    import sessions_ml_securilog as m
    meta=read(run/'manifest.json')
    check(meta['sklearn']==sklearn.__version__,'Utiliser le même environnement Python que pour l’entraînement.')
    models={}
    for version in ('v1','v2'):
        name=version+'-100.joblib'
        models[version]=joblib.load(io.BytesIO(data(run/name,meta['fichiers'][name])))
    h=read(hist/'manifest.json')
    rows=list(csv.DictReader(io.StringIO(data(hist/'validation.csv',h['fichiers']['validation.csv']).decode())))
    traces=read(hist/'traces.json',h['fichiers']['traces.json'])
    check(len(rows)==7,'Export de validation inattendu.')
    src=Path('data/windows-real/windows-auth-live.jsonl')
    docs,stats=m.records(src)
    check(not stats['lignes_invalides'],'Source invalide.')
    limit=stats['octets_snapshot']
    check(m.prefix_hash(src,h['lecture']['octets_snapshot'])==h['source_sha256'],'Historique modifié.')
    raw={}
    fields={}
    for doc in docs:
        f=m.fields(doc)
        if not f:continue
        i=f['id']
        check(i not in raw or raw[i]==doc,'Doublon contradictoire.')
        raw[i]=doc
        fields[i]=f
    def key(i):return tuple(fields[i][k] for k in ('poste','domaine','compte'))
    def select(pool,k,a,b):
        return sorted([i for i in pool if key(i)==k and a<=fields[i]['date']<b],key=lambda i:(fields[i]['date'],i))
    refs={}
    def score(tag,a,b,items,pool,label=''):
        check(items and all(i in raw for i in items),'Événement source absent.')
        k=key(items[0])
        check(set(select(pool,k,a,b))==set(items),'Capture incomplète ou identité incohérente.')
        past=select(pool,k,b-timedelta(minutes=5),b)
        check(set(items)<=set(past),'Durée incompatible.')
        x=m.features({'debut_utc':a.isoformat()},{'fin_utc':b.isoformat()},[raw[i] for i in items])
        x['echecs_5min']=sum(fields[i]['code']=='4625' for i in past)
        x['succes_5min']=len(past)-x['echecs_5min']
        x['minutes_actives_5min']=len({int((b-fields[i]['date']-timedelta(microseconds=1)).total_seconds()//60) for i in past})
        r=dict(id=tag,debut_utc=a.isoformat(),reference=label,**{c:x[c] for c in meta['variables']['v2']})
        for v,model in models.items():
            r[v]=int(model.predict([[x[c] for c in meta['variables'][v]]])[0])
        return r
    controls=[]
    for sid in ids:
        folder=base/'sessions'/sid
        check(not (folder/'annulation.json').exists(),'Session annulée.')
        v=read(folder/'validation.json')
        check(v['campagne_id']==campaign and v['session_id']==sid and v['nature_reference']=='scenario_controle_verifie_par_execution','Référence inattendue.')
        refs[sid]=sha(data(folder/'validation.json'))
        s=read(folder/'session.json',v['session_sha256'])
        end=read(folder/'fin.json',v['fin_sha256'])
        cap=read(folder/v['capture'],v['capture_sha256'])
        data(folder/'preuves_execution.json',v['preuves_execution_sha256'])
        check(v['etiquette']==m.SCENARIOS[s['scenario']] and all(raw.get(e['event_id'])==e for e in cap['evenements']),'Preuves incohérentes.')
        controls.append(score(sid,m.date(s['debut_utc']),m.date(end['fin_utc']),[e['event_id'] for e in cap['evenements']],fields,int(v['etiquette']=='anomalie_controlee')))
    pool=set()
    for r in rows:
        t=traces[r['fenetre']]
        check(t['partition']=='validation' and not pool.intersection(t['ids']),'Partition incohérente.')
        check(sha(m.canonical([raw[i] for i in t['ids']]))==t['sha256'],'Trace historique modifiée.')
        pool.update(t['ids'])
    natural=[]
    for r in rows:
        a=m.date(r['debut_utc'])
        natural.append(score(r['fenetre'],a,a+timedelta(minutes=1),traces[r['fenetre']]['ids'],pool))
    out=base/'evaluation_windows'/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:8])
    out.mkdir(parents=True)
    write(out/'controles.csv',controls)
    write(out/'validation_predictions.csv',natural)
    write(out/'revue_aveugle.csv',[dict(fenetre=r['id'],debut_utc=r['debut_utc'],etiquette='',justification='') for r in natural])
    results={}
    print('Windows contrôlé | 0 normale, 1 anomalie contrôlée')
    for i,r in enumerate(controls,1):print('Session',i,'référence',r['reference'],'V1',r['v1'],'V2',r['v2'],'échecs sur 5 min',r['echecs_5min'])
    for version in models:
        tn,fp,fn,tp=map(int,confusion_matrix([r['reference'] for r in controls],[r[version] for r in controls],labels=[0,1]).ravel())
        result=dict(matrice=[[tn,fp],[fn,tp]],precision=tp/(tp+fp) if tp+fp else None,rappel=tp/(tp+fn) if tp+fn else None,f1=2*tp/(2*tp+fp+fn) if 2*tp+fp+fn else None)
        results[version]=result
        print(version.upper(),tn+tp,'sur 3 correctes | fausses alertes',fp,'| anomalies manquées',fn)
    print('Validation historique',len(natural),'prédictions par modèle. Scores indisponibles sans références indépendantes.')
    print('Test final non évalué. Rapport',out)
    info=dict(modeles=run.name,palier=100,sha_modeles=sha(data(run/'manifest.json')),historique=hist.name,sha_historique=sha(data(hist/'manifest.json')),source_sha256=m.prefix_hash(src,limit),octets=limit,script=sha(data(Path(__file__))),references=refs,controle=results,limites='Trois sessions liées, contexte glissant commun. Frontières de sessions contrôlées approximativement une minute. Historique limité aux événements de validation retenus. Aucune mesure sur activité naturelle.',sorties={p.name:sha(data(p)) for p in out.iterdir()})
    (out/'manifest.json').write_text(json.dumps(info,indent=2,ensure_ascii=False))
if __name__=='__main__':main()
