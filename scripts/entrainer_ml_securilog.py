"""Essai hors ligne : anomalies d'activite Systeme/Application, jamais attaques confirmees."""
import argparse
import csv
import hashlib
import html
import io
import json
import math
import platform
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

FEATURES = ['systeme_evenements', 'application_evenements', 'erreurs_systeme_application']

def date(value):
    d = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if d.tzinfo is None:
        raise ValueError('Date sans fuseau horaire')
    return d.astimezone(timezone.utc)

def preparer(csv_path, bilan_path):
    raw = Path(csv_path).read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    bilan = json.loads(Path(bilan_path).read_text(encoding='utf-8-sig'))
    if bilan.get('csv_sha256') != digest:
        raise ValueError('Le CSV ne correspond pas au bilan : empreinte SHA-256 differente.')
    if bilan.get('origine') != 'windows_real' or bilan.get('taille_fenetre_minutes') != 5:
        raise ValueError('Bilan attendu : origine windows_real, fenetres de 5 minutes.')
    rows = list(csv.DictReader(io.StringIO(raw.decode('utf-8-sig'))))
    if len(rows) != bilan['nombre_fenetres']:
        raise ValueError('Nombre de lignes different du bilan.')
    required = set(FEATURES + ['debut_utc', 'fin_utc', 'poste', 'sources_observees'])
    if not rows or not required.issubset(rows[0]):
        raise ValueError('CSV vide ou colonnes manquantes.')
    hosts = {r['poste'] for r in rows}
    if len(hosts) != 1:
        raise ValueError('Cet essai exige un seul poste. Preparer un modele distinct par poste.')
    host = next(iter(hosts))
    bounds = {}
    for source in bilan['sources_par_poste']:
        if source['poste'] == host and source['service'] in ['windows-system', 'windows-application']:
            bounds[source['service']] = (date(source['premier']), date(source['dernier']))
    if len(bounds) != 2:
        raise ValueError('Les deux sources Systeme et Application sont necessaires.')
    eligible, excluded, seen = [], Counter(), set()
    preparation = date(bilan['date_preparation_utc'])
    for r in rows:
        start, end = date(r['debut_utc']), date(r['fin_utc'])
        if end-start != timedelta(minutes=5) or start.second or start.microsecond or start.minute % 5:
            raise ValueError('Fenetre non alignee ou duree differente de 5 minutes.')
        key = (r['poste'], start)
        if key in seen:
            raise ValueError('Fenetre dupliquee dans le CSV.')
        seen.add(key)
        if end > preparation:
            raise ValueError('Fenetre incomplete dans le CSV.')
        for k in FEATURES:
            n = float(r[k])
            if not math.isfinite(n) or n < 0 or not n.is_integer():
                raise ValueError('Compteur invalide : ' + k)
            r[k] = int(n)
        if r['erreurs_systeme_application'] > r['systeme_evenements'] + r['application_evenements']:
            raise ValueError('Nombre d erreurs incoherent.')
        # Filtre conditionnel : ne jamais assimiler une source absente a un zero normal.
        sources = set(r['sources_observees'].split(';'))
        if not set(bounds).issubset(sources) or not all(r[k] > 0 for k in FEATURES[:2]):
            excluded['source_sans_evenement'] += 1
        elif any(start < first or end > last for first, last in bounds.values()):
            excluded['bord_de_couverture'] += 1
        else:
            eligible.append(r)
    eligible.sort(key=lambda r: date(r['debut_utc']))
    if len(eligible) < 100:
        raise ValueError('Moins de 100 fenetres admissibles : prolonger la collecte pour cet essai.')
    return eligible, dict(excluded), digest, host, len(rows)

