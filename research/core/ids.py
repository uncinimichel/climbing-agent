"""Ids. Pure functions, no I/O.

research id   "<country>/<region>/<place>-<suffix>", e.g. "italy/veneto/tre-cime-di-lavaredo-3f9a".
              Readable, minted once by brief.open, never changes. Its store prefix is
              "research/<research id>".
run id        "<stage>-<n>", e.g. "extract-2": the n-th run of that stage in one research.
capture id    16 hex chars from the normalised URL: the same page address gives the
              same id in every research.
"""
from __future__ import annotations

import hashlib
import re
import secrets
import unicodedata
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode

_RESEARCH_ID = re.compile(r"^[a-z0-9-]+/[a-z0-9-]+/[a-z0-9-]+-[0-9a-f]{4}$")


def slug(s: str) -> str:
    s = unicodedata.normalize("NFD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:48] or "unknown"


def research_id(country: str, region: str, place: str, suffix: str | None = None) -> str:
    suffix = suffix or secrets.token_hex(2)
    return f"{slug(country)}/{slug(region)}/{slug(place)}-{suffix}"


def is_research_id(rid: str) -> bool:
    return bool(_RESEARCH_ID.match(rid or ""))


def research_prefix(rid: str) -> str:
    if not is_research_id(rid):
        raise ValueError(f"not a research id: {rid!r}")
    return f"research/{rid}"


def run_id(stage: str, existing: list[str] | tuple[str, ...] = ()) -> str:
    """Next run id for stage, given the run ids that already exist."""
    nums = [int(r.rsplit("-", 1)[1]) for r in existing
            if r.rsplit("-", 1)[0] == stage and r.rsplit("-", 1)[1].isdigit()]
    return f"{stage}-{max(nums, default=0) + 1}"


def normalise_url(url: str) -> str:
    """Lower-case scheme and host, drop fragment and default port, sort the query,
    drop a trailing slash on the path."""
    p = urlsplit(url.strip())
    host = (p.hostname or "").lower()
    if p.port and not ((p.scheme == "http" and p.port == 80) or (p.scheme == "https" and p.port == 443)):
        host = f"{host}:{p.port}"
    path = p.path.rstrip("/") or "/"
    query = urlencode(sorted(parse_qsl(p.query, keep_blank_values=True)))
    return urlunsplit((p.scheme.lower(), host, path, query, ""))


def capture_id(url: str) -> str:
    return hashlib.sha1(normalise_url(url).encode()).hexdigest()[:16]
