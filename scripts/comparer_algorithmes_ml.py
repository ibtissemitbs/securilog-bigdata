"""Comparaison exploratoire IF/LOF : partitions fixes, seuils de calibration, aucun deploiement."""
import argparse
import base64
import csv
import hashlib
import html
import io
import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

FEATURES=['systeme_evenements','application_evenements','erreurs_systeme_application']

def date(v):
    d=datetime.fromisoformat(v.replace('Z','+00:00'))
    if d.tzinfo is None:raise ValueError('Date sans fuseau.')
    return d.astimezone(timezone.utc)

def charger(folder):
    import joblib
    import sklearn
    folder=Path(folder)
    metadata=json.loads((folder/'resultats.json').read_text(encoding='utf-8-sig'))
    if metadata.get('statut')!='experimental_hors_ligne':raise ValueError('Dossier du modele reel attendu, pas des scenarios synthetiques.')
    if metadata['versions']['sklearn']!=sklearn.__version__ or sklearn.__version__!='1.7.2':raise ValueError('Utiliser scikit-learn 1.7.2, comme pour le premier modele.')
    rows=list(csv.DictReader((folder/'scores_fenetres.csv').open(encoding='utf-8-sig')))
    if len(rows)!=metadata['fenetres_admissibles'] or set(metadata['variables'])!=set(FEATURES):raise ValueError('Jeu de scores incompatible.')
    # Seulement le modele issu de votre propre entrainement local, jamais un fichier inconnu.
    bundle=joblib.load(folder/'modele.joblib')
    if bundle['variables']!=metadata['variables'] or bundle['poste']!=metadata['poste'] or bundle['csv_sha256']!=metadata['csv_sha256'] or bundle['seuil']!=metadata['seuil_score']:raise ValueError('Modele et metadonnees incoherents.')
    seen=set();order=[];names=['entrainement','calibration','test']
    for r in rows:
        start,end=date(r['debut_utc']),date(r['fin_utc'])
        if end-start!=timedelta(minutes=5) or start in seen or r['poste']!=metadata['poste']:raise ValueError('Fenetre incoherente ou dupliquee.')
        seen.add(start)
        for k in FEATURES:
            v=float(r[k])
            if not math.isfinite(v) or v<0 or not v.is_integer():raise ValueError('Compteur invalide.')
            r[k]=int(v)
        if min(r[k] for k in FEATURES[:2])<=0 or r[FEATURES[2]]>sum(r[k] for k in FEATURES[:2]):raise ValueError('Fenetre hors perimetre.')
        if r['partition'] not in names:raise ValueError('Partition invalide.')
        score=float(r['score_atypie'])
        if not math.isfinite(score) or float(r['seuil'])!=bundle['seuil'] or r['a_examiner'] not in ['True','False'] or (r['a_examiner']=='True')!=(score>bundle['seuil']):raise ValueError('Score ou decision invalide.')
        order.append((start,names.index(r['partition'])))
    if order!=sorted(order) or [x[1] for x in order]!=sorted(x[1] for x in order):raise ValueError('Partitions non chronologiques.')
    for name in names:
        part=[r for r in rows if r['partition']==name];m=metadata['partitions'][name]
        if (len(part)!=m['nombre'] or not part or date(part[0]['debut_utc'])!=date(m['debut']) or date(part[-1]['fin_utc'])!=date(m['fin']) or sum(r['a_examiner']=='True' for r in part)!=m['a_examiner']):raise ValueError('Bornes ou compteurs de partition invalides.')
    if len([r for r in rows if r['partition']=='entrainement'])<21:raise ValueError('Au moins 21 fenetres apprentissage requises pour les 20 voisins LOF.')
    return metadata,rows,bundle

