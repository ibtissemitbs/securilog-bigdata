"""Entraîner authentication V2 sur dix paliers.

Variables : tentatives, echecs, succes, taux_echec, echecs_max_10s, echecs_5min, succes_5min, minutes_actives_5min.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "common"))
from configuration import charger
from classification import entrainer

if __name__ == "__main__":
    config = charger(__file__)
    entrainer(config)
