# SecuriLog — Centralisation et analyse des logs

SecuriLog est une plateforme Big Data de collecte, de centralisation, de recherche et de visualisation des événements d’un poste Windows. Elle associe une chaîne d’ingestion avec **Kafka, Logstash et Elasticsearch**, une application web Flask, des tableaux de bord Kibana et une extension de détection d’activités atypiques par Machine Learning.

**Réalisé par Ibtissem Moussa — ITBS Nabeul, spécialité Business Intelligence.**

## Objectifs

- Centraliser des logs d’authentification, de système, d’applications et de DNS.
- Découpler la collecte du traitement grâce à Kafka.
- Rechercher les événements et consulter leur contenu depuis une interface unique.
- Visualiser les volumes, les résultats et les niveaux de gravité.
- Signaler les échecs d’authentification répétés et aider à examiner les périodes atypiques.

## Architecture et pipeline complet

### Collecte continue Windows

```mermaid
flowchart TD
    W["Journaux Windows : authentification, système, applications, DNS"] --> C["Collecteurs PowerShell"]
    C --> F["Fichiers JSONL locaux"]
    F --> P["Producteur Python"]
    P --> K["Kafka — topic securilog-windows"]
    K --> L["Logstash — entrée Kafka"]
    L --> E["Elasticsearch"]
    E --> A["Interface SecuriLog"]
    E --> B["Kibana"]
    E --> M["Analyse ML par période"]
```

Les collecteurs écrivent les événements dans quatre fichiers JSONL. Le producteur suit les nouvelles lignes et les publie dans Kafka. Logstash consomme le topic, valide le contrat minimal de provenance et transmet les événements à Elasticsearch, dans les index `securilog-test-*`.

L’application et Kibana consultent les événements indexés. L’analyse ML à la demande lit également Elasticsearch : elle ne consomme pas directement Kafka.

### Import de fichiers

Un second circuit permet d’importer des logs depuis l’application : prévisualisation, validation, dépôt dans le volume partagé `/ingest`, lecture par le pipeline Logstash des imports, puis indexation dans Elasticsearch.

**Les imports manuels ne passent pas par Kafka dans cette version.** MongoDB conserve les métadonnées et l’historique des imports ; Redis sert de cache applicatif.

## Sources de données

| Source | Service | Informations exploitées |
|---|---|---|
| Authentification Windows | `windows` | Connexions réussies et échouées, poste et informations disponibles dans le journal |
| Journal Système | `windows-system` | Événements des composants et services Windows |
| Journal Application | `windows-application` | Événements et erreurs des applications |
| Client DNS Windows | `windows-dns` | Domaines demandés, types DNS, réponses IP disponibles et résultat de résolution |
| Fichiers importés | Selon le fichier | Événements validés par le parcours d’import |

Les demandes DNS ne constituent pas un historique complet de navigation : elles peuvent provenir d’applications en arrière-plan. Une demande ne prouve pas une visite et certaines résolutions peuvent échapper à cette collecte.

## Fonctionnalités de l’application

- **Vue d’ensemble** : indicateurs, répartition par service, gravité et activité.
- **Importer des logs** : prévisualisation et validation des fichiers.
- **Tous les logs** : recherche, filtres, détail d’un événement et export CSV.
- **Activité DNS** : domaines demandés, IP retournées, type d’adresse, résultat et poste.
- **Fichiers importés** : suivi des imports.
- **Analyses Kibana** : consultation du tableau de bord intégré.
- **Indicateur d’alerte** : cloche avec signal visuel rouge lorsque la règle d’échecs d’authentification est satisfaite.
- **Analyse ML par période** : sélection d’une période UTC et examen des fenêtres admissibles avec le modèle existant.

## Rôle de Kafka

Kafka sert de tampon persistant entre la collecte et Logstash. Il permet de poursuivre la publication pendant une interruption temporaire de Logstash, puis de reprendre la consommation des messages encore disponibles.

| Paramètre | Configuration |
|---|---|
| Image | Apache Kafka 3.9.1 |
| Mode | KRaft, sans ZooKeeper |
| Topic | `securilog-windows` |
| Partitions | 3 |
| Réplication | 1, démonstration locale avec un seul broker |
| Groupe de consommateurs | `securilog-logstash-windows` |
| Conservation | 72 heures ou environ 512 Mio par partition, selon la première limite atteinte et la suppression par segments |

