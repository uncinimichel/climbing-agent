"""Cleaned-text regeneration check for one research.

    python -m research.loops.cleantext <research_id> [--mode minimal|trimmed|fallback] [--write]
                                       [--keep CID ...] [--junk-ok CID ...]

Rebuilds every page's cleaned text in memory from its raw capture and lists the evidence
quotes (native records, names-only, leftovers) that would no longer be found. With
--write a page is rewritten only when it loses nothing, or when its losses were checked
by hand and its capture id is passed with --junk-ok. The report is saved under
research-data/_loops/cleantext/<date>/. --mode picks the cleaning mode (default: the
app's default, capture.DEFAULT_CLEAN_MODE); the same check is the action capture.reclean.
"""
from __future__ import annotations

import argparse
import json
import time

from research.core import ids, store
from research.stages import capture


def main(argv=None) -> dict:
    ap = argparse.ArgumentParser(prog="python -m research.loops.cleantext")
    ap.add_argument("research_id")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--keep", nargs="*", default=[])
    ap.add_argument("--junk-ok", nargs="*", default=[])
    ap.add_argument("--mode", choices=capture.CLEAN_MODES, default=None)
    a = ap.parse_args(argv)
    r = capture.text_check(a.research_id, write=a.write, keep=a.keep, junk_ok=a.junk_ok, mode=a.mode)
    key = store.write_json_numbered(f"_loops/cleantext/{time.strftime('%Y-%m-%d')}",
                                    ids.slug(a.research_id), r)
    for p in r["pages"]:
        print(f"{p['source']:<28} {p['old_chars']:>6} -> {p['new_chars']:>6} chars  quotes {p['quotes']:>4}  "
              f"lost {len(p['lost'])}  {p.get('action', '')}")
        for q in p["lost"]:
            print(f"    lost ({q['where']}): {q['quote'][:100]!r}")
    print(json.dumps({"lost_total": r["lost_total"], "written": len(r["written"]), "kept_old": r["kept_old"],
                      "report": key}))
    return r


if __name__ == "__main__":
    main()
