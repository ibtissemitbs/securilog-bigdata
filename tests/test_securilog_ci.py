"""Tests hors ligne, sans chargement de binaires joblib."""
import csv
import hashlib
import json
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from app import app
from securilog_ml_periode import AnalyseError, planifier


class SecuriLog(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def test_health(self):
        self.assertEqual(self.client.get("/health").json, {"status": "ok"})

    def test_openapi(self):
        with self.client.get("/openapi.json") as response:
            self.assertEqual(response.json["info"]["title"], "SecuriLog")
            self.assertTrue(response.json["paths"])

    def test_interface_ml(self):
        self.assertEqual(self.client.get("/ml").status_code, 200)

    def test_historique_absent(self):
        with patch("app.securilog_lire_ml_historique", side_effect=FileNotFoundError):
            self.assertEqual(self.client.get("/api/ml/historique").status_code, 503)

    def test_fenetres_completes(self):
        now = datetime(2026, 1, 2, tzinfo=timezone.utc)
        a, b = planifier("2026-01-01T10:01Z", "2026-01-01T10:14Z", now)
        self.assertEqual((a.minute, b.minute), (5, 10))

    def test_periode_inversee(self):
        with self.assertRaises(AnalyseError):
            planifier("2026-01-01T11:00Z", "2026-01-01T10:00Z",
                      datetime(2026, 1, 2, tzinfo=timezone.utc))

    def test_archives_authentification(self):
        base = Path("ml/classification/authentication")
        nouveau = base.is_dir()
        if not nouveau:
            base = Path("ml/authentification")
        dossier = base / "comparison" if nouveau else base
        manifeste = json.loads((dossier / "manifest.json").read_bytes())
        with (dossier / "scores.csv").open() as fichier:
            lignes = list(csv.DictReader(fichier))
        self.assertEqual(len(lignes), 20)
        for version in ("v1", "v2"):
            for pct in range(10, 101, 10):
                nom = f"{version}-{pct:03d}.joblib"
                modele = base / version / ("models" if nouveau else "") / nom
                self.assertEqual(hashlib.sha256(modele.read_bytes()).hexdigest(),
                                 manifeste["fichiers"][nom], nom)
                r = next(x for x in lignes if x["version"] == version
                         and int(x["pourcentage"]) == pct)
                vn, fp, fn, vp = [int(r[k]) for k in ("vn", "fp", "fn", "vp")]
                self.assertEqual(vn + fp + fn + vp, 100)
                self.assertAlmostEqual(float(r["f1"]), 2*vp/(2*vp+fp+fn))
