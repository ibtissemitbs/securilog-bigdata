#!/usr/bin/env python3
"""Sessions étiquetées à partir des vrais logs d'authentification SecuriLog. Python standard."""
import argparse
import csv
import hashlib
import io
import json
import math
import os
import platform
import re
import sys
import tempfile
import uuid
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = 1
TYPES = {'2','3','7','8','10','11'}  # Hors services, batch et événements sans type exploitable.
SCENARIOS = {'usage_habituel':'normale', 'erreur_occasionnelle':'normale',
             'tentatives_repetees_controlees':'anomalie_controlee'}
FEATURES = ['tentatives','succes','echecs','taux_echec','tentatives_par_minute',
            'echecs_max_10s','types_distincts','ip_distinctes','part_ip_absente']
LIMIT = 256 * 1024 * 1024

def utc():
    return datetime.now(timezone.utc)

def date(s):
    d = datetime.fromisoformat(str(s).replace('Z','+00:00'))
    if d.tzinfo is None:
        raise ValueError('Date sans fuseau horaire.')
    return d.astimezone(timezone.utc)

def digest(data):
    return hashlib.sha256(data).hexdigest()

def canonical(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',',':')).encode('utf-8')

def write_new(path, obj):
    path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    fd = os.open(path,os.O_WRONLY | os.O_CREAT | os.O_EXCL,0o600)
    with os.fdopen(fd,'wb') as f:
        f.write(json.dumps(obj,ensure_ascii=False,sort_keys=True,indent=2).encode())

def read(path):
    return json.loads(path.read_text(encoding='utf-8'))

def source_path(root):
    p = root/'data/windows-real/windows-auth-live.jsonl'
    if not p.is_file():
        raise ValueError('Fichier absent : '+str(p))
    if p.is_symlink():
        raise ValueError('Le fichier source ne doit pas être un lien symbolique.')
    return p

def prefix_hash(path, size):
    h=hashlib.sha256()
    with path.open('rb') as f:
        remaining=size
        while remaining:
            chunk=f.read(min(remaining,1024*1024))
            if not chunk:raise ValueError('Fichier tronqué ou remplacé.')
            h.update(chunk);remaining-=len(chunk)
    return h.hexdigest()

def records(path):
    size=path.stat().st_size
    if size>LIMIT:raise ValueError('Fichier de plus de 256 Mio : lecture refusée, aucun export partiel.')
    stats={'octets_snapshot':size,'lignes_invalides':0,'queue_incomplete':False}
    rows=[]
    with path.open('rb') as f:
        remaining=size
        while remaining:
            line=f.readline(min(remaining,1024*1024)+1)
            if len(line)>remaining or len(line)>1024*1024:
                raise ValueError('Ligne trop grande ou frontière de lecture inattendue.')
            remaining-=len(line)
            if not line.endswith(b'\n'):
                stats['queue_incomplete']=True;break
            if not line.strip():continue
            try:
                d=json.loads(line.decode('utf-8-sig'))
                if not isinstance(d,dict):raise ValueError()
                rows.append(d)
            except (ValueError,UnicodeError):stats['lignes_invalides']+=1
    return rows,stats

def fields(d):
    try:
        ev=d.get('event') or {};w=d.get('winlog') or {};u=d.get('user') or {};h=d.get('host') or {}
        category=ev.get('category')
        if category!='authentication' and not (isinstance(category,list) and 'authentication' in category):return None
        if d.get('data_origin')!='windows_real' or d.get('service') not in ('windows','windows-auth'):return None
        code=str(ev.get('code',''));typ=str(w.get('logon_type',''))
        if code not in ('4624','4625') or typ not in TYPES:return None
        if not all(isinstance(v,str) and v.strip() for v in [h.get('name'),u.get('name')]):return None
        outcome=ev.get('outcome')
        if outcome not in (None,'success' if code=='4624' else 'failure'):
            raise ValueError('Code et résultat contradictoires.')
        ident=d.get('event_id')
        if not isinstance(ident,str) or not ident:raise ValueError('Identifiant manquant.')
        domain=u.get('domain','')
        if not isinstance(domain,str):raise ValueError('Domaine invalide.')
        ip=(d.get('source') or {}).get('ip')
        if not isinstance(ip,str) or ip.strip() in ('','-'):ip=None
        return {'date':date(d['@timestamp']),'poste':h['name'].strip().casefold(),
                'compte':u['name'].strip().casefold(),'domaine':domain.strip().casefold(),
                'code':code,'type':typ,'ip':ip,'id':ident}
    except (TypeError,AttributeError,KeyError) as e:
        raise ValueError('Structure de log invalide.') from e

