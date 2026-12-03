"""How a site recipe READS a page, and the safety rule that decides whether it may.

A site recipe (engine.py) says which pages of a site to fetch. It may also carry reading
instructions, all optional:

    main_selector  CSS selector of the element that holds the content; text outside it is
                   not read (also where capture takes pictures from, as before)
    drop           [{"selector", "why"}]: elements removed as clutter, each with a reason
    headings       [{"selector", "heading"}]: a heading inserted before each matched element
                   (adds structure, removes nothing)

Reading a page with a recipe = the page after those instructions, through
capture.clean_html(mode="minimal") (the default cleaning). Without reading instructions a
recipe reads the plain minimal page.

THE SAFETY RULE (check(), in code, whatever the recipe agent wrote): a recipe's reading
is APPLIED to a site's pages only if, on that site's sample pages, it keeps everything the
plain minimal text gives:

- a sample page with extraction results: every evidence quote and every value as written
  that occurs in the minimal text must occur in the recipe's text (no exceptions);
- a sample page without: every heading, list item, table row and number-with-unit of the
  minimal text must occur in the recipe's text, unless it sits in an element the recipe
  drops with a stated reason (justified, item by item, in the check's report).

Otherwise the recipe is "not applied: would lose ..." and the site's pages are read as the
plain minimal page. At capture time the same structural check runs again on every page
(guarded_text): a page the recipe would cut falls back to minimal on its own. A recipe may
only add structure or remove proven clutter; it is never the reason content is missing.
Human approval (recipe.approve) is still needed before an applied recipe is used.
"""
from __future__ import annotations

import html as htmlmod
import re

from bs4 import BeautifulSoup

from research.core.lineage import now

APPLIED, NOT_APPLIED, NEEDS_BROWSER, NOT_CHECKED = "applied", "not_applied", "needs_browser", "not_checked"
WORDS = {APPLIED: "applied", NOT_APPLIED: "not applied: would lose content", NEEDS_BROWSER: "needs a browser",
         NOT_CHECKED: "not checked yet"}
NUM_UNIT = re.compile(
    r"(?<![\w.,])\d+(?:[.,]\d+)?\s?(?:km|m|mt|metri|metres|meters|metre|meter|ft|feet|h|hr|hrs|hours?|ore|ora|"
    r"min|mins|minutes?|minuti|std|stunden|sl|pitch(?:es)?|tiri|lunghezze|longueurs|largos|seill[aä]ngen|°|%)(?!\w)",
    re.I)
REASON_CAP = 600


def _ws(s: str) -> str:
    from research.stages.extract import ws
    return ws(s)


def has_reading(recipe: dict | None) -> bool:
    r = recipe or {}
    return bool(r.get("main_selector") or r.get("drop") or r.get("headings"))


def site_needs_browser(flags: list) -> bool:
    """The site-level needs-browser tag from its pages' mechanical tags (capture.browser_check):
    at least half of the pages looked at are drawn by script. Used by the pipeline and the eval."""
    flags = [bool(f) for f in flags]
    return bool(flags) and sum(flags) * 2 >= len(flags)


# -- reading ------------------------------------------------------------------------------

def _page(title: str, inner: str) -> bytes:
    return f"<html><head><title>{htmlmod.escape(title)}</title></head><body>{inner}</body></html>".encode()


def _strip_head(text: str) -> str:
    """clean_html's text without its "Title:" / "URL:" lines."""
    lines = text.split("\n")
    while lines and (lines[0].startswith("Title:") or lines[0].startswith("URL:") or not lines[0].strip()):
        lines.pop(0)
    return "\n".join(lines)


