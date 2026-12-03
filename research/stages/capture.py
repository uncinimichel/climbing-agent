"""Stage 4, Capture: raw pages, pictures and files, verbatim, plus the search queue.

Actions: capture.plan, capture.run, capture.status, capture.reclean, recipe.propose, recipe.run, recipe.check,
recipe.approve, recipe.reject.

Storage, per research (raw is private, never published):

    capture/<source>/<capture_id>.<ext>             raw bytes exactly as fetched (+ .lineage.json)
    capture/<source>/<capture_id>.clean.txt         cleaned text DERIVED from the raw (regenerate_text)
    capture/<source>/<capture_id>.capture.json     manifest entry, schema "capture"
    capture-queue.json                              persistent queue of search and fetch jobs
    recipes/<domain>.preview.json                   recipe preview for a human (recipe.propose / recipe.run)
    recipes/queue.json                              sites queued for one recipe run each (recipe.run)

<source> is the page's host as a slug ("it-wikipedia-org"); a picture sits in its page's
source folder with `parent` = the page's capture id. Uploads use source "upload".
Captures are shared by page address: if any research holds an ok capture of the same URL
younger than FRESH_DAYS, this research gets a manifest pointing at that raw instead of a
new fetch. A re-fetch never overwrites different raw bytes: they go to <capture_id>-<n>.<ext>.

Hooks for tests and for other stages (module attributes):
    CLIENT       httpx.Client for the fetcher (None: a real one)
    PERMISSION   fn(url) -> {"status", "reason"} (None: survey's site_permission, else ask_first)
    SEARCH_API   module/object with search(), quota(), SearchBudgetError (None: research.search)
    AGENT_CALL   call(prompt, model, tools) for the recipe agent (None: the claude command)
"""
from __future__ import annotations

import hashlib
import io
import math
import mimetypes
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from research import fetch as fetchmod
from research import query_variants
from research.core import agents, gate, ids, lineage, store
from research.core.actions import action, require_human
from research.core.schemas import validate
from research.recipes import engine, reading

STAGE = "capture"
FRESH_DAYS = 30
MAX_IMAGES = 8
MIN_IMAGE_PX = 64
DEFAULT_RIGHTS = "copyrighted"
CLIENT = None
PERMISSION = None
SEARCH_API = None
AGENT_CALL = None

EXT = {"text/html": "html", "application/xhtml+xml": "html", "image/jpeg": "jpg", "image/png": "png",
       "image/gif": "gif", "image/webp": "webp", "image/svg+xml": "svg", "application/pdf": "pdf",
       "application/json": "json", "text/plain": "txt", "application/xml": "xml", "text/xml": "xml"}
SEARCH_BACKENDS = ("agent", "serpapi")   # agent: claude -p with WebSearch (subscription); serpapi: paid quota
DEFAULT_SEARCH_BACKEND = "agent"
MAX_AGENT_SEARCHES = 20                   # agent searches per capture run (each is one model call)
# Local words for "climbing route / topo / report", added to every per-route query.
ROUTE_WORDS = {"it": "via arrampicata relazione topo", "de": "Kletterroute Topo Tourenbericht",
               "en": "climbing route topo report", "fr": "voie escalade topo compte rendu",
               "es": "vía escalada croquis reseña", "ca": "via escalada croquis ressenya",
               "sl": "smer plezanje skica opis", "pt": "via escalada croqui relato",
               "cs": "cesta lezení topo popis", "pl": "droga wspinaczka topo opis"}
CLIMBING = {"it": "arrampicata", "de": "Klettern", "en": "climbing", "fr": "escalade", "es": "escalada",
            "ca": "escalada", "sl": "plezanje", "pt": "escalada"}
ICON_WORDS = re.compile(r"icon|logo|sprite|avatar|emoji|smil(?:e|ey|ies)|emoticon|badge|spacer|pixel|blank\.gif", re.I)
DROP_TAGS = ["script", "style", "noscript", "template", "iframe", "svg", "form", "button", "nav",
             "footer", "aside", "input", "select"]
BLOCKS = ["p", "div", "section", "article", "ul", "ol", "table", "tr", "dl", "dt", "dd", "pre",
          "blockquote", "figure", "figcaption", "caption", "header", "main",
         "nav", "footer", "aside", "form", "fieldset", "details", "summary", "address"]


# -- small helpers ---------------------------------------------------------------

def _p(rid: str) -> str:
    return ids.research_prefix(rid)


def source_for(url: str) -> str:
    return ids.slug(engine.domain_of(url))


def _ext(content_type: str | None, url: str) -> str:
    if content_type in EXT:
        return EXT[content_type]
    tail = urlsplit(url).path.rsplit(".", 1)
    return tail[1].lower() if len(tail) == 2 and tail[1].isalnum() and len(tail[1]) <= 5 else "bin"


def _age_days(stamp: str) -> float:
    try:
        t = datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%S%z")
    except ValueError:
        return math.inf
    return (datetime.now(timezone.utc) - t) / timedelta(days=1)


def manifest_key(rid: str, source: str, cid: str) -> str:
    return f"{_p(rid)}/capture/{source}/{cid}.capture.json"


def manifests(rid: str) -> list[dict]:
    return [store.read_json(k) for k in store.list_keys(f"{_p(rid)}/capture") if k.endswith(".capture.json")]


def find_fresh(cid: str, days: float = FRESH_DAYS) -> tuple[str, dict] | None:
    """Newest ok capture of this capture id in any research, if younger than `days`."""
    best = None
    for k in store.list_keys("research"):
        if k.endswith(f"/{cid}.capture.json"):
            m = store.read_json(k)
            if m.get("status") == "ok" and _age_days(m["fetched_at"]) < days:
                if best is None or m["fetched_at"] > best[1]["fetched_at"]:
                    best = (k, m)
    return best


# -- cleaned text (derived, regenerable) --------------------------------------------

MAIN_MIN_SHARE, MAIN_MIN_CHARS = 0.25, 1500


def _visible_len(el) -> int:
    """Length of the text a reader sees: scripts, styles and templates do not count."""
    return len(_squash(" ".join(s for s in el.find_all(string=True)
                                if s.parent.name not in ("script", "style", "noscript", "template"))))


def main_element(soup: BeautifulSoup, selector: str | None = None):
    """The element holding the page's content. A <main>, <article> or #content is only
    trusted when it really holds the content: some sites leave an almost empty <main>
    ("Loading") and put the text elsewhere, so a candidate with under a quarter of the
    page's visible text (and under 1500 characters) is passed over, down to <body>."""
    if selector:
        el = soup.select_one(selector)
        if el is not None:
            return el
    body = soup.body or soup
    total = _visible_len(body)
    for el in (soup.select_one("#mw-content-text"), soup.find("main"), soup.find(attrs={"role": "main"}),
               soup.find("article"), soup.select_one("#content, #main, .content")):
        if el is None:
            continue
        n = _visible_len(el)
        if n >= MAIN_MIN_CHARS or n >= MAIN_MIN_SHARE * total:
            return el
    return body


def _title_block(soup: BeautifulSoup, root):
    """The page's own title when it sits outside the content element (a route's name and
    grade in a header above <div id="main">): the single <h1>, with its parent when that
    parent is a short heading block. None when the title is already inside root."""
    if root.find("h1") is not None or root.name == "h1":
        return None
    # a site logo is often an <h1> too: one that is, or only holds, a link
    h1s = [h for h in soup.find_all("h1")
           if h.find_parent("a") is None
           and not (h.find("a") is not None and _squash(h.get_text(" ")) == _squash(h.find("a").get_text(" ")))]
    if len(h1s) != 1 or root in h1s[0].parents:
        return None
    h1, parent = h1s[0], h1s[0].parent
    if parent is not None and parent.name not in ("body", "html") and root not in parent.find_all(True) \
            and parent is not root and _visible_len(parent) <= 300:
        return parent
    return h1


FORM_KEEP_SHARE, FORM_KEEP_CHARS = 0.3, 1500


def _keep_content_forms(root) -> None:
    """A <form> is normally a comment or search form and is dropped. Some sites wrap the
    content itself in one (a route list with tick boxes, a whole ASP.NET page): a form
    holding a large part of the text is turned into a plain block so its content stays.
    Its inputs and buttons are still dropped with the other controls."""
    total = _visible_len(root) or 1
    for f in root.find_all("form"):
        n = _visible_len(f)
        if n >= FORM_KEEP_CHARS or n >= FORM_KEEP_SHARE * total:
            f.name = "div"


# Page furniture that is never climbing content, found by its class or id. Class and id
# values are split into lower-case tokens ("_bannerContainer_83xps" -> banner, container;
# "wpd-comment-info-bar" -> wpd, comment, info, bar). A token in JUNK_TOKENS, or a phrase
# matching JUNK_PHRASES on the raw value, marks the element as junk.
JUNK_TOKENS = {
    "cookie", "cookies", "cookiebanner", "cookielaw", "consent", "gdpr", "iubenda", "cmplz",   # cookie banners
    "share", "shares", "sharing", "sharer", "sharedaddy", "addtoany", "shariff", "social", "socials",  # share buttons
    "newsletter", "subscribe", "popup", "modal", "lightbox",
    "breadcrumb", "breadcrumbs", "pagination", "pager", "paging", "menu", "navbar", "nav", "navigation",
    "topbar", "sidebar", "related", "teaser", "teasers", "recommendations", "recommended",
    "ad", "ads", "adslot", "adsbygoogle", "advert", "adverts", "advertisement", "banner", "sponsor", "sponsored",
    "promo", "login", "signup", "scrolltotop", "backtotop", "rating", "ratings", "privacy", "scrubber",
    "ambox", "navbox", "catlinks", "sisterproject", "noviewer"}
JUNK_PHRASES = re.compile(r"comment-?respond|comment-?form|comment-?info-?bar|comments?-?title|reply-?link|"
                          r"reply-?form|post-?rating|thread-?head|skip-?link|screen-?reader|sr-only|"
                          r"visually-?hidden|to-?top\b|wp-?block-?latest-?posts|read-?more", re.I)
JUNK_ROLES = {"navigation", "banner", "contentinfo", "complementary", "search", "dialog", "alertdialog"}
NEVER_JUNK = {"html", "body", "main", "article", "h1", "h2", "h3", "h4", "h5", "h6", "table", "tr", "td", "th"}
# A link whose whole text is one of these is a "read more" teaser link.
READ_MORE = re.compile(r"^(read more|more|mehr|weiterlesen|mehr lesen|mehr erfahren|mehr infos?|zum artikel|"
                       r"leggi|leggi di più|leggi tutto|leggi ancora|continua a leggere|maggiori info|"
                       r"maggiori informazioni|scopri|scopri di più|en savoir plus|lire la suite|lire plus|"
                       r"leer más|ver más|seguir leyendo|continue reading|learn more|view more|zum shop)"
                       r"\s*[»›→>….]*$", re.I)
# Forum BBCode left in the text ([/url:6rwf6jvd], [youtube:3gb9j1pm], [img]...).
BBCODE = re.compile(r"\[/?(?:url|img|youtube|video|quote|b|i|u|s|size|color|center|list|\*|code|spoiler)"
                    r"(?::[a-z0-9]+)?(?:=[^\]\n]{0,200})?\]", re.I)
LAZY_SRC = ("data-src", "data-lazy-src", "data-original", "data-lazy", "data-srcset", "srcset")
JUNK_LINES = re.compile(r"^(?:[-–•·*]|&nbsp;|werbung|anzeige|advertisement|pubblicità|publicité|publicidad|"
                        r"\[permission to view this media is denied\])$", re.I)
