# SecuriLog • Supervision locale
Depuis la racine, lancer bash monitoring/start.sh après le démarrage de SecuriLog.
Arrêter uniquement la supervision avec bash monitoring/start.sh stop.
Tests hors réseau avec python3 -m unittest discover -s monitoring.
Le mot de passe initial reste dans ~/.config/securilog/grafana-password. Le conserver avec le volume Grafana.
Le réseau externe est celui du projet Compose securilog. Seule la sonde y est raccordée.
Prometheus conserve sept jours de mesures et évalue deux règles visibles sur http://localhost:19090/alerts après une minute de panne continue. Aucune notification externe.
Grafana http://localhost:13000/d/sl-live/securilog présente chaque contrôle toutes les 30 secondes.
Les ports TCP MongoDB, Redis, Logstash, Kafka et Kibana indiquent uniquement une connexion possible.
Un port interne indisponible peut aussi indiquer une interface désactivée. Les trois contrôles HTTP vérifient /health, /api/alertes et le comptage Elasticsearch.
Les volumes utilisent @timestamp sur cinq minutes, donc importer un fichier ancien ne fait pas monter le compteur.
Les alertes proviennent des règles de l’application. Elles ne mesurent ni les prédictions ML ni leur précision.
La durée mesure les requêtes de la sonde. Les journaux et identifiants ne sont pas exportés.
