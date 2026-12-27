import pytest

from research.core import store

TOPICS = ("description", "grades", "sizes", "descent", "approach", "protection", "conditions")


# Stage tests are about the stage, not the eval gate (test_gate.py covers that): in these
# modules the agents the stage uses count as having passed their test-split eval.
GATES_OPEN = {"test_extract": (*TOPICS, "picture"), "test_survey": ("survey",),
              "test_match": ("matching",), "test_normalise": ("matching", "translation"),
              "test_source_plans": ()}


@pytest.fixture(autouse=True)
def data_dir(tmp_path, monkeypatch, request):
    """Every test gets its own empty store root. No network anywhere."""
    monkeypatch.setenv("RESEARCH_DATA_DIR", str(tmp_path / "data"))
    store.set_backend(store.DiskBackend())
    pass_gate(*GATES_OPEN.get(request.module.__name__.rsplit(".", 1)[-1], ()))
    from research import search
    monkeypatch.setattr(search, "HELD_ON_ALL", None)   # tests exercise the robots rules themselves
    return tmp_path / "data"


HUMAN = {"kind": "human", "name": "tester"}
AGENT = {"kind": "agent", "name": "bot"}


def pass_gate(*names):
    """Write a passing test-split eval report for each agent (opens research.core.gate)."""
    from research.core import agents
    for n in names:
        model = agents.load(n)["config"]["model"]
        store.write_bytes(f"_evals/{n}/2026-01-01-{model}-test.md",
                          f"# Eval: {n} on test\n\n- model: {model}\n- status: **pass**\n".encode())


def clear_safety(**route_args):
    """Run the safety check with a verifier that agrees, then clear every red row as the
    human tester: what a test needs before it can publish a route with safety facts."""
    import json

    from research.core import actions
    from research.stages import verify
    old, verify.CALL = verify.CALL, lambda p, m, tools: json.dumps({"verdict": "supported", "reason": "the page says this"})
    try:
        actions.dispatch("verify.run", HUMAN, **route_args, ungated=True)
    finally:
        verify.CALL = old
    for r in actions.dispatch("verify.get", HUMAN, **route_args)["rows"]:
        if r["open"]:
            actions.dispatch("verify.decide", HUMAN, **route_args, row=r["id"], reason="checked by the tester against the page")


def jobs_of(prompt) -> list[str]:
    """The topics one page-reader prompt asks for ([] when it is another agent's prompt)."""
    import re
    return re.findall(r"^=+ JOB \d+ of \d+: (\w+) =+$", prompt, flags=re.M)


def as_topics(call):
    """Wrap a fake model call that answers with ONE joined draft per page ({"language",
    "routes": [...], "names_only": [...]}, each route holding every field) so that each of
    the reader's seven jobs gets its own share of it: the inverse of topics.join. Calls
    that are not the page reader's (leftovers, picture, ...) pass through unchanged."""
    import json

    from research.core import agents

    def wrapped(prompt, model, tools):
        jobs = jobs_of(prompt)
        reply = call(prompt, model, tools)
        if not jobs:
            return reply
        try:
            doc = json.loads(reply)
        except (TypeError, ValueError):
            return reply
        if not isinstance(doc, dict) or "routes" not in doc:
            return reply
        return json.dumps({t: share(t, doc) for t in jobs})

    def share(topic, doc):
        schema = agents.load(topic)["output_schema"]
        rp = schema["properties"]["routes"]["items"]["properties"]
        pp = (rp.get("pitches") or {}).get("items", {}).get("properties")
        routes = []
        for r in doc["routes"]:
            name = r.get("name") or {}
            out = {"name": name.get("value"), "name_quote": name.get("quote")}
            for f in rp:
                if f in ("name", "name_quote"):
                    continue
                out[f] = ([{k: p.get(k) for k in pp} for p in r.get("pitches") or []] if f == "pitches" and pp
                          else r.get(f, [] if rp[f].get("type") == "array" else None))
            if "flags" in out:      # each agent states only its own flags (two agents own the list)
                mine = schema["$defs"]["flag"]["properties"]["flag"]["enum"]
                out["flags"] = [x for x in out["flags"] or [] if x.get("flag") in mine]
            routes.append(out)
        ans = {"routes": routes}
        for k in schema["properties"]:
            if k != "routes":
                ans[k] = doc.get(k, [] if k == "names_only" else None)
        return ans
    for k, v in vars(call).items():
        setattr(wrapped, k, v)
    return wrapped
