"""Lecture bornée des journaux d'une fenêtre ML ; aucune écriture."""
import json
import os
import re
from datetime import timedelta
from urllib.request import Request, urlopen
from flask import current_app, jsonify, request
from pymongo.errors import PyMongoError
import securilog_ml_periode as moteur

LIMITE = 300


def champ(doc, key, default=''):
    if key in doc:
        return doc[key]
    value = doc
    for part in key.split('.'):
        if not isinstance(value, dict):
            return default
        value = value.get(part, default)
    return value


def texte(value, size=12000):
    if isinstance(value, (dict, list)):
        value = json.dumps(value, ensure_ascii=False)
    return str(value or '')[:size]


def lire(poste, begin, end):
    base = os.getenv('SECURILOG_ES_URL', 'http://elasticsearch:9200').rstrip('/')
    def appel(route, body=None, method='POST'):
        req = Request(base + route, data=json.dumps(body).encode() if body is not None else None,
                      method=method, headers={'Content-Type': 'application/json'})
        with urlopen(req, timeout=5) as response:
            return json.load(response)
    pit = None
    try:
        opened = appel('/securilog-test-*/_pit?keep_alive=30s&allow_partial_search_results=false')
        pit = opened.get('id')
        if not pit or opened.get('_shards', {}).get('failed', 0):
            raise moteur.AnalyseError('Instantané Elasticsearch incomplet.')
        query = {'bool': {'filter': [moteur.exact('data_origin', 'windows_real'),
            moteur.exact('host.name', poste),
            {'bool': {'should': [moteur.exact('service', 'windows-system'),
                                 moteur.exact('service', 'windows-application')], 'minimum_should_match': 1}},
            {'range': {'@timestamp': {'gte': begin.isoformat(), 'lt': end.isoformat()}}}]}}
        data = appel('/_search?allow_partial_search_results=false', {
            'size': LIMITE, 'pit': {'id': pit, 'keep_alive': '30s'},
            'sort': [{'@timestamp': 'asc'}, {'_shard_doc': 'asc'}], 'track_total_hits': True,
            'query': query, '_source': ['@timestamp', 'data_origin', 'service', 'host.name',
                'event_id', 'event.code', 'event.provider', 'winlog.channel', 'winlog.record_id',
                'winlog.event_id', 'winlog.provider_name', 'log.level', 'message']})
        pit = data.get('pit_id', pit)
        if data.get('timed_out') or data.get('_shards', {}).get('failed', 0):
            raise moteur.AnalyseError('Lecture Elasticsearch incomplète. Réessaie avant de conclure.')
        total = data['hits']['total']
        if total.get('relation') != 'eq':
            raise moteur.AnalyseError('Nombre exact de documents indisponible.')
        hits = data['hits']['hits']
        if int(total['value']) < 0 or len(hits) != min(LIMITE, int(total['value'])):
            raise moteur.AnalyseError('Réponse Elasticsearch incohérente.')
        documents = [hit['_source'] for hit in hits]
        for doc in documents:
            if (champ(doc, 'host.name').casefold() != poste.casefold()
                or doc.get('data_origin') != 'windows_real'
                or doc.get('service') not in ('windows-system', 'windows-application')
                or not begin <= moteur.date_utc(doc.get('@timestamp')) < end):
                raise moteur.AnalyseError('Un document ne correspond pas à cette fenêtre.')
        return documents, int(total['value'])
    except moteur.AnalyseError:
        raise
    except Exception as exc:
        raise moteur.AnalyseError('Impossible de lire les messages dans Elasticsearch. Réessaie.') from exc
    finally:
        if pit:
            try:
                appel('/_pit', {'id': pit}, 'DELETE')
            except Exception:
                pass  # Expiration automatique après 30 secondes.


def installer(blueprint):
    @blueprint.get('/api/ml/espace/logs-fenetre')
    def logs_fenetre():
        import securilog_ml_espace as espace
        ident = request.args.get('id', '')
        sig = request.args.get('signature', '')
        if not re.fullmatch(r'[a-f0-9]{64}', ident) or not re.fullmatch(r'[a-f0-9]{64}', sig):
            return jsonify(erreur='Identifiant de fenêtre invalide. Relance l’analyse.'), 400
        if not moteur.VERROU.acquire(blocking=False):
            return jsonify(erreur='Une lecture ML est déjà en cours. Réessaie dans quelques instants.'), 429
        try:
            saved = espace.collection().find_one({'_id': ident, 'signature': sig})
            if not saved:
                return jsonify(erreur='Fenêtre absente ou modifiée. Relance l’analyse.'), 409
            begin, end = moteur.date_utc(saved['debut_utc']), moteur.date_utc(saved['fin_utc'])
            if (end-begin != timedelta(minutes=5) or begin.minute % 5 or begin.second
                or begin.microsecond or saved.get('origine') != 'windows_real'):
                return jsonify(erreur='Fenêtre enregistrée incompatible. Relance l’analyse.'), 409
            documents, total = lire(saved['poste'], begin, end)
            partial = total > LIMITE
            concordance = None
            if not partial:
                rows, _ = moteur.construire_fenetres(documents, begin, end, saved['poste'])
                actual = {k: rows[0][k] for k in moteur.FEATURES} if len(rows) == 1 else None
                concordance = actual == saved.get('variables')
            logs = []
            for doc in documents:
                message = texte(doc.get('message'))
                logs.append({'date_utc': texte(doc.get('@timestamp'), 80),
                    'service': doc['service'], 'niveau': texte(champ(doc, 'log.level'), 80),
                    'code': texte(champ(doc, 'event.code') or champ(doc, 'winlog.event_id'), 120),
                    'fournisseur': texte(champ(doc, 'winlog.provider_name') or champ(doc, 'event.provider'), 300),
                    'event_id': texte(doc.get('event_id'), 300), 'message': message,
                    'message_tronque': len(str(doc.get('message') or '')) > 12000})
            return jsonify(poste=saved['poste'], debut_utc=begin.isoformat(), fin_utc=end.isoformat(),
                documents_total=total, documents_affiches=len(logs), limite=LIMITE, partiel=partial,
                compteurs_concordants=concordance, logs=logs,
                note='Début inclus, fin exclue, UTC. Système et Application uniquement. '
                     'Les documents peuvent contenir des doublons exclus des compteurs ML. '
                     'Aucune étiquette ne peut être déduite automatiquement de ces messages.')
        except PyMongoError:
            return jsonify(erreur='MongoDB indisponible : impossible de retrouver la fenêtre.'), 503
        except moteur.AnalyseError as exc:
            return jsonify(erreur=exc.message), exc.status
        except Exception:
            current_app.logger.exception('Échec lecture des logs de la fenêtre ML')
            return jsonify(erreur='Messages indisponibles. Aucune conclusion automatique.'), 503
        finally:
            moteur.VERROU.release()
