from research.core import lineage, store
from research.tests.conftest import AGENT, HUMAN

RID = "italy/veneto/tre-cime-ab12"
P = f"research/{RID}"


def test_start_run_counts_per_stage():
    assert lineage.start_run(RID, "extract", AGENT) == "extract-1"
    assert lineage.start_run(RID, "extract", AGENT) == "extract-2"
    assert lineage.start_run(RID, "match", AGENT) == "match-1"
    assert store.read_json(f"{P}/runs/extract-2.json")["actor"] == AGENT


def test_envelope_and_walk_to_captures():
    page = lineage.write_bytes(f"{P}/capture/c2c/aaaa.html", b"<p>Spigolo Giallo</p>",
                               research_id=RID, run="capture-1", stage="capture", actor=AGENT)
    pic = lineage.write_bytes(f"{P}/capture/c2c/bbbb.jpg", b"\xff\xd8",
                              research_id=RID, run="capture-1", stage="capture", actor=AGENT)
    rec = lineage.write_json(f"{P}/extract/c2c/spigolo.json", {"name": "x"},
                             research_id=RID, run="extract-1", stage="extract", actor=AGENT,
                             derived_from=[page, pic])
    grp = lineage.write_json(f"{P}/match/g1.json", {"records": [rec]},
                             research_id=RID, run="match-1", stage="match", actor=AGENT,
                             derived_from=[rec])
    draft = lineage.write_json(f"{P}/draft/cima-piccola/spigolo-giallo.json", {},
                               research_id=RID, run="normalise-1", stage="normalise", actor=HUMAN,
                               derived_from=[grp, rec])
    env = store.read_json(draft)["lineage"]
    assert env["run"] == "normalise-1" and env["actor"] == HUMAN and env["created_at"]
    assert lineage.walk(draft) == [grp, rec, page, pic]
    assert lineage.captures(draft) == [page, pic]
    assert lineage.captures(page) == [page]
    assert lineage.read("no/such/key.json") is None