EMPTY_BULLET = re.compile(r"^(?:[-–•·*]|&nbsp;)$")   # a list item left empty (our own "- " with nothing after)
MODIFIER = re.compile(r"^(?:[Hh]as|[Ww]ith|[Ww]ithout|[Nn]o|[Ii]s|[Ss]how|[Hh]ide|[Cc]an)(?:[-_]|(?=[A-Z]))")
LINK_DENSE = 0.8     # share of a block's text inside links above which a link list is navigation
LINK_LIST_SHARE = 0.3  # a link list holding more of the page's text than this is content
MAX_TEASER = 600      # a teaser card is shorter than this (characters of text)
DEDUPE_MIN = 60       # a repeated paragraph at least this long is dropped after its first time


def _tokens(value) -> set[str]:
    if isinstance(value, (list, tuple)):
        value = " ".join(value)
    out = set()
    for part in re.split(r"[\s]+", value or ""):
        if MODIFIER.match(part):  # "hasSidebar", "with-ads", "no-share": says what is beside it, not what it is
            continue
        for t in re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|\d+", part):
            out.add(t.lower())
        out.update(p.lower() for p in re.split(r"[^A-Za-z0-9]+", part))
    return out - {""}


GALLERY_TOKENS = {"lightbox", "modal", "popup"}  # junk as text (duplicate links), but they hold gallery photos


def _is_junk_box(el, *, pictures: bool = False) -> bool:
    if el.name in NEVER_JUNK or el.attrs is None:
        return False
    if el.get("role") in JUNK_ROLES and not (pictures and el.get("role") == "dialog"):
        return True
    names = " ".join(el.get("class") or []) + " " + (el.get("id") or "")
    junk = JUNK_TOKENS - GALLERY_TOKENS if pictures else JUNK_TOKENS
    return bool(_tokens(names) & junk) or bool(JUNK_PHRASES.search(names))


def _text_len(el) -> int:
    return len(_squash(el.get_text(" ")))


def _guarded(el, root_len: int, share: float = 0.5) -> bool:
    """True when el must stay whatever its class or link density says: it holds the page
    title (h1) or more than `share` of the page's text (a list of route links that IS the
    page)."""
    return el.find("h1") is not None or _text_len(el) > share * max(root_len, 1)


def img_src(img) -> str | None:
    """The real address of an <img>: src, or a lazy-loading attribute when src is a
    data: placeholder. None when there is no real address."""
    for attr in ("src",) + LAZY_SRC:
        v = (img.get(attr) or "").strip()
        if attr.endswith("srcset") and v:
            v = v.split(",")[0].strip().split(" ")[0]
        if v and not v.startswith("data:"):
            return v
    return None


def _gone(el) -> bool:
    """Decomposed already (itself or with an ancestor)."""
    return el.attrs is None or el.parent is None


def _drop_junk(root) -> None:
    """Remove page furniture inside the main element, never climbing content:
    cookie banners, share buttons, comment forms, ratings, ads, menus and breadcrumbs
    (by class, id or role); link-dense lists (navigation and footer link lists, "more on
    this" lists); repeated "read more" teaser cards."""
    root_len = _text_len(root)
    for el in list(root.find_all(True)):
        if not _gone(el) and _is_junk_box(el) and not _guarded(el, root_len):
            el.decompose()
    # link lists: a block whose text is nearly all link text (menus, footers, tag clouds,
    # "related articles"). Tables are never touched (pitch tables).
    for el in list(root.find_all(["ul", "ol", "div", "section", "header", "menu", "p", "dl"])):
        if _gone(el) or el.find_parent("table") is not None or el.find("table") is not None:
            continue
        links = [a for a in el.find_all("a") if a.get("href") and not a["href"].startswith("#")]
        if len(links) < 3 or _guarded(el, root_len, LINK_LIST_SHARE):
            continue
        total = _text_len(el)
        in_links = sum(len(_squash(a.get_text(" "))) for a in links)
        if total and in_links / total >= LINK_DENSE:
            el.decompose()
    # read-more teasers: only when the page repeats them (a teaser grid), never a lone link
    more = [a for a in root.find_all("a") if READ_MORE.match(_squash(a.get_text(" ")))]
    if len(more) >= 2:
        for a in more:
            if _gone(a):
                continue
            card = a
            while (card.parent is not None and card.parent is not root and card.parent.name not in NEVER_JUNK
                   and _text_len(card.parent) <= MAX_TEASER
                   and sum(1 for x in card.parent.find_all("a") if x in more) == 1):
                card = card.parent
            card.decompose()


def _dedupe(paragraphs: list[str]) -> list[str]:
    seen, out = set(), []
    for p in paragraphs:
        key = re.sub(r"\s+", " ", p).strip()
        if len(key) >= DEDUPE_MIN and key in seen:
            continue
        seen.add(key)
        out.append(p)
    return out


CLEAN_MODES = ("minimal", "trimmed", "fallback")
# The mode Capture and Extract use (derive_text, regenerate_text). See README "Page cleaning modes".
# Owner's decision 2026-12-03: trim the least and keep it simple. Measured the same day
# (research.loops.cleanmodes, README "Page cleaning modes"): minimal lost no expected value,
# invented nothing, and "fallback" chose minimal on 60 of 64 pages anyway.
DEFAULT_CLEAN_MODE = "minimal"
FALLBACK_SHARE = 0.8   # fallback: trimmed unless it keeps under this share of minimal's text
MINIMAL_DROP = ["script", "style", "noscript", "template", "svg", "iframe", "input", "select", "button", "textarea"]
HIDDEN_STYLE = re.compile(r"display\s*:\s*none|visibility\s*:\s*hidden", re.I)


def _hidden(el) -> bool:
    """Hidden from a reader: the hidden attribute, aria-hidden=true, inline display:none
    or visibility:hidden."""
    if el.attrs is None:
        return False
    return (el.has_attr("hidden") or str(el.get("aria-hidden", "")).strip().lower() == "true"
            or bool(HIDDEN_STYLE.search(el.get("style") or "")))


def clean_html(raw: bytes, base_url: str, selector: str | None = None, mode: str = "trimmed") -> str:
    """A page as plain text, in one of three modes (CLEAN_MODES). Every mode keeps the same
    output conventions: "Title:" and "URL:" lines, links as [text](url), images as
    [image: alt](url), headings as #, list items as "- ", table cells ending " | ".

    trimmed   the main content only: scripts, forms (comment forms), navigation, footers,
              cookie banners, share buttons, ratings, ads, link-dense lists, repeated
              read-more teasers, inline data: images, forum BBCode remnants, empty bullets
              and repeated paragraphs removed.
    minimal   the whole <body> (a selector is ignored): only scripts, styles, noscript,
              templates, svg, iframes, elements hidden from a reader (hidden, aria-hidden,
              inline display:none / visibility:hidden), inline data: images, form CONTROLS
              (the form's own content stays) and exact repeated blocks are removed.
              Navigation, headers, footers, sidebars and comments stay: the extraction
              model ignores them.
    fallback  trimmed, unless trimmed keeps under FALLBACK_SHARE of minimal's text; then
              minimal."""
    if mode == "fallback":
        trimmed = clean_html(raw, base_url, selector, "trimmed")
        minimal = clean_html(raw, base_url, selector, "minimal")
        return trimmed if len(trimmed) >= FALLBACK_SHARE * len(minimal) else minimal
    if mode not in CLEAN_MODES:
        raise ValueError(f"unknown cleaning mode {mode!r} (have: {', '.join(CLEAN_MODES)})")
    soup = BeautifulSoup(raw, "html.parser")
    title = soup.title.get_text(" ", strip=True) if soup.title else ""
    if mode == "minimal":
        root = soup.body or soup
        for t in root.find_all(MINIMAL_DROP):
            t.decompose()
        for t in list(root.find_all(True)):
            if not _gone(t) and _hidden(t):
                t.decompose()
        return _to_text(root, base_url, title, minimal=True)
    root = main_element(soup, selector)
    head = None if selector else _title_block(soup, root)
    if head is not None:                      # title outside the content element: keep it
        wrap = soup.new_tag("div")
        root.insert_before(wrap)
        wrap.append(head.extract())
        wrap.append(root.extract())
        root = wrap
    _keep_content_forms(root)
    for t in root.find_all(DROP_TAGS):
        t.decompose()
    for t in root.select('[role="navigation"], [aria-hidden="true"], .mw-editsection'):
        t.decompose()
    _drop_junk(root)
    return _to_text(root, base_url, title, minimal=False)


def _to_text(root, base_url: str, title: str, *, minimal: bool) -> str:
    """The shared conversion of a cleaned element to text (links, images, headings, lists,
    table cells). minimal keeps BBCode and "advertisement" lines as they are; both drop
    empty bullets and exact repeated blocks."""
    bb = (lambda s: s) if minimal else (lambda s: BBCODE.sub("", s))
    for a in root.find_all("a"):
        text, href = bb(a.get_text(" ", strip=True)).strip(), a.get("href")
        if href and not href.startswith(("#", "javascript:", "data:")):
            a.replace_with(f"[{text}]({urljoin(base_url, href)})" if text else "")
        else:
            a.replace_with(text)
    for img in root.find_all("img"):
        src = img_src(img)
        img.replace_with(f" [image: {img.get('alt', '').strip()}]({urljoin(base_url, src)}) " if src else "")
    for h in root.find_all(["h1", "h2", "h3", "h4", "h5", "h6"]):
        h.insert(0, "\n\n" + "#" * int(h.name[1]) + " ")
        h.append("\n")
    for li in root.find_all("li"):
        li.insert(0, "\n- ")
    for c in root.find_all(["td", "th"]):
        c.append(" | ")
    for br in root.find_all("br"):
        br.replace_with("\n")
    for b in root.find_all(BLOCKS):
        b.append("\n")
    lines = [re.sub(r"[ \t ]+", " ", bb(ln)).strip() for ln in root.get_text().splitlines()]
    junk = EMPTY_BULLET if minimal else JUNK_LINES
    lines = ["" if junk.match(ln) else ln for ln in lines]
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    text = "\n\n".join(_dedupe(text.split("\n\n")))
    return f"Title: {title}\nURL: {base_url}\n\n{text}\n"


def pdf_text(raw: bytes) -> str | None:
    try:
        from pypdf import PdfReader
        text = "\n\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(raw)).pages).strip()
    except Exception:
        return None
    return text or None


# -- pages that need a real browser ------------------------------------------------------
#
# Some pages are drawn by script: the saved HTML holds an empty shell, a loading message or
# the content as an inline data table the browser turns into the visible list (UKC crag
# pages: `table_data = [...]`, the route list is not in the HTML text). Their cleaned text
# is not trustworthy, so Extract skips them and they are listed as "needs a browser" for a
# later deployment with a headless browser. Mechanical, no agent. Tuned on the saved pages
# (README "Pages that need a browser"): a low visible-text share alone does not separate
# them (ordinary magazine pages run under 2%), so every rule needs a mark of a script app.

NB_LOW_TEXT = 1000        # visible characters under which a page with an app mark is an empty shell
NB_LOADING_TEXT = 200     # visible characters under which a loading message is all there is
NB_SCRIPT_SHARE = 0.5     # inline script bytes / page bytes: "a body that is mostly script"
NB_STATE_BYTES = 20_000   # an inline JSON state blob at least this large
NB_TABLE_ROWS = 10        # an inline data table: at least this many records with shared keys...
NB_TABLE_UNSEEN = 0.6     # ...whose names are mostly (this share) absent from the visible text
APP_ROOT_IDS = re.compile(r"^(?:app|root|__next|__nuxt|___gatsby|svelte|q-app|main-app|react-root)$", re.I)
JS_NOTICE = re.compile(r"enable javascript|javascript (?:is )?(?:required|disabled|turned off)|requires javascript|"
                       r"turn on javascript|javascript aktivieren|javascript einschalten|"
                       r"attiva(?:re)? (?:il )?javascript|abilita(?:re)? (?:il )?javascript|"
                       r"activer (?:le )?javascript|activa(?:r)? (?:el )?javascript|habilita(?:r)? (?:el )?javascript", re.I)
