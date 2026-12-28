"""Build the leftovers test by construction: facts are taken OUT of a page's record, so they
are known leftovers.

A page's record is what the page reader answered for it when the seven topics were tested
(the replies kept under _cache/page-reader/): no model is called here. Only pages of the
TUNING half of the routes gold are used. From the record of a page with one route:

    <page>-planted    up to PER_PAGE facts are removed (a height, the first ascent, the aspect,
                      the descent...). Each is a fact the agent must list.
    <page>-complete   the record as it was (every second page). Nothing is known to be left
                      over, but the reader may really have missed something: what the agent
                      lists here is counted, and judged only by reading it.

A fact is planted only when it is really gone: its words (or its number) stand in no other
field of the record (a height that the description also states is not a leftover). Where the
routes gold holds the same fact, the record must agree with it; a disagreement is left out.

    data:_gold/leftovers/items.jsonl   {"id", "source", "kind", "domain", "tags", "input", "expected"}
    data:_gold/leftovers/split.json    a page's items are always in the same half (stable hash)

The pages are the tuning pages of the seven readers. The held-back half of THIS test is unseen
by whoever tunes the leftovers prompt, not by whoever tuned the readers.

    agent/.venv/bin/python research/agents/leftovers/gold.py
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from research.core import store  # noqa: E402
from research.stages.extract import loose, ws  # noqa: E402

OUT = "_gold/leftovers"
PER_PAGE = 3
MAX_PER_SOURCE = 28          # one site must not decide the test
PLAIN = ("first_ascent", "history", "gear", "restriction_text", "access_text")     # the page's words, no quote beside them
VALUED = ("rock_type", "climbing_type")
PROSE_ONLY = ("seepage", "wind", "tide", "season", "hazards", "warnings")       # a scrap of prose ("And dry.") is no fact by itself
MIN_HELD = 12                # a shorter string says nothing about what a record holds


def _h(text: str) -> int:
    return int(hashlib.sha256(f"leftovers:{text}".encode()).hexdigest(), 16)


def strings(o) -> list[str]:
    """Every text in a record: values, quotes and the plain verbatim fields."""
    if isinstance(o, str):
        return [ws(o)] if ws(o) else []
    if isinstance(o, dict):
        return [s for v in o.values() for s in strings(v)]
    if isinstance(o, list):
        return [s for v in o for s in strings(v)]
    return []


def number_key(value, quote: str) -> str | None:
    """The number as the quote prints it."""
    for m in re.finditer(r"\d+(?:[.,]\d+)?", quote):
        if float(m.group(0).replace(",", ".")) == float(value):
            return m.group(0)
    return None


def has(key: str, text: str) -> bool:
    """key stands in text as a whole word, or as a whole number (its unit may be glued on: "260m")."""
    edge = r"(?!\d|[.,]\d)" if key[-1:].isdigit() else r"(?!\w)"
    return re.search(rf"(?<![\w.,]){re.escape(key)}{edge}", text) is not None


def _number(kind, field) -> list[dict]:
    q = ws(field.get("quote") or "")
    k = number_key(field["value"], q)
    return [{"kind": kind, "quote": q, "key": k, "number": True}] if k else []


def _words(kind, entry) -> list[dict]:
    if isinstance(entry, str):
        return [{"kind": kind, "quote": ws(entry), "key": ws(entry), "number": False}]
    q, v = ws(entry.get("quote") or ""), ws(str(entry.get("value") or ""))
    return [{"kind": kind, "quote": q, "key": v if v and v in q else q, "number": False}] if q else []


def groups(rec: dict) -> list[dict]:
    """What can be taken out of a record: {"kind", "drop": [paths], "facts": [...]}."""
    out = []

    def add(kind, drop, facts):
        if facts:
            out.append({"kind": kind, "drop": drop, "facts": facts})
    if rec.get("length"):
        add("length", [("length",)], _number("length", rec["length"]))
    for k, f in (rec.get("heights") or {}).items():
        if f:
            add(k, [("heights", k)], _number(k, f))
    if rec.get("pitch_count") and not rec.get("pitches"):      # a pitch list would still tell the count
        add("pitch_count", [("pitch_count",)], _number("pitch_count", rec["pitch_count"]))
    for k in PLAIN:
        if rec.get(k):
            add(k, [(k,)], _words(k, rec[k]))
    for k in VALUED:
        if rec.get(k):
            add(k, [(k,)], _words(k, rec[k]))
    for k, entries in (rec.get("conditions") or {}).items():
        if entries:
            add(k, [("conditions", k)], [f for e in entries for f in _words(k, e)])
    if (rec.get("approach") or {}).get("time"):
        add("approach_time", [("approach", "time")], _words("approach_time", rec["approach"]["time"]))
    if (rec.get("parking") or {}).get("text"):
        add("parking", [("parking",)], _words("parking", rec["parking"]["text"]))
    p = rec.get("protection") or {}
    if p.get("style") or p.get("fixed_gear"):
        add("protection", [("protection",)], [f for e in (p.get("style") or []) + (p.get("fixed_gear") or []) for f in _words("protection", e)])
    if (rec.get("descent") or {}).get("text"):
        add("descent", [("descent",), ("retreat",), ("abseils_on_route",)], _words("descent", rec["descent"]["text"]))
    for g in out:       # one statement read into several fields is one fact: the longest passage stands for it
        g["facts"] = [f for i, f in enumerate(g["facts"]) if not any(
            f["key"] in o["quote"] and (len(o["key"]), -j) > (len(f["key"]), -i) for j, o in enumerate(g["facts"]) if j != i)]
    # two facts in one printed passage ("260m, 7 pitches.") go together or not at all
    merged: list[dict] = []
    for g in out:
        same = next((m for m in merged if {f["quote"] for f in m["facts"]} & {f["quote"] for f in g["facts"]}), None)
        if same:
            same["drop"] += g["drop"]
            same["facts"] += g["facts"]
            same["kind"] += "+" + g["kind"]
        else:
            merged.append(g)
    return merged


def take_out(rec: dict, group: dict) -> dict:
    """The record without the group's fields, and without flags quoted from the same words."""
    rec = copy.deepcopy(rec)
    for path in group["drop"]:
        node = rec
        for k in path[:-1]:
            node = node.get(k) or {}
        if path[-1] in node:
            node[path[-1]] = [] if isinstance(node[path[-1]], list) else None
    gone = [f["quote"] for f in group["facts"]]
    rec["flags"] = [x for x in rec.get("flags") or [] if not any(ws(x.get("quote") or "") in q or q in ws(x.get("quote") or "") for q in gone)]
    return rec


