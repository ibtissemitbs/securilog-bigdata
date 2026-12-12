"""Expériences exploratoires hors ligne sur les simulations SecuriLog."""

import os, sys, csv, json, time, hashlib, uuid, platform
from pathlib import Path
from datetime import datetime, timezone
import sklearn, joblib
from sklearn.tree import DecisionTreeClassifier, export_text
from sklearn.metrics import precision_recall_fscore_support, confusion_matrix
from sklearn.model_selection import StratifiedGroupKFold


def entrainer(config):
    os.umask(0o077)
    base = Path("data/ml/securilog_auth_sessions")
    d = base / "synthetique_v1/f9900e134dd86712"

    def verify(cond, msg):
        if not cond:
            sys.exit(msg)

    def sha(p):
        return hashlib.sha256(p.read_bytes()).hexdigest()

    def read(name):
        with (d / name).open(encoding="utf-8-sig") as f:
            return list(csv.DictReader(f))

    verify(
        (d / "manifest.json").exists(),
        "Lot f9900e134dd86712 introuvable. Vérifier le dossier du projet.",
    )
    m = json.loads((d / "manifest.json").read_bytes())
    for name in ["v1.csv", "v2.csv", "scenarios.csv", "evenements.jsonl"]:
        verify(sha(d / name) == m["fichiers"][name], "Fichier modifié " + name)
    a, b, s = map(read, ["v1.csv", "v2.csv", "scenarios.csv"])
    verify(
        len(a) == len(b) == len(s) == 100 and len({r["fenetre"] for r in b}) == 100,
        "Lot incomplet",
    )
    for i, (x, y, z) in enumerate(zip(a, b, s)):
        verify(
            all(x[k] == y[k] for k in x)
            and x["fenetre"] == z["fenetre"]
            and x["origine"] == "simulated"
            and x["etiquette"] in ("normale", "anomalie_simulee")
            and int(z["palier_entree_pct"]) == 10 * (1 + i // 10),
            "Alignement invalide",
        )
    v1 = ["tentatives", "echecs"]
    v2 = v1 + [
        "succes",
        "taux_echec",
        "echecs_max_10s",
        "echecs_5min",
        "succes_5min",
        "minutes_actives_5min",
    ]
    verify(m["variables"] == dict(v1=v1, v2=v2), "Variables inattendues")
    Y = [int(r["etiquette"] == "anomalie_simulee") for r in b]

    def matrix(cols):
        return [tuple(float(r[k]) for k in cols) for r in b]

    profiles = matrix(v2)
    group = [profiles.index(t) for t in profiles]
    folds = list(
        StratifiedGroupKFold(5, shuffle=True, random_state=42).split(profiles, Y, group)
    )
    run = (
        base
        / "reproduction_classification"
        / (
            datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            + "-"
            + uuid.uuid4().hex[:8]
        )
    )
    run.mkdir(parents=True)
    results = []
    cards = []
    params = config["hyperparametres"]
    for name, cols in [(config["version"], config["variables"])]:
        X = matrix(cols)
        for n in range(10, 101, 10):
            model = DecisionTreeClassifier(**params)
            start = time.perf_counter()
            model.fit(X[:n], Y[:n])
            elapsed = time.perf_counter() - start
            tag = f"{name}-{n:03d}"
            joblib.dump(model, run / (tag + ".joblib"))
            (run / (tag + ".txt")).write_text(export_text(model, feature_names=cols))
            pred = [None] * 100
            sizes = []
            for train, valid in folds:
                ids = [int(j) for j in train if j < n]
                sizes.append(len(ids))
                if len({Y[j] for j in ids}) < 2:
                    continue
                cv = DecisionTreeClassifier(**params).fit(
                    [X[j] for j in ids], [Y[j] for j in ids]
                )
                for j, p in zip(valid, cv.predict([X[j] for j in valid])):
                    pred[j] = int(p)
            row = dict(
                version=name,
                pourcentage=n,
                taille_modele_final=n,
                cv_min=min(sizes),
                cv_max=max(sizes),
                secondes=elapsed,
                precision=None,
                rappel=None,
                f1=None,
                vn=None,
                fp=None,
                fn=None,
                vp=None,
            )
            if None not in pred:
                p, r, f, _ = precision_recall_fscore_support(
                    Y, pred, average="binary", zero_division=0
                )
                tn, fp, fn, tp = map(
                    int, confusion_matrix(Y, pred, labels=[0, 1]).ravel()
                )
                row.update(
                    precision=float(p),
                    rappel=float(r),
                    f1=float(f),
                    vn=tn,
                    fp=fp,
                    fn=fn,
                    vp=tp,
                )
                content = f'<p>Précision {p:.1%} · Rappel {r:.1%} · F1 {f:.1%}</p><table><tr><th>Réel ↓ / Prédit →<th>Normal<th>Anomalie<tr><th>Normal<td>{tn}<td class="err">{fp}<tr><th>Anomalie<td class="err">{fn}<td>{tp}</table>'
            else:
                content = (
                    "<p>Validation indisponible, une classe manque dans un pli.</p>"
                )
            results.append(row)
            cards.append(
                f'<article><b>{name.upper()} · {n} %</b>{content}<p>Modèle sauvegardé sur {n} exemples. Validation sur des modèles entraînés avec {min(sizes)} à {max(sizes)} exemples par pli.</p><a href="{tag}.txt">Lire les règles</a></article>'
            )
            print(
                tag,
                "F1 simulation",
                round(row["f1"], 4) if row["f1"] is not None else "indisponible",
            )
    with (run / "scores.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(results[0]))
        w.writeheader()
        w.writerows(results)
    (run / "rapport.html").write_text(
        """<!doctype html><meta charset="utf-8"><title>SecuriLog | Expériences</title>
    <style>body{background:#0b1422;color:#edf5ff;font:16px/1.5 system-ui;margin:4% auto;width:92%;max-width:1100px}main{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,390px),1fr));gap:18px}article{background:#18273b;padding:22px;border-radius:14px}b,a{color:#73e3d9}td,th{padding:8px;text-align:center}td{background:#14605d}.err{background:#823c40}table{width:100%}</style>
    <h1>SecuriLog · Arbres de décision</h1><h2>Simulation uniquement</h2>
    <p>V1 utilise les tentatives et les échecs. V2 ajoute le rythme et le contexte sur cinq minutes. </p>
    <p>Les scores réunissent les prédictions hors entraînement sur 100 simulations, en cinq plis fixes. Les profils V2 identiques restent ensemble. Des profils identiques pour V1 peuvent donc apparaître dans plusieurs plis. Les pourcentages indiquent le palier avant exclusion du pli évalué. Les modèles sauvegardés sont réentraînés sur tout le palier.</p>
    <p>Ces résultats décrivent le générateur. Les données réelles de validation et de test restent inutilisées.</p><main>"""
        + "".join(cards[j] for i in range(10) for j in (i,))
        + "</main>"
    )
    info = dict(
        source=d.name,
        source_sha256=sha(d / "manifest.json"),
        script_sha256=sha(Path(__file__)),
        python=platform.python_version(),
        sklearn=sklearn.__version__,
        parametres=params,
        variables={name: cols},
        config=config,
        classe_positive="anomalie_simulee",
        evaluation="simulation uniquement, prédictions hors pli",
        plis=[[int(j) for j in val] for _, val in folds],
        ordre=[r["fenetre"] for r in b],
        fichiers={p.name: sha(p) for p in run.iterdir()},
    )
    (run / "manifest.json").write_text(json.dumps(info, indent=2, ensure_ascii=False))
    print("Rapport", run / "rapport.html")
