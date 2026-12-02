"""UX measurement harness for design D, final (copy of option-d-shared/measure.py, extended).

Runs the same T1..T8 on option-d-final docked on top and docked on the right, at
1440x900 and 1280x800, plus stability checks the coordinator asked for, and writes
results/metrics.json and results/metrics.md with the D1/D2/D3 numbers (read from
../option-d-shared/results/metrics.json, not re-run) alongside.

Differences from the D1-D3 harness, by design of the final:
- T5: "Use a quote" then one click on the statement records the source's own words;
  there is no typing step any more.
- T8: the pipeline toggle is the labelled "Show / Hide stage detail" button
  (data-test pipeline-detail); D1-D3 used pipeline-collapse / pipeline-expand.
- The dock is set the way a person's remembered choice would be: in localStorage
  before the page loads.

Original description follows.

UX measurement harness for the option D prototypes.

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
VARIANTS = {"top": "option-d-final", "right": "option-d-final"}
PREF_KEY = "research-desk-d-final"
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
                  ("assert", "document.querySelectorAll('[data-test^=book-]:not([data-test^=book-shop]):not([data-test^=book-buy])').length===3", "3 books listed")],
    },
    "T3": {
        "desc": "Confirm one proposed match group, then open the next",
        "setup": [],
        "steps": [("click", "stage-match"), ("click", "match-confirm"),
                  ("assert", "document.querySelector('[data-test=match-group-1]').classList.contains('on') && !!document.querySelector('[data-test=match-undo]')", "confirmed group stays, with Undo"),
                  ("click", "match-next"),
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
        "steps": [("click", "descent-use-quote"), ("click", "descent-quote-3"),
                  ("assert", "document.querySelector('[data-test=descent-row-abseils]').textContent.includes('con sei calate da 25 m')", "the source's own words recorded"),
                  ("assert", "document.querySelector('[data-test=evidence-tab-B]').getAttribute('aria-selected')==='true'", "evidence stays on the source text")],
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
        "desc": "Hide and show stage detail (on a work screen)",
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
    ("hide/show stage detail on a work screen", "review", [("toggle",)]),
    ("confirm a match group", "match", [("click", "match-confirm")]),
    ("record a descent quote", "review", [("click", "descent-use-quote"), ("click", "descent-quote-3")]),
    ("pick a disputed value", "review", [("click", "review-field-grade-pick-1")]),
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
    '[data-test=pipeline-dock]', '[data-test=pipeline-detail]', '[data-test=pipeline-legend]',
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
  const plr = document.querySelector('#pl').getBoundingClientRect();
  return {pl_rect: [Math.round(plr.left), Math.round(plr.top), Math.round(plr.width), Math.round(plr.height)], fit: document.body.dataset.fit || '0',
    need_words: stages.filter(s => document.querySelector(`[data-stage=${s.stage}]`).dataset.state === 'need').map(s => s.state_text_readable),
    work_frac: area(document.querySelector('#work')) / A, pipeline_frac: area(document.querySelector('#pl')) / A,
    header_frac: area(document.querySelector('.hd')) / A, footer_frac: area(document.querySelector('.ft')) / A,
    pipeline: document.body.dataset.pipeline, stages,
    names_readable: stages.filter(s => s.name_readable).length,
    state_text_readable: stages.filter(s => s.state_text_readable).length,
    glyphs_visible: stages.filter(s => s.glyph_visible).length};
}"""

