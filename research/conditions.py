"""When a route is good to climb and what threatens it, as sites say it. Mechanics, no model.

A page says which way a route faces, when it is in the sun, whether the wind reaches it,
whether the sea or seeping water gets in the way, which months are best and what is
dangerous on it, all in its own words. The record keeps those words under seven
questions (PARTS), and beside them any warning the page gives about the whole route. This catalogue only attaches TAGS to them, by keyword, so records can
be compared and filtered: a compass code to an aspect, the data dictionary's `sun_window`
code to a sun statement, the dictionary's `hazard` code to a hazard. A tag is never a
claim: words the catalogue does not know stay untagged, and nothing here decides a
condition from the area, the season or another route.

    aspects_of(words, language)   compass codes the words name: ["SE", "S"]
    suns_of(words)                sun_window codes: ["morning"]
    hazards_of(words)             hazard codes: ["loose", "rockfall"]
    tags(part, words, language)   the tags for one statement of one question

Codes are the project's data dictionary (knowledge/data/taxonomy-values.json, families
`sun_window` and `hazard`; the compass points are the dictionary's `face`). A test fails
when a code here is not in the dictionary.
"""
from __future__ import annotations

import re
import unicodedata

# the seven questions a record's `conditions` section answers, each in the page's words
PARTS = {
    "aspect": "which way the route or wall faces",
    "sun": "when the route is in the sun or in the shade",
    "wind": "whether the route is exposed to the wind or sheltered from it",
    "tide": "whether the sea or the tide affects the approach, the base or the route",
    "seepage": "whether the route stays wet, seeps or dries slowly after rain",
    "season": "the months or season the page recommends, or says to avoid",
    "hazards": "dangers the page names: loose or polished rock, stonefall, vegetation, birds, snow and ice dangers",
    "warnings": "a warning the page gives about the whole route: advice not to climb it, or that it is dangerous",
}

# compass code -> words that name it (English, French, Italian, German, Spanish), accents folded.
# Two-word points come first so "sud-est" is never read as south and east.
ASPECTS: dict[str, tuple[str, ...]] = {
    "NE": ("northeast", "north east", "north eastern", "nord est", "nordest", "nordost", "noreste", "nordeste", "nord oriental"),
    "NW": ("northwest", "north west", "north western", "nord ouest", "nord ovest", "nordovest", "nordwest", "noroeste"),
    "SE": ("southeast", "south east", "south eastern", "sud est", "sudest", "sudost", "sureste", "sudeste"),
    "SW": ("southwest", "south west", "south western", "sud ouest", "sud ovest", "sudovest", "sudwest", "suroeste",
           "sudoeste"),
    "N": ("north", "northern", "north facing", "nord", "norte", "nordseite", "nordwand"),
    "S": ("south", "southern", "south facing", "sud", "sudseite", "sudwand"),
    "E": ("east", "eastern", "east facing", "ost", "ostseite", "ostwand"),
    "W": ("west", "western", "west facing", "ouest", "ovest", "oeste", "westseite", "westwand"),
}
# "est" is also "is" in French, "este" is "this" in Spanish and the Spanish "sur" (south) is
# "on" in French: they name a compass point only right after one of these words ("face
# est", "cara este", "plein est", "cara sur")
AMBIGUOUS = {"est": "E", "este": "E", "sur": "S"}
CUES = ("face", "versant", "orientation", "exposition", "plein", "paroi", "cara", "orientacion", "pared", "vertiente",
             "parete", "esposizione", "esposta", "esposto", "versante", "a", "al", "all", "lado")
# compass letters as printed. O, SO and NO mean west in French, Italian and Spanish but
# east in German, so they are read only when the language of the record settles it.
LETTERS = ("NE", "NW", "SE", "SW", "N", "E", "S", "W")
O_IS_WEST = ("fr", "it", "es", "ca", "pt")
O_IS_EAST = ("de",)

