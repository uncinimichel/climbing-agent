"""The camptocamp gold builder: hand-made documents only, no network, nothing fetched."""
import json

from research.agents.extraction import build_gold, gold_c2c as g
from research.core import store


def table(*rows):
    """A cooked pitch table as the camptocamp API renders it; a row is (label, cells...)."""
    out = []
    for label, *cells in rows:
        if label == "~":
            out.append(f'<tr><td colspan="3">{cells[0]}</td></tr>')
            continue
        typ, num = label[0], label[1:]
        tds = "".join(f"<td>{c}</td>" for c in cells)
        out.append(f'<tr><td><span class="pitch"><span translate="">{typ}</span>{num}</span></td>{tds}</tr>')
    return '<table c2c:role="ltag"><tbody>' + "".join(out) + "</tbody></table>"


PROSE_FR = ("<p>Belle voie sur un calcaire parfait, avec des relais confortables et une ambiance sauvage. "
            "Le rocher est très bon dans la partie haute et la voie est bien équipée pour le niveau.</p>")


def doc(description="", remarks="", lang="fr", **fields):
    d = {"document_id": 4242, "global_rating": None, "rock_free_rating": "6a", "rock_required_rating": None,
         "height_diff_difficulties": 200, "height_diff_up": None, "activities": ["rock_climbing"],
         "climbing_outdoor_type": "multi", "areas": [], "license": {"id": "CC-BY-SA-3.0"},
         "cooked": {"lang": lang, "title": "La Voie Test", "title_prefix": "<p>Paroi Test</p>",
                    "summary": PROSE_FR, "description": description, "remarks": remarks}}
    d.update(fields)
    return d


def route(item):
    return item["expected"]["routes"][0]


def test_pitch_rows_grades_lengths_and_skipped_rows():
    t = g.parse_pitch_table(table(("L1", "5c", "30 m", "dalle"), ("R1", "relais sur spits"),
                                  ("~", "puis traverser"), ("L2", "40 m", "fissure"), ("L3", "IV+", "dièdre")))
    assert t["problems"] == []
    assert [(r["numbers"], r["grade"], r["length"]) for r in t["rows"]] == \
        [([1], "5c", "30 m"), ([2], None, "40 m"), ([3], "IV+", None)]


def test_pitch_rows_that_are_not_mechanical_truth():
    assert g.parse_pitch_table(table(("L1", "5c/6a ou A0", "fissure")))["problems"]
    assert g.parse_pitch_table(table(("L1", "6a+", "6a", "dalle")))["problems"]          # two grade cells
    assert g.parse_pitch_table(table(("L1", "dalle en 6a")))["problems"]                 # grade only in the words
    assert g.parse_pitch_table(table(("L1", "6a", "x"), ("L1", "6b", "y")))["problems"]  # numbering restarted
    assert g.parse_pitch_table("<p><code>L#bad</code></p>")["problems"]
    # a slash range is a plain grade, as written
    assert g.parse_pitch_table(table(("L1", "5b/5b+", "x")))["rows"][0]["grade"] == "5b/5b+"


def test_linked_pitches_row_covers_both_numbers():
    d = doc(description=table(("L1", "5c", "x"), ("L2", "6a", "y"), ("L3-4", "6a+", "z")))
    item, why = g.build_item(d, "fr")
    assert why == []
    assert route(item)["pitch_grades"] == {"1": "5c", "2": "6a", "3": "6a+", "4": "6a+"}
    assert route(item)["pitches"] == 4
    assert "linked_pitches" in item["tags"]


def test_expected_values_come_from_data_and_are_in_the_text():
    d = doc(description=table(("L1", "5c", "30 m", "dalle"), ("L2", "6a", "35 m", "dièdre")))
    item, why = g.build_item(d, "fr")
    assert why == []
    r = route(item)
    assert r.pop("climbing_type") == "grande voie"                  # the site's own route type, as the page shows it
    assert r == {"name": "La Voie Test", "grade": "6a", "grade_parts": {"free": "6a"}, "length_m": None,
                 "heights_m": {"climbing_height": 200}, "pitches": 2,
                 "pitch_grades": {"1": "5c", "2": "6a"}}
    text = item["input"]["text"]
    assert "La Voie Test" in text and "Cotation libre: 6a" in text and "200 m" in text and "L2" in text
    assert "<p>" not in text                       # the cooked prefix is plain text
    assert "descent" not in json.dumps(item["expected"])
    assert set(item["input"]) == {"capture", "url", "language_hint", "text", "pictures"}


def test_null_when_the_page_does_not_state_it():
    item, why = g.build_item(doc(height_diff_difficulties=None), "fr")
    assert why == []
    r = route(item)
    assert r["length_m"] is None and r["pitches"] is None and r["pitch_grades"] == {}
    assert "no_pitch_list" in item["tags"]


def test_present_in_input_rule_rejects_what_the_text_lacks():
    # a grade that the page text does not show cannot be expected
    d = doc()
    d["cooked"]["title"] = "  "
    _, why = g.build_item(d, "fr")
    assert why


