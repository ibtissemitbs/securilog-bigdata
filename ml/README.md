# SecuriLog · Expériences ML

| Série | Versions à comparer | Évaluation |
|---|---|---|
| [Authentification](classification/authentication/) | [V1](classification/authentication/v1/) · [V2](classification/authentication/v2/) | F1 sur simulations et trois sessions contrôlées |
| Système | [V1](anomaly_detection/system/v1/) · [V2](anomaly_detection/system/v2/) · [V3](anomaly_detection/system/v3/) | Alertes sur 65 fenêtres |
| Application | [V1](anomaly_detection/application/v1/) · [V2](anomaly_detection/application/v2/) · [V3](anomaly_detection/application/v3/) | Alertes sur 69 fenêtres |

Ouvrir les fichiers **config.yaml** côte à côte. Les versions changent les variables. Les dix paliers de chaque version changent le volume d’apprentissage. Les hyperparamètres restent fixes dans chaque série.

Les scripts train.py utilisent le [code partagé](common/). Les configurations utilisent la syntaxe JSON compatible YAML 1.2 pour éviter une dépendance supplémentaire. Lancer depuis la racine avec Python 3.12 et les données locales. Les scripts historiques dans scripts/ restent disponibles pour la traçabilité. Les archives ne sont jamais remplacées par un nouvel entraînement.

Le [rapport de classification](classification/authentication/comparison/) distingue simulation et contrôle Windows. Les [expériences non supervisées](anomaly_detection/) gardent les modèles et prédictions sur le poste car ils peuvent inclure un historique local.
