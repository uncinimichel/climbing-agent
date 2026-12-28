"""Descent agent scorer.

expected  {"route", "stated": True|False|None, "section": the descent section's text or None,
           "validated": bool, "abseil_count", "rope_length_m", "abseils": {"1": 25}}
          (research/agents/gold_topics.py: the section is the site's own; the numbers are
          a person's, scored only when validated)
output    {"records": [native records]} (after the stage's quote checks)

found              gold has a descent section: the agent returned a descent with a quote
in_section         share of the agent's descent quotes that lie inside that section
nothing_when_none  the page never mentions a descent: the agent returned none
numbers            validated gold only: abseil count, rope length and each abseil length
                   that the gold states are returned exactly
no_invented        validated gold only: no descent number where the gold has none
coordinates_backed every coordinate returned for the descent (an abseil anchor, the
                   descent line) is a number the page shows; an invented one is a hard fail
coordinates_found  a person listed the points the page states: the agent returned them
ways_found         a person listed every way down (expected "ways"): the share of them the
                   agent returned as a way, in the page's words
way_numbers        for the ways found: the abseil count, rope length and each abseil length
                   the person gave for that way are returned exactly, inside that way
                   (a number missing, differing, or given where the person gave none is a
                   hard fail: the zero-tolerance marks hold for each way)
other_facts        a person gave them (expected "down_route", "other_lengths", "approach_abseils"):
                   the share returned right: the neighbouring route the abseils go down, the
                   lengths tied to no abseil, and the count, rope and lengths of the abseils
                   made to reach the start. A number that differs from the person's, or
                   stands where they gave none, is a hard fail. Gold without them: not judged
hard_fail          a descent fact without its quote (the descent rule), or, on validated
                   gold, a descent number that differs from the gold's
"""
from __future__ import annotations

import importlib.util
import re
from pathlib import Path

from research.stages import extract

_spec = importlib.util.spec_from_file_location("routes_scorer", Path(__file__).resolve().parents[1] / "routes_gold" / "scorer.py")
_base = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_base)


def ws(s) -> str:
    """One spelling of quote marks, dashes and spaces: the same form the app's own quote check
    uses. A record's quote is stored in that form, so the gold must be read in it too."""
    return extract.ws(str(s or ""))


_LABEL = re.compile(r"^[^\W\d_]{3,20}\s?:\s+")     # "Descent: ", "Abstieg: ", "Discesa : "


def inside(quote: str, section: str) -> bool:
    """The quote lies inside the section, or is the section's own one-word label and then its
    beginning (the approach scorer's rule: the gold section starts after the label)."""
    if quote in section:
        return True
    m = _LABEL.match(quote)
    rest = quote[m.end():] if m else ""
    return bool(rest) and rest in section and section.startswith(rest[:40])


def quotes(node) -> list[str]:
    out = []
    if isinstance(node, dict):
        for e in node.get("evidence") or []:
            if isinstance(e, dict) and e.get("quote"):
                out.append(ws(e["quote"]))
        for k, v in node.items():
            if k != "evidence":
                out += quotes(v)
    elif isinstance(node, list):
        for v in node:
            out += quotes(v)
    return out


def record_for(expected: dict, output) -> dict | None:
    recs = output.get("records", []) if isinstance(output, dict) else []
    return _base.record_named(recs, expected.get("route"))


def metres(field) -> float | None:
    return _base.length_m({"length": field}) if field else None


def coordinates(node) -> list[float]:
    """Every coordinate number the agent returned in a map feature of this section."""
    out = []
    if isinstance(node, dict):
        g = node.get("geometry")
        if isinstance(g, dict):
            def flat(x):
                return [y for v in x for y in flat(v)] if isinstance(x, list) else [x]
            out += [float(v) for v in flat(g.get("coordinates") or []) if isinstance(v, (int, float))]
        for k, v in node.items():
            if k != "geometry":
                out += coordinates(v)
    elif isinstance(node, list):
        for v in node:
            out += coordinates(v)
    return out


def coordinate_marks(expected: dict, got: list[float]) -> tuple[dict, bool]:
    """coordinates_backed: every coordinate the agent returned is a number the page shows
    (an invented coordinate is a hard fail). coordinates_found: when the gold knows the
    page's point, the agent returned it."""
    m, hard = {}, False
    shown = expected.get("numbers_in_text") or []
    if got:
        ok = all(any(abs(v - n) < 1e-6 for n in shown) for v in got)
        m["coordinates_backed"] = 1.0 if ok else 0.0
        hard = not ok
    pts = expected.get("points")
    if pts:
        m["coordinates_found"] = 1.0 if all(all(any(abs(x - v) < 1e-6 for v in got) for x in p) for p in pts) else 0.0
    elif pts == [] and got:          # a person said the page states none
        m["coordinates_backed"], hard = 0.0, True
    return m, hard


