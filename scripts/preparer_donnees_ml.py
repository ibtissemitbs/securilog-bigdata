#!/usr/bin/env python3
"""Prepare les mesures ML a partir des logs Windows reels, sans ecriture dans Elasticsearch."""
import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone, timedelta
from hashlib import sha256
import json
from pathlib import Path
from urllib.error import URLError, HTTPError
from urllib.request import Request, urlopen

SERVICES = ("windows", "windows-system", "windows-application", "windows-dns")
COLONNES = (
    "debut_utc", "fin_utc", "poste", "evenements",
    "auth_succes", "auth_echecs", "auth_autres", "taux_echec_auth",
    "systeme_evenements", "application_evenements", "erreurs_systeme_application",
    "dns_evenements", "dns_resolutions_echouees", "dns_domaines_distincts",
    "dns_demandes_techniques", "sources_observees",
)
AVERTISSEMENTS = [
    "Les lignes representent uniquement les fenetres avec au moins un evenement observe.",
    "Un compteur nul ne prouve pas que le collecteur correspondant fonctionnait.",
    "Les trous de collecte ne sont pas transformes en activite normale.",
    "Les fenetres partielles au debut/fin de chaque source demandent une verification avant entrainement.",
    "Succes/echec est le resultat d'une operation, pas une etiquette normal/attaque.",
    "Aucun modele n'est entraine pendant cette preparation.",
]

class ClientES:
    def __init__(self, url):
        self.url = url.rstrip("/")
    def appel(self, chemin, corps=None, methode="POST"):
        donnees = None if corps is None else json.dumps(corps).encode("utf-8")
        req = Request(self.url + chemin, data=donnees,
                      headers={"Content-Type":"application/json"}, method=methode)
        with urlopen(req, timeout=20) as reponse:
            return json.load(reponse)
    def documents(self):
        pit = None
        try:
            ouverture = self.appel("/securilog-test-*/_pit?keep_alive=2m&allow_partial_search_results=false")
            pit = ouverture["id"]
            if ouverture.get("_shards", {}).get("failed", 0):
                raise ValueError("Ouverture partielle de l'instantane Elasticsearch.")
            origine = {"bool":{"should":[
                {"term":{"data_origin":"windows_real"}},
                {"term":{"data_origin.keyword":"windows_real"}},
            ],"minimum_should_match":1}}
            apres = None
            total = None
            lus = 0
            while True:
                requete = {
                    "pit":{"id":pit,"keep_alive":"2m"},
                    "size":1000, "sort":[{"_shard_doc":"asc"}],
                    "track_total_hits": total is None,
                    "_source":["@timestamp","event_id","data_origin","service","host",
                               "event.code","event.outcome","log.level","dns","winlog.record_id","winlog.channel"],
                    "query":origine,
                }
                if apres is not None:
                    requete["search_after"] = apres
                data = self.appel("/_search?allow_partial_search_results=false", requete)
                pit = data.get("pit_id", pit)
                if data["timed_out"] or data["_shards"]["failed"]:
                    raise ValueError("Resultats Elasticsearch incomplets : preparation annulee.")
                hits = data["hits"]["hits"]
                if total is None:
                    total = int(data["hits"]["total"]["value"])
                    if data["hits"]["total"].get("relation") != "eq":
                        raise ValueError("Nombre total de documents non exact.")
                    print("Documents Windows reels a examiner :", total, flush=True)
                if not hits:
                    if lus != total:
                        raise ValueError("Lecture incomplete : le total lu differe du total annonce.")
                    break
                for hit in hits:
                    if not isinstance(hit.get("_source"), dict):
                        raise ValueError("Un document ne contient pas de source exploitable.")
                    lus += 1
                    yield hit["_source"]
                nouveau = hits[-1]["sort"]
                if nouveau == apres:
                    raise ValueError("La pagination Elasticsearch n'avance plus.")
                apres = nouveau
                if lus and lus % 10000 == 0:
                    print("Documents lus :", lus, flush=True)
        finally:
            if pit:
                try:
                    self.appel("/_pit", {"id":pit}, "DELETE")
                except (URLError, ValueError, KeyError, OSError):
                    print("Note : fermeture de l'instantane non confirmee ; il expirera automatiquement.")

