"""Have the agents that read routes off a page been measured on this value's source? (the "source not measured" mark)

An eval gate judges an AGENT on its gold. A page from a site with no gold of its own rides on
the agent's scores from other sites. This module says, for one native record, which of three
states its source is in, against the latest TEST report of the description agent, the topic
agent that names the routes and whose gold spans every site (`research.core.evalkit.measured("description")`):

    measured             the page's registrable domain has its own score;
    kind measured        the domain has none, but its kind of source (database, blog,
                         guidebook, forum, scan) is covered;
    source not measured  otherwise.

Records a database scraper wrote (extract/<source>/<id>.json, no agent involved) get
state "by scraper": no agent ever read them.

The kind of a real page's domain is never guessed: the lead's `source_kind` (set by a
person in Survey with leads.set_kind), else the table `_sources/domain-kinds.json` under
the data root ({"domains": {"example.org": "blog"}}), else unknown.

The mark is computed at Normalise (stored on each draft candidate as `source_check`) and
shown in Review; it never changes what the descent section does. Domains are keyed as
evalkit.registrable_domain keys the gold (same suffix list), and the kind table is the one
evalkit.DOMAIN_KINDS names.
"""
from __future__ import annotations

import re
from urllib.parse import urlparse

from research.core import ids, lineage, store

AGENT = "description"
KINDS = ("database", "blog", "guidebook", "forum", "scan")
MEASURED, KIND_MEASURED, NOT_MEASURED, BY_SCRAPER = "measured", "kind measured", "source not measured", "by scraper"
STATES = (MEASURED, KIND_MEASURED, NOT_MEASURED, BY_SCRAPER)
NOT_MEASURED_TITLE = "The reading agents have never been scored on pages from this site. Check the quote."
KIND_TABLE = "_sources/domain-kinds.json"

# Rule 2: a domain supplying MORE than this many extracted records in one research, and not
# measured, gets one labelling request. The one place to change it.
LABEL_THRESHOLD = 30
LABEL_PAGES = 15

# second-level public suffixes common on climbing sites (no network, no dependency)
_SECOND_LEVEL = {"co.uk", "org.uk", "ac.uk", "gov.uk", "me.uk", "ltd.uk", "plc.uk", "co.nz", "org.nz",
                 "com.au", "net.au", "org.au", "co.za", "com.br", "com.ar", "com.mx", "co.jp", "or.jp",
                 "com.cn", "com.tw", "co.kr", "co.in", "co.at", "or.at", "com.es", "org.es", "com.pl",
                 "co.il", "com.tr", "com.sg", "com.hk", "gv.at", "co.it"}


def registrable_domain(url: str | None) -> str | None:
    """'https://it.wikipedia.org/wiki/X' -> 'wikipedia.org'; 'www.ukclimbing.co.uk' ->
    'ukclimbing.co.uk'. None for uploads and anything without a host."""
    if not url or not isinstance(url, str):
        return None
    host = urlparse(url if "//" in url else "//" + url).hostname if not url.startswith("upload:") else None
    if not host or re.fullmatch(r"[\d.]+", host):
        return host or None
    parts = host.lower().rstrip(".").split(".")
    if len(parts) <= 2:
        return ".".join(parts)
    n = 3 if ".".join(parts[-2:]) in _SECOND_LEVEL else 2
    return ".".join(parts[-n:])


def kind_table() -> dict:
    """{domain: kind} from the data root's table (a person writes it; empty when absent)."""
    if not store.exists(KIND_TABLE):
        return {}
    doc = store.read_json(KIND_TABLE)
    doms = doc.get("domains", doc) if isinstance(doc, dict) else {}
    return {d: k for d, k in doms.items() if k in KINDS}


def measured_table(agent: str = AGENT, fn=None) -> dict:
    """evalkit.measured(agent), imported lazily; empty when it is missing or has no report.
    `fn` replaces it (tests)."""
    if fn is None:
        from research.core import evalkit
        fn = getattr(evalkit, "measured", None)
    if fn is None:
        return {"domains": {}, "kinds": {}}
    try:
        got = fn(agent) or {}
    except (KeyError, FileNotFoundError, ValueError):
        got = {}
    return {"domains": got.get("domains") or {}, "kinds": got.get("kinds") or {}}


