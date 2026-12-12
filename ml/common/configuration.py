import json
from pathlib import Path


def charger(script):
    chemin = Path(script).with_name("config.yaml")
    return json.loads(chemin.read_text(encoding="utf-8"))