Le producteur mémorise sa position après acquittement de Kafka. Logstash utilise une file persistante et un identifiant Elasticsearch déterministe limite les doublons des nouveaux événements lors des reprises. Cette configuration ne garantit pas une livraison « exactly once » de bout en bout ni une haute disponibilité.

Les détails et la procédure de bascule sont dans [Kafka et streaming](docs/kafka-streaming.md).

## Machine Learning : activités atypiques

Le premier modèle analyse des fenêtres complètes de **5 minutes**, sur un poste, avec trois variables : volume Système, volume Application et nombre d’événements de niveau erreur ou critique dans ces deux sources. DNS et authentification sont exclus de ce premier périmètre.

Deux méthodes sont comparées hors ligne :

- **Isolation Forest** : repérage des observations faciles à isoler.
- **Local Outlier Factor (LOF)** : comparaison de la densité d’une observation à celle de ses voisines, après préparation `log1p + RobustScaler`.

Le protocole utilise un découpage chronologique commun : apprentissage, calibration du seuil et test. Les scores et seuils ont des échelles propres à chaque méthode.

Dans l’essai initial, sur **41 périodes de test**, Isolation Forest signale **0 période** et LOF **1 période**. Sur quatre scénarios synthétiques, ils signalent respectivement trois et quatre scénarios. Ces résultats décrivent des signalements, pas des incidents confirmés ni un taux de précision.

Le modèle utilisé dans l’interface reste Isolation Forest ; LOF est un candidat comparé hors ligne. Une validation humaine des périodes est nécessaire pour évaluer les fausses alertes et les incidents manqués. Les absences de collecte ne sont pas remplacées par une activité normale.

L’analyse d’une période sélectionnée applique le modèle et son seuil existants, sans réentraînement. La cloche d’alerte conserve une règle distincte : cinq échecs d’authentification Windows réels et distincts par poste en cinq minutes.

Voir [le premier modèle](docs/premier-modele-ml.md), [l’analyse par période](docs/ml-par-periode.md) et [la comparaison des modèles](docs/comparaison-modeles-ml.md).

## Technologies

| Technologie | Rôle |
|---|---|
| PowerShell | Collecte des journaux Windows |
| Python / confluent-kafka | Publication des nouvelles lignes JSONL dans Kafka |
| Apache Kafka 3.9.1 | Transport et conservation temporaire du flux |
| Logstash 8.19.0 | Consommation Kafka et ingestion des imports |
| Elasticsearch 8.19.0 | Indexation et recherche |
| Kibana 8.19.0 | Exploration et tableaux de bord |
| Flask / Gunicorn | Application web et API |
| MongoDB 7.0 | Métadonnées des imports |
| Redis 7.2 | Cache applicatif |
| scikit-learn | Isolation Forest et LOF |
| Docker Compose | Exécution des services locaux |

## Exécution locale

### Prérequis

- Git, Docker et Docker Compose.
- Pour les collecteurs Windows : PowerShell et accès aux journaux concernés ; activation du journal DNS avec les droits nécessaires.
- Sur Windows : Docker Desktop démarré et intégré à Ubuntu WSL 2.
- Python et un environnement virtuel pour les scripts ML.

```bash
git clone https://github.com/ibtissemitbs/securilog-bigdata.git
cd securilog-bigdata
```

### Préparation d’une nouvelle installation

Le dépôt contient le code et les configurations, mais pas les logs réels, les checkpoints Docker ni les fichiers ML privés.

Le Dockerfile de l’application attend notamment `webapp/ml_historique.json`, `webapp/ml_reference.json` et `webapp/ml_modele.joblib`. Ils doivent être produits et publiés localement avant la construction de l’image actuelle. Un simple clonage ne fournit donc pas une instance ML prête à construire. Consulter les documents [préparation ML](docs/preparation-ml.md), [publication historique](docs/ml-dashboard.md) et [analyse par période](docs/ml-par-periode.md).

La première activation Kafka nécessite aussi l’initialisation du checkpoint du producteur. Pour une installation avec collecte directe déjà active, suivre la procédure documentée et mettre les trois collecteurs en pause avant :

```bash
bash scripts/activer_kafka_securilog.sh --collecteurs-en-pause
```

Le script contrôle la frontière des fichiers avant la bascule. Il ne republie pas automatiquement l’historique déjà indexé dans Kafka. Relancer ensuite les collecteurs.

