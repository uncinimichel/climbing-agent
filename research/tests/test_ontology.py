"""The public vocabulary page is printed from the code and may never differ from it."""
from research import climbtypes as C
from research import grades as G
from research import ontology
from research.stages import extract as X


def test_the_committed_page_is_exactly_what_the_code_prints():
    assert ontology.PAGE.read_text(encoding="utf-8") == ontology.markdown(), \
        "the vocabulary changed: run `python -m research.ontology` and commit the page"


def test_every_code_and_every_word_is_on_the_page():
    page = ontology.markdown()
    for table in (C.KINDS, C.PROPOSED, C.FORMS):
        for code, (what, names) in table.items():
            assert f"`{code}`" in page and what in page
            assert all(n in page for n in names), code
    for table in (C.ROCKS, C.PROPOSED_ROCKS):
        for code, names in table.items():
            assert f"`{code}`" in page and all(n in page for n in names), code
    for w in C.RACK_WORDS + C.FIXED_WORDS + C.PARTLY_WORDS:
        assert w in page
    for scale, (pattern, what) in G.SCALES.items():
        assert f"`{scale}`" in page and pattern in page and what in page
    for part in list(G.PART_NOTES) + ["unassigned"]:
        assert f"`{part}`" in page
    for system, symbols in G.ladder()["free"].items():
        assert f"`{system}`" in page
        assert all(f" {s} " in page for s in symbols), system
    for key in X.HEIGHT_KEYS:
        assert f"`{key}`" in page
    for tag, patterns in X.METHOD_KEYWORDS.items():
        assert f"`{tag}`" in page and all(p in page for p in patterns)
    for tag, names in X.PROTECTION_WORDS.items():
        assert f"`{tag}`" in page and all(n in page for n in names)


def test_no_table_row_is_broken_by_a_pipe_in_a_value():
    lines, head = ontology.markdown().splitlines(), None
    for i, line in enumerate(lines):
        if line.startswith("|---"):
            head = lines[i - 1].count("|")
        elif line.startswith("| ") and head and not lines[i + 1].startswith("|---") if i + 1 < len(lines) else False:
            assert line.count("|") == head, line[:80]
        elif not line.startswith("|"):
            head = None