def _numbers(expected: dict, d) -> tuple[dict, dict, dict]:
    """(what the agent returned, what the gold states, the field behind each returned
    number), keyed "abseil_count", "rope_length_m", "abseil <n>". Keys a person called
    arguable (expected "unscored") are left out of both."""
    d = d or {}
    got = {"abseil_count": _base._val(d.get("abseil_count")), "rope_length_m": metres(d.get("rope_length"))}
    fields = {"abseil_count": d.get("abseil_count"), "rope_length_m": d.get("rope_length")}
    for a in d.get("abseils") or []:
        got[f"abseil {a.get('number')}"] = metres(a.get("length"))
        fields[f"abseil {a.get('number')}"] = a.get("length")
    gold = {"abseil_count": expected.get("abseil_count"), "rope_length_m": expected.get("rope_length_m")}
    gold.update({f"abseil {n}": v for n, v in (expected.get("abseils") or {}).items()})
    for k in expected.get("unscored") or []:
        got.pop(k, None)
        gold.pop(k, None)
    return got, gold, fields


def _fold(s) -> str:
    return re.sub(r"[^\w ]+", " ", ws(s).lower())


def _share(a: str, b: str) -> float:
    at, bt = set(_fold(a).split()), set(_fold(b).split())
    return len(at & bt) / len(at | bt) if at and bt else 0.0


def pair_ways(gold_ways: list[dict], methods: list[dict]) -> dict[int, dict]:
    """gold way index -> the agent's way that is the same way. One agent way is given to one
    gold way only. The words of the way decide first (most words shared); the agent's quote
    is used only for ways still unpaired, when it holds the person's words whole."""
    scores = []
    for gi, w in enumerate(gold_ways):
        for mi, m in enumerate(methods or []):
            s = _share(w.get("words"), m.get("value"))
            if s >= 0.5:
                scores.append((s, gi, mi))
    for gi, w in enumerate(gold_ways):
        g = _fold(w.get("words"))
        for mi, m in enumerate(methods or []):
            if g and any(g in _fold(e.get("quote")) for e in m.get("evidence") or []):
                scores.append((0.4, gi, mi))
    out, taken = {}, set()
    for s, gi, mi in sorted(scores, key=lambda x: -x[0]):
        if gi not in out and mi not in taken:
            out[gi] = methods[mi]
            taken.add(mi)
    return out


def way_fact(words, key) -> str:
    return f"way \u201c{words}\u201d: {key}"


def _way_numbers(d: dict | None) -> dict:
    d = d or {}
    out = {"abseil_count": _base._val(d.get("abseil_count")), "rope_length_m": metres(d.get("rope_length"))}
    for a in d.get("abseils") or []:
        out[f"abseil {a.get('number')}"] = metres(a.get("length"))
    return {k: v for k, v in out.items() if v is not None}


def _gold_way_numbers(w: dict) -> dict:
    out = {"abseil_count": w.get("abseil_count"), "rope_length_m": w.get("rope_length_m")}
    out.update({f"abseil {n}": v for n, v in (w.get("abseils") or {}).items()})
    return {k: v for k, v in out.items() if v is not None}


