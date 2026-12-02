import pytest
from fastapi.testclient import TestClient

from research import api
from research.core import store
from research.tests.test_review import CRAG, P, RID, ROUTE, ROUTE_ARGS, make_fixture


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("RESEARCH_USER", "michel")
    make_fixture()
    return TestClient(api.app, base_url="http://localhost")


def test_list_actions_with_actors(client):
    r = client.get("/api/actions").json()
    assert r["actor"] == {"kind": "human", "name": "michel"}
    by = {a["name"]: a for a in r["actions"]}
    assert by["publish.route"]["actors"] == ["human"] and by["publish.route"]["allowed"]
    assert by["review.get"]["params"]["required"] == ["research_id", "crag", "route"]
    assert "lineage.trace" in by


def test_dispatch_as_local_human(client):
    r = client.post("/api/actions/review.decide",
                    json={**ROUTE_ARGS, "op": "field", "field": "length", "choice": "pick", "candidate": 1})
    assert r.status_code == 200, r.text
    d = store.read_json(r.json()["key"])["fields"]["length"]
    assert d["actor"] == {"kind": "human", "name": "michel"}
    assert client.post("/api/actions/review.get", json=ROUTE_ARGS).json()["version"] == 1


def test_body_cannot_set_actor(client):
    for body in ({**ROUTE_ARGS, "actor": {"kind": "agent", "name": "x"}}, {**ROUTE_ARGS, "actor_kind": "agent"}):
        r = client.post("/api/actions/review.get", json=body)
        assert r.status_code == 400 and "actor" in r.json()["detail"]
    # headers mean nothing either
    r = client.post("/api/actions/review.get", json=ROUTE_ARGS, headers={"X-Actor-Kind": "agent"})
    assert r.status_code == 200


def test_human_only_holds_when_identity_is_an_agent(client, monkeypatch):
    """When current_actor later returns a verified non-human identity, dispatch still refuses."""
    monkeypatch.setattr(api, "current_actor", lambda request: {"kind": "agent", "name": "bot"})
    r = client.post("/api/actions/publish.route", json=ROUTE_ARGS)
    assert r.status_code == 403
    r = client.post("/api/actions/review.decide", json={**ROUTE_ARGS, "op": "descent_not_stated"})
    assert r.status_code == 403
    assert client.post("/api/actions/review.get", json=ROUTE_ARGS).status_code == 200


def test_localhost_only(client):
    assert client.get("/api/actions", headers={"Host": "evil.example"}).status_code == 403
    r = client.post("/api/actions/review.get", json=ROUTE_ARGS, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403
    r = client.post("/api/actions/review.get", json=ROUTE_ARGS, headers={"Origin": "http://localhost:5173"})
    assert r.status_code == 200
    assert TestClient(api.app).get("/api/actions").status_code == 403  # Host "testserver"


def test_errors_map_to_status(client):
    assert client.post("/api/actions/nope.nothing", json={}).status_code == 404
    assert client.post("/api/actions/review.get", json={"research_id": RID}).status_code == 400
    r = client.post("/api/actions/review.get", json={**ROUTE_ARGS, "route": "missing"})
    assert r.status_code == 404
    r = client.post("/api/actions/publish.route", json=ROUTE_ARGS)
    assert r.status_code == 400 and "cannot publish" in r.json()["detail"]
    assert client.post("/api/actions/review.get", content=b"[1]").status_code == 400
    assert not store.exists(f"record/italy/veneto/{CRAG}/{ROUTE}.json")
    assert store.exists(f"{P}/log.jsonl")


# -- reviewer name header and browser upload ------------------------------------------

def test_user_header_sets_only_the_name(client):
    r = client.get("/api/actions", headers={"X-Research-User": "Dan Knight"}).json()
    assert r["actor"] == {"kind": "human", "name": "Dan Knight"}
    r = client.post("/api/actions/review.decide", headers={"X-Research-User": "Dan Knight", "X-Actor-Kind": "agent"},
                    json={**ROUTE_ARGS, "op": "field", "field": "length", "choice": "pick", "candidate": 1})
    assert r.status_code == 200, r.text
    assert store.read_json(r.json()["key"])["fields"]["length"]["actor"] == {"kind": "human", "name": "Dan Knight"}
    for bad in ("agent:bot", "<script>", "x" * 41, "a\tb", '{"kind":"agent"}'):
        assert client.get("/api/actions", headers={"X-Research-User": bad}).status_code == 400


def _brief():
    store.write_json(f"{P}/brief.json", {"research_id": RID, "place": {"name": "x"}, "radius_km": 5, "languages": ["it", "en"]})


JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 200


def test_upload_stores_and_adds_the_input(client, data_dir):
    _brief()
    r = client.post("/api/upload", data={"research_id": RID, "title": "Topo p. 112", "rights": "copyrighted"},
                    files={"file": ("../../evil name.jpg", JPEG, "image/jpeg")}, headers={"X-Research-User": "michel"})
    assert r.status_code == 200, r.text
    got = r.json()
    assert got["outcome"] == "new" and got["content_type"] == "image/jpeg"
    assert got["stored"].startswith("uploads/") and ".." not in got["stored"] and got["stored"].endswith(".jpg")
    assert (data_dir / got["stored"]).read_bytes() == JPEG
    lead = got["lead"]
    assert lead["kind"] == "upload" and lead["rights"] == "copyrighted" and lead["found_by"] == {"kind": "human", "name": "michel"}


def test_upload_checks_content_rights_and_size(client, monkeypatch):
    _brief()
    form = {"research_id": RID, "title": "t", "rights": "own"}
    r = client.post("/api/upload", data=form, files={"file": ("topo.jpg", b"<html>not a picture</html>", "image/jpeg")})
    assert r.status_code == 415  # the name and the claimed type do not count
    r = client.post("/api/upload", data={"research_id": RID, "title": "t"}, files={"file": ("a.jpg", JPEG, "image/jpeg")})
    assert r.status_code == 422  # rights label required, no default
    r = client.post("/api/upload", data={**form, "rights": "whatever"}, files={"file": ("a.jpg", JPEG, "image/jpeg")})
    assert r.status_code == 400
    monkeypatch.setattr(api, "UPLOAD_CAP", 100)
    r = client.post("/api/upload", data=form, files={"file": ("a.jpg", JPEG, "image/jpeg")})
    assert r.status_code == 413
    r = client.post("/api/upload", data=form, files={"file": ("a.pdf", b"%PDF-1.4\n%%EOF", "application/pdf")})
    assert r.status_code == 200, r.text
    r = client.post("/api/upload", data=form, files={"file": ("a.jpg", JPEG, "image/jpeg")}, headers={"Origin": "http://evil.example"})
    assert r.status_code == 403
