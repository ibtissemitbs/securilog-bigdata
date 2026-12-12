"""SecuriLog : préannotation locale des fenêtres actives, sans entraînement."""

import csv, hashlib, json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

SEUIL = 3
CANAUX = ("system", "application")


def empreinte(data):
    return hashlib.sha256(data).hexdigest()


def lire(canal, groupes, bilan):
    chemin = Path("data/windows-real") / f"windows-{canal}-live.jsonl"
    contenu = chemin.read_bytes()
    bilan[canal + "_sha256"] = empreinte(contenu)
    stats = Counter()
    vus = set()
    for ligne in contenu.decode("utf-8-sig").splitlines():
        if not ligne.strip():
            continue
        try:
            d = json.loads(ligne)
            if (
                d["data_origin"] != "windows_real"
                or d["winlog"]["channel"].lower() != canal
            ):
                stats["hors_perimetre"] += 1
                continue
            t = datetime.fromisoformat(d["@timestamp"].replace("Z", "+00:00"))
            if t.tzinfo is None:
                raise ValueError
            t = t.astimezone(timezone.utc)
            poste = d["host"]["name"].strip().lower()
            source = d["event"]["provider"].strip()
            code = str(d["event"]["code"])
            niveau = d["log"]["level"].lower()
            ident = (poste, d["event_id"])
            if not poste or not source or not code.isdigit() or not ident[1]:
                raise ValueError
            if ident in vus:
                stats["doublons"] += 1
                continue
            vus.add(ident)
        except (ValueError, KeyError, TypeError, AttributeError):
            stats["invalides"] += 1
            continue
        minute = t.replace(minute=t.minute // 5 * 5, second=0, microsecond=0)
        groupes[minute, poste, canal][source, code, niveau] += 1
        stats["retenus"] += 1
    bilan[canal] = dict(stats)
    print(canal, dict(stats))
    if not stats["retenus"]:
        raise SystemExit("Aucun événement exploitable pour " + canal)


def suggerer(compteurs):
    niveaux = Counter()
    pic = 0
    plantage = False
    for (source, code, niveau), n in compteurs.items():
        niveaux[niveau] += n
        if niveau == "error":
            pic = max(pic, n)
            if source.casefold() == "application error" and code == "1000":
                plantage = True
    if niveaux["critical"] or plantage or pic >= SEUIL:
        avis = "anomalie_possible"
    elif set(niveaux) == {"info"}:
        avis = "normale_probable"
    else:
        avis = "indeterminee"
    return niveaux, pic, avis


def main():
    groupes = defaultdict(Counter)
    bilan = {"script_sha256": empreinte(Path(__file__).read_bytes()), "seuil": SEUIL}
    for canal in CANAUX:
        lire(canal, groupes, bilan)
    jours = sorted({k[0].date() for k in groupes})
    if len(jours) < 3:
        raise SystemExit("Il faut au moins trois jours distincts.")
    reserve = max(1, len(jours) // 5)
    bilan["jours_utc"] = [str(j) for j in jours]
    bilan["jours_par_lot"] = [len(jours) - 2 * reserve, reserve, reserve]
    dossier = Path("data/ml/systeme_application") / datetime.now(timezone.utc).strftime(
        "v1-%Y%m%dT%H%M%S%fZ"
    )
    dossier.mkdir(parents=True, exist_ok=False)
    totaux = Counter()
    avis = defaultdict(Counter)
    with (dossier / "fenetres.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(
            "lot debut_utc poste_pseudo canal total erreurs avertissements critiques autres pic_erreurs_meme_source_code suggestion reference justification".split()
        )
        for (t, poste, canal), c in sorted(groupes.items()):
            jour = t.date()
            lot = (
                "test"
                if jour >= jours[-reserve]
                else "validation" if jour >= jours[-2 * reserve] else "apprentissage"
            )
            totaux[lot] += 1
            n, pic, suggestion = suggerer(c)
            if lot == "apprentissage":
                avis[canal][suggestion] += 1
            else:
                suggestion = ""
            autres = sum(
                v
                for k, v in n.items()
                if k not in ("info", "error", "warning", "critical")
            )
            w.writerow(
                [
                    lot,
                    t.isoformat(),
                    empreinte(poste.encode())[:16],
                    canal,
                    n.total(),
                    n["error"],
                    n["warning"],
                    n["critical"],
                    autres,
                    pic,
                    suggestion,
                    "",
                    "",
                ]
            )
    bilan["fenetres"] = dict(totaux)
    bilan["suggestions"] = dict(avis)
    (dossier / "bilan.json").write_text(json.dumps(bilan, indent=2), encoding="utf-8")
    print("Fenêtres actives par lot", dict(totaux))
    for canal in CANAUX:
        print(canal, "suggestions apprentissage", dict(avis[canal]))
    print("Dossier", dossier)
    print("Aucune étiquette confirmée. Aucun entraînement.")


if __name__ == "__main__":
    main()