def test_heights_keep_their_own_names_and_are_never_the_length():
    item, why = g.build_item(doc(height_diff_difficulties=None, height_diff_up=300, elevation_max=2450), "fr")
    assert why == []
    assert route(item)["heights_m"] == {"elevation_gain": 300, "elevation_max": 2450}
    assert route(item)["length_m"] is None                      # a height is not a climbing length
    # a climbing length the prose states in so many words is the length; the height stays a height
    item, why = g.build_item(doc(remarks="<p>Développement : 350 m.</p>"), "fr")
    assert why == [] and route(item)["length_m"] == 350 and route(item)["heights_m"] == {"climbing_height": 200}
    assert g.build_item(doc(remarks="<p>Développement : 350 m. Longueur totale 400 m.</p>"), "fr")[1]


def test_stated_count_used_only_when_it_agrees():
    item, why = g.build_item(doc(remarks="<p>La voie fait 7 longueurs.</p>"), "fr")
    assert why == [] and route(item)["pitches"] == 7 and "stated_count" in item["tags"]
    _, why = g.build_item(doc(remarks="<p>8 longueurs.</p>",
                              description=table(("L1", "5c", "x"), ("L2", "6a", "y"))), "fr")
    assert any("stated count" in w for w in why)


def test_lengths_without_grades_and_two_grades_tags():
    d = doc(description=table(("L1", "30 m", "dalle"), ("L2", "40 m", "fissure")),
            global_rating="TD", rock_required_rating="5c")
    item, why = g.build_item(d, "fr")
    assert why == []
    assert route(item)["pitch_grades"] == {"1": None, "2": None} and route(item)["grade"] == "6a"
    assert route(item)["grade_parts"] == {"alpine": "TD", "free": "6a", "obligatory": "5c"}
    assert {"pitch_lengths_no_grades", "two_grades:alpine+free", "two_grades:free+obligatory"} <= set(item["tags"])


def test_conflicts_in_the_prose_leave_the_page_out():
    assert g.build_item(doc(remarks="<p>Difficulté max : 6c obligatoire.</p>"), "fr")[1]
    assert g.build_item(doc(remarks="<p>L1 en 5c puis L2 en 6a.</p>"), "fr")[1]     # pitch grades, no table
    assert g.build_item(doc(remarks="<p>Cotations : 5c, 6a, 6a+, 5c.</p>"), "fr")[1]  # grade list, no table


def test_wrong_language_and_label_clash_are_left_out():
    assert g.build_item(doc(lang="it"), "fr")[1]                       # the API fell back to another language
    _, why = g.build_item(doc(lang="de", difficulties_height=1800), "de")
    assert any("label" in w for w in why)


def test_split_is_a_stable_hash_of_the_route():
    a = [g.split_of(f"c2c-{n}-fr") for n in range(200)]
    assert a == [g.split_of(f"c2c-{n}-fr") for n in range(200)]
    assert all(g.split_of(f"c2c-{n}-fr") == g.split_of(f"c2c-{n}-de") for n in range(200))
    assert 60 < a.count("dev") < 140
    assert g.split_of("c2c-58113-fr") == g.split_of("c2c-58113-it")


def test_cache_is_used_before_the_network():
    f = g.Fetcher(max_requests=0)
    assert f.get("/routes/1", {"cook": "fr"}) is None          # no budget, no cache: nothing
    store.write_json(g._cache_key("/routes/1", {"cook": "fr"}), {"document_id": 1})
    assert f.get("/routes/1", {"cook": "fr"}) == {"document_id": 1}
    assert f.requests == 0


def test_merge_keeps_both_sets():
    priv = [{"id": "ext-01", "input": {}, "expected": {"routes": []}}]
    c2c = [{"id": "c2c-1-fr", "input": {}, "expected": {"routes": []}, "tags": ["x"]}]
    out = build_gold.merge(priv, {"dev": ["ext-01"], "test": []}, c2c, {"dev": [], "test": ["c2c-1-fr"]})
    assert out["items"] == 2
    assert store.read_json("_gold/extraction/split.json") == {"dev": ["ext-01"], "test": ["c2c-1-fr"]}
    ids = [json.loads(x)["id"] for x in store.read_bytes("_gold/extraction/items.jsonl").decode().splitlines()]
    assert ids == ["ext-01", "c2c-1-fr"]


def test_merge_picks_up_other_site_builders():
    """A gold_<site>.py that leaves <site>-items.jsonl + <site>-split.json is merged as is."""
    store.write_bytes("_gold/extraction/thecrag-items.jsonl",
                      (json.dumps({"id": "tc-1", "source": "thecrag", "input": {}, "expected": {}}) + "\n").encode())
    store.write_json("_gold/extraction/thecrag-split.json", {"dev": [], "test": ["tc-1"]})
    store.write_bytes("_gold/extraction/c2c-items.jsonl", b"")   # built by build(), not picked up
    store.write_json("_gold/extraction/c2c-split.json", {"dev": [], "test": []})
    store.write_bytes("_gold/extraction/half-items.jsonl", b"")  # no split file: ignored
    parts = build_gold.builder_parts()
    assert list(parts) == ["thecrag"]
    priv = [{"id": "ext-01", "source": "costa-blanca", "input": {}, "expected": {}}]
    out = build_gold.merge(priv, {"dev": ["ext-01"], "test": []}, [], {}, list(parts.values()))
    assert out["by_source"] == {"costa-blanca": 1, "thecrag": 1}
    assert store.read_json("_gold/extraction/split.json") == {"dev": ["ext-01"], "test": ["tc-1"]}