# dictionary `sun_window` code -> words
SUN: dict[str, tuple[str, ...]] = {
    "morning": ("morning sun", "sun in the morning", "soleil le matin", "soleil du matin", "sole al mattino",
                "sole la mattina", "morgensonne", "sol de manana", "sol por la manana"),
    "afternoon": ("afternoon sun", "sun in the afternoon", "soleil l'apres midi", "soleil de l'apres midi",
                  "sole al pomeriggio", "sole nel pomeriggio", "nachmittagssonne", "sol de tarde", "sol por la tarde"),
    "all-day": ("sun all day", "all day sun", "soleil toute la journee", "sole tutto il giorno", "ganztagig sonne",
                "den ganzen tag sonne", "sol todo el dia", "sol durante todo el dia"),
    "shade": ("shade", "shady", "in the shade", "ombre", "a l'ombre", "ombra", "all'ombra", "in ombra", "schatten",
              "schattig", "sombra", "a la sombra"),
}

# dictionary `hazard` code -> words. Narrow on purpose.
HAZARDS: dict[str, tuple[str, ...]] = {
    "loose": ("loose", "loose rock", "choss", "chossy", "rocher delite", "roche delitee", "rocher pourri", "rocher peteux",
              "roccia friabile", "friabile", "roccia marcia", "bruchig", "bruchiger fels", "roca suelta", "roca descompuesta",
              "descompuesta", "roca rota"),
    "polished": ("polished", "patine", "patinee", "roccia unta", "levigata", "abgespeckt", "speckig", "pulida", "pulido",
                 "patinada", "lavada"),
    "vegetated": ("vegetated", "vegetation", "vegetazione", "bewachsen", "vegetacion"),
    "grassLedges": ("grass ledges", "grassy ledges", "vires herbeuses", "cenge erbose", "grasbander", "repisas herbosas",
                    "repisas de hierba"),
    "rockfall": ("rockfall", "stonefall", "falling rocks", "chutes de pierres", "chute de pierres", "caduta sassi",
                 "caduta pietre", "caduta di pietre", "steinschlag", "caida de piedras", "desprendimientos"),
    "avalanche": ("avalanche", "avalanches", "valanga", "valanghe", "lawine", "lawinen", "avalancha", "alud", "aludes"),
    "serac": ("serac", "seracs", "seracchi", "seracco"),
    "crevasse": ("crevasse", "crevasses", "crepaccio", "crepacci", "gletscherspalte", "gletscherspalten", "grieta", "grietas"),
    "cornice": ("cornice", "cornices", "corniche", "corniches", "cornici di neve", "wechte", "wechten", "cornisa de nieve"),
    "nesting-birds": ("nesting", "nesting birds", "bird ban", "nidification", "nidificazione", "brutzeit", "vogelschutz",
                      "nidificacion"),
    "seepage": ("seepage", "seeps", "seeping", "suintement", "suintements", "suintante", "colate d'acqua", "sickerwasser",
                "rezuma", "chorreras de agua"),
    "tidal": ("tidal", "tide", "low tide", "high tide", "maree", "maree basse", "maree haute", "marea", "marea bassa",
              "marea alta", "gezeiten", "ebbe", "flut", "marea baja"),
}
# A warning about the whole route (accepted by Michel, 2026-12-07: "Strongly recommend not
# to climb this route. That is something you do not want to miss"). Phrases by which a page
# advises against a route or calls it dangerous. Not a dictionary family: the one tag is
# "warning". Code looks for these in every text of a record (extract.warning_sentences), so a
# warning reaches a person even when the reading agent did not return it. Whether the
# warning is justified is never decided here.
WARNINGS: dict[str, tuple[str, ...]] = {
    "warning": ("not recommended", "not to be recommended", "cannot be recommended", "can't be recommended",
                "recommend not to climb", "not to climb this route", "do not climb", "should not be climbed",
                "best avoided", "to be avoided", "avoid this route", "dangerous route", "very dangerous", "extremely dangerous",
                "death route", "serious accident", "fatal accident", "fatal accidents",
                "deconseille", "deconseillee", "a eviter", "voie dangereuse", "tres dangereux", "tres dangereuse",
                "accident mortel", "accidents mortels",
                "sconsigliata", "sconsigliato", "sconsigliabile", "da evitare", "via pericolosa", "molto pericolosa",
                "molto pericoloso", "incidente mortale", "incidenti mortali",
                "nicht empfohlen", "nicht zu empfehlen", "nicht empfehlenswert", "abzuraten", "zu meiden",
                "lebensgefahrlich", "sehr gefahrlich", "todlicher unfall", "todliche unfalle",
                "no recomendable", "no recomendada", "no se recomienda", "desaconsejada", "desaconsejado",
                "desaconsejable", "via peligrosa", "muy peligrosa", "muy peligroso", "accidente mortal",
                "accidentes mortales"),
}

