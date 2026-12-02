"""camptocamp multilingual matching gold: tiny hand-made documents, no network."""
import json
import math
import random

import pytest

from research.agents.matching import gold_c2c as g
from research.agents.matching import scorer
from research.core import agents, evalkit, store
from research.core.schemas import errors


def merc(lat, lon):
    r = 6378137.0
    return r * math.radians(lon), r * math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))


def doc(i, titles, *, wp=1, lat=46.0, lon=7.0, free="5c", glob="D", length=300, history=None):
    x, y = merc(lat, lon)
    return {"document_id": i, "main_waypoint_id": wp,
            "geometry": {"geom": json.dumps({"type": "Point", "coordinates": [x, y]})},
            "rock_free_rating": free, "global_rating": glob, "height_diff_difficulties": length,
            "locales": [{"lang": lang, "title": t, "title_prefix": pre,
                         "route_history": (history or {}).get(lang)}
                        for lang, (t, pre) in titles.items()]}


SPIGOLO = doc(987654, {"it": ("Spigolo Rosso", "Torre Alta"), "de": ("Rote Kante", "Hoher Turm"),
                  "fr": ("Arête Rouge", "Tour Haute"), "en": ("Spigolo rosso", "Torre Alta")},
              history={"it": "A. Bianchi, B. Neri, 1934", "de": "A. Bianchi und B. Neri 1934"})


def test_names():
    assert g.norm("Arête  Jaune!") == "arete jaune"
    assert g.core("Via del Vecchio") == g.core("vecchio")
    assert not g.really_differ("Spigolo Rosso", "Spigolo rosso")
    assert not g.really_differ("Voie Comici-Dimai", "Dimai Comici")
    assert g.really_differ("Spigolo Rosso", "Rote Kante")
    assert not g.really_differ("Gloggentürmli", "gloggen turmli")
    assert g.name_relation("Via del Vecchio", "Vecchio") == "same-name"
    assert g.name_relation("Via Normale", "Normalweg") == "normal-route"
    assert g.name_relation("Spigolo Rosso", "Spigolo Rosso variante") == "variant"
    assert g.name_relation("Gelbe Kante", "Gelbe Kanten") == "near-name"
    assert g.name_relation("Spigolo Rosso", "Rote Kante") is None
    assert g.core("Arête E") == {"arete", "e"}            # E is East, not Italian "and"
    assert g.name_relation("Arête E", "Arête du Lion") is None
    assert g.fa_people("Emilio Comici, Mary Varale, le 8 septembre 1933") == {"emilio", "comici", "mary", "varale"}


def test_positive_langs_drop_copies():
    assert g.positive_langs(SPIGOLO) == ["fr", "it", "de"]   # en is a copy of it


def test_first_ascent_party_and_cleanup():
    assert g.first_line("1<sup>re</sup> ascension : [Louis Maubert](http://x.y), 1892") == "1re ascension : Louis Maubert, 1892"
    assert g.fa_people("Primera ascensión : Igor Levstek") == {"igor", "levstek"}


def test_positive_item_shape():
    it = g.positive(SPIGOLO, ["it", "de"], random.Random(1), "Test")
    recs = it["input"]["records"]
    assert [r["name"] for r in recs] == ["Spigolo Rosso", "Rote Kante"]
    assert [r["crag"] for r in recs] == ["Torre Alta", "Hoher Turm"]   # each locale's own summit name
    assert all(r["url"] == "" and str(SPIGOLO["document_id"]) not in json.dumps(r) for r in recs)
    assert recs[1]["first_ascent"] is None
    assert all(r["grade"] in ("5c", "D", None) for r in recs)          # as written, never converted
    assert it["expected"] == {"label": "same", "refs": ["r1", "r2"], "clusters": [["r1", "r2"]], "main": ["r1", "r2"]}
    assert it["tags"]["kind"] == "same-route-2lang" and it["tags"]["langs"] == ["it", "de"]
    assert not errors(agents.load("matching")["input_schema"], it["input"])


def test_negative_item_and_mixed():
    other = doc(2, {"it": ("Spigolo Rosso", "Torre Bassa")}, wp=2, lat=46.01)
    it = g.negative(SPIGOLO, "it", other, "it", "same-name", "neighbour", "Test", random.Random(2))
    assert it["expected"]["label"] == "different" and it["expected"]["clusters"] == [["r1"], ["r2"]]
    assert it["expected"]["main"] is None
    mixed = g.negative(SPIGOLO, "it", other, "it", "same-name", "neighbour", "Test", random.Random(2), extra_a="de")
    assert mixed["expected"]["clusters"] == [["r1", "r2"], ["r3"]] and mixed["expected"]["main"] == ["r1", "r2"]
    assert mixed["tags"]["kind"] == "different-same-name+same-pair"
    # scored as the harness does: a proposal of all three is a wrong merge, of r1+r2 alone is right
    same = {"verdict": "same", "score": 0.95, "reasons": ["x"]}
    assert scorer.score(mixed["expected"], {**same, "exclude": []}, 0.85)["wrong_merge_rate"] == 1.0
    ok = scorer.score(mixed["expected"], {**same, "exclude": ["r3"]}, 0.85)
    assert ok["wrong_merge_rate"] == 0.0 and ok["missed_merge_rate"] == 0.0