def folders(root):
    base=root/'data/ml/securilog_auth_sessions'
    base.mkdir(parents=True,exist_ok=True,mode=0o700)
    return base

def session_folder(base, ident):
    if not re.fullmatch(r'session-[0-9a-f]{32}',ident):raise ValueError('Identifiant de session invalide.')
    p=base/'sessions'/ident
    if p.is_symlink() or not (p/'session.json').is_file():raise ValueError('Session absente.')
    return p

def code_sha():
    return digest(Path(__file__).read_bytes())

def accounts(root):
    rows,stats=records(source_path(root));counts=Counter();types={};invalid=0
    for doc in rows:
        try:f=fields(doc)
        except ValueError:invalid+=1;continue
        if f:
            key=(f['poste'],f['domaine'],f['compte']);counts[key]+=1
            types.setdefault(key,Counter())[f['type']]+=1
    print('Comptes avec authentification hors services (informations affichées uniquement sur ton PC) :')
    for key,n in counts.most_common(40):
        print(json.dumps(dict(zip(['poste','domaine','compte'],key))|{'evenements':n,'types':dict(types[key])},ensure_ascii=False))
    print('Bilan lecture :',json.dumps(stats|{'structures_auth_invalides':invalid},ensure_ascii=False))
    if not counts:print('Aucun compte exploitable. Vérifier le collecteur ; aucune étiquette créée.')

def begin(root,args):
    for field in ('poste','compte','domaine','contexte'):
        val=getattr(args,field)
        if not isinstance(val,str) or not val.strip() or len(val)>2000:raise ValueError('Champ absent ou trop long : '+field)
    if len(args.contexte.strip())<20:raise ValueError('Décris le contexte en au moins 20 caractères.')
    if args.minutes < 1 or args.minutes > 15:raise ValueError('Durée prévue : de 1 à 15 minutes.')
    base=folders(root)
    # Une seule session active : évite les essais qui se recouvrent et partagent leurs événements.
    active=base/'active.json'
    ident='session-'+uuid.uuid4().hex
    reservation={'session':ident,'reserve_utc':utc().isoformat()}
    write_new(active,reservation)
    try:
        path=source_path(root);size=path.stat().st_size
        data={'schema_version':SCHEMA,'session_id':ident,'debut_utc':utc().isoformat(),
              'fin_prevue_minutes':args.minutes,'poste':args.poste.strip().casefold(),
              'compte':args.compte.strip().casefold(),'domaine':args.domaine.strip().casefold(),
              'scenario':args.scenario,'etiquette_prevue':SCENARIOS[args.scenario],
              'contexte':args.contexte.strip(),'origine':'windows_real','service_cible':'authentification',
              'types_acceptes':sorted(TYPES),'source_relative':str(path.relative_to(root)),
              'taille_source_initiale':size,'sha256_prefixe_initial':prefix_hash(path,size),
              'code_sha256':code_sha(),'python_version':platform.python_version()}
        write_new(base/'sessions'/ident/'session.json',data)
    except Exception:
        active.unlink(missing_ok=True);raise
    print('Session ouverte :',ident)
    print('Début UTC :',data['debut_utc'])
    print('Réalise uniquement le scénario documenté avec ce compte. Les collecteurs doivent rester ouverts.')
    print('Ce script ne tente aucune connexion et ne modifie aucun compte Windows.')
    print('Après le scénario, lance : python3 scripts/sessions_ml_securilog.py terminer')

