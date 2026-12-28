"""The agents answer through the subscription or Amazon Bedrock, as a person chose. No test
here reaches AWS: the SDK's own client runs against a stand-in transport, so the request
that would leave the computer is the one checked."""
import base64
import json
from types import SimpleNamespace as NS

import pytest

from research.core import actions, agents, evalkit, gate, models, store, usage
from research.stages import topics

HUMAN, AGENT = {"kind": "human", "name": "t"}, {"kind": "agent", "name": "a"}


@pytest.fixture(autouse=True)
def clean(monkeypatch, tmp_path):
    monkeypatch.setenv("RESEARCH_DATA_DIR", str(tmp_path))
    for k in ("AWS_BEARER_TOKEN_BEDROCK", "RESEARCH_AWS_PROFILE", "RESEARCH_BEDROCK_ROLE", "RESEARCH_MODEL_BACKEND", "RESEARCH_MODEL_BACKENDS"):
        monkeypatch.delenv(k, raising=False)
    from research import search
    monkeypatch.setattr(search, "ENV_PATH", tmp_path / "none.env")
    models._client.clear()


def reply(content, stop="end_turn", **u):
    return NS(content=content, stop_reason=stop, usage=NS(**{"input_tokens": 1000, "output_tokens": 100, **u}))


class Fake:
    """Stands in for the SDK client: answers in order, keeps what it was sent."""
    def __init__(self, *answers):
        self.answers, self.sent, self.messages = list(answers), [], self

    def stream(self, **kw):
        self.sent.append({**kw, "messages": list(kw["messages"])})
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return NS(__enter__=None) if a is None else _Ctx(a)


class _Ctx:
    def __init__(self, a): self.a = a
    def __enter__(self): return self
    def __exit__(self, *x): return False
    def get_final_message(self): return self.a


def text(t): return NS(type="text", text=t)


def on_aws(monkeypatch, *answers):
    monkeypatch.setenv("RESEARCH_BEDROCK_ROLE", "1")
    models.choose("bedrock", HUMAN)
    f = Fake(*answers)
    monkeypatch.setattr(models, "CLIENT", f)
    return f


def test_the_subscription_is_the_default_and_nothing_goes_to_aws(monkeypatch):
    monkeypatch.setattr(models, "call", lambda *a: pytest.fail("went to AWS"))
    monkeypatch.setattr(agents, "subscription_call", lambda p, m, t: f"sub {m}")
    assert models.backend() == "subscription" and agents.claude_call("p", "sonnet", []) == "sub sonnet"
    assert models.label("sonnet") == "sonnet"


def test_every_agent_goes_to_the_one_model_when_bedrock_is_chosen(monkeypatch):
    f = on_aws(monkeypatch, *[reply([text("ok")]) for _ in range(3)])
    monkeypatch.setattr(agents, "subscription_call", lambda *a: pytest.fail("used the subscription"))
    for m in ("sonnet", "haiku", "opus"):
        assert agents.claude_call("p", m, []) == "ok"
    assert {s["model"] for s in f.sent} == {"global.anthropic.claude-sonnet-4-6"}
    assert "tools" not in f.sent[0] and usage.summary()["bedrock_today"]["calls"] == 3
    assert usage.summary()["today"]["calls"] == 0            # not counted as subscription use


def test_only_a_person_switches_and_only_to_what_is_set_up(monkeypatch):
    with pytest.raises(actions.PermissionDenied):
        actions.dispatch("models.choose", AGENT, backend="bedrock")
    with pytest.raises(actions.ActionError, match="AWS_BEARER_TOKEN_BEDROCK"):
        actions.dispatch("models.choose", HUMAN, backend="bedrock")
    monkeypatch.setenv("AWS_BEARER_TOKEN_BEDROCK", "k")
    assert actions.dispatch("models.choose", HUMAN, backend="bedrock")["backend"] == "bedrock"
    assert store.read_json(models.FILE)["history"][-1]["actor"]["name"] == "t"


