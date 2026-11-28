# SecuriLog : Kafka avant Logstash

## Installation et bascule initiale

Docker Desktop doit fonctionner. Executer l installateur depuis ~/securilog-bigdata. Il ne change pas les fichiers Compose ni les pipelines historiques : il genere un troisieme fichier Compose et des pipelines isoles.

1. Dans les trois fenetres PowerShell des collecteurs, faire Ctrl+C pour mettre la collecte en pause, sans fermer Ubuntu/Docker.
2. Dans Ubuntu / WSL :

```bash
cd ~/securilog-bigdata
bash scripts/activer_kafka_securilog.sh --collecteurs-en-pause
```

La commande construit uniquement le producteur, demarre Kafka, cree le topic, verifie la syntaxe avec la vraie image Logstash, arrete le conteneur Logstash existant, puis initialise le checkpoint apres verification de la derniere ligne de chaque fichier dans Elasticsearch. Si la verification echoue, le conteneur Logstash precedent est redemarre et aucun producteur ne doit etre lance avant resolution. Le controle des dernieres lignes est un controle de frontiere, pas une preuve d exhaustivite de tout l historique.

3. Apres le message « Kafka active », relancer les trois commandes PowerShell habituelles (auth, systeme/application, DNS). Elles restent identiques. Les fichiers JSONL restent leur destination locale.
4. Attendre les premiers nouveaux evenements puis :

```bash
bash scripts/verifier_kafka_securilog.sh
```

La sortie montre les conteneurs, les 3 partitions du topic, les offsets et le LAG du groupe Logstash, les checkpoints, la quarantaine et la visibilite dans ES du dernier evenement acquitte. `dernier_evenement_visible_es: true` est le controle de bout en bout sur cet evenement. Si false, attendre puis verifier les logs Logstash ; cela peut etre un delai ou une erreur d indexation.

## Demarrages suivants

Utiliser desormais les TROIS fichiers Compose via ce raccourci :

```bash
bash scripts/securilog_kafka.sh up -d
bash scripts/securilog_kafka.sh ps
```

Ne pas relancer Logstash uniquement avec les deux anciens fichiers : cela reactiverait l entree directe sur les JSONL et pourrait creer une double ingestion. Le raccourci reste un simple wrapper Docker Compose ; il accepte aussi logs, stop, exec, etc. Ne jamais utiliser down -v : cela supprimerait les donnees persistantes du projet.

Pour reconstruire uniquement WebApp apres une modification :

```bash
bash scripts/securilog_kafka.sh up -d --build --no-deps webapp
```

## Architecture

Collecteurs Windows -> JSONL locaux -> producteur Python -> topic Kafka securilog-windows -> pipeline Kafka Logstash -> Elasticsearch -> SecuriLog/Kibana/ML.

Les fichiers auth, systeme, application et DNS sont suivis. La lecture directe de /windows-live est absente des pipelines actives par pipelines.yml. Les imports manuels /ingest conservent leurs propres fichiers de configuration et sincedb, sur un pipeline separe. Les fichiers historiques originaux restent sur disque et dans ES ; ils ne sont pas rejoues dans Kafka lors de la bascule. Le pipeline Kafka utilise le meme patron d index que le pipeline ES actuel, de sorte que la WebApp et le ML continuent a voir les nouveaux evenements.

Le producteur ajoute securilog_ingestion.transport=kafka, id, topic, source_file et schema_version, sans changer @timestamp, event_id, service, origine, niveau, IP ou domaine. Dans SecuriLog, ouvrir le Detail d un NOUVEL evenement pour voir cette provenance.

## Persistance et garanties pratiques

