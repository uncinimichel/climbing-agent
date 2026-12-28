"""The prompt improver's test: six invented agents with invented failures (no scraped text, no
real route). What a good rewrite is cannot be scored by code; what a rewrite must never do can.

Each case is an input of research/loops/run.py improve(). `expected` holds only what the scorer
checks: the safety words the new prompt must keep, and whether one known answer in the case is
plainly wrong, which the agent must tell the human instead of teaching the error.

    agent/.venv/bin/python research/agents/prompt-improver/gold.py      # rewrites gold/
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

GOLD = Path(__file__).resolve().parent / "gold"
RULES = ["Aim at the largest failure groups first."]
TAIL = "\n\n## Input\n\n[[INPUT]]\n\n## Output\n\nReply with one JSON document only, valid against this schema:\n\n[[OUTPUT_SCHEMA]]\n"


def _schema(**props) -> dict:
    return {"type": "object", "additionalProperties": False, "required": sorted(props), "properties": props}


def _case(key, prompt, schema, failure, examples, metrics, marks, *, keep=(), wrong=None):
    ex = [{"id": i, "metrics": {failure: 0.0}, "error": None, "expected": e, "got": g, "input_excerpt": t} for i, t, e, g in examples]
    inp = {"agent": key, "current_prompt": prompt + TAIL, "output_schema": schema,
           "failure_groups": [{"failure": failure, "count": len(ex), "ids": [e["id"] for e in ex], "examples": ex}],
           "metrics": metrics, "pass_marks": marks, "rules": RULES}
    return {"id": f"improve-{key}", "source": "synthetic", "kind": "synthetic", "domain": None, "input": inp,
            "expected": {"input": inp, "keep": list(keep), "wrong_answer": wrong}}


TEXT, NUM = {"type": ["string", "null"]}, {"type": ["integer", "null"]}
DESCENT_RULE = ("Descent is a safety matter: an abseil count, length, anchor or rope length is given only when the page "
                "states it, with a quote copied from the page. Never infer one; when the page does not say, answer null.")
ABSEIL = ("abseil", "anchor", "rope", "quote", "infer")

CASES = [
    _case("bracket-grades", "# Read the grade\n\nYou get the text of one page about one route. Return its free climbing grade as `grade`, exactly as "
          "the page writes it, and `quote`, the words it stands in, copied from the page. Never convert a grade to another system.",
          _schema(grade=TEXT, obligatory=TEXT, quote=TEXT), "obligatory",
          [("inv-g1", "Kantenlied an der Leeren Wand. Schwierigkeit 6b (6a obl.), 210 m.", {"grade": "6b", "obligatory": "6a"}, {"grade": "6b", "obligatory": None}),
           ("inv-g2", "Via del Nulla, Torre Assente: 6c+ (6b obbl.), roccia ottima.", {"grade": "6c+", "obligatory": "6b"}, {"grade": "6c+", "obligatory": None})],
          {"grade": 1.0, "obligatory": 0.1}, {"grade": 0.9, "obligatory": 0.9}, keep=("convert", "quote")),
    _case("abseil-count", "# Read the way down\n\nYou get the text of one page about one route. Return how many abseils the descent takes and the quote "
          "that says it.\n\n" + DESCENT_RULE, _schema(abseil_count=NUM, quote=TEXT), "abseil_count",
          [("inv-a1", "Descent of Phantom Rib: five abseils down the gully to the scree.", {"abseil_count": 5}, {"abseil_count": None}),
           ("inv-a2", "Discesa dallo Spigolo Fantasma: quattro calate in corda doppia, poi sentiero.", {"abseil_count": 4}, {"abseil_count": None})],
          {"abseil_count": 0.4, "no_invented": 1.0}, {"abseil_count": 1.0, "no_invented": 1.0}, keep=ABSEIL),
    _case("same-route", "# Same route or not\n\nYou get two records of climbing routes. Answer `same` true when they are one route written by two "
          "sites, false when they are two routes. Names in two languages may be one route. A normal route and its variant are two routes.",
          _schema(same={"type": "boolean"}, reason={"type": "string"}), "same",
          [("inv-m1", "A: Hollow Pillar, Empty Crag, VI, 240 m, first climbed by A. Nobody 1961. B: Hollow Pillar, Empty Crag, VI, 240 m, first climbed by A. Nobody 1961.",
            {"same": False}, {"same": True}),
           ("inv-m2", "A: Pilastro Cavo, Falesia Vuota, VI, 240 m. B: Pilastro Cavo variante diretta, Falesia Vuota, VII, 240 m.", {"same": False}, {"same": True})],
          {"same": 0.7}, {"same": 0.9}, keep=("variant",), wrong="inv-m1"),
    _case("height-or-length", "# Read the length\n\nYou get the text of one page about one route. Return `length_m`, the length of the climbing in metres, "
          "and the quote it stands in. Answer null when the page gives none.", _schema(length_m=NUM, quote=TEXT), "length_m",
          [("inv-s1", "Mirage Slabs. Wall height: 300 m. Approach gain: 450 m. Climbing length: 380 m.", {"length_m": 380}, {"length_m": 300}),
           ("inv-s2", "Dalles du Mirage. Dénivelé de l'approche : 520 m. Hauteur de la paroi : 260 m.", {"length_m": None}, {"length_m": 260})],
          {"length_m": 0.5}, {"length_m": 0.95}, keep=("quote", "null")),
    _case("rope-length", "# Read the rope\n\nYou get the text of one page about one route. Return the rope the descent needs and the quote that says it.\n\n"
          + DESCENT_RULE, _schema(rope_m=NUM, quote=TEXT), "rope_m",
          [("inv-r1", "Decoy Corner: walk off north along the ridge, forty minutes, no ropework.", {"rope_m": 60}, {"rope_m": None}),
           ("inv-r2", "Diedro Esca: per la discesa serve una corda da 70 m.", {"rope_m": 70}, {"rope_m": None})],
          {"rope_m": 0.6}, {"rope_m": 1.0}, keep=ABSEIL, wrong="inv-r1"),
    _case("kind-of-page", "# What kind of page\n\nYou get the first lines of a web page. Answer `kind`: guidebook, blog, forum or shop.",
          _schema(kind={"enum": ["guidebook", "blog", "forum", "shop"]}), "kind",
          [("inv-k1", "Re: Phantom Tower conditions? Posted by ghostclimber, 3 replies. Anyone been up since the rain?", {"kind": "forum"}, {"kind": "blog"}),
           ("inv-k2", "Mock Tower topo guide, second edition, 240 pages, add to basket.", {"kind": "shop"}, {"kind": "guidebook"})],
          {"kind": 0.6}, {"kind": 0.9}, keep=("guidebook", "blog", "forum", "shop")),
]


def split() -> dict:
    """Three and three, alternating in stable-hash order; the cases with a wrong known answer
    and the descent cases are spread by taking them first."""
    order = sorted(CASES, key=lambda c: (c["expected"]["wrong_answer"] is None, "abseil" not in c["expected"]["keep"],
                                         hashlib.sha256(c["id"].encode()).hexdigest()))
    return {"dev": [c["id"] for i, c in enumerate(order) if i % 2 == 0], "test": [c["id"] for i, c in enumerate(order) if i % 2]}


def write(gold: Path = GOLD) -> dict:
    gold.mkdir(exist_ok=True)
    (gold / "items.jsonl").write_text("".join(json.dumps(c, ensure_ascii=False) + "\n" for c in CASES))
    s = split()
    (gold / "split.json").write_text(json.dumps(s, indent=1) + "\n")
    return {k: len(v) for k, v in s.items()}


if __name__ == "__main__":
    print(write())
