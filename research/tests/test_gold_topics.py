"""Gold for the descent, approach and protection agents: sections from the site's own
structure, proposals for a person, confirmed labels, and the three scorers."""
import importlib.util
import json

import pytest

from research.agents import gold_topics as G
from research.core import agents, store

TEXT = ("Title: Voie Test\n\n# Voie Test\nCotation libre: 6a\n\n## Description\n\n### Approche 30 minutes\n\nDu parking du col, suivre le sentier.\n\n"
        "### Voie\n\nL1 | 5c | dalle, relais sur deux spits avec chaîne\n\n### Descente\n\nEn 3 rappels de 30 m dans la voie. Corde de 60 m nécessaire.\n\n"
        "## Matériel\n\n12 dégaines, jeu de friends.\n\n## Remarques\n\nVoie entièrement équipée.")


def test_sections_come_from_the_headings_of_the_page():
    s = G.heading_sections(TEXT)
    assert s["approach"] == "Du parking du col, suivre le sentier."
    assert s["descent"] == "En 3 rappels de 30 m dans la voie. Corde de 60 m nécessaire."
    assert s["gear"] == "12 dégaines, jeu de friends."
    assert G.head_topic("Abstieg 1h - 2h") == "descent" and G.head_topic("Zugang 30min") == "approach"
    assert G.head_topic("Voie") is None and G.head_topic("Aufstieg") is None        # the ascent is not the approach


def test_stated_is_true_false_or_not_judged():
    assert G.stated("descent", "x", "") is True
    assert G.stated("descent", None, "Belle voie en dalle.") is False
    assert G.stated("descent", None, "On redescend en rappel.") is None             # mentioned, but no section: not judged


def test_proposals_are_only_a_starting_point():
    p = G.propose_descent("En 3 rappels de 30 m dans la voie. Corde de 60 m nécessaire.")
    assert p["abseil_count"] == 3 and p["rope_length_m"] == 60 and p["abseils"] == {"1": 30}
    assert G.propose_descent("La descente se fait à pied.") == {"abseil_count": None, "rope_length_m": None, "abseils": {}}
    prot = G.propose_protection(TEXT)
    assert any("relais sur deux spits" in s for s in prot["belays"]) and any("équipée" in s for s in prot["style"])


def test_marked_parts_of_the_owners_text_are_kept_only_when_the_page_shows_them():
    html = "<strong>Approach</strong>: Park at the tin mine and follow the path to the sea for ten minutes.<strong>Descent</strong>: Walk off the top along the path back to the parking."
    page = "Approach: Park at the tin mine and follow the path to the sea for ten minutes. Descent: Walk off the top along the path back to the parking."
    s = G.marked_sections(html, page)
    assert s["approach"].startswith("Park at the tin mine") and s["descent"].startswith("Walk off the top")
    assert G.marked_sections(html, "another page entirely") == {}


def test_only_a_confirmed_label_puts_numbers_in_the_gold():
    f = {"route": "Voie Test", "sections": G.heading_sections(TEXT) | {}, "approach_time": None, "proposed": {}}
    e = G.expected("descent", f, TEXT, None)
    assert e["stated"] is True and not e["validated"] and e["abseil_count"] is None        # the proposal is NOT gold
    lab = {"descent": {"confirmed": True, "stated": True, "abseil_count": 3, "rope_length_m": 60, "abseils": {"1": 30, "2": 30, "3": 30}}}
    e = G.expected("descent", f, TEXT, lab)
    assert e["validated"] and e["abseil_count"] == 3 and e["abseils"]["3"] == 30
    p = G.expected("protection", f, TEXT, {"protection": {"confirmed": True, "belays": ["relais sur deux spits avec chaîne"]}})
    assert p["gear_section"] == "12 dégaines, jeu de friends." and p["statements"] is None and not p["validated"]   # the old free form is not used
    p = G.expected("protection", f, TEXT, {"protection": {"confirmed": True, "by": "human", "format": 2, "belays": ["relais sur deux spits avec chaîne"]}})
    assert p["validated"] and p["statements"] == {"style": [], "fixed_gear": [], "belays": ["relais sur deux spits avec chaîne"]}
    assert G.expected("protection", f, TEXT, None)["statements"] is None


