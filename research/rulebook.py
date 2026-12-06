"""The rule book: every rule and setting of the research app in one place, for people to read.

`build()` returns sections of items {"name", "value", "meaning", "where", "set"}. Values are
read LIVE from the code and the config files, never copied here, so the page cannot go stale;
only the plain-language meaning is written here. Anything setting-like in the code that has
no entry below still appears, under "Other values in the code" (nothing is hidden).

"set" says how a value is changed:
    per run     a parameter of an action: set it when starting the stage (web app, API, MCP)
    file        a config file in the repo (the path is in "where")
    code        a constant in the code (the path is in "where"); changing it is a code change
    fixed       a rule the code enforces; not a setting
"""
from __future__ import annotations

import importlib
import json
import pkgutil
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent

# (section, module, constant, how it is set, plain meaning)
SETTINGS = [
    # -- capture and the site crawl
    ("crawl", "research.stages.capture", "SITE_PAGES", "per run: capture.run site_pages",
     "Most pages captured from one site by the site crawl. 1 means only the page a lead points at."),
    ("crawl", "research.stages.capture", "SITE_DEPTH", "per run: capture.run site_depth",
     "Most link steps the crawl goes from a lead's page."),
    ("crawl", "research.stages.capture", "MAX_SITE_SEARCHES", "per run: capture.run max_site_searches",
     "Most site-restricted searches in one capture run. Used only when searches are on and a site's own page list gives nothing."),
    ("crawl", "research.stages.capture", "SITE_SEARCH_NAMES", "code",
     "Crag names searched for on one site (the first ones of the roster)."),
    ("crawl", "research.source_plans.engine", "SEED_CAP", "code",
     "Most addresses taken as starting points from a site's page list or site searches."),
    ("crawl", "research.source_plans.engine", "SITEMAP_CHILDREN", "code",
     "Nested page lists (sitemaps) read per site, beyond the first."),
    ("crawl", "research.source_plans.engine", "SITEMAP_LOCS", "code", "Most addresses read from a site's page lists."),
    ("crawl", "research.stages.capture", "FRESH_DAYS", "code",
     "A page captured less than this many days ago is reused, not fetched again."),
    ("crawl", "research.stages.capture", "MAX_AGENT_SEARCHES", "per run: capture.run max_agent_searches",
     "Name searches run by the agent search backend in one capture run (each is one model call)."),
    ("crawl", "research.stages.capture", "DEFAULT_SEARCH_BACKEND", "per run: capture.run backend",
     "Search backend used when none is chosen: agent (the subscription) or serpapi (paid quota)."),
    # -- pictures
    ("pictures", "research.stages.capture", "MAX_IMAGES", "code",
     "Most pictures taken from one page. Owner's decision 2026-12-04: pictures are very important, do not lower this to save fetches."),
    ("pictures", "research.stages.capture", "MIN_CONTENT_PX", "code",
     "A picture whose declared width or height is under this many pixels is an icon, not a topo, and is left out."),
    ("pictures", "research.stages.capture", "MIN_IMAGE_PX", "code", "Smallest picture side kept, in pixels."),
    ("pictures", "research.stages.capture", "PAGE_BOX_SHARE", "code",
     "A box holding at least this share of a page's text is the page itself, so pictures in it are kept even if the box is named like a menu."),
    ("pictures", "research.stages.capture", "NEARBY_CHARS", "code",
     "Characters of text around a picture stored with it as context."),
    # -- fetching politely
    ("fetch", "research.fetch", "USER_AGENT", "code", "How the app names itself to websites. It carries no personal details."),
    ("fetch", "research.fetch", "TIMEOUT", "code", "Seconds to wait for a page."),
    ("fetch", "research.fetch", "MAX_BYTES", "code", "Largest file fetched, in bytes."),
    ("fetch", "research.fetch", "MAX_REDIRECTS", "code", "Most redirects followed for one address."),
    ("fetch", "research.fetch", "BACKOFF_STATUS", "code", "Replies that mean 'slow down': the app waits and tries once more."),
    ("fetch", "research.fetch", "BACKOFF_MAX_S", "code", "Longest wait after a 'slow down' reply, in seconds."),
    ("fetch", "research.search", "RESERVE", "code", "Paid searches always kept in reserve for the month."),
    ("fetch", "research.search", "AI_BOTS_OURS", "code",
     "Robot names that mean us in a site's robots.txt: a site that blocks any of them is not fetched."),
    # -- reading a page
    ("reading", "research.stages.capture", "DEFAULT_CLEAN_MODE", "code",
     "How a page is turned into text. minimal: the whole visible page, only scripts and styling removed (owner's decision 2026-12-03)."),
    ("reading", "research.stages.capture", "CLEAN_MODES", "per run: capture.reclean mode", "The page-to-text modes that exist."),
    ("reading", "research.stages.capture", "MINIMAL_DROP", "code", "The only elements the minimal mode removes."),
    ("reading", "research.stages.capture", "DEDUPE_MIN", "code",
     "A paragraph at least this long that repeats on a page is kept only the first time."),
    ("reading", "research.stages.capture", "MAIN_MIN_SHARE", "code",
     "Trimmed mode only: a 'main content' block is believed only if it holds this share of the page's text ..."),
    ("reading", "research.stages.capture", "MAIN_MIN_CHARS", "code", "... or at least this many characters."),
    ("reading", "research.stages.capture", "FALLBACK_SHARE", "code",
     "Fallback mode only: trimmed text is used unless it keeps under this share of the minimal text."),
    # -- which pages Extract reads
    ("signal", "research.climbwords", "MIN_GRADES", "code",
     "A page counts as 'about a route' with at least this many climbing grades ..."),
    ("signal", "research.climbwords", "MIN_ROUTE_WORDS", "code",
     "... and this many route words (pitch, abseil, approach, first ascent, in five languages)."),
    # -- needs a browser
    ("browser", "research.stages.capture", "NB_LOW_TEXT", "code",
     "A page with an app marker and fewer visible characters than this is an empty shell: it needs a browser."),
    ("browser", "research.stages.capture", "NB_LOADING_TEXT", "code",
     "A page whose whole visible text is a loading message shorter than this needs a browser."),
    ("browser", "research.stages.capture", "NB_SCRIPT_SHARE", "code",
     "Share of a page's bytes that is inline script above which the page is 'mostly script'."),
    ("browser", "research.stages.capture", "NB_STATE_BYTES", "code", "An inline data blob at least this large suggests the page is drawn by script."),
    ("browser", "research.stages.capture", "NB_TABLE_ROWS", "code", "An inline data table with at least this many records ..."),
    ("browser", "research.stages.capture", "NB_TABLE_UNSEEN", "code",
     "... of which at least this share is absent from the visible text means the content is drawn by script."),
    # -- matching
    ("match", "research.stages.match", "DEFAULT_THRESHOLD", "per run: match.run threshold",
     "How alike two records must be before the matching agent is asked whether they are the same route."),
    ("match", "research.stages.match", "DEFAULT_MAX_GROUP", "per run: match.run", "Most records in one group shown to the matching agent."),
    ("match", "research.stages.match", "DEFAULT_MAX_CALLS", "per run: match.run", "Most matching-agent calls in one run."),
    ("match", "research.stages.match", "CRAG_KM", "code", "Two crags closer than this, in km, can be the same crag."),
    # -- review, audit, publish
    ("review", "research.stages.audit", "DEFAULT_N", "per run: audit.run", "Quotes sampled by the citation audit."),
    ("review", "research.stages.audit", "WINDOW", "code", "Characters of page text shown to the audit agent each side of a quote."),
    ("readers", "research.stages.extract", "READER", "per run: extract.run reader", "Which reader Extract uses unless told otherwise: the single extraction agent, or the independent topic agents."),
    ("readers", "research.stages.topics", "TOPICS", "per run: extract.run topics", "The independent topic agents, each with its own prompt, gold, scorer and pass marks."),
    ("readers", "research.stages.topics", "WORKERS", "code", "Topic agents run side by side on one page, at most this many at once."),
    ("evals", "research.stages.study", "SAMPLE_PAGES", "per run: study.run pages", "Source study: pages of a site shown to the frontier model."),
    ("evals", "research.stages.study", "PAGE_CHARS", "code", "Source study: each sampled page is cut to this many characters."),
    ("evals", "research.stages.study", "MIN_PAGES", "code", "Source study: held-back pages a topic agent needs on a site before the site can be called proven for that topic."),
    ("evals", "research.stages.study", "MIN_SAFETY_PAGES", "code", "Source study: ... for a safety topic (descent, protection)."),
    ("evals", "research.stages.study", "SAFETY_TOPICS", "code", "Source study: the topic agents treated as safety topics."),
    ("review", "research.stages.verify", "ROPE_FACTOR", "code", "Safety check: an abseil longer than the stated rope divided by this raises an alarm."),
    ("review", "research.stages.verify", "SUM_TOLERANCE", "code", "Safety check: pitch lengths that differ from the route length by more than this share raise an alarm."),
    ("review", "research.stages.verify", "SUM_TOLERANCE_M", "code", "Safety check: ... and by at least this many metres."),
    ("review", "research.stages.verify", "MIN_REASON", "code", "Safety check: fewest characters a person must write to clear a red row."),
    ("review", "research.stages.verify", "PITCH_SAFETY", "code", "Pitch fields treated as safety facts (the descent section always is)."),
    ("review", "research.stages.publish", "VERBATIM_WORDS", "code",
     "Copyrighted text longer than this many words is never published verbatim."),
    ("review", "research.stages.publish", "FREE_RIGHTS", "code", "Rights labels under which source text may be published."),
    ("review", "research.stages.roster", "DEFAULT_SOURCES", "per run: roster.build", "Databases the roster is built from."),
    # -- measuring sources and the eval harness
    ("evals", "research.core.evalkit", "MIN_SOURCE_ITEMS", "file: agents/<agent>/agent.json min_source_items",
     "A source (or kind) gets a pass or fail only with at least this many test cases; below it the report says 'too few items to judge'."),
    ("evals", "research.core.evalkit", "MAX_SOURCE_SHARE", "file: agents/<agent>/agent.json max_source_share",
     "When one source is more than this share of the test cases, at least two sources must pass on their own."),
    ("evals", "research.core.evalkit", "MIN_KIND_SOURCES", "file: agents/<agent>/agent.json min_kind_sources",
     "A kind of source (blog, database, guidebook ...) is 'covered' only with test cases from at least this many sources."),
    ("evals", "research.sources", "LABEL_THRESHOLD", "code",
     "A site the extraction agent was never scored on raises a labelling request once it has given this many records."),
    ("evals", "research.sources", "LABEL_PAGES", "code", "Pages sampled for one labelling request."),
]