def evaluer_annotations(path,test_rows):
    from sklearn.metrics import confusion_matrix,precision_score,recall_score,f1_score
    keys={(r['debut_utc'],r['poste']):r for r in test_rows}
    annotations=list(csv.DictReader(Path(path).open(encoding='utf-8-sig')))
    known=[];seen=set()
    for r in annotations:
        key=(r['debut_utc'],r['poste'])
        if key not in keys or key in seen:raise ValueError('Annotation dupliquee ou ne correspondant pas au test.')
        seen.add(key);label=r['etiquette'].strip().lower()
        if label not in ['normale','incident','inconnue']:raise ValueError('Etiquette attendue : normale, incident ou inconnue.')
        if label!='inconnue':
            if not r.get('justification','').strip():raise ValueError('Justification necessaire pour une etiquette verifiee.')
            known.append((keys[key],int(label=='incident')))
    coverage={'test_total':len(test_rows),'periodes_annotees':len(known),'statut':'annotations_insuffisantes'}
    if len(set(label for _,label in known))<2:
        coverage['note']='Au moins un exemple verifie de chaque classe requis ; aucune metrique publiee.'
        return coverage
    y=[label for _,label in known];coverage['statut']='evaluation_sur_sous_ensemble_annote';coverage['metriques']={}
    for name,key in [('Isolation Forest','if_a_examiner'),('LOF','lof_a_examiner')]:
        pred=[int(row[key]) for row,_ in known]
        tn,fp,fn,tp=confusion_matrix(y,pred,labels=[0,1]).ravel()
        coverage['metriques'][name]={'TN':int(tn),'FP':int(fp),'FN':int(fn),'TP':int(tp),'precision':float(precision_score(y,pred,zero_division=0)),'rappel':float(recall_score(y,pred,zero_division=0)),'f1':float(f1_score(y,pred,zero_division=0))}
    coverage['note']='Metriques sur les periodes annotees uniquement ; selection et qualite des etiquettes peuvent biaiser le resultat. Ne pas regler les modeles sur ce test.'
    return coverage