def test_sheet_saves_clean_labels(tmp_path, monkeypatch):
    monkeypatch.setenv("RESEARCH_DATA_DIR", str(tmp_path))
    G.save({"id": "c2c-1-fr", "descent": {"stated": True, "abseil_count": "3", "rope_length_m": "", "abseils": {"1": "30", "2": "x"}, "confirmed": True},
            "approach": {"stated": "maybe", "confirmed": True}, "protection": {"belays": [" relais sur spits ", ""], "confirmed": False}, "note": "ok"})
    lab = store.read_json(G.LABELS)["c2c-1-fr"]
    assert lab["descent"] == {"stated": True, "abseil_count": 3, "rope_length_m": None, "abseils": {"1": 30}, "points": [], "confirmed": True}
    assert lab["approach"] == {"stated": None, "points": [], "confirmed": True} and lab["protection"]["belays"] == ["relais sur spits"]
    G.save({"id": "c2c-2-fr", "approach": {"points": ["46.6189, 12.3027", "north of the hut"], "confirmed": True}})
    assert store.read_json(G.LABELS)["c2c-2-fr"]["approach"]["points"] == ["46.6189, 12.3027"]
    with pytest.raises(ValueError):
        G.save({"descent": {}})


def scorer(topic):
    a = agents.load(topic)
    spec = importlib.util.spec_from_file_location(f"{topic}_scorer_t", a["dir"] / "scorer.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m.score


def fld(value, quote):
    return {"value": value, "as_written": str(value), "evidence": [{"capture": "c", "quote": quote}]}


def rec(**kw):
    return {"records": [{"name": {"value": "Voie Test"}, **kw}]}


SEC = "En 3 rappels de 30 m dans la voie. Corde de 60 m nécessaire."
DESC = {"methods": [{**fld("En 3 rappels", "En 3 rappels de 30 m"), "tag": None}], "stations": [], "text": fld(SEC, SEC), "steps": [],
        "abseil_count": fld(3, "En 3 rappels de 30 m"), "abseils": [], "rope_length": fld({"value": 60, "unit": "m"}, "Corde de 60 m"),
        "pictures": [], "map_features": []}


def test_descent_scorer_section_and_validated_numbers():
    s = scorer("descent")
    gold = {"route": "Voie Test", "stated": True, "section": SEC, "validated": False}
    m = s(gold, rec(descent=DESC))
    assert m["found"] == 1.0 and m["in_section"] == 1.0 and not m["hard_fail"] and "numbers" not in m
    assert s(gold, rec(descent=None))["found"] == 0.0
    outside = json.loads(json.dumps(DESC))
    outside["text"] = fld("Du parking du col", "Du parking du col, suivre le sentier.")           # quoted from the approach
    assert s(gold, rec(descent=outside))["in_section"] < 1.0
    assert s({"route": "Voie Test", "stated": False, "section": None, "validated": False}, rec(descent=DESC))["nothing_when_none"] == 0.0
    assert "nothing_when_none" not in s({"route": "Voie Test", "stated": None, "section": None, "validated": False}, rec(descent=DESC))
    ok = dict(gold, validated=True, abseil_count=3, rope_length_m=60, abseils={})
    m = s(ok, rec(descent=DESC))
    assert m["numbers"] == 1.0 and m["no_invented"] == 1.0 and not m["hard_fail"]
    wrong = dict(ok, rope_length_m=50)                                                            # the page says 50, the agent 60
    m = s(wrong, rec(descent=DESC))
    assert m["numbers"] == 0.5 and m["hard_fail"]
    none = dict(gold, validated=True, abseil_count=None, rope_length_m=None, abseils={})
    m = s(none, rec(descent=DESC))
    assert m["no_invented"] == 0.0 and m["hard_fail"]                                             # numbers the person says are not stated


def test_approach_and_protection_scorers():
    a = scorer("approach")
    app = {"text": fld("Du parking du col, suivre le sentier.", "Du parking du col, suivre le sentier."), "time": fld("30 minutes", "Approche 30 minutes"),
           "steps": [], "pictures": [], "map_features": []}
    gold = {"route": "Voie Test", "stated": True, "section": "Du parking du col, suivre le sentier.", "time": "30min", "validated": False}
    m = a(gold, rec(approach=app))
    assert m["found"] == 1.0 and m["in_section"] == 1.0 and m["time"] == 1.0     # the time stands in a fact box: not held to the section
    elsewhere = dict(app, steps=[fld("Descendre par le couloir.", "Descendre par le couloir.")])
    assert a(gold, rec(approach=elsewhere))["in_section"] == 0.5                  # prose from outside the section still counts against it
    assert a(dict(gold, time="45min"), rec(approach=app))["time"] == 0.0
    # the page prints the section's own label in the same paragraph: still inside the section
    labelled = dict(app, text=fld("Approche : Du parking du col, suivre le sentier.", "Approche : Du parking du col, suivre le sentier."))
    assert a(gold, rec(approach=labelled))["in_section"] == 1.0
    # a label in front of a passage that is not the section's beginning, or of words from elsewhere, is not
    two = dict(gold, section="Du parking du col, suivre le sentier. Puis monter au pied de la face.")
    assert a(two, rec(approach=dict(app, text=fld("x", "Descente: Puis monter au pied de la face."))))["in_section"] == 0.0
    assert a(gold, rec(approach=dict(app, text=fld("x", "Approche : Descendre par le couloir."))))["in_section"] == 0.0
    p = scorer("protection")
    prot = {"style": [], "fixed_gear": [], "belays": [{**fld("relais sur deux spits avec chaîne", "relais sur deux spits avec chaîne"), "tags": []}]}
    g = {"route": "Voie Test", "gear_stated": True, "gear_section": "12 dégaines, jeu de friends.", "validated": True,
         "statements": {"style": ["Voie entièrement équipée."], "fixed_gear": [], "belays": ["relais sur deux spits avec chaîne"]}}
    m = p(g, rec(gear=fld("12 dégaines, jeu de friends.", "12 dégaines, jeu de friends."), protection=prot))
    assert m["gear_found"] == 1.0 and m["gear_in_section"] == 1.0 and not m["hard_fail"]
    assert m["statements"] == 0.5 and m["no_invented"] == 1.0        # belays answered, style missed; fixed gear rightly left empty
    empty = dict(g, statements={"style": [], "fixed_gear": [], "belays": []})
    m = p(empty, rec(gear=None, protection=prot))
    assert abs(m["no_invented"] - 2 / 3) < 1e-9 and m["hard_fail"] and m["gear_found"] == 0.0     # a belay the page does not describe
    assert "statements" not in p(dict(g, validated=False, statements=None), rec(protection=prot))


def test_only_a_person_can_say_a_page_has_no_approach():
    f = {"route": "Voie", "sections": {"approach": None, "descent": None, "gear": None}, "approach_time": None, "proposed": {}}
    text = "From the hut cross the glacier to the foot of the gully."            # an approach, with none of the usual words
    assert G.expected("approach", f, text, None)["stated"] is None               # not judged
    assert G.expected("approach", f, text, {"approach": {"confirmed": True, "stated": False}})["stated"] is False
    assert G.expected("descent", f, "Belle voie en dalle.", None)["stated"] is False


def test_coordinates_belong_to_approach_and_descent_and_an_invented_one_is_a_hard_fail():
    text = "Park at the tin mine. [map](https://x.example/map/?loc=50.175784,-5.620379) Descent: walk off."
    assert G.numbers_in_text(text) == [-5.620379, 50.175784] and G.numbers_in_text("pitch 4 is 45.5 m") == []
    assert G.point_of("50.175784, -5.620379") == [50.175784, -5.620379] and G.point_of("north of the hut") is None
    feature = lambda lat, lng: {"map_features": [{"kind": "parking", "label": "p", "geometry": {"type": "Point", "coordinates": [lng, lat]},  # noqa: E731
                                                  "evidence": [{"capture": "c", "quote": "loc=50.175784,-5.620379"}]}]}
    a = scorer("approach")
    gold = {"route": "Voie Test", "stated": None, "section": None, "time": None, "validated": False,
            "numbers_in_text": G.numbers_in_text(text), "points": [[50.175784, -5.620379]]}
    m = a(gold, rec(approach=feature(50.175784, -5.620379)))
    assert m["coordinates_backed"] == 1.0 and m["coordinates_found"] == 1.0 and not m["hard_fail"]
    m = a(gold, rec(approach=feature(50.2, -5.6)))
    assert m["coordinates_backed"] == 0.0 and m["coordinates_found"] == 0.0 and m["hard_fail"]        # not a number the page shows
    assert a(gold, rec(approach=None))["coordinates_found"] == 0.0
    d = scorer("descent")
    desc = dict(DESC, map_features=[feature(46.0, 12.0)["map_features"][0]])
    m = d({"route": "Voie Test", "stated": True, "section": SEC, "validated": False, "numbers_in_text": []}, rec(descent=desc))
    assert m["coordinates_backed"] == 0.0 and m["hard_fail"]
    f = {"route": "Voie", "sections": {"approach": None, "descent": None, "gear": None}, "approach_time": None, "proposed": {},
         "site_point": [50.175784, -5.620379], "numbers_in_text": G.numbers_in_text(text)}
    assert G.expected("approach", f, text, None)["points"] == [[50.175784, -5.620379]]                 # the site's own point
    assert G.expected("approach", f, text, {"approach": {"confirmed": True, "points": []}})["points"] == []   # a person: none stated
    assert G.expected("descent", f, text, None)["points"] is None


def reader(**over):
    r = {"descent": {"stated": "yes", "abseil_count": 3, "rope_length_m": 60, "abseils": [], "sure": True, "why": ""},
         "approach": {"stated": "yes", "sure": True, "why": ""},
         "protection": {"style": ["Voie entièrement équipée."], "fixed_gear": [], "belays": ["relais sur deux spits avec chaîne"], "sure": True, "why": ""}}
    for k, v in over.items():
        r[k] = {**r[k], **v}
    return r


def card():
    return {"id": "c2c-9-fr", "source": "camptocamp", "route": "Voie Test", "text": TEXT, "sections": G.heading_sections(TEXT),
            "coordinates_on_page": 0, "approach": {"points": []}}


def test_a_topic_is_accepted_without_a_person_only_when_the_reader_is_sure_and_code_agrees():
    t = G.triage(card(), reader())
    assert t["descent"]["sure"] and t["descent"]["label"]["abseil_count"] == 3 and t["descent"]["label"]["rope_length_m"] == 60
    assert t["approach"]["sure"] and t["protection"]["sure"] and t["protection"]["label"]["belays"] == ["relais sur deux spits avec chaîne"]
    # a rope length that is not written in the descent section
    assert "50 m is not written" in G.triage(card(), reader(descent={"rope_length_m": 50}))["descent"]["why"]
    # the pattern and the reader read different counts
    assert "pattern reads 3 abseils" in G.triage(card(), reader(descent={"abseil_count": 4}))["descent"]["why"]
    # the reader itself is not sure
    assert not G.triage(card(), reader(descent={"sure": False, "why": "two ways down are given"}))["descent"]["sure"]
    # a protection statement that is not on the page word for word
    t = G.triage(card(), reader(protection={"belays": ["belays on bolts"]}))
    assert not t["protection"]["sure"] and t["protection"]["label"]["belays"] == []
    # a choice in a section with numbers always goes to a person
    c = card()
    c["sections"]["descent"] = "En 2 rappels, ou en un rappel de 50 m."
    assert "choice" in G.triage(c, reader(descent={"abseil_count": None, "rope_length_m": None, "abseils": [50]}))["descent"]["why"]
    assert not any(v["sure"] for v in G.triage(card(), None).values())


def test_second_pass_keeps_a_persons_labels_accepts_the_sure_and_queues_the_rest(tmp_path, monkeypatch):
    monkeypatch.setenv("RESEARCH_DATA_DIR", str(tmp_path))
    a, b = card(), {**card(), "id": "c2c-10-fr"}
    for c in (a, b):
        c.update(descent={"confirmed": False}, approach={"confirmed": False, "points": []}, protection={"confirmed": False})
    monkeypatch.setattr(G, "cards", lambda english=True: [dict(a), dict(b)])
    G.save({"id": "c2c-9-fr", "descent": {"stated": True, "abseil_count": 3, "confirmed": True, "touched": True}})
    replies = {"c2c-9-fr": reader(), "c2c-10-fr": reader(descent={"sure": False, "why": "two ways down"})}
    seen = []

    def call(prompt, model, tools):
        seen.append(model)
        return json.dumps(replies["c2c-10-fr" if len(seen) > 1 else "c2c-9-fr"])
    r = G.second_pass(call=call)
    assert seen == ["sonnet", "sonnet"] and r["counts"]["descent"] == {"accepted": 0, "needs_you": 1, "audit": 0, "human": 1}
    labels = store.read_json(G.LABELS)
    assert labels["c2c-9-fr"]["descent"]["by"] == "human" and labels["c2c-9-fr"]["descent"]["abseil_count"] == 3     # a person's label is never overwritten
    assert labels["c2c-9-fr"]["approach"]["by"] == "second reader" and labels["c2c-9-fr"]["approach"]["confirmed"]
    assert labels["c2c-10-fr"]["descent"]["confirmed"] is False and labels["c2c-10-fr"]["descent"]["needs_you"] == "two ways down"
    assert "protection" not in labels["c2c-10-fr"]                                          # protection is never accepted by the pass
    G.second_pass(call=lambda *x: (_ for _ in ()).throw(AssertionError("cached")))                                   # resumable
    f = {"route": "Voie Test", "sections": G.heading_sections(TEXT), "approach_time": None, "proposed": {}, "numbers_in_text": []}
    assert G.expected("descent", f, TEXT, labels["c2c-10-fr"])["validated"] is False                                # queued, not gold
    assert G.expected("descent", f, TEXT, labels["c2c-9-fr"])["validated_by"] == "human"


def test_a_descent_section_with_no_figure_needs_no_person_and_an_approach_heading_settles_it():
    c = card()
    c["sections"]["descent"] = "In doppia lungo la via."
    t = G.triage(c, reader(descent={"abseil_count": None, "rope_length_m": None, "abseils": [], "sure": False, "why": "no numbers"}))
    assert t["descent"]["sure"] and t["descent"]["label"]["abseil_count"] is None and t["descent"]["label"]["stated"] is True
    c["sections"]["descent"] = "Un rappel de 50 m."                                     # a figure: an unsure reader goes to a person
    assert not G.triage(c, reader(descent={"abseil_count": None, "rope_length_m": None, "abseils": [], "sure": False, "why": "?"}))["descent"]["sure"]
    t = G.triage(card(), reader(approach={"stated": "no", "sure": False, "why": "?"}))
    assert t["approach"]["sure"] and t["approach"]["label"]["stated"] is True          # the page has an approach heading
    c2 = card()
    c2["sections"]["approach"] = None
    assert G.triage(c2, reader(approach={"stated": "yes", "sure": True, "why": ""}))["approach"]["label"]["stated"] is None   # not judged
    assert G.triage(c2, reader(approach={"stated": "no", "sure": True, "why": ""}))["approach"]["label"]["stated"] is False


def test_protection_is_asked_as_three_questions_on_a_calibration_set_first(tmp_path, monkeypatch):
    monkeypatch.setenv("RESEARCH_DATA_DIR", str(tmp_path))
    pages = [{**card(), "id": f"c2c-{n}-fr", "half": "tuning", "descent": {"confirmed": False}, "approach": {"confirmed": False, "points": []},
              "protection": {"confirmed": False}} for n in (1, 2)]
    monkeypatch.setattr(G, "cards", lambda english=True: [dict(p) for p in pages])
    monkeypatch.setattr(G, "CALIBRATION", 1)
    reply = json.dumps({"belays": ["relais sur deux spits avec chaîne", "belays are bolted"], "fixed_gear": [], "style": ["Voie entièrement équipée."]})
    r = G.protection_calibration(call=lambda p, m, t: reply)
    assert r == {"pages": 1, "prefilled": 1, "stopped": None}
    labels = store.read_json(G.LABELS)
    (pid,) = labels
    lab = labels[pid]["protection"]
    assert lab["belays"] == ["relais sur deux spits avec chaîne"]             # only what is word for word on the page
    assert lab["format"] == 2 and not lab["confirmed"] and "calibration" in lab["needs_you"]
    assert G.protection_agreement()["pages"] == 0                              # nothing a person answered yet
    G.save({"id": pid, "protection": {**lab, "belays": ["relais sur deux spits"], "style": [], "confirmed": True, "touched": True}})
    a = G.protection_agreement()
    assert a["pages"] == 1 and a["questions"]["belays"] == {"same": 1, "different": 0}
    assert a["questions"]["style"] == {"same": 0, "different": 1} and a["questions"]["fixed_gear"] == {"same": 1, "different": 0}
    assert store.read_json(G.LABELS)[pid]["protection"]["format"] == 2 and store.read_json(G.LABELS)[pid]["protection"]["by"] == "human"


def test_second_pass_never_writes_back_a_stale_copy_of_the_labels(tmp_path, monkeypatch):
    """A person saves a label while the second reader is reading: the save must survive."""
    monkeypatch.setenv("RESEARCH_DATA_DIR", str(tmp_path))
    a = {**card(), "descent": {"confirmed": False}, "approach": {"confirmed": False, "points": []}, "protection": {"confirmed": False}}
    monkeypatch.setattr(G, "cards", lambda english=True: [dict(a)])

    def call(prompt, model, tools):            # while the reader "reads", the person saves another page and this page's protection
        G.save({"id": "c2c-77-fr", "descent": {"stated": True, "abseil_count": 2, "confirmed": True, "touched": True}})
        G.save({"id": "c2c-9-fr", "protection": {"belays": ["relais sur deux spits"], "format": 2, "confirmed": True, "touched": True}})
        return json.dumps(reader())
    G.second_pass(call=call)
    labels = store.read_json(G.LABELS)
    assert labels["c2c-77-fr"]["descent"]["abseil_count"] == 2                      # the other page's label is still there
    assert labels["c2c-9-fr"]["protection"]["belays"] == ["relais sur deux spits"]   # and this page's protection answer
    assert labels["c2c-9-fr"]["descent"]["by"] == "second reader"


def test_a_page_with_no_descent_section_and_no_number_is_left_not_judged_and_asks_nobody():
    c = card()
    c["sections"]["descent"] = None
    t = G.triage(c, reader(descent={"stated": "yes", "abseil_count": None, "rope_length_m": None, "abseils": [], "sure": False, "why": "in prose"}))
    assert t["descent"] == {"sure": False, "why": "", "label": None}
    c["sections"]["descent"] = "Descente à pied en 45 min par le sentier."            # a walking time is not an abseil figure
    assert G.triage(c, reader(descent={"abseil_count": None, "rope_length_m": None, "abseils": [], "sure": False, "why": "?"}))["descent"]["sure"]


def test_a_point_stored_the_wrong_way_round_is_not_found():
    a = scorer("approach")
    def app(coords, order=None):
        mf = {"kind": "other", "label": None, "geometry": {"type": "Point", "coordinates": coords},
              "evidence": [{"capture": "c", "quote": "place/44.961162,6.243941"}], **({"order": order} if order else {})}
        return {"text": None, "time": None, "steps": [], "pictures": [], "map_features": [mf]}
    gold = {"route": "Voie Test", "stated": None, "section": None, "time": None, "validated": True,
            "numbers_in_text": [44.961162, 6.243941], "points": [[44.961162, 6.243941]]}
    assert a(gold, rec(approach=app([6.243941, 44.961162], "lon_lat")))["coordinates_found"] == 1.0
    assert a(gold, rec(approach=app([44.961162, 6.243941], "lon_lat")))["coordinates_found"] == 0.0     # another place
    assert a(gold, rec(approach=app([44.961162, 6.243941], "not_known")))["coordinates_found"] == 1.0   # honest: both numbers, order for a person
    assert a(gold, rec(approach=app([44.961162, 6.243941])))["coordinates_found"] == 1.0                 # a record older than the rule


# --- candidate pages of further sites: multilargo and enlavertical (invented pages) ----------

ML = """Title: Vía Prueba (6a)
URL: https://multilargo.com/via/prueba

[Zonas](https://multilargo.com/zonas) / [Monte Falso](https://multilargo.com/zona/monte-falso) / [Cara Norte](https://multilargo.com/sector/monte-falso-cara-norte) / Vía Prueba

# Vía Prueba
6a 120 m 4 L

## Descripción
Diedro evidente hasta la cumbre.

## Logística
Aproximación
25 min (del sector)

Rápeles
3 rápeles

Cuerda
60 m doble

## Accesos
Cómo llegar (de la zona [Monte Falso](https://multilargo.com/zona/monte-falso))
Por la carretera del valle hasta la ermita.

Aproximación
Senda marcada con hitos hasta el pie. 25 minutos.

Descenso
⬇️ Rápel 3 rápeles 🪢 2×60 m
Por la línea de la vía vecina, tres rápeles de 40 m.

## Fotos y croquis
Aún no hay fotos.

## Ficha
Grado (guía)
6a

Material
12 cintas y friends medianos.

Cuerda
Cuerdas de 60 m para los rápeles

## Sol y sombra
☀️ Sureste
7 h

## Croquis original
"""
EV = """Title: vÃ­a Prueba (V+)

## VÃ­a: Europa / [Monte Falso](https://www.enlavertical.com/escuelas/view/9) / [Central](https://www.enlavertical.com/sectors/view/77) / Prueba

# Prueba (V+)

L1: 30m (V+)

Placa fácil.

Grado

V+

OrientaciÃ³n

Sudoeste

Longitud

Equipamiento

Dos parabolts.

Descenso

Andando por el collado.

Material necesario

Juego de friends.

ReseÃ±ado por

[Ana](/users/view/1)
"""


def test_multilargo_sections_are_the_sites_own_rows():
    f = G.candidate_facts("multilargo", ML)
    s = f["sections"]
    assert f["route"] == "Vía Prueba" and f["approach_time"] == "25 min"
    assert "ermita" in s["approach"] and "Senda marcada" in s["approach"] and "rápeles" not in s["approach"]
    assert s["descent"].startswith("⬇️ Rápel 3 rápeles") and "Cuerdas de 60 m para los rápeles" in s["descent"]
    assert "60 m doble" not in s["descent"]             # the rope box is not the descent's rope: it may be for climbing
    assert s["gear"] == "12 cintas y friends medianos.\n\nCuerda\nCuerdas de 60 m para los rápeles"
    assert f["proposed"]["descent"]["abseil_count"] == 3
    e = G.expected("descent", f, ML, None)
    assert e["stated"] is True and not e["validated"] and e["abseil_count"] is None      # the site's box is a proposal, never gold


def test_multilargo_leaves_out_what_is_arguable():
    sec = lambda t: G.candidate_facts("multilargo", t)["sections"]                          # noqa: E731
    alone = ML.replace("Por la línea de la vía vecina, tres rápeles de 40 m.\n", "")
    assert sec(alone)["descent"] is None                                                   # an icon is no passage
    assert sec(ML.replace("Por la línea de la vía vecina, tres rápeles de 40 m.", "No publicar descenso operativo."))["descent"] is None
    assert sec(ML.replace("hasta la cumbre.", "hasta la cumbre. Se baja andando."))["descent"] is None   # told in two places
    assert sec(ML.replace("Aproximación\nSenda marcada con hitos hasta el pie. 25 minutos.\n", ""))["approach"] is None
    assert G.candidate_facts("multilargo", ML.replace("pie. 25 minutos", "pie. 40 minutos"))["approach_time"] is None
    long = G.candidate_facts("multilargo", ML.replace("3 rápeles 🪢 2×60 m\nPor la línea de la vía vecina, tres rápeles de 40 m.", "🪢 70 m\nRapelable con cuerda de 70 m."))
    assert long["proposed"]["descent"]["abseil_count"] is None and long["proposed"]["descent"]["rope_length_m"] == 70


def test_enlavertical_rows_and_no_approach():
    f = G.candidate_facts("enlavertical", EV)
    assert f["route"] == "Prueba" and f["sections"] == {"approach": None, "descent": "Andando por el collado.", "gear": "Juego de friends."}
    assert G.place_of("enlavertical", EV) == "/sectors/view/77"
    assert G.place_of("multilargo", ML) == "https://multilargo.com/sector/monte-falso-cara-norte"


def test_site_aspect_is_a_whole_word_of_the_sites_own_field():
    from research.agents.conditions.gold import aspect_of_site
    assert aspect_of_site("multilargo", ML) == (["SE"], "☀️ Sureste")
    assert aspect_of_site("multilargo", ML.replace("☀️ Sureste", "🌤️ Oeste · sol de tarde"))[0] == ["W"]
    assert aspect_of_site("multilargo", ML.replace("☀️ Sureste", "Orientación sin datos: complétala")) is None
    assert aspect_of_site("enlavertical", EV) == (["SW"], "Sudoeste")
    assert aspect_of_site("camptocamp", EV) is None


def test_candidates_skip_gold_pages_integration_places_and_repeated_sections(tmp_path, monkeypatch):
    import hashlib
    monkeypatch.setenv("RESEARCH_DATA_DIR", str(tmp_path / "data"))
    raw = tmp_path / "raw" / "multilargo_com"
    raw.mkdir(parents=True)

    def page(slug, name, place="Monte Falso"):
        url = f"https://multilargo.com/via/{slug}"
        rows = "".join(f"<p>{x}</p>" for x in (
            f'<a href="https://multilargo.com/zonas">Zonas</a> / <a href="https://multilargo.com/zona/x">{place}</a> / {name}',))
        html = (f'<html><head><title>{name}</title><link rel="canonical" href="{url}"/></head><body>{rows}<h1>{name}</h1><h2>Accesos</h2><dl>'
                "<div><dt>Descenso</dt><dd><p>⬇️ Rápel</p><p>Por la línea de la vecina hasta el suelo.</p></dd></div></dl><h2>Fotos</h2></body></html>")
        (raw / (hashlib.sha256(url.encode()).hexdigest()[:24] + ".html")).write_text(html)
        return url
    page("uno", "Uno"), page("dos", "Dos"), page("tres", "Tres", place="Sella")
    gold = page("cuatro", "Cuatro")
    linked = page("cinco", "Cinco")
    store.write_bytes("_gold/routes/items.jsonl", json.dumps({"input": {"url": gold, "links": [{"url": linked}]}}).encode())
    rows, rep = G.candidates(tmp_path / "raw")
    r = rep["multilargo"]
    assert r["already_gold"] == 1 and r["integration_place"] == 1 and r["with"] == {"descent": 3} and r["distinct"] == {"descent": 1}
    assert len(rows) == 1 and rows[0]["topic"] == "descent" and rows[0]["source"] == "multilargo" and "half" not in rows[0]


def test_adopt_keeps_a_wall_on_one_half_and_a_read_wall_out_of_the_held_back_half(tmp_path, monkeypatch):
    monkeypatch.setenv("RESEARCH_DATA_DIR", str(tmp_path))
    from research.agents import gold_topics as G
    rows = [{"id": f"multilargo-{w}{n}", "source": "multilargo", "kind": "database", "domain": "x.example", "group": f"wall-{w}",
             "topic": t, "input": {"text": "invented"}, "expected": {"route": "Invented"}}
            for w in "abcdefgh" for n in range(6) for t in ("descent", "conditions")]
    G.adopt(rows, {"multilargo-a0", "multilargo-c3"})
    got, split = G.second_site("descent")
    walls = {h: {i.split("-")[1][0] for i in ids} for h, ids in split.items()}
    assert not walls["dev"] & walls["test"] and {"a", "c"} == walls["dev"]
    assert max(sum(1 for i in ids if i.startswith(f"multilargo-{w}")) for ids in split.values() for w in "abcdefgh") == G.PER_WALL
    assert {r["id"] for r in got} == set(split["dev"] + split["test"]) and "group" not in got[0]


def test_a_map_link_pair_is_a_coordinate_with_few_decimals_and_a_bare_number_is_not():
    from research.agents import gold_topics as G
    assert G.numbers_in_text("[Mapa](https://maps.example/search/?api=1&query=38.625,-0.175)") == [-0.175, 38.625]
    assert G.numbers_in_text("a 38.625 m wall, 2.5 km") == []
