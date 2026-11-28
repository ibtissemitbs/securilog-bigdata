"""Publication JSONL -> Kafka avec checkpoint apres acquittement et reprise explicite."""
import argparse
import fcntl
import hashlib
import json
import os
import signal
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

FILES=['windows-auth-live.jsonl','windows-system-live.jsonl','windows-application-live.jsonl','windows-dns-live.jsonl']
SERVICES={'windows','windows-system','windows-application','windows-dns'}
MAX_LINE=512*1024
STOP=False

def maintenant():return datetime.now(timezone.utc).isoformat()

def db_open(state):
    state.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(state/'publisher.sqlite3',timeout=10)
    db.execute('PRAGMA journal_mode=WAL');db.execute('PRAGMA synchronous=FULL')
    db.execute('CREATE TABLE IF NOT EXISTS positions (name TEXT PRIMARY KEY, dev TEXT, ino TEXT, pos INTEGER, anchor TEXT)')
    db.execute('CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT)')
    db.execute('CREATE TABLE IF NOT EXISTS quarantine (name TEXT, pos INTEGER, reason TEXT, raw BLOB, created TEXT, PRIMARY KEY(name,pos))')
    db.commit();return db

def meta(db,key,value):db.execute('INSERT OR REPLACE INTO meta VALUES (?,?)',(key,json.dumps(value,ensure_ascii=False)))

def getmeta(db,key,default=None):
    row=db.execute('SELECT value FROM meta WHERE key=?',(key,)).fetchone()
    return json.loads(row[0]) if row else default

def fingerprint(path,pos):
    with path.open('rb') as f:
        st=os.fstat(f.fileno())
        if st.st_size<pos:raise RuntimeError('Fichier tronque : '+path.name+' ; arreter et verifier avant reprise.')
        f.seek(max(0,pos-128));anchor=hashlib.sha256(f.read(min(128,pos))).hexdigest()
    return str(st.st_dev),str(st.st_ino),pos,anchor

def checkpoint(db,path,pos,expected_identity=None):
    fp=fingerprint(path,pos)
    if expected_identity is not None and fp[:2]!=expected_identity:
        raise RuntimeError('Fichier remplace pendant la lecture : '+path.name+' ; checkpoint non avance.')
    db.execute('INSERT OR REPLACE INTO positions VALUES (?,?,?,?,?)',(path.name,*fp))

def verifier_fichier(path,row):
    if row is None:return
    if tuple(fingerprint(path,row[2]))!=tuple(row):
        raise RuntimeError('Identite/contenu du fichier change : '+path.name+' ; reprise automatique refusee.')