def test_harness_ignores_the_tags_key(tmp_path):
    from research.core import evalkit
    root = tmp_path / "agents" / "echo"
    root.mkdir(parents=True)
    (root / "prompt.md").write_text("{{input}} {{output_schema}}")
    (root / "input.schema.json").write_text("{}")
    (root / "output.schema.json").write_text("{}")
    (root / "agent.json").write_text(json.dumps({"name": "echo", "model": "m", "pass_marks": {"ok": 1.0},
                                                 "max_source_share": 1.0, "min_kind_sources": 0,
                                                 "gold": {"items": str(tmp_path / "i.jsonl"),
                                                          "split": str(tmp_path / "s.json")}}))
    (tmp_path / "i.jsonl").write_text(json.dumps({"id": "a", "input": {"n": 1}, "expected": 1,
                                                  "tags": ["two_grades"], "source": {"x": 1}}) + "\n")
    (tmp_path / "s.json").write_text(json.dumps({"dev": ["a"], "test": []}))
    r = evalkit.run_eval("echo", lambda e, o: {"ok": float(e == o)}, split="dev",
                         fn=lambda i: i["n"], agents_dir=tmp_path / "agents")
    assert r["status"] == "pass"


def test_only_a_total_counts_as_the_pitch_count():
    item, why = g.build_item(doc(remarks="<p>Les deux premières longueurs sont communes, puis 3 longueurs "
                                         "en dalle.</p>"), "fr")
    assert why == [] and route(item)["pitches"] is None and "partial_count_phrase" in item["tags"]
    item, _ = g.build_item(doc(remarks="<ul><li>5 longueurs</li></ul>"), "fr")
    assert route(item)["pitches"] == 5
    assert g.build_item(doc(remarks="<p>1:6a 2:5c 3:5b</p>"), "fr")[1]


def test_a_pitch_description_naming_another_grade_is_left_out():
    assert g.parse_pitch_table(table(("L1", "III+", "(tiro di III) poi a destra")))["problems"]
    assert not g.parse_pitch_table(table(("L1", "III", "(tiro di III) poi a destra")))["problems"]
    assert g.parse_pitch_table(table(("L1", "Passages de III")))["problems"]


def test_hyphen_range_cell_and_count_phrase_beside_a_table():
    assert g.parse_pitch_table(table(("L1", "2-3", "45 m", "arête")))["problems"]
    _, why = g.build_item(doc(remarks="<p>Voie proposant 4 longueurs en dalle.</p>",
                              description=table(("L1", "5c", "x"), ("L2", "6a", "y"))), "fr")
    assert any("beside a table" in w for w in why)


def test_prose_overall_grade_equal_to_the_obligatory_one_is_still_a_conflict():
    assert g.build_item(doc(rock_required_rating="5c", remarks="<p>Difficulté : 5c</p>"), "fr")[1]


def test_prose_naming_a_pitch_beyond_the_table_leaves_the_page_out():
    _, why = g.build_item(doc(remarks="<p>Attention, L7 très longue.</p>",
                              description=table(("L1", "5c", "x"), ("L2", "6a", "y"))), "fr")
    assert any("beyond a table" in w for w in why)


def test_free_format_pitch_lists_and_crag_in_title_are_left_out():
    assert g.build_item(doc(remarks="<p>P1 4b 25m dalle</p><p>P2 5b fissure</p><p>P3 4c arête</p>"), "fr")[1]
    assert g.build_item(doc(remarks="<p>Salire la placca (50 m, 4a). Poi (40 m, 3b). Infine (35 m, 4c).</p>"), "fr")[1]
    assert g.parse_pitch_table(table(("L1", "5 ab", "x")))["problems"]
    d = doc()
    d["cooked"]["title"] = "Paroi Test : La Voie"
    assert any("embeds" in w for w in g.build_item(d, "fr")[1])


def test_grade_inside_the_title_is_left_out():
    d = doc()
    d["cooked"]["title"] = "Chimney Route (VI/6)"
    assert any("title carries" in w for w in g.build_item(d, "fr")[1])


def test_a_name_ending_in_sl_is_not_a_pitch_count():
    from research.agents.extraction import gold_c2c
    assert not gold_c2c.COUNT.search("Erstbegeher: Seisl und Gefährten")
    assert gold_c2c.COUNT.search("sei SL im festen Fels")
    assert gold_c2c.COUNT.search("6SL") and gold_c2c.COUNT.search("6 Seillängen")