def _domain_entry(domain: str | None, domains: dict) -> tuple[str | None, dict | None]:
    if not domain:
        return None, None
    for d in (domain, "www." + domain):
        if d in domains:
            return d, domains[d]
    for d, e in domains.items():      # a report keyed by host: it.wikipedia.org under wikipedia.org
        if registrable_domain(d) == domain:
            return d, e
    return None, None


def state_of(domain: str | None, kind: str | None, table: dict) -> dict:
    """The mark for one source: {state, domain, kind, domain_n, kind_sources}."""
    _, e = _domain_entry(domain, table.get("domains") or {})
    n = (e or {}).get("n") or 0
    # a domain is measured when the report says so (enough scored test items); a report
    # without the flag counts any scored item
    if e and e.get("measured", n > 0):
        return {"state": MEASURED, "domain": domain, "kind": kind, "domain_n": n, "kind_sources": None}
    k = (table.get("kinds") or {}).get(kind) if kind else None
    if k and k.get("covered"):
        srcs = k.get("sources")
        return {"state": KIND_MEASURED, "domain": domain, "kind": kind, "domain_n": n or None,
                "kind_sources": len(srcs) if isinstance(srcs, (list, tuple, set)) else srcs}
    return {"state": NOT_MEASURED, "domain": domain, "kind": kind, "domain_n": n or None, "kind_sources": None}


def is_agent_record(key: str) -> bool:
    """extract/<source>/<capture_id>/<run>/<stem>.json: written by the topic agents.
    Flat extract/<source>/<id>.json records come from a database scraper."""
    return bool(re.search(r"/extract/[^/]+/[0-9a-f]{16}/[^/]+/[^/]+\.json$", key or ""))


class Marker:
    """Marks for one research, with the leads, captures and report read once."""

    def __init__(self, research_id: str, *, table: dict | None = None, fn=None):
        self.rid = research_id
        self.table = measured_table(fn=fn) if table is None else table
        self.kinds = kind_table()
        p = ids.research_prefix(research_id)
        leads = store.read_json(f"{p}/leads.json")["leads"] if store.exists(f"{p}/leads.json") else []
        self.lead_kind = {x["id"]: x.get("source_kind") for x in leads}
        self.lead_kind_by_domain = {}
        for x in leads:
            d = registrable_domain(x.get("url"))
            if d and x.get("source_kind"):
                self.lead_kind_by_domain.setdefault(d, x["source_kind"])
        self._manifest = None
        self._recs: dict[str, dict | None] = {}
        self.at = lineage.now()

    def manifest(self) -> dict:
        if self._manifest is None:
            from research.stages import extract
            self._manifest = extract.manifest(self.rid)
        return self._manifest

    def kind(self, domain: str | None, lead_id: str | None) -> tuple[str | None, str | None]:
        """(kind, where it came from: lead | table | None). Never guessed."""
        if lead_id and self.lead_kind.get(lead_id):
            return self.lead_kind[lead_id], "lead"
        if domain and self.lead_kind_by_domain.get(domain):
            return self.lead_kind_by_domain[domain], "lead"
        if domain and self.kinds.get(domain):
            return self.kinds[domain], "table"
        return None, None

    def record(self, key: str) -> dict | None:
        if key not in self._recs:
            self._recs[key] = store.read_json(key) if store.exists(key) else None
        return self._recs[key]

    def for_record(self, key: str, rec: dict | None = None) -> dict:
        """The `source_check` stored with a candidate of this native record."""
        rec = rec if rec is not None else (self.record(key) or {})
        url = rec.get("source_url")
        domain = registrable_domain(url)
        lead_id = None
        cap = rec.get("capture") or ""
        m = re.search(r"/([0-9a-f]{16})[.\-]", cap)
        if m:
            lead_id = (self.manifest().get(m.group(1)) or {}).get("lead_id")
        kind, kind_from = self.kind(domain, lead_id)
        if not is_agent_record(key):
            out = {"state": BY_SCRAPER, "domain": domain, "kind": kind, "domain_n": None, "kind_sources": None}
        else:
            out = state_of(domain, kind, self.table)
        return {**out, "agent": AGENT, "kind_from": kind_from, "at": self.at}


def mark(research_id: str, key: str, rec: dict | None = None, *, fn=None) -> dict:
    return Marker(research_id, fn=fn).for_record(key, rec)
