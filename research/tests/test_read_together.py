"""Several agents answered in one call (agents.run_together): the page once, every rule word
for word, a retry only for the sections that failed, and gates that know they share a prompt."""
import json

from research.core import agents, evalkit
from research.stages import topics
from research.tests.conftest import jobs_of
from research.tests.test_topics import ANSWERS, INP


def loaded():
    return {t: agents.load(t) for t in topics.TOPICS}


def test_the_shared_prompt_drops_no_rule_and_holds_the_page_once():
    p = agents.render_together(loaded(), INP)
    for t, a in loaded().items():
        for sec in agents._sections(a["prompt"]):
            if not sec.startswith(("## Input", "## Output")):
                assert sec in p, (t, sec[:40])
        assert json.dumps(a["output_schema"], separators=(",", ":")) in p
    assert jobs_of(p) == list(topics.TOPICS) and p.count("Discesa: 3 doppie da 30 m.") == 1
    assert p.count("## What counts as a route") == 1 and "{{" not in p and agents.UNTRUSTED_NOTICE in p


def test_a_retry_asks_only_for_the_sections_that_failed():
    asked = []

    def call(prompt, model, tools):
        asked.append(jobs_of(prompt))
        return json.dumps({t: ({"routes": "wrong"} if t == "sizes" and len(asked) == 1 else ANSWERS[t]) for t in asked[-1]})
    got, failed = agents.run_together(topics.TOPICS, INP, call=call)
    assert asked == [list(topics.TOPICS), ["sizes"]] and got == ANSWERS and not failed

    def never(prompt, model, tools):
        return json.dumps({t: ANSWERS[t] for t in jobs_of(prompt) if t != "descent"})
    got, failed = agents.run_together(topics.TOPICS, INP, call=never)
    assert list(failed) == ["descent"] and set(got) == set(topics.TOPICS) - {"descent"}


def test_topics_share_one_call_and_one_given_another_model_is_read_alone(monkeypatch):
    assert agents.companions("descent") == sorted(topics.TOPICS) and agents.companions("matching") == ["matching"]
    real = agents.load

    def load(name, agents_dir=None):
        a = real(name, agents_dir)
        return {**a, "config": {**a["config"], "model": "opus"}} if name == "descent" else a
    monkeypatch.setattr(agents, "load", load)
    asked = []

    def call(prompt, model, tools):
        asked.append((model, jobs_of(prompt)))
        return json.dumps({t: ANSWERS[t] for t in jobs_of(prompt)})
    topics.process(INP, source="x", call=call)
    assert sorted(asked) == [("opus", ["descent"]), ("sonnet", [t for t in topics.TOPICS if t != "descent"])]
    assert agents.companions("descent") == ["descent"] and "descent" not in agents.companions("grades")


def test_a_change_to_one_topics_rules_is_a_new_reader_for_all_seven(tmp_path):
    import shutil
    for t in [*topics.TOPICS, "matching"]:
        shutil.copytree(agents.AGENTS_DIR / t, tmp_path / t)
    v = lambda t: evalkit.reader_version(t, agents_dir=tmp_path)                       # noqa: E731
    before, alone = {t: v(t) for t in topics.TOPICS}, v("matching")
    p = tmp_path / "sizes" / "prompt.md"
    p.write_text(p.read_text() + "\nOne more rule.\n")
    assert all(v(t) != before[t] for t in topics.TOPICS) and v("matching") == alone


def test_the_seven_tests_read_a_gold_page_once():
    n = []
    call = topics.kept(lambda p, m, t: n.append(1) or json.dumps({j: ANSWERS[j] for j in jobs_of(p)}))
    for t in topics.TOPICS:
        assert topics.process(INP, source="gold", call=call, topics=(t,))["records"]
    assert len(n) == 1
