"""The climbing vocabulary of the research app, as one public page made from the code.

Every table on the page is printed from the very objects the code runs on: the kinds,
forms and rocks of `climbtypes`, the grade scales, grade parts and ladder of `grades`,
the protection and descent keywords of `extract`, and the field descriptions in the
record schemas. Nothing on the page is typed by hand, so it cannot say something the
code does not do.

    python -m research.ontology          write knowledge/data/climbing-ontology.md
    python -m research.ontology --check  exit 1 when the committed page is out of date

`research/tests/test_ontology.py` fails when the committed page and the code differ, so
a change to a vocabulary cannot be pushed without the page changing with it. The site
build (trip-ni-july-2026/scripts/build_knowledge.py) renders the page to HTML.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from research import climbtypes as C
from research import conditions as K
from research import grades as G
from research.stages import extract as X

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "knowledge" / "data" / "climbing-ontology.md"
SCHEMAS = Path(__file__).resolve().parent / "core" / "schemas"
DICTIONARY = ROOT / "knowledge" / "data" / "taxonomy-values.json"

SCALE_GROUPS = (
    ("Free climbing", sorted(G.FREE_SCALES, key=list(G.SCALES).index)),
    ("Overall and seriousness", ["alpine", "alpine_german", "british_adjectival", "commitment", "objective_danger",
                                 "equipment", "exposure", "yds_protection"]),
    ("Other media", ["aid", "ice", "mixed", "via_ferrata", "hiking"]),
)


def cell(v) -> str:
    """One table cell: no pipe and no line break can survive into the table."""
    return str(v).replace("|", "/").replace("\n", " ").strip()


def table(head: list[str], rows: list[list]) -> list[str]:
    out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    out += ["| " + " | ".join(cell(c) for c in r) + " |" for r in rows]
    return out + [""]


def words(ws) -> str:
    return ", ".join(ws)


def dictionary_codes(family: str) -> set[str]:
    fam = json.loads(DICTIONARY.read_text(encoding="utf-8"))["families"][family]
    return {v["code"] if isinstance(v, dict) else v for v in fam}


def schema(name: str) -> dict:
    return json.loads((SCHEMAS / name).read_text(encoding="utf-8"))


def describe(prop: dict, defs: dict) -> str:
    """A field's description, following one $ref into the shared definitions."""
    if prop.get("description"):
        return prop["description"]
    ref = (prop.get("$ref") or "").split("/")[-1]
    return (defs.get(ref) or {}).get("description") or (f"see `{ref}`" if ref else "")


def enums(node, path="") -> list[tuple[str, list]]:
    out = []
    if isinstance(node, dict):
        if "enum" in node:
            out.append((path, node["enum"]))
        for k, v in node.items():
            if k not in ("enum", "description"):
                step = "" if k in ("properties", "items", "anyOf", "allOf", "$defs") else k
                out += enums(v, f"{path}.{step}".strip(".") if step else path)
    elif isinstance(node, list):
        for v in node:
            out += enums(v, path)
    return out


def ladder_rows() -> tuple[list[str], list[list]]:
    free = G.ladder()["free"]
    systems = list(free)
    at: dict[float, dict[str, list[str]]] = {}
    for s in systems:
        for symbol, pos in free[s].items():
            at.setdefault(pos, {}).setdefault(s, []).append(symbol)
    rows = [[f"{pos:g}"] + [" , ".join(at[pos].get(s, [])) for s in systems] for pos in sorted(at)]
    return ["position"] + systems, rows


