"""Build the source-study test: a sample of pages of sites whose layout the repo already knows
from an adapter or a hand-written mapping (ingest/sources, ingest/research/*/mappings,
research/agents/routes_gold/gold_c2c.py). One item per site; no page is fetched, no model called.

What is known about a site is its STRUCTURE only, written in SITES below: the grading systems
it uses, which kinds of fact it states, the site's own labels for them, and how many routes a
page holds by its address. A label counts only when it stands in the sample shown to the
agent, so a page cut short never makes a miss.

The pages come from copies already stored: the crawl's copies, a research's captures, or the
TUNING half of the routes and descent gold.

    data:_gold/source-study/items.jsonl   {"id": "study-<domain>", "source": domain, "kind", "domain", "input", "expected"}
    data:_gold/source-study/split.json    by a stable hash of the domain

    agent/.venv/bin/python research/agents/source-study/gold.py
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from research.core import store  # noqa: E402
from research.stages import study  # noqa: E402
from research.stages.extract import ws  # noqa: E402

OUT = "_gold/source-study"


# camptocamp's labels, one spelling per language (routes_gold/gold_c2c.py holds the full table;
# a test keeps these equal to it): any of them will do
C2C = {
    "global_rating": ["Cotación global", "Cotation globale", "Global rating", "Globale Schwierigkeit", "Valutazione globale"],
    "rock_free_rating": ["Cotación libre", "Cotation libre", "Difficoltà in libera", "Rock climbing free rating", "Schwierigkeitsgrad Freiklettern"],
    "rock_required_rating": ["Cotación libre obligatoria", "Cotation obligatoire", "Difficoltà obbligatoria", "Rock climbing required rating", "Schwierigkeitsgrad (obligatorisch)"],
    "height_diff_difficulties": ["Desnivel de las dificultades", "Difficulties height difference", "Dislivello delle difficoltà", "Dénivelé des difficultés", "Höhenunterschied der Schwierigkeiten"],
    "height_diff_up": ["Aufstieg", "Desnivel positivo", "Dislivello positivo", "Dénivelé positif", "Elevation gain"],
    "equipment_rating": ['Ausrüstungsqualität', 'Calidad del equipamiento', 'Chiodatura', 'Quality of in-place protections', "Qualité de l'équipement"],
    "gear": ["Ausrüstung", "Equipamiento", "Gear", "Materiale", "Matériel"],
    "description": ["Beschreibung", "Descripción", "Description", "Descrizione"],
    "route_history": ['Cenni storici', 'Historia de la ruta', "Historique de l'itinéraire", 'Route history', 'Routengeschichte'],
}

# systems: must be named; may: also right to name (so not counted as wrong).
# labels: topic -> groups; one spelling of a group is enough. pages: address pattern -> routes a page.
SITES = {
    "multilargo.com": {
        "pages": "crawl", "systems": ["french", "aid"], "may": ["uiaa", "alpine", "british", "other"],      # a few routes carry "MD+" or "VS 4c"
        "present": dict.fromkeys(("grades", "sizes", "descent", "approach", "description"), True),
        "labels": {"sizes": [["Longitud"], ["Largos (desglose de la comunidad)", "Largos"]], "descent": [["Rápeles"], ["Cuerda"], ["Descenso", "DESCENSO"]],
                   "approach": [["Aproximación", "APROXIMACIÓN"], ["Cómo llegar"], ["Parking"]], "description": [["Descripción"]]},
        "types": {"/via/": "one", "/zona/": "several", "/escalada/": "several"}},
    "camptocamp.org": {
        "pages": "gold", "systems": ["french", "alpine"], "may": ["uiaa", "aid", "other"],
        "present": dict.fromkeys(("grades", "sizes", "descent", "approach", "protection", "description"), True),
        "labels": {"grades": [C2C["global_rating"], C2C["rock_free_rating"], C2C["rock_required_rating"]],
                   "sizes": [C2C["height_diff_difficulties"], C2C["height_diff_up"]], "protection": [C2C["equipment_rating"], C2C["gear"]],
                   "description": [C2C["description"], C2C["route_history"]]},
        "types": {"/routes/": "one"}},
    "ukclimbing.com": {
        "pages": "gold", "systems": ["british", "french"], "may": ["uiaa", "yds", "alpine", "aid", "ewbank", "other"],
        "present": dict.fromkeys(("grades", "sizes", "description"), True), "labels": {}, "types": {"/logbook/crags/": "one"}},
    "multi-pitch.com": {
        "pages": "gold", "systems": ["british"], "may": ["uiaa", "french", "yds", "alpine", "ewbank", "other"],
        "present": dict.fromkeys(("grades", "sizes", "descent", "approach", "description"), True),
        "labels": {"grades": [["Grade"]], "sizes": [["Length"], ["Pitches"]], "approach": [["Approach", "Approach & Descent Information"]],
                   "descent": [["Descent", "Approach & Descent Information", "Abseil Required", "Abseil"]]},
        "types": {"/climbs/": "one"}},
    "enlavertical.com": {
        "pages": "captures", "systems": ["french"], "may": ["uiaa", "aid", "other"], "present": {"grades": True},
        "labels": {"grades": [["Grado"]], "sizes": [["Longitud"], ["Nº largos"]], "approach": [["Aproximación"]],
                   "protection": [["Equipamiento"], ["Material necesario"]], "description": [["Aperturista"]]},
        "types": {"/vias/": "one", "/sectors/": "several", "/escuelas/": "several"}},
}


def _from_gold(domain: str) -> list[dict]:
    """Pages of the tuning half only."""
    from research.core import evalkit
    seen = {}
    for agent in ("description", "descent"):
        for it in evalkit.load_gold(agent, "dev") or []:
            if it.get("domain") == domain:
                seen.setdefault(it["input"]["url"], it["input"]["text"])
    found = [{"url": u, "text": t, "_len": len(t)} for u, t in sorted(seen.items())]
    return study.cut(study.spread(found, study.SAMPLE_PAGES))


def _from_captures(domain: str) -> list[dict]:
    best: list[dict] = []
    for key in sorted(k for k in store.list_keys("research") if k.endswith("/leads.json")):
        got = study.sample(key[len("research/"):-len("/leads.json")], domain)
        best = got if len(got) > len(best) else best
    return best


PAGES = {"crawl": study.stored_sample, "gold": _from_gold, "captures": _from_captures}


def in_sample(label: str, texts: list[str]) -> bool:
    return any(re.search(rf"(?<!\w){re.escape(ws(label))}(?!\w)", t) for t in texts)


def item(domain: str, site: dict, pages: list[dict]) -> dict:
    from research.core import evalkit
    pages = [{"url": p["url"], "text": p["text"]} for p in pages]
    texts = [ws(p["text"]) for p in pages]
    labels = {t: [g for g in groups if any(in_sample(x, texts) for x in g)] for t, groups in site["labels"].items()}
    return {"id": f"study-{domain}", "source": domain, "kind": evalkit.domain_kind(domain), "domain": domain,
            "input": {"domain": domain, "pages": pages},
            "expected": {"grade_systems": site["systems"], "may": site["may"], "present": site["present"],
                         "labels": {t: g for t, g in labels.items() if g}, "types": site["types"], "pages": pages}}


def half(domain: str) -> str:
    return "dev" if int(hashlib.sha256(f"source-study:{domain}".encode()).hexdigest(), 16) % 2 == 0 else "test"


def build(pages=None) -> dict:
    rows, split = [], {"dev": [], "test": []}
    for domain, site in SITES.items():
        got = (pages or PAGES[site["pages"]])(domain)
        if not got:
            continue
        rows.append(item(domain, site, got))
        split[half(domain)].append(rows[-1]["id"])
    store.write_bytes(f"{OUT}/items.jsonl", "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows).encode())
    store.write_json(f"{OUT}/split.json", split)
    return {"sites": len(rows), "calls_per_test": {k: len(v) for k, v in split.items()}, "split": split}


if __name__ == "__main__":
    print(json.dumps(build(), indent=1))
