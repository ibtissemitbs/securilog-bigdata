"""Scenarios artificiels hors ligne, sans reentrainement et sans ecriture dans les vrais logs."""
import argparse
import csv
import hashlib
import html
import json
import math
from datetime import datetime, timezone
from pathlib import Path

FEATURES = ['systeme_evenements', 'application_evenements', 'erreurs_systeme_application']

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def tester(dossier, destination):
    import joblib
    import numpy as np
    import sklearn
    folder = Path(dossier)
    required = ['modele.joblib', 'resultats.json', 'scores_fenetres.csv']
    if not all((folder/f).is_file() for f in required):
        raise ValueError('Dossier incomplet : modele.joblib, resultats.json et scores_fenetres.csv requis.')
    metadata=json.loads((folder/'resultats.json').read_text(encoding='utf-8-sig'))
    rows=list(csv.DictReader((folder/'scores_fenetres.csv').open(encoding='utf-8-sig')))
    if metadata['versions']['sklearn'] != sklearn.__version__:
        raise ValueError('Utiliser le meme environnement scikit-learn que pour l entrainement.')
    before=sha(folder/'modele.joblib')
    # Charger exclusivement le modele produit par votre propre entrainement local.
    bundle=joblib.load(folder/'modele.joblib')
    model=bundle['model']; variables=bundle['variables']; threshold=float(bundle['seuil'])
    if (variables != metadata['variables'] or bundle['poste'] != metadata['poste'] or
        bundle['csv_sha256'] != metadata['csv_sha256'] or threshold != metadata['seuil_score']):
        raise ValueError('Modele et resultats.json incoherents.')
    if not variables or not set(variables).issubset(FEATURES) or not math.isfinite(threshold):
        raise ValueError('Variables ou seuil non pris en charge.')
    if len(rows) != metadata['fenetres_admissibles']:
        raise ValueError('Nombre de scores incoherent.')
    for row in rows:
        if row['poste'] != bundle['poste'] or float(row['seuil']) != threshold:
            raise ValueError('Poste ou seuil incoherent dans les scores.')
        for k in FEATURES:
            n=float(row[k])
            if not math.isfinite(n) or n<0 or not n.is_integer():
                raise ValueError('Compteur invalide dans les scores.')
    for partition, stats in metadata['partitions'].items():
        if sum(r['partition']==partition for r in rows) != stats['nombre']:
            raise ValueError('Partitions incoherentes.')
    x=np.array([[float(r[k]) for k in variables] for r in rows])
    replay=-model.score_samples(x)
    if not np.allclose(replay,[float(r['score_atypie']) for r in rows],atol=1e-10,rtol=0):
        raise ValueError('Les scores ne sont pas reproductibles avec ce modele.')
    for r, score in zip(rows,replay):
        if (r['a_examiner']=='True') != bool(score>threshold):
            raise ValueError('Decision incoherente dans scores_fenetres.csv.')
    train=[r for r in rows if r['partition']=='entrainement']
    if not train:
        raise ValueError('Partition entrainement absente.')
    # Construction a partir de TRAIN uniquement, ni calibration ni test.
    t=np.array([[float(r[k]) for k in FEATURES] for r in train])
    median=np.median(t,axis=0).astype(int).tolist()
    maxima=t.max(axis=0).astype(int).tolist()
    if min(median[:2])<=0:
        raise ValueError('Temoin non admissible : les volumes medians doivent etre positifs.')
    cases=[
        ('temoin_median','Temoin construit avec les medianes de train',median,'temoin_synthetique'),
        ('pic_systeme','Volume Systeme = 10 fois le maximum de train',[maxima[0]*10,median[1],median[2]],'stress_synthetique'),
        ('pic_application','Volume Application = 10 fois le maximum de train',[median[0],maxima[1]*10,median[2]],'stress_synthetique'),
        ('erreurs_nombreuses','20 erreurs ; volumes au moins 20 chacun',[max(20,median[0]),max(20,median[1]),20],'stress_synthetique'),
        ('pics_combines','Deux volumes multiplies par 10 et erreurs augmentees',[maxima[0]*10,maxima[1]*10,max(20,maxima[2]*10)],'stress_synthetique'),
        ('source_absente','Aucun evenement Systeme : hors perimetre du modele',[0,median[1],0],'hors_perimetre'),
    ]
    results=[]
    for name,description,vec,kind in cases:
        counts=dict(zip(FEATURES,vec))
        if any(v<0 for v in vec) or counts['erreurs_systeme_application']>sum(vec[:2]):
            raise ValueError('Scenario invalide : '+name)
        eligible=min(vec[:2])>0
        score=float(-model.score_samples(np.array([[counts[k] for k in variables]]))[0]) if eligible else None
        results.append({'scenario':name,'description':description,'nature':kind,**counts,
                        'score':score,'seuil':threshold,
                        'decision':'hors_perimetre' if not eligible else ('a_examiner' if score>threshold else 'sous_le_seuil')})
    if sha(folder/'modele.joblib') != before:
        raise ValueError('Le fichier modele a change pendant le test.')
    stress=[r for r in results if r['nature']=='stress_synthetique']
    output={'statut':'test_synthetique_hors_ligne','date_utc':datetime.now(timezone.utc).isoformat(),
            'modele_sha256':before,'csv_entrainement_sha256':metadata['csv_sha256'],
            'scores_source_sha256':sha(folder/'scores_fenetres.csv'),
            'seuil_fixe':threshold,'versions':{'sklearn':sklearn.__version__,'numpy':np.__version__,'joblib':joblib.__version__},
            'rejeu_scores_reussi':True,'modele_inchange':True,
            'stress_signales':sum(r['decision']=='a_examiner' for r in stress),
            'nombre_scenarios_stress':len(stress),'scenarios':results,
            'limites':[
                'Exemples artificiels choisis pour illustrer des comportements, pas des attaques reelles.',
                'Le temoin est construit ; il n est pas une observation certifiee normale.',
                'Le nombre de scenarios signales n est ni un recall, ni une accuracy sur des attaques reelles.',
                'Aucun ajustement du modele ou du seuil apres observation des scenarios.',
                'Un pic tres eleve peut rester sous le seuil. Les arbres ne garantissent pas une extrapolation de gravite hors des valeurs apprises.',
                'Une absence de source reste hors perimetre, sans decision normal/anormal.',
                'Aucun log simule insere dans Elasticsearch, aucun changement de WebApp, aucune modification de la cloche.',
            ]}
    out=Path(destination);out.mkdir(parents=True,exist_ok=False)
    (out/'test_controle.json').write_text(json.dumps(output,ensure_ascii=False,indent=2),encoding='utf-8')
    with (out/'scenarios_synthetiques.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(results[0]));w.writeheader();w.writerows(results)
    esc=lambda x:html.escape(str(x))
    table=''
    for r in results:
        color={'a_examiner':'#ffe3e3','sous_le_seuil':'#eef4f5','hors_perimetre':'#fff2cf'}[r['decision']]
        score='Non calcule' if r['score'] is None else f"{r['score']:.6f}"
        table+='<tr style="background:'+color+'">'+''.join('<td>'+esc(v)+'</td>' for v in [r['scenario'],r[FEATURES[0]],r[FEATURES[1]],r[FEATURES[2]],score,r['decision']])+'</tr>'
    real_signals=[r for r in rows if r['a_examiner']=='True']
    real='<ul>'+''.join('<li>'+esc(r['debut_utc'])+' UTC — '+esc(r['partition'])+' ; Systeme '+esc(r[FEATURES[0]])+', Application '+esc(r[FEATURES[1]])+', erreurs '+esc(r[FEATURES[2]])+'.</li>' for r in real_signals)+'</ul>'
    page='''<!doctype html><html lang="fr"><meta charset="utf-8"><title>SecuriLog — test ML controle</title>
<style>body{font:16px system-ui;max-width:1050px;margin:35px auto;padding:0 20px;color:#172b3a}h1{color:#006e7e}table{border-collapse:collapse;width:100%;font-size:14px}td,th{border:1px solid #cbd5df;padding:10px;text-align:left}.note{background:#e9f5f5;padding:18px}li{margin:9px 0}</style>
<h1>SecuriLog — test ML contrôlé</h1><p class="note">Tous les scénarios du tableau sont artificiels. Aucun faux log n’a été ajouté à la base. Le modèle et le seuil restent fixes.</p>'''
    page+=f'<p>Rejeu des scores existants : réussi. Seuil : <b>{threshold:.6f}</b>. Scénarios de stress signalés : <b>{output["stress_signales"]}/{len(stress)}</b>. Ce rapport décrit une démonstration, pas une mesure de performance sur des attaques.</p>'
    page+='<h2>Scénarios construits uniquement à partir de l’apprentissage</h2><table><tr><th>Scénario</th><th>Système</th><th>Application</th><th>Erreurs</th><th>Score</th><th>Décision</th></tr>'+table+'</table><ul>'+''.join('<li><b>'+esc(r['scenario'])+'</b> : '+esc(r['description'])+'.</li>' for r in results)+'</ul>'
    page+='<h2>Comment interpréter les résultats</h2><p>Une décision « à examiner » signifie que le score dépasse le seuil. « Sous le seuil » ne garantit pas une activité normale. « Hors périmètre » signifie que le modèle ne peut pas traiter cette période avec son filtre actuel. Le score n’est pas une probabilité d’attaque.</p>'
    page+='<p>Le pic Application isolé peut rester sous le seuil : une variable extrême ne garantit pas un score suffisamment élevé dans ce modèle multivarié. Il faut documenter cette limite avant toute intégration opérationnelle.</p>'
    page+='<h2>Périodes réelles déjà signalées dans vos scores</h2><p>Ces périodes proviennent de l’apprentissage ou de la calibration ; ce ne sont pas des détections confirmées sur le test. Les compteurs aident à rechercher les logs correspondants sans prouver la cause du score.</p>'+real
    page+='<h2>Limites</h2><ul>'+''.join('<li>'+esc(s)+'</li>' for s in output['limites'])+'</ul><h2>Suite</h2><p>Examiner les logs réels autour des deux périodes signalées, puis annoter des exemples et prolonger la collecte. Une future intégration doit afficher « activité atypique à vérifier » et distinguer ce signal de la règle fixe d’échecs d’authentification.</p></html>'
    (out/'rapport_test_controle.html').write_text(page,encoding='utf-8')
    print('Rejeu des scores : OK. Modele et seuil inchanges.')
    print('=== SCENARIOS SYNTHETIQUES (aucune insertion en base) ===')
    for r in results:
        s='non calcule' if r['score'] is None else f"{r['score']:.6f}"
        print(r['scenario']+' | score '+s+' | '+r['decision'])
    print(f"Stress signales : {output['stress_signales']}/{len(stress)} — demonstration, pas une metrique sur des attaques.")
    print('Rapport :',out/'rapport_test_controle.html')
    return output

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--dossier',required=True,type=Path,help='Dossier de votre modele local de confiance')
    p.add_argument('--sortie',type=Path)
    a=p.parse_args()
    out=a.sortie or Path('data/ml')/('test-controle-'+datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f'))
    try:tester(a.dossier,out)
    except (ValueError,KeyError,OSError,ImportError) as e:p.exit(1,'Erreur : '+str(e)+'\n')

if __name__=='__main__':main()
