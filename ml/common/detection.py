"""SecuriLog — expériences Isolation Forest sur fenêtres Windows actives de cinq minutes."""

import argparse, csv, hashlib, json, platform, time
from pathlib import Path
from collections import Counter, defaultdict
from datetime import datetime, timezone
import numpy as np
import joblib, sklearn
from sklearn.ensemble import IsolationForest

BASE = Path("data/ml/systeme_application")
CANAUX = ("system", "application")
VARIABLES = [
    "total",
    "erreurs",
    "avertissements",
    "taux_erreur",
    "pic_erreurs_meme_source_code",
    "sources",
    "ecart_volume_relatif",
    "rarete_moyenne",
]


def sha(data):
    return hashlib.sha256(data).hexdigest()


def verifier(condition, message):
    if not condition:
        raise SystemExit(message)


def instantane(canal, empreinte):
    """Accepte les ajouts du collecteur après la préparation, jamais une réécriture."""
    chemin = Path(f"data/windows-real/windows-{canal}-live.jsonl")
    h = hashlib.sha256()
    lignes = []
    with chemin.open("rb") as f:
        for ligne in f:
            h.update(ligne)
            lignes.append(ligne)
            if h.hexdigest() == empreinte:
                return lignes
    raise SystemExit(
        f"Instantané {canal} introuvable. Vérifier les fichiers d'origine avant de poursuivre."
    )


def charger(dossier, config):
    bilan = json.loads((dossier / "bilan.json").read_text())
    index = {}
    lots = Counter()
    with (dossier / "fenetres.csv").open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            lot = r["lot"]
            lots[lot] += 1
            if lot == "test" or r["canal"] != config["canal"]:
                continue
            cle = (r["canal"], r["debut_utc"], r["poste_pseudo"])
            verifier(cle not in index, "Doublon de fenêtre")
            index[cle] = r
    verifier(dict(lots) == bilan["fenetres"], "Effectifs différents du bilan")
    groupes = defaultdict(Counter)
    for canal in (config["canal"],):
        vus = set()
        for ligne in instantane(canal, bilan[canal + "_sha256"]):
            if not ligne.strip():
                continue
            d = json.loads(ligne.decode("utf-8-sig"))
            if (
                d["data_origin"] != "windows_real"
                or d["winlog"]["channel"].lower() != canal
            ):
                continue
            t = datetime.fromisoformat(
                d["@timestamp"].replace("Z", "+00:00")
            ).astimezone(timezone.utc)
            date = t.replace(
                minute=t.minute // 5 * 5, second=0, microsecond=0
            ).isoformat()
            poste = sha(d["host"]["name"].strip().lower().encode())[:16]
            cle = (canal, date, poste)
            ident = (poste, d["event_id"])
            if cle not in index or ident in vus:
                continue
            vus.add(ident)
            groupes[cle][
                d["event"]["provider"].strip(),
                str(d["event"]["code"]),
                d["log"]["level"].lower(),
            ] += 1
    donnees = defaultdict(list)
    for cle, r in sorted(index.items()):
        c = groupes[cle]
        erreurs = [v for k, v in c.items() if k[2] == "error"]
        mesures = [
            c.total(),
            sum(erreurs),
            sum(v for k, v in c.items() if k[2] == "warning"),
            max(erreurs, default=0),
        ]
        verifier(
            mesures
            == [
                int(r[k])
                for k in (
                    "total",
                    "erreurs",
                    "avertissements",
                    "pic_erreurs_meme_source_code",
                )
            ]
            and c,
            "Fenêtre incohérente " + str(cle),
        )
        donnees[cle[0], r["lot"]].append((cle, mesures, c))
    return donnees


def variables(lignes, historique=None):
    """V3 utilise uniquement les fenêtres antérieures du palier. Référence figée en validation."""
    apprendre = historique is None
    if apprendre:
        historique = {}
    x = []
    for (_, date, poste), (total, err, warn, pic), c in lignes:
        n, volume, freq = historique.get(poste, (0, 0, Counter()))
        ecart = abs(total - volume / n) / (1 + volume / n) if n else 0
        rarete = sum(v * np.log((1 + n) / (1 + freq[k])) for k, v in c.items()) / total
        x.append(
            [total, err, warn, err / total, pic, len({k[0] for k in c}), ecart, rarete]
        )
        if apprendre:
            freq.update(c.keys())
            historique[poste] = (n + 1, volume + total, freq)
    return np.asarray(x, dtype=float), historique


def ecrire(path, objet):
    path.write_text(json.dumps(objet, indent=2, ensure_ascii=False), encoding="utf-8")