SECTIONS = [
    ("hard", "Rules that never bend", "Enforced in code. They are not settings and no parameter turns them off."),
    ("crawl", "Capture and the site crawl", "How far capture goes on each site, and how searches are spent."),
    ("pictures", "Pictures", "Which pictures of a page are kept."),
    ("fetch", "Fetching politely", "How the app behaves towards other people's websites."),
    ("reading", "Turning a page into text", "The same for every site."),
    ("signal", "Which crawled pages Extract reads", "A crawled page with no grade and no climbing word is kept but not read. The page a lead points at is always read."),
    ("readers", "Reading routes off a page", "One extraction agent, or six independent topic agents joined by route name. Chosen when Extract is started."),
    ("browser", "Pages that need a browser", "When a page is tagged 'needs a browser' (drawn by script): kept, shown, not extracted."),
    ("match", "Matching", "Deciding which records are the same route."),
    ("review", "Roster, audit and publishing", ""),
    ("evals", "Measuring the agents", "The rules every agent's eval is judged by. An agent's stage runs only when its eval has passed, unless a run is started 'ungated', which is stamped on everything it writes."),
]

HARD_RULES = [
    ("Descent is never inferred", "Nothing about descent or abseils is ever inferred, prefilled, suggested, paraphrased or converted. A descent fact keeps the source's original words as its value; English is shown only as a labelled reading aid. A wrong abseil position or length can kill.",
     "research/stages/extract.py, normalise.py, review.py"),
    ("Only a person confirms, decides and publishes", "Confirming or rejecting a match, mapping records, deciding a review field, recording a site permission and publishing a route are refused to agents in code.",
     "research/permissions.json and require_human() in each action"),
    ("Every value has its quote", "Extraction keeps a value only if its quote is found in the page text; a number must appear in its quote.",
     "research/stages/extract.py"),
    ("A grade keeps its original, then its parts", "The passage a source prints for a grade is always stored as it is. Its parts are stored beside it, each under the name of its own scale (free with its system, obligatory, aid, overall alpine, British adjectival, commitment, objective danger, gear quality, exposure, other), so two systems on one page never collide. A part is kept only when it is a whole token of the printed passage. Nothing is converted and no part is filled in from another.",
     "research/stages/extract.py (Checker.grade), research/grades.py, research/core/schemas/common.json"),
    ("A changed setting is always on the record", "A person can change any setting, and any agent's model or pass marks, on this screen for an experiment. Every change needs a note, is kept in a history with who and when, and is written into the log of every run started while it is active. Changing an agent's model or pass marks closes its gate until its eval is run again. Agents cannot change a setting. The rules in this list are code, not settings, and cannot be changed here.",
     "research/settings.py, research/stages/rules.py"),
    ("A site profile never holds a route's facts", "Source study lets a frontier model describe how a site writes things: where each fact sits, its labels, its grading systems, its clutter. Every example quote is checked against the page it cites, and a profile whose descriptions carry a route's length or height is rejected and not stored. A site is 'proven' per topic agent, only from that agent's held-back score on the site's own pages.",
     "research/stages/study.py, research/agents/source-study/"),
    ("Safety facts are checked before publishing", "Descent facts (ways down, abseils, anchors, rope length) and every pitch length go through the Verify stage: the quote must be in the stored page, a second model shown only the page and the claim must find it there, the sources are compared, and code raises alarms (an abseil longer than half the stated rope). Sources that disagree are never resolved by the app. A red row blocks publishing until a person clears it with a written reason. A report from the rock outranks every web source. How each fact was checked is written into the published route.",
     "research/stages/verify.py, research/stages/publish.py"),
    ("Every grade a page prints is listed", "A reading of a grade must account for every grade symbol the passage prints. Code lists any symbol no part holds as 'not listed' on the record, so Review sees an incomplete reading; it never assigns the symbol itself. The gold is audited the same way: a route whose page prints more grades than its gold lists is flagged for a person and is not scored on grade parts until a person has listed them all.",
     "research/grades.py (unassigned), research/stages/extract.py (Checker.grade), research/agents/extraction/gold_parts.py (audit)"),
    ("Grade systems stay distinct", "Different sites use different grading systems and the same symbol means different things in each. A grade keeps its own system and is placed on the comparison ladder only by that system's published table. A roman numeral is never read as a figure (V is not 5), a French-style roman grade is not placed at all, and a symbol whose system is unknown is not guessed. The ladder is written from the published comparison tables named in its sources.",
     "research/grades.py (position), research/grades_ladder.json (sources)"),
    ("A height is never the route length", "Heights and altitudes a source states (height of the climbing section, height gain, approach height, lowest and highest altitude) are stored each under its own name. The route length is filled only from a climbing length the source states, never from a height.",
     "research/stages/extract.py (HEIGHT_KEYS), research/stages/roster.py, research/core/schemas/common.json"),
    ("Promotional cards are not routes", "A card that promotes or links to some other route (\"Route of Interest\", nearby climbs, recommended routes) is clutter, even when it shows a name and a grade. It is never recorded as a route of the page. Routes come only from the app's own route finders.",
     "research/agents/extraction/prompt.md; the gold builders gold_ukc.py and gold_multipitch.py"),
    ("No logins, no workarounds", "A site that refuses (robots.txt, 401, 403, 429, or its recorded permission) is left alone. At most one request per second per site.",
     "research/fetch.py, research/search.py"),
    ("Raw pages stay private", "Captured pages and pictures are stored privately and attributed; they are never written to the public repo or the public site.",
     "research-data/ (git-ignored)"),
    ("An agent runs only behind its eval", "A stage that uses an agent is refused until that agent's latest test-split eval passed, unless the run is started ungated; ungated output is stamped and publishing it needs a second acceptance.",
     "research/core/gate.py"),
    ("Only the eval harness reads the test split", "Agents and tuning loops never see held-back test cases.", "research/core/evalkit.py"),
    ("Database sites are not crawled", "UKC, theCrag, Camptocamp, OpenStreetMap and the other databases are read by their own scrapers only.",
     "research/site_permissions.json default_databases"),
]