# dictionary hazard codes this catalogue does not recognise from words: they are set
# elsewhere (an abseil or a traverse from the record's own sections, a boat from access)
NOT_FROM_WORDS = ("abseil", "altitude", "boat", "stormExposed", "traverse")

# Yes or no flags the page states in words (Michel, 2026-12-12: "Everything, you fill the
# rest"). A reading agent returns the flag, whether the page says yes or no, its words and
# the quote. Code keeps a flag only when the quote holds a word this catalogue gives for it:
# the accepted words of HAZARDS, or a word still waiting for a person (PROPOSED_FLAG_WORDS,
# on the words queue). "No" stands only when the quote holds a word of negation. Silence is
# never "no": a flag no page states is simply absent.
FLAGS = ("tidal", "seepage", "polished", "loose", "grassLedges", "traverse", "boat")
# which reading agent states which flag
FLAG_AGENT = {"tidal": "conditions", "seepage": "conditions", "polished": "conditions", "loose": "conditions",
              "grassLedges": "conditions", "traverse": "conditions", "boat": "approach"}
# words for the dictionary's `traverse` and `boat` codes, waiting for a person on the words
# queue (research/vocabulary.py). Until one is accepted, a flag read through it shows only
# as the page's words.
PROPOSED_FLAG_WORDS: dict[str, tuple[str, tuple[str, ...]]] = {
    "traverse": ("a traverse the page names on the route or to reach it",
                 ("traverse", "traverses", "traversing", "tyrolean traverse", "tyrolean", "traversee", "traversata",
                  "traverso", "quergang", "querung", "travesia", "flanqueo")),
    "boat": ("the route or its start is reached by boat or by swimming",
             ("boat", "by boat", "swim", "swimming", "bateau", "a la nage", "barca", "in barca", "a nuoto", "boot",
              "schwimmen", "barco", "en barco", "a nado", "nadando")),
}
# words that say "not" (folded). A stated "no" needs one of them in its quote.
NEGATIONS = ("no", "not", "non", "never", "without", "nicht", "kein", "keine", "ohne", "pas", "sans", "jamais",
             "senza", "mai", "sin", "nunca", "ningun", "ninguna", "nor", "free of")
_NEG_BEFORE = re.compile(r"(?:^| )(?:" + "|".join(re.escape(n) for n in NEGATIONS) + r") (?:\w+ ){0,2}$")


