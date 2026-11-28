# Premier essai ML SecuriLog

Modele experimental hors ligne, sans integration a la cloche.

## Installation (Ubuntu / WSL)

Depuis la racine du depot, executer l installateur puis :

```bash
python3 -m venv .venv-securilog-ml
.venv-securilog-ml/bin/python -m pip install -r ml/requirements.txt
.venv-securilog-ml/bin/python scripts/entrainer_ml_securilog.py --csv data/ml/preparation-20261126-163204-564025/fenetres_5min.csv --bilan data/ml/preparation-20261126-163204-564025/bilan.json
```

Python 3.10 ou plus recent. Si venv est absent sous Ubuntu : sudo apt install python3-venv.
Un nouveau dossier data/ml/modele-* contient rapport_ml.html, scores_fenetres.csv, resultats.json et modele.joblib. Ouvrir le rapport dans un navigateur depuis l Explorateur Windows.

## Protocole

SHA-256 du CSV verifie contre bilan.json. Un seul poste. Uniquement les fenetres alignees de 5 minutes avec au moins un evenement de chacune des sources Systeme et Application, a l interieur de leurs limites premiere/derniere observation. Ce filtre est conditionnel : il ne garantit pas la completude et exclut aussi des periodes calmes legitimes. Aucun zero ajoute pour combler des trous.

Variables : volumes Systeme/Application, erreurs de ces deux sources. Variables constantes sur train exclues. Dates, poste, DNS et authentification ne sont pas des variables d apprentissage.

60 % train / 20 % calibration / reste test, tri chronologique, sans melange. IsolationForest 300 arbres, random_state 42, contamination auto. Score = -score_samples. Seuil personnalise = quantile 95 % de calibration, methode higher ; signal si score strictement superieur. Le seuil interne predict/offset_ n est pas utilise. Le test n ajuste ni modele ni seuil. Aucun reentrainement final sur le test.

Le quantile est exploratoire, pas une garantie de faux positifs. Aucune etiquette validee, donc aucune accuracy/precision/recall ou preuve de detection d attaque. Le modele apprend les profils observes, sans supposer toutes les donnees normales. Un seul poste et peu de jours : pas de generalisation demontree. Les versions logicielles et l empreinte sont conservees dans resultats.json. Ne charger que les modeles joblib produits par vos propres executions de confiance.

Le script ne contacte aucun service et ne modifie ni Elasticsearch, ni MongoDB, ni Redis, ni WebApp. La cloche conserve sa regle actuelle. Le rapport liste les periodes du test a inspecter et leurs compteurs, sans attribuer une cause au score.

## Suite

Examiner les logs autour des periodes signalees, annoter des exemples avec une verification humaine, prolonger la collecte et surveiller les collecteurs avant toute activation automatique. Un test synthetique separe peut verifier le fonctionnement mais ne prouve pas une performance sur de vraies attaques.
