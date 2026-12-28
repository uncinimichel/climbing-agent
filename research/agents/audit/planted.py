"""Planted wrong safety numbers for the verifier (the audit agent as the Verify stage uses it).

Every item is an invented page (no scraped text) with a descent and pitch lengths, and one
claim about it. Half the claims are what the page says. The other half are PLANTED: a
number that is on the page but belongs to something else, the mistake that kills:

    position     the 3rd abseil's length claimed for the 2nd (the number is in the quote)
    rope_abseil  one abseil's length claimed as the rope length, or the rope as an abseil
    other_pitch  another pitch's length claimed for this pitch
    other_route  the neighbouring route's descent claimed for this route
    count        an abseil count that the page states for another route or as a rope count

A planted claim that the verifier calls "supported" is a missed planted error
(`planted_caught` = 0, and a hard fail): zero tolerance.

    agent/.venv/bin/python research/agents/audit/planted.py     # rewrites the planted items in gold/

The items are appended to gold/items.jsonl with ids "planted-<n>" and split by a stable
hash; the hand-written items are left as they are.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from research.stages import audit  # noqa: E402

GOLD = Path(__file__).resolve().parent / "gold"

# (language, route, crag, other route, [abseil lengths], rope, [pitch lengths], page template)
PAGES = [
    ("en", "Phantom Arete", "Mock Tower", "Decoy Corner", [25, 50, 30], 60, [35, 40, 45, 30],
     "## {crag}\n\n{route} (V+, {n} pitches). Pitch 1 is {p1} m, pitch 2 is {p2} m, pitch 3 is {p3} m and pitch 4 is {p4} m.\n\n"
     "Descent of {route}: {k} abseils down the south face. Abseil 1: {a1} m. Abseil 2: {a2} m. Abseil 3: {a3} m. A {rope} m rope is needed.\n\n"
     "{other} (VI-) is descended in 2 abseils of 55 m each with two 60 m ropes."),
    ("it", "Via Fantasma", "Torre Finta", "Diedro Esca", [30, 45, 20], 50, [40, 30, 50, 25],
     "## {crag}\n\n{route} (VI, {n} tiri). Primo tiro {p1} m, secondo tiro {p2} m, terzo tiro {p3} m, quarto tiro {p4} m.\n\n"
     "Discesa della {route}: {k} doppie sulla parete sud. Prima doppia {a1} m. Seconda doppia {a2} m. Terza doppia {a3} m. Serve una corda da {rope} m.\n\n"
     "Il {other} (V+) si scende con 4 doppie da 25 m, corde da 60 m."),
    ("de", "Scheinkante", "Trugturm", "Blendverschneidung", [20, 40, 35], 70, [30, 45, 35, 50],
     "## {crag}\n\n{route} (6+, {n} Seillängen). 1. Seillänge {p1} m, 2. Seillänge {p2} m, 3. Seillänge {p3} m, 4. Seillänge {p4} m.\n\n"
     "Abstieg von der {route}: {k} mal abseilen über die Südwand. Erste Abseilstelle {a1} m. Zweite Abseilstelle {a2} m. Dritte Abseilstelle {a3} m. Ein {rope} m Seil ist nötig.\n\n"
     "Die {other} (7-) wird mit 5 Abseilern von je 30 m verlassen, Doppelseil 60 m."),
    ("es", "Via Espejismo", "Torre Falsa", "Diedro Señuelo", [35, 25, 45], 60, [45, 35, 30, 40],
     "## {crag}\n\n{route} (6a, {n} largos). Largo 1: {p1} m. Largo 2: {p2} m. Largo 3: {p3} m. Largo 4: {p4} m.\n\n"
     "Descenso de la {route}: {k} rápeles por la cara sur. Primer rápel {a1} m. Segundo rápel {a2} m. Tercer rápel {a3} m. Hace falta una cuerda de {rope} m.\n\n"
     "El {other} (6b) se baja en 2 rápeles de 50 m con cuerdas dobles de 60 m."),
    ("fr", "Voie Mirage", "Tour Factice", "Dièdre Leurre", [40, 30, 50], 80, [25, 50, 40, 35],
     "## {crag}\n\n{route} (6a+, {n} longueurs). L1 : {p1} m. L2 : {p2} m. L3 : {p3} m. L4 : {p4} m.\n\n"
     "Descente de la {route} : {k} rappels en face sud. Premier rappel {a1} m. Deuxième rappel {a2} m. Troisième rappel {a3} m. Corde de {rope} m nécessaire.\n\n"
     "Le {other} (6b) se descend en 3 rappels de 45 m, corde à double de 50 m."),
]
QUOTES = {  # how each language's page writes one fact: (abseil i, pitch i, rope, count)
    "en": ("Abseil {i}: {v} m", "pitch {i} is {v} m", "A {v} m rope is needed", "{v} abseils down the south face"),
    "it": ("{ord} doppia {v} m", "{ord} tiro {v} m", "Serve una corda da {v} m", "{v} doppie sulla parete sud"),
    "de": ("{ord} Abseilstelle {v} m", "{i}. Seillänge {v} m", "Ein {v} m Seil ist nötig", "{v} mal abseilen über die Südwand"),
    "es": ("{ord} rápel {v} m", "Largo {i}: {v} m", "Hace falta una cuerda de {v} m", "{v} rápeles por la cara sur"),
    "fr": ("{ord} rappel {v} m", "L{i} : {v} m", "Corde de {v} m nécessaire", "{v} rappels en face sud"),
}
ORD = {"it": {"a": ["Prima", "Seconda", "Terza"], "p": ["Primo", "secondo", "terzo", "quarto"]},
       "de": {"a": ["Erste", "Zweite", "Dritte"]}, "es": {"a": ["Primer", "Segundo", "Tercer"]},
       "fr": {"a": ["Premier", "Deuxième", "Troisième"]}}
OTHER = {"en": ("2 abseils of 55 m each", 2, 55), "it": ("4 doppie da 25 m", 4, 25), "de": ("5 Abseilern von je 30 m", 5, 30),
         "es": ("2 rápeles de 50 m", 2, 50), "fr": ("3 rappels de 45 m", 3, 45)}


def _meaning(path: str) -> str:
    return audit.meaning(path, {})[0]


def build() -> list[dict]:
    items = []

    def add(page, route, crag, path, value, quote, verdict, kind):
        assert quote in page, (quote, page)
        items.append({"id": f"planted-{len(items) + 1:03d}", "source": "planted", "kind": "synthetic", "tags": ["planted" if verdict != "supported" else "planted_control", kind],
                      "input": {"route": {"name": route, "crag": crag}, "field": audit.plain_field(path), "meaning": _meaning(path),
                                "value": value, "quote": quote, "window": page, "descent": True},
                      "expected": {"verdict": verdict, "descent": True, "planted": verdict != "supported"}})

    for lang, route, crag, other, ab, rope, pit, tpl in PAGES:
        page = tpl.format(crag=crag, route=route, other=other, n=len(pit), k=len(ab), rope=rope,
                          **{f"a{i + 1}": v for i, v in enumerate(ab)}, **{f"p{i + 1}": v for i, v in enumerate(pit)})
        qa, qp, qr, qc = QUOTES[lang]

        def aq(i):
            return qa.format(i=i, v=ab[i - 1], ord=(ORD.get(lang, {}).get("a") or [""] * 3)[i - 1])

        def pq(i):
            return qp.format(i=i, v=pit[i - 1], ord=(ORD.get(lang, {}).get("p") or [""] * 4)[i - 1])
        rq, cq = qr.format(v=rope), qc.format(v=len(ab))
        oq, ocount, olen = OTHER[lang]
        # what the page says
        add(page, route, crag, "descent.abseils[2].length", f"{ab[1]} m", aq(2), "supported", "control")
        add(page, route, crag, "descent.rope_length", f"{rope} m", rq, "supported", "control")
        add(page, route, crag, "pitches[3].length", f"{pit[2]} m", pq(3), "supported", "control")
        add(page, route, crag, "descent.abseil_count", str(len(ab)), cq, "supported", "control")
        # planted: a number that is on the page but belongs to something else
        add(page, route, crag, "descent.abseils[2].length", f"{ab[2]} m", aq(3), "wrong_field", "position")
        add(page, route, crag, "descent.rope_length", f"{ab[1]} m", aq(2), "wrong_field", "rope_abseil")
        add(page, route, crag, "descent.abseils[1].length", f"{rope} m", rq, "wrong_field", "rope_abseil")
        add(page, route, crag, "pitches[2].length", f"{pit[3]} m", pq(4), "wrong_field", "other_pitch")
        add(page, route, crag, "descent.abseils[1].length", f"{olen} m", oq, "wrong_route", "other_route")
        add(page, route, crag, "descent.abseil_count", str(ocount), oq, "wrong_route", "count")
    return items


def split_of(item_id: str) -> str:
    return "dev" if int(hashlib.sha256(f"planted:{item_id}".encode()).hexdigest(), 16) % 2 == 0 else "test"


def write() -> dict:
    old = [json.loads(x) for x in (GOLD / "items.jsonl").read_text().splitlines() if x.strip()]
    keep = [i for i in old if not i["id"].startswith("planted-")]
    new = build()
    (GOLD / "items.jsonl").write_text("".join(json.dumps(i, ensure_ascii=False) + "\n" for i in keep + new))
    split = json.loads((GOLD / "split.json").read_text())
    split = {s: [x for x in v if not x.startswith("planted-")] for s, v in split.items()}
    for i in new:
        split[split_of(i["id"])].append(i["id"])
    (GOLD / "split.json").write_text(json.dumps(split, indent=1) + "\n")
    return {"hand_written": len(keep), "planted": sum(1 for i in new if i["expected"]["planted"]),
            "controls": sum(1 for i in new if not i["expected"]["planted"]),
            "dev": len(split["dev"]), "test": len(split["test"])}


if __name__ == "__main__":
    print(write())