_INTERNAL = re.compile(r"^(STAGE|.*_SUFFIX|.*_KEY|.*_LABEL|.*_TITLE|SLUG|LEDGER|ROBOTS_CACHE|KIND_TABLE|DOMAIN_KINDS|HUMAN_GOLD|"
                       r"DATA_PREFIX|NOMINATIM|UNKNOWN|NO_GOLD|TOO_FEW|ONE_SITE|UNGATED|CALL_CAP|TOWER|MEASURED|KIND_MEASURED|"
                       r"NOT_MEASURED|BY_SCRAPER|AGENT|MULTI_FACT|RECORDED|SIGNALS|STATES|OPEN|CHOICES|DECIDED|LIVE_UNDECIDED)$")


def _show(v):
    if isinstance(v, float):
        return round(v, 4)
    if isinstance(v, (set, frozenset)):
        return sorted(v, key=str)
    if isinstance(v, tuple):
        return list(v)
    return v


def _simple(v) -> bool:
    if isinstance(v, (bool, int, float)) or (isinstance(v, str) and len(v) <= 90):
        return True
    return isinstance(v, (tuple, list, set, frozenset)) and len(v) <= 14 and all(isinstance(x, (str, int, float)) for x in v)


def _where(module: str) -> str:
    return module.replace(".", "/") + ".py"