def still_held(fact: dict, rec: dict) -> bool:
    """Does another field of the record still say it (its number, its words, or a part of them)?"""
    for s in strings(rec):
        if has(fact["key"], s) if fact["number"] or len(fact["key"]) < MIN_HELD else (fact["key"] in s or (len(s) >= MIN_HELD and s in fact["key"])):
            return True
    return False


def agrees(kind: str, fact: dict, gold: dict) -> bool:
    """False when the routes gold holds this fact differently (or says the page has none)."""
    if fact["number"]:
        v = float(fact["key"].replace(",", "."))
        if kind == "length" and "length_m" in gold:
            return gold["length_m"] == v
        if kind == "pitch_count" and "pitches" in gold:
            return gold["pitches"] == v
        if gold.get("heights_m"):
            return gold["heights_m"].get(kind) == v
        return True
    if kind in VALUED and gold.get(kind):
        a, b = loose(gold[kind]), loose(fact["key"])
        return a in b or b in a
    if kind == "climbing_type":       # the reader alone is not enough: it also reads list names as a kind of climbing
        return False
    return len(fact["key"]) >= MIN_HELD or kind not in PROSE_ONLY


def held(rec: dict) -> list[str]:
    return sorted({s for s in strings(rec) if len(s) >= MIN_HELD})


def items_for(page: dict, rec: dict, used: dict[str, int]) -> list[dict]:
    """The items of one page. `used` counts the kinds planted so far, so rare kinds come first."""
    gold = (page["expected"].get("routes") or [{}])[0]
    text = page["input"]["text"]

    def item(tag, rec, facts, kinds):
        return {"id": f"{page['id']}-{tag}", "source": page.get("source"), "kind": page.get("kind"), "domain": page.get("domain"),
                "tags": [tag, *kinds], "input": {"url": page["input"]["url"], "text": text, "records": [rec]},
                "expected": {"facts": facts, "held": held(rec), "page": ws(text), "route": rec["name"]["value"]}}
    out, now, facts, kinds = [], rec, [], []
    for g in sorted(groups(rec), key=lambda g: (used.get(g["kind"], 0), _h(page["id"] + g["kind"]))):
        if len(kinds) == PER_PAGE:
            break
        if any(not agrees(f["kind"], f, gold) or f["quote"] not in ws(text) for f in g["facts"]):
            continue
        after = take_out(now, g)
        good = [f for f in g["facts"] if not still_held(f, after)]
        if len(good) < len(g["facts"]):       # partly held elsewhere: arguable, so not planted
            continue
        now, facts = after, facts + good
        kinds.append(g["kind"])
        used[g["kind"]] = used.get(g["kind"], 0) + 1
    if facts:
        out.append(item("planted", now, facts, kinds))
    if not facts or _h(page["id"] + ":complete") % 2 == 0:
        out.append(item("complete", rec, [], []))
    return out


def stored_record(page: dict) -> dict | None:
    """The page's one route as the page reader answered it, from the kept replies only."""
    from research.stages import topics

    def never(*_):
        raise LookupError("no kept reply for this page")
    try:
        got = topics.process(page["input"], source="gold", call=topics.kept(never), topics=topics.TOPICS)
    except Exception:  # noqa: BLE001  a page not read since the prompts last changed is left out
        return None
    return got["drafts"][0] if len(got["drafts"]) == 1 and not got["topics"]["failed"] else None


def build(pages: list[dict] | None = None, record=stored_record) -> dict:
    from research.core import evalkit
    pages = pages if pages is not None else evalkit.load_gold("description", "dev") or []
    count: dict[str, int] = {}
    used: dict[str, int] = {}
    rows, split, no_record = [], {"dev": [], "test": []}, 0
    for page in sorted(pages, key=lambda p: _h(p["id"])):
        src = page.get("source") or "unknown"
        if count.get(src, 0) >= MAX_PER_SOURCE or len(page["expected"].get("routes") or []) != 1:
            continue
        rec = record(page)
        if rec is None:
            no_record += 1
            continue
        count[src] = count.get(src, 0) + 1
        its = items_for(page, rec, used)
        rows += its
        # one site's language versions of a route stand together: the half follows the route, not the page
        route = re.sub(r"-[a-z]{2}$", "", page["id"])
        split["dev" if _h("half:" + route) % 2 == 0 else "test"] += [i["id"] for i in its]
    store.write_bytes(f"{OUT}/items.jsonl", "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows).encode())
    store.write_json(f"{OUT}/split.json", split)
    return {"pages": sum(count.values()), "by_source": count, "no_record": no_record, "items": len(rows), "planted_kinds": used,
            "facts": sum(len(r["expected"]["facts"]) for r in rows), "dev": len(split["dev"]), "test": len(split["test"])}


if __name__ == "__main__":
    print(json.dumps(build(), indent=1))
