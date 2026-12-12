"""Entraîner application V1 sur dix paliers.

Variables : total, erreurs, avertissements.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "common"))
from configuration import charger
from detection import entrainer

if __name__ == "__main__":
    config = charger(__file__)
    entrainer(config)
