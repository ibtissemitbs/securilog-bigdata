# SecuriLog · Classification des authentifications

[Modèles V1](v1/) · [Modèles V2](v2/) · [Scores](comparison/scores.csv) · [Rapport HTML à télécharger](comparison/rapport.html) · [Contrôle Windows](comparison/controle_windows.json)

Le rapport HTML a été adapté aux nouveaux liens. Son empreinte historique reste celle du rapport original.

## Protocole

Le lot `f9900e134dd86712` contient 100 séquences simulées, dont 50 anomalies. Les volumes habituels sont inspirés de 53 fenêtres historiques. Les arbres apprennent sur les simulations. La cible est le comportement de la minute observée.

| Version | Variables | F1 simulé au palier 100 % | Sessions contrôlées correctes |
|---|---|---|---|
| V1 | Tentatives et échecs | 81,25 % | 2/3 |
| V2 | Huit variables incluant cinq minutes de contexte | 100 % | 3/3 |

Les cinq plis de validation regroupent les profils V2 identiques. Des profils V1 identiques peuvent apparaître dans plusieurs plis. Les scores agrègent les prédictions hors pli. Chaque fichier joblib correspond à un réentraînement sur tout le palier.

V1 a signalé à tort une erreur occasionnelle. Trois sessions consécutives avec contexte partagé ne suffisent pas à établir la performance réelle. Les sept minutes historiques sont sans référence indépendante. Les 18 minutes du test final restent réservées.

## Traçabilité

Expérience `20261211T220814Z-09b3fa8b` et évaluation `20261211T221153Z-57181820`. Le manifeste original référence les noms avant classement en dossiers v1 et v2. Avant de charger un modèle de confiance, comparer son empreinte à celle du manifeste. Utiliser scikit-learn 1.7.2.

Les scripts dans `scripts/` suivent cet ordre de traitement.

1. sessions_ml_securilog.py et historique_securilog.py
2. preparer_v1_v2.py puis generer_synthetique_securilog.py
3. entrainer_securilog.py puis evaluer_reel_securilog.py
4. espace_auth.py pour le suivi local si installé

Les scripts utilisés lors de l’expérience conservent les identifiants des lots locaux. La reproduction complète nécessite les données privées et les sorties locales correspondantes. Les résultats archivés sont consultables sans ces données. Les commits documentent l’archivage des expériences déjà réalisées.