def _modules() -> list[str]:
    import research.stages as st
    return (["research.fetch", "research.search", "research.climbwords", "research.source_plans.engine", "research.sources",
             "research.core.evalkit"] + [f"research.stages.{m.name}" for m in pkgutil.iter_modules(st.__path__)])


def _comment(module, name: str) -> str:
    try:
        import inspect
        for line in inspect.getsource(module).split("\n"):
            if re.match(rf"^{re.escape(name)}\b[^#]*=.*#", line):
                return line.split("#", 1)[1].strip()
    except Exception:
        pass
    return ""


def _edit(module: str, name: str) -> dict:
    """What the screen needs to change this value: its key, the value in the code, and
    whether a person has overridden it."""
    from research import settings as st
    key = f"{module}.{name}"
    try:
        default = st.default_of(key)
    except st.SettingError:
        return {"key": None}
    if not st._simple(default):
        return {"key": None}
    return {"key": key, "default": _show(default), "overridden": key in st.values()}


def settings() -> list[dict]:
    from research import settings as st
    st.apply()
    known, by = set(), {k: [] for k, _, _ in SECTIONS}
    for section, module, name, how, meaning in SETTINGS:
        mod = importlib.import_module(module)
        known.add((module, name))
        by[section].append({"name": name, "value": _show(getattr(mod, name)), "meaning": meaning,
                            "where": f"{_where(module)}  {name}", "set": how, **_edit(module, name)})
    other = []
    for mn in _modules():
        mod = importlib.import_module(mn)
        for name, v in vars(mod).items():
            if (not name.isupper() or name.startswith("_") or (mn, name) in known or _INTERNAL.match(name)
                    or not _simple(v) or getattr(mod, "__name__", "") != mn):
                continue
            other.append({"name": name, "value": _show(v), "meaning": _comment(mod, name),
                          "where": f"{_where(mn)}  {name}", "set": "code", **_edit(mn, name)})
    out = [{"id": k, "title": t, "about": a, "items": by[k]} for k, t, a in SECTIONS if k != "hard"]
    out.append({"id": "other", "title": "Other values in the code",
                "about": "Every remaining constant the code holds, with the code's own comment where it has one. Listed so nothing is hidden.",
                "items": sorted(other, key=lambda x: x["where"])})
    return out


