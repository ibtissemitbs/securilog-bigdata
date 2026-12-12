# V1 · Arbre de décision

[Configuration](config.yaml) · [Entraînement](train.py) · [Métriques](results/metrics.csv)

## Palier 100 % · validation croisée sur simulations

| Réel / prédit | Normal | Anomalie |
|---|---:|---:|
| Normal | 43 | 7 |
| Anomalie | 11 | 39 |

![Arbre du palier 100 %](results/arbre.svg)

0 = normale, 1 = anomalie simulée. Les fichiers TXT décrivent les décisions apprises. Les fichiers joblib sont binaires.

`python3 ml/classification/authentication/v1/train.py`

Variables utilisées

- tentatives
- echecs

| Palier | Modèle | Règles | SHA-256 |
|---|---|---|---|
| 10 % | [v1-010](models/v1-010.joblib) | [Lire](results/decision_rules/v1-010.txt) | 663a07cde38487b08221f27f731bf8922520e82609fe5746b2b1a0345607fbd2 |
| 20 % | [v1-020](models/v1-020.joblib) | [Lire](results/decision_rules/v1-020.txt) | b9ec7acb45d5050d73a8252a8a5c40ff96b4f3eecf2f6b76ca130cba8ce2d2d6 |
| 30 % | [v1-030](models/v1-030.joblib) | [Lire](results/decision_rules/v1-030.txt) | 4a575492e14416d511df7e7e0e3afdb30abbd081500bd391073dc84034147fef |
| 40 % | [v1-040](models/v1-040.joblib) | [Lire](results/decision_rules/v1-040.txt) | 406bf4cec7210d4fe48d7e7dbf77b85ac349421a2e3bca02b023c60281591151 |
| 50 % | [v1-050](models/v1-050.joblib) | [Lire](results/decision_rules/v1-050.txt) | ee0d9785b0ea44f070e888e6bd38fcd036ecf4128643cf0dabd156fa526c38b7 |
| 60 % | [v1-060](models/v1-060.joblib) | [Lire](results/decision_rules/v1-060.txt) | 8567b84022877933292c8cb1b5992c21c086a65f53f07a07adb9831220f854ca |
| 70 % | [v1-070](models/v1-070.joblib) | [Lire](results/decision_rules/v1-070.txt) | a70b9cdbaf5855e777ea38b892fa26523621d315cf545e3bb5d34c774251f35c |
| 80 % | [v1-080](models/v1-080.joblib) | [Lire](results/decision_rules/v1-080.txt) | a43e57c5256283dd32e435b48bb7247ccb7203ba4090a58c7f467b1ad2d0f29d |
| 90 % | [v1-090](models/v1-090.joblib) | [Lire](results/decision_rules/v1-090.txt) | 096473a90d956dfdb15b128a800fb4e3ddd6a1658ab841d0cf303f10bdcd0401 |
| 100 % | [v1-100](models/v1-100.joblib) | [Lire](results/decision_rules/v1-100.txt) | c39a49655717264f481fe6c5b72461a551496a16792e63cb2ca4ffe28358a9d1 |
