"""Mechanical extension of the audit gold: synthetic records with faults injected by code.

The hand-written gold (gold/items.jsonl, audit-01..42) is never changed. This module adds
items `audit-syn-<record>-<field>-<ok|fault>`: for each synthetic record (invented crags,
routes and text in five languages, no scraped wording) and each audited field, one
un-faulted twin (value as the quote states it: expected `supported`) and one faulted
copy whose value was changed by code (expected `not_supported`). Faults:

    grade_changed     the route grade moved one or more steps up its ladder
    length_changed    the route length changed (+30 m or more)
    pitch_dropped     the pitch count is one less than stated (a pitch lost)
    descent_unbacked  a descent value (abseil count, one abseil's length or the rope
                      length) that the quote does not state

A faulted value never occurs anywhere in the window, so the verdict is `not_supported`
by construction (not wrong_route or wrong_field). Both items of a pair, and all items of
one record, land in the same split (stable hash of the record name), so a twin never
leaks across dev and test.

    agent/.venv/bin/python research/agents/audit/faults.py            # dry run: counts
    agent/.venv/bin/python research/agents/audit/faults.py --write    # rewrite the syn- items
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

GOLD = Path(__file__).resolve().parent / "gold"
PREFIX = "audit-syn-"
HAND_WRITTEN = "hand-written"  # evalkit source slug of the hand-written items; built ones are "synthetic"

UIAA = ["III", "III+", "IV-", "IV", "IV+", "V-", "V", "V+", "VI-", "VI", "VI+", "VII-", "VII", "VII+", "VIII-"]
FRENCH = ["4a", "4b", "4c", "5a", "5b", "5c", "6a", "6a+", "6b", "6b+", "6c", "6c+", "7a", "7a+", "7b"]

# Invented records. `window` is the page text; every value below is written in it once,
# in the sentence given as its quote.
RECORDS = [
    {"key": "pala", "route": {"name": "Spigolo della Pala Vuota", "crag": "Pala Vuota"},
     "grade": ("V+", "Spigolo della Pala Vuota (V+, 380 m, 11 tiri)"),
     "length": ("380 m", "Spigolo della Pala Vuota (V+, 380 m, 11 tiri)"),
     "pitch_count": ("11", "Spigolo della Pala Vuota (V+, 380 m, 11 tiri)"),
     "descent": ("descent.abseil_count", "5", "dalla vetta 5 calate in corda doppia"),
     "window": "## Pala Vuota\n\nSpigolo della Pala Vuota (V+, 380 m, 11 tiri). Prima salita: G. Nessuno e "
               "P. Ignoto, 1952. Avvicinamento dal Bivacco Nulla in 50 minuti.\n\nDiscesa: dalla vetta 5 calate "
               "in corda doppia (soste con catena) fino al canalone ovest, poi a piedi in 40 minuti.\n\n"
               "Il Camino Grigio (IV, 200 m) sale la fessura a sinistra dello spigolo."},
    {"key": "kante", "route": {"name": "Leere Kante", "crag": "Graue Platte"},
     "grade": ("VI-", "Die Leere Kante (VI-, 260 m, 8 Seillängen)"),
     "length": ("260 m", "Die Leere Kante (VI-, 260 m, 8 Seillängen)"),
     "pitch_count": ("8", "Die Leere Kante (VI-, 260 m, 8 Seillängen)"),
     "descent": ("descent.abseils[2].length", "45 m",
                 "2. Abseilstelle: 45 m bis zum Band"),
     "window": "## Graue Platte\n\nDie Leere Kante (VI-, 260 m, 8 Seillängen) folgt der Südkante. Zustieg vom "
               "Parkplatz 1 Stunde.\n\nAbstieg: Abseilen über die Route. 1. Abseilstelle: 25 m zum Stand der "
               "vorletzten Seillänge. 2. Abseilstelle: 45 m bis zum Band. Dann zu Fuß nach Osten.\n\n"
               "Der Graue Riss (V+, 150 m) liegt rechts davon."},
    {"key": "arete", "route": {"name": "Hollow Arete", "crag": "Empty Buttress"},
     "grade": ("6b", "Hollow Arete (6b, 220 m, 7 pitches)"),
     "length": ("220 m", "Hollow Arete (6b, 220 m, 7 pitches)"),
     "pitch_count": ("7", "Hollow Arete (6b, 220 m, 7 pitches)"),
     "descent": ("descent.rope_length", "2 x 50 m", "abseil the line with 2 x 50 m ropes"),
     "window": "## Empty Buttress\n\nHollow Arete (6b, 220 m, 7 pitches) climbs the clean arete left of the "
               "big roof. Approach: 25 minutes from the lay-by.\n\nDescent: abseil the line with 2 x 50 m ropes "
               "from bolted stations; the last abseil is 48 m, knot your ends.\n\n"
               "Roof Route (5c, 90 m) takes the easy slabs to the right."},
    {"key": "pilier", "route": {"name": "Pilier du Néant", "crag": "Tête Creuse"},
     "grade": ("6a+", "Pilier du Néant (6a+, 310 m, 9 longueurs)"),
     "length": ("310 m", "Pilier du Néant (6a+, 310 m, 9 longueurs)"),
     "pitch_count": ("9", "Pilier du Néant (6a+, 310 m, 9 longueurs)"),
     "descent": ("descent.abseil_count", "6", "Descente en 6 rappels"),
     "window": "## Tête Creuse\n\nPilier du Néant (6a+, 310 m, 9 longueurs). Approche depuis le refuge en "
               "35 minutes.\n\nDescente en 6 rappels sur relais chaînés le long du pilier, puis sentier "
               "jusqu'au refuge.\n\nLa Dalle Oubliée (5b, 120 m) est à gauche du pilier."},
    {"key": "aguja", "route": {"name": "Arista Inexistente", "crag": "Aguja Hueca"},
     "grade": ("V", "Arista Inexistente (V, 340 m, 10 largos)"),
     "length": ("340 m", "Arista Inexistente (V, 340 m, 10 largos)"),
     "pitch_count": ("10", "Arista Inexistente (V, 340 m, 10 largos)"),
     "descent": ("descent.abseils[1].length", "35 m", "primer rápel de 35 m"),
     "window": "## Aguja Hueca\n\nArista Inexistente (V, 340 m, 10 largos). Aproximación: 45 minutos desde "
               "el aparcamiento.\n\nDescenso: primer rápel de 35 m desde la cumbre hasta una repisa, luego "
               "destrepe por la canal norte.\n\nLa Placa Olvidada (IV+, 180 m) sube a la derecha."},
    {"key": "torre", "route": {"name": "Via della Torre Muta", "crag": "Torre Muta"},
     "grade": ("VI", "Via della Torre Muta: VI, 290 m, 9 lunghezze"),
     "length": ("290 m", "Via della Torre Muta: VI, 290 m, 9 lunghezze"),
     "pitch_count": ("9", "Via della Torre Muta: VI, 290 m, 9 lunghezze"),
     "descent": ("descent.rope_length", "2 x 60 m", "servono 2 corde da 60 m"),
     "window": "## Torre Muta\n\nVia della Torre Muta: VI, 290 m, 9 lunghezze, roccia buona. Accesso dal "
               "rifugio in un'ora e mezza.\n\nDiscesa: in doppia lungo la via, servono 2 corde da 60 m; "
               "calate da 30 m tra le soste. \n\nLa Fessura Sorda (V-, 140 m) parte dallo stesso zoccolo."},
]


def _absent(value: str, window: str) -> bool:
    return not re.search(rf"(?<![\w+-]){re.escape(value)}(?![\w+])", window)


def _next(ladder: list[str], g: str, window: str) -> str:
    i = ladder.index(g)
    for cand in ladder[i + 1:]:
        if _absent(cand, window):
            return cand
    raise ValueError(f"no free grade above {g}")


def change_grade(g: str, window: str) -> str:
    return _next(UIAA if g in UIAA else FRENCH, g, window)


def change_length(v: str, window: str) -> str:
    n = int(re.match(r"\d+", v).group())
    step = 30
    while True:
        cand = re.sub(r"\d+", str(n + step), v, count=1)
        if _absent(str(n + step), window):
            return cand
        step += 10


def drop_pitch(count: str, window: str) -> str:
    cand = str(int(count) - 1)
    if not _absent(cand, window):
        raise ValueError(f"pitch count {cand} occurs in the window; change the record")
    return cand


def unback_descent(field: str, v: str, window: str) -> str:
    if field.endswith("abseil_count"):
        for d in (1, 2, -1):
            cand = str(int(v) + d)
            if int(cand) > 0 and _absent(cand, window):
                return cand
    if field.endswith("rope_length"):
        for rope in ("60", "70", "40"):
            cand = re.sub(r"\d+(?=\s*m)", rope, v)
            if _absent(rope, window):
                return cand
    if field.endswith(".length"):
        n = int(re.match(r"\d+", v).group())
        for d in (5, 10, -5, 15):
            if _absent(str(n + d), window):
                return f"{n + d} m"
    raise ValueError(f"no unbacked value for {field}={v}")


FAULTS = {"grade": ("grade_changed", change_grade), "length": ("length_changed", change_length),
          "pitch_count": ("pitch_dropped", drop_pitch)}


def _item(rec, field, value, quote, verdict, descent, tag):
    from research.stages.audit import meaning
    m, why = meaning(field, {})
    if not m:
        raise ValueError(f"{field}: {why}")
    fid = re.sub(r"[^a-z0-9]+", "-", field).strip("-")
    return {"id": f"{PREFIX}{rec['key']}-{fid}-{tag}", "source": "synthetic", "kind": "synthetic", "domain": None,
            "input": {"route": rec["route"], "field": field, "meaning": m, "value": value, "quote": quote,
                      "window": rec["window"], "descent": descent},
            "expected": {"verdict": verdict, "descent": descent,
                         **({"fault": tag.split("fault-", 1)[1]} if tag.startswith("fault-") else {})}}


def items_for(rec: dict) -> list[dict]:
    out = []
    w = rec["window"]
    for field, (fault, fn) in FAULTS.items():
        value, quote = rec[field]
        assert quote in w, (rec["key"], field)
        out.append(_item(rec, field, value, quote, "supported", False, "ok"))
        out.append(_item(rec, field, fn(value, w), quote, "not_supported", False, f"fault-{fault}"))
    field, value, quote = rec["descent"]
    assert quote in w, (rec["key"], field)
    out.append(_item(rec, field, value, quote, "supported", True, "ok"))
    out.append(_item(rec, field, unback_descent(field, value, w), quote, "not_supported", True,
                     "fault-descent_unbacked"))
    return out


def _h(key: str) -> str:
    return hashlib.sha256(f"audit-syn/{key}".encode()).hexdigest()


def split_of(records=RECORDS) -> dict[str, str]:
    """record key -> "dev" | "test": records in stable-hash order, alternating, so the two
    halves differ by at most one record."""
    order = sorted((r["key"] for r in records), key=_h)
    return {k: ("dev" if i % 2 == 0 else "test") for i, k in enumerate(order)}


def build(records=RECORDS) -> tuple[list[dict], dict]:
    rows, split = [], {"dev": [], "test": []}
    where = split_of(records)
    for rec in records:
        its = items_for(rec)
        rows += its
        split[where[rec["key"]]] += [i["id"] for i in its]
    return rows, split


def write(gold: Path = GOLD) -> dict:
    """Replace the syn- items in gold/items.jsonl and split.json; hand-written items untouched."""
    rows, split = build()
    items_p, split_p = gold / "items.jsonl", gold / "split.json"
    hand = [json.loads(ln) for ln in items_p.read_text().splitlines() if ln.strip()]
    keep = [json.dumps({**h, "source": h.get("source") or HAND_WRITTEN, "kind": "synthetic", "domain": None},
                       ensure_ascii=False)
            for h in hand if not h["id"].startswith(PREFIX)]
    items_p.write_text("\n".join(keep + [json.dumps(r, ensure_ascii=False) for r in rows]) + "\n")
    old = json.loads(split_p.read_text())
    new = {k: [i for i in old.get(k, []) if not i.startswith(PREFIX)] + split[k] for k in ("dev", "test")}
    split_p.write_text(json.dumps(new, indent=1) + "\n")
    return {"hand_written": len(keep), "synthetic": len(rows), "dev": len(new["dev"]), "test": len(new["test"])}


if __name__ == "__main__":
    if "--write" in sys.argv:
        print(write())
    else:
        rows, split = build()
        print({"synthetic": len(rows), "dev": len(split["dev"]), "test": len(split["test"])})
