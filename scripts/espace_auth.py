"""Depuis Ubuntu, lancer avec le Python du projet ML. Ctrl+C arrête la surveillance."""
from pathlib import Path
import os,sys,csv,json,hashlib,io,subprocess,time,re,shutil,tempfile,uuid
from datetime import datetime,timezone,timedelta
from collections import defaultdict,Counter
import joblib,sklearn
root=Path.cwd()
base=root/'data/ml/securilog_auth_sessions'
run=base/'experiences_simulation/20261211T220814Z-09b3fa8b'
win=base/'evaluation_windows/20261211T221153Z-57181820'
web=root/'webapp'
out=base/'interface_v1'
def require(ok,msg):
    if not ok:raise SystemExit(msg)
def sha(b):return hashlib.sha256(b).hexdigest()
def load(p):return json.loads(p.read_bytes())
def checked(folder,name):
    b=(folder/name).read_bytes()
    manifest=load(folder/'manifest.json')
    require(sha(b)==manifest.get('fichiers',manifest.get('sorties'))[name],'Fichier modifié '+name)
    return b
def table(folder,name):return list(csv.DictReader(io.StringIO(checked(folder,name).decode())))
def atomic(path,b):
    tmp=path.with_name('.'+uuid.uuid4().hex)
    tmp.write_bytes(b)
    tmp.chmod(0o644)
    tmp.replace(path)
