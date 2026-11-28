# Test controle ML SecuriLog

## Execution dans Ubuntu / WSL

Depuis la racine du projet :

```bash
.venv-securilog-ml/bin/python scripts/tester_ml_controle_securilog.py --dossier data/ml/modele-20261126-164735-738157
```

Adapter le dossier uniquement si vous avez lance un nouvel entrainement. Le dossier doit contenir le modele produit par votre propre entrainement local, resultats.json et scores_fenetres.csv. Les donnees sources restent inchangees.

Le programme rejoue les scores pour verifier la coherence des trois fichiers. Les scenarios sont construits sur la partition d entrainement uniquement. Aucun fit, recalibrage ou appel Elasticsearch. Le modele est lu, jamais reecrit, et son empreinte est verifiee avant/apres.

Scenarios figes : temoin median ; Systeme x10 le maximum train ; Application x10 le maximum train ; 20 erreurs avec volumes au moins 20 ; pic combine des deux volumes et erreurs ; source Systeme absente hors perimetre. Les scenarios extremes sont artificiels et ne constituent pas des attaques validees. Une source absente n est pas traitee comme normale.

## Essai de reference du 26 novembre 2026

Modele reproduisant les scores du CSV utilisateur a une tolerance de 1e-12, avec scikit-learn 1.7.2. Le fichier joblib joint par l utilisateur n a pas ete charge pour cet essai : le modele de reference genere precedemment a ete utilise.

| Scenario | Score | Decision |
|---|---:|---|
| Temoin median | 0.428301 | Sous le seuil |
| Pic Systeme | 0.721612 | A examiner |
| Pic Application | 0.550940 | Sous le seuil |
| Erreurs nombreuses | 0.673701 | A examiner |
| Pics combines | 0.805656 | A examiner |
| Source absente | Non calcule | Hors perimetre |

Seuil fixe : 0.6733713447339493. Trois des quatre scenarios de stress depassent le seuil. Ce resultat n est ni une accuracy ni un recall sur des attaques. Le cas erreurs nombreuses est tres proche du seuil, sa decision peut etre sensible au choix de celui-ci. Le pic Application manque est une limite a documenter ; ne pas ajuster le seuil pour masquer ce resultat.

Le programme ecrit un nouveau dossier data/ml/test-controle-* contenant le rapport HTML, un JSON et un CSV etiquetes synthetiques. Aucune insertion de donnees dans les index, aucune activation de la cloche.

## Verification humaine des vrais logs

Deux periodes deja signalees dans scores_fenetres.csv :
- 24 novembre 2026, 07:25-07:30 UTC (entrainement), Systeme 79, Application 64, erreurs 2.
- 25 novembre 2026, 08:55-09:00 UTC (calibration), Systeme 17, Application 39, erreurs 3.

Rechercher les journaux autour de ces horaires pour determiner leur contexte. Ces compteurs ne prouvent pas la cause du score. Aucun signal sur les 41 periodes de test. En attente d annotations humaines, ne pas conclure sur la qualite de detection des attaques.
