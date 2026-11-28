# Preparation de l'extension ML SecuriLog

Objectif de cette etape : produire un tableau numerique et un bilan de qualite.
Aucun modele n'est encore entraine et aucune precision ML n'est annoncee.

## Execution dans Ubuntu/WSL
    cd ~/securilog-bigdata
    python3 scripts/preparer_donnees_ml.py

Elasticsearch doit etre demarre sur http://127.0.0.1:9200.
L'option --es-url permet de choisir une autre adresse.
Le script lit seulement securilog-test-* et data_origin=windows_real.
Il ne modifie aucun log, index ou mapping. Il ouvre un instantane temporaire
pour paginer au-dela de 10 000 documents et le ferme ensuite.

## Resultats locaux
Chaque execution cree un dossier date dans data/ml/ contenant :
- fenetres_5min.csv : une ligne par PC et periode UTC de 5 minutes observee ;
- bilan.json : volumes, doublons exclus, premieres/dernieres dates par source,
  nombre de fenetres et avertissements de qualite.

Les donnees generees sont exclues de Git. Elles restent sur le PC.
Les scripts et cette documentation peuvent etre versionnes.

## Mesures
- authentifications : succes, echecs et autres resultats ;
- taux_echec_auth : echecs / (succes + echecs), vide si aucune authentification ;
- nombre d'evenements Systeme et Application ;
- erreurs Systeme/Application de niveau error ou critical ;
- nombre de demandes DNS et nombre de resolutions echouees ;
- nombre de domaines DNS distincts, hors noms techniques evidents ;
- demandes DNS techniques : racine, noms simples, services avec underscore,
  suffixes localhost, local, lan, home, internal, arpa ;
- liste des sources observees sur cette periode.

Les domaines et les IP ne sont pas exportes dans ce tableau.
Le nom du PC est conserve pour regrouper les mesures.

## Limites a verifier avant entrainement
Une absence d'evenements n'est pas une preuve que le collecteur fonctionnait.
Un zero dans une source signifie qu'aucun evenement de cette source n'a ete observe.
Les fenetres totalement vides ne sont pas generees.
La fenetre encore en cours est exclue.
Les premiers et derniers intervalles de chaque source peuvent etre partiels.
Le DNS ayant ete ajoute plus tard, son absence dans les anciennes periodes
ne doit pas devenir artificiellement une caracteristique du comportement normal.
Les doublons sont reconnus par poste, service et identifiant d'evenement.
Une identification ou date inexploitable est exclue et comptee.
Les dates futures sont exclues et comptees.

## Etape suivante, apres lecture du bilan
Choisir une periode et des mesures pour lesquelles la collecte est suffisamment
documentee. Separer chronologiquement apprentissage, ajustement du seuil et test.
Isolation Forest servira de premier modele de detection d'anomalies.
Il ne predit pas les attaques futures et ne transforme pas success/failure
en etiquettes normal/attaque.
Les scenarios simules de validation devront rester separes des donnees reelles.
Comparer ensuite les signaux ML a la regle existante des 5 echecs en 5 minutes.
