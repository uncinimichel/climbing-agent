import pytest

from research.core import store


# Stage tests are about the stage, not the eval gate (test_gate.py covers that): in these
# modules the agents the stage uses count as having passed their test-split eval.
GATES_OPEN = {"test_extract": ("extraction", "picture"), "test_survey": ("survey",),
              "test_match": ("matching",), "test_normalise": ("matching", "translation"),
              "test_source_plans": ()}


@pytest.fixture(autouse=True)
def data_dir(tmp_path, monkeypatch, request):
    """Every test gets its own empty store root. No network anywhere."""
    monkeypatch.setenv("RESEARCH_DATA_DIR", str(tmp_path / "data"))
    store.set_backend(store.DiskBackend())
    pass_gate(*GATES_OPEN.get(request.module.__name__.rsplit(".", 1)[-1], ()))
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