def agents_table() -> list[dict]:
    """Each agent: model, pass marks, the eval rules its agent.json overrides, and its gate."""
    from research.core import agents, gate
    out = []
    for d in sorted((HERE / "agents").iterdir()):
        if not (d / "agent.json").exists():
            continue
        code = json.loads((d / "agent.json").read_text())
        cfg = agents.load(d.name)["config"]        # with a person's overrides of model and pass marks
        try:
            st = gate.status(d.name)
        except Exception as e:
            st = {"open": False, "reason": f"{type(e).__name__}: {e}"}
        out.append({"agent": d.name, "model": cfg.get("model"), "tools": cfg.get("tools") or [],
                    "pass_marks": cfg.get("pass_marks") or {},
                    "overrides": {k: cfg[k] for k in ("min_source_items", "max_source_share", "min_kind_sources", "met_when_unreported",
                                                      "holdout_sources") if k in cfg},
                    "code_model": code.get("model"), "code_pass_marks": code.get("pass_marks") or {},
                    "gate_open": bool(st.get("open")), "gate_reason": st.get("reason"), "report": st.get("report"),
                    "where": f"research/agents/{d.name}/agent.json"})
    return out


def permissions() -> dict:
    table = json.loads((HERE / "permissions.json").read_text())
    human = sorted(a for a, who in table.items() if who == ["human"])
    return {"human_only": human, "both": sorted(a for a in table if a not in human), "where": "research/permissions.json"}


def sites() -> dict:
    doc = json.loads((HERE / "site_permissions.json").read_text())
    rows = [{"site": d, **{k: v.get(k) for k in ("status", "rights", "basis", "contact")}} for d, v in sorted(doc["sites"].items())]
    return {"about": doc.get("about"), "sites": rows,
            "databases": [d.get("url") for d in doc.get("default_databases") or []],
            "where": "research/site_permissions.json"}