def test_likely_duplicate_guard():
    a = doc(3, {"fr": ("Voie Rébuffat", "Aiguille X")}, wp=9)
    b = doc(4, {"fr": ("Rebuffat", "Aiguille X")}, wp=9)
    assert g.likely_duplicate(a, b)
    assert not g.likely_duplicate(a, doc(5, {"fr": ("Rebuffat", "Aiguille X")}, wp=9, length=150))
    assert not g.likely_duplicate(a, doc(6, {"fr": ("Rebuffat", "Aiguille Y")}, wp=8))
    # a grade only one of them gives, or a length only one gives, does not make them differ
    assert g.likely_duplicate(a, doc(10, {"fr": ("Rebuffat", "Aiguille X")}, wp=9, glob=None, length=None))
    assert not g.likely_duplicate(a, doc(11, {"fr": ("Rebuffat", "Aiguille X")}, wp=9, free="6a"))


def test_exclusions():
    assert g.excluded(doc(7, {"it": ("Via X", "Cima Y")}, lat=46.6187, lon=12.3047)) == "Tre Cime di Lavaredo"
    assert g.excluded(doc(8, {"de": ("Delagokante", "Vajolettürme - Delagoturm")})) == "name"
    assert g.excluded(doc(9, {"it": ("Via X", "Piz Ciavazes")})) == "name"
    assert g.excluded(SPIGOLO) is None


def test_candidates_same_and_neighbour():
    a = doc(10, {"it": ("Via del Vecchio", "Torre A")}, wp=None, lat=46.0, lon=11.0)
    b = doc(11, {"it": ("Vecchio", "Torre B")}, wp=None, lat=46.01, lon=11.0)       # ~1.1 km
    c = doc(12, {"it": ("Via del Vecchio", "Torre C")}, wp=None, lat=46.2, lon=11.0)  # far
    for d in (a, b, c):
        d.pop("main_waypoint_id")
    pairs, _ = g.candidates([a, b, c])
    assert [(x["document_id"], y["document_id"], w) for x, y, w in pairs] == [(10, 11, "neighbour")]


def test_merge_keeps_old_items_and_convert_keeps_c2c(tmp_path):
    store.write_bytes(scorer.ITEMS, (json.dumps({"id": "m-1", "input": {"records": []},
                                                "expected": {"label": "same"}}) + "\n").encode())
    it = g.positive(SPIGOLO, ["it", "de"], random.Random(1), "Test")
    store.write_bytes(g.C2C_GOLD, (json.dumps(it) + "\n").encode())
    assert g.merge() == {"old": 1, "c2c": 1, "dev": g.merge()["dev"], "test": g.merge()["test"]}
    assert g.merge()["dev"] + g.merge()["test"] == 2
    assert g.merge()["old"] == 1        # merging twice never duplicates
    r = scorer.convert(tmp_path / "no-private-repo")
    assert r["c2c"] == 1 and it["id"] in {x["id"] for x in store.read_jsonl(scorer.ITEMS)}


def test_harness_ignores_tags(tmp_path):
    """evalkit reads id/input/expected only: an item with a tags key scores as usual."""
    d = tmp_path / "agents" / "matching"
    d.mkdir(parents=True)
    src = agents.AGENTS_DIR / "matching"
    for f in ("prompt.md", "input.schema.json", "output.schema.json"):
        (d / f).write_text((src / f).read_text())
    it = g.positive(SPIGOLO, ["it", "de"], random.Random(1), "Test")
    (d / "items.jsonl").write_text(json.dumps(it) + "\n")
    (d / "split.json").write_text(json.dumps({"dev": [it["id"]], "test": []}))
    cfg = json.loads((src / "agent.json").read_text())
    cfg["gold"] = {"items": str(d / "items.jsonl"), "split": str(d / "split.json")}
    (d / "agent.json").write_text(json.dumps(cfg))
    reply = json.dumps({"verdict": "same", "score": 0.95, "exclude": [], "reasons": ["r1 r2 translated"]})
    r = evalkit.run_eval("matching", scorer.score, split="dev", agents_dir=d.parent,
                         call=lambda p, m, t: reply)
    assert r["n"] == 1 and not r["errors"] and r["metrics"]["no_missed_merge"] == 1.0
