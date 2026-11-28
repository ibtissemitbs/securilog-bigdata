# ML historique dans la vue d ensemble

Un bandeau compact ouvre un dialogue, sans nouveau menu. Donnees publiees : resultats du modele reel uniquement ; jamais les scenarios synthetiques. Les partitions sont visibles : deux signaux historiques dans apprentissage/calibration, aucun sur les 41 periodes de test de l essai initial.

L API GET /api/ml/historique lit webapp/ml_historique.json inclus dans l image. Aucun chargement joblib, aucune dependance sklearn dans WebApp, aucun entrainement ou calcul temps reel. Le fichier est prive et ignore par Git. Une erreur de lecture renvoie 503, pas un faux compteur nul.

Le dialogue affiche poste, dates UTC, date de calcul, score/seuil, volumes et erreurs. Les filtres dashboard ne s appliquent pas a l instantane ; ceci est indique. Les liens vers Tous les logs sont limites a une journee, une origine reelle et un service, pas a la fenetre exacte ni au poste : verifier les heures UTC et le poste dans les details. Les compteurs ne prouvent pas la cause du score.

La cloche conserve la regle de 5 echecs Windows distincts par poste en 5 minutes. Les anomalies historiques ne la font pas clignoter. Aucun faux log ni ecriture Elasticsearch/Mongo/Redis.

Apres installation : docker compose -p securilog -f compose.yaml -f compose.windows-live.yaml up -d --build --no-deps webapp
Puis ouvrir /dashboard et Ctrl+F5. Verifier /api/ml/historique (200) et le bouton Voir l analyse.

Pour publier un nouveau modele : relancer l installateur avec --dossier data/ml/modele-... puis reconstruire uniquement webapp. Les nouveaux logs ne sont pas automatiquement scores. Pour obtenir une evaluation continue, une prochaine etape doit ajouter un traitement de fenetres completes et un suivi de couverture des collecteurs.

Le fichier app.py et le Dockerfile sont sauvegardes avant modification. En cas de partage du code, ne pas ajouter ml_historique.json au depot ; chaque environnement publie ses resultats locaux avant construction. Le contexte de construction attendu est webapp, avec un Dockerfile monostage et un WORKDIR correspondant au dossier de app.py.
