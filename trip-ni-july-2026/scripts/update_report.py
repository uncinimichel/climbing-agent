#!/usr/bin/env python3
"""Daily build entrypoint (see knowledge/roadmap/decisions.md #25/#33).

The whole pipeline lives in engine/driver.py. This script renders EVERY trip in
trips.json to its own trips/<slug>/index.html, then writes the repo-root trip
picker linking to them. There is no feature flag — the pipeline always follows
the registry, so adding a trip to trips.json is all it takes to make it appear.

Flight quota: only the nearest-departing `live` trip spends SerpApi quota; other
live trips render keyless — distance estimates + last known prices. An `ended`
trip is frozen: it reuses its last page's data and makes no API calls at all.
Per trip we also write daily-report.md, history/<date>.md, flights-latest.json
and rank-history.json into the trip's own directory.
"""
import datetime
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))
from engine import driver, trips  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = ROOT.parent


def _dotenv():
    f = REPO_ROOT / ".env"
    if f.exists():
        for line in f.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


_dotenv()
SERPAPI_KEY = os.environ.get("SERPAPI_KEY")


def frozen_data(trip):
    """An ended trip is closed: no weather, no flights, no re-render. Its last
    page's embedded window.DATA still feeds the picker and the venue pages.
    None (→ render it once) if the trip has never been rendered."""
    page = REPO_ROOT / "trips" / trip["slug"] / "index.html"
    m = re.search(r"window\.DATA=(\{.*?\});window\.TAGT", page.read_text(), re.S) if page.exists() else None
    if not m:
        return None
    print(f"[{trip['slug']}] ended — frozen, reusing its last render (no API calls)")
    return json.loads(m.group(1))


def main():
    shared = driver.load_shared(REPO_ROOT)
    print(f"multi-pitch climbs loaded: {len(shared['mp_climbs'])}")

    all_trips = trips.load_trips(REPO_ROOT)
    live = sorted((t for t in all_trips if t["status"] == "live"), key=lambda t: t["start"])
    # only the soonest live trip prices flights, and never one whose dates have passed
    today = datetime.date.today().isoformat()
    upcoming = [t for t in live if t["end"] >= today]
    nearest = upcoming[0]["slug"] if upcoming else None

    # display order: soonest first, live before ended
    ordered = sorted(all_trips, key=lambda t: (t["status"] == "ended", t["start"]))
    summaries = []
    for t in ordered:
        data = frozen_data(t) if t["status"] == "ended" else None
        if data is None:
            _, data = driver.run_trip(
                t, REPO_ROOT, shared,
                serpapi_key=SERPAPI_KEY if t["slug"] == nearest else None)
        summaries.append((t, data))

    driver.render_index(REPO_ROOT, summaries)
    # per-venue pages + sitemap/robots, over every trip's venues (see #33 M3)
    driver.write_site_pages(REPO_ROOT, summaries, shared["tag_spec"])


if __name__ == "__main__":
    main()