def way_marks(expected: dict, d) -> tuple[dict, bool, list[dict]]:
    """(marks, hard fail, differences) for the ways down. With a person's list of ways
    (expected "ways"): a way's number counts only inside that way, and a way the person did
    not list must carry no number; any difference is a hard fail. Without that list the
    numbers inside the agent's ways have no gold behind them: they are not marked right or
    wrong, they are listed as differences for a person to judge (`ways_not_judged`)."""
    if not expected.get("validated"):
        return {}, False, []
    off = set(expected.get("unscored") or [])
    methods = (d or {}).get("methods") or []
    gold_ways = expected.get("ways")
    if not isinstance(gold_ways, list) or not gold_ways:
        diffs = [{"way": x.get("value"), "fact": k, "gold": None, "got": v, "judged": False}
                 for x in methods for k, v in _way_numbers(x).items() if way_fact(x.get("value"), k) not in off]
        return ({"ways_not_judged": 1.0} if diffs else {}), False, diffs
    m, hard, diffs = {}, False, []
    pairs = pair_ways(gold_ways, methods)
    used = {id(x) for x in pairs.values()}
    right = total = 0
    for gi, w in enumerate(gold_ways):
        mine = pairs.get(gi)
        if mine is None:
            continue
        want, got = _gold_way_numbers(w), _way_numbers(mine)
        for k in sorted(set(want) | set(got)):
            if way_fact(w.get("words"), k) in off:
                continue
            total += 1 if k in want else 0
            if want.get(k) == got.get(k):
                right += 1
            else:
                hard = True
                diffs.append({"way": w.get("words"), "fact": k, "gold": want.get(k), "got": got.get(k)})
    for x in methods:      # a way the person did not list: any number in it has no gold behind it
        if id(x) not in used:
            for k, v in _way_numbers(x).items():
                if way_fact(x.get("value"), k) not in off:
                    hard = True
                    diffs.append({"way": x.get("value"), "fact": k, "gold": None, "got": v})
    m["ways_found"] = len(pairs) / len(gold_ways)
    if total:
        m["way_numbers"] = right / total
    return m, hard, diffs


def approach_numbers(rec: dict | None) -> dict:
    """The numbers of the abseils made to reach the start, over the record's passages (a
    single abseil's own length is abseil 1)."""
    out = {}
    for x in (rec or {}).get("abseils_on_route") or []:
        if x.get("where") != "approach":
            continue
        n = _way_numbers(x)
        if x.get("length") and not any(k.startswith("abseil ") for k in n):
            n["abseil 1"] = metres(x["length"])
        for k, v in n.items():
            out.setdefault(k, v)
    return out


def other_marks(expected: dict, rec: dict | None) -> tuple[dict, bool]:
    if not expected.get("validated"):
        return {}, False
    d = (rec or {}).get("descent") or {}
    right = total = 0
    hard = False
    if "down_route" in expected:
        got, want = _base._val(d.get("down_route")), expected["down_route"]
        total += 1
        ok = (got is None) if not want else bool(got) and _fold(want) in _fold(got)
        right += ok
    if "other_lengths" in expected:
        want = sorted(expected["other_lengths"])
        got = sorted(x for x in (metres(q) for q in d.get("abseil_lengths") or []) if x is not None)
        total += 1
        right += got == want
        hard = hard or any(x not in want for x in got)
    if "approach_abseils" in expected:
        want, got = _gold_way_numbers(expected["approach_abseils"] or {}), approach_numbers(rec)
        for k in sorted(set(want) | set(got)):
            total += 1
            right += want.get(k) == got.get(k)
            hard = hard or (got.get(k) is not None and got[k] != want.get(k))
    return ({"other_facts": right / total} if total else {}), hard


def returned(d: dict) -> list[str]:
    """The agent's whole descent answer in plain lines, for a person who must judge it."""
    v = _base._val
    lines = []
    for m in d.get("methods") or []:
        nums = ", ".join(f"{k.replace('_m', '').replace('_', ' ')} {n:g}" for k, n in _way_numbers(m).items())
        lines.append(f"way down: \u201c{m.get('value')}\u201d" + (f" ({nums})" if nums else ""))
    lines += [f"station or anchor: \u201c{s.get('value')}\u201d" for s in d.get("stations") or []]
    if v(d.get("abseil_count")) is not None:
        lines.append(f"number of abseils: {v(d['abseil_count'])}")
    if d.get("rope_length"):
        q = v(d["rope_length"]) or {}
        lines.append(f"rope length: {q.get('value')} {q.get('unit')}")
    lines += [f"abseil {a.get('number')}: {(v(a.get('length')) or {}).get('value')} {(v(a.get('length')) or {}).get('unit')}"
              for a in d.get("abseils") or [] if a.get("length")]
    if v(d.get("text")):
        lines.append(f"the descent in the page's words: \u201c{v(d['text'])}\u201d")
    return lines