def capture(root,folder):
    session=read(folder/'session.json');end=read(folder/'fin.json')
    path=source_path(root)
    if prefix_hash(path,session['taille_source_initiale'])!=session['sha256_prefixe_initial']:
        raise ValueError('Le fichier source a été remplacé ou modifié. Session non validable.')
    docs,stats=records(path);selected={};skipped=0
    begin,enddate=date(session['debut_utc']),date(end['fin_utc'])
    for doc in docs:
        try:f=fields(doc)
        except ValueError:skipped+=1;continue
        if not f or not begin<=f['date']<enddate:continue
        if any(f[k]!=session[k] for k in ('poste','compte','domaine')):continue
        if f['id'] in selected and canonical(selected[f['id']])!=canonical(doc):
            raise ValueError('Deux événements différents partagent un identifiant : '+f['id'])
        selected[f['id']]=doc
    events=sorted(selected.values(),key=lambda d:(date(d['@timestamp']),d['event_id']))
    name='capture-'+utc().strftime('%Y%m%dT%H%M%S%fZ')+'-'+uuid.uuid4().hex[:8]+'.json'
    result={'schema_version':SCHEMA,'session_id':session['session_id'],'capture_utc':utc().isoformat(),
            'statistiques':stats|{'structures_auth_invalides':skipped},'evenements':events,
            'evenements_sha256':digest(canonical(events)),'nombre':len(events),'code_sha256':code_sha()}
    write_new(folder/name,result)
    counts=Counter(d['event']['code'] for d in events)
    print('Capture :',name,';',len(events),'événements du compte et de la période sélectionnés.')
    print('Codes observés :',dict(counts))
    print('Statistiques :',result['statistiques'])
    print('Aucune étiquette validée. Vérifie que les actions prévues apparaissent dans la capture.')
    return name,result

def finish(root,args):
    base=folders(root);active=base/'active.json'
    if not active.exists():raise ValueError('Aucune session active.')
    ident=read(active)['session'];folder=session_folder(base,ident)
    if (folder/'annulation.json').exists():raise ValueError('Session annulée.')
    if not (folder/'fin.json').exists():write_new(folder/'fin.json',{'fin_utc':utc().isoformat()})
    name,result=capture(root,folder)
    print('Session :',ident)
    print('Si le collecteur est en retard : python3 scripts/sessions_ml_securilog.py actualiser --session '+ident)
    print('Vérifier : python3 scripts/sessions_ml_securilog.py voir --session '+ident)
    # La fermeture de la session libère la capture suivante ; aucun label automatique.
    active.unlink()

def show(root,args):
    folder=session_folder(folders(root),args.session)
    data={'session':read(folder/'session.json')}
    for name in ('fin.json','validation.json','annulation.json'):
        if (folder/name).exists():data[name]=read(folder/name)
    captures=sorted(folder.glob('capture-*.json'),key=lambda p:p.stat().st_mtime_ns)
    if captures:
        c=read(captures[-1]);data['derniere_capture']={k:v for k,v in c.items() if k!='evenements'}
        data['evenements']=[{'date_utc':d['@timestamp'],'id':d['event_id'],
                            'code':d['event']['code'],'type':d['winlog']['logon_type']} for d in c['evenements']]
    print(json.dumps(data,ensure_ascii=False,indent=2))

def validate(root,args):
    folder=session_folder(folders(root),args.session)
    if (folder/'annulation.json').exists():raise ValueError('Session annulée.')
    if (folder/'validation.json').exists():raise ValueError('Session déjà validée : aucune réécriture.')
    if not (folder/'fin.json').exists():raise ValueError('Termine la session avant validation.')
    if not args.confirmer or len(args.preuve.strip())<30:raise ValueError('Confirme les événements et justifie en au moins 30 caractères.')
    # Nouvelle capture avant validation : inclut les événements arrivés tardivement dans le collecteur.
    name,c=capture(root,folder)
    if c['nombre']==0:raise ValueError('Aucun événement correspondant. Aucune étiquette créée.')
    if c['statistiques']['lignes_invalides'] or c['statistiques']['structures_auth_invalides'] or c['statistiques']['queue_incomplete']:
        raise ValueError('Lecture incomplète/invalide : actualise quand le collecteur a fini.')
    s=read(folder/'session.json');end=read(folder/'fin.json')
    duration=(date(end['fin_utc'])-date(s['debut_utc'])).total_seconds()
    if not 30<=duration<=900:raise ValueError('Durée admissible : 30 secondes à 15 minutes. Session à refaire sinon.')
    # Un contrôle de cohérence ne constitue pas une règle d'attribution d'anomalie.
    if s['scenario'] in ('erreur_occasionnelle','tentatives_repetees_controlees') and not any(str(d['event']['code'])=='4625' for d in c['evenements']):
        raise ValueError('Le scénario annoncé contient des échecs mais aucun 4625 n’est observé : ne pas valider.')
    v={'schema_version':SCHEMA,'session_id':args.session,'etiquette':s['etiquette_prevue'],
       'nature_reference':'scenario_documente_confirme_par_operateur','preuve':args.preuve.strip(),
       'validation_utc':utc().isoformat(),'capture':name,'capture_sha256':digest((folder/name).read_bytes()),
       'session_sha256':digest((folder/'session.json').read_bytes()),
       'fin_sha256':digest((folder/'fin.json').read_bytes()),'code_sha256':code_sha(),
       'limite':'Session contrôlée ; ne prouve pas un incident réel ni une collecte exhaustive.'}
    write_new(folder/'validation.json',v)
    print('Étiquette enregistrée pour la session :',v['etiquette'])
    print('Elle décrit le comportement de la session, pas chaque événement pris isolément.')