def read(raw: bytes, url: str, recipe: dict | None) -> dict:
    """The page read with the recipe: {"text", "dropped": [{"why", "text", "selector"}],
    "outside": str | None (text outside main_selector, not read), "notes": [str]}."""
    from research.stages.capture import clean_html
    if not has_reading(recipe):
        return {"text": clean_html(raw, url, mode="minimal"), "dropped": [], "outside": None, "notes": []}
    soup = BeautifulSoup(raw, "html.parser")
    title = soup.title.get_text(" ", strip=True) if soup.title else ""
    body = soup.body or soup
    notes, dropped, outside = [], [], None
    root = body
    sel = recipe.get("main_selector")
    if sel:
        try:
            found = body.select_one(sel)
        except Exception as e:  # a selector soupsieve cannot parse reads the whole page
            found, notes = None, [f"main_selector {sel!r} is not valid CSS ({type(e).__name__}): whole page read"]
        if found is None and not notes:
            notes.append(f"main_selector {sel!r} matches nothing on this page: whole page read")
        if found is not None and found is not body:
            marker = soup.new_tag("recipe-main-marker")
            found.replace_with(marker)
            outside = _strip_head(clean_html(_page(title, str(body)), url, mode="minimal"))
            marker.replace_with(found)
            root = found
    for d in recipe.get("drop") or []:
        try:
            els = root.select(d["selector"])
        except Exception as e:
            notes.append(f"drop selector {d['selector']!r} is not valid CSS ({type(e).__name__}): ignored")
            continue
        for el in els:
            if getattr(el, "decomposed", False):   # inside an element dropped just before
                continue
            dropped.append({"selector": d["selector"], "why": (d.get("why") or "").strip(),
                            "text": _strip_head(clean_html(_page("", str(el)), url, mode="minimal"))})
            el.decompose()
    for hd in recipe.get("headings") or []:
        try:
            els = root.select(hd["selector"])
        except Exception as e:
            notes.append(f"heading selector {hd['selector']!r} is not valid CSS ({type(e).__name__}): ignored")
            continue
        for el in els:
            tag = soup.new_tag("h2")
            tag.string = hd["heading"]
            el.insert_before(tag)
    inner = "".join(str(c) for c in root.contents) if root is not soup else str(root)
    return {"text": clean_html(_page(title, inner), url, mode="minimal"), "dropped": dropped,
            "outside": outside, "notes": notes}


def recipe_text(raw: bytes, url: str, recipe: dict | None) -> str:
    return read(raw, url, recipe)["text"]


# -- what the plain text gives ---------------------------------------------------------------

def structure_items(text: str) -> list[tuple[str, str]]:
    """Headings, list items, table rows and numbers-with-units of a cleaned text:
    [(kind, text)], each once, in order. The "Title:"/"URL:" lines are not items."""
    out, seen = [], set()

    def add(kind, s):
        s = s.strip()
        key = (kind, _ws(s))
        if s and key not in seen:
            seen.add(key)
            out.append((kind, s))
    for ln in _strip_head(text).split("\n"):
        s = ln.strip()
        if not s:
            continue
        if s.startswith("#"):
            add("heading", s.lstrip("#").strip())
        elif s.startswith("- "):
            add("list item", s[2:])
        elif " | " in s or s.endswith(" |"):
            add("table row", s)
        for m in NUM_UNIT.finditer(s):
            add("number", m.group(0))
    return out


def page_check(raw: bytes, url: str, recipe: dict, quotes: list[str] | None = None) -> dict:
    """One sample page. quotes: the evidence quotes and values as written that extraction
    took from this page (None or empty: no extraction yet -> structural check).
    Returns {"url", "basis": "quotes"|"structure", "items", "kept", "lost": [{"kind", "text"}],
    "justified": [{"kind", "text", "why"}], "minimal_chars", "recipe_chars", "notes"}."""
    from research.stages.capture import clean_html
    minimal = clean_html(raw, url, mode="minimal")
    got = read(raw, url, recipe)
    rt = _ws(got["text"])
    mt = _ws(minimal)
    lost, justified = [], []
    if quotes:
        basis = "quotes"
        items = [("quote", q) for q in dict.fromkeys(q for q in quotes if q and _ws(q) and _ws(q) in mt)]
        lost = [{"kind": k, "text": t} for k, t in items if _ws(t) not in rt]
    else:
        basis = "structure"
        items = structure_items(minimal)
        for k, t in items:
            if _ws(t) in rt:
                continue
            why = next((d["why"] for d in got["dropped"] if d["why"] and _ws(t) in _ws(d["text"])), None)
            if why:
                justified.append({"kind": k, "text": t, "why": why})
            else:
                lost.append({"kind": k, "text": t})
    return {"url": url, "basis": basis, "items": len(items), "kept": len(items) - len(lost) - len(justified),
            "lost": lost, "justified": justified, "minimal_chars": len(minimal), "recipe_chars": len(got["text"]),
            "notes": got["notes"]}


PRIORITY = {"quote": 0, "table row": 1, "number": 2, "heading": 3, "list item": 4}


def examples(lost: list[dict], n: int = 4) -> str:
    """The most telling lost items, each once: quotes, table rows and numbers first."""
    seen = {}
    for x in lost:
        seen.setdefault((x["kind"], _ws(x["text"])), x)
    best = sorted(seen.values(), key=lambda x: PRIORITY.get(x["kind"], 9))[:n]
    return "; ".join(f"{x['kind']} {x['text'][:60]!r}" for x in best)