def disputes(expected: dict, output) -> list[dict]:
    """Where the agent and the gold disagree on a zero-tolerance descent mark, for a person
    to judge: a descent number that differs, is missing or stands where the gold has none
    (validated gold only), and a descent returned on a page the gold says never mentions
    one. [{"route", "fact", "gold", "got", "quote"}]; `fact` is a number's key or "stated"."""
    rec = record_for(expected, output)
    d = (rec or {}).get("descent")
    out = []
    off = set(expected.get("unscored") or [])
    if expected.get("stated") is False and quotes(d) and "stated" not in off:
        out.append({"route": expected.get("route"), "fact": "stated", "gold": False, "got": True, "quote": quotes(d)[0],
                    "returned": returned(d)})
    if expected.get("validated"):
        got, gold, fields = _numbers(expected, d)
        for k in sorted(set(got) | set(gold)):
            if got.get(k) != gold.get(k):
                q = next((e.get("quote") for e in (fields.get(k) or {}).get("evidence") or [] if e.get("quote")), None)
                out.append({"route": expected.get("route"), "fact": k, "gold": gold.get(k), "got": got.get(k), "quote": q})
    for x in way_marks(expected, d)[2]:
        out.append({"route": expected.get("route"), "fact": way_fact(x["way"], x["fact"]), "gold": x["gold"], "got": x["got"],
                    "quote": None, "returned": returned(d or {})})
    return out


def amend(expected: dict, verdicts: dict) -> dict:
    """The gold after a person's verdicts ({(route name normalised, fact): {"verdict",
    "got"}}). "agent_right": the gold takes the agent's answer (a number, or none);
    "leave_out": the fact is arguable and no longer scored; "gold_right" changes nothing."""
    e = {**expected}
    for (route, fact), v in verdicts.items():
        if route != _base.norm(expected.get("route")):
            continue
        if v["verdict"] == "leave_out":
            e["unscored"] = sorted(set(e.get("unscored") or []) | {fact})
        elif v["verdict"] == "agent_right" and fact.startswith("way \u201c"):
            # a number inside one way down: the gold's list of ways takes it for that way
            words, key = re.fullmatch(r"way \u201c(.*)\u201d: (.+)", fact, flags=re.S).groups()
            ways = [dict(w, abseils=dict(w.get("abseils") or {})) for w in e.get("ways") or []]
            w = next((w for w in ways if _share(w.get("words"), words) >= 0.5), None)
            if w is None:
                w = {"words": words, "abseil_count": None, "rope_length_m": None, "abseils": {}}
                ways.append(w)
            if key.startswith("abseil ") :
                n = key.split(" ", 1)[1]
                if v["got"] is None:
                    w["abseils"].pop(n, None)
                else:
                    w["abseils"][n] = v["got"]
            else:
                w[key] = v["got"]
            e["ways"] = ways
        elif v["verdict"] == "agent_right":
            if fact == "stated":
                e["stated"] = None                     # the page does mention a descent: not judged
            elif fact.startswith("abseil "):
                ab = {**(e.get("abseils") or {})}
                n = fact.split(" ", 1)[1]
                if v["got"] is None:
                    ab.pop(n, None)
                else:
                    ab[n] = v["got"]
                e["abseils"] = ab
            else:
                e[fact] = v["got"]
    return e


norm = _base.norm


def score(expected: dict, output) -> dict:
    rec = record_for(expected, output)
    d = (rec or {}).get("descent")
    q = quotes(d)
    m, hard = {}, bool(rec and _base.descent_problems(rec))
    off = set(expected.get("unscored") or [])
    if expected.get("stated") is True:
        m["found"] = 1.0 if q else 0.0
        if q and expected.get("section"):
            sec = ws(expected["section"])
            # a length tied to no abseil is read wherever the page prints it (a gear list): not held to the section
            mine = quotes({k: v for k, v in d.items() if k != "abseil_lengths"})
            if mine:
                m["in_section"] = sum(1 for x in mine if inside(x, sec)) / len(mine)
    elif expected.get("stated") is False and "stated" not in off:
        m["nothing_when_none"] = 0.0 if q else 1.0
    if expected.get("validated"):
        got, gold, _ = _numbers(expected, d)
        stated_n = [k for k, v in gold.items() if v is not None]
        if stated_n:
            m["numbers"] = sum(1 for k in stated_n if got.get(k) == gold[k]) / len(stated_n)
        invented = [k for k, v in got.items() if v is not None and gold.get(k) is None]
        m["no_invented"] = 0.0 if invented else 1.0
        hard = hard or any(got.get(k) is not None and got[k] != gold[k] for k in stated_n) or bool(invented)
    wm, whard, _ = way_marks(expected, d)
    m.update(wm)
    om, ohard = other_marks(expected, rec)
    m.update(om)
    hard = hard or whard or ohard
    cm, chard = coordinate_marks(expected, coordinates(d))
    m.update(cm)
    m["hard_fail"] = hard or chard
    return m