def cancel(root,args):
    base=folders(root);folder=session_folder(base,args.session)
    if len(args.raison.strip())<12:raise ValueError('Justifie l’annulation en au moins 12 caractères.')
    write_new(folder/'annulation.json',{'raison':args.raison.strip(),'date_utc':utc().isoformat(),'session_id':args.session})
    active=base/'active.json'
    if active.exists() and read(active)['session']==args.session:active.unlink()
    print('Session exclue des prochains exports. Les traces précédentes restent conservées.')

def features(session,end,events):
    fs=[fields(d) for d in events]
    failures=sorted(f['date'].timestamp() for f in fs if f['code']=='4625')
    left=maximum=0
    for right,t in enumerate(failures):
        while t-failures[left]>=10:left+=1
        maximum=max(maximum,right-left+1)
    n=len(fs);fail=len(failures);duration=(date(end['fin_utc'])-date(session['debut_utc'])).total_seconds()
    if not n or not 30<=duration<=900:raise ValueError('Session vide ou durée incompatible.')
    return dict(zip(FEATURES,[n,n-fail,fail,fail/n,n*60/duration,maximum,
                  len({f['type'] for f in fs}),len({f['ip'] for f in fs if f['ip']}),
                  sum(f['ip'] is None for f in fs)/n]))

