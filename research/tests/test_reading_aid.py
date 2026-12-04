"""English reading aids for the labelling sheets: cached, beside the original, with a
warning when a number or grade did not survive the translation."""
from research.agents import gold_topics as G
from research.agents import reading_aid as aid

FR = "En 3 rappels de 30 m dans la voie. Corde de 60 m nécessaire pour la descente depuis le relais."


def test_language_is_told_by_common_words_and_english_and_italian_are_left_alone():
    assert aid.language_of(FR) == "fr" and aid.language_of("Von der Hütte auf dem Weg zum Einstieg, mit dem Seil über den Grat.") == "de"
    assert aid.language_of("From the top of the route walk down the path to the car park.") == "en"
    assert aid.language_of("6a 120 m") is None and aid.SKIP == ("en", "it")


def test_fill_caches_translations_and_flags_a_lost_number(tmp_path, monkeypatch):
    monkeypatch.setenv("RESEARCH_DATA_DIR", str(tmp_path))
    calls = []

    def fake(language, fields):
        calls.append([f["id"] for f in fields])
        return {f["id"]: ("In 3 abseils of 30 m on the route. A rope is needed for the descent from the belay."
                          if "rappels" in f["text"] else "Walk down.") for f in fields}
    assert aid.fill([FR, "Descendre à pied.", FR], "fr", translate=fake) == 2 and len(calls) == 1      # one batch, no repeats
    got = aid.get(FR)
    assert got["english"].startswith("In 3 abseils") and got["missing"] == ["60"]                     # the rope length was lost
    assert aid.get("Descendre à pied.")["missing"] == [] and aid.get("never seen") is None
    assert aid.fill([FR], "fr", translate=lambda *a: (_ for _ in ()).throw(AssertionError("cached"))) == 0


def test_long_text_is_cut_at_paragraphs():
    text = "\n\n".join(["mot " * 200] * 6)
    parts = aid.chunks(text, size=1500)
    assert len(parts) > 3 and all(len(p) <= 1500 for p in parts) and "".join(parts) == text


def test_sheet_card_carries_english_beside_the_original(tmp_path, monkeypatch):
    monkeypatch.setenv("RESEARCH_DATA_DIR", str(tmp_path))
    card = {"id": "c2c-1-fr", "text": FR, "sections": {"descent": FR, "approach": None, "gear": None},
            "protection": {"style": [], "fixed_gear": [], "belays": ["relais sur deux spits"]}}
    assert G.language_of(card) == "fr" and FR in G.passages_of(card) and "relais sur deux spits" in G.passages_of(card)
    aid.fill(G.passages_of(card), "fr", translate=lambda lang, fs: {f["id"]: "EN " + f["text"][:10] for f in fs})
    got = G.with_english(dict(card), aid._load())
    assert got["sections"]["descent"] == FR                                       # the original is untouched
    assert got["english"]["sections"]["descent"]["english"].startswith("EN ") and got["english"]["sections"]["approach"] is None
    assert got["english"]["statements"]["relais sur deux spits"].startswith("EN ") and got["english"]["text"].startswith("EN ")
    assert G.with_english({**card, "id": "c2c-1-it"}, {})["english"] is None      # Italian: not translated
