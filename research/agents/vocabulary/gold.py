"""Gold for the vocabulary agent. Mechanical, and it holds no scraped text.

    real      every kind, form and rock already in the catalogues (they are the codes of
              the project data dictionary): terms the agent must confirm
    invented  the words below, made up for this gold: terms it must refuse

The proposed values themselves are never gold: they are what the agent is for.
Written to the git-ignored data root (_gold/vocabulary/). The split is fixed by position,
so it does not change between builds: every third item is dev, the rest are test.

    agent/.venv/bin/python -m research.agents.vocabulary.gold
"""
from __future__ import annotations

import json

from research import climbtypes, vocabulary
from research.core import store

GOLD = "_gold/vocabulary"

# made up on 2026-12-05; each was written to sound like a term and to name nothing
INVENTED = {
    "kind": {
        "moss-soloing": ("climbing alone on moss-covered slabs", ("moss soloing", "solo sur mousse")),
        "tarn-aiding": ("aid climbing out of a mountain lake", ("tarn aiding", "tarn aid")),
        "hover-bouldering": ("bouldering without touching the ground between problems", ("hover bouldering", "bloc suspendu continu")),
        "kelp-climbing": ("climbing sea cliffs on seaweed holds", ("kelp climbing", "arrampicata su alghe")),
        "glide-pitching": ("multi-pitch climbing with paraglider belays", ("glide pitching", "gleitseillänge")),
        "ember-climbing": ("climbing on rock warmed by fires", ("ember climbing", "escalada de brasas")),
        "thrum-roping": ("climbing on a rope that is kept vibrating", ("thrum roping", "thrumroping")),
        "scree-bouldering": ("bouldering on moving scree", ("scree bouldering", "bloc d'éboulis mouvant")),
        "lantern-aid": ("aid climbing at night by lantern only", ("lantern aid", "artificiale a lanterna")),
    },
    "rock": {
        "velmonite": (None, ("velmonite", "velmonit")),
        "grathstone": (None, ("grathstone", "grathstein")),
        "pellurite": (None, ("pellurite", "pellurita")),
        "dromaline": (None, ("dromaline", "dromalina")),
        "quessite": (None, ("quessite", "quessit")),
        "ornachite": (None, ("ornachite", "ornachit")),
        "bralvite": (None, ("bralvite", "bralvita")),
        "tessomarite": (None, ("tessomarite", "tessomarit")),
        "hulgrite": (None, ("hulgrite", "hulgrit")),
    },
}


def items() -> list[dict]:
    rows = []

    def add(family, code, meaning, words, real):
        p = {"family": family, "code": code, "meaning": meaning, "words": list(words)}
        inp = vocabulary.input_of(p)
        inp["dictionary"] = [c for c in inp["dictionary"] if c != code]   # as if it were not in yet
        rows.append({"id": f"{family}:{code}", "source": family, "kind": "synthetic",
                     "input": inp, "expected": {"real": real}})
    for c, (m, w) in {**climbtypes.KINDS, **climbtypes.FORMS}.items():
        add("kind", c, m, w, True)
    for c, w in climbtypes.ROCKS.items():
        add("rock", c, None, w, True)
    for family, table in INVENTED.items():
        for c, (m, w) in table.items():
            add(family, c, m, w, False)
    return rows


def build() -> dict:
    rows = items()
    split = {"dev": [], "test": []}
    for family in ("kind", "rock"):
        for real in (True, False):
            group = [r["id"] for r in rows if r["source"] == family and r["expected"]["real"] is real]
            for n, i in enumerate(group):
                split["dev" if n % 3 == 0 else "test"].append(i)
    store.write_bytes(f"{GOLD}/items.jsonl", "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows).encode())
    store.write_json(f"{GOLD}/split.json", split)
    return {"items": len(rows), "dev": len(split["dev"]), "test": len(split["test"])}


if __name__ == "__main__":
    print(json.dumps(build()))
