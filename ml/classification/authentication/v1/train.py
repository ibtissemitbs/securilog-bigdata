"""Entraîner authentication V1 sur dix paliers.

Variables : tentatives, echecs.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "common"))
from configuration import charger
from classification import entrainer

if __name__ == "__main__":
    config = charger(__file__)
    entrainer(config)
