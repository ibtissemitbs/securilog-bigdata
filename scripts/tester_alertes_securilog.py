"""Test local de la regle d'alertes : aucune ecriture dans Elasticsearch."""
from copy import deepcopy
from datetime import datetime, timezone, timedelta
import app as securilog

instant = datetime(2026, 11, 26, 12, 0, tzinfo=timezone.utc)
def log(numero, poste="PC-DEMO"):
    return {
        "@timestamp": (instant-timedelta(seconds=numero)).isoformat(),
        "event_id": "test-memoire-"+poste+"-"+str(numero),
        "data_origin": "windows_real", "service": "windows",
        "event": {"code":"4625","outcome":"failure"},
        "host":{"name":poste},
    }
def calcul(docs):
    return securilog.calculer_alertes_securilog(docs, instant)
quatre=[log(i) for i in range(1,5)]
cinq=[log(i) for i in range(1,6)]
assert calcul(quatre)["alertes"]==[]
assert calcul(cinq)["alertes"][0]["nombre"]==5
assert calcul([log(1)]*10)["alertes"]==[]
assert calcul([log(i,"PC-A") for i in range(1,4)]+[log(i,"PC-B") for i in range(1,4)])["alertes"]==[]
assert len(calcul([log(i,"PC-A") for i in range(1,6)]+[log(i,"PC-B") for i in range(1,6)])["alertes"])==2
simulation=deepcopy(cinq)
for evenement in simulation: evenement["data_origin"]="simulated"
assert calcul(simulation)["alertes"]==[]
anciens=[log(i+400) for i in range(5)]
assert calcul(anciens)["alertes"]==[]
assert calcul([log(-i) for i in range(1,6)])["alertes"]==[]
succes=deepcopy(cinq)
for evenement in succes: evenement["event"]["outcome"]="success"
assert calcul(succes)["alertes"]==[]
print("Tests OK : seuil 5, doublons exclus, postes distincts, simulation et succes exclus, fenetre de 5 minutes.")
print("Ces donnees de test sont restees en memoire : aucun faux log ni aucune alerte de test dans la base.")
