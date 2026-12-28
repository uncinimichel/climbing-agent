# 🧗 Climbing Trip Planner — Michel & Dan

**▶ Live: [Multi-pitch climbing trip planner — 40+ European venues ranked daily by weather](https://uncinimichel.github.io/climbing-agent/)**

An automated, free, always-on planner for a multi-pitch climbing trip around
**Fri 24 – Tue 28 July 2026**. It ranks candidate venues by weather and prices
flights for both travellers — rebuilt and redeployed **every day at 06:00 UTC**
by GitHub Actions (no laptop, no manual step).

## What it does

- **Ranks venues by weather** — July climatology now (free historical data), and the
  live 16-day forecast once the trip is in range (~8 July). A mini graph shows the
  typical outlook across the trip window ±2 days.
- **Prices flights** for the top venues, for **Michel (from London)** and
  **Dan (from Belfast or Dublin)**, via Google Flights — 3 best-value options each
  with times and booking links.
- **Finds places to stay** near each crag (OpenStreetMap, free) — houses/apartments
  (Airbnb-style), campsites (bring your own kit) and hotels for 2 adults, with
  date-filled Airbnb/Booking.com search links. The cheapest realistic bed also
  feeds the venue's travel score.
- **Links back to sources** — each venue links to Google Maps, its
  [multi-pitch.com](https://multi-pitch.com/) climbs, and its row in the
  [venue spreadsheet](https://docs.google.com/spreadsheets/d/1N4Xs-aSGFc8-ibysqpdCvQIfMH4Rjx4n5WQnqITGPC8/edit).
- **Keeps history** — a dated snapshot every day in `trip-ni-july-2026/history/`.

## How it works

| Piece | File |
|---|---|
| Live dashboard (GitHub Pages) | [`index.html`](index.html) |
| Build script (weather + flights → HTML) | [`trip-ni-july-2026/scripts/update_report.py`](trip-ni-july-2026/scripts/update_report.py) |
| Candidate venues + per-traveller airports | [`trip-ni-july-2026/venues.json`](trip-ni-july-2026/venues.json) |
| Flight rules & date combos | [`trip-ni-july-2026/flights.json`](trip-ni-july-2026/flights.json) |
| Daily cloud job | [`.github/workflows/weather.yml`](.github/workflows/weather.yml) |
| Plan, architecture, backlog | [`trip-ni-july-2026/PLAN.md`](trip-ni-july-2026/PLAN.md) |

## Code layout: `core/` vs `domains/`

The code is split by **what it knows about**, not by technical layer:

```
core/                sport-agnostic infrastructure — nothing here says "climbing"
  weather/           providers (fetch) + metrics (parse payloads) + WMO codes
  travel/            flights (SerpApi), stays (OSM Overpass)
  http cache geo quota paths trip trips rank_history sport
domains/
  climbing/          live — conditions curves, venues, scoring, render, driver
  ski/               conditions only — blocked on resort feeds (snow depth, lifts)
  golf/              conditions only — needs a curated course list
engine/              deprecated shims re-exporting the above; imports still work
```

**The rule:** core fetches and parses; domains judge. If answering a question
needs the word *climbing* (or *ski*, or *golf*), it belongs in a domain — and a
domain never imports another domain. Two sports that score rain the same way say
so twice, on purpose: that is what lets golf's curves change without anyone
re-checking climbing, and what lets different people work on different sports
without meeting in a shared file. See [`domains/README.md`](domains/README.md).

The multi-sport front page follows the same split:
[`human-curated-trips/core/`](human-curated-trips/) holds the dial and the board,
`human-curated-trips/domains/<sport>.js` holds one sport's data and copy.

Weather: [Open-Meteo](https://open-meteo.com/) (free, no key). Flights: Google Flights
via SerpApi (key stored as a GitHub secret, never committed). Stays:
[OpenStreetMap Overpass](https://wiki.openstreetmap.org/wiki/Overpass_API) (free, no
key; cached in `trip-ni-july-2026/stays-cache.json` — prices shown are typical
estimates per lodging type, not live quotes).


## The route corpus

Behind the trip planner sits a **curated record of multi-pitch trad routes**: one JSON file per
route, kept in a private S3 bucket (`corpus/sync.sh pull`). Its governance rule is simple:

> **Suggestions and rankings may only use routes a human has verified** —
> `status: publish` + `taggedBy: human`. Everything scraped or AI-tagged stays a
> **draft** until a person reviews it.

New work happens in the **[research app](research/README.md)**: it takes a place name to
curated routes in nine stages, and brings in the routes this record already holds there. The
older Curation Studio, which edited the record directly, was deleted on 28 Dec 2026 (decision
#42). `corpus/publish.sh` still builds [`corpus/corpus.json`](corpus/corpus.json), which the
read-only [Corpus Inspector](https://uncinimichel.github.io/climbing-agent/knowledge/corpus-inspector.html)
serves.

| Where the routes come from | They enter as |
|---|---|
| Hand-verified | ✅ **curated** (`publish` + human-tagged) |
| [multi-pitch.com](https://multi-pitch.com/) seed (own site; tags AI-inferred from the prose) | draft, `taggedBy: llm` |
| UKC / theCrag crawler ([`db/tools/crawl_worker.py`](db/tools/crawl_worker.py)) | draft, untagged |

Full policy: [data governance](https://uncinimichel.github.io/climbing-agent/knowledge/data/governance.html) ·
wiring: [data map](https://uncinimichel.github.io/climbing-agent/knowledge/data-dependencies.html)
(decisions #32/#34).