def test_no_switch_while_a_stage_runs(monkeypatch):
    monkeypatch.setenv("RESEARCH_BEDROCK_ROLE", "1")
    monkeypatch.setitem(actions.RUNNING, -1, ("extract.run", -1e9))
    with pytest.raises(actions.ActionError, match="extract.run"):
        actions.dispatch("models.choose", HUMAN, backend="bedrock")


def test_the_server_offers_bedrock_only(monkeypatch):
    monkeypatch.setenv("RESEARCH_MODEL_BACKENDS", "bedrock")
    assert models.backend() == "bedrock" and [c["id"] for c in models.status()["choices"]] == ["bedrock"]
    with pytest.raises(ValueError):
        models.choose("subscription", HUMAN)


def test_a_pass_on_one_service_does_not_open_the_gate_on_the_other(monkeypatch):
    def report(model):
        store.write_bytes(f"_evals/descent/2026-12-27-{model}-test.md", (
            f"- status: **pass**\n- reader version: {evalkit.reader_version('descent')}\n- judge version: {evalkit.judge_version('descent')}\n").encode())
    report("sonnet")
    assert gate.status("descent")["open"]
    monkeypatch.setenv("RESEARCH_BEDROCK_ROLE", "1")
    models.choose("bedrock", HUMAN)
    assert not gate.status("descent")["open"]
    report(models.BEDROCK_LABEL)
    assert gate.status("descent")["open"]
    models.choose("subscription", HUMAN)
    assert gate.status("descent")["open"] and gate.latest_test("descent")["model"] == "sonnet"


def test_a_kept_reply_of_one_service_is_not_used_for_the_other(monkeypatch):
    monkeypatch.setenv("RESEARCH_BEDROCK_ROLE", "1")
    ask = topics.kept(lambda p, m, t: models.backend())
    assert ask("p", "sonnet", []) == "subscription"
    models.choose("bedrock", HUMAN)
    assert ask("p", "sonnet", []) == "bedrock"


def test_the_rules_are_cached_and_the_prompt_is_not_changed(monkeypatch):
    f = on_aws(monkeypatch, reply([text("{}")]))
    p = agents.render_together({n: agents.load(n) for n in ("grades", "sizes")}, {"text": "page"})
    agents.claude_call(p, "sonnet", [])
    blocks = f.sent[0]["messages"][0]["content"]
    assert "".join(b["text"] for b in blocks) == p and blocks[0]["cache_control"] and "cache_control" not in blocks[1]
    assert '"page"' not in blocks[0]["text"]


def test_web_search_is_answered_by_the_apps_search_services(monkeypatch):
    from research import search
    monkeypatch.setattr(search, "ready", lambda n: n == "serper")
    monkeypatch.setitem(search.BACKENDS, "serper", lambda q, lang, n: (b"", "json", [{"url": "https://x.it", "title": f"{q} {lang}"}]))
    ask = NS(type="tool_use", id="1", name="WebSearch", input={"query": "via Dibona", "language": "it"})
    f = on_aws(monkeypatch, reply([ask], "tool_use"), reply([text("found")]))
    assert agents.claude_call("p", "sonnet", ["WebSearch"]) == "found"
    r = f.sent[1]["messages"][2]["content"][0]
    assert "via Dibona it" in r["content"] and not r.get("is_error")
    assert store.read_jsonl(search.LEDGER)[-1]["backend"] == "serper"      # counts towards the daily limit


def test_only_the_picture_named_by_the_app_can_be_opened(monkeypatch, tmp_path):
    pic = tmp_path / "research" / "a.jpg"; pic.parent.mkdir(); pic.write_bytes(b"\xff\xd8\xff rock")
    other = tmp_path / "research" / "b.jpg"; other.write_bytes(b"\xff\xd8\xff other")
    secret = tmp_path / "_settings" / "x.json"; secret.parent.mkdir(exist_ok=True); secret.write_text("{}")
    prompt = json.dumps({"image_path": str(pic), "secret": str(secret)})
    use = lambda i, p: NS(type="tool_use", id=str(i), name="Read", input={"file_path": str(p)})
    f = on_aws(monkeypatch, reply([use(1, pic), use(2, other), use(3, secret)], "tool_use"), reply([text("{}")]))
    agents.claude_call(prompt, "haiku", ["Read"])
    a, b, c = f.sent[1]["messages"][2]["content"]
    assert base64.b64decode(a["content"][0]["source"]["data"]) == pic.read_bytes()
    assert b["is_error"] and c["is_error"]


