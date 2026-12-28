"""Labels a site prints in front of a height or an altitude, and the height each one names.

Used by the extract stage to put back a height the reader filed as the route's length
("Aufstieg: 400 m" is the outing's height gain). Only the words the site itself prints count,
as a whole labelled line; nothing is worked out. A label the site uses for two different
heights maps to None: it is surely not a length, but which height it is stays unsaid.
"""
from __future__ import annotations

import re

LABELS = {
    # camptocamp.org, from the site's own translation files (same table as routes_gold/gold_c2c.py)
    "Dénivelé positif": "elevation_gain", "Dénivelé négatif": "elevation_loss",
    "Dénivelé des difficultés": "climbing_height", "Dénivelé de l'approche": "approach_height",
    "Altitude minimale": "elevation_min", "Altitude maximale": "elevation_max",
    "Altitude du début des difficultés": "climbing_start_elevation",
    "Dislivello positivo": "elevation_gain", "Dislivello negativo": "elevation_loss",
    "Dislivello delle difficoltà": "climbing_height", "Dislivello dell'avvicinamento": "approach_height",
    "Quota minima": "elevation_min", "Quota massima": "elevation_max",
    "Quota dell'inizio delle difficoltà": "climbing_start_elevation",
    "Aufstieg": "elevation_gain", "Abstieg": "elevation_loss",
    "Höhenunterschied der Schwierigkeiten": None, "Höhenunterschied des Zustiegs": "approach_height",
    "Minimale Höhe": "elevation_min", "Maximale Höhe": "elevation_max",
    "Desnivel positivo": "elevation_gain", "Desnivel negativo": "elevation_loss",
    "Desnivel de las dificultades": None, "Desnivel de la aproximación": "approach_height",
    "Altitud mínima": "elevation_min", "Altitud máxima": "elevation_max",
    "Elevation gain": "elevation_gain", "Elevation loss": "elevation_loss",
    "Difficulties height difference": "climbing_height", "Access height difference": "approach_height",
    "Min altitude": "elevation_min", "Max altitude": "elevation_max",
    "Difficulties start altitude": "climbing_start_elevation",
}
_BY_LOWER = {k.lower(): (k, v) for k, v in LABELS.items()}
_LINE = re.compile(r"^\W*(?P<label>[^\W\d][^:\n]*?)\s*:\s*(?P<amount>\d+(?:[.,]\d+)?)\s*(?P<unit>[^\W\d]+)\W*$")


def lines(text: str) -> list[dict]:
    """Every whole line of `text` that is a known height label with one number and its unit."""
    out = []
    for raw in (text or "").splitlines():
        m = _LINE.match(raw.replace("’", "'"))
        hit = _BY_LOWER.get(m["label"].lower()) if m else None
        if hit:
            out.append({"line": raw.strip(), "label": hit[0], "height": hit[1],
                        "value": float(m["amount"].replace(",", ".")), "unit": m["unit"].lower()})
    return out
