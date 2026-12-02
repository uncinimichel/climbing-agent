import pytest

from research.core import ids, store


def test_root_from_env(data_dir):
    assert store.root() == data_dir


def test_json_bytes_roundtrip_and_list():
    store.write_json("research/a/b/c-0000/brief.json", {"x": 1})
    store.write_bytes("research/a/b/c-0000/capture/ukc/p.html", b"<html>")
    assert store.read_json("research/a/b/c-0000/brief.json") == {"x": 1}
    assert store.read_bytes("research/a/b/c-0000/capture/ukc/p.html") == b"<html>"
    assert store.list_keys("research/a/b/c-0000") == [
        "research/a/b/c-0000/brief.json", "research/a/b/c-0000/capture/ukc/p.html"]
    assert store.list_keys("nothing/here") == []
    with pytest.raises(KeyError):
        store.read_bytes("missing.json")


def test_no_overwrite_and_numbered():
    store.write_json("x/a.json", {"v": 1}, overwrite=False)
    with pytest.raises(FileExistsError):
        store.write_json("x/a.json", {"v": 2}, overwrite=False)
    k1 = store.write_json_numbered("record/it/r/c", "route", {"v": 1})
    k2 = store.write_json_numbered("record/it/r/c", "route", {"v": 2})
    assert (k1, k2) == ("record/it/r/c/route-1.json", "record/it/r/c/route-2.json")
    assert store.read_json(k1) == {"v": 1}


def test_jsonl_append():
    store.append_jsonl("l.jsonl", {"a": 1})
    store.append_jsonl("l.jsonl", {"a": 2})
    assert store.read_jsonl("l.jsonl") == [{"a": 1}, {"a": 2}]


@pytest.mark.parametrize("bad", ["/abs", "../up", "a/../b", ""])
def test_bad_keys(bad):
    with pytest.raises(ValueError):
        store.write_json(bad, {})


def test_research_id():
    rid = ids.research_id("Italy", "Trentino-Alto Adige/Südtirol", "Tre Cime di Lavaredo", "ab12")
    assert rid == "italy/trentino-alto-adige-sudtirol/tre-cime-di-lavaredo-ab12"
    assert ids.is_research_id(rid)
    assert ids.research_prefix(rid) == f"research/{rid}"
    assert ids.is_research_id(ids.research_id("Italy", "Veneto", "X"))
    with pytest.raises(ValueError):
        ids.research_prefix("../etc")


def test_run_id():
    assert ids.run_id("extract") == "extract-1"
    assert ids.run_id("extract", ["extract-1", "extract-3", "match-7"]) == "extract-4"


def test_capture_id_stable():
    a = ids.capture_id("HTTPS://Example.com:443/route/?b=2&a=1#top")
    b = ids.capture_id("https://example.com/route?a=1&b=2")
    assert a == b and len(a) == 16
    assert a != ids.capture_id("https://example.com/other")