### Démarrages suivants, après activation Kafka

Exécuter depuis **Ubuntu / WSL**, à la racine du dépôt :

```bash
bash scripts/securilog_kafka.sh up -d
bash scripts/securilog_kafka.sh ps
bash scripts/verifier_kafka_securilog.sh
```

Le raccourci utilise les trois fichiers : `compose.yaml`, `compose.windows-live.yaml` et `compose.kafka.yaml`. Utiliser ce raccourci pour conserver la configuration Kafka active.

Les collecteurs PowerShell sont des processus Windows distincts : démarrer les conteneurs ne les relance pas.

### Accès

| Interface | Adresse |
|---|---|
| SecuriLog | http://localhost:8000 |
| API et documentation | http://localhost:8000/docs |
| Santé de l’application | http://localhost:8000/health |
| Kibana | http://localhost:5601 |
| Elasticsearch | http://localhost:9200 |

Kafka, MongoDB et Redis communiquent sur le réseau Docker. La configuration est destinée à une démonstration locale ; l’authentification Elasticsearch est désactivée.

### Arrêt et maintenance

```bash
# Arrêter les services en conservant les volumes
bash scripts/securilog_kafka.sh stop

# Consulter les journaux d’ingestion
bash scripts/securilog_kafka.sh logs --tail=80 logstash producteur-windows

# Reconstruire uniquement l’application après une modification
bash scripts/securilog_kafka.sh up -d --build --no-deps webapp
```

Ne pas supprimer les volumes persistants : ils contiennent notamment les événements indexés, les données Kafka et les positions de reprise.

## Démonstration du passage par Kafka

1. Laisser Kafka, le producteur et le collecteur DNS actifs.
2. Relever les offsets avec `bash scripts/verifier_kafka_securilog.sh`.
3. Arrêter uniquement Logstash :
   `bash scripts/securilog_kafka.sh stop -t 120 logstash`.
4. Générer des demandes dans **PowerShell Windows** avec `Resolve-DnsName google.com -Type A -DnsOnly`.
5. Vérifier que les positions de fin Kafka augmentent et que des messages attendent leur consommation.
6. Redémarrer Logstash : `bash scripts/securilog_kafka.sh start logstash`.
7. Vérifier le retour du retard à zéro, puis la présence du dernier événement dans Elasticsearch et dans SecuriLog.

Un `LAG = 0` indique le rattrapage de la consommation ; il faut aussi contrôler l’indexation. Le diagnostic `dernier_evenement_visible_es: true` vérifie la présence du dernier événement acquitté par le producteur, sans prouver à lui seul l’exhaustivité du flux.

## Fichiers principaux

| Chemin | Contenu |
|---|---|
| `compose.kafka.yaml` | Kafka, création du topic, producteur et montage des pipelines |
| `kafka/producteur/producteur.py` | Publication avec acquittement et checkpoint |
| `logstash/kafka/windows/windows.conf` | Entrée Kafka et sortie Elasticsearch |
| `logstash/kafka/imports/logstash.conf` | Pipeline des imports manuels |
| `logstash/kafka/pipelines.yml` | Déclaration des deux pipelines |
| `scripts/collecter_windows_dns.ps1` | Collecte DNS Windows |
| `scripts/preparer_donnees_ml.py` | Préparation des fenêtres ML |
| `scripts/entrainer_ml_securilog.py` | Apprentissage et calibration du modèle initial |
| `scripts/comparer_algorithmes_ml.py` | Comparaison Isolation Forest / LOF |
| `webapp/app.py` | Interface et API |
| `webapp/securilog_ml_periode.py` | Analyse ML d’une période sélectionnée |

## Documentation

- [Collecte DNS](docs/collecte-dns.md)
- [Kafka et streaming](docs/kafka-streaming.md)
- [Alertes visuelles](docs/alertes.md)
- [Préparation des données ML](docs/preparation-ml.md)
- [Premier modèle ML](docs/premier-modele-ml.md)
- [Analyse ML par période](docs/ml-par-periode.md)
- [Comparaison Isolation Forest et LOF](docs/comparaison-modeles-ml.md)
- [Tests contrôlés ML](docs/test-controle-ml.md)



## Machine Learning

[Classification des authentifications, versions V1 et V2 et mesures](ml/authentification/)
