"""Mechanical signs that a page is about climbing, shared by the site crawl (which links to
visit, which pages Extract reads) and nothing else. Coarse on purpose: a wrong "some" costs
one extraction call; only a page with no grade and no climbing word at all is left unread."""
from __future__ import annotations

import re
import unicodedata

# Strict grade tokens: a bare digit or a lone "I"/"V" is not evidence of climbing.
GRADE_TOKEN = re.compile(
    r"(?<![\w.])(?:[3-9][abc][+-]?(?:/[3-9]?[abc][+-]?)?|5\.\d{1,2}[abcd]?(?![\d])|(?:IX|VIII|VII|VI|IV|III)[+-]?|V[+-]"
    r"|(?:TD|ED|MD|BD)[+-]?|A[0-4](?![\w])|(?:HVS|VS|E[1-9]))(?![\w])")
# Any climbing word ...
WORDS = re.compile(
    r"\b(?:pitch(?:es)?|multi-?pitch|largos?|longueurs?|seill[aä]ngen?|tiros?|v[ií]as?|routes?|voies?|climb(?:ing|s)?|"
    r"escalada|escalade|arrampicata|klettern|kletterroute|rappel|r[aá]pel|abseil|reuni[oó]n(?:es)?|relais|soste|"
    r"crag|sector|topo|croquis|rese[ñn]a|friends|fisureros|parabolts?|spits?)\b", re.I)
# ... and the words that describe one route or crag (the general ones also fill shops and menus).
ROUTE_WORDS = re.compile(
    r"\b(?:pitch(?:es)?|multi-?pitch|largos?|longueurs?|seill[aä]ngen?|tiros? de cuerda|rappel(?:s|er)?|r[aá]pel(?:es)?|"
    r"abseil\w*|reuni[oó]n(?:es)?|relais|soste|croquis|rese[ñn]as?|fisureros|friends|parabolts?|spits?|"
    r"erstbegeh\w*|first ascent|primera ascensi[oó]n|aperturistas?|apritori|ouvreurs?|"
    r"approach|aproximaci[oó]n|zustieg|avvicinamento|descenso|abstieg|discesa)\b", re.I)
MIN_GRADES, MIN_ROUTE_WORDS = 3, 2
SIGNALS = ("none", "some", "route")


def signal(text: str) -> str:
    """"route": several grades and route words; "none": no grade and no climbing word;
    "some": anything in between."""
    grades = len(GRADE_TOKEN.findall(text or ""))
    if grades >= MIN_GRADES and len(ROUTE_WORDS.findall(text)) >= MIN_ROUTE_WORDS:
        return "route"
    return "none" if grades == 0 and not WORDS.search(text or "") else "some"


def fold(s: str) -> str:
    """Lower case, accents and punctuation removed: "Peñón d'Ifach" -> "penon d ifach"."""
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def name_keys(names, min_len: int = 5) -> list[str]:
    """Folded names long enough to mean something when found in an address or a link text."""
    out = []
    for n in names or []:
        k = fold(n)
        if len(k) >= min_len and k not in out:
            out.append(k)
    return out


def relevance(url: str, text: str, keys: list[str]) -> int:
    """How much a link looks worth visiting: 3 per roster name in its address or text,
    1 for a climbing word. Only the part of the address after the site's name counts
    (a site called climb.example says nothing about one of its pages)."""
    from urllib.parse import unquote, urlsplit
    u = urlsplit(url)
    where = unquote(f"{u.path} {u.query}")
    hay = f" {fold(where)} {fold(text)} "
    squeezed = hay.replace(" ", "")
    names = sum(1 for k in keys if f" {k} " in hay or k.replace(" ", "") in squeezed)
    return 3 * names + (1 if WORDS.search(f"{re.sub(r'[-_/+.]', ' ', where)} {text}") else 0)