def test_the_daily_limit_stops_the_batch(monkeypatch):
    f = on_aws(monkeypatch, reply([text("ok")], output_tokens=1_000_000), reply([text("no")]))
    agents.claude_call("p", "sonnet", [])
    with pytest.raises(agents.UsageLimitError, match="limit of"):
        agents.claude_call("p", "sonnet", [])
    assert len(f.sent) == 1


def test_the_monthly_limit_stops_until_the_next_month(monkeypatch):
    from datetime import datetime, timedelta, timezone
    from research.core import usage
    monkeypatch.setenv("RESEARCH_BEDROCK_MONTHLY_USD", "3")
    now = datetime.now(timezone.utc)
    f = on_aws(monkeypatch, reply([text("ok")]), reply([text("no")]))
    usage.record(models.BEDROCK_LABEL, "ok", at=now.replace(day=1) - timedelta(days=1), usd=50.0, tokens={})
    agents.claude_call("p", "sonnet", [])                 # last month's spending does not count
    usage.record(models.BEDROCK_LABEL, "ok", at=now.replace(day=1), usd=3.0, tokens={})
    monkeypatch.setenv("RESEARCH_BEDROCK_DAILY_USD", "1000")
    with pytest.raises(agents.UsageLimitError, match="this month's limit"):
        agents.claude_call("p", "sonnet", [])
    assert len(f.sent) == 1 and models.status()["bedrock"]["monthly_limit_usd"] == 3
    monkeypatch.setenv("RESEARCH_BEDROCK_MONTHLY_USD", "three")
    assert models.monthly_limit() == 0                    # a typing mistake never means unlimited


@pytest.mark.parametrize("stop", ["refusal", "max_tokens"])
def test_half_an_answer_is_never_used(monkeypatch, stop):
    on_aws(monkeypatch, reply([text('{"a": 1}')], stop))
    with pytest.raises(agents.AgentError, match=stop):
        agents.claude_call("p", "sonnet", [])


def test_the_real_sdk_builds_the_request_and_a_refused_key_stops_the_batch(monkeypatch):
    import anthropic
    import httpx
    seen = []

    def server(request):
        seen.append(request)
        return httpx.Response(403, json={"message": "no access to the model"})
    monkeypatch.setenv("AWS_BEARER_TOKEN_BEDROCK", "test-key")
    models.choose("bedrock", HUMAN)
    monkeypatch.setattr(models, "CLIENT", anthropic.AnthropicBedrock(api_key="test-key", aws_region="eu-west-2", max_retries=0,
                                                                     http_client=httpx.Client(transport=httpx.MockTransport(server))))
    with pytest.raises(agents.UsageLimitError, match="refused the call"):
        agents.claude_call("p", "sonnet", ["WebSearch"])
    r = seen[0]
    assert r.url.host == "bedrock-runtime.eu-west-2.amazonaws.com" and "global.anthropic.claude-sonnet-4-6" in str(r.url)
    assert r.headers["authorization"] == "Bearer test-key"
    body = json.loads(r.content)
    assert body["output_config"] == {"effort": models.BEDROCK_EFFORT} and body["tools"][0]["name"] == "WebSearch" and "temperature" not in body


def test_the_model_in_use_has_its_own_price_and_name():
    assert models.PRICE == models.PRICES[models.BEDROCK_MODEL] and models.BEDROCK_NAME == "Claude Sonnet 4.6"
    assert models.status()["bedrock"]["name"] == models.BEDROCK_NAME