def searches() -> dict:
    doc = json.loads((HERE / "query_templates.json").read_text())
    return {"templates": [{"id": t["id"], "query": t["query"],
                           "notes": ", ".join(k for k in ("each_word", "once") if t.get(k))} for t in doc.get("templates") or []],
            "disabled": doc.get("disabled") or [], "max_altnames": doc.get("max_altnames"),
            "languages": {k: v.get("words") for k, v in (doc.get("languages") or {}).items()},
            "site_search": 'site:<site> "<crag name>"', "where": "research/query_templates.json"}


def grade_scales() -> dict:
    """The grade catalogue (research/grades.py) and the named heights, read live."""
    from research import grades
    from research.stages.extract import HEIGHT_KEYS
    schema = json.loads((HERE / "core" / "schemas" / "common.json").read_text())["$defs"]["heights"]["properties"]
    holders = {sc: sorted(p for p, allowed in grades.PART_SCALES.items() if sc in allowed) for sc in grades.SCALES}
    from research import climbtypes
    return {"kinds": [{"id": k, "meaning": m, "names": list(n), "group": "kind of climbing"} for k, (m, n) in climbtypes.KINDS.items()]
            + [{"id": k, "meaning": m, "names": list(n), "group": "form (a property)"} for k, (m, n) in climbtypes.FORMS.items()]
            + [{"id": k, "meaning": m, "names": list(n), "group": "kind, proposed"} for k, (m, n) in climbtypes.PROPOSED.items()],
            "rocks": [{"id": k, "names": list(n)} for k, n in climbtypes.ROCKS.items()]
            + [{"id": k, "names": list(n), "proposed": True} for k, n in climbtypes.PROPOSED_ROCKS.items()],
            "protection_words": {"bring (leader protection)": list(climbtypes.RACK_WORDS), "in place": list(climbtypes.FIXED_WORDS),
                                 "partly equipped": list(climbtypes.PARTLY_WORDS)},
            "scales": [{"id": k, "example": note, "pattern": rx, "parts": holders[k] or ["other"]}
                       for k, (rx, note) in grades.SCALES.items()],
            "parts": [{"id": k, "meaning": v} for k, v in grades.PART_NOTES.items()],
            "heights": [{"id": k, "meaning": schema[k]["description"]} for k in HEIGHT_KEYS],
            "where": "research/grades.py (SCALES, PART_SCALES), research/core/schemas/common.json"}


def _overrides() -> dict:
    from research import settings as st
    doc = st.load()
    return {"active": doc["values"], "history": list(reversed(doc["history"]))[:50], "where": f"research-data/{st.FILE}"}


def _vocabulary() -> dict:
    """Proposed words waiting for a person, with the vocabulary agent's report and gate."""
    from research import vocabulary
    from research.core import gate
    try:
        st = gate.status(vocabulary.AGENT)
    except Exception as e:
        st = {"open": False, "reason": f"{type(e).__name__}: {e}"}
    return {**vocabulary.listing(), "gate_open": bool(st.get("open")), "gate_reason": st.get("reason")}


def _disputes() -> dict:
    """Test answers waiting for a person's verdict (research/evaldisputes.py)."""
    from research import evaldisputes
    try:
        return evaldisputes.listing()
    except Exception as e:      # a broken report must not take the Rules screen down
        return {"cases": [], "waiting": 0, "verdicts": evaldisputes.VERDICTS, "by_agent": {}, "error": f"{type(e).__name__}: {e}"}


def build() -> dict:
    return {"hard_rules": [{"name": n, "meaning": m, "where": w} for n, m, w in HARD_RULES],
            "sections": settings(), "agents": agents_table(), "permissions": permissions(),
            "sites": sites(), "searches": searches(), "grades": grade_scales(),
            "overrides": _overrides(),
            "vocabulary": _vocabulary(),
            "disputes": _disputes(),
            "how_to_change": {"here": "A person can change any setting, and any agent's model or pass marks, on this screen, with a note. It takes effect at once, is kept in the history below and is written into the log of every run started while it is active. Changing an agent's model or pass marks closes its gate until its eval is run again.",
                              "per run": "Set when starting the stage: the web app's start dialog, the API or MCP.",
                              "file": "Edit the named config file in the repo.",
                              "code": "A constant in the named file; changing it is a code change with tests.",
                              "fixed": "A rule, not a setting."}}
