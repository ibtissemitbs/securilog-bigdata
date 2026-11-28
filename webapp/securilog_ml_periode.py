"""Inference a la demande sur des fenetres completes ; aucun entrainement ni ecriture ES."""
import hashlib
import json
import math
import os
import threading
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.request import Request, urlopen

from flask import Blueprint, current_app, jsonify, request

ml_periode = Blueprint('ml_periode', __name__)
FEATURES=['systeme_evenements','application_evenements','erreurs_systeme_application']
MAX_DOCUMENTS=40000
VERROU=threading.BoundedSemaphore(1)
_CACHE={}

class AnalyseError(Exception):
    def __init__(self,message,status=503):self.message=message;self.status=status

def date_utc(value):
    try:
        d=datetime.fromisoformat(str(value).replace('Z','+00:00'))
        if d.tzinfo is None:raise ValueError()
        return d.astimezone(timezone.utc)
    except (TypeError,ValueError):raise AnalyseError('Saisis des dates valides avec un fuseau UTC.',400)

def planifier(debut,fin,instant=None):
    now=instant or datetime.now(timezone.utc)
    start,end=date_utc(debut),date_utc(fin)
    if end<=start:raise AnalyseError('La fin doit etre apres le debut.',400)
    if end-start>timedelta(days=7):raise AnalyseError('Choisis une periode de 7 jours maximum.',400)
    if end>now:raise AnalyseError('La fin ne peut pas etre dans le futur.',400)
    floor=lambda d:d.replace(minute=d.minute//5*5,second=0,microsecond=0)
    begin=floor(start)
    if begin<start:begin+=timedelta(minutes=5)
    stop=min(floor(end),floor(now))
    if stop<=begin:raise AnalyseError('La selection doit contenir une fenetre complete de 5 minutes.',400)
    return begin,stop

def reference():
    path=Path(current_app.root_path)/'ml_reference.json'
    try:
        data=json.loads(path.read_text(encoding='utf-8'))
        if (data['schema_version']!=1 or data['modele']!='IsolationForest' or not data['poste']
            or not data['variables'] or not set(data['variables']).issubset(FEATURES)
            or not math.isfinite(float(data['seuil']))):raise ValueError()
        return data
    except (OSError,KeyError,TypeError,ValueError):raise AnalyseError('Reference du modele indisponible. Republie le modele puis reconstruis webapp.')

def charger_modele(ref):
    path=Path(current_app.root_path)/'ml_modele.joblib'
    try:
        digest=hashlib.sha256(path.read_bytes()).hexdigest()
        if digest!=ref['modele_sha256']:raise ValueError('Empreinte differente')
        if _CACHE.get('sha')==digest:return _CACHE['bundle']
        import sklearn
        import joblib
        if sklearn.__version__!=ref['sklearn_version']:raise ValueError('Version scikit-learn differente')
        # Cet artefact provient de l entrainement local choisi explicitement a l installation.
        bundle=joblib.load(path)
        if (bundle['variables']!=ref['variables'] or bundle['poste']!=ref['poste']
            or bundle['csv_sha256']!=ref['csv_source_sha256'] or float(bundle['seuil'])!=float(ref['seuil'])):
            raise ValueError('Modele incoherent')
        _CACHE.update(sha=digest,bundle=bundle)
        return bundle
    except (OSError,ImportError,ValueError,KeyError,TypeError):
        raise AnalyseError('Modele indisponible ou incompatible. Verifie la construction de webapp avec scikit-learn et le modele local.')

def exact(champ,valeur):
    return {'bool':{'should':[
        {'term':{champ+'.keyword':{'value':valeur,'case_insensitive':True}}},
        {'bool':{'filter':[{'term':{champ:{'value':valeur,'case_insensitive':True}}}],
                 'must_not':[{'exists':{'field':champ+'.keyword'}}]}}
    ],'minimum_should_match':1}}

def lire_documents(begin,end,poste):
    base=os.getenv('SECURILOG_ES_URL','http://elasticsearch:9200').rstrip('/')
    deadline=time.monotonic()+18
    pit=None; lus=0; total=None; cursor=None
    def appel(route,data=None,method='POST',cleanup=False):
        remaining=deadline-time.monotonic()
        if remaining<=0 and not cleanup:raise AnalyseError('Analyse trop longue. Selectionne une periode plus courte.',422)
        body=json.dumps(data).encode() if data is not None else None
        req=Request(base+route,data=body,method=method,headers={'Content-Type':'application/json'})
        with urlopen(req,timeout=2 if cleanup else max(.1,min(4,remaining))) as response:
            result=json.load(response)
        return result
    try:
        r=appel('/securilog-test-*/_pit?keep_alive=1m&allow_partial_search_results=false')
        pit=r.get('id')
        if not pit or r.get('_shards',{}).get('failed',0):raise AnalyseError('Instantane Elasticsearch incomplet.')
        query={'bool':{'filter':[
            exact('data_origin','windows_real'),exact('host.name',poste),
            {'bool':{'should':[exact('service','windows-system'),exact('service','windows-application')],'minimum_should_match':1}},
            {'range':{'@timestamp':{'gte':begin.isoformat(),'lt':end.isoformat()}}}
        ]}}
        while True:
            body={'size':1000,'pit':{'id':pit,'keep_alive':'1m'},'sort':[{'_shard_doc':'asc'}],
                  'track_total_hits':total is None,'query':query,
                  '_source':['@timestamp','data_origin','service','host.name','event_id','winlog.channel','winlog.record_id','log.level']}
            if cursor is not None:body['search_after']=cursor
            r=appel('/_search?allow_partial_search_results=false',body)
            pit=r.get('pit_id',pit)
            if r.get('timed_out') or r.get('_shards',{}).get('failed',0):raise AnalyseError('Reponse Elasticsearch incomplete. Aucun resultat ML publie.')
            hits=r['hits']['hits']
            if total is None:
                t=r['hits']['total']
                if t.get('relation')!='eq':raise AnalyseError('Nombre exact de documents indisponible.')
                total=int(t['value'])
                if total>MAX_DOCUMENTS:raise AnalyseError('Plus de 40 000 documents. Choisis une periode plus courte.',422)
            if not hits:break
            for hit in hits:
                lus+=1
                if lus>MAX_DOCUMENTS:raise AnalyseError('Limite de documents atteinte. Reduis la periode.',422)
                yield hit['_source']
            nouveau=hits[-1]['sort']
            if nouveau==cursor:raise AnalyseError('Pagination Elasticsearch interrompue.')
            cursor=nouveau
        if lus!=total:raise AnalyseError('Lecture Elasticsearch incomplete. Aucun score publie.')
    except AnalyseError:raise
    except Exception as e:
        raise AnalyseError('Impossible de lire les logs dans Elasticsearch. Verifie les services puis reessaie.') from e
    finally:
        if pit:
            try:appel('/_pit',{'id':pit},'DELETE',cleanup=True)
            except Exception:pass  # Le PIT expire aussi automatiquement apres une minute.

def construire_fenetres(documents,begin,end,poste):
    stats=Counter();groups={};seen=set()
    for doc in documents:
        stats['documents_lus']+=1
        try:
            service=doc['service']
            if doc.get('data_origin')!='windows_real' or service not in ('windows-system','windows-application'):
                stats['hors_perimetre']+=1;continue
            host=str(doc['host']['name']).strip()
            if host.casefold()!=poste.casefold():stats['autres_postes']+=1;continue
            t=date_utc(doc['@timestamp'])
            if not begin<=t<end:stats['hors_periode']+=1;continue
            identity=str(doc.get('event_id') or '').strip()
            if not identity:
                w=doc.get('winlog') or {};record=int(w.get('record_id',0))
                if record<=0:raise ValueError()
                identity=str(w.get('channel') or service)+':'+str(record)+':'+str(doc['@timestamp'])
            level=(doc.get('log') or {}).get('level')
            if level is None:raise ValueError()
        except (KeyError,ValueError,TypeError,AttributeError,AnalyseError):
            stats['documents_inexploitables']+=1;continue
        key=(host.casefold(),service,identity)
        if key in seen:stats['doublons_exclus']+=1;continue
        seen.add(key);stats['evenements_distincts']+=1
        start=t.replace(minute=t.minute//5*5,second=0,microsecond=0)
        g=groups.setdefault(start,dict.fromkeys(FEATURES,0))
        g[FEATURES[0] if service=='windows-system' else FEATURES[1]]+=1
        if level in ('error','critical'):g[FEATURES[2]]+=1
    rows=[]
    for start,g in sorted(groups.items()):
        if not g[FEATURES[0]] or not g[FEATURES[1]]:
            stats['fenetres_source_sans_evenement']+=1;continue
        rows.append({'debut_utc':start.isoformat(),'fin_utc':(start+timedelta(minutes=5)).isoformat(),**g})
    stats['fenetres_possibles']=int((end-begin).total_seconds()//300)
    stats['fenetres_sans_evenement']=stats['fenetres_possibles']-len(groups)
    stats['fenetres_analysees']=len(rows)
    return rows,dict(stats)

def analyser_selection(debut,fin,ref,instant=None):
    begin,end=planifier(debut,fin,instant)
    bundle=charger_modele(ref)
    documents=lire_documents(begin,end,ref['poste'])
    try:rows,stats=construire_fenetres(documents,begin,end,ref['poste'])
    finally:
        if hasattr(documents,'close'):documents.close()
    if rows:
        import numpy as np
        scores=-bundle['model'].score_samples(np.array([[r[k] for k in bundle['variables']] for r in rows],dtype=float))
        for r,s in zip(rows,scores):
            if not math.isfinite(float(s)):raise AnalyseError('Score non fini : analyse interrompue.')
            r.update(score=float(s),a_examiner=bool(s>bundle['seuil']))
    return {'nature':'selection_periode','poste':ref['poste'],'debut_utc':begin.isoformat(),'fin_utc':end.isoformat(),
            'date_analyse_utc':datetime.now(timezone.utc).isoformat(),'seuil':float(bundle['seuil']),
            'modele_sha256':ref['modele_sha256'],'date_entrainement_utc':ref['date_entrainement_utc'],
            'calibration_fin_utc':ref['calibration_fin_utc'],
            'inclut_periode_reference':begin<date_utc(ref['calibration_fin_utc']),
            'nombre_fenetres':len(rows),'nombre_signaux':sum(r['a_examiner'] for r in rows),
            'statistiques':stats,'periodes':rows,
            'note':'Seules les fenetres completes avec evenements Systeme et Application sont evaluees. Une collecte incomplete reste possible ; les absences ne sont pas classees normales.'}

def reponse(data,status=200):
    r=jsonify(data);r.status_code=status;r.headers['Cache-Control']='no-store';return r

@ml_periode.get('/api/ml/modele')
def api_modele():
    try:
        ref=reference()
        return reponse({k:v for k,v in ref.items() if k!='modele_sha256'})
    except AnalyseError as e:return reponse({'erreur':e.message},e.status)

@ml_periode.get('/api/ml/periode')
def api_periode():
    if not VERROU.acquire(blocking=False):return reponse({'erreur':'Une analyse est deja en cours. Reessaie dans quelques instants.'},429)
    try:
        data=analyser_selection(request.args.get('debut'),request.args.get('fin'),reference())
        return reponse(data)
    except AnalyseError as e:return reponse({'erreur':e.message},e.status)
    except Exception:
        current_app.logger.exception('Echec analyse ML par periode')
        return reponse({'erreur':'Analyse ML indisponible. Aucun resultat partiel affiche.'},503)
    finally:VERROU.release()
