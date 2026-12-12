# Détection sur les journaux Windows

[Préparation](preprocessing/etiqueter_systeme_application.py) · [Calcul des variables](../common/detection.py)

Chaque fenêtre active dure cinq minutes. V1 compte les événements, V2 ajoute le taux et les répétitions des erreurs, V3 ajoute les sources et le contexte historique. Validation chronologique fixe, test réservé. Les suggestions ne servent pas à entraîner les forêts.

| Canal | Entraînement | Validation | Alertes V1 / V2 / V3 à 100 % |
|---|---:|---:|---|
| Système | 512 | 65 | 18 / 15 / 17 |
| Application | 646 | 69 | 19 / 18 / 11 |
