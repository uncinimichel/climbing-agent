"""UX measurement harness for the option D prototypes.

Run with the agent venv (Playwright + Chromium installed):

    /Users/micheluncini/dev/climbing-agent/agent/.venv/bin/python \
        research/design/option-d-shared/measure.py            # metrics + screenshots
    ... measure.py --no-shots                                  # metrics only
    ... measure.py --only-shots                                # screenshots only

For each variant (d1, d2, d3) and viewport (1440x900, 1280x800) it runs the
scripted tasks T1..T8 from a fresh load, then static checks per screen, and
writes results/metrics.json and results/metrics.md next to this file.

Every task step targets a [data-test] hook (see TEST-HOOKS.md). The pointer is
driven with explicit coordinates so travel is exact. Definitions:

- clicks: mouse clicks in the measured part of the task (setup steps excluded).
- travel: straight-line pointer distance between consecutive targets, in CSS px.
  Fresh-load tasks start the pointer at the viewport centre; tasks with a setup
  start where the setup's last click left it.
- visible: the target's centre lies inside the viewport and every clipping
  ancestor, and elementFromPoint at that centre hits the target. If not, the
  harness scrolls it into view and records the scroll distance.
- smallest target: min over hit targets of the bounding box; flagged under 24x24.
- Fitts ID: sum over pointer moves of log2(D/W + 1), W = min(width, height).
- layout shifts: anchors (header items, inbox button, the nine stage buttons,
  the pipeline toggle) visible before a transition whose box moved or resized by
  more than 2 px after it, sampled once animations finish.
- work fraction: area of the work panels / viewport area; chrome is the rest
  (header, pipeline, footer).
- readable: a stage name or state text that is displayed and not truncated
  (scrollWidth <= clientWidth).
- contrast: WCAG 2 ratio of every pipeline text label against its composited
  background, light and dark themes.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
DESIGN = HERE.parent
VARIANTS = {
    "d1": "option-d1-top-to-right",
    "d2": "option-d2-right-rail",
    "d3": "option-d3-top-compact",
}
VIEWPORTS = [(1440, 900), (1280, 800)]
SCREENS = ["home", "brief", "survey", "roster", "capture", "extract", "match", "normalise", "review", "publish"]

# step kinds: ("click", hook) ("reach", hook) ("type", text) ("assert", js, label)
TASKS = {
    "T1": {
        "desc": "From home, open the top inbox item and reach its decision control",
        "setup": [],
        "steps": [("click", "inbox-item-survey"), ("reach", "lead-approve"),
                  ("assert", "document.body.dataset.screen==='survey'", "survey open")],
    },
    "T2": {
        "desc": "Find the list of guidebooks to buy",
        "setup": [],
        "steps": [("click", "stage-survey"), ("click", "lead-filter-books"), ("reach", "books-list"),
                  ("assert", "document.querySelectorAll('[data-test^=book-]').length===3", "3 books listed")],
    },
    "T3": {
        "desc": "Confirm one proposed match group, then open the next",
        "setup": [],
        "steps": [("click", "stage-match"), ("click", "match-confirm"),
                  ("assert", "document.querySelector('[data-test=match-group-2]').classList.contains('on')", "group 2 opened"),
                  ("reach", "match-confirm")],
    },
    "T4": {
        "desc": "In review, resolve one disagreeing field by picking a source value",
        "setup": [("click", "stage-review")],
        "steps": [("click", "review-field-grade-pick-1"),
                  ("assert", "document.querySelector('[data-test=review-field-grade-pick-1]').classList.contains('picked')", "grade picked")],
    },
    "T5": {
        "desc": "In review, record one descent fact from a quoted statement",
        "setup": [("click", "stage-review")],
        "steps": [("click", "descent-use-quote"), ("click", "descent-quote-3"), ("type", "6 abseils of 25 m"),
                  ("click", "descent-save"),
                  ("assert", "document.querySelector('[data-test=descent-row-abseils]').textContent.includes('sei calate')", "fact saved with its quote")],
    },
    "T6": {
        "desc": "From review, jump to the roster map and back to the same draft",
        "setup": [("click", "stage-review"), ("click", "review-field-grade-pick-1")],
        "steps": [("click", "review-to-roster"), ("reach", "roster-pin-1"),
                  ("assert", "document.body.dataset.screen==='roster'", "roster open"),
                  ("click", "nav-back"),
                  ("assert", "document.body.dataset.screen==='review' && document.querySelector('[data-test=review-field-grade-pick-1]').classList.contains('picked')", "same draft, decision kept")],
    },
    "T7": {
        "desc": "From a work screen, go to a different stage and back (pipeline navigation cost)",
        "setup": [("click", "stage-survey")],
        "steps": [("click", "stage-match"), ("assert", "document.body.dataset.screen==='match'", "match open"),
                  ("click", "stage-survey"), ("assert", "document.body.dataset.screen==='survey'", "survey again")],
    },
    "T8": {
        "desc": "Collapse and expand the pipeline (on a work screen)",
        "setup": [("click", "stage-review")],
        "steps": [("toggle",), ("toggle",),
                  ("assert", "window.__plStart===document.body.dataset.pipeline", "back to the starting state")],
    },
}

TRANSITIONS = [
    ("home -> stage (pipeline click)", "home", [("click", "stage-survey")]),
    ("home -> inbox item", "home", [("click", "inbox-item-review")]),
    ("stage -> stage", "survey", [("click", "stage-review")]),
    ("review -> roster -> back", "review", [("click", "review-to-roster"), ("click", "nav-back")]),
    ("work -> home", "review", [("click", "nav-home")]),
    ("reduce pipeline on work screen", "review", [("toggle",)]),
]

JS_BOX = """(sel) => {
  const el = document.querySelector(sel); if(!el) return null;
  const r = el.getBoundingClientRect();
  let clip = {x0:0, y0:0, x1:innerWidth, y1:innerHeight};
  let p = el.parentElement;
  while(p && p !== document.documentElement){
    const cs = getComputedStyle(p);
    if(/(auto|scroll|hidden)/.test(cs.overflowY + ' ' + cs.overflowX)){
      const pr = p.getBoundingClientRect();
      clip = {x0:Math.max(clip.x0,pr.left), y0:Math.max(clip.y0,pr.top), x1:Math.min(clip.x1,pr.right), y1:Math.min(clip.y1,pr.bottom)};
    }
    p = p.parentElement;
  }
  const cx = (r.left + r.right) / 2, cy = (r.top + r.bottom) / 2;
  const inClip = cx >= clip.x0 && cx <= clip.x1 && cy >= clip.y0 && cy <= clip.y1 && r.width > 0 && r.height > 0;
  const hit = inClip ? document.elementFromPoint(cx, cy) : null;
  const onTop = !!hit && (hit === el || el.contains(hit) || (el instanceof SVGElement && el.contains(hit)));
  const fully = r.left >= clip.x0 - 1 && r.top >= clip.y0 - 1 && r.right <= clip.x1 + 1 && r.bottom <= clip.y1 + 1;
  return {x:r.left, y:r.top, w:r.width, h:r.height, cx, cy, visible: inClip && onTop, fully};
}"""

JS_SCROLLS = """() => { const out = [window.scrollX + window.scrollY];
  document.querySelectorAll('*').forEach(e => { if(e.scrollTop || e.scrollLeft) out.push(e.scrollTop + e.scrollLeft); });
  return out.reduce((a,b)=>a+b,0); }"""

JS_SCROLL_INTO = """(sel) => { const el = document.querySelector(sel);
  const all = []; let p = el.parentElement;
  while(p){ all.push([p, p.scrollTop, p.scrollLeft]); p = p.parentElement; }
  el.scrollIntoView({block:'center', inline:'nearest'});
  return all.reduce((s,[e,t,l]) => s + Math.abs(e.scrollTop - t) + Math.abs(e.scrollLeft - l), 0); }"""

JS_ANCHORS = """() => {
  const sels = ['.brand', '.research .name', '[data-test=theme-light]', '[data-test=nav-home]',
    '[data-test=pipeline-collapse],[data-test=pipeline-expand]',
    ...['brief','survey','roster','capture','extract','match','normalise','review','publish'].map(s => `[data-test=stage-${s}]`)];
  const o = {};
  sels.forEach(s => { const e = document.querySelector(s); if(!e) return; const r = e.getBoundingClientRect();
    o[s] = {x:r.left, y:r.top, w:r.width, h:r.height, vis: r.width > 0 && r.height > 0 && r.bottom > 0 && r.right > 0 && r.top < innerHeight && r.left < innerWidth}; });
  const w = document.querySelector('#work').getBoundingClientRect();
  o.__work = {x:w.left, y:w.top, w:w.width, h:w.height};
  return o; }"""

JS_STATIC = """() => {
  const vw = innerWidth, vh = innerHeight, A = vw * vh;
  const area = e => { if(!e) return 0; const r = e.getBoundingClientRect();
    const w = Math.max(0, Math.min(r.right, vw) - Math.max(r.left, 0)), h = Math.max(0, Math.min(r.bottom, vh) - Math.max(r.top, 0)); return w * h; };
  const shown = e => { if(!e) return false; const cs = getComputedStyle(e); const r = e.getBoundingClientRect();
    return cs.display !== 'none' && cs.visibility !== 'hidden' && r.width > 0 && r.height > 0; };
  const notTrunc = e => e.scrollWidth <= e.clientWidth + 1;
  const stages = [...document.querySelectorAll('.pl-st')].map(b => {
    const nm = b.querySelector('[data-role=name]'), st = b.querySelector('[data-role=state]'), g = b.querySelector('[data-role=glyph]');
    const gr = g.getBoundingClientRect();
    return {stage: b.dataset.stage, name_readable: shown(nm) && notTrunc(nm), name_text: shown(nm) ? nm.textContent : '',
      state_text_readable: shown(st) && notTrunc(st), glyph_visible: shown(g) && gr.width >= 10 && gr.height >= 10};
  });
  return {work_frac: area(document.querySelector('#work')) / A, pipeline_frac: area(document.querySelector('#pl')) / A,
    header_frac: area(document.querySelector('.hd')) / A, footer_frac: area(document.querySelector('.ft')) / A,
    pipeline: document.body.dataset.pipeline, stages,
    names_readable: stages.filter(s => s.name_readable).length,
    state_text_readable: stages.filter(s => s.state_text_readable).length,
    glyphs_visible: stages.filter(s => s.glyph_visible).length};
}"""

JS_CONTRAST = """() => {
  const parse = c => { const m = c.match(/rgba?\\(([^)]+)\\)/); if(!m) return null; const p = m[1].split(/[ ,\\/]+/).filter(Boolean).map(Number); return [p[0], p[1], p[2], p.length > 3 ? p[3] : 1]; };
  const over = (top, bot) => { const a = top[3]; return [top[0]*a + bot[0]*(1-a), top[1]*a + bot[1]*(1-a), top[2]*a + bot[2]*(1-a), 1]; };
  const bgOf = el => { const stack = []; let e = el;
    while(e){ const c = parse(getComputedStyle(e).backgroundColor); if(c && c[3] > 0){ stack.push(c); if(c[3] >= 1) break; } e = e.parentElement; }
    let col = [255,255,255,1]; for(let i = stack.length - 1; i >= 0; i--) col = over(stack[i], col); return col; };
  const lum = c => { const f = v => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }; return 0.2126*f(c[0]) + 0.7152*f(c[1]) + 0.0722*f(c[2]); };
  const ratio = (a, b) => { const L1 = lum(a), L2 = lum(b); return (Math.max(L1, L2) + 0.05) / (Math.min(L1, L2) + 0.05); };
  const out = [];
  document.querySelectorAll('#pl .pl-st [data-role], #pl .pl-home .nm, #pl .pl-home .ct, #pl .pl-st .ab, #pl .pl-st .no, #pl .pl-title').forEach(e => {
    const cs = getComputedStyle(e); const r = e.getBoundingClientRect();
    if(cs.display === 'none' || r.width === 0 || !e.textContent.trim() || e.dataset.role === 'glyph') return;
    const bg = bgOf(e); const fg = over(parse(cs.color), bg);
    out.push({text: e.textContent.trim().slice(0, 24), role: e.dataset.role || e.className, size: parseFloat(cs.fontSize), weight: +cs.fontWeight, ratio: Math.round(ratio(fg, bg) * 100) / 100});
  });
  return out; }"""


def url(variant: str, hash_: str = "") -> str:
    return (DESIGN / VARIANTS[variant] / "index.html").as_uri() + (("#" + hash_) if hash_ else "")


_CTX = {}


def fresh(browser, variant, vw, vh, hash_="", errors=None):
    # one shared context so the web fonts come from the HTTP cache after the first load
    if browser not in _CTX:
        _CTX[browser] = browser.new_context(viewport={"width": vw, "height": vh})
    page = _CTX[browser].new_page()
    page.set_viewport_size({"width": vw, "height": vh})
    if errors is not None:
        page.on("console", lambda m: errors.append(f"console.{m.type}: {m.text}") if m.type in ("error", "warning") else None)
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
    page.goto(url(variant, hash_))
    page.wait_for_function("document.body && document.body.dataset.screen")
    page.evaluate("document.fonts.ready")
    page.wait_for_timeout(150)
    return page


def settle(page):
    page.wait_for_function("!document.body.dataset.anim && document.getAnimations().filter(a => a.playState === 'running' && a.effect && a.effect.getTiming().iterations !== Infinity).length === 0", timeout=3000)
    page.wait_for_timeout(120)


def toggle_hook(page):
    return "pipeline-collapse" if page.query_selector("[data-test=pipeline-collapse]") else "pipeline-expand"


def run_steps(page, steps, pointer, rec=None):
    """Run steps; if rec is a dict, record metrics. Returns the final pointer position."""
    for st in steps:
        kind = st[0]
        if kind == "assert":
            ok = bool(page.evaluate(st[1]))
            if rec is not None:
                rec["asserts"].append({"check": st[2], "ok": ok})
            continue
        if kind == "type":
            active = page.evaluate("document.activeElement && document.activeElement.dataset.test")
            if rec is not None:
                rec["steps"].append({"kind": "type", "text": st[1], "focused": active})
            if active != "descent-value":
                # the design did not focus the field: the person has to click it
                run_steps(page, [("click", "descent-value")], pointer, rec)
                pointer = rec["_pointer"] if rec is not None else pointer
            page.keyboard.type(st[1])
            page.wait_for_timeout(60)
            continue
        hook = toggle_hook(page) if kind == "toggle" else st[1]
        sel = f"[data-test={hook}]"
        page.wait_for_selector(sel, state="attached", timeout=4000)
        settle(page)
        box = page.evaluate(JS_BOX, sel)
        scroll = 0
        if not box["visible"]:
            scroll = page.evaluate(JS_SCROLL_INTO, sel)
            page.wait_for_timeout(150)
            box = page.evaluate(JS_BOX, sel)
        tx, ty = box["cx"], box["cy"]
        dist = math.hypot(tx - pointer[0], ty - pointer[1])
        width = max(1.0, min(box["w"], box["h"]))
        page.mouse.move(tx, ty)
        if kind in ("click", "toggle"):
            page.mouse.click(tx, ty)
            settle(page)
        if rec is not None:
            rec["steps"].append({"kind": "click" if kind != "reach" else "reach", "hook": hook,
                                 "w": round(box["w"], 1), "h": round(box["h"], 1),
                                 "visible_without_scroll": scroll == 0, "scroll_px": round(scroll),
                                 "travel_px": round(dist), "fitts_id": round(math.log2(dist / width + 1), 3)})
            rec["_pointer"] = (tx, ty)
        pointer = (tx, ty)
    return pointer


def summarise(rec):
    steps = [s for s in rec["steps"] if s["kind"] in ("click", "reach")]
    clicks = [s for s in rec["steps"] if s["kind"] == "click"]
    smallest = min(steps, key=lambda s: min(s["w"], s["h"]))
    return {
        "clicks": len(clicks),
        "typing": sum(1 for s in rec["steps"] if s["kind"] == "type"),
        "travel_px": sum(s["travel_px"] for s in steps),
        "all_visible_without_scroll": all(s["visible_without_scroll"] for s in steps),
        "scroll_px": sum(s["scroll_px"] for s in steps),
        "smallest_target": {"hook": smallest["hook"], "w": smallest["w"], "h": smallest["h"], "under_24": min(smallest["w"], smallest["h"]) < 24},
        "targets_under_24": [s["hook"] for s in steps if min(s["w"], s["h"]) < 24],
        "fitts_id_sum": round(sum(s["fitts_id"] for s in steps), 2),
        "asserts_ok": all(a["ok"] for a in rec["asserts"]),
        "asserts": rec["asserts"],
        "steps": rec["steps"],
    }


def measure_tasks(browser, variant, vw, vh, errors):
    out = {}
    for tid, t in TASKS.items():
        page = fresh(browser, variant, vw, vh, errors=errors)
        pointer = (vw / 2, vh / 2)
        page.mouse.move(*pointer)
        pointer = run_steps(page, t["setup"], pointer)
        page.evaluate("window.__plStart = document.body.dataset.pipeline")
        rec = {"steps": [], "asserts": []}
        run_steps(page, t["steps"], pointer, rec)
        out[tid] = summarise(rec)
        out[tid]["desc"] = t["desc"]
        page.close()
    return out


def go_screen(page, screen):
    if screen == "home":
        return
    hook = {"review": "stage-review", "survey": "stage-survey"}[screen]
    run_steps(page, [("click", hook)], (0, 0))


def measure_shifts(browser, variant, vw, vh, errors):
    out = {}
    for label, start, steps in TRANSITIONS:
        page = fresh(browser, variant, vw, vh, errors=errors)
        go_screen(page, start)
        settle(page)
        before = page.evaluate(JS_ANCHORS)
        run_steps(page, steps, (vw / 2, vh / 2))
        settle(page)
        after = page.evaluate(JS_ANCHORS)
        moved, total = [], 0.0
        for k, b in before.items():
            if k == "__work" or not b["vis"]:
                continue
            a = after.get(k)
            if a is None:
                moved.append(k)
                continue
            d = max(abs(a["x"] - b["x"]), abs(a["y"] - b["y"]), abs(a["w"] - b["w"]), abs(a["h"] - b["h"]))
            if d > 2:
                moved.append(k)
                total += math.hypot(a["x"] - b["x"], a["y"] - b["y"])
        wb, wa = before["__work"], after["__work"]
        out[label] = {
            "anchors_checked": sum(1 for k, b in before.items() if k != "__work" and b["vis"]),
            "anchors_moved": len(moved),
            "moved": [m.replace("[data-test=", "").replace("]", "") for m in moved],
            "displacement_px": round(total),
            "work_area_changed": max(abs(wa[x] - wb[x]) for x in ("x", "y", "w", "h")) > 2,
        }
        page.close()
    return out


def measure_static(browser, variant, vw, vh, errors):
    out = {}
    for sc in SCREENS:
        out[sc] = {}
        for state, pl in (("expanded", "max"), ("reduced", "min")):
            page = fresh(browser, variant, vw, vh, f"screen={sc}&pl={pl}", errors=errors)
            s = page.evaluate(JS_STATIC)
            out[sc][state] = {
                "pipeline": s["pipeline"],
                "work_frac": round(s["work_frac"], 3),
                "chrome_frac": round(1 - s["work_frac"], 3),
                "pipeline_frac": round(s["pipeline_frac"], 3),
                "names_readable": s["names_readable"],
                "state_text_readable": s["state_text_readable"],
                "glyphs_visible": s["glyphs_visible"],
                "unreadable": [x["stage"] for x in s["stages"] if not x["name_readable"]],
            }
            page.close()
    return out


def measure_contrast(browser, variant, vw, vh, errors):
    out = {}
    for theme in ("light", "dark"):
        for ctx, sc in (("home", "home"), ("work", "review")):
            for state, pl in (("expanded", "max"), ("reduced", "min")):
                page = fresh(browser, variant, vw, vh, f"screen={sc}&pl={pl}&theme={theme}", errors=errors)
                labels = page.evaluate(JS_CONTRAST)
                mode = page.evaluate("document.body.dataset.pipeline")
                page.close()
                key = f"{theme}/{ctx}/{state}"
                worst = min(labels, key=lambda x: x["ratio"])
                out[key] = {"pipeline": mode, "labels": len(labels), "min_ratio": worst["ratio"], "min_label": worst["text"],
                            "under_4_5": [f'{x["text"]} ({x["ratio"]})' for x in labels if x["ratio"] < 4.5]}
    return out


SHOTS = [
    ("home", "screen=home"),
    ("survey", "screen=survey"),
    ("survey-books", "screen=survey&filter=books"),
    ("roster", "screen=roster"),
    ("match", "screen=match"),
    ("review", "screen=review"),
    ("review-descent", "screen=review&focus=descent&pick=quote&sel=3"),
    ("publish", "screen=publish&pub=sg&reviewDone=1"),
]


def take_shots(browser):
    for v, folder in VARIANTS.items():
        d = DESIGN / folder / "shots"
        d.mkdir(exist_ok=True)
        for f in d.glob("*.png"):
            f.unlink()
        for name, h in SHOTS:
            for theme in ("light", "dark"):
                for state, pl in (("", "max"), ("-reduced", "min")):
                    page = fresh(browser, v, 1440, 900, f"{h}&theme={theme}&pl={pl}")
                    page.screenshot(path=str(d / f"{name}-{theme}{state}.png"))
                    page.close()
        if v == "d1":
            # mid-animation frame: the pipeline travelling from the top to the right edge
            for theme in ("light", "dark"):
                page = fresh(browser, v, 1440, 900, f"screen=home&theme={theme}")
                page.click("[data-test=stage-review]")
                page.wait_for_timeout(110)
                page.screenshot(path=str(d / f"transition-top-to-right-{theme}.png"))
                page.close()
        # one 1280 pair per variant to show the small laptop size
        for name, h in (("home", "screen=home"), ("review", "screen=review")):
            page = fresh(browser, v, 1280, 800, f"{h}&theme=light&pl=max")
            page.screenshot(path=str(d / f"{name}-light-1280.png"))
            page.close()


# ------------------------------------------------------------------ report
def fmt_bool(b):
    return "yes" if b else "**no**"


def write_md(res, path):
    V = list(VARIANTS)
    VP = [f"{w}x{h}" for w, h in VIEWPORTS]
    L = ["# Option D: UX metrics", "",
         "Generated by `measure.py` from the final prototypes. Variants are columns. "
         "D1 = top bar on home that moves to the right when a stage opens; D2 = always a right bar; "
         "D3 = always on top, one compact line while panels are open.", "",
         "Tasks start from a fresh load. T4, T5, T6 and T8 start on the review screen and T7 on survey; the setup clicks are not counted, "
         "but the pointer starts where the last setup click left it. Fresh-load tasks start the pointer at the viewport centre. "
         "In D1 the setup click on home hits the top bar, which then moves to the right edge, so T7 and T8 include that jump.", ""]
    L += ["| Task | What |", "|---|---|"] + [f"| {k} | {t['desc']} |" for k, t in TASKS.items()] + [""]

    def table(title, fn, note=""):
        L.append(f"## {title}")
        L.append("")
        if note:
            L.append(note)
            L.append("")
        L.append("| Task | Viewport | " + " | ".join(v.upper() for v in V) + " |")
        L.append("|---|---|" + "---|" * len(V))
        for t in TASKS:
            for vp in VP:
                L.append(f"| {t} | {vp} | " + " | ".join(fn(res["variants"][v][vp]["tasks"][t]) for v in V) + " |")
        L.append("")

    table("Clicks", lambda r: f'{r["clicks"]}' + (f' + typing' if r["typing"] else ""))
    table("Pointer travel (px)", lambda r: f'{r["travel_px"]:,}')
    table("Targets visible without scrolling", lambda r: "yes" if r["all_visible_without_scroll"] else f'**no** ({r["scroll_px"]} px scrolled)')
    table("Smallest target hit (w × h px)", lambda r: f'{r["smallest_target"]["w"]:.0f} × {r["smallest_target"]["h"]:.0f}' + (" **< 24**" if r["smallest_target"]["under_24"] else "") + f' `{r["smallest_target"]["hook"]}`')
    table("Fitts index of difficulty, summed (bits)", lambda r: f'{r["fitts_id_sum"]:.2f}', "Lower is easier. Sum of log2(D/W + 1) over every pointer move.")
    table("Task checks passed", lambda r: fmt_bool(r["asserts_ok"]))

    L.append("## Layout shifts of already-visible content")
    L.append("")
    L.append("Anchors that moved or resized by more than 2 px across the transition (of those visible before). "
             "The work area resizing is listed separately.")
    L.append("")
    L.append("| Transition | Viewport | " + " | ".join(v.upper() for v in V) + " |")
    L.append("|---|---|" + "---|" * len(V))
    for label, _, _ in TRANSITIONS:
        for vp in VP:
            cells = []
            for v in V:
                s = res["variants"][v][vp]["shifts"][label]
                cells.append(f'{s["anchors_moved"]}/{s["anchors_checked"]}' + (f' ({s["displacement_px"]:,} px)' if s["displacement_px"] else "") + (" · work area resized" if s["work_area_changed"] else ""))
            L.append(f"| {label} | {vp} | " + " | ".join(cells) + " |")
    L.append("")

    L.append("## Viewport given to work content (vs chrome)")
    L.append("")
    L.append("Work panels as a share of the viewport. Chrome = header + pipeline + footer. Pipeline mode in brackets.")
    L.append("")
    L.append("| Screen | Pipeline | Viewport | " + " | ".join(v.upper() for v in V) + " |")
    L.append("|---|---|---|" + "---|" * len(V))
    for sc in SCREENS:
        for state in ("expanded", "reduced"):
            for vp in VP:
                L.append(f"| {sc} | {state} | {vp} | " + " | ".join(
                    f'{res["variants"][v][vp]["static"][sc][state]["work_frac"]*100:.1f}% ({res["variants"][v][vp]["static"][sc][state]["pipeline"]})' for v in V) + " |")
    L.append("")

    L.append("## Stage names and states readable")
    L.append("")
    L.append("Names readable (full text, not truncated) / state text readable / state glyphs visible, out of 9. Home and review screens.")
    L.append("")
    L.append("| Screen | Pipeline | Viewport | " + " | ".join(v.upper() for v in V) + " |")
    L.append("|---|---|---|" + "---|" * len(V))
    for sc in ("home", "review"):
        for state in ("expanded", "reduced"):
            for vp in VP:
                cells = []
                for v in V:
                    s = res["variants"][v][vp]["static"][sc][state]
                    cells.append(f'{s["names_readable"]} / {s["state_text_readable"]} / {s["glyphs_visible"]} ({s["pipeline"]})')
                L.append(f"| {sc} | {state} | {vp} | " + " | ".join(cells) + " |")
    L.append("")

    L.append("## Contrast of pipeline labels (WCAG ratio, minimum over all labels)")
    L.append("")
    L.append("4.5 is the AA threshold for normal text. Measured at 1440x900.")
    L.append("")
    keys = list(res["variants"][V[0]]["1440x900"]["contrast"].keys())
    L.append("| Theme / screen / pipeline | " + " | ".join(v.upper() for v in V) + " |")
    L.append("|---|" + "---|" * len(V))
    for k in keys:
        cells = []
        for v in V:
            c = res["variants"][v]["1440x900"]["contrast"][k]
            cells.append(f'{c["min_ratio"]:.2f} ({c["pipeline"]}, “{c["min_label"]}”)' + (f' **{len(c["under_4_5"])} under 4.5**' if c["under_4_5"] else ""))
        L.append(f"| {k} | " + " | ".join(cells) + " |")
    L.append("")

    L.append("## Console errors")
    L.append("")
    for v in V:
        errs = res["console_errors"][v]
        L.append(f"- {v.upper()}: " + ("none" if not errs else "; ".join(sorted(set(errs)))))
    L.append("")
    path.write_text("\n".join(L))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-shots", action="store_true")
    ap.add_argument("--only-shots", action="store_true")
    args = ap.parse_args()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        if not args.only_shots:
            res = {"variants": {}, "console_errors": {}}
            for v in VARIANTS:
                errors: list[str] = []
                res["variants"][v] = {}
                for vw, vh in VIEWPORTS:
                    key = f"{vw}x{vh}"
                    print(f"{v} {key}: tasks", file=sys.stderr)
                    r = {"tasks": measure_tasks(browser, v, vw, vh, errors)}
                    print(f"{v} {key}: shifts, static", file=sys.stderr)
                    r["shifts"] = measure_shifts(browser, v, vw, vh, errors)
                    r["static"] = measure_static(browser, v, vw, vh, errors)
                    if (vw, vh) == VIEWPORTS[0]:
                        r["contrast"] = measure_contrast(browser, v, vw, vh, errors)
                    res["variants"][v][key] = r
                res["console_errors"][v] = sorted(set(errors))
            out = HERE / "results"
            out.mkdir(exist_ok=True)
            (out / "metrics.json").write_text(json.dumps(res, indent=1))
            write_md(res, out / "metrics.md")
            print(f"wrote {out/'metrics.json'} and metrics.md", file=sys.stderr)
        if not args.no_shots:
            print("screenshots", file=sys.stderr)
            take_shots(browser)
        browser.close()


if __name__ == "__main__":
    main()