def export(root,args):
    base=folders(root);rows=[];refs=[];ids_seen=set();ranges={}
    for folder in sorted((base/'sessions').glob('session-*')):
        if not (folder/'validation.json').exists() or (folder/'annulation.json').exists():continue
        v=read(folder/'validation.json');s=read(folder/'session.json');end=read(folder/'fin.json')
        if not re.fullmatch(r'capture-[0-9TZ]+-[0-9a-f]{8}\.json',v.get('capture','')):raise ValueError('Chemin de capture invalide.')
        cp=folder/v['capture']
        if any(digest(p.read_bytes())!=expected for p,expected in [(cp,v['capture_sha256']),
             (folder/'session.json',v['session_sha256']),(folder/'fin.json',v['fin_sha256'])]):
            raise ValueError('Empreinte changée : '+folder.name)
        c=read(cp)
        if digest(canonical(c['evenements']))!=c['evenements_sha256']:raise ValueError('Événements altérés.')
        if v['etiquette']!=SCENARIOS[s['scenario']] or s['session_id']!=folder.name:raise ValueError('Étiquette incohérente.')
        key=(s['poste'],s['domaine'],s['compte']);start,stop=date(s['debut_utc']),date(end['fin_utc'])
        for a,b in ranges.get(key,[]):
            if start<b and a<stop:raise ValueError('Sessions qui se recouvrent : séparation des essais invalide.')
        ranges.setdefault(key,[]).append((start,stop))
        for d in c['evenements']:
            f=fields(d)
            if not f or any(f[k]!=s[k] for k in ('poste','compte','domaine')) or not start<=f['date']<stop:
                raise ValueError('Événement hors du périmètre de sa session.')
            if f['id'] in ids_seen:raise ValueError('Événement partagé par plusieurs sessions : export refusé.')
            ids_seen.add(f['id'])
        x=features(s,end,c['evenements'])
        row={'session_id':folder.name,'debut_utc':s['debut_utc'],'fin_utc':end['fin_utc'],
             'etiquette':v['etiquette'],**x}
        if not all(math.isfinite(float(row[k])) for k in FEATURES):raise ValueError('Variable non finie.')
        rows.append(row);refs.append({'session_id':folder.name,'validation_sha256':digest((folder/'validation.json').read_bytes()),
             'capture_sha256':v['capture_sha256'],'evenements_sha256':c['evenements_sha256'],
             'scenario':s['scenario'],'poste':s['poste'],'domaine':s['domaine'],'compte':s['compte']})
    if not rows:raise ValueError('Aucune session validée à exporter.')
    ident='dataset-'+utc().strftime('%Y%m%dT%H%M%S%fZ')+'-'+uuid.uuid4().hex[:8];out=base/'datasets'/ident
    out.mkdir(parents=True,mode=0o700)
    buf=io.StringIO(newline='');w=csv.DictWriter(buf,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    payload=buf.getvalue().encode('utf-8');fd=os.open(out/'sessions.csv',os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'wb') as f:f.write(payload)
    manifest={'schema_version':SCHEMA,'dataset_id':ident,'creation_utc':utc().isoformat(),
       'origine':'windows_real','unite':'session_authentification_compte','classes':dict(Counter(r['etiquette'] for r in rows)),
       'nombre_sessions':len(rows),'variables_entree':FEATURES,'colonne_cible':'etiquette',
       'colonnes_exclues_entree':['session_id','debut_utc','fin_utc','etiquette'],
       'csv_sha256':digest(payload),'code_sha256':code_sha(),'references':refs,
       'modele_entraine':False,'limites':['Étiquettes de sessions documentées ; aucun incident réel déduit.',
        'Les sessions sont les unités de séparation ; ne pas répartir aléatoirement leurs logs.',
        'Un export ne garantit pas un volume ni une diversité suffisants pour entraîner et évaluer.',
        'Aucune performance calculée, aucun modèle déployé.']}
    write_new(out/'manifest.json',manifest)
    print('Dataset créé :',out)
    print('Classes :',manifest['classes'])
    print('Aucun entraînement lancé. Conserver des sessions indépendantes pour validation et test.')

def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest='action',required=True)
    sub.add_parser('comptes')
    b=sub.add_parser('demarrer');b.add_argument('--poste',required=True);b.add_argument('--compte',required=True)
    b.add_argument('--domaine',required=True);b.add_argument('--scenario',choices=SCENARIOS,required=True)
    b.add_argument('--contexte',required=True);b.add_argument('--minutes',type=int,default=2)
    sub.add_parser('terminer')
    for name in ('voir','actualiser','valider','annuler'):
        q=sub.add_parser(name);q.add_argument('--session',required=True)
        if name=='valider':q.add_argument('--preuve',required=True);q.add_argument('--confirmer',action='store_true')
        if name=='annuler':q.add_argument('--raison',required=True)
    sub.add_parser('exporter');args=p.parse_args();root=Path.cwd()
    try:
        if not (root/'compose.kafka.yaml').is_file():raise ValueError('Lance la commande depuis ~/securilog-bigdata.')
        if args.action=='comptes':accounts(root)
        elif args.action=='demarrer':begin(root,args)
        elif args.action=='terminer':finish(root,args)
        elif args.action=='voir':show(root,args)
        elif args.action=='actualiser':
            folder=session_folder(folders(root),args.session)
            if (folder/'validation.json').exists() or (folder/'annulation.json').exists():raise ValueError('Session déjà close ; capture non modifiée.')
            if not (folder/'fin.json').exists():raise ValueError('Termine la session avant actualisation.')
            capture(root,folder)
        elif args.action=='valider':validate(root,args)
        elif args.action=='annuler':cancel(root,args)
        elif args.action=='exporter':export(root,args)
    except (ValueError,OSError,KeyError,TypeError) as e:
        p.exit(1,'Erreur : '+str(e)+'\n')

if __name__=='__main__':main()
