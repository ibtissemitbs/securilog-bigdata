"""SecuriLog — préparation historique v1. Depuis la racine du projet, Python 3.12."""
import csv, json, hashlib, sys, re, os, uuid
from pathlib import Path
from datetime import datetime, timezone, timedelta
from collections import Counter, defaultdict
ROOT=Path.cwd()
BASE=ROOT/'data/ml/securilog_auth_sessions'
OUT=BASE/'historique_v1'
def sha(b):
    return hashlib.sha256(b).hexdigest()
def read(p):
    return json.loads(p.read_text(encoding='utf8'))
def save(p,x):
    with p.open('x',encoding='utf8') as f:
        json.dump(x,f,ensure_ascii=False,indent=2)
def table(path,cols,rows):
    with path.open('x',encoding='utf8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
def main():
    os.umask(0o077)
    helper=ROOT/'scripts/sessions_ml_securilog.py'
    if not helper.exists() or sha(helper.read_bytes())!='d429ac37f926f4c278fd46eb3829143389fac37424b153ca1cfc4254f97a3e6d':
        sys.exit('Vérifie le dossier du projet et la version de sessions_ml_securilog.py.')
    sys.path.insert(0,str(helper.parent))
    import sessions_ml_securilog as m
    if any((BASE/k).exists() for k in ['active.json','automatique.active.json']):
        sys.exit('Une session est encore ouverte. Attends sa clôture.')
    now=datetime.now(timezone.utc)
    src=m.source_path(ROOT)
    docs,stats=m.records(src)
    size=stats['octets_snapshot']
    with src.open('rb') as f:
        raw=f.read(size)
    if len(raw)!=size or stats['lignes_invalides']:
        sys.exit('Source modifiée ou lignes invalides. Aucun export.')
    excluded=defaultdict(list)
    refs={}
    for p in sorted((BASE/'sessions').glob('session-*/session.json')):
        d=read(p)
        end=p.with_name('fin.json')
        cancel=p.with_name('annulation.json')
        q=end if end.exists() else cancel
        if not q.exists():sys.exit('Session sans fin à vérifier '+p.parent.name)
        z=read(q)
        stop=z.get('fin_utc') or z.get('date_utc') or z.get('annulation_utc')
        if not stop:sys.exit('Date de clôture absente '+p.parent.name)
        excluded[tuple(d[k].casefold() for k in ('poste','domaine','compte'))].append((m.date(d['debut_utc']),m.date(stop)))
        refs[p.parent.name]=[sha(p.read_bytes()),sha(q.read_bytes())]
    counts=Counter()
    seen={}
    groups=defaultdict(list)
    minute=timedelta(minutes=1)
    for doc in docs:
        f=m.fields(doc)
        if not f:
            counts['hors_perimetre']+=1
            continue
        ident=f['id']
        digest=sha(m.canonical(doc))
        if ident in seen:
            if seen[ident]!=digest:sys.exit('Identifiant dupliqué avec contenu différent.')
            counts['doublons']+=1
            continue
        seen[ident]=digest
        key=tuple(f[k] for k in ('poste','domaine','compte'))
        user=key[-1]
        if user=='securilog-test' or re.fullmatch(r'(dwm|umfd)-[0-9]+',user) or user.endswith('$') or user in ('système','system','anonymous logon','-'):
            counts['comptes_test_ou_techniques']+=1
            continue
        t=f['date'].replace(second=0,microsecond=0)
        if t+minute>now-timedelta(minutes=2):
            counts['recents_ou_futurs']+=1
            continue
        if any(t<b and a<t+minute for a,b in excluded[key]):
            counts['chevauchement_essai']+=1
            continue
        groups[t,key].append(doc)
    if not groups:sys.exit('Aucune fenêtre admissible. '+str(dict(counts)))
    days=sorted({t.date().isoformat() for t,key in groups})
    OUT.mkdir(parents=True,exist_ok=True)
    protocol=OUT/'protocole.json'
    if not protocol.exists():
        n=len(days)
        k=max(1,round(n*.15))
        save(protocol,dict(version=1,jours_initiaux=days,
             validation=days[-2*k:-k] if n>=3 else [],test=days[-k:] if n>=3 else [],
             note='Découpage par jours UTC figé. Jours supplémentaires mis à part.'))
    plan=read(protocol)
    dest=OUT/(now.strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:8])
    dest.mkdir()
    rows=defaultdict(list)
    review=[]
    traces={}
    labels=Counter()
    for (t,key),events in sorted(groups.items()):
        events.sort(key=lambda d:(m.date(d['@timestamp']),d['event_id']))
        day=t.date().isoformat()
        part='apprentissage'
        if len(plan['jours_initiaux'])<3 or day not in plan['jours_initiaux']:part='reserve'
        elif day in plan['test']:part='test'
        elif day in plan['validation']:part='validation'
        start=t.isoformat()
        sid=sha(m.canonical([key,start]))
        x=m.features({'debut_utc':start},{'fin_utc':(t+minute).isoformat()},events)
        row=dict(fenetre=sid,debut_utc=start,**x)
        if part=='apprentissage':
            hint='normale_probable' if x['echecs']==0 else 'atypique_possible' if x['echecs_max_10s']>=3 else 'indeterminee'
            row['suggestion']=hint
            labels[hint]+=1
        else:
            review.append(dict(fenetre=sid,etiquette='',justification=''))
        rows[part].append(row)
        traces[sid]=dict(partition=part,ids=[d['event_id'] for d in events],sha256=sha(m.canonical(events)))
    for part in ('apprentissage','validation','test','reserve'):
        table(dest/(part+'.csv'),['fenetre','debut_utc',*m.FEATURES]+(['suggestion'] if part=='apprentissage' else []),rows[part])
    table(dest/'revue_a_copier.csv',['fenetre','etiquette','justification'],review)
    save(dest/'traces.json',traces)
    report=dict(version=1,source=str(src.relative_to(ROOT)),source_sha256=sha(raw),lecture=stats,
        code_sha256=sha(Path(__file__).read_bytes()),sessions_exclues=refs,protocole=plan,
        jours=len(days),evenements_lus=len(docs),exclusions=dict(counts),
        fenetres={p:len(r) for p,r in rows.items()},suggestions=dict(labels),
        regle='0 échec = normale probable, au moins 3 en 10 s = atypique possible, sinon indéterminée. Aucune vérité terrain déduite.',
        limites='Minutes UTC non vides. Collecte complète non garantie. Aucun apprentissage. Conserver un seul export par expérience.',
        fichiers={p.name:sha(p.read_bytes()) for p in dest.iterdir()})
    save(dest/'manifest.json',report)
    for k in ['jours','evenements_lus','exclusions','fenetres','suggestions']:
        print(k,report[k])
    print('Dernière ligne incomplète ignorée',stats['queue_incomplete'])
    print('Dossier',dest)
    print('Aucun modèle entraîné. Aucune étiquette confirmée automatiquement.')
if __name__=='__main__':main()
