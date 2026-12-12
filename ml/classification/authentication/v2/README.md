# V2 · Arbre de décision

[Configuration](config.yaml) · [Entraînement](train.py) · [Métriques](results/metrics.csv)

## Palier 100 % · validation croisée sur simulations

| Réel / prédit | Normal | Anomalie |
|---|---:|---:|
| Normal | 50 | 0 |
| Anomalie | 0 | 50 |

![Arbre du palier 100 %](results/arbre.svg)

0 = normale, 1 = anomalie simulée. Les fichiers TXT décrivent les décisions apprises. Les fichiers joblib sont binaires.

`python3 ml/classification/authentication/v2/train.py`

Variables utilisées

- tentatives
- echecs
- succes
- taux_echec
- echecs_max_10s
- echecs_5min
- succes_5min
- minutes_actives_5min

| Palier | Modèle | Règles | SHA-256 |
|---|---|---|---|
| 10 % | [v2-010](models/v2-010.joblib) | [Lire](results/decision_rules/v2-010.txt) | ebcc61f6bd8aa8c611c0ecfc6dfe156c51365f489c504235206fcdc17e748c1a |
| 20 % | [v2-020](models/v2-020.joblib) | [Lire](results/decision_rules/v2-020.txt) | 591b7cb09be7f431dba5c460c947d51770facf9eb49828e87f16d5f4c8087d3b |
| 30 % | [v2-030](models/v2-030.joblib) | [Lire](results/decision_rules/v2-030.txt) | 80f0337378eac7e5f0a3f44b8cf372464c745140461a6ab7164ece01f3c73156 |
| 40 % | [v2-040](models/v2-040.joblib) | [Lire](results/decision_rules/v2-040.txt) | 906da16d75eced1999145c94158708f8952d241baada20663b641c7b7229dc53 |
| 50 % | [v2-050](models/v2-050.joblib) | [Lire](results/decision_rules/v2-050.txt) | 62be5068d39c1837a024fc0a0db9dc765efe5b8418d29c7d8c648fbc1cd07a2c |
| 60 % | [v2-060](models/v2-060.joblib) | [Lire](results/decision_rules/v2-060.txt) | 26e5e58032942ad28ec034588b20de5f8b793bab2aaa20050d1c8982334b144d |
| 70 % | [v2-070](models/v2-070.joblib) | [Lire](results/decision_rules/v2-070.txt) | c66e1afa01992b13b2b26bc0a543b680c21b7bc34ed502de61bbcee9015b3e87 |
| 80 % | [v2-080](models/v2-080.joblib) | [Lire](results/decision_rules/v2-080.txt) | 68ce91e65fbaec9239a53fe34b46b244ee4f6e7ef6210a840ae17ab07cb01497 |
| 90 % | [v2-090](models/v2-090.joblib) | [Lire](results/decision_rules/v2-090.txt) | 02ae102551f79174963bd65e4de9177a322c264e0910a3bfbf2c99fa5e3c0708 |
| 100 % | [v2-100](models/v2-100.joblib) | [Lire](results/decision_rules/v2-100.txt) | f244c9eb5e488ea5706fa78ff79a293e360c14d4aada3ae9b6328ab0594d63aa |