def comparer(folder,destination,annotations=None):
    import numpy as np
    import sklearn
    import joblib
    from sklearn.neighbors import LocalOutlierFactor
    from sklearn.preprocessing import RobustScaler
    source=Path(folder)
    before=hashlib.sha256((source/'modele.joblib').read_bytes()).hexdigest()
    metadata,rows,bundle=charger(source)
    vars=bundle['variables'];x=np.array([[r[k] for k in vars] for r in rows],dtype=float)
    if_scores=-bundle['model'].score_samples(x)
    if not np.allclose(if_scores,[float(r['score_atypie']) for r in rows],atol=1e-10,rtol=0):raise ValueError('Les scores IF ne sont pas reproductibles.')
    train=np.array([i for i,r in enumerate(rows) if r['partition']=='entrainement'])
    calibration=np.array([i for i,r in enumerate(rows) if r['partition']=='calibration'])
    test=np.array([i for i,r in enumerate(rows) if r['partition']=='test'])
    # Choix fixes avant evaluation : log1p + RobustScaler ajustes sur TRAIN uniquement.
    scaler=RobustScaler().fit(np.log1p(x[train]))
    lof=LocalOutlierFactor(n_neighbors=20,novelty=True,metric='euclidean',contamination='auto',n_jobs=1)
    lof.fit(scaler.transform(np.log1p(x[train])))
    # novelty=True : aucune utilisation de score_samples sur la partition apprentissage.
    cal_scores=-lof.score_samples(scaler.transform(np.log1p(x[calibration])))
    lof_threshold=float(np.quantile(cal_scores,.95,method='higher'))
    test_scores=-lof.score_samples(scaler.transform(np.log1p(x[test])))
    if not np.isfinite(np.concatenate([cal_scores,test_scores])).all():raise ValueError('Scores LOF non finis.')
    comparisons=[]
    for indices,scores in [(calibration,cal_scores),(test,test_scores)]:
        for i,score in zip(indices,scores):
            r=rows[i]
            comparisons.append({**{k:r[k] for k in ['debut_utc','fin_utc','poste','partition']+FEATURES},
                'if_score':float(if_scores[i]),'if_seuil':float(bundle['seuil']),'if_a_examiner':bool(if_scores[i]>bundle['seuil']),
                'lof_score':float(score),'lof_seuil':lof_threshold,'lof_a_examiner':bool(score>lof_threshold)})
    test_rows=[r for r in comparisons if r['partition']=='test']
    counts={name:{'calibration':sum(r[key] for r in comparisons if r['partition']=='calibration'),'test':sum(r[key] for r in test_rows)} for name,key in [('Isolation Forest','if_a_examiner'),('LOF','lof_a_examiner')]}
    # Memes quatre scenarios fixes que le test controle precedent, calcules sur TRAIN.
    full_train=np.array([[rows[i][k] for k in FEATURES] for i in train],dtype=float)
    med=np.median(full_train,axis=0).astype(int);maximum=full_train.max(axis=0).astype(int)
    cases=[('pic_systeme',[maximum[0]*10,med[1],med[2]]),('pic_application',[med[0],maximum[1]*10,med[2]]),
           ('erreurs_nombreuses',[max(20,med[0]),max(20,med[1]),20]),('pics_combines',[maximum[0]*10,maximum[1]*10,max(20,maximum[2]*10)])]
    raw=[dict(zip(FEATURES,map(int,v))) for _,v in cases]
    synthetic_x=np.array([[r[k] for k in vars] for r in raw],dtype=float)
    si=-bundle['model'].score_samples(synthetic_x)
    sl=-lof.score_samples(scaler.transform(np.log1p(synthetic_x)))
    synthetic=[{'scenario':name,**vec,'if_score':float(a),'if_a_examiner':bool(a>bundle['seuil']),'lof_score':float(b),'lof_a_examiner':bool(b>lof_threshold),'nature':'synthetique'} for (name,_),vec,a,b in zip(cases,raw,si,sl)]
    disagreement=[r for r in test_rows if r['if_a_examiner']!=r['lof_a_examiner']]
    result={'statut':'comparaison_exploratoire_non_supervisee','date_execution_utc':datetime.now(timezone.utc).isoformat(),
            'csv_source_sha256':metadata['csv_sha256'],'scores_source_sha256':hashlib.sha256((source/'scores_fenetres.csv').read_bytes()).hexdigest(),
            'modele_if_sha256':before,'versions':{'sklearn':sklearn.__version__,'numpy':np.__version__,'joblib':joblib.__version__},
            'variables':vars,'partitions':{k:v['nombre'] for k,v in metadata['partitions'].items()},
            'seuil_if':float(bundle['seuil']),'seuil_lof':lof_threshold,'politique_seuil':'quantile 95% calibration, methode higher, comparaison stricte >',
            'pretraitement_lof':'log1p puis RobustScaler ajuste sur train seulement ; IF conserve les compteurs bruts du modele existant',
            'parametres_lof':lof.get_params(),'comptages':counts,'desaccords_test':len(disagreement),
            'scenarios_synthetiques':synthetic,'evaluation_annotee':evaluer_annotations(annotations,test_rows) if annotations else {'statut':'etiquettes_verifiees_absentes','note':'Aucune precision, aucun rappel ou F1 publie.'},
            'conclusion':'Aucun gagnant valide sur incidents reels. Les scenarios synthetiques illustrent le comportement et ne mesurent pas la qualite de detection reelle.'}
    if hashlib.sha256((source/'modele.joblib').read_bytes()).hexdigest()!=before:raise ValueError('Le modele IF a change pendant la comparaison.')
    out=Path(destination);out.mkdir(parents=True,exist_ok=False)
    (out/'comparaison.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    def csv_write(name,data):
        with (out/name).open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.DictWriter(f,fieldnames=list(data[0]));w.writeheader();w.writerows(data)
    csv_write('scores_comparaison.csv',comparisons);csv_write('scenarios_synthetiques.csv',synthetic)
    # Tableau sans scores ni decisions, pour faciliter une verification humaine des 41 periodes.
    template=[{**{k:r[k] for k in ['debut_utc','fin_utc','poste']+FEATURES},'etiquette':'inconnue','justification':''} for r in test_rows]
    csv_write('annotations_test_a_completer.csv',template)
    joblib.dump({'model':lof,'scaler':scaler,'transformation':'log1p','variables':vars,'seuil':lof_threshold,'poste':bundle['poste'],'csv_sha256':bundle['csv_sha256'],'statut':'candidat_non_deploye'},out/'modele_lof_candidat.joblib')
    # Figures distinctes : les scores IF et LOF n ont pas la meme echelle.
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,axes=plt.subplots(2,1,figsize=(10,5.5),sharex=True)
    times=[date(r['debut_utc']) for r in test_rows]
    for ax,name,score_key,flag_key,threshold in [(axes[0],'Isolation Forest','if_score','if_a_examiner',bundle['seuil']),(axes[1],'LOF + log1p + RobustScaler','lof_score','lof_a_examiner',lof_threshold)]:
        ax.scatter(times,[r[score_key] for r in test_rows],c=['#d92d58' if r[flag_key] else '#207ca6' for r in test_rows],s=24)
        ax.axhline(threshold,color='#b07800',linestyle='--',label='Seuil propre au modele');ax.set_title(name,loc='left',fontsize=11);ax.set_ylabel('Score propre');ax.grid(alpha=.15);ax.legend(fontsize=8)
    axes[-1].set_xlabel('Periodes du test, UTC');fig.autofmt_xdate();fig.tight_layout();buffer=io.BytesIO();fig.savefig(buffer,format='png',dpi=140);plt.close(fig)
    image=base64.b64encode(buffer.getvalue()).decode()
    esc=lambda x:html.escape(str(x))
    table=lambda headers,values:'<table><tr>'+''.join('<th>'+esc(v)+'</th>' for v in headers)+'</tr>'+''.join('<tr>'+''.join('<td>'+esc(v)+'</td>' for v in row)+'</tr>' for row in values)+'</table>'
    page='''<!doctype html><html lang="fr"><meta charset="utf-8"><title>SecuriLog — comparaison IF et LOF</title><style>body{font:16px system-ui;max-width:1050px;margin:35px auto;padding:0 20px;color:#172b3a}h1{color:#006e7e}table{border-collapse:collapse;width:100%;font-size:13px;margin:15px 0}td,th{border:1px solid #cbd5df;padding:9px;text-align:left}.note{padding:15px;background:#edf5f6}img{width:100%}li{margin:8px 0}</style><h1>SecuriLog — comparaison de deux méthodes</h1><p class="note"><b>Comparaison exploratoire.</b> Aucun gagnant validé sur des incidents réels. Isolation Forest reste le modèle déployé.</p>'''
    page+='<h2>Le protocole</h2><p>Mêmes périodes et variables : '+esc(result['partitions'])+'. Isolation Forest conserve son modèle et son seuil. LOF recherche des observations moins denses que leurs voisins ; ici, 20 voisins, mode novelty pour les nouvelles observations.</p><p>Pour LOF, log1p réduit les écarts de volumes puis RobustScaler ajuste les échelles. Tous les ajustements utilisent uniquement l’apprentissage. Les seuils utilisent chacun le quantile 95 % des mêmes périodes de calibration. Le test et les scénarios ne règlent aucun paramètre. Nous comparons donc deux méthodes avec leur préparation adaptée, pas seulement deux estimateurs sur des entrées identiquement transformées.</p>'
    page+='<h2>Périodes réelles signalées</h2>'+table(['Méthode','Calibration : à examiner','Test : à examiner'],[[name,c['calibration'],c['test']] for name,c in counts.items()])
    page+='<p>Ce sont des nombres de signalements, pas des nombres d’incidents confirmés. Plus de signalements ne signifie pas une meilleure détection. Les seuils et scores des deux modèles ont des échelles différentes.</p>'
    page+=f'<img alt="Scores sur le test pour chaque methode, echelles distinctes" src="data:image/png;base64,{image}">'
    page+='<h2>Désaccords sur le test à examiner</h2>'+table(['Début UTC','Système','Application','Erreurs','Isolation Forest','LOF'],[[r['debut_utc'],r[FEATURES[0]],r[FEATURES[1]],r[FEATURES[2]],'À examiner' if r['if_a_examiner'] else 'Sous le seuil','À examiner' if r['lof_a_examiner'] else 'Sous le seuil'] for r in disagreement])
    page+='<h2>Scénarios artificiels séparés</h2>'+table(['Scénario','Isolation Forest','LOF'],[[r['scenario'],'Signalé' if r['if_a_examiner'] else 'Non signalé','Signalé' if r['lof_a_examiner'] else 'Non signalé'] for r in synthetic])
    page+='<p>Ces quatre scénarios reprennent le test contrôlé précédent. Ils sont simples et construits : leur résultat n’est ni une accuracy ni un rappel sur des attaques. Aucun ajustement réalisé après observation de leurs résultats.</p>'
    page+='<h2>Évaluation avec étiquettes vérifiées</h2><pre>'+esc(json.dumps(result['evaluation_annotee'],ensure_ascii=False,indent=2))+'</pre><p>Le fichier annotations_test_a_completer.csv contient toutes les périodes du test, sans scores ni décisions. Après inspection des vrais logs, renseigner normale, incident ou inconnue et une justification. Ne pas appeler incident une période uniquement parce qu’elle contient une erreur ou qu’un modèle la signale. Pour un protocole rigoureux, l’annotation doit être indépendante des décisions et un futur test indépendant sera nécessaire si nous ajustons les méthodes après cette comparaison.</p>'
    page+='<h2>Limites</h2><ul><li>Un seul poste, 121 périodes d’apprentissage et trois variables ; collecte potentiellement incomplète.</li><li>LOF est sensible au voisinage, à la préparation et aux observations répétées. Aucune recherche exhaustive de paramètres.</li><li>Les scores LOF de nouveauté ne sont pas calculés sur l’apprentissage. Les mêmes valeurs numériques peuvent réapparaître dans des périodes ultérieures ; leur fréquence et le faible volume limitent la conclusion.</li><li>Les absences de sources restent exclues, conformément au premier jeu de données.</li><li>Pas d’écriture dans Elasticsearch, pas de changement de dashboard, de cloche ou de modèle déployé.</li></ul><p>Documentation : <a href="https://scikit-learn.org/1.7/modules/generated/sklearn.neighbors.LocalOutlierFactor.html">LOF</a> et <a href="https://scikit-learn.org/1.7/modules/generated/sklearn.preprocessing.RobustScaler.html">RobustScaler</a>.</p></html>'
    (out/'rapport_comparaison.html').write_text(page,encoding='utf-8')
    print('=== COMPARAISON IF / LOF ===')
    print('Partitions :',result['partitions'])
    for name,c in counts.items():print(name,': calibration',c['calibration'],'; test',c['test'])
    for key,name in [('if_a_examiner','Isolation Forest'),('lof_a_examiner','LOF')]:print(name,': scenarios synthetiques signales',sum(r[key] for r in synthetic),'/ 4 (pas une precision)')
    print('Desaccords sur le test :',len(disagreement));print(result['conclusion']);print('Rapport :',out/'rapport_comparaison.html')
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--dossier',required=True,type=Path);p.add_argument('--sortie',type=Path);p.add_argument('--annotations',type=Path)
    a=p.parse_args();out=a.sortie or Path('data/ml')/('comparaison-'+datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f'))
    try:comparer(a.dossier,out,a.annotations)
    except (OSError,ValueError,KeyError,TypeError,ImportError) as e:p.exit(1,'Erreur : '+str(e)+'\n')
if __name__=='__main__':main()