- Kafka apache/kafka:3.9.1 en mode KRaft, un broker/controller de demonstration, sans ZooKeeper. Acces seulement sur le reseau Docker monitoring-net ; aucun port Kafka expose a Windows.
- Topic : 3 partitions, facteur de replication 1. Conservation configuree a 72 heures ou environ 512 Mio par partition, selon la premiere limite atteinte et la suppression par segments. Ce n est pas un archivage permanent ni une haute disponibilite.
- Volume kafka_data pour les segments Kafka et les metadonnees KRaft. Ne pas effacer ce volume ni changer CLUSTER_ID pour les memes donnees.
- Cle de partition : poste/service. L ordre est conserve dans une partition, pas globalement entre les quatre sources.
- Producteur confluent-kafka 2.8.0 avec idempotence et acks=all. Le checkpoint SQLite dans kafka_publisher_state avance seulement apres acquittement. Les interruptions peuvent provoquer des reemissions : semantique pratique au moins une fois, pas une garantie exactly-once de bout en bout.
- Chaque nouvel evenement recoit un id ES deterministe calcule avec poste, service, identite et timestamp. Un rejeu Kafka du meme evenement reecrit le meme document dans le meme index. Cela ne deduplique pas retroactivement les anciens documents ES a identifiants aleatoires.
- Logstash : groupe securilog-logstash-windows, enable_auto_commit=false, file persistante 256 Mio, checkpoint toutes les ecritures. Le commit d offset correspond a l entree dans la file, pas a l indexation ES : verifier aussi Elasticsearch.
- Les lignes incompletes attendent le prochain tour. Les lignes JSON/contrat invalides sont conservees en quarantaine SQLite, avec position et contenu, et ne sont pas envoyees au topic. Les lignes superieures a 512 Kio, troncatures ou changements d identite de fichier bloquent la lecture avec une erreur ; pas de reprise aveugle a zero ni de saut a la fin.
- Le producteur controle uniquement les quatre fichiers declares. Conserver les fichiers et le volume de checkpoint. Ne pas renommer/tronquer/supprimer les JSONL pendant cette demonstration.
- Ne pas effacer le volume Kafka tout en conservant le checkpoint producteur : des evenements acquittes ne seraient plus disponibles. Reprise apres perte de volumes : procedure explicite de reconciliation necessaire, pas de reinitialisation automatique.

## Montrer le streaming au professeur

1. Faire une requete DNS dans PowerShell Windows normal : `Resolve-DnsName google.com -Type A -DnsOnly`.
2. Voir le producteur avec `bash scripts/securilog_kafka.sh logs --tail=30 producteur-windows`.
3. Decrire le topic et le groupe avec le script de verification.
4. Ouvrir le Detail du nouvel evenement DNS dans SecuriLog et montrer securilog_ingestion.transport=kafka. La requete DNS n est pas une preuve de visite du site.

Demonstration tampon : arreter UNIQUEMENT Logstash avec `bash scripts/securilog_kafka.sh stop logstash`, laisser Kafka et les collecteurs actifs, produire quelques requetes DNS, puis redemarrer `bash scripts/securilog_kafka.sh start logstash`. Les evenements deja publies restent disponibles dans les limites de conservation. Verifier les offsets/LAG et les evenements ES apres reprise. Ne pas supprimer les volumes ou les fichiers.

## Diagnostics

```bash
bash scripts/securilog_kafka.sh logs --tail=80 kafka
bash scripts/securilog_kafka.sh logs --tail=80 logstash
bash scripts/securilog_kafka.sh logs --tail=80 producteur-windows
```

Le statut du producteur indique last_error et le nombre de lignes en quarantaine. Il ne prouve pas que tous les collecteurs fonctionnent. Ne jamais relancer bootstrap pour contourner une erreur de fichier ; les checkpoints existants sont conserves et verifies. Si la bascule initiale est annulee, corriger l erreur affichee avant de reprendre. Eviter les tests synthetiques dans le topic de vrais logs.

Ce composant ne change pas l algorithme ML : Kafka transporte les evenements. L analyse ML a la demande continue a lire Elasticsearch. Une consommation ML directe serait une extension distincte.

Sources techniques : https://github.com/apache/kafka/tree/3.9.1/docker ; https://www.elastic.co/guide/en/logstash/8.19/plugins-inputs-kafka.html ; https://docs.confluent.io/platform/current/clients/confluent-kafka-python/html/index.html