API="""
# securilog-auth-interface-v1
@espace_ml.get('/ml/auth-etat')
def securilog_auth_etat():
    import json as auth_json
    from pathlib import Path as AuthPath
    try:
        return jsonify(auth_json.loads(AuthPath('/opt/auth-etat/etat.json').read_bytes()))
    except (OSError, ValueError):
        return jsonify(erreur='Données ML indisponibles'),503
"""
HTML="""<style>
#authnav{display:flex;gap:8px;flex-wrap:wrap;margin:24px 0}
#authnav button[aria-pressed=true]{background:#126574;color:white;border-color:#42d3c9}
.authbox{padding:22px;border:1px solid var(--sl-border,#38546c);border-radius:14px;background:var(--sl-surface);overflow:auto;margin:14px 0}
.authgrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(260px,100%),1fr));gap:14px}
.authbox strong{color:#19adab;font-size:1.55rem}.authbox td,.authbox th{padding:10px;text-align:center}
.authbox .good{background:#116355;color:white}.authbox .bad{background:#853947;color:white}
#authroot [hidden],#authroot[hidden]{display:none!important}
</style>
<p>Activité Windows et classification expérimentale des authentifications</p>
<div id="authnav"><button>Détection d’anomalies</button><button>Dataset</button><button>Entraînement et versions</button><button>Classification en temps réel</button></div>
<div id="authroot" hidden><div id="authinfo" role="status"></div><div id="authbody"></div></div>
<script>
document.addEventListener('DOMContentLoaded',()=>{
const el=id=>document.getElementById(id), btn=[...el('authnav').children],body=el('authbody')
let tab=0,data=null,metric='f1'
const pct=x=>x===''?'—':(100*Number(x)).toFixed(2).replace('.',',')+' %'
const box=s=>'<div class="authbox">'+s+'</div>'
const grid=s=>'<div class="authgrid">'+s+'</div>'
const matrix=(a,b,c,d)=>'<table><tr><th>Réel ↓ / Prédit →</th><th>Normal</th><th>Anomalie</th></tr><tr><th>Normal</th><td class="good">'+a+'</td><td class="bad">'+b+'</td></tr><tr><th>Anomalie</th><td class="bad">'+c+'</td><td class="good">'+d+'</td></tr></table>'
function render(){
 if(!tab||!data)return
 const d=data
 if(tab===1)body.innerHTML=grid(['100|Séquences simulées','3|Sessions Windows contrôlées','7|Minutes sans étiquette','18|Minutes réservées au test'].map(t=>box('<strong>'+t.split('|')[0]+'</strong><p>'+t.split('|')[1]+'</p>')).join(''))+box('<h2>Données d’apprentissage</h2><p>50 activités normales et 50 anomalies simulées. Les volumes habituels proviennent des fenêtres sans échec parmi les 53 fenêtres historiques d’apprentissage.</p><p>V1 utilise les tentatives et les échecs. V2 ajoute les succès, le taux d’échec, le maximum d’échecs en dix secondes, les échecs, les succès et les minutes actives sur cinq minutes.</p><p>Lot '+d.lot+' · '+d.profils+' profils V2 distincts</p>')
 if(tab===2){
 let svg='<svg viewBox="0 0 650 250" style="width:100%;min-width:420px" role="img" aria-label="Progression sur simulation"><g fill="currentColor" font-size="12">'
 for(let n=0;n<=100;n+=25)svg+='<text x="3" y="'+(214-1.9*n)+'">'+n+'%</text><path stroke="currentColor" opacity=".2" d="M48 '+(210-1.9*n)+'h580"/>'
 for(let n=10;n<=100;n+=10)svg+='<text x="'+(n*6)+'" y="236">'+n+'%</text>'
 for(let v of ['v1','v2'])svg+='<polyline fill="none" stroke="'+(v==='v1'?'#e89b3e':'#16bcb6')+'" stroke-width="3" points="'+d.scores.filter(r=>r.version===v&&r[metric]!=='').map(r=>(10+r.pourcentage*6)+','+(210-r[metric]*190)).join(' ')+'"/>'
 body.innerHTML=box('<h2>Arbres de décision · Simulation</h2><p>'+d.run+' · Profondeur maximale 3 · Validation croisée en cinq groupes</p><select id="authmetric"><option value="f1">F1</option><option value="precision">Précision</option><option value="rappel">Rappel</option></select> <b style="color:#e89b3e">V1</b> · <b style="color:#16bcb6">V2</b>'+svg+'</g></svg><p>Part des 100 exemples avant exclusion du groupe évalué. Les résultats mesurent la reconnaissance des scénarios simulés.</p>'+d.scores.map(r=>'<details><summary>'+r.version.toUpperCase()+' · '+r.pourcentage+' % · F1 '+pct(r.f1)+'</summary><p>Précision '+pct(r.precision)+' · Rappel '+pct(r.rappel)+' · '+(r.secondes*1000).toFixed(2)+' ms</p>'+(r.f1===''?'Indisponible':matrix(r.vn,r.fp,r.fn,r.vp))+'</details>').join(''))+'<h2>Windows · Trois sessions contrôlées liées</h2>'+grid(['v1','v2'].map(v=>box('<b>'+v.toUpperCase()+' · F1 '+pct(d.ctrl[v].f1)+'</b>'+matrix(...d.ctrl[v].matrice.flat()))).join(''))+box('<p>Évaluation '+d.eval+' · Les deux modèles ont prédit une activité normale sur les sept minutes historiques. Sans étiquettes indépendantes, aucun score historique ne peut être calculé.</p>')
 el('authmetric').value=metric
 el('authmetric').onchange=e=>{metric=e.target.value;render()}
 }
 if(tab===3)body.innerHTML=box('<h2>V2 · Authentifications</h2><p>Dernières minutes UTC terminées avec activité, sur 24 h. Comptes techniques identifiés et compte de test exclus. Une anomalie prédite reste à vérifier.</p><p>Dernier événement admissible '+d.last+'</p><table><tr><th>Minute UTC</th><th>Compte masqué</th><th>Tentatives</th><th>Échecs sur 5 min</th><th>V2</th></tr>'+d.live.map(r=>'<tr><td>'+r[0]+'</td><td>'+r[1]+'</td><td>'+r[2]+'</td><td>'+r[3]+'</td><td class="'+(r[4]?'bad':'good')+'">'+(r[4]?'Anomalie possible':'Normale')+'</td></tr>').join('')+'</table>'+(d.live.length?'':'Aucune minute admissible.') )
}
function select(i){tab=i;btn.forEach((b,j)=>b.setAttribute('aria-pressed',String(i===j)));el('anomalies').hidden=i!==0;el('authroot').hidden=i===0;render()}
btn.forEach((b,i)=>b.onclick=()=>select(i));select(0)
async function refresh(){try{let res=await fetch('/ml/auth-etat',{cache:'no-store'});if(!res.ok)throw Error();let first=!data;data=await res.json();el('authinfo').textContent=(Date.now()-data.ts*1000>45000?'Surveillance interrompue ou retardée · ':'Dernier calcul · ')+new Date(data.ts*1000).toLocaleString('fr-FR');if(first||tab===3)render()}catch{el('authinfo').textContent='Actualisation impossible. Les résultats affichés peuvent être anciens.'}}
refresh();setInterval(refresh,15000)
})
</script>
"""
def patch():
    page=web/'ml_espace.html'
    api=web/'securilog_ml_espace.py'
    wrapper=root/'scripts/securilog_kafka.sh'
    overlay=root/'compose.auth-interface.yaml'
    html=page.read_text()
    py=api.read_text()
    sh=wrapper.read_text()
    require('hdfs' not in html.lower() and '<section id="anomalies"' in html,'Version de page différente. Installation arrêtée avant modification.')
    if 'id="authnav"' not in html:
        start=html.index('<h1>Machine Learning</h1>')+len('<h1>Machine Learning</h1>')
        end=html.index('<section id="anomalies"',start)
        require('<section' not in html[start:end],'Structure ML différente.')
        html=html[:start]+HTML+html[end:]
    if '# securilog-auth-interface-v1' not in py:py+=API
    compile(py,str(api),'exec')
    if overlay.name not in sh:
        require(sh.count('-f compose.kafka.yaml')==1,'Commande Docker différente.')
        sh=sh.replace('-f compose.kafka.yaml','-f compose.kafka.yaml -f '+overlay.name)
    yaml='services:\n  webapp:\n    volumes:\n      - ./data/ml/securilog_auth_sessions/interface_v1:/opt/auth-etat:ro\n'
    require(not overlay.exists() or overlay.read_text()==yaml,'Fichier Compose déjà utilisé.')
    return {page:html,api:py,wrapper:sh,overlay:yaml}
