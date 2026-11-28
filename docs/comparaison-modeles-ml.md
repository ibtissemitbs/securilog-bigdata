# Comparer Isolation Forest et LOF

Lancer depuis la racine SecuriLog avec l environnement ML existant :

```bash
.venv-securilog-ml/bin/python scripts/comparer_algorithmes_ml.py --dossier data/ml/modele-20261126-164735-738157
```

Le dossier source doit contenir votre propre modele IF de confiance, resultats.json et scores_fenetres.csv. Le script verifie la coherence et rejoue IF avant comparaison. Version attendue : scikit-learn 1.7.2. Aucun remplacement du modele deploye, aucune modification des logs ou de la WebApp.

Protocole fixe : memes 121 lignes apprentissage, 40 calibration et 41 test ; memes trois variables et ordre chronologique. Isolation Forest conserve son modele et son seuil initial. LOF utilise log1p puis RobustScaler, ajustes exclusivement sur train, n_neighbors=20, novelty=True. Aucun score de nouveaute calcule sur train. Le seuil LOF est le quantile 95 % des scores de calibration, methode higher ; decision strictement au-dessus. Les scores des algorithmes ne sont pas directement comparables. Nous comparons deux pipelines, pas des estimateurs avec exactement le meme pretraitement. Pas de selection des parametres sur le test ou sur les scenarios.

Sorties dans data/ml/comparaison-* : rapport_comparaison.html, comparaison.json, scores_comparaison.csv, scenarios_synthetiques.csv, modele_lof_candidat.joblib, annotations_test_a_completer.csv. Le candidat est une sauvegarde de recherche, pas le modele de l interface.

Le rapport compte les signalements, pas les incidents confirmes. Le resultat sur les quatre scenarios de stress ne constitue pas une accuracy ni un rappel sur de vraies attaques. Meme si LOF signale davantage, il peut produire davantage de fausses alertes. Une activite differente peut etre legitime.

## Annotations pour une future evaluation

Copier annotations_test_a_completer.csv avant edition. Pour chacune des 41 periodes, examiner les vrais messages des logs au bon poste et aux horaires UTC. Saisir etiquette=normale, incident ou inconnue et justification. Ne pas utiliser les decisions ML comme etiquettes. Le fichier ne contient volontairement ni scores ni decisions ; garder les dates et noms de colonnes inchanges, format CSV UTF-8 avec virgules. Une simple erreur Windows n est pas automatiquement un incident confirme. Si le contexte ne permet pas de conclure, conserver inconnue. La selection de seulement les periodes signalees biaiserait l evaluation.

Pour publier les metriques sur un sous-ensemble annote :

```bash
.venv-securilog-ml/bin/python scripts/comparer_algorithmes_ml.py --dossier data/ml/modele-20261126-164735-738157 --annotations chemin/annotations_verifiees.csv
```

Les annotations doivent correspondre uniquement au test ; doublons, etiquettes invalides et justifications absentes sont refuses. Les inconnues sont exclues des metriques. Il faut au moins une periode verifiee de chaque classe pour publier precision/rappel/F1 et matrice de confusion ; ces valeurs n auront de sens qu avec suffisamment d exemples representatifs et un taux d annotation communique. Comparer aussi les faux positifs et faux negatifs. Si les modeles sont ajustes apres observation du test, reserver de nouvelles periodes jamais utilisees pour une evaluation finale.

Le test controle et l analyse a la demande existants restent disponibles. L integration de LOF dans le dashboard n est pas faite ici : attendre une evaluation suffisante pour choisir un modele.