def lire_date(valeur):
    date = datetime.fromisoformat(str(valeur).replace("Z","+00:00"))
    if date.tzinfo is None:
        raise ValueError("Date sans fuseau")
    return date.astimezone(timezone.utc)

def fenetre(date):
    return date.replace(minute=(date.minute//5)*5, second=0, microsecond=0)

def domaine_technique(nom):
    nom = str(nom or "").strip().lower().rstrip(".")
    return (not nom or "." not in nom or "_" in nom
            or nom.endswith((".localhost",".local",".lan",".home",".internal",".arpa")))

def analyser(documents, instant=None):
    instant = instant or datetime.now(timezone.utc)
    stats = Counter()
    vus = set()
    groupes = {}
    services = {}
    for doc in documents:
        stats["documents_lus"] += 1
        if doc.get("data_origin") != "windows_real":
            stats["hors_origine_reelle"] += 1
            continue
        service = doc.get("service")
        if service not in SERVICES:
            stats["service_non_pris_en_charge"] += 1
            continue
        try:
            date = lire_date(doc["@timestamp"])
            poste = str((doc.get("host") or {}).get("name") or "").strip()
            if not poste:
                raise ValueError("Poste absent")
            identifiant = str(doc.get("event_id") or "").strip()
            if not identifiant:
                w = doc.get("winlog") or {}
                record = int(w.get("record_id",0))
                if record <= 0:
                    raise ValueError("Identifiant absent")
                identifiant = str(w.get("channel") or service)+":"+str(record)+":"+str(doc["@timestamp"])
        except (ValueError, TypeError, KeyError, AttributeError):
            stats["documents_inexploitables"] += 1
            continue
        if date > instant:
            stats["dates_futures_exclues"] += 1
            continue
        cle = (poste.casefold(), service, identifiant)
        if cle in vus:
            stats["doublons_exclus"] += 1
            continue
        vus.add(cle)
        stats["evenements_distincts"] += 1
        detail = services.setdefault((poste.casefold(),service), {"poste":poste,"service":service,"nombre":0,"premier":date,"dernier":date})
        detail["nombre"] += 1
        detail["premier"] = min(detail["premier"],date)
        detail["dernier"] = max(detail["dernier"],date)
        debut = fenetre(date)
        if debut + timedelta(minutes=5) > instant:
            stats["evenements_fenetre_en_cours_exclus"] += 1
            continue
        g = groupes.setdefault((poste.casefold(),debut), {
            "poste":poste,"debut":debut,"compteurs":Counter(),"sources":set(),"domaines":set(),
        })
        c = g["compteurs"]
        c["evenements"] += 1
        g["sources"].add(service)
        event = doc.get("event") or {}
        if service == "windows":
            outcome = event.get("outcome")
            if outcome == "success": c["auth_succes"] += 1
            elif outcome == "failure": c["auth_echecs"] += 1
            else: c["auth_autres"] += 1
        elif service in ("windows-system","windows-application"):
            c["systeme_evenements" if service=="windows-system" else "application_evenements"] += 1
            if (doc.get("log") or {}).get("level") in ("error","critical"):
                c["erreurs_systeme_application"] += 1
        elif service == "windows-dns":
            dns = doc.get("dns") or {}
            c["dns_evenements"] += 1
            if dns.get("resolution_outcome") == "failure":
                c["dns_resolutions_echouees"] += 1
            nom = str((dns.get("question") or {}).get("name") or "").strip().lower().rstrip(".")
            if domaine_technique(nom):
                c["dns_demandes_techniques"] += 1
            else:
                g["domaines"].add(nom)
    lignes = []
    par_poste = defaultdict(list)
    for (_,debut),g in sorted(groupes.items(),key=lambda item:(item[0][1],item[0][0])):
        c = g["compteurs"]
        ligne = {nom:c[nom] for nom in COLONNES}
        total_auth = c["auth_succes"] + c["auth_echecs"]
        ligne.update({
            "debut_utc":debut.isoformat(),"fin_utc":(debut+timedelta(minutes=5)).isoformat(),
            "poste":g["poste"],
            "taux_echec_auth":round(c["auth_echecs"]/total_auth,6) if total_auth else "",
            "dns_domaines_distincts":len(g["domaines"]),
            "sources_observees":";".join(sorted(g["sources"])),
        })
        lignes.append(ligne)
        par_poste[g["poste"]].append(debut)
    bilan_services = [
        {**d,"premier":d["premier"].isoformat(),"dernier":d["dernier"].isoformat()}
        for _,d in sorted(services.items())
    ]
    bilan_postes = []
    for poste, dates in sorted(par_poste.items()):
        attendues = int((max(dates)-min(dates)).total_seconds()//300)+1
        bilan_postes.append({
            "poste":poste,"premiere_fenetre":min(dates).isoformat(),
            "derniere_fenetre":max(dates).isoformat(),"fenetres_observees":len(dates),
            "fenetres_sans_evenement_non_interpretees":attendues-len(dates),
        })
    bilan = {
        "schema_version":1, "date_preparation_utc":instant.isoformat(),
        "origine":"windows_real","taille_fenetre_minutes":5,
        "statistiques":dict(stats),"nombre_fenetres":len(lignes),
        "sources_par_poste":bilan_services,"postes":bilan_postes,
        "avertissements":AVERTISSEMENTS,
    }
    return lignes,bilan

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--es-url",default="http://127.0.0.1:9200")
    args=parser.parse_args()
    racine=Path.cwd()
    if not (racine/"compose.yaml").is_file() or not (racine/"webapp/app.py").is_file():
        raise SystemExit("Lancer ce script depuis ~/securilog-bigdata dans Ubuntu/WSL.")
    instant=datetime.now(timezone.utc)
    print("Preparation ML : lecture des logs reels uniquement.",flush=True)
    try:
        lignes,bilan=analyser(ClientES(args.es_url).documents(),instant)
    except (URLError,TimeoutError,ValueError,KeyError,TypeError,OSError) as erreur:
        raise SystemExit("Preparation interrompue. Verifier Elasticsearch et transmettre ce message : "+str(erreur))
    sortie=racine/"data/ml"/("preparation-"+instant.strftime("%Y%m%d-%H%M%S-%f"))
    sortie.mkdir(parents=True,exist_ok=False)
    csv_path=sortie/"fenetres_5min.csv"
    with csv_path.open("w",encoding="utf-8-sig",newline="") as fichier:
        writer=csv.DictWriter(fichier,fieldnames=COLONNES)
        writer.writeheader()
        writer.writerows(lignes)
    bilan["csv_sha256"]=sha256(csv_path.read_bytes()).hexdigest()
    (sortie/"bilan.json").write_text(json.dumps(bilan,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print("\n=== BILAN DE PREPARATION ML ===")
    for cle,libelle in [
        ("documents_lus","Documents reels lus"),
        ("evenements_distincts","Evenements distincts"),
        ("doublons_exclus","Doublons exclus"),
        ("documents_inexploitables","Documents inexploitables"),
        ("dates_futures_exclues","Dates futures exclues"),
        ("evenements_fenetre_en_cours_exclus","Evenements de la periode encore en cours, exclus du CSV"),
    ]:
        print(libelle+":",bilan["statistiques"].get(cle,0))
    print("Periodes de 5 minutes avec activite observee :",len(lignes))
    for d in bilan["sources_par_poste"]:
        print(d["poste"],"|",d["service"],"|",d["nombre"],"evenements |",d["premier"],"->",d["dernier"])
    print("CSV :",csv_path)
    print("Rapport :",sortie/"bilan.json")
    print("Important : absence de logs ne signifie pas activite normale. Le bilan servira a choisir les periodes d'entrainement.")
if __name__=="__main__":
    main()