def install():
    files=patch()
    changed={p:s for p,s in files.items() if not p.exists() or p.read_text()!=s}
    if not changed:return
    backup=base/'sauvegardes_interface'/uuid.uuid4().hex
    backup.mkdir(parents=True)
    print('Sauvegarde',backup,flush=True)
    for p in changed:
        if p.exists():shutil.copy2(p,backup/p.name)
    command=['bash','scripts/securilog_kafka.sh']
    try:
        for p,s in changed.items():
            mode=p.stat().st_mode if p.exists() else 0o644
            atomic(p,s.encode())
            p.chmod(mode)
        subprocess.run(command+['config','--quiet'],check=True)
        subprocess.run(command+['up','-d','--build','--no-deps','webapp'],check=True)
    except BaseException:
        for p in changed:
            if (backup/p.name).exists():shutil.copy2(backup/p.name,p)
            else:p.unlink(missing_ok=True)
        raise
def live(m,model,cols,now):
    docs,stats=m.records(m.source_path(root))
    require(not stats['lignes_invalides'],'Logs invalides. Surveillance suspendue.')
    end=now.replace(second=0,microsecond=0)
    start=end-timedelta(days=1)
    groups=defaultdict(list)
    seen={}
    last=None
    for doc in docs:
        f=m.fields(doc)
        if not f or f['date']>=now:continue
        u=f['compte']
        if u in ('securilog-test','système','system','anonymous logon','-') or u.endswith('$') or re.fullmatch('(dwm|umfd)-[0-9]+',u):continue
        last=max(last or f['date'],f['date'])
        if not start-timedelta(minutes=4)<=f['date']<end:continue
        if f['id'] in seen:
            require(seen[f['id']]==doc,'Doublon contradictoire.')
            continue
        seen[f['id']]=doc
        key=(f['poste'],f['domaine'],u)
        groups[key,f['date'].replace(second=0,microsecond=0)].append(doc)
    rows=[]
    for key,t in sorted(groups,key=lambda x:x[1],reverse=True):
        if t<start:continue
        x=m.features({'debut_utc':t.isoformat()},{'fin_utc':(t+timedelta(minutes=1)).isoformat()},groups[key,t])
        windows=[groups.get((key,t-timedelta(minutes=i)),[]) for i in range(5)]
        counts=Counter(str(e['event']['code']) for w in windows for e in w)
        x.update(echecs_5min=counts['4625'],succes_5min=counts['4624'],minutes_actives_5min=sum(bool(w) for w in windows))
        rows.append([t.strftime('%d/%m %H:%M'),sha(json.dumps(key).encode())[:8],x['tentatives'],x['echecs_5min'],int(model.predict([[x[k] for k in cols]])[0])])
    return rows,last.strftime('%d/%m/%Y %H:%M UTC') if last else 'indisponible'
def main():
    sys.path.insert(0,str(root/'scripts'))
    import sessions_ml_securilog as m
    meta=load(run/'manifest.json')
    ev=load(win/'manifest.json')
    require(ev['sha_modeles']==sha((run/'manifest.json').read_bytes()) and sklearn.__version__==meta['sklearn'],'Modèle ou environnement différent.')
    model=joblib.load(io.BytesIO(checked(run,'v2-100.joblib')))
    scores=table(run,'scores.csv')
    predictions=table(win,'validation_predictions.csv')
    require(len(predictions)==7 and all(r['v1']==r['v2']=='0' for r in predictions),'Validation différente.')
    lot=load(base/'synthetique_v1'/meta['source']/'manifest.json')
    state=dict(scores=scores,ctrl=ev['controle'],run=run.name,eval=win.name,lot=meta['source'],profils=lot['profils_distincts_v2'])
    out.mkdir(parents=True,exist_ok=True)
    out.chmod(0o755)
    def update():
        rows,last=live(m,model,meta['variables']['v2'],datetime.now(timezone.utc))
        state.update(live=rows,last=last,ts=time.time())
        atomic(out/'etat.json',json.dumps(state,allow_nan=False).encode())
    update()
    install()
    print('Ouvre http://localhost:8000/ml — garde cette fenêtre ouverte. Ctrl+C arrête les calculs.',flush=True)
    while True:
        update()
        time.sleep(15)
if __name__=='__main__':
    try:main()
    except KeyboardInterrupt:print('Surveillance arrêtée.')