def entrainer(config):
    PARAMS = config["hyperparametres"]
    versions = [(config["version"], len(config["variables"]))]
    verifier(
        config["variables"] == VARIABLES[: versions[0][1]],
        "Ordre des variables incorrect",
    )
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dossier", type=Path)
    dossier = parser.parse_args().dossier
    donnees = charger(dossier, config)
    for canal in (config["canal"],):
        train, val = donnees[canal, "apprentissage"], donnees[canal, "validation"]
        verifier(
            len(train) >= 20 and val and train[-1][0][1] < val[0][0][1],
            f"Découpage insuffisant ou incohérent pour {canal}",
        )
        print(canal, len(train), "apprentissage,", len(val), "validation")
    sortie = (
        BASE
        / "reproduction_detection"
        / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    )
    sortie.mkdir(parents=True)
    print("Sortie", sortie)
    manifeste = dict(
        dossier=dossier.name,
        script_sha256=sha(Path(__file__).read_bytes()),
        entrees={
            p: sha((dossier / p).read_bytes()) for p in ["bilan.json", "fenetres.csv"]
        },
        python=platform.python_version(),
        sklearn=sklearn.__version__,
        numpy=np.__version__,
        joblib=joblib.__version__,
        parametres=PARAMS,
        protocole="Paliers chronologiques imbriqués. Aucun usage des suggestions. Validation fixe. Test réservé. Alerte si score > seuil automatique. V3 : historique par poste et canal, fréquence de présence du triplet source/code/niveau.",
        modeles={},
    )
    lignes = []
    with (sortie / "scores.csv").open("w", newline="") as f, (
        sortie / "validation_locale.csv"
    ).open("w", newline="") as g:
        scores = csv.writer(f)
        predictions = csv.writer(g)
        scores.writerow(
            [
                "canal",
                "version",
                "pourcentage",
                "apprentissage",
                "validation",
                "alertes",
                "taux_alertes",
                "secondes_fit",
                "seuil",
                "profils_distincts",
            ]
        )
        predictions.writerow(
            ["modele", "debut_utc", "poste_pseudo", "score_anomalie", "alerte"]
        )
        for canal in (config["canal"],):
            train, val = donnees[canal, "apprentissage"], donnees[canal, "validation"]
            for pct in range(10, 101, 10):
                n = len(train) * pct // 100
                x, hist = variables(train[:n])
                y, _ = variables(val, hist)
                for version, m in versions:
                    ident = f"{canal}/{version}/{version}-{pct:03d}"
                    path = sortie / (ident + ".joblib")
                    path.parent.mkdir(parents=True, exist_ok=True)
                    modele = IsolationForest(**PARAMS)
                    debut = time.perf_counter()
                    modele.fit(x[:, :m])
                    duree = round(time.perf_counter() - debut, 5)
                    valeurs = -modele.score_samples(y[:, :m])
                    seuil = -float(modele.offset_)
                    alertes = int((valeurs > seuil).sum())
                    for (cle, _, _), score in zip(val, valeurs):
                        predictions.writerow(
                            [ident, cle[1], cle[2], score, int(score > seuil)]
                        )
                    profils = len(np.unique(x[:, :m], axis=0))
                    ligne = [
                        canal,
                        version,
                        pct,
                        n,
                        len(val),
                        alertes,
                        round(alertes / len(val), 5),
                        duree,
                        seuil,
                        profils,
                    ]
                    lignes.append(ligne)
                    scores.writerow(ligne)
                    joblib.dump(
                        dict(
                            modele=modele,
                            variables=VARIABLES[:m],
                            canal=canal,
                            version=version,
                            palier=pct,
                            historique=hist if m == 8 else {},
                        ),
                        path,
                        compress=3,
                    )
                    manifeste["modeles"][ident] = dict(
                        sha256=sha(path.read_bytes()),
                        variables=VARIABLES[:m],
                        n=n,
                        fin_incluse=train[n - 1][0][1],
                        max_samples=int(modele.max_samples_),
                    )
                    if pct == 100:
                        print(
                            canal,
                            version,
                            "100 % | alertes",
                            alertes,
                            "sur",
                            len(val),
                            "| profils",
                            profils,
                        )
            print(canal, "10 expériences terminées")
    verifier(len(manifeste["modeles"]) == 10, "Expériences incomplètes")
    manifeste["scores_sha256"] = sha((sortie / "scores.csv").read_bytes())
    ecrire(sortie / "manifest.json", manifeste)
    page = """<!doctype html><html lang="fr"><meta charset="utf-8"><title>SecuriLog | Isolation Forest</title>
<style>body{font:16px system-ui;background:#0c1624;color:#edf6ff;max-width:1080px;margin:4% auto;padding:16px}h2,b{color:#5de1cf}table{width:100%;border-collapse:collapse;background:#172638}td,th{padding:10px;border-bottom:1px solid #354455;text-align:right}th{color:#5de1cf}tr:hover{background:#245062}progress{accent-color:#39cabb;width:100px}</style>
<h1>SecuriLog · Système et Application</h1><b>10 expériences · Isolation Forest · fenêtres actives de 5 minutes</b>
<p>Le taux indique la part des fenêtres de validation signalées. Sans références indépendantes, il ne mesure ni la précision ni le rappel. Le test final reste réservé.</p>
<p>V1 compte les événements, erreurs et avertissements. V2 ajoute le taux et le pic des erreurs identiques. V3 ajoute le nombre de sources, l’écart au volume habituel et la rareté des événements.</p>"""
    for canal in (config["canal"],):
        page += f"<h2>{canal.upper()}</h2><table><tr><th>Version<th>Palier<th>Apprentissage<th>Profils distincts<th>Alertes / validation<th>Taux<th>Durée (s)</tr>"
        for c, v, p, n, nv, a, t, s, _, pr in lignes:
            if c == canal:
                page += f"<tr><td>{v}<td>{p} %<td>{n}<td>{pr}<td>{a} / {nv}<td><progress value='{t}' max='1'></progress> {t:.1%}<td>{s}</tr>"
        page += "</table>"
    (sortie / "rapport.html").write_text(page + "</html>", encoding="utf-8")
    print("10 modèles enregistrés. Test final non évalué.")
    print("Rapport", sortie / "rapport.html")