LOADING = re.compile(r"^\W*(?:loading|lädt|wird geladen|laden|caricamento(?: in corso)?|chargement(?: en cours)?|"
                     r"cargando|carregando|please wait|bitte warten|attendere)\W*$", re.I)
STATE_NAMES = re.compile(r"__NEXT_DATA__|__NUXT__|__INITIAL_STATE__|__APOLLO_STATE__|__PRELOADED_STATE__|"
                         r"__remixContext|__sveltekit")
_DECODER = None


def _data_tables(code: str, limit: int = 200):
    """JSON arrays of objects found in one inline script (`x = [{...}, ...]`)."""
    import json
    global _DECODER
    _DECODER = _DECODER or json.JSONDecoder()
    out, upto = [], 0
    for n, m in enumerate(re.finditer(r"\[\s*\{", code)):
        if n >= limit:
            break
        if m.start() < upto:
            continue
        try:
            doc, end = _DECODER.raw_decode(code[m.start():])
        except ValueError:
            continue
        upto = m.start() + end
        out.append(doc)
    return out


def _record_lists(doc, acc: list, depth: int = 0) -> None:
    if depth > 6:
        return
    if isinstance(doc, list):
        rows = [d for d in doc if isinstance(d, dict)]
        if len(rows) >= NB_TABLE_ROWS:
            common = set(rows[0]).intersection(*[set(d) for d in rows[1:]])
            if len(common) >= 3:
                acc.append((rows, common))
        for d in doc:
            _record_lists(d, acc, depth + 1)
    elif isinstance(doc, dict):
        for v in doc.values():
            _record_lists(v, acc, depth + 1)


def _label_values(rows: list[dict], key: str) -> list[str]:
    """Readable names in one column: letters, at most 200 characters, not an identifier."""
    return [r[key] for r in rows if isinstance(r.get(key), str) and len(r[key]) <= 200
            and re.search(r"[^\W\d_]{2}", r[key]) and not re.fullmatch(r"[a-z0-9_.:/#-]+", r[key])]


def browser_check(raw: bytes, content_type: str | None = "text/html") -> dict:
    """{"needs_browser": bool, "reason": str | None} for one saved page (HTML only)."""
    import json
    if (content_type or "") not in ("text/html", "application/xhtml+xml"):
        return {"needs_browser": False, "reason": None}
    soup = BeautifulSoup(raw, "html.parser")
    body = soup.body or soup
    visible = _squash(" ".join(s for s in body.find_all(string=True)
                               if s.parent.name not in ("script", "style", "noscript", "template")))
    size = max(len(raw), 1)
    if len(visible) <= NB_LOADING_TEXT and LOADING.match(visible or "x"):
        return {"needs_browser": True, "reason": f"the visible text is only a loading message ({visible[:60]!r})"}
    scripts = [s for s in soup.find_all("script") if not s.get("src")]
    inline = [s for s in scripts if (s.get("type") or "").lower() != "application/ld+json"]
    script_bytes = sum(len(s.string or "") for s in inline)
    marks = []
    roots = [el.get("id") for el in soup.find_all(id=APP_ROOT_IDS) if _visible_len(el) < NB_LOADING_TEXT]
    if roots:
        marks.append(f"an empty app root (#{roots[0]})")
    notice = " ".join(n.get_text(" ") for n in soup.find_all("noscript")) + " " + visible[:2000]
    if JS_NOTICE.search(notice):
        marks.append("an 'enable JavaScript' notice")
    if script_bytes >= NB_SCRIPT_SHARE * size:
        marks.append(f"a body that is mostly script ({script_bytes * 100 // size}% of the page)")
    states = [s for s in inline if (s.get("type") or "").lower() == "application/json"
              and len(s.string or "") >= NB_STATE_BYTES] or [s for s in inline if STATE_NAMES.search(s.string or "")]
    if states:
        marks.append("a large inline JSON state")
    if marks and len(visible) < NB_LOW_TEXT:
        return {"needs_browser": True,
                "reason": f"little visible text ({len(visible)} characters in {size} bytes) and " + ", ".join(marks)}
    # content shipped as an inline data table the browser draws (the visible text lacks its names)
    vis_ws = _squash(visible)
    for s in inline:
        code = s.string or ""
        if len(code) < 500:
            continue
        docs = []
        if (s.get("type") or "").lower() == "application/json":
            try:
                docs.append(json.loads(code))
            except ValueError:
                pass
        docs += _data_tables(code)
        acc: list = []
        for d in docs:
            _record_lists(d, acc)
        for rows, common in acc:
            key = max(sorted(common), key=lambda k: len(_label_values(rows, k)))
            names = _label_values(rows, key)
            if len(names) < NB_TABLE_ROWS:
                continue
            unseen = sum(1 for v in names if _squash(v) not in vis_ws)
            if unseen >= NB_TABLE_UNSEEN * len(names):
                return {"needs_browser": True,
                        "reason": f"an inline data table of {len(rows)} records whose '{key}' values are not in the "
                                  f"visible text ({unseen} of {len(names)} missing): the list is drawn by script"}
    return {"needs_browser": False, "reason": None}


def derive(raw: bytes, content_type: str | None, url: str, selector: str | None = None,
           mode: str | None = None, recipe: dict | None = None) -> dict:
    """The cleaned text of one capture and what is recorded with it:
    {"text", "text_status", "text_mode", "needs_browser", "needs_browser_reason",
     "text_recipe", "text_recipe_note"}.
    text_status "needs_browser": the text is kept (for a person to look at) but is not
    trustworthy and Extract does not read it.
    recipe: a site recipe whose reading applies (reading.for_url; approved by a human and
    passed the safety rule). Used in minimal mode only, and only when THIS page loses
    nothing by it (reading.guarded_text); otherwise the plain minimal text is kept and
    text_recipe_note says why."""
    ct = content_type or ""
    out = {"text": None, "text_status": "none", "text_mode": None, "needs_browser": None, "needs_browser_reason": None,
           "text_recipe": None, "text_recipe_note": None}
    if ct in ("text/html", "application/xhtml+xml"):
        mode = mode or DEFAULT_CLEAN_MODE
        nb = browser_check(raw, ct)
        text = None
        if recipe is not None and mode == "minimal" and not nb["needs_browser"] and reading.applies(recipe):
            text, note = reading.guarded_text(raw, url, recipe)
            out.update(text_recipe=recipe["domain"] if text is not None else None, text_recipe_note=note)
        out.update(text=text if text is not None else clean_html(raw, url, selector, mode), text_mode=mode,
                   text_status="needs_browser" if nb["needs_browser"] else "extracted",
                   needs_browser=nb["needs_browser"], needs_browser_reason=nb["reason"])
    elif ct == "application/pdf":
        t = pdf_text(raw)
        out.update(text=t, text_status="extracted" if t else "not_extracted")
    elif ct.startswith("text/"):
        out.update(text=raw.decode("utf-8", "replace"), text_status="extracted")
    return out


def derive_text(raw: bytes, content_type: str | None, url: str, selector: str | None = None,
                mode: str | None = None, recipe: dict | None = None):
    """(text or None, text_status). See derive()."""
    d = derive(raw, content_type, url, selector, mode, recipe)
    return d["text"], d["text_status"]


RECORDED = ("text_mode", "needs_browser", "needs_browser_reason", "text_recipe", "text_recipe_note")


def _record_fields(d: dict) -> dict:
    """The optional manifest fields derive() decides (only those it set)."""
    return {k: d[k] for k in RECORDED if d.get(k) is not None}


def regenerate_text(manifest_k: str, selector: str | None = None, mode: str | None = None) -> str | None:
    """Rebuild the cleaned text of one capture from its raw bytes (no fetching) and record
    the mode, text status and needs-browser tag in its manifest. Returns the text key."""
    m = store.read_json(manifest_k)
    if m.get("status") != "ok":
        return None
    d = derive(store.read_bytes(m["raw_key"]), m.get("content_type"), m["url"], selector, mode,
               reading.for_url(m["url"]))
    if d["text"] is None:
        return None
    key = m.get("text_key") or (m["raw_key"].rsplit(".", 1)[0] + ".clean.txt")
    env = lineage.read(m["raw_key"])  # the raw's own lineage: same research, run and actor
    lineage.write_bytes(key, d["text"].encode(), research_id=env["research_id"], run=env["run"], stage=STAGE,
                        actor=env["actor"], derived_from=[m["raw_key"]])
    new = {**{k: v for k, v in m.items() if k not in ("text_recipe", "text_recipe_note")},
           "text_key": key, "text_status": d["text_status"], **_record_fields(d)}
    if new != m:
        validate("capture", new)
        store.write_json(manifest_k, new)   # keeps its lineage object
    return key


def evidence_quotes(research_id: str) -> dict[str, list[dict]]:
    """Every quote later stages verified against a cleaned text, by raw capture key:
    {raw key: [{"quote", "where", "key"}]}. From the current native records (every
    evidence entry at any depth), the names-only list and the leftovers list."""
    from research.stages import extract
    out: dict[str, list[dict]] = {}

    def walk(o, path, key):
        if isinstance(o, dict):
            for ev in o.get("evidence") or []:
                if isinstance(ev, dict) and ev.get("quote") and ev.get("capture"):
                    out.setdefault(ev["capture"], []).append({"quote": ev["quote"], "where": path or "record",
                                                              "key": key})
            for k, v in o.items():
                if k not in ("evidence", "lineage"):
                    walk(v, f"{path}.{k}" if path else k, key)
        elif isinstance(o, list):
            for i, v in enumerate(o):
                walk(v, f"{path}[{i}]", key)
    for k, rec in extract.current_records(research_id, valid_only=False).items():
        walk(rec, "", k)
    p = _p(research_id)
    for name in ("_names_only", "_leftovers"):
        for row in store.read_jsonl(f"{p}/extract/{name}.jsonl") if store.exists(f"{p}/extract/{name}.jsonl") else []:
            if row.get("quote") and row.get("capture"):
                out.setdefault(row["capture"], []).append({"quote": row["quote"], "where": name.strip("_"),
                                                           "key": f"{p}/extract/{name}.jsonl"})
    return out