def flag_words(flag: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """(accepted words, words waiting for a person) of one flag."""
    accepted = HAZARDS.get(flag, ())
    waiting = PROPOSED_FLAG_WORDS.get(flag, ("", ()))[1]
    return accepted, waiting


def flag_tag(flag: str, quote) -> dict | None:
    """The catalogue word for `flag` in the quote: {"value", "by": "keyword", "keyword",
    "proposed"?}. None when the quote holds no word the catalogue gives for this flag."""
    accepted, waiting = flag_words(flag)
    text = f" {fold(quote)} "
    for names, proposed in ((accepted, False), (waiting, True)):
        hit = next((n for n in sorted(names, key=len, reverse=True) if f" {fold(n)} " in text), None)
        if hit:
            return {"value": flag, "by": "keyword", "keyword": hit, **({"proposed": True} if proposed else {})}
    return None


def says_not(quote) -> bool:
    """The quote holds a word of negation ("not tidal", "sin roca suelta", "non-tidal")."""
    return any(f" {n} " in f" {fold(quote)} " for n in NEGATIONS)


def negated_word(keyword: str, quote) -> bool:
    """The flag's word stands right after a negation ("non tidal", "not polished")."""
    text = f" {fold(quote)} "
    i = text.find(f" {fold(keyword)} ")
    return i >= 0 and bool(_NEG_BEFORE.search(text[:i] + " "))


# which tag family each question takes; a question not listed gets no tag
TAG_FAMILY ={"aspect": "aspect", "sun": "sun", "hazards": "hazard", "seepage": "hazard", "tide": "hazard",
              "warnings": "warning"}


def fold(s) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9']+", " ", s).strip()


def _hits(words, table: dict) -> list[tuple[str, str]]:
    """(code, keyword) for every code one of whose words stands in `words` as whole words."""
    text = f" {fold(words)} "
    out = []
    for code, names in table.items():
        hit = next((n for n in sorted(names, key=len, reverse=True) if f" {fold(n)} " in text), None)
        if hit:
            out.append((code, hit))
    return out


def _aspect_hits(words, language: str | None = None) -> list[tuple[str, str]]:
    raw = str(words or "")
    out: list[tuple[str, str]] = []

    def add(code, keyword):
        if not any(c == code for c, _ in out):
            out.append((code, keyword))
    # 1. compass letters exactly as printed (capitals, standing alone)
    for m in re.finditer(r"(?<![A-Za-zÀ-ÿ0-9])(NE|NW|SE|SW|NO|SO|N|E|S|W|O)(?![A-Za-zÀ-ÿ0-9'’°.]| ?\d)", raw):
        t = m.group(1)
        if t in LETTERS:
            add(t, t)
        elif language in O_IS_WEST:
            add({"O": "W", "SO": "SW", "NO": "NW"}[t], t)
        elif language in O_IS_EAST:
            add({"O": "E", "SO": "SE", "NO": "NE"}[t], t)
    # 2. words; the two-word points are taken out before the one-word ones are looked for
    text = f" {fold(raw)} "
    for code in ("NE", "NW", "SE", "SW"):
        for n in sorted(ASPECTS[code], key=len, reverse=True):
            if f" {n} " in text:
                add(code, n)
                text = text.replace(f" {n} ", "  ")
    for code in ("N", "S", "E", "W"):
        for n in sorted(ASPECTS[code], key=len, reverse=True):
            if f" {n} " in text:
                add(code, n)
                break
    for m in re.finditer(r" (?:" + "|".join(CUES) + r")(?: |')(" + "|".join(AMBIGUOUS) + r")(?= )", text):
        add(AMBIGUOUS[m.group(1)], m.group(1))
    # a site's own orientation field holding the bare word ("Sur", "Sur · sun until noon"): alone
    # between separators it can only be the direction
    for piece in re.split(r"\s*[·|/;:]\s*", raw):
        w = fold(piece).strip()
        if w in AMBIGUOUS:
            add(AMBIGUOUS[w], w)
    return out


def aspects_of(words, language: str | None = None) -> list[str]:
    """The compass points the words name. "O", "SO" and "NO" are read only when the
    language says whether O is west (ouest, ovest, oeste) or east (Ost)."""
    return [c for c, _ in _aspect_hits(words, language)]


def suns_of(words) -> list[str]:
    return [c for c, _ in _hits(words, SUN)]


def hazards_of(words) -> list[str]:
    return [c for c, _ in _hits(words, HAZARDS)]


def warnings_of(words) -> list[str]:
    """The warning phrases the words hold (the catalogue's own spelling)."""
    return [k for _, k in _hits(words, WARNINGS)]


def tags(part: str, words, language: str | None = None) -> list[dict]:
    """The keyword tags of one statement: [{"value": code, "family": ..., "by": "keyword",
    "keyword": the word that gave it}]. Empty for a question without a tag family."""
    family = TAG_FAMILY.get(part)
    if family == "aspect":
        hits = _aspect_hits(words, language)
    elif family == "sun":
        hits = _hits(words, SUN)
    elif family == "hazard":
        hits = _hits(words, HAZARDS)
    elif family == "warning":
        hits = _hits(words, WARNINGS)
    else:
        return []
    return [{"value": c, "family": family, "by": "keyword", "keyword": k} for c, k in hits]
