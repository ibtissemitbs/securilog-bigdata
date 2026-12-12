"""Entraîner application V3 sur dix paliers.

Variables : total, erreurs, avertissements, taux_erreur, pic_erreurs_meme_source_code, sources, ecart_volume_relatif, rarete_moyenne.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "common"))
from configuration import charger
from detection import entrainer

if __name__ == "__main__":
    config = charger(__file__)
    entrainer(config)