JS_SMALL_CONTRAST = """() => {
  const parse = c => { const m = c.match(/rgba?\\(([^)]+)\\)/); if(!m) return null; const p = m[1].split(/[ ,\\/]+/).filter(Boolean).map(Number); return [p[0], p[1], p[2], p.length > 3 ? p[3] : 1]; };
  const over = (top, bot) => { const a = top[3]; return [top[0]*a + bot[0]*(1-a), top[1]*a + bot[1]*(1-a), top[2]*a + bot[2]*(1-a), 1]; };
  const bgOf = el => { const stack = []; let e = el; while(e){ const c = parse(getComputedStyle(e).backgroundColor); if(c && c[3] > 0){ stack.push(c); if(c[3] >= 1) break; } e = e.parentElement; }
    let col = [255,255,255,1]; for(let i = stack.length - 1; i >= 0; i--) col = over(stack[i], col); return col; };
  const lum = c => { const f = v => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }; return 0.2126*f(c[0]) + 0.7152*f(c[1]) + 0.0722*f(c[2]); };
  const ratio = (a, b) => { const L1 = lum(a), L2 = lum(b); return (Math.max(L1, L2) + 0.05) / (Math.min(L1, L2) + 0.05); };
  const els = [...document.querySelectorAll('.eyebrow, .chip, .ft .keys span:not([hidden]), .theme button, .lead .dm, .muted.small')].filter(e => e.offsetWidth && e.textContent.trim());
  return els.every(e => { const bg = bgOf(e); const fg = over(parse(getComputedStyle(e).color), bg); return ratio(fg, bg) >= 4.5; });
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
    page.add_init_script(f"try{{localStorage.setItem('{PREF_KEY}', JSON.stringify({{dock:'{variant}'}}))}}catch(e){{}}")
    if errors is not None:
        page.on("console", lambda m: errors.append(f"console.{m.type}: {m.text}") if m.type in ("error", "warning") else None)
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
    page.goto(url(variant, hash_ + ("&" if hash_ else "") + f"dock={variant}"))
    page.wait_for_function("document.body && document.body.dataset.screen")
    page.evaluate("document.fonts.ready")
    page.wait_for_timeout(250)
    return page


def settle(page):
    page.wait_for_function("!document.body.dataset.anim && document.getAnimations().filter(a => a.playState === 'running' && a.effect && a.effect.getTiming().iterations !== Infinity).length === 0", timeout=3000)
    page.wait_for_timeout(120)


def toggle_hook(page):
    return "pipeline-detail"


def run_steps(page, steps, pointer, rec=None):
    """Run steps; if rec is a dict, record metrics. Returns the final pointer position."""
    for st in steps:
        kind = st[0]
        if kind == "assert":
            ok = bool(page.evaluate(st[1]))
            if rec is not None:
                rec["asserts"].append({"check": st[2], "ok": ok})
            continue
        if kind == "key":
            page.keyboard.press(st[1])
            page.wait_for_timeout(120)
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
    hook = {"review": "stage-review", "survey": "stage-survey", "match": "stage-match"}[screen]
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
                "pl_rect": s["pl_rect"], "fit_level": s["fit"],
                "need_words_shown": f'{sum(s["need_words"])}/{len(s["need_words"])}',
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
    ("review-descent", "screen=review&focus=descent&pick=quote"),
    ("publish", "screen=publish&pub=sg&reviewDone=1&reviewSeen=1"),
]
SHOT_DOCKS = [("top", "top", "min"), ("right", "right", "max"), ("right-narrow", "right", "min")]


def take_shots(browser):
    d = DESIGN / "option-d-final" / "shots"
    d.mkdir(exist_ok=True)
    for f in d.glob("*.png"):
        f.unlink()
    for name, h in SHOTS:
        for theme in ("light", "dark"):
            for label, dock, pl in SHOT_DOCKS:
                page = fresh(browser, dock, 1440, 900, f"{h}&theme={theme}&pl={pl}")
                page.screenshot(path=str(d / f"{name}-{theme}-{label}.png"))
                page.close()
    extra = [("home", "screen=home", "top", "max", "home-light-top-detail"),
             ("review", "screen=review&recorded=3", "top", "min", "review-descent-recorded-light-top"),
             ("review", "screen=review&ev=collapsed", "top", "min", "review-evidence-collapsed-light-1280")]
    for _, h, dock, pl, fname in extra:
        w, hh = (1280, 800) if fname.endswith("1280") else (1440, 900)
        page = fresh(browser, dock, w, hh, f"{h}&theme=light&pl={pl}")
        page.screenshot(path=str(d / f"{fname}.png"))
        page.close()
    page = fresh(browser, "top", 1440, 900, "screen=home&theme=light")
    page.click("[data-test=pipeline-legend]")
    page.wait_for_timeout(100)
    page.screenshot(path=str(d / "legend-light-top.png"))
    page.close()
    for name, h in (("home", "screen=home"), ("review", "screen=review")):
        for label, dock, pl in SHOT_DOCKS[:2]:
            page = fresh(browser, dock, 1280, 800, f"{h}&theme=light&pl={pl}")
            page.screenshot(path=str(d / f"{name}-light-{label}-1280.png"))
            page.close()


# ------------------------------------------------------------------ extra checks for the final
def final_checks(browser, variant, vw, vh, errors):
    out = {}

    def check(name, steps, js):
        page = fresh(browser, variant, vw, vh, errors=errors)
        try:
            run_steps(page, steps, (vw / 2, vh / 2))
            out[name] = bool(page.evaluate(js))
        except Exception as e:  # a missing hook is a failed check
            out[name] = False
            errors.append(f"check {name}: {e}")
        page.close()

    check("back to review after a stage detour (survey), decision kept",
          [("click", "stage-review"), ("click", "review-field-grade-pick-1"), ("click", "stage-survey"), ("click", "nav-back")],
          "document.body.dataset.screen==='review' && document.querySelector('[data-test=review-field-grade-pick-1]').classList.contains('picked')")
    check("back to review after the inbox detour",
          [("click", "stage-review"), ("click", "nav-home"), ("click", "nav-back")],
          "document.body.dataset.screen==='review'")
    check("match count drops when a group is confirmed",
          [("click", "stage-match"), ("click", "match-confirm")],
          "document.querySelector('[data-test=stage-match] [data-role=count]').textContent.trim()==='5'")
    check("status line does not cover the primary action",
          [("click", "stage-match"), ("click", "match-confirm")],
          """(() => { const a = document.querySelector('#status').getBoundingClientRect();
             return [...document.querySelectorAll('.pn-f .btn.primary, [data-test=match-confirm]')].every(b => { const r = b.getBoundingClientRect();
               return a.right <= r.left || a.left >= r.right || a.bottom <= r.top || a.top >= r.bottom; }) && document.querySelector('#status').textContent.length > 0; })()""")
    check("publish opens on the route being reviewed",
          [("click", "stage-review"), ("click", "stage-publish")],
          "document.querySelector('[data-test=publish-route-sg]').classList.contains('on')")
    check("sign-off sits with the descent facts; empty facts are a neutral warning, not a tick",
          [("click", "stage-review"), ("click", "stage-publish")],
          """(() => { const d = document.querySelector('[data-test=publish-descent]'); return !!d && d.contains(document.querySelector('[data-test=publish-check-descent]'))
             && !!d.querySelector('[data-test=publish-descent-empty] .box.w') && !d.querySelector('[data-test=publish-descent-empty] .box.y'); })()""")
    check("quote recorded in the source's language, attributed, not paraphrased",
          [("click", "stage-review"), ("click", "descent-use-quote"), ("click", "descent-quote-3")],
          """(() => { const r = document.querySelector('[data-test=descent-row-abseils]').textContent; return r.includes('“con sei calate da 25 m”') && r.includes('local blog A') && r.includes('recorded by Michel'); })()""")
    check("nothing preselected in the quote picker",
          [("click", "stage-review"), ("click", "descent-use-quote")],
          "document.querySelectorAll('.qline.on, .qbtn.on, [data-test^=descent-quote-][aria-pressed=true]').length===0")
    check("machine translation covers the descent paragraph, behind a click",
          [("click", "stage-review"), ("click", "evidence-tab-B")],
          "!document.querySelector('.trp') && (document.querySelector('[data-test=evidence-translate]').click(), [...document.querySelectorAll('.trp')].some(t => t.textContent.includes('six abseils')))")
    check("books to buy is a filter (list shrinks to 3) with shop links",
          [("click", "stage-survey"), ("click", "lead-filter-books")],
          "document.querySelectorAll('[data-test^=lead-]:not([data-test^=lead-filter]):not([data-test^=lead-add]):not([data-test=lead-position])').length===3 && document.querySelectorAll('[data-test^=book-shop-]').length===3")
    # ---- fix round: item 1, counts in one unit, consistent and live
    SUM = "[...document.querySelectorAll('.pl-st[data-state=need] [data-role=count]')].reduce((n,e)=>n+ +e.textContent,0)"
    BADGE = "+document.querySelector('.pl-home .ct').textContent"
    check("1a badge = headline = sum of the stage counts",
          [],
          f"{BADGE}===parseInt(document.querySelector('[data-test=inbox-headline]').textContent) && {BADGE}==={SUM}")
    check("1a match confirm lowers the badge with the strip",
          [("click", "stage-match"), ("click", "match-confirm")],
          f"{BADGE}===21 && {BADGE}==={SUM}")
    check("1b finish with open disagreements says so and is not counted ready",
          [("click", "stage-review")],
          "document.querySelector('[data-test=publish-open]').textContent.includes('3 open') && document.querySelector('[data-test=finish-note]').textContent.includes('cannot be published')")
    check("1b publish count ignores a route with open disagreements",
          [("click", "stage-review"), ("click", "publish-open")],
          f"document.querySelector('[data-test=stage-publish] [data-role=count]').textContent.trim()==='1' && {BADGE}==={SUM} && document.querySelector('[data-test=publish-route-sg]').textContent.includes('not ready')")
    check("1c a decided field no longer reads as undecided",
          [("click", "stage-review"), ("click", "review-field-grade-pick-1")],
          "document.querySelector('[data-test=review-field-grade-focus]').textContent.includes('decided · sources')")
    # ---- item 2, publish blockers
    BL = "[...document.querySelectorAll('[data-test=publish-blockers] li:not(.bh)')].map(l=>l.textContent)"
    check("2 all blockers listed at once beside the button",
          [("click", "stage-review"), ("click", "publish-open")],
          f"(()=>{{const b={BL}; return b.length===2 && b[0].includes('disagreement') && b[1].includes('sign-off') && document.querySelector('.pn-f').contains(document.querySelector('[data-test=publish-blockers]'));}})()")
    check("2 sign-off and publish button visible without scrolling",
          [("click", "stage-review"), ("click", "publish-open")],
          """(()=>['publish-check-descent','publish-confirm'].every(h=>{const e=document.querySelector(`[data-test=${h}]`); const r=e.getBoundingClientRect();
             const x=(r.left+r.right)/2, y=(r.top+r.bottom)/2; const hit=document.elementFromPoint(x,y); return r.bottom<=innerHeight && r.top>=0 && hit && e.contains(hit);}))()""")
    check("2 blocker list updates live when the sign-off is ticked",
          [("click", "stage-review"), ("click", "publish-open"), ("click", "publish-check-descent")],
          f"(()=>{{const b={BL}; return b.length===1 && b[0].includes('disagreement');}})()")
    check("2 Shift+Enter when blocked names every blocker in the status line",
          [("click", "stage-review"), ("click", "publish-open"), ("key", "Shift+Enter")],
          "(()=>{const t=document.querySelector('#status').textContent; return t.includes('disagreement') && t.includes('sign-off');})()")
    # ---- item 5, undo where one click commits
    check("5 match confirm keeps the group, shows Undo, focuses Next group",
          [("click", "stage-match"), ("click", "match-confirm")],
          "document.querySelector('[data-test=match-group-1]').classList.contains('on') && !!document.querySelector('[data-test=match-undo]') && document.activeElement===document.querySelector('[data-test=match-next]')")
    check("5 match undo restores the group and the counts",
          [("click", "stage-match"), ("click", "match-confirm"), ("click", "match-undo")],
          f"document.querySelector('[data-test=match-group-1]').textContent.includes('waiting') && {BADGE}===22")
    check("5 disagreement pick has an Undo on the field",
          [("click", "stage-review"), ("click", "review-field-grade-pick-1"), ("click", "review-field-grade-undo")],
          "!document.querySelector('[data-test=review-field-grade] .opt.picked')")
    check("5 descent quote Undo stays on the row after moving on",
          [("click", "stage-review"), ("click", "descent-use-quote"), ("click", "descent-quote-3"), ("click", "descent-row-bad")],
          "!!document.querySelector('[data-test=descent-row-abseils] [data-test=descent-undo]') && !/\u2026/.test(document.querySelector('[data-test=descent-row-abseils] [data-test=descent-undo]').textContent)")
    check("5 u undoes the last decision",
          [("click", "stage-review"), ("click", "review-field-grade-pick-1"), ("key", "u")],
          "!document.querySelector('[data-test=review-field-grade] .opt.picked')")
    # ---- item 6, explicit recorded state
    check("6 recorded quote says it is the source's words, not numbers",
          [("click", "stage-review"), ("click", "descent-use-quote"), ("click", "descent-quote-3")],
          "document.querySelector('[data-test=descent-row-abseils]').textContent.includes('Recorded as written by the source (Italian). Not converted to numbers.')")
    # ---- items 3, 4, 7, 8
    check("3 strip: at least 10 px between stages, nothing overflows",
          [],
          """(()=>{ if(document.body.dataset.dock!=='top') return true; const st=[...document.querySelectorAll('.pl-st')];
             const txt=b=>{const kids=[...b.children].filter(c=>getComputedStyle(c).display!=='none'); return [Math.min(...kids.map(c=>c.getBoundingClientRect().left)), Math.max(...kids.map(c=>c.getBoundingClientRect().right))];};
             for(let i=1;i<st.length;i++){ if(txt(st[i])[0]-txt(st[i-1])[1] < 10) return false; }
             return st.every(b=>b.scrollWidth<=b.clientWidth+1); })()""")
    check("4 q focuses the statement list with none selected; arrows move; Escape cancels visibly",
          [("click", "stage-review"), ("key", "d"), ("key", "q")],
          """(()=>{ const a=document.activeElement; if(!a || !a.classList.contains('qlines')) return false;
             document.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowDown',bubbles:true})); const b=document.activeElement;
             if(b===a || !b.classList.contains('qline') || b!==document.querySelector('.qline')) return false;
             document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}));
             return !document.querySelector('.qline') && document.querySelector('#status').textContent.includes('Cancelled'); })()""")
    check("7 docking does not change the stage-detail setting",
          [("click", "pipeline-detail"), ("click", "pipeline-dock")],
          "document.querySelector('[data-test=pipeline-detail]').getAttribute('aria-pressed')==='true'")
    check("8 status line never truncated",
          [("click", "stage-review"), ("click", "descent-use-quote"), ("click", "descent-quote-3")],
          "(()=>{const e=document.querySelector('#status'); return e.textContent.length>0 && e.scrollWidth<=e.clientWidth+1 && e.getBoundingClientRect().right<=innerWidth;})()")
    check("8 books list shows a Buy link per book",
          [("click", "stage-survey"), ("click", "lead-filter-books")],
          "document.querySelectorAll('[data-test^=book-buy-]').length===3")
    for theme in ("light", "dark"):
        page = fresh(browser, variant, vw, vh, f"screen=publish&theme={theme}", errors=errors)
        out[f"8 small labels at least 4.5:1 ({theme})"] = bool(page.evaluate(JS_SMALL_CONTRAST))
        page.close()
    check("legend reachable",
          [("click", "pipeline-legend")],
          "!document.querySelector('[data-test=legend-popover]').hidden")
    check("footer shortcuts not clipped",
          [("click", "stage-review")],
          """(() => { const k = document.querySelector('#keys'); const kr = k.getBoundingClientRect();
             return [...k.children].filter(c => !c.hidden).every(c => c.getBoundingClientRect().right <= kr.right + 1); })()""")
    check("header research id not truncated with the back pill showing",
          [("click", "stage-review"), ("click", "review-to-roster")],
          """(() => { const e = document.querySelector('.research .id'); const h = document.querySelector('.hd');
             return !!document.querySelector('[data-test=nav-back]') && e.scrollWidth <= e.clientWidth + 1 && h.scrollWidth <= h.clientWidth + 1; })()""")
    check("evidence panel collapses to a tab strip (already collapsed when docked right below 1360 px)",
          [("click", "stage-review")],
          """(()=>{ const c=document.querySelector('[data-test=evidence-collapse]'); if(c) c.click();
             return !!document.querySelector('[data-test=evidence-expand]') && document.querySelector('.evc').getBoundingClientRect().width < 60; })()""")
    return out


# ------------------------------------------------------------------ report
OLD = ["d1", "d2", "d3"]


def fmt_bool(b):
    return "yes" if b else "**no**"


def write_md(res, old, path):
    V = list(VARIANTS)
    VP = [f"{w}x{h}" for w, h in VIEWPORTS]
    COLS = ["Final · top", "Final · right"] + [v.upper() for v in OLD]
    L = ["# Design D, final: UX metrics", "",
         "Generated by `option-d-final/measure.py` from the final prototype, docked on top (default) and docked on the right. "
         "D1/D2/D3 numbers are copied from `option-d-shared/results/metrics.json` (the comparison run), not re-measured.", "",
         "Tasks start from a fresh load. T4, T5, T6 and T8 start on review, T7 on survey; setup clicks are not counted, but the pointer starts where the last setup click left it.", "",
         "**Differences in task scripts:** T5 on the final is “Use a quote”, then one click on the statement (its words become the fact); D1-D3 also needed typing and Save. "
         "T8 on the final is the labelled “Hide / Show stage detail” toggle; on D1-D3 it was the chevron.", ""]
    L += ["| Task | What |", "|---|---|"] + [f"| {k} | {t['desc']} |" for k, t in TASKS.items()] + [""]

    def cells(fn, t, vp):
        return [fn(res["variants"][v][vp]["tasks"][t]) for v in V] + [fn(old["variants"][v][vp]["tasks"][t]) for v in OLD]

    def table(title, fn, note=""):
        L.extend([f"## {title}", ""] + ([note, ""] if note else []))
        L.append("| Task | Viewport | " + " | ".join(COLS) + " |")
        L.append("|---|---|" + "---|" * len(COLS))
        for t in TASKS:
            for vp in VP:
                L.append(f"| {t} | {vp} | " + " | ".join(cells(fn, t, vp)) + " |")
        L.append("")

    table("Clicks", lambda r: f'{r["clicks"]}' + (" + typing" if r["typing"] else ""))
    table("Pointer travel (px)", lambda r: f'{r["travel_px"]:,}')
    table("Targets visible without scrolling", lambda r: "yes" if r["all_visible_without_scroll"] else f'**no** ({r["scroll_px"]} px)')
    table("Smallest target hit (w × h px)", lambda r: f'{r["smallest_target"]["w"]:.0f} × {r["smallest_target"]["h"]:.0f}' + (" **< 24**" if r["smallest_target"]["under_24"] else ""))
    table("Fitts index of difficulty, summed (bits)", lambda r: f'{r["fitts_id_sum"]:.2f}', "Lower is easier.")
    table("Task checks passed", lambda r: fmt_bool(r["asserts_ok"]))

    L.extend(["## Layout shifts of already-visible content", "",
              "Pipeline and header anchors that moved or resized by more than 2 px (of those visible before). "
              "The last four rows exist only for the final.", ""])
    L.append("| Transition | Viewport | " + " | ".join(COLS) + " |")
    L.append("|---|---|" + "---|" * len(COLS))

    def sh(s):
        if s is None:
            return "–"
        return f'{s["anchors_moved"]}/{s["anchors_checked"]}' + (f' ({s["displacement_px"]:,} px)' if s["displacement_px"] else "") + (" · work area resized" if s["work_area_changed"] else "")
    old_map = {"hide/show stage detail on a work screen": "reduce pipeline on work screen"}
    for label, _, _ in TRANSITIONS:
        for vp in VP:
            c = [sh(res["variants"][v][vp]["shifts"][label]) for v in V]
            ol = old_map.get(label, label)
            c += [sh(old["variants"][v][vp]["shifts"].get(ol)) for v in OLD]
            L.append(f"| {label} | {vp} | " + " | ".join(c) + " |")
    L.append("")

    L.extend(["## Viewport given to work content", "", "Work panels as a share of the viewport (pipeline mode in brackets). Expanded = stage detail shown; reduced = hidden. Inbox and review shown; every work screen matches review.", ""])
    L.append("| Screen | Pipeline | Viewport | " + " | ".join(COLS) + " |")
    L.append("|---|---|---|" + "---|" * len(COLS))
    for sc in ("home", "review"):
        for state in ("expanded", "reduced"):
            for vp in VP:
                c = [f'{res["variants"][v][vp]["static"][sc][state]["work_frac"]*100:.1f}% ({res["variants"][v][vp]["static"][sc][state]["pipeline"]})' for v in V]
                c += [f'{old["variants"][v][vp]["static"][sc][state]["work_frac"]*100:.1f}% ({old["variants"][v][vp]["static"][sc][state]["pipeline"]})' for v in OLD]
                L.append(f"| {sc} | {state} | {vp} | " + " | ".join(c) + " |")
    L.append("")

    L.extend(["## Stage names and states readable", "", "Names untruncated / state words shown / state shapes visible, out of 9. On the final, “need words” = words shown for the stages that need a person.", ""])
    L.append("| Screen | Pipeline | Viewport | " + " | ".join(COLS) + " |")
    L.append("|---|---|---|" + "---|" * len(COLS))
    for sc in ("home", "review"):
        for state in ("expanded", "reduced"):
            for vp in VP:
                c = []
                for v in V:
                    s = res["variants"][v][vp]["static"][sc][state]
                    c.append(f'{s["names_readable"]} / {s["state_text_readable"]} / {s["glyphs_visible"]} ({s["pipeline"]}; need words {s["need_words_shown"]})')
                for v in OLD:
                    s = old["variants"][v][vp]["static"][sc][state]
                    c.append(f'{s["names_readable"]} / {s["state_text_readable"]} / {s["glyphs_visible"]} ({s["pipeline"]})')
                L.append(f"| {sc} | {state} | {vp} | " + " | ".join(c) + " |")
    L.append("")

    L.extend(["## Contrast of pipeline labels (minimum WCAG ratio, 1440x900)", ""])
    keys = list(res["variants"]["top"]["1440x900"]["contrast"].keys())
    L.append("| Theme / screen / pipeline | " + " | ".join(COLS) + " |")
    L.append("|---|" + "---|" * len(COLS))
    for k in keys:
        c = []
        for src, vs in ((res, V), (old, OLD)):
            for v in vs:
                x = src["variants"][v]["1440x900"]["contrast"][k]
                c.append(f'{x["min_ratio"]:.2f} ({x["pipeline"]})' + (f' **{len(x["under_4_5"])} under 4.5**' if x["under_4_5"] else ""))
        L.append(f"| {k} | " + " | ".join(c) + " |")
    L.append("")

    L.extend(["## Final only: pipeline never moves on its own", "",
              "Pipeline bounding box on every screen compared with the inbox, per pipeline state. Fit level = words dropped to fit the one-line strip (0 none, 1 state words of stages that do not need a person, 2 tighter spacing, 3 need words).", ""])
    L.append("| Dock | Pipeline | Viewport | Same box on all 10 screens | Box (x, y, w, h) | Names untruncated on all screens | Fit level |")
    L.append("|---|---|---|---|---|---|---|")
    for v in V:
        for state in ("expanded", "reduced"):
            for vp in VP:
                st = res["variants"][v][vp]["static"]
                rects = {sc: tuple(st[sc][state]["pl_rect"]) for sc in st}
                same = len(set(rects.values())) == 1
                names = all(st[sc][state]["names_readable"] == 9 for sc in st)
                fits = sorted({st[sc][state]["fit_level"] for sc in st})
                L.append(f"| {v} | {st['home'][state]['pipeline']} | {vp} | {fmt_bool(same)} | {rects['home']} | {fmt_bool(names)} | {', '.join(fits)} |")
    L.append("")

    L.extend(["## Final only: behaviour checks", ""])
    names = list(res["variants"]["top"]["1440x900"]["checks"].keys())
    L.append("| Check | " + " | ".join(f"{v} · {vp}" for v in V for vp in VP) + " |")
    L.append("|---|" + "---|" * (len(V) * len(VP)))
    for n in names:
        L.append(f"| {n} | " + " | ".join(fmt_bool(res["variants"][v][vp]["checks"][n]) for v in V for vp in VP) + " |")
    L.append("")

    L.extend(["## Console errors", ""])
    errs = sorted(set(res["console_errors"]))
    L.append("- Final: " + ("none" if not errs else "; ".join(errs)))
    for v in OLD:
        e = old["console_errors"][v]
        L.append(f"- {v.upper()}: " + ("none" if not e else "; ".join(e)))
    L.append("")
    path.write_text("\n".join(L))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-shots", action="store_true")
    ap.add_argument("--only-shots", action="store_true")
    ap.add_argument("--report-only", action="store_true", help="rebuild metrics.md from results/metrics.json")
    args = ap.parse_args()
    if args.report_only:
        res = json.loads((HERE / "results" / "metrics.json").read_text())
        old = json.loads((DESIGN / "option-d-shared" / "results" / "metrics.json").read_text())
        write_md(res, old, HERE / "results" / "metrics.md")
        return
    with sync_playwright() as p:
        browser = p.chromium.launch()
        if not args.only_shots:
            res = {"variants": {}, "console_errors": []}
            errors: list[str] = []
            for v in VARIANTS:
                res["variants"][v] = {}
                for vw, vh in VIEWPORTS:
                    key = f"{vw}x{vh}"
                    print(f"final/{v} {key}", file=sys.stderr)
                    r = {"tasks": measure_tasks(browser, v, vw, vh, errors)}
                    r["shifts"] = measure_shifts(browser, v, vw, vh, errors)
                    r["static"] = measure_static(browser, v, vw, vh, errors)
                    r["checks"] = final_checks(browser, v, vw, vh, errors)
                    if (vw, vh) == VIEWPORTS[0]:
                        r["contrast"] = measure_contrast(browser, v, vw, vh, errors)
                    res["variants"][v][key] = r
            res["console_errors"] = sorted(set(errors))
            old = json.loads((DESIGN / "option-d-shared" / "results" / "metrics.json").read_text())
            out = HERE / "results"
            out.mkdir(exist_ok=True)
            (out / "metrics.json").write_text(json.dumps(res, indent=1))
            write_md(res, old, out / "metrics.md")
            print(f"wrote {out/'metrics.json'} and metrics.md", file=sys.stderr)
        if not args.no_shots:
            print("screenshots", file=sys.stderr)
            take_shots(browser)
        browser.close()


if __name__ == "__main__":
    main()