def _reason(rows: list[dict]) -> str:
    bad = [r for r in rows if r["lost"]]
    n = sum(len(r["lost"]) for r in bad)
    eg = examples([x for r in bad for x in r["lost"]])
    s = f"recipe not applied: would lose {n} item{'s' if n != 1 else ''} on {len(bad)} of {len(rows)} sample pages ({eg})"
    return s if len(s) <= REASON_CAP else s[:REASON_CAP - 3] + "..."


def check(recipe: dict, pages: list[dict], *, research_id: str | None = None) -> dict:
    """THE SAFETY RULE on a site's sample pages. pages: [{"url", "raw", "quotes"?,
    "capture_id"?}]. Returns the `check` object stored on the recipe:
    {"state", "applied", "reason", "checked_at", "research_id", "pages": [...], "lost", "justified"}."""
    base = {"checked_at": now(), "research_id": research_id}
    if recipe.get("needs_browser"):
        return {**base, "state": NEEDS_BROWSER, "applied": False, "pages": [], "lost": 0, "justified": 0,
                "reason": f"needs a browser: {recipe.get('needs_browser_reason') or 'the site is drawn by script'}"}
    rows = []
    for p in pages:
        r = page_check(p["raw"], p["url"], recipe, p.get("quotes"))
        if p.get("capture_id"):
            r["capture_id"] = p["capture_id"]
        rows.append(r)
    lost = sum(len(r["lost"]) for r in rows)
    out = {**base, "pages": rows, "lost": lost, "justified": sum(len(r["justified"]) for r in rows)}
    if not rows:
        return {**out, "state": NOT_APPLIED, "applied": False,
                "reason": "recipe not applied: no sample page to check it on"}
    if lost:
        return {**out, "state": NOT_APPLIED, "applied": False, "reason": _reason(rows)}
    return {**out, "state": APPLIED, "applied": True,
            "reason": None if has_reading(recipe) else "no reading instructions: the plain minimal page is read"}


def state(recipe: dict | None) -> str:
    r = recipe or {}
    if r.get("needs_browser"):
        return NEEDS_BROWSER
    c = r.get("check")
    if not c:
        return NOT_CHECKED
    return c.get("state") or (APPLIED if c.get("applied") else NOT_APPLIED)


def summary(recipe: dict | None) -> dict:
    """For the web app and the inbox: {"state", "words", "reason", "checked_at", "pages"}."""
    st = state(recipe)
    c = (recipe or {}).get("check") or {}
    reason = c.get("reason")
    if st == NEEDS_BROWSER:
        reason = f"needs a browser: {(recipe or {}).get('needs_browser_reason') or 'the site is drawn by script'}"
    return {"state": st, "words": WORDS[st], "reason": reason, "checked_at": c.get("checked_at"),
            "has_reading": has_reading(recipe),
            "pages": [{k: p.get(k) for k in ("url", "basis", "items", "kept", "lost", "justified",
                                              "minimal_chars", "recipe_chars")} for p in c.get("pages") or []]}


# -- at capture time ---------------------------------------------------------------------------

def applies(recipe: dict | None) -> bool:
    """Read pages with this recipe? Approved by a human, passed the safety rule on its
    sample pages, not a needs-browser site, and has something to apply."""
    r = recipe or {}
    return (r.get("kind") == "site" and r.get("status") == "approved" and not r.get("single")
            and not r.get("needs_browser") and has_reading(r) and bool((r.get("check") or {}).get("applied")))


def for_url(url: str) -> dict | None:
    """The recipe whose reading applies to this page's site, else None (plain minimal)."""
    from research.recipes import engine
    r = engine.approved(engine.domain_of(url))
    return r if applies(r) else None


def guarded_text(raw: bytes, url: str, recipe: dict) -> tuple[str | None, str | None]:
    """(recipe text, None) when the recipe keeps every structural item of THIS page's
    minimal text (or drops it with a reason); else (None, "recipe not applied to this page:
    would lose ...") and the caller keeps the minimal text."""
    r = page_check(raw, url, recipe, None)
    if r["lost"]:
        eg = examples(r["lost"], 3)
        return None, f"recipe not applied to this page: would lose {len(r['lost'])} items ({eg})"[:REASON_CAP]
    return read(raw, url, recipe)["text"], None
