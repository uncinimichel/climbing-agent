"""Web search scorer: score(expected, output) -> metrics for one query.

expected {"domains": [sites a person approved that this query found before],
          "site": the site a `site:` query names, or None, "num": results asked for}
output   {"results": [{"title", "url", "snippet", "date"}]}

well_formed   1.0 when every result is a web address, no page is listed twice and there
              are no more results than asked for; otherwise 0.0 (pass mark 1.0)
on_site       of the results, the share on the site a `site:` query names (1.0 when the
              query names none, or nothing was returned)
found_again   of the approved sites, the share among the results

Whether a returned page exists cannot be checked without opening it, and no page is opened
here: an invented address shows only as a miss later, when Capture fetches it. No hard fail.
"""
from research.search import domain_of


def _urls(output: dict) -> list[str]:
    return [str(r.get("url") or "") for r in (output.get("results") or []) if isinstance(r, dict)]


def score(expected: dict, output: dict) -> dict:
    urls = _urls(output)
    web = [u for u in urls if u.startswith(("http://", "https://"))]
    formed = len(web) == len(urls) and len(set(urls)) == len(urls) and len(urls) <= expected.get("num", len(urls))
    got = {domain_of(u) for u in web}
    site = expected.get("site")
    want = expected.get("domains") or []
    return {"well_formed": float(formed),
            "on_site": 1.0 if not site or not web else sum(1 for u in web if domain_of(u) == site) / len(web),
            "found_again": (sum(1 for d in want if d in got) / len(want)) if want else 1.0,
            "hard_fail": False}
