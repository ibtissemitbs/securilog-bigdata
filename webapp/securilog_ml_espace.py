"""Espace ML : analyse existante, annotations humaines et export supervise."""
import csv
import hashlib
import io
import json
from datetime import datetime, timezone
from pathlib import Path
from flask import Blueprint, current_app, jsonify, request, Response, render_template_string, send_file
from pymongo import MongoClient, UpdateOne
from pymongo.errors import PyMongoError
import os
import securilog_ml_periode as moteur

espace_ml = Blueprint('espace_ml', __name__)
FEATURES = moteur.FEATURES
_mongo = None

def collection():
    global _mongo
    if _mongo is None:
        _mongo = MongoClient(os.getenv('SECURILOG_MONGO_URI', 'mongodb://mongodb:27017'), serverSelectionTimeoutMS=2000, socketTimeoutMS=5000, connect=False)
    return _mongo['securilog']['ml_annotations']

def signature(poste, row):
    return hashlib.sha256(json.dumps([poste.casefold(),row['debut_utc'],row['fin_utc']]+[row[k] for k in FEATURES], separators=(',',':')).encode()).hexdigest()

def cle(poste, row):
    return hashlib.sha256(json.dumps([poste.casefold(),row['debut_utc'],row['fin_utc']]).encode()).hexdigest()

def valide(d):
    return (d.get('etiquette') in ('normale','anomalie','inconnue') and
            d.get('signature_annotee') == d.get('signature'))

@espace_ml.after_request
def sans_cache(r):
    r.headers['Cache-Control']='no-store'
    return r

@espace_ml.get('/ml')
def page():
    html=(Path(current_app.root_path)/'ml_espace.html').read_text(encoding='utf-8')
    return render_template_string(html)

@espace_ml.get('/ml/comparaison')
def comparaison():
    path=Path(current_app.root_path)/'ml_comparaison.html'
    if not path.is_file():return 'Rapport de comparaison non publie dans cette installation.',404
    return send_file(path,mimetype='text/html')

@espace_ml.get('/api/ml/espace/analyser')
def analyser():
    if not moteur.VERROU.acquire(blocking=False):return jsonify(erreur='Une analyse est deja en cours.'),429
    try:
        data=moteur.analyser_selection(request.args.get('debut'),request.args.get('fin'),moteur.reference())
        # Les resultats d anomalie restent disponibles meme si MongoDB est indisponible.
        disponible=True
        for row in data['periodes']:
            row['annotation_id']=cle(data['poste'],row)
            row['signature']=signature(data['poste'],row)
            row['etiquette']='';row['justification']=''
        try:
            col=collection()
            operations=[]
            for row in data['periodes']:
                operations.append(UpdateOne({'_id':row['annotation_id']},{'$set':{
                    'poste':data['poste'],'debut_utc':row['debut_utc'],'fin_utc':row['fin_utc'],
                    'variables':{k:row[k] for k in FEATURES},'signature':row['signature'],
                    'origine':'windows_real','analyse_utc':data['date_analyse_utc']}},upsert=True))
            if operations:
                col.bulk_write(operations,ordered=True)
                saved={d['_id']:d for d in col.find({'_id':{'$in':[r['annotation_id'] for r in data['periodes']]}})}
                for row in data['periodes']:
                    d=saved.get(row['annotation_id'])
                    if d and valide(d) and d.get('signature')==row['signature']:
                        row['etiquette']=d['etiquette'];row['justification']=d.get('justification','')
        except PyMongoError:disponible=False
        data['annotations_disponibles']=disponible
        return jsonify(data)
    except moteur.AnalyseError as e:return jsonify(erreur=e.message),e.status
    except Exception:
        current_app.logger.exception('Echec espace ML')
        return jsonify(erreur='Analyse indisponible. Aucun resultat partiel publie.'),503
    finally:moteur.VERROU.release()

@espace_ml.post('/api/ml/espace/annoter')
def annoter():
    # Endpoint local, JSON et origine identique ; pas d activation CORS.
    if request.headers.get('Origin') != request.host_url.rstrip('/') or request.headers.get('X-SecuriLog-ML')!='annotation':
        return jsonify(erreur='Origine de la requete refusee.'),403
    d=request.get_json(silent=True) or {}
    if not isinstance(d,dict):return jsonify(erreur='Objet JSON attendu.'),400
    label=d.get('etiquette');just=d.get('justification');ident=d.get('id');sig=d.get('signature')
    if (label not in ('normale','anomalie','inconnue') or not isinstance(just,str)
        or not 12<=len(just.strip())<=2000 or not isinstance(ident,str) or not isinstance(sig,str)):
        return jsonify(erreur='Choisis une etiquette et justifie-la en 12 a 2000 caracteres.'),400
    try:
        # Valeurs apprises depuis ES uniquement, jamais depuis le navigateur.
        result=collection().update_one({'_id':ident,'signature':sig},{'$set':{
            'etiquette':label,'justification':just.strip(),'signature_annotee':sig,
            'annotation_utc':datetime.now(timezone.utc).isoformat()}})
        if not result.matched_count:return jsonify(erreur='Fenetre absente ou modifiee : relance l analyse.'),409
        return jsonify(ok=True)
    except PyMongoError:return jsonify(erreur='MongoDB indisponible : annotation non enregistree.'),503

@espace_ml.get('/api/ml/espace/bilan')
def bilan():
    try:
        col=collection();total=col.count_documents({});compte=dict.fromkeys(('normale','anomalie','inconnue'),0)
        for d in col.find({}, {'etiquette':1,'signature':1,'signature_annotee':1}):
            if valide(d):compte[d['etiquette']]+=1
        return jsonify(total=total,**compte,non_annotees=total-sum(compte.values()),modele_classification='non_deploye')
    except PyMongoError:return jsonify(erreur='MongoDB indisponible.'),503

@espace_ml.get('/api/ml/espace/export')
def export():
    try:
        rows=list(collection().find({'etiquette':{'$in':['normale','anomalie','inconnue']},'$expr':{'$eq':['$signature','$signature_annotee']}}).sort([('debut_utc',1),('poste',1)]))
    except PyMongoError:return jsonify(erreur='Export indisponible.'),503
    fields=['poste','debut_utc','fin_utc',*FEATURES,'etiquette','justification','origine','signature','annotation_utc']
    stream=io.StringIO(newline='');writer=csv.DictWriter(stream,fieldnames=fields);writer.writeheader()
    for d in rows:
        r={k:d.get(k,'') for k in fields};r.update(d['variables'])
        # Les champs libres ne doivent pas devenir des formules dans un tableur.
        for k in ('poste','justification'):
            if str(r[k]).lstrip().startswith(('=','+','-','@','\t','\r')):r[k]="'"+str(r[k])
        writer.writerow(r)
    return Response('\ufeff'+stream.getvalue(),mimetype='text/csv',headers={'Content-Disposition':'attachment; filename=annotations_classification.csv'})

# securilog-ml-logs-fenetre-v1
from securilog_ml_logs import installer as _installer_logs_fenetre
_installer_logs_fenetre(espace_ml)

# securilog-auth-interface-v1
@espace_ml.get('/ml/auth-etat')
def securilog_auth_etat():
    import json as auth_json
    from pathlib import Path as AuthPath
    try:
        return jsonify(auth_json.loads(AuthPath('/opt/auth-etat/etat.json').read_bytes()))
    except (OSError, ValueError):
        return jsonify(erreur='Données ML indisponibles'),503