def text_check(research_id: str, *, write: bool = False, keep=(), junk_ok=(), mode: str | None = None) -> dict:
    """Regenerate the cleaned text of every page of a research IN MEMORY and report, per
    page, which existing evidence quotes no longer occur in the new text (whitespace and
    punctuation normalised, as extraction checks them). Raw captures are never touched.

    write=True rewrites a page's cleaned text only when it loses no quote; a page that
    would lose quotes keeps its old text and is reported. `keep`: capture ids never
    rewritten. `junk_ok`: capture ids whose lost quotes were checked one by one and shown to
    be junk (the report keeps them listed); those pages are rewritten too.
    `mode`: the cleaning mode (CLEAN_MODES; default DEFAULT_CLEAN_MODE).
    Returns {"pages": [...], "lost_total", "written", "kept_old"}."""
    from research.stages import extract
    quotes = evidence_quotes(research_id)
    pages, written, kept = [], [], []
    for mk in sorted(k for k in store.list_keys(f"{_p(research_id)}/capture") if k.endswith(".capture.json")):
        m = store.read_json(mk)
        if m.get("status") != "ok" or not m.get("raw_key") or (m.get("content_type") or "").startswith("image/"):
            continue
        old_k = m.get("text_key")
        if not old_k or not store.exists(old_k):
            continue
        d = derive(store.read_bytes(m["raw_key"]), m.get("content_type"), m["url"], mode=mode,
                   recipe=reading.for_url(m["url"]))
        new = d["text"]
        if new is None:
            continue
        old = store.read_bytes(old_k).decode("utf-8", "replace")
        new_ws, old_ws = extract.ws(new), extract.ws(old)
        qs = quotes.get(m["raw_key"], [])
        lost = [q for q in qs if extract.ws(q["quote"]) in old_ws and extract.ws(q["quote"]) not in new_ws]
        row = {"capture_id": m["capture_id"], "source": m["source"], "url": m["url"], "text_key": old_k,
               "old_chars": len(old), "new_chars": len(new), "changed": new != old,
               "quotes": len(qs), "lost": lost,
               "already_missing": sum(1 for q in qs if extract.ws(q["quote"]) not in old_ws),
               "old_mode": m.get("text_mode"), "mode": d["text_mode"], "needs_browser": d["needs_browser"],
               "needs_browser_reason": d["needs_browser_reason"]}
        if write and row["changed"]:
            if (lost and m["capture_id"] not in junk_ok) or m["capture_id"] in keep:
                kept.append(m["capture_id"])
                row["action"] = "kept old text"
            else:
                regenerate_text(mk, mode=mode)
                written.append(m["capture_id"])
                row["action"] = "rewritten" + (" (lost quotes accepted as junk)" if lost else "")
        pages.append(row)
    return {"research_id": research_id, "mode": mode or DEFAULT_CLEAN_MODE, "pages": pages,
            "lost_total": sum(len(p["lost"]) for p in pages), "written": written, "kept_old": kept}


# Not content: boxes beside the article (infoboxes, navigation boxes, notices, location maps,
# coordinates) on Wikipedia-style pages, and obvious icons, flags and locator maps by file name.
NON_CONTENT = (".infobox, .sinottico, .navbox, .vertical-navbox, .metadata, .ambox, .mbox-image, .noprint, "
               ".noviewer, .notpageimage, .bksicon, .locmap, .geo, .mw-kartographer, .sisterproject, "
               ".hatnote, .navigation-not-searchable, .mw-indicators, .catlinks, .reflist, .references")
NON_CONTENT_NAMES = re.compile(r"location[_ ]?map|locator|relief[_ ]location|flag[_ ]of|coat[_ ]of[_ ]arms|"
                               r"stemma|wappen|commons-logo|wiki(media|data|quote|voyage|tionary)[-_ ]?logo|"
                               r"disambig|question_book|edit-clear|ambox|padlock|"
                               r"sitepress|wpml|/flags?/|/decorations?/|/social[-_/]|\.svg(\?|$)", re.I)
MIN_CONTENT_PX = 100   # a declared width or height under this is an icon, not a topo
NEARBY_CHARS = 240


def _skip_img(img, src: str) -> bool:
    if not src or src.startswith("data:") or ICON_WORDS.search(src) or NON_CONTENT_NAMES.search(src):
        return True
    dims = [img.get("width"), img.get("height")]
    if any(str(d).isdigit() and int(d) < MIN_CONTENT_PX for d in dims if d):
        return True
    # pictures in infoboxes and navigation, and in page furniture (share bars, cookie
    # banners, ads, teaser cards, menus: the same boxes the cleaned text drops)
    return any(_non_content(a) or _is_junk_box(a, pictures=True) for a in img.parents if a.name)


def _non_content(el) -> bool:
    return bool(set(el.get("class") or []) & _NON_CONTENT_CLASSES) or el.get("role") == "navigation"


_NON_CONTENT_CLASSES = {c.strip().lstrip(".") for c in NON_CONTENT.split(",")}
_TEXT_SKIP = ("script", "style", "noscript", "template")