def entrainer(csv_path, bilan_path, destination):
    import numpy as np
    import sklearn
    import joblib
    from sklearn.ensemble import IsolationForest
    rows, excluded, digest, host, total = preparer(csv_path, bilan_path)
    n = len(rows)
    a, b = int(n*.6), int(n*.8)
    train, calibration, test = rows[:a], rows[a:b], rows[b:]
    assert date(train[-1]['fin_utc']) <= date(calibration[0]['debut_utc'])
    assert date(calibration[-1]['fin_utc']) <= date(test[0]['debut_utc'])
    x = np.array([[r[k] for k in FEATURES] for r in rows], dtype=float)
    # Les colonnes constantes sont identifiees seulement sur l'entrainement.
    mask = np.ptp(x[:a], axis=0) > 0
    if not mask.any():
        raise ValueError('Toutes les variables sont constantes dans l entrainement.')
    used = [k for k, ok in zip(FEATURES, mask) if ok]
    model = IsolationForest(n_estimators=300, max_samples='auto', contamination='auto', random_state=42, n_jobs=1)
    model.fit(x[:a, mask])
    # Le seuil personnalise est fixe sur calibration uniquement, pas predict()/offset_.
    scores = -model.score_samples(x[:, mask])
    threshold = float(np.quantile(scores[a:b], .95, method='higher'))
    flags = scores > threshold
    splits = ['entrainement']*a + ['calibration']*(b-a) + ['test']*(n-b)
    output_rows = []
    for i, (r, split) in enumerate(zip(rows, splits)):
        output_rows.append({**{k:r[k] for k in ['debut_utc', 'fin_utc', 'poste']+FEATURES},
                            'partition':split, 'score_atypie':float(scores[i]),
                            'seuil':threshold, 'a_examiner':bool(flags[i])})
    summary = {
        'statut':'experimental_hors_ligne', 'poste':host, 'csv_sha256':digest,
        'date_execution_utc':datetime.now(timezone.utc).isoformat(),
        'versions':{'python':platform.python_version(), 'sklearn':sklearn.__version__, 'numpy':np.__version__, 'joblib':joblib.__version__},
        'fenetres_initiales':total, 'fenetres_admissibles':n, 'exclusions':excluded,
        'variables':used, 'variables_constantes_exclues':[k for k,ok in zip(FEATURES,mask) if not ok],
        'parametres':model.get_params(), 'seuil_score':threshold,
        'regle_seuil':'score strictement superieur au quantile 95% de calibration (higher)',
        'partitions':{},
        'limites':[
            'Un seul poste, quelques jours, sans etiquette normale/attaque validee.',
            'Modele conditionnel : uniquement periodes avec au moins un evenement de chacune des deux sources.',
            'Les periodes sans evenement d une source ne sont pas analysees ; la couverture de collecte reste incertaine.',
            'Les trous temporels ne sont pas combles. Aucune detection de silence ou de perte de collecte.',
            'Authentification et DNS exclus du modele ; aucun echec auth observe, seulement 30 fenetres DNS dans le fichier fourni.',
            'Les frontieres premiere/derniere observation sont exclues, sans garantie de collecte exhaustive a l interieur.',
            'Le quantile 95% est un choix exploratoire, pas un taux garanti de fausses alertes.',
            'Les scores ne sont pas des probabilites d attaque. Aucune accuracy, precision ou recall calculable sans annotations.',
            'Aucune ecriture Elasticsearch, aucun changement de WebApp ou de cloche d alerte.',
        ]}
    for name, subset in [('entrainement',train), ('calibration',calibration), ('test',test)]:
        selected = [z for z in output_rows if z['partition']==name]
        summary['partitions'][name]={'nombre':len(subset), 'debut':subset[0]['debut_utc'], 'fin':subset[-1]['fin_utc'],
                                    'a_examiner':sum(z['a_examiner'] for z in selected)}
    out = Path(destination)
    out.mkdir(parents=True, exist_ok=False)
    with (out/'scores_fenetres.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(output_rows[0]));w.writeheader();w.writerows(output_rows)
    (out/'resultats.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    joblib.dump({'model':model,'variables':used,'seuil':threshold,'poste':host,'csv_sha256':digest,
                 'regle':'systeme_evenements>0 et application_evenements>0 ; score=-score_samples ; score>seuil'},out/'modele.joblib')
    # Graphique standard, en image autonome incluse dans le rapport HTML.
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    import base64
    fig, ax = plt.subplots(figsize=(10,3.6))
    times=[date(r['debut_utc']) for r in rows]
    for name, color in [('entrainement','#237a9b'),('calibration','#b87400'),('test','#7b4ba3')]:
        ix=[i for i,s in enumerate(splits) if s==name]
        ax.scatter([times[i] for i in ix], scores[ix],s=14,label=name,color=color)
    ax.axhline(threshold,color='#c62828',linestyle='--',label='Seuil exploratoire')
    ax.set_ylabel('Score d atypie (pas une probabilite)');ax.set_xlabel('Date (UTC)')
    ax.legend(fontsize=8);ax.grid(alpha=.15);fig.autofmt_xdate();fig.tight_layout()
    buffer=io.BytesIO();fig.savefig(buffer,format='png',dpi=140);plt.close(fig)
    img=base64.b64encode(buffer.getvalue()).decode()
    esc=lambda s:html.escape(str(s))
    parts=''.join('<tr>'+''.join('<td>'+esc(v)+'</td>' for v in [name,z['nombre'],z['debut'],z['fin'],z['a_examiner']])+'</tr>' for name,z in summary['partitions'].items())
    top=sorted([z for z in output_rows if z['partition']=='test'],key=lambda z:z['score_atypie'],reverse=True)[:8]
    details=''.join('<tr>'+''.join('<td>'+esc(v)+'</td>' for v in [z['debut_utc'],z['systeme_evenements'],z['application_evenements'],z['erreurs_systeme_application'],round(z['score_atypie'],4),'A examiner' if z['a_examiner'] else 'Sous le seuil'])+'</tr>' for z in top)
    page='''<!doctype html><html lang="fr"><meta charset="utf-8"><title>SecuriLog — premier essai ML</title>
<style>body{font:16px system-ui;max-width:1050px;margin:35px auto;padding:0 20px;color:#172b3a}h1{color:#006e7e}table{border-collapse:collapse;width:100%;font-size:13px}td,th{border:1px solid #cbd5df;padding:9px;text-align:left}.note{padding:16px;background:#e9f5f5}img{width:100%}li{margin:9px 0}</style>
<h1>SecuriLog : premier essai de détection d’anomalies</h1><p class="note"><b>Résultat expérimental hors ligne.</b> Une période atypique mérite un examen. Elle ne constitue pas une attaque confirmée.</p>'''
    page+=f'<p>Fichier vérifié par SHA-256. {total} fenêtres initiales ; <b>{n} retenues</b> sur le poste {esc(host)}. Aucun log injecté ou modifié.</p>'
    page+='<h2>Ce que le modèle observe</h2><p>Pour chaque période de cinq minutes : volumes Système et Application, et nombre d’erreurs de ces deux sources. Isolation Forest apprend les combinaisons observées dans les premières périodes. Aucun succès/échec ne sert d’étiquette d’attaque.</p>'
    page+='<p>Seules les périodes avec des événements dans les deux sources sont admissibles. Cela évite de présenter une source absente comme une activité nulle normale, mais exclut aussi des périodes légitimement calmes. Les frontières de couverture sont retirées.</p>'
    page+=f'<p>Variables utilisées : {esc(", ".join(used))}. Fenêtres exclues : {esc(excluded)}.</p>'
    page+='<h2>Séparation chronologique 60 / 20 / 20</h2><p>Entraînement : apprendre les profils. Calibration : fixer le seuil au quantile 95 %. Test : observer les résultats sur les périodes suivantes, sans réentraîner ni ajuster le seuil.</p><table><tr><th>Partition</th><th>Fenêtres</th><th>Début UTC</th><th>Fin UTC</th><th>Au-dessus du seuil</th></tr>'+parts+'</table>'
    page+=f'<p>Seuil fixé : {threshold:.6f}. Score = opposé de score_samples : plus il est élevé, plus la période est atypique. Ce score n’est pas un pourcentage.</p><img alt="Scores chronologiques, partitions et seuil" src="data:image/png;base64,{img}">'
    page+='<h2>Périodes du test avec les scores les plus élevés</h2><p>Classement pour inspection, incluant les périodes sous le seuil. Les compteurs servent à examiner les logs ; ils ne démontrent pas la cause du score.</p><table><tr><th>Début UTC</th><th>Système</th><th>Application</th><th>Erreurs</th><th>Score</th><th>Statut</th></tr>'+details+'</table>'
    page+='<h2>Limites et suite</h2><ul>'+''.join('<li>'+esc(z)+'</li>' for z in summary['limites'])+'</ul><p>Suite : examiner les logs des périodes signalées, prolonger la collecte avec une surveillance de son fonctionnement, puis valider le seuil avant toute intégration à la cloche.</p>'
    page+='<p>Documentation : <a href="https://scikit-learn.org/1.7/modules/generated/sklearn.ensemble.IsolationForest.html">scikit-learn IsolationForest</a>.</p><p>Empreinte CSV : '+esc(digest)+'</p></html>'
    (out/'rapport_ml.html').write_text(page,encoding='utf-8')
    print(json.dumps({k:summary[k] for k in ['fenetres_admissibles','exclusions','variables','seuil_score','partitions']},ensure_ascii=False,indent=2))
    print('Rapport :',out/'rapport_ml.html')
    return summary

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--csv',required=True,type=Path)
    p.add_argument('--bilan',required=True,type=Path)
    p.add_argument('--sortie',type=Path,default=None)
    a=p.parse_args()
    output=a.sortie or Path('data/ml')/('modele-'+datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f'))
    try:
        entrainer(a.csv,a.bilan,output)
    except (ValueError,KeyError,OSError,ImportError) as e:
        p.exit(1,'Erreur : '+str(e)+'\n')

if __name__=='__main__':
    main()