def preparer(raw,name):
    doc=json.loads(raw.decode('utf-8-sig'))
    if not isinstance(doc,dict):raise ValueError('Objet JSON attendu')
    host=str((doc.get('host') or {}).get('name') or '').strip()
    service=doc.get('service')
    if doc.get('data_origin')!='windows_real' or service not in SERVICES or not host:raise ValueError('Origine/service/poste invalide')
    t=datetime.fromisoformat(str(doc['@timestamp']).replace('Z','+00:00'))
    if t.tzinfo is None:raise ValueError('Date sans fuseau')
    identity=str(doc.get('event_id') or '').strip()
    if not identity:
        w=doc.get('winlog') or {};record=int(w.get('record_id',0))
        if record<=0:raise ValueError('Identite evenement absente')
        identity=str(w.get('channel') or service)+':'+str(record)+':'+str(doc['@timestamp'])
    ingestion=hashlib.sha256(json.dumps([host.casefold(),service,identity,str(doc['@timestamp'])],ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
    doc['securilog_ingestion']={'transport':'kafka','id':ingestion,'source_file':name,'topic':'securilog-windows','schema_version':1}
    return doc,(host.casefold()+':'+service).encode()

def exact(field,value):
    return {'bool':{'should':[{'term':{field+'.keyword':{'value':value,'case_insensitive':True}}},{'bool':{'filter':[{'term':{field:{'value':value,'case_insensitive':True}}}],'must_not':[{'exists':{'field':field+'.keyword'}}]}}],'minimum_should_match':1}}

def dernier_evenement(path):
    size=path.stat().st_size
    if not size:return None
    with path.open('rb') as f:
        f.seek(max(0,size-MAX_LINE));data=f.read()
    if not data.endswith(b'\n'):raise RuntimeError('Ligne incomplete dans '+path.name+'. Fermer proprement le collecteur et verifier.')
    raw=next((l for l in reversed(data.splitlines()) if l.strip()),None)
    if raw is None:raise RuntimeError('Fichier non vide sans evenement : '+path.name)
    try:doc,_=preparer(raw,path.name)
    except (ValueError,KeyError,TypeError,AttributeError) as e:raise RuntimeError('Derniere ligne invalide de '+path.name+'. Verifier avant bascule.') from e
    return doc

def present_es(doc,es_url):
    host=doc['host']['name'];service=doc['service']
    filters=[exact('data_origin','windows_real'),exact('host.name',host),exact('service',service)]
    if doc.get('event_id'):filters.append(exact('event_id',str(doc['event_id'])))
    else:
        w=doc['winlog'];filters.extend([{'term':{'winlog.record_id':w['record_id']}},exact('winlog.channel',w.get('channel',service))])
    body={'size':1,'query':{'bool':{'filter':filters}}}
    req=Request(es_url.rstrip('/')+'/securilog-test-*/_search?allow_partial_search_results=false',data=json.dumps(body).encode(),headers={'Content-Type':'application/json'},method='POST')
    with urlopen(req,timeout=5) as response:r=json.load(response)
    if r.get('timed_out') or r.get('_shards',{}).get('failed',0):raise RuntimeError('Recherche Elasticsearch incomplete')
    return bool(r.get('hits',{}).get('hits'))

def bootstrap(db,logs,es_url):
    if getmeta(db,'initialized',False):
        for name,dev,ino,pos,anchor in db.execute('SELECT * FROM positions'):
            path=logs/name
            if not path.exists():raise RuntimeError('Fichier checkpoint absent : '+name)
            verifier_fichier(path,(dev,ino,pos,anchor))
        print('Checkpoint existant conserve : aucune reinitialisation ni saut de logs.');return
    paths=[logs/name for name in FILES if (logs/name).exists()]
    if not paths:raise RuntimeError('Aucun fichier Windows. Verifier data/windows-real.')
    snapshots={path.name:fingerprint(path,path.stat().st_size) for path in paths}
    for path in paths:
        doc=dernier_evenement(path)
        if doc is not None:
            visible=False
            for _ in range(12):
                if present_es(doc,es_url):visible=True;break
                time.sleep(1)
            if not visible:raise RuntimeError('Dernier evenement de '+path.name+' non visible dans Elasticsearch. Reprendre le circuit direct, attendre son indexation et reessayer.')
    # Verification que rien n a ete ajoute pendant le controle des dernieres lignes.
    for path in paths:
        if fingerprint(path,path.stat().st_size)!=snapshots[path.name]:raise RuntimeError('Fichiers encore modifies. Mettre les trois collecteurs PowerShell en pause avant la bascule.')
    with db:
        for path in paths:db.execute('INSERT OR REPLACE INTO positions VALUES (?,?,?,?,?)',(path.name,*snapshots[path.name]))
        meta(db,'initialized',True);meta(db,'initialized_utc',maintenant())
    print('Bascule initialisee aux fins des fichiers verifies. Historique non republie dans Kafka.')

def envoyer(producer,doc,key):
    ack={}
    def delivered(err,msg):
        ack['done']=True;ack['error']=str(err) if err else None
        if not err:ack.update(topic=msg.topic(),partition=msg.partition(),offset=msg.offset())
    producer.produce('securilog-windows',key=key,value=json.dumps(doc,ensure_ascii=False,separators=(',',':')).encode(),on_delivery=delivered)
    pending=producer.flush(30)
    if pending or not ack.get('done') or ack.get('error'):raise RuntimeError('Acquittement Kafka absent ou en echec ; checkpoint non avance.')
    return ack

def traiter_fichier(db,path,producer,max_records=100):
    row=db.execute('SELECT dev,ino,pos,anchor FROM positions WHERE name=?',(path.name,)).fetchone()
    if row is None:
        with db:checkpoint(db,path,0)
        row=db.execute('SELECT dev,ino,pos,anchor FROM positions WHERE name=?',(path.name,)).fetchone()
    verifier_fichier(path,row)
    count=0
    with path.open('rb') as f:
        f.seek(row[2])
        for _ in range(max_records):
            if STOP:break
            pos=f.tell();raw=f.readline(MAX_LINE+1)
            if not raw:break
            if len(raw)>MAX_LINE:raise RuntimeError('Ligne trop grande dans '+path.name+' ; traitement suspendu sans avancer.')
            if not raw.endswith(b'\n'):break
            end=f.tell()
            if not raw.strip():
                with db:checkpoint(db,path,end,tuple(row[:2]))
                continue
            try:doc,key=preparer(raw,path.name)
            except (ValueError,TypeError,KeyError,AttributeError):
                with db:
                    db.execute('INSERT OR IGNORE INTO quarantine VALUES (?,?,?,?,?)',(path.name,pos,'JSON ou contrat evenement invalide',raw,maintenant()))
                    checkpoint(db,path,end,tuple(row[:2]))
                print('Ligne mise en quarantaine persistante :',path.name,'octet',pos,flush=True)
                continue
            ack=envoyer(producer,doc,key)
            # Jamais de checkpoint avant la confirmation du broker.
            with db:
                checkpoint(db,path,end,tuple(row[:2]))
                meta(db,'last_delivery',{'id':doc['securilog_ingestion']['id'],'event_id':doc.get('event_id'),'timestamp':doc['@timestamp'],'ack_utc':maintenant(),'topic':ack['topic'],'partition':ack['partition'],'offset':ack['offset']})
            count+=1
    return count

def run(db,logs):
    if not getmeta(db,'initialized',False):raise RuntimeError('Bascule non initialisee. Executer scripts/activer_kafka_securilog.sh.')
    from confluent_kafka import Producer
    producer=Producer({'bootstrap.servers':os.getenv('KAFKA_BOOTSTRAP_SERVERS','kafka:9092'),'client.id':'securilog-windows-publisher','enable.idempotence':True,'acks':'all','delivery.timeout.ms':25000,'compression.type':'gzip'})
    print('Publication Kafka active : quatre fichiers Windows, historique conserve.',flush=True)
    total=0;last_log=0
    while not STOP:
        try:
            count=0
            for name in FILES:
                path=logs/name
                if path.exists():count+=traiter_fichier(db,path,producer)
            total+=count
            with db:meta(db,'last_loop',time.time());meta(db,'last_error',None)
            if time.monotonic()-last_log>15:
                print('Kafka :',total,'evenements acquittes depuis ce demarrage.',flush=True);last_log=time.monotonic()
            if not count:time.sleep(.5)
        except Exception as e:
            with db:meta(db,'last_loop',time.time());meta(db,'last_error',str(e))
            print('Publication suspendue :',str(e),flush=True);time.sleep(3)
    producer.flush(5)

def status(db,verify=False,es_url='http://elasticsearch:9200'):
    last=getmeta(db,'last_delivery')
    result={'initialized':getmeta(db,'initialized',False),'last_error':getmeta(db,'last_error'),'last_delivery':last,
            'quarantine':db.execute('SELECT count(*) FROM quarantine').fetchone()[0],
            'positions':[{'fichier':n,'octet':pos} for n,pos in db.execute('SELECT name,pos FROM positions')]}
    if verify and last:
        req=Request(es_url.rstrip('/')+'/securilog-test-*/_search?allow_partial_search_results=false',data=json.dumps({'size':1,'query':{'ids':{'values':[last['id']]}}}).encode(),headers={'Content-Type':'application/json'},method='POST')
        with urlopen(req,timeout=5) as response:r=json.load(response)
        if r.get('timed_out') or r.get('_shards',{}).get('failed',0):raise RuntimeError('Verification Elasticsearch incomplete.')
        result['dernier_evenement_visible_es']=bool(r.get('hits',{}).get('hits'))
    print(json.dumps(result,ensure_ascii=False,indent=2))

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('action',choices=['bootstrap','run','status','verifier','health']);p.add_argument('--logs',type=Path,default=Path('/logs'));p.add_argument('--state',type=Path,default=Path('/state'));p.add_argument('--es-url',default='http://elasticsearch:9200');a=p.parse_args()
    db=db_open(a.state)
    lock=None
    try:
        if a.action in ['bootstrap','run']:
            lock=(a.state/'publisher.lock').open('a+');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if a.action=='bootstrap':bootstrap(db,a.logs,a.es_url)
        elif a.action=='run':run(db,a.logs)
        elif a.action in ['status','verifier']:status(db,a.action=='verifier',a.es_url)
        else:
            healthy=getmeta(db,'initialized',False) and time.time()-getmeta(db,'last_loop',0)<60 and not getmeta(db,'last_error')
            return 0 if healthy else 1
    except Exception as e:
        print('Erreur :',str(e),file=sys.stderr);return 1
    finally:
        db.close()
        if lock:lock.close()
    return 0

def stop(*_):
    global STOP
    STOP=True

if __name__=='__main__':
    signal.signal(signal.SIGTERM,stop);signal.signal(signal.SIGINT,stop)
    raise SystemExit(main())