def _squash(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def picture_context(img) -> dict:
    """alt, caption and nearby text of one <img>: what lets extraction tie a picture to a
    route, pitch or descent. Caption: figcaption, MediaWiki thumb or gallery caption."""
    alt = _squash(img.get("alt")) or None
    caption = None
    fig = img.find_parent(["figure"]) or img.find_parent(class_=["thumb", "thumbinner", "gallerybox", "wp-caption"])
    if fig is not None:
        cap = fig.find("figcaption") or fig.find(class_=["thumbcaption", "gallerytext", "wp-caption-text"])
        caption = _squash(cap.get_text(" ")) if cap is not None else None
        caption = caption or None

    def collect(strings):
        out, n = [], 0
        for t in strings:
            if t.parent is not None and t.parent.name in _TEXT_SKIP:
                continue
            if fig is not None and fig in t.parents:
                continue  # the caption is already its own field
            t = _squash(str(t))
            if not t:
                continue
            out.append(t)
            n += len(t) + 1
            if n >= NEARBY_CHARS:
                break
        return out
    before = " ".join(reversed(collect((fig or img).find_all_previous(string=True, limit=80))))[-NEARBY_CHARS:]
    after = " ".join(collect((fig or img).find_all_next(string=True, limit=80)))[:NEARBY_CHARS]
    nearby = _squash(f"{before} [picture] {after}") if (before or after) else None
    return {"alt": alt, "caption": caption, "nearby": nearby}


def images(raw: bytes, base_url: str, *, selector=None, main_selector=None, cap=MAX_IMAGES) -> list[dict]:
    """Pictures in the page's main content (or matching selector), with their context:
    [{"url", "alt", "caption", "nearby"}]. Icons, flags, location maps and pictures in
    infoboxes, navigation and notice boxes are skipped (Wikipedia-style pages)."""
    soup = BeautifulSoup(raw, "html.parser")
    imgs = soup.select(selector) if selector else main_element(soup, main_selector).find_all("img")
    out, seen = [], set()
    if cap is not None and cap <= 0:
        return out
    for img in imgs:
        if cap is not None and len(out) >= cap:
            break
        src = img_src(img)
        if not selector and _skip_img(img, src or ""):
            continue
        if selector and (not src or src.startswith("data:")):
            continue
        u = urljoin(base_url, src)
        if u in seen:
            continue
        seen.add(u)
        out.append({"url": u, **picture_context(img)})
    return out


def image_urls(raw: bytes, base_url: str, *, selector=None, main_selector=None, cap=MAX_IMAGES) -> list[str]:
    return [i["url"] for i in images(raw, base_url, selector=selector, main_selector=main_selector, cap=cap)]


def backfill_picture_context(research_id: str, page_manifest_key: str | None = None) -> int:
    """Add alt, caption and nearby text to existing picture manifests from their page's raw
    (regenerable, like the cleaned text). Every page of the research when no key is given.
    Manifests keep their lineage. Returns the number of picture manifests updated."""
    pages = [page_manifest_key] if page_manifest_key else [
        k for k in store.list_keys(f"{_p(research_id)}/capture") if k.endswith(".capture.json")]
    n = 0
    for pk in pages:
        pm = store.read_json(pk)
        if pm.get("status") != "ok" or pm.get("content_type") not in ("text/html", "application/xhtml+xml"):
            continue
        raw = store.read_bytes(pm["raw_key"])
        soup = BeautifulSoup(raw, "html.parser")
        ctx = {}
        for img in soup.find_all("img"):
            src = img_src(img)
            if src:
                ctx.setdefault(urljoin(pm["url"], src), picture_context(img))
        folder = pk.rsplit("/", 1)[0]
        for k in store.list_keys(folder):
            if not k.endswith(".capture.json") or k == pk:
                continue
            m = store.read_json(k)
            if m.get("parent") != pm["capture_id"] or m["url"] not in ctx:
                continue
            new = {**m, **ctx[m["url"]]}
            if new != m:
                validate("capture", new)
                store.write_json(k, new)
                n += 1
    return n


# -- capturing one address ---------------------------------------------------------

class Ctx:
    """What every capture in one run shares."""

    def __init__(self, research_id, run, actor, fetcher, fresh_days=FRESH_DAYS):
        self.research_id, self.run, self.actor, self.fetcher = research_id, run, actor, fetcher
        self.fresh_days = fresh_days

    def write_manifest(self, m: dict, derived_from=()) -> dict:
        validate("capture", m)
        k = manifest_key(self.research_id, m["source"], m["capture_id"])
        lineage.write_json(k, m, research_id=self.research_id, run=self.run, stage=STAGE,
                           actor=self.actor, derived_from=derived_from)
        return store.read_json(k)


def make_fetcher(max_requests: int = 50) -> fetchmod.Fetcher:
    return fetchmod.Fetcher(client=CLIENT, permission=PERMISSION or fetchmod.default_permission,
                            max_requests=max_requests)


def capture_url(ctx: Ctx, url: str, *, lead: dict | None = None, recipe: dict | None = None,
                content: bool = True, parent: str | None = None, source: str | None = None,
                context: dict | None = None) -> dict:
    """Capture one address (reusing a fresh shared capture if there is one) and, for a
    content page, the pictures in its main content. Returns {"manifest", "raw", "images"}.
    Raises fetch.FetchCapReached when the run cap is spent."""
    rid = ctx.research_id
    cid, source = ids.capture_id(url), source or source_for(url)
    own_k = manifest_key(rid, source, cid)
    base = {"capture_id": cid, "source": source, "url": url, "lead_id": (lead or {}).get("id"),
            "recipe": None if not recipe or recipe.get("single") else recipe["domain"],
            "rights": (lead or {}).get("rights") or DEFAULT_RIGHTS, "parent": parent}
    if context:  # a picture: alt, caption and nearby text from its page
        base.update({k: context.get(k) for k in ("alt", "caption", "nearby")})
    selector = (recipe or {}).get("main_selector")

    m = None
    if store.exists(own_k):
        mine = store.read_json(own_k)
        if mine.get("status") == "ok" and _age_days(mine["fetched_at"]) < ctx.fresh_days:
            m = mine
    if m is None:
        shared = find_fresh(cid, ctx.fresh_days)
        if shared:  # same page held by another research: reference it, do not fetch again
            sk, sm = shared
            m = ctx.write_manifest({**base, **{k: sm.get(k) for k in (
                "fetched_at", "http_status", "content_type", "bytes", "sha256", "raw_key", "text_key", "text_status")},
                **{k: sm[k] for k in RECORDED if k in sm},
                "status": "ok"}, derived_from=[sk])
    if m is None:
        m = _fetch_and_store(ctx, url, base, own_k, selector)
    elif context and m.get("status") == "ok" and any(m.get(k) != context.get(k) for k in ("alt", "caption", "nearby")):
        m = {**m, **{k: context.get(k) for k in ("alt", "caption", "nearby")}}  # reused picture: add its context
        validate("capture", m)
        store.write_json(own_k, m)

    raw = store.read_bytes(m["raw_key"]) if m.get("status") == "ok" else None
    pics = []
    if content and raw is not None and m.get("content_type") in ("text/html", "application/xhtml+xml"):
        cap = (recipe or {}).get("max_images", MAX_IMAGES)
        for im in images(raw, m["url"], selector=(recipe or {}).get("image_selector"),
                         main_selector=selector, cap=cap):
            pics.append(capture_url(ctx, im["url"], lead=lead, recipe=recipe, content=False,
                                    parent=cid, source=source, context=im)["manifest"])
    return {"manifest": m, "raw": raw, "images": pics}


def _fetch_and_store(ctx: Ctx, url: str, base: dict, own_k: str, selector) -> dict:
    res = ctx.fetcher.fetch(url)
    fetched_at = lineage.now()
    if not res["ok"]:
        m = {**base, "status": "failed", "reason": res["reason"], "fetched_at": fetched_at,
             "http_status": res["http_status"], "content_type": res["content_type"], "raw_key": None}
        if store.exists(own_k) and store.read_json(own_k).get("status") == "ok":
            validate("capture", m)
            return m  # keep the older good capture; report the failure only
        return ctx.write_manifest(m)
    data, ct = res["content"], res["content_type"]
    sha = hashlib.sha256(data).hexdigest()
    folder = f"{_p(ctx.research_id)}/capture/{base['source']}"
    ext = _ext(ct, res["final_url"])
    raw_k, n = f"{folder}/{base['capture_id']}.{ext}", 1
    while store.exists(raw_k) and hashlib.sha256(store.read_bytes(raw_k)).hexdigest() != sha:
        n += 1
        raw_k = f"{folder}/{base['capture_id']}-{n}.{ext}"
    kw = dict(research_id=ctx.research_id, run=ctx.run, stage=STAGE, actor=ctx.actor)
    lineage.write_bytes(raw_k, data, **kw)
    d = derive(data, ct, res["final_url"], selector, recipe=reading.for_url(res["final_url"]))
    text_k = None
    if d["text"] is not None:
        text_k = lineage.write_bytes(raw_k.rsplit(".", 1)[0] + ".clean.txt", d["text"].encode(), derived_from=[raw_k], **kw)
    return ctx.write_manifest({**base, "status": "ok", "reason": None, "fetched_at": fetched_at,
                               "http_status": res["http_status"], "content_type": ct, "bytes": len(data),
                               "sha256": sha, "raw_key": raw_k, "text_key": text_k, "text_status": d["text_status"],
                               **_record_fields(d)})


def upload_input_type(name: str, content_type: str | None = None) -> str:
    """pdf | photo, from the file's type (a sketch must be named by the caller)."""
    ct = content_type or mimetypes.guess_type(name)[0] or ""
    if ct == "application/pdf" or name.lower().endswith(".pdf"):
        return "pdf"
    if ct.startswith("image/"):
        return "photo"
    raise ValueError(f"cannot tell the upload type of {name!r} ({ct or 'unknown type'}): give input_type pdf, photo or sketch")


def capture_upload(research_id: str, actor: dict, name: str, data: bytes, input_type: str | None = None, *,
                   lead: dict | None = None, rights: str | None = None, content_type: str | None = None) -> dict:
    """THE upload path (input.add uses it too): an uploaded PDF, photo or sketch, stored
    verbatim under capture/upload/<capture_id>.<ext> with a manifest entry (rights label,
    lead id). A PDF's text is extracted when pypdf can read it, so extraction sees it.
    The capture id is the first 16 hex of the file's sha256: the same file is one capture."""
    input_type = input_type or upload_input_type(name, content_type)
    recipe = engine.load(f"upload-{input_type}")
    if not recipe or recipe.get("kind") != "upload":
        raise ValueError(f"no upload recipe for input type {input_type!r}")
    run = lineage.start_run(research_id, STAGE, actor, {"upload": name, "input_type": input_type})
    ct = content_type or mimetypes.guess_type(name)[0] or {"pdf": "application/pdf"}.get(input_type) or (
        "image/png" if name.lower().endswith(".png") else "image/jpeg")
    sha = hashlib.sha256(data).hexdigest()
    cid = sha[:16]
    folder = f"{_p(research_id)}/capture/upload"
    kw = dict(research_id=research_id, run=run, stage=STAGE, actor=actor)
    raw_k = lineage.write_bytes(f"{folder}/{cid}.{_ext(ct, name)}", data, **kw)
    if input_type == "pdf":
        text = pdf_text(data)
        status = "extracted" if text else "not_extracted"
    else:
        text, status = None, "none"
    text_k = lineage.write_bytes(f"{folder}/{cid}.clean.txt", text.encode(), derived_from=[raw_k], **kw) if text else None
    m = {"capture_id": cid, "source": "upload", "url": f"upload:{name}", "lead_id": (lead or {}).get("id"),
         "recipe": recipe["domain"], "status": "ok", "reason": None, "fetched_at": lineage.now(),
         "http_status": None, "content_type": ct, "bytes": len(data), "sha256": sha,
         "raw_key": raw_k, "text_key": text_k, "text_status": status,
         "rights": rights or (lead or {}).get("rights") or "own", "parent": None}
    return Ctx(research_id, run, actor, None).write_manifest(m)


# -- leads, roster, queue -------------------------------------------------------------

def _leads(rid: str) -> dict:
    k = f"{_p(rid)}/leads.json"
    return store.read_json(k) if store.exists(k) else {"research_id": rid, "leads": []}


def _save_leads(rid: str, doc: dict, run: str, actor: dict) -> None:
    if "lineage" not in doc:
        doc["lineage"] = lineage.envelope(research_id=rid, run=run, stage=STAGE, actor=actor)
    validate("leads", doc)
    store.write_json(f"{_p(rid)}/leads.json", doc)


def _set_lead_state(rid: str, lead_id: str, state: str, reason: str | None, run: str, actor: dict) -> None:
    doc = _leads(rid)
    for lead in doc["leads"]:
        if lead["id"] == lead_id:
            lead["state"] = state
            lead["state_reason"] = reason
    _save_leads(rid, doc, run, actor)


def browser_pages(rid: str) -> list[dict]:
    """Captured pages of a research tagged needs_browser: [{capture_id, source, url, domain, reason}]."""
    out = []
    for m in manifests(rid):
        if m.get("status") == "ok" and m.get("needs_browser"):
            out.append({"capture_id": m["capture_id"], "source": m["source"], "url": m["url"],
                        "domain": engine.domain_of(m["url"]), "reason": m.get("needs_browser_reason"),
                        "lead_id": m.get("lead_id")})
    return out


def browser_domains(rid: str) -> dict[str, dict]:
    """The needs-browser tag rolled up per domain: {domain: {"pages", "needs_browser",
    "reason"}} over the research's ok HTML captures (domains with no tagged page left out)."""
    pages: dict[str, int] = {}
    for m in manifests(rid):
        if m.get("status") == "ok" and (m.get("content_type") or "") in ("text/html", "application/xhtml+xml"):
            d = engine.domain_of(m["url"])
            pages[d] = pages.get(d, 0) + 1
    out: dict[str, dict] = {}
    for b in browser_pages(rid):
        o = out.setdefault(b["domain"], {"pages": pages.get(b["domain"], 0), "needs_browser": 0, "reason": b["reason"]})
        o["needs_browser"] += 1
    return out


def _tag_leads(rid: str, run: str, actor: dict) -> None:
    """Store the per-domain roll-up on every lead of a tagged domain (optional lead fields
    needs_browser / needs_browser_reason), so the lead shows it. Never untags by hand-set
    values: a domain with no tagged page clears the tag."""
    doms = browser_domains(rid)
    doc, changed = _leads(rid), False
    for lead in doc["leads"]:
        if not lead.get("url"):
            continue
        d = doms.get(engine.domain_of(lead["url"]))
        want = (True, f"{d['needs_browser']} of {d['pages']} captured pages from {engine.domain_of(lead['url'])} "
                      f"need a browser: {d['reason']}") if d else (None, None)
        have = (lead.get("needs_browser"), lead.get("needs_browser_reason"))
        if want != have and (d or "needs_browser" in lead):
            if d:
                lead["needs_browser"], lead["needs_browser_reason"] = want
            else:
                lead.pop("needs_browser", None)
                lead.pop("needs_browser_reason", None)
            changed = True
    if changed:
        _save_leads(rid, doc, run, actor)


def _queue_key(rid: str) -> str:
    return f"{_p(rid)}/capture-queue.json"


def _load_queue(rid: str) -> dict:
    k = _queue_key(rid)
    return store.read_json(k) if store.exists(k) else {"research_id": rid, "jobs": [], "stopped": None}


def _save_queue(rid: str, q: dict, run: str, actor: dict) -> None:
    q = {k: v for k, v in q.items() if k != "lineage"}
    lineage.write_json(_queue_key(rid), q, research_id=rid, run=run, stage=STAGE, actor=actor)


def _brief_languages(rid: str) -> list[str]:
    k = f"{_p(rid)}/brief.json"
    return store.read_json(k).get("languages", ["en"]) if store.exists(k) else ["en"]


def _wanted_jobs(rid: str, *, searches: bool) -> list[dict]:
    """Fetch jobs for approved leads; search jobs per crag (and per flagged route) per language."""
    jobs = []
    for lead in _leads(rid)["leads"]:
        if lead.get("state") == "approved" and lead.get("url"):
            jobs.append({"id": f"fetch:{lead['id']}", "kind": "fetch", "lead_id": lead["id"], "state": "pending"})
    if searches and store.exists(f"{_p(rid)}/roster.json"):
        langs = _brief_languages(rid)
        cfg = query_variants.load_config()
        for crag in store.read_json(f"{_p(rid)}/roster.json")["crags"]:
            for lang in langs:
                jobs.append({"id": f"search:crag:{crag['id']}:{lang}", "kind": "search", "scope": "crag",
                             "crag": crag["id"], "route": None, "lang": lang, "state": "pending",
                             "query": f'"{crag["name"]}" {CLIMBING.get(lang, "climbing")}'})
            for route in crag.get("routes", []):
                if route.get("search"):
                    for v in query_variants.variants(route, crag, langs, cfg=cfg):
                        jobs.append({"id": f"search:route:{route['id']}:{v['template']}", "kind": "search",
                                     "scope": "route", "crag": crag["id"], "route": route["id"], "lang": v["lang"],
                                     "template": v["template"], "state": "pending", "query": v["query"]})
    return jobs


def route_query(route: str, crag: str, lang: str) -> str:
    """Route name (exact) plus crag name, with the local words for climbing route / topo / report.
    The per-route queue now uses research.query_variants (template "route+allwords" is this shape)."""
    return f'"{route}" {crag} {ROUTE_WORDS.get(lang, ROUTE_WORDS["en"])}'


def search_backend(rid: str, backend: str | None = None) -> str:
    """The backend for the search queue: the one asked for, else the brief's
    `search_backend` if it names one, else "agent" (no search-quota cost)."""
    if backend is None:
        k = f"{_p(rid)}/brief.json"
        backend = (store.read_json(k).get("search_backend") if store.exists(k) else None) or DEFAULT_SEARCH_BACKEND
    if backend not in SEARCH_BACKENDS:
        raise ValueError(f"unknown search backend {backend!r} (have: {', '.join(SEARCH_BACKENDS)})")
    return backend


def _merge(q: dict, jobs: list[dict]) -> int:
    have = {j["id"] for j in q["jobs"]}
    new = [j for j in jobs if j["id"] not in have]
    q["jobs"].extend(new)
    return len(new)


def _search_api():
    if SEARCH_API is not None:
        return SEARCH_API
    try:
        from research import search
        return search
    except Exception:
        return None


def _quota(api) -> dict | None:
    if api is None:
        return None
    try:
        return api.quota()
    except Exception:
        return None


# -- actions -----------------------------------------------------------------------

RID = {"research_id": {"type": "string"}}


BACKEND_PARAMS = {"backend": {"enum": list(SEARCH_BACKENDS),
                              "description": "search backend for the queue: agent (claude -p with web search, on the subscription, no search quota) or serpapi (paid quota); default from the brief, else agent"},
                  "max_agent_searches": {"type": "integer", "minimum": 0, "maximum": 500,
                                         "description": f"agent searches per run (default {MAX_AGENT_SEARCHES}); each is one model call"}}


@action("capture.plan", stage="capture", summary="What a capture run would do and what its searches would cost on each backend (paid quota for serpapi, model calls for agent)",
        params={"type": "object", "additionalProperties": False, "required": ["research_id"],
                "properties": {**RID, **BACKEND_PARAMS}})
def plan(actor, research_id, backend=None, max_agent_searches=MAX_AGENT_SEARCHES):
    q = _load_queue(research_id)
    done = {j["id"] for j in q["jobs"] if j["state"] != "pending"}
    jobs = [j for j in _wanted_jobs(research_id, searches=True) if j["id"] not in done]
    fetches = [j for j in jobs if j["kind"] == "fetch"]
    crag_s = [j for j in jobs if j.get("scope") == "crag"]
    route_s = [j for j in jobs if j.get("scope") == "route"]
    n = len(crag_s) + len(route_s)
    chosen = search_backend(research_id, backend)
    # SerpAPI is optional: its quota is read only when it is the chosen backend
    quota = _quota(_search_api()) if chosen == "serpapi" else None
    out = {"research_id": research_id, "fetch_jobs": len(fetches), "crag_searches": len(crag_s),
           "route_searches": len(route_s), "searches": n, "languages": _brief_languages(research_id),
           "quota": quota, "templates": sorted({j["template"] for j in route_s if j.get("template")})}
    runs = math.ceil(n / max_agent_searches) if max_agent_searches else None
    agent_msg = (f"about {n} searches with the agent backend: {n} agent calls and no search quota, at most "
                 f"{max_agent_searches} per run" + (f", so {runs} runs" if runs is not None else ""))
    if quota:
        left, per_day = quota["left"], quota["daily_limit"]
        usable = max(left - quota.get("reserve", 0), 0)
        days = math.ceil(n / per_day) if per_day else None
        out["days"] = days
        serp_msg = (f"about {n} searches of {left} remaining, {per_day} per day, so {days} days"
                    + ("" if n <= usable else f"; only {usable} can run before the reserve of {quota.get('reserve', 0)}"))
    else:
        out["days"] = None
        serp_msg = (f"about {n} searches; the search quota is not available" if chosen == "serpapi"
                    else "the paid search service is not used (its quota is read only when it is chosen)")
    out["backend"] = chosen
    out["costs"] = {
        "agent": {"agent_calls": n, "search_quota": 0, "per_run_cap": max_agent_searches, "runs": runs,
                  "note": "one claude -p call with web search per query, on the owner's subscription"},
        "serpapi": {"searches": n, "quota": quota, "days": out["days"]}}
    first, second = (serp_msg, agent_msg) if chosen == "serpapi" else (agent_msg, serp_msg)
    out["message"] = (f"{first}. {second[0].upper() + second[1:]}. Chosen backend: {chosen}. "
                      f"{len(fetches)} approved leads to fetch.")
    return out


@action("capture.run", stage="capture", summary="Work through the capture queue: fetch approved leads, run confirmed searches",
        params={"type": "object", "additionalProperties": False, "required": ["research_id"],
                "properties": {**RID,
                               "search": {"type": "boolean", "description": "run the search jobs (confirm capture.plan first)"},
                               "max_fetches": {"type": "integer", "minimum": 0, "maximum": 2000},
                               "max_searches": {"type": "integer", "minimum": 0},
                               "auto_fetch_allowed": {"type": "boolean"}, **BACKEND_PARAMS}})
def run(actor, research_id, search=False, max_fetches=50, max_searches=None, auto_fetch_allowed=False,
        backend=None, max_agent_searches=MAX_AGENT_SEARCHES):
    rid = research_id
    backend = search_backend(rid, backend) if search else None
    run_id = lineage.start_run(rid, STAGE, actor, {"search": search, "max_fetches": max_fetches,
                                                   "auto_fetch_allowed": auto_fetch_allowed, "backend": backend,
                                                   "max_agent_searches": max_agent_searches})
    ctx = Ctx(rid, run_id, actor, make_fetcher(max_fetches))
    q = _load_queue(rid)
    added = _merge(q, _wanted_jobs(rid, searches=search))
    api = _search_api() if search else None
    stats = {"fetched_leads": 0, "failed_leads": 0, "searches": 0, "new_leads": 0, "pages": 0}
    stop = None
    i = 0
    while i < len(q["jobs"]) and stop is None:
        job = q["jobs"][i]
        i += 1
        if job["state"] != "pending":
            continue
        if job["kind"] == "fetch":
            stop = _do_fetch(ctx, job, stats)
        elif search:
            if max_searches is not None and stats["searches"] >= max_searches:
                stop = f"max_searches {max_searches} reached"
                break
            if backend == "agent" and stats["searches"] >= max_agent_searches:
                stop = f"max_agent_searches {max_agent_searches} reached"
                break
            stop = _do_search(ctx, api, job, q, stats, auto_fetch_allowed, backend)
        _save_queue(rid, q, run_id, actor)
    _tag_leads(rid, run_id, actor)   # the needs-browser roll-up per domain, onto the leads
    recipes_queued = queue_recipes(rid, run_id, actor)   # every new non-database site, once (recipe.run)
    pending = [j for j in q["jobs"] if j["state"] == "pending" and (search or j["kind"] == "fetch")]
    q["stopped"] = {"at": lineage.now(), "run": run_id,
                    "reason": stop or ("queue empty" if not pending else "nothing runnable")}
    _save_queue(rid, q, run_id, actor)
    return {"research_id": rid, "run": run_id, "jobs_added": added, "stopped": q["stopped"]["reason"],
            "requests": ctx.fetcher.requests, "pending": sum(1 for j in q["jobs"] if j["state"] == "pending"),
            "backend": backend, "recipes_queued": recipes_queued, **stats}


def _do_fetch(ctx: Ctx, job: dict, stats: dict) -> str | None:
    rid, actor = ctx.research_id, ctx.actor
    lead = next((x for x in _leads(rid)["leads"] if x["id"] == job["lead_id"]), None)
    ok_states = ("approved", "found") if job.get("auto") else ("approved",)
    if lead is None or lead.get("state") not in ok_states:
        job.update(state="skipped", note="lead missing or no longer approved")
        return None
    if lead["kind"] == "database":
        job.update(state="skipped", note="database leads are captured by the hand-written scrapers")
        return None
    if lead["permission"]["status"] != "allowed":
        job.update(state="skipped", note=f"lead permission is {lead['permission']['status']}")
        return None
    recipe = engine.approved(engine.domain_of(lead["url"]))
    rec = recipe or engine.single_page(lead["url"])

    def cap(url, is_content):
        return capture_url(ctx, url, lead=lead, recipe=rec, content=is_content)
    res = engine.run(rec, cap, start_urls=[lead["url"]])
    stats["pages"] += sum(1 for m in res["pages"] if m["status"] == "ok")
    if not res["complete"]:
        return res["stopped"]  # job stays pending; the next run resumes it (fresh captures are reused)
    ok = [m for m in res["pages"] if m["status"] == "ok"]
    if recipe:
        broken = engine.record_run(recipe["domain"], lead["url"], len(ok), research_id=rid, run_id=ctx.run)
        if broken:
            job["note"] = f"recipe marked broken: {broken}"
    if ok:
        _set_lead_state(rid, lead["id"], "captured", None, ctx.run, actor)
        job.update(state="done", captures=[m["capture_id"] for m in res["pages"]])
        stats["fetched_leads"] += 1
    else:
        reason = "; ".join(m.get("reason") or "" for m in res["failed"])[:500] or "nothing captured"
        _set_lead_state(rid, lead["id"], "failed", reason, ctx.run, actor)
        job.update(state="failed", note=reason)
        stats["failed_leads"] += 1
    return None


def _do_search(ctx: Ctx, api, job: dict, q: dict, stats: dict, auto_fetch_allowed: bool,
               backend: str = DEFAULT_SEARCH_BACKEND) -> str | None:
    if api is None:
        return "search module not available"
    if backend == "serpapi":  # the agent backend spends model calls, not search quota
        quota = _quota(api)
        if quota and (quota["left"] <= quota.get("reserve", 0) or quota["spent_today"] >= quota["daily_limit"]):
            return "daily search limit reached" if quota["spent_today"] >= quota["daily_limit"] else "search reserve reached"
    budget_error = getattr(api, "SearchBudgetError", None) or type("NoSuchError", (Exception,), {})
    try:
        kw = {"template": job["template"]} if job.get("template") else {}
        results = api.search(job["query"], lang=job["lang"], num=10, backend=backend, research_id=ctx.research_id,
                             run=ctx.run, actor=ctx.actor, **kw)
    except budget_error as e:
        return f"search refused: {e}"
    except Exception as e:
        job.update(state="failed", note=f"{type(e).__name__}: {e}")
        return None
    stats["searches"] += 1
    capture_of = getattr(api, "capture_of", None)
    try:
        raw_key = capture_of(ctx.research_id, backend, job["query"], job["lang"], 10) if capture_of else None
    except Exception:
        raw_key = None
    via = {"backend": backend, "query": job["query"], "lang": job["lang"], "capture": raw_key,
           "template": job.get("template") or (f"crag/{job['lang']}" if job.get("scope") == "crag" else None)}
    doc = _leads(ctx.research_id)
    known = {ids.normalise_url(x["url"]) for x in doc["leads"] if x.get("url")}
    new_ids = []
    for r in results:
        url = r.get("url")
        if not url or ids.normalise_url(url) in known:
            continue
        known.add(ids.normalise_url(url))
        perm = ctx.fetcher.permission(url)
        lead = {"id": f"search-{ids.capture_id(url)}", "kind": "search_result", "title": (r.get("title") or url)[:300],
                "url": url, "language": job["lang"],
                "permission": {"status": perm["status"], "basis": perm.get("reason") or "site permission check",
                               "contact": perm.get("contact")},
                "rights": perm.get("rights") or DEFAULT_RIGHTS, "state": "found", "state_reason": None, "found_by": ctx.actor,
                "found_in_run": ctx.run, "found_via": via, "route": job.get("route"),
                "notes": f"{job['id']} (crag {job['crag']}, {backend}): {job['query']}"}
        doc["leads"].append(lead)
        new_ids.append(lead["id"])
        single = urlsplit(url).path not in ("", "/")
        if auto_fetch_allowed and perm["status"] == "allowed" and (engine.approved(engine.domain_of(url)) or single):
            q["jobs"].append({"id": f"fetch:{lead['id']}", "kind": "fetch", "lead_id": lead["id"],
                              "state": "pending", "auto": True})
    _save_leads(ctx.research_id, doc, ctx.run, ctx.actor)
    stats["new_leads"] += len(new_ids)
    job.update(state="done", results=len(results), leads=new_ids, backend=backend)
    return None


@action("capture.status", stage="capture", summary="Capture queue progress, captures per source, search quota",
        params={"type": "object", "additionalProperties": False, "required": ["research_id"], "properties": RID})
def status(actor, research_id):
    q = _load_queue(research_id)
    jobs: dict[str, dict[str, int]] = {}
    for j in q["jobs"]:
        jobs.setdefault(j["kind"], {}).setdefault(j["state"], 0)
        jobs[j["kind"]][j["state"]] += 1
    per: dict[str, dict[str, int]] = {}
    for m in manifests(research_id):
        per.setdefault(m["source"], {}).setdefault(m["status"], 0)
        per[m["source"]][m["status"]] += 1
    nb = browser_pages(research_id)
    for b in nb:
        per[b["source"]]["needs_browser"] = per[b["source"]].get("needs_browser", 0) + 1
    uses_serpapi = search_backend(research_id) == "serpapi"   # SerpAPI quota read only when it is in use
    return {"research_id": research_id, "jobs": jobs, "stopped": q.get("stopped"), "captures": per,
            "needs_browser": nb, "browser_domains": browser_domains(research_id),
            "quota": _quota(_search_api()) if uses_serpapi else None}


@action("capture.reclean", stage="capture",
        summary="Re-clean a research's captured pages from their saved raw HTML in one cleaning mode (no fetching); "
                "lists quotes the new text would lose; write=true rewrites only pages that lose none",
        params={"type": "object", "additionalProperties": False, "required": ["research_id"],
                "properties": {**RID, "mode": {"enum": list(CLEAN_MODES)},
                               "write": {"type": "boolean", "description": "rewrite the cleaned text (default false: report only)"}}})
def reclean(actor, research_id, mode=None, write=False):
    r = text_check(research_id, write=write, mode=mode)
    if write:
        _tag_leads(research_id, lineage.start_run(research_id, STAGE, actor, {"reclean": r["mode"]}), actor)
    return {"research_id": research_id, "mode": r["mode"], "lost_total": r["lost_total"], "written": r["written"],
            "kept_old": r["kept_old"],
            "pages": [{k: p[k] for k in ("capture_id", "source", "url", "old_chars", "new_chars", "changed",
                                          "old_mode", "mode", "needs_browser", "needs_browser_reason")}
                      | {"lost": len(p["lost"]), "action": p.get("action")} for p in r["pages"]]}


# -- recipes -----------------------------------------------------------------------
#
# Every non-database site is analysed ONCE per research, when it first appears: capture.run
# queues the site (recipes/queue.json, idempotent per domain) after its first page is
# captured; recipe.run then gives the recipe agent outlines of up to RECIPE_SAMPLES pages
# already captured (no fetching). A site whose sample pages are drawn by script gets a recipe
# written by code that says "needs a browser" (no agent). Sites the database scrapers cover
# (site_permissions.json default_databases, and any lead of kind database) are never queued.
# Whatever a recipe says, its reading is used only after the safety rule (reading.check) on
# those samples and a human's approval (recipe.approve).

RECIPE_SAMPLES = 5
HTML_TYPES = ("text/html", "application/xhtml+xml")
BLOCK_TAGS = ["main", "article", "section", "div", "nav", "aside", "header", "footer", "ul", "table", "form"]
USAGE_LIMIT = re.compile(r"usage limit|hit your limit|limit reached|rate limit|5-hour limit|weekly limit", re.I)


def transient(err: Exception) -> bool:
    """A usage limit, or `claude` exiting with no detail (agents.claude_call keeps only
    stderr, and the limit message is on stdout): not the agent's answer, try again later."""
    msg = str(err)
    return bool(USAGE_LIMIT.search(msg) or re.fullmatch(r"claude exited \d+:\s*", msg))


def _selector_of(el) -> str:
    return el.name + (f"#{el['id']}" if el.get("id") else "") + "".join(f".{c}" for c in (el.get("class") or [])[:2])


def outline(raw: bytes, url: str, domain: str) -> dict:
    """Title, headings, same-site links, candidate containers and their sizes: never the
    page text (only whether the whole visible text is a loading or enable-JavaScript message)."""
    soup = BeautifulSoup(raw, "html.parser")
    heads = [f"{h.name}: {h.get_text(' ', strip=True)[:120]}" for h in soup.find_all(["h1", "h2", "h3"])][:40]
    links = []
    for a in soup.find_all("a", href=True):
        u = urljoin(url, a["href"]).split("#")[0]
        if engine.same_site(u, domain) and all(x["url"] != u for x in links):
            links.append({"text": a.get_text(" ", strip=True)[:80], "url": u})
    boxes = []
    for el in soup.find_all(["main", "article", "section", "div"]):
        if el.get("id") or el.name in ("main", "article"):
            boxes.append(_selector_of(el))
    scripts = [s.get_text() or "" for s in soup.find_all("script")]
    records = 0
    for code in scripts:
        acc: list = []
        for doc in _data_tables(code):
            _record_lists(doc, acc)
        records = max([records] + [len(rows) for rows, _ in acc])
    body = soup.body or soup
    for t in body.find_all(["script", "style", "noscript", "template"]):
        t.decompose()
    visible = re.sub(r"\s+", " ", body.get_text(" ", strip=True))
    blocks = []
    for el in body.find_all(BLOCK_TAGS):
        if not (el.get("id") or el.get("class") or el.name in ("main", "article", "nav", "aside", "header", "footer", "table")):
            continue
        chars = len(el.get_text(" ", strip=True))
        if chars < 40:
            continue
        blocks.append({"selector": _selector_of(el), "chars": chars, "links": len(el.find_all("a")),
                       "headings": len(el.find_all(["h1", "h2", "h3", "h4"]))})
    out = {"url": url, "title": soup.title.get_text(" ", strip=True)[:200] if soup.title else "",
           "headings": heads, "links": links[:150], "containers": list(dict.fromkeys(boxes))[:30],
           "images": len(soup.find_all("img")), "visible_chars": len(visible),
           "script_share": round(sum(len(s) for s in scripts) / max(len(raw), 1), 2),
           "data_records": records, "blocks": blocks[:40]}
    if len(visible) <= NB_LOADING_TEXT and (LOADING.match(visible) or JS_NOTICE.search(visible)):
        out["loading_message"] = True
    return out


def _pick_samples(links: list[dict], landing: str, n: int = 3) -> list[str]:
    cands = [x["url"] for x in links if ids.normalise_url(x["url"]) != ids.normalise_url(landing)
             and urlsplit(x["url"]).path.strip("/")]
    cands.sort(key=lambda u: -urlsplit(u).path.count("/"))
    step = max(len(cands) // n, 1)
    return cands[::step][:n]


def scraper_domains(rid: str | None = None) -> set[str]:
    """Sites the hand-written database scrapers cover: never given a recipe."""
    from research import search
    import json
    doms = {engine.domain_of(d["url"]) for d in json.loads(search.PERMISSIONS_FILE.read_text())["default_databases"]
            if d.get("url")}
    if rid:
        doms |= {engine.domain_of(x["url"]) for x in _leads(rid)["leads"] if x.get("kind") == "database" and x.get("url")}
    return doms


def _recipe_queue_key(rid: str) -> str:
    return f"{_p(rid)}/recipes/queue.json"


def recipe_queue(rid: str) -> dict:
    """{"research_id", "domains": {domain: {"state": pending|done|failed, "queued_at",
    "queued_run", "first_url", "note", "result"}}}."""
    k = _recipe_queue_key(rid)
    return store.read_json(k) if store.exists(k) else {"research_id": rid, "domains": {}}


def _save_recipe_queue(rid: str, q: dict, run: str, actor: dict) -> None:
    q = {k: v for k, v in q.items() if k != "lineage"}
    lineage.write_json(_recipe_queue_key(rid), q, research_id=rid, run=run, stage=STAGE, actor=actor)


def _site_page(m: dict) -> bool:
    return (m.get("status") == "ok" and m.get("source") != "upload" and not m.get("parent")
            and (m.get("content_type") or "").split(";")[0].strip() in HTML_TYPES and bool(m.get("raw_key")))


def queue_recipes(rid: str, run: str, actor: dict) -> list[str]:
    """Queue every non-database site with a captured page in this research for one recipe
    run. Idempotent: a domain already in the queue (in any state) is never queued again."""
    q = recipe_queue(rid)
    skip = scraper_domains(rid)
    kinds = {x["id"]: x.get("kind") for x in _leads(rid)["leads"]}
    added = []
    for m in sorted(manifests(rid), key=lambda m: (m.get("fetched_at") or "", m["url"])):
        if not _site_page(m) or kinds.get(m.get("lead_id")) == "database":
            continue
        d = engine.domain_of(m["url"])
        if not d or d in skip or d in q["domains"]:
            continue
        q["domains"][d] = {"state": "pending", "queued_at": lineage.now(), "queued_run": run,
                           "first_url": m["url"], "note": None, "result": None}
        added.append(d)
    if added:
        _save_recipe_queue(rid, q, run, actor)
    return added


def site_pages(rid: str, domain: str) -> list[dict]:
    """This research's captured HTML pages of one site, once each, in a stable order."""
    seen, out = set(), []
    for m in sorted(manifests(rid), key=lambda m: m["url"]):
        if _site_page(m) and engine.domain_of(m["url"]) == domain and m["capture_id"] not in seen:
            seen.add(m["capture_id"])
            out.append(m)
    return out


def _spread(items: list, n: int) -> list:
    if len(items) <= n:
        return list(items)
    step = len(items) / n
    return [items[int(i * step)] for i in range(n)]


def page_quotes(rid: str) -> dict[str, list[str]]:
    """{raw key: [evidence quotes and values as written]} from this research's current
    extraction: what reading the plain text gave, which a recipe must keep."""
    from research.stages import extract
    out = {k: [q["quote"] for q in v] for k, v in evidence_quotes(rid).items()}

    def walk(o, cap):
        if isinstance(o, dict):
            if isinstance(o.get("as_written"), str) and o["as_written"].strip():
                out.setdefault(cap, []).append(o["as_written"])
            for k, v in o.items():
                if k != "lineage":
                    walk(v, cap)
        elif isinstance(o, list):
            for v in o:
                walk(v, cap)
    for rec in extract.current_records(rid, valid_only=False).values():
        caps = {ev.get("capture") for ev in _evidence_list(rec)} - {None}
        for cap in caps:
            walk(rec, cap)
    return out


def _evidence_list(o) -> list[dict]:
    acc = []
    if isinstance(o, dict):
        acc += [e for e in o.get("evidence") or [] if isinstance(e, dict)]
        for k, v in o.items():
            if k not in ("evidence", "lineage"):
                acc += _evidence_list(v)
    elif isinstance(o, list):
        for v in o:
            acc += _evidence_list(v)
    return acc


def check_pages(rid: str, samples: list[dict], quotes: dict | None = None) -> list[dict]:
    """Sample manifests -> the pages reading.check takes (pages that need a browser left out)."""
    quotes = page_quotes(rid) if quotes is None else quotes
    return [{"url": m["url"], "capture_id": m["capture_id"], "raw": store.read_bytes(m["raw_key"]),
             "quotes": quotes.get(m["raw_key"]) or None}
            for m in samples if not m.get("needs_browser")]


def _recipe_from(out: dict, domain: str, actor: dict, fallback_url: str) -> dict:
    r = {"domain": domain, "kind": "site", "input_type": None, "status": "draft",
         "start_urls": out["start_urls"] or [fallback_url], "follow": out["follow"], "content": out["content"],
         "max_depth": out["max_depth"], "max_pages": out["max_pages"],
         "max_images": out.get("max_images", MAX_IMAGES), "main_selector": out.get("main_selector"),
         "image_selector": out.get("image_selector"), "notes": out.get("notes", ""),
         "drop": [d for d in out.get("drop") or [] if d.get("selector")],
         "headings": [x for x in out.get("headings") or [] if x.get("selector") and x.get("heading")],
         "agent_needs_browser": out.get("needs_browser"), "written_by": "agent",
         "proposed_by": actor, "proposed_at": lineage.now(), "approved_by": None, "approved_at": None,
         "broken_reason": None}
    if out.get("needs_browser"):
        r["notes"] = (r["notes"] + f" The recipe agent says the site needs a browser: "
                      f"{out.get('needs_browser_reason') or 'no reason given'}.").strip()
    return r


def _browser_recipe(domain: str, samples: list[dict], actor: dict) -> dict:
    flagged = [m for m in samples if m.get("needs_browser")]
    why = (f"{len(flagged)} of {len(samples)} sample pages are drawn by script "
           f"({flagged[0].get('needs_browser_reason') or 'tagged at capture'})")[:500]
    return {"domain": domain, "kind": "site", "input_type": None, "status": "draft",
            "start_urls": [samples[0]["url"]], "follow": [], "content": [], "max_depth": 0, "max_pages": 1, "max_images": 0,
            "main_selector": None, "image_selector": None, "drop": [], "headings": [],
            "needs_browser": True, "needs_browser_reason": why, "written_by": "code",
            "notes": "Written by code, not the recipe agent: the site's pages need a real browser, so there is "
                     "nothing to read yet. Its pages are kept and listed under 'Pages that need a browser'.",
            "proposed_by": actor, "proposed_at": lineage.now(), "approved_by": None, "approved_at": None,
            "broken_reason": None}


def _write_preview(rid: str, run: str, actor: dict, recipe: dict, samples: list[dict], g) -> str:
    """recipes/<domain>.preview.json: each sample as the app would read it (the recipe's text
    when its reading applies, else the plain text) with its pictures."""
    every = manifests(rid)
    shown = []
    for m in samples:
        text = store.read_bytes(m["text_key"]).decode("utf-8", "replace") if m.get("text_key") and store.exists(m["text_key"]) else None
        if not m.get("needs_browser") and reading.has_reading(recipe) and (recipe.get("check") or {}).get("applied"):
            text = reading.recipe_text(store.read_bytes(m["raw_key"]), m["url"], recipe)
        shown.append({"url": m["url"], "capture_id": m["capture_id"], "status": m["status"], "reason": m.get("reason"),
                      "text": text,
                      "images": [{"url": p["url"], "capture_id": p["capture_id"], "status": p["status"]}
                                 for p in every if p.get("parent") == m["capture_id"]]})
    pkey = f"{_p(rid)}/recipes/{recipe['domain']}.preview.json"
    lineage.write_json(pkey, {"domain": recipe["domain"], "recipe": recipe, "pages": shown}, research_id=rid,
                       run=run, stage=STAGE, actor=actor, gate=g,
                       derived_from=[manifest_key(rid, m["source"], m["capture_id"]) for m in samples])
    return pkey


def analyse_site(rid: str, domain: str, run: str, actor: dict, *, ungated: bool = False, quotes=None) -> dict:
    """One queued site: {"result", "note", "recipe"?, "gate"?}. Raises gate.GateClosed when the
    agent is needed and its gate is closed, AgentError when the agent fails."""
    pages = site_pages(rid, domain)
    if not pages:
        return {"result": None, "note": "no captured page of this site yet", "pending": True}
    roots = [m for m in pages if urlsplit(m["url"]).path.strip("/") == ""]
    samples = (roots[:1] + _spread([m for m in pages if m not in roots[:1]], RECIPE_SAMPLES - len(roots[:1])))
    quotes = page_quotes(rid) if quotes is None else quotes
    existing = engine.load(domain)
    g = None
    if reading.site_needs_browser([m.get("needs_browser") for m in samples]):
        if existing and existing.get("kind") == "site" and existing.get("status") == "approved":
            rec = {**existing, "needs_browser": True, "needs_browser_reason": _browser_recipe(domain, samples, actor)["needs_browser_reason"]}
        else:
            rec = _browser_recipe(domain, samples, actor)
        rec["check"] = reading.check(rec, [], research_id=rid)
        note = "needs a browser: recipe written by code, the recipe agent was not asked"
    elif existing and existing.get("kind") == "site" and existing.get("status") == "approved":
        rec = dict(existing)
        rec["check"] = reading.check(rec, check_pages(rid, samples, quotes), research_id=rid)
        note = "an approved recipe already exists: checked on this research's pages, the agent was not asked"
    else:
        g = gate.check("recipe", ungated)
        usable = [m for m in samples if not m.get("needs_browser")] or samples
        outs = [outline(store.read_bytes(m["raw_key"]), m["url"], domain) for m in usable]
        inp = {"domain": domain, "landing": outs[0], "samples": outs[1:] or outs[:1]}
        out = agents.run_agent("recipe", inp, call=AGENT_CALL)
        rec = _recipe_from(out, domain, actor, usable[0]["url"])
        rec["check"] = reading.check(rec, check_pages(rid, samples, quotes), research_id=rid)
        note = None
    engine.save(rec)
    pkey = _write_preview(rid, run, actor, rec, samples, g)
    return {"result": rec["check"]["state"], "note": note, "recipe": rec, "preview_key": pkey, "gate": g,
            "samples": [m["capture_id"] for m in samples]}


@action("recipe.run", stage="capture",
        summary="Run the recipe agent once for each site queued in this research (every non-database site, once, on "
                "pages already captured; no fetching). A site whose pages need a browser gets a recipe saying so, "
                "without the agent. Every recipe is checked by the safety rule; approval stays with a human",
        params={"type": "object", "additionalProperties": False, "required": ["research_id"],
                "properties": {**RID, "domains": {"type": "array", "items": {"type": "string"}},
                               "max_sites": {"type": "integer", "minimum": 1, "maximum": 200},
                               "ungated": {"type": "boolean", "description": "run although the recipe agent has not passed its test-split eval; previews are stamped gate=ungated"}}})
def run_recipes(actor, research_id, domains=None, max_sites=20, ungated=False):
    rid = research_id
    run_id = lineage.start_run(rid, STAGE, actor, {"recipe.run": domains or "queued", "ungated": ungated})
    queue_recipes(rid, run_id, actor)   # sites captured before the queue existed
    q = recipe_queue(rid)
    todo = [d for d, e in q["domains"].items() if e["state"] == "pending" and (not domains or d in domains)][:max_sites]
    quotes = page_quotes(rid)
    done, stopped = [], None
    for d in todo:
        e = q["domains"][d]
        try:
            got = analyse_site(rid, d, run_id, actor, ungated=ungated, quotes=quotes)
        except gate.GateClosed as err:
            stopped = str(err)
            break
        except agents.AgentError as err:
            if transient(err):   # the site stays queued; the next recipe.run picks it up
                stopped = f"recipe agent unavailable (usage limit or claude error with no detail): {str(err)[:200]}"
                break
            e.update(state="failed", note=f"recipe agent failed: {str(err)[:300]}", run=run_id)
            done.append({"domain": d, "result": "failed", "note": e["note"]})
            continue
        if got.get("pending"):
            e["note"] = got["note"]
            continue
        e.update(state="done", result=got["result"], note=got["note"], run=run_id, samples=got["samples"],
                 reason=got["recipe"]["check"].get("reason"))
        done.append({"domain": d, "result": got["result"], "reason": e["reason"], "note": got["note"],
                     "preview_key": got["preview_key"], "gate": got["gate"]})
    _save_recipe_queue(rid, q, run_id, actor)
    return {"research_id": rid, "run": run_id, "sites": done, "stopped": stopped,
            "pending": sorted(d for d, e in q["domains"].items() if e["state"] == "pending"),
            "next": "a human reads each preview on the Recipes screen, then calls recipe.approve or recipe.reject"}


@action("recipe.check", stage="capture",
        summary="Run the safety rule again for one site's recipe on this research's captured pages (no agent, no "
                "fetching): its reading is applied only if it keeps every quote and value extraction took from "
                "the plain page (or, before extraction, every heading, list, table row and number with unit)",
        params={"type": "object", "additionalProperties": False, "required": ["research_id", "domain"],
                "properties": {**RID, "domain": {"type": "string", "minLength": 1}}})
def check_recipe(actor, research_id, domain):
    r = engine.load(domain)
    if not r or r.get("kind") != "site":
        raise LookupError(f"no site recipe for {domain!r}")
    pages = site_pages(research_id, domain)
    roots = [m for m in pages if urlsplit(m["url"]).path.strip("/") == ""]
    samples = roots[:1] + _spread([m for m in pages if m not in roots[:1]], RECIPE_SAMPLES - len(roots[:1]))
    r["check"] = reading.check(r, check_pages(research_id, samples), research_id=research_id)
    engine.save(r)
    run_id = lineage.start_run(research_id, STAGE, actor, {"recipe.check": domain})
    _write_preview(research_id, run_id, actor, r, samples, None)
    return {"research_id": research_id, "domain": domain, "check": reading.summary(r)}


@action("recipe.propose", stage="capture",
        summary="Recipe agent proposes a recipe for a site; three sample pages are fetched as a preview for a human",
        params={"type": "object", "additionalProperties": False, "required": ["research_id", "url"],
                "properties": {**RID, "url": {"type": "string", "minLength": 8},
                               "samples": {"type": "array", "items": {"type": "string"}, "maxItems": 3},
                               "max_fetches": {"type": "integer", "minimum": 1, "maximum": 100},
                               "ungated": {"type": "boolean", "description": "run although the recipe agent has not passed its test-split eval; the preview is stamped gate=ungated"}}})
def propose(actor, research_id, url, samples=None, max_fetches=40, ungated=False):
    g = gate.check("recipe", ungated)
    domain = engine.domain_of(url)
    run_id = lineage.start_run(research_id, STAGE, actor, {"recipe.propose": url, "gate": g})
    ctx = Ctx(research_id, run_id, actor, make_fetcher(max_fetches))
    landing = capture_url(ctx, url, content=False)
    if landing["manifest"]["status"] != "ok":
        raise RuntimeError(f"landing page not captured: {landing['manifest']['reason']}")
    lo = outline(landing["raw"], url, domain)
    outlines = []
    for s in samples or _pick_samples(lo["links"], url):
        got = capture_url(ctx, s, content=False)
        if got["manifest"]["status"] == "ok":
            outlines.append(outline(got["raw"], s, domain))
    out = agents.run_agent("recipe", {"domain": domain, "landing": lo, "samples": outlines}, call=AGENT_CALL)
    recipe = _recipe_from(out, domain, actor, url)
    engine.save(recipe)

    def cap(u, is_content):
        return capture_url(ctx, u, recipe=recipe, content=is_content)
    previewed = [got["manifest"] for got in engine.preview(recipe, cap)]
    recipe["check"] = reading.check(recipe, check_pages(research_id, [m for m in previewed if _site_page(m)]),
                                    research_id=research_id)
    engine.save(recipe)
    pkey = _write_preview(research_id, run_id, actor, recipe, previewed, g)
    shown = store.read_json(pkey)["pages"]
    return {"research_id": research_id, "run": run_id, "gate": g, "recipe": recipe, "preview_key": pkey,
            "reading": reading.summary(recipe),
            "preview": [{"url": p["url"], "status": p["status"], "text_chars": len(p["text"] or ""),
                         "images": len(p["images"])} for p in shown],
            "next": "a human reads the preview, then calls recipe.approve"}


@action("recipe.approve", stage="capture", summary="Approve a proposed recipe so capture.run may use it (human only)",
        params={"type": "object", "additionalProperties": False, "required": ["domain"],
                "properties": {**RID, "domain": {"type": "string", "minLength": 1}}})
def approve(actor, domain, research_id=None):
    require_human(actor, "approving a recipe")
    r = engine.load(domain)
    if not r or r.get("kind") != "site":
        raise LookupError(f"no site recipe for {domain!r}")
    r.update(status="approved", approved_by=actor, approved_at=lineage.now(), broken_reason=None)
    engine.save(r)
    out = {"domain": domain, "recipe": r}
    if research_id:
        out["research_id"] = research_id
    return out


@action("recipe.reject", stage="capture",
        summary="Reject a proposed recipe after reading its preview, with a reason; capture.run never uses it (human only)",
        params={"type": "object", "additionalProperties": False, "required": ["domain"],
                "properties": {**RID, "domain": {"type": "string", "minLength": 1},
                               "reason": {"type": "string", "maxLength": 1000}}})
def reject(actor, domain, research_id=None, reason=None):
    require_human(actor, "rejecting a recipe")
    r = engine.load(domain)
    if not r or r.get("kind") != "site":
        raise LookupError(f"no site recipe for {domain!r}")
    r.update(status="rejected", rejected_by=actor, rejected_at=lineage.now(), reject_reason=reason,
             approved_by=None, approved_at=None)
    engine.save(r)
    out = {"domain": domain, "recipe": r}
    if research_id:
        out["research_id"] = research_id
    return out
