# SecuriLog · intégration et livraison

Les push sur main et ci/** ainsi que les demandes de fusion vers main lancent les contrôles. Les résultats restent dans Actions pour chaque commit. Pour une démonstration, ouvrir le job controles puis la vérification HTTP du job image.

## Contrôles locaux

Depuis la racine, dans un environnement Python 3.12 dédié avec les dépendances de webapp/requirements.txt :

```bash
bash scripts/securilog_kafka.sh config --quiet
PYTHONPATH=webapp python3 -m unittest discover -s tests -p test_securilog_ci.py -v
docker build -t securilog-ci -f webapp/Dockerfile.cloud webapp
```

Les empreintes des 20 arbres et la cohérence des F1 simulés sont vérifiées sans désérialisation. Une réussite ne démontre aucune performance en production. Les tests HTTP valident la disponibilité du processus et de la page ML. Les services de données restent hors du périmètre.

## Livraison

Après fusion, ouvrir Actions → SecuriLog CI et livraison → Run workflow. Sur main, cocher publier uniquement pour envoyer l’image testée vers GHCR. Le tag correspond au SHA Git. Les droits Packages doivent autoriser cette opération. Aucun secret Google Cloud requis.

## Préparation Google Cloud

L’image Web écoute sur PORT et fonctionne sans historique privé. Elle exclut les trois fichiers ML locaux. Les analyses nécessitant ces fichiers restent indisponibles. Le Dockerfile local est conservé. Avant déploiement, prévoir la connectivité privée des services, les paramètres Redis, les modèles autorisés, le remplacement du partage local /ingest, la persistance, le contrôle des accès et les limites de coût. Ne pas exposer la WebApp publiquement en l’état.