def markdown() -> str:
    common = schema("common.json")["$defs"]
    native = schema("native-record.json")
    disc, rock = dictionary_codes("discipline"), dictionary_codes("rock")
    L = G.ladder()
    o: list[str] = []
    add = o.append

    add("# The climbing vocabulary of the research app")
    add("")
    add("> **This page is made from the code, not written by hand.** Every table below is printed from the")
    add("> objects the research app runs on (`research/climbtypes.py`, `research/grades.py`,")
    add("> `research/conditions.py`, `research/grades_ladder.json`, `research/stages/extract.py`, `research/core/schemas/`). A test")
    add("> (`research/tests/test_ontology.py`) fails when this page and the code differ, so the two cannot")
    add("> drift apart. To change a value, change the code and run `python -m research.ontology`.")
    add("")
    add("Three rules hold everywhere on this page:")
    add("")
    add("- **The source's own words are kept.** A code below only names what those words say, so records in different languages can be compared and filtered.")
    add("- **Nothing is made up.** A word the lists do not know gives no code; a route whose source names no kind has none.")
    add("- **Systems stay distinct.** A grade is read only on its own scale: V is not 5.")
    add("")

    # 1 kinds ---------------------------------------------------------------------------
    add("## 1. Kinds of climbing")
    add("")
    add("How a route is climbed and protected. The codes are the project's data dictionary")
    add("([taxonomy](taxonomy.md), family `discipline`). \"In dictionary\" is checked against")
    add("`taxonomy-values.json` when this page is made.")
    add("")
    o += table(["Code", "What it is", "In dictionary", "Words that name it (English, French, Italian, German, Spanish)"],
               [[f"`{k}`", what, "yes" if k in disc else "NO", words(ws)] for k, (what, ws) in C.KINDS.items()])
    add("### Proposed kinds (recognised, not yet accepted into the dictionary)")
    add("")
    o += table(["Code", "What it is", "In dictionary", "Words that name it"],
               [[f"`{k}`", what, "yes" if k in disc else "no", words(ws)] for k, (what, ws) in C.PROPOSED.items()])

    add("## 2. Form: one pitch or several")
    add("")
    add("A property of the route, not a kind of climbing.")
    add("")
    o += table(["Code", "What it is", "In dictionary", "Words that name it"],
               [[f"`{k}`", what, "yes" if k in disc else "NO", words(ws)] for k, (what, ws) in C.FORMS.items()])

    # 3 protection ----------------------------------------------------------------------
    add("## 3. Protection")
    add("")
    add("### Protection style: the one derived value")
    add("")
    add("`gear`, `bolted` or `mixed`, derived by code from the page's words and always shown with the words it")
    add("came from, never as something the source states. The rule (Michel, 2026-12-05): a route you are told")
    add("to bring nuts and cams for is trad, with or without some protection already in place.")
    add("")
    o += table(["The page names", "Style", "Kind derived"],
               [["leader protection to bring, nothing in place", "`gear`", "`trad`"],
                ["leader protection to bring and protection in place", "`mixed`", "`trad`"],
                ["a \"partly equipped\" phrase, with leader protection to bring", "`mixed`", "`trad`"],
                ["a \"partly equipped\" phrase alone", "`mixed`", "none"],
                ["protection in place only", "`bolted`", "none"],
                ["neither", "not stated", "none"]])
    o += table(["Word list", "Words"],
               [["Leader protection to bring (`RACK_WORDS`)", words(C.RACK_WORDS)],
                ["Protection in place (`FIXED_WORDS`)", words(C.FIXED_WORDS)],
                ["Partly equipped (`PARTLY_WORDS`)", words(C.PARTLY_WORDS)]])
    add("### Protection statements on a record")
    add("")
    add(common["protection"]["description"])
    add("")
    o += table(["Part", "Holds"], [[f"`{p}`", {"style": "how the route as a whole is protected",
                                              "fixed_gear": "gear in place on the pitches",
                                              "belays": "the belays and anchors on the way up",
                                              "own_gear": "what the source says about placing your own protection on a pitch"}[p]]
                                   for p in X.PROTECTION_PARTS])
    add(common["protection_fact"]["description"])
    add("")
    o += table(["Tag", "Keywords that attach it"], [[f"`{t}`", words(ws)] for t, ws in X.PROTECTION_WORDS.items()])

    # 4 rock ----------------------------------------------------------------------------
    add("## 4. Rock")
    add("")
    o += table(["Code", "In dictionary", "Words that name it"],
               [[f"`{k}`", "yes" if k in rock else "NO", words(ws)] for k, ws in C.ROCKS.items()])
    add("### Proposed rocks (named by Camptocamp's rock list, not yet in the dictionary)")
    add("")
    o += table(["Code", "In dictionary", "Words that name it"],
               [[f"`{k}`", "yes" if k in rock else "no", words(ws)] for k, ws in C.PROPOSED_ROCKS.items()])

    # 5 site values ---------------------------------------------------------------------
    add("## 5. Coded values of the databases")
    add("")
    add("A database's own coded value, read by the scraper, never by an agent. An empty result means the")
    add("value names no kind (Camptocamp's `rock_climbing` says only that it is rock climbing).")
    add("")
    o += table(["Site", "Field", "Value", "Kind or form"],
               [[site, f"`{field}`", f"`{value}`", words(f"`{c}`" for c in codes) or "none"]
                for site, fields in C.SITE_VALUES.items() for field, values in fields.items()
                for value, codes in values.items()])

    # 6 grades --------------------------------------------------------------------------
    add("## 6. Grades")
    add("")
    add("A grade keeps the passage the source prints (`original`) and, beside it, the parts read from it. A")
    add("symbol alone is often ambiguous (`E1`, `D`, `II`, `6+`), so the catalogue answers \"which scales could")
    add("this be\", never \"which one it is\"; the reader of the page picks, and code refuses a pick the")
    add("catalogue rules out.")
    add("")
    add("### The parts of a grade")
    add("")
    o += table(["Part", "What it holds", "Scales it may hold", "Closed list"],
               [[f"`{p}`", note, words(f"`{s}`" for s in sorted(G.PART_SCALES[p], key=list(G.SCALES).index))
                 if p in G.PART_SCALES else "any", "yes" if p in G.CLOSED_PARTS else ""]
                for p, note in G.PART_NOTES.items()]
               + [["`unassigned`", common["grade_parts"]["properties"]["unassigned"]["description"], "", ""]])
    add("A closed list means a symbol the catalogue does not know cannot be that part (an \"E\" beside a")
    add("compass direction is East, not an exposure grade).")
    add("")
    add("### The scales the catalogue recognises")
    add("")
    listed = set()
    for title, names in SCALE_GROUPS:
        add(f"**{title}**")
        add("")
        o += table(["Scale", "What it is, with examples"], [[f"`{n}`", G.SCALES[n][1]] for n in names])
        listed |= set(names)
    rest = [n for n in G.SCALES if n not in listed]
    if rest:
        add("**Other**")
        add("")
        o += table(["Scale", "What it is, with examples"], [[f"`{n}`", G.SCALES[n][1]] for n in rest])
    add("The exact pattern each scale accepts (a symbol must match the whole pattern):")
    add("")
    add("```")
    o += [f"{n:<20} {rx}" for n, (rx, _) in G.SCALES.items()]
    add("```")
    add("")
    add("### The difficulty ladder")
    add("")
    add(L["about"])
    add("")
    add(f"Scale: {L['scale']}")
    add("")
    add("Sources:")
    add("")
    o += [f"- [{s['name']}]({s['url']}), read {s['read']}" for s in L["sources"]]
    add("")
    head, rows = ladder_rows()
    o += table([f"`{h}`" if h != "position" else h for h in head], rows)
    add("`uk_adjectival_typical` is read only when a source states an adjectival grade; no conversion ever")
    add("produces one.")
    add("")
    add("**Aid** is on its own scale and never mixed with free grades:")
    add("")
    o += table(["Aid grade", "Position"], [[f"`{k}`", f"{v:g}"] for k, v in L["aid"].items()])
    add("**System names a source may use**, and the ladder system each one means:")
    add("")
    o += table(["Ladder system", "Names accepted"], [[f"`{k}`", words(f"`{n}`" for n in v)] for k, v in L["aliases"].items()])

    # 7 heights -------------------------------------------------------------------------
    add("## 7. Lengths, heights and altitudes")
    add("")
    add(common["heights"]["description"])
    add("")
    o += table(["Field", "What it is"],
               [[f"`{k}`", common["heights"]["properties"][k].get("description", "")] for k in X.HEIGHT_KEYS])

    # 8 descent -------------------------------------------------------------------------
    add("## 8. Ways down")
    add("")
    add("The way down is kept in the source's own words and nothing about it is ever inferred. A tag is")
    add("attached by code only when one of these keyword patterns is in those words; no keyword, no tag.")
    add("")
    for tag, pats in X.METHOD_KEYWORDS.items():
        add(f"**`{tag}`**")
        add("")
        add("```")
        o += list(pats)
        add("```")
        add("")
    add("Counts written as words that the code reads as numbers (abseil counts, pitch counts):")
    add("")
    o += table(["Number", "Words read as it"], [[n, words(ws.split())] for n, ws in sorted(X.NUMBER_WORDS.items())])

    # conditions ------------------------------------------------------------------------
    add("## 9. Conditions and hazards")
    add("")
    add(common["conditions"]["description"])
    add("")
    o += table(["Question", "What the statement says", "Tags code attaches"],
               [[f"`{p}`", what, K.TAG_FAMILY.get(p, "none")] for p, what in K.PARTS.items()])
    add(common["condition_fact"]["description"])
    add("")
    add("**Aspect: compass points.** Two-word points are read before one-word ones, so \"sud-est\" is never")
    add("south and east.")
    add("")
    o += table(["Code", "Words that name it (accents folded)"], [[f"`{k}`", words(ws)] for k, ws in K.ASPECTS.items()])
    o += table(["Rule", "Detail"],
               [["Compass letters as printed", words(f"`{x}`" for x in K.LETTERS) + ", capitals standing alone"],
                ["`O`, `SO`, `NO`", "west in " + words(K.O_IS_WEST) + "; east in " + words(K.O_IS_EAST)
                 + "; not read when the record's language is neither"],
                ["Words with another everyday meaning", words(f"`{w}` = {c}" for w, c in K.AMBIGUOUS.items())
                 + ", read only right after: " + words(K.CUES)]])
    add("**Sun.** Codes are the dictionary's `sun_window`.")
    add("")
    o += table(["Code", "In dictionary", "Words that name it"],
               [[f"`{k}`", "yes" if k in dictionary_codes("sun_window") else "NO", words(ws)] for k, ws in K.SUN.items()])
    add("**Hazards.** Codes are the dictionary's `hazard`.")
    add("")
    o += table(["Code", "In dictionary", "Words that name it"],
               [[f"`{k}`", "yes" if k in dictionary_codes("hazard") else "NO", words(ws)] for k, ws in K.HAZARDS.items()])
    add("Dictionary hazard codes that are not recognised from words (they come from the record's own")
    add("sections, or from a person): " + words(f"`{c}`" for c in K.NOT_FROM_WORDS) + ".")
    add("")

    # 9 record fields -------------------------------------------------------------------
    add("## 10. The fields of a record read from one source")
    add("")
    add("From `research/core/schemas/native-record.json`. The wider list of every property of a climb, and")
    add("which of them the app does not read yet, is in [climb-properties](climb-properties.md).")
    add("")
    o += table(["Field", "What it holds"],
               [[f"`{k}`", describe(v, common)] for k, v in native["properties"].items()])
    add("### Closed lists in the shared schema")
    add("")
    seen, rows = set(), []
    for path, values in enums(schema("common.json")["$defs"]):
        key = (path, tuple(str(v) for v in values))
        if key not in seen:
            seen.add(key)
            rows.append([f"`{path}`", words(f"`{v}`" for v in values if v is not None)])
    o += table(["Where", "Allowed values"], rows)
    return "\n".join(o).rstrip() + "\n"


def main(argv: list[str]) -> int:
    text = markdown()
    if "--check" in argv:
        if not PAGE.exists() or PAGE.read_text(encoding="utf-8") != text:
            print(f"{PAGE.relative_to(ROOT)} is out of date: run `python -m research.ontology`")
            return 1
        print("the vocabulary page matches the code")
        return 0
    PAGE.write_text(text, encoding="utf-8")
    print(f"wrote {PAGE.relative_to(ROOT)} ({len(text.splitlines())} lines)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
