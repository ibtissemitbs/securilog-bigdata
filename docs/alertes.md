# Alertes SecuriLog

Regle initiale : au moins 5 echecs d'authentification distincts (code 4625)
sur le meme poste Windows dans les 5 dernieres minutes.
Source obligatoire : windows_real ; service : windows ; outcome : failure.
Les authentifications simulees, DNS, System et Application sont exclus.

Un signal n'est pas une preuve d'attaque : une application mal configuree ou
une erreur de mot de passe repetee peut aussi provoquer des echecs.

## Affichage
- icone neutre dans l'entete ; elle clignote en rouge si une alerte est active ;
- aucune page Alertes ni entree de menu ; survoler la cloche pour le nombre de postes concernes ;
- API GET /api/alertes, reponse JSON non mise en cache ;
- evaluation a l'ouverture puis toutes les 30 secondes lorsque l'onglet est visible ;
- apres fermeture de l'interface, aucun traitement autonome ni notification externe ;
- alertes actives uniquement, sans historique persistant.
La cloche reste neutre sans alerte. Elle devient ambre si l evaluation est indisponible.
La couleur ambre ne represente pas une alerte d authentification.

## Exactitude
Les identifiants d'evenement sont dedupliques pour eviter de compter plusieurs
copies du meme log. Une date ou une identification inexploitable est signalee.
Seuls les 1 000 documents les plus recents de la fenetre sont lus ; si la
limite est atteinte et d'autres documents existent, la page indique la limite.
Le calcul utilise @timestamp en UTC, pas la date d'import.
Une erreur Elasticsearch ou une reponse partielle produit une indisponibilite,
jamais un faux message Aucune alerte.

## Installation
Dans Ubuntu/WSL, a la racine du depot :
    python3 /mnt/c/Users/LENOVO/Downloads/installer_alertes_securilog.py
    docker compose -p securilog -f compose.yaml -f compose.windows-live.yaml up -d --build --no-deps webapp

## Test de la regle sans ecriture
Dans Ubuntu/WSL :
    docker compose -p securilog -f compose.yaml -f compose.windows-live.yaml exec -T webapp python - < scripts/tester_alertes_securilog.py

Les cas de test restent en memoire : seuil, simulation exclue, repetitions
du meme evenement, repartition par poste et fenetre temporelle.

## Verification du service reel
    curl -fsS --max-time 15 http://127.0.0.1:8000/api/alertes

Puis ouvrir SecuriLog et observer la cloche dans l entete ; evaluation automatique toutes les 30 secondes.
Zero est normal si les logs reels ne contiennent pas au moins 5 echecs
distincts sur un meme poste au cours des 5 dernieres minutes.
Ne pas provoquer des erreurs de connexion pour remplir artificiellement la page.
Une fois le seuil atteint dans les logs reels ingeres, la page affichera le signal.
Les collecteurs Windows et Logstash doivent fonctionner pour lire de nouveaux logs.
