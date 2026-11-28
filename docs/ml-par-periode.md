# Analyse ML par periode

Dans Vue d ensemble, ouvrir ML - Analyse par periode, choisir debut/fin en UTC et cliquer Analyser cette periode. Le modele existant est applique aux fenetres completes ; il n est pas reentraine et son seuil de calibration reste fixe. Les nouveaux logs enregistres dans Elasticsearch peuvent ainsi etre evalues. Pas de lancement automatique : un nouveau clic est necessaire pour recalculer.

## Donnees et calcul

API GET /api/ml/modele : metadonnees. GET /api/ml/periode?debut=<ISO avec fuseau>&fin=<ISO avec fuseau> : lecture Elasticsearch uniquement sur windows_real, poste du modele et services windows-system/windows-application. PIT + search_after, refus des reponses partielles, verification du nombre exact lu et fermeture du PIT. Limites : 7 jours, 40 000 documents, budget de lecture 18 secondes. Une analyse a la fois par processus web. Si une limite est atteinte, aucun score partiel n est renvoye.

La borne debut est arrondie au prochain multiple de 5 minutes, la fin au precedent. La fenetre en cours n est jamais analysee. Debut inclus, fin exclue. Les doublons sont exclus par poste/service/event_id, ou winlog.channel/record_id/timestamp comme dans la preparation initiale. Documents sans identite/date/poste/niveau utilisable exclus et comptes. Les compteurs utilises sont systeme_evenements, application_evenements, erreurs_systeme_application (error/critical). Pas de DNS ou d authentification.

Les fenetres sans les deux sources sont non analysees, pas normales. Une fenetre avec les deux sources peut encore avoir une collecte incomplete. Aucun zero ajoute pour combler les trous. L acquisition peut etre interrompue ou retardee ; verifier les collecteurs. Les regles de source et les compteurs sont ceux du premier modele ; les anciennes frontieres globales premiere/derniere observation ne sont pas appliquees aux nouvelles dates.

Les dates qui precedent la fin de calibration sont indiquees comme recoupant la reference : leurs scores ne constituent pas une validation independante. Aucun taux de precision/recall sans annotations. Le score n est pas une probabilite ; une activite legitime peut etre signalee et un incident peut rester sous le seuil.

## Modele et installation

Le modele.joblib produit par votre propre entrainement local est copie vers webapp/ml_modele.joblib, avec une empreinte dans ml_reference.json. Ne fournir que votre modele de confiance. Il est charge dans WebApp avec scikit-learn 1.7.2 apres verification d empreinte. Un cache en memoire evite les rechargements. Les fichiers du modele sont ignores par Git. Le Dockerfile copie les fichiers dans /app ; le contexte attendu est ./webapp. Les autres projets Docker ne sont pas touches.

Reconstruire webapp avec les deux fichiers Compose habituels. Au premier build, la dependance scikit-learn est installee. Les sorties sont affichees dans le dialogue, sans ecriture Elasticsearch/Mongo/Redis et sans historique persistant des requetes ML. Les liens Système/Application ouvrent la journee, pas la fenetre exacte ni le poste : verifier horaires et poste dans les details.

La cloche conserve sa regle des echecs d authentification ; les resultats de selection ne la font pas clignoter. L ancien instantane historique reste accessible a /api/ml/historique, mais le bandeau utilise desormais la selection. Pour remplacer le modele, relancer cet installateur avec un nouveau dossier compatible et reconstruire webapp ; ne pas reentrainer sur chaque recherche.
