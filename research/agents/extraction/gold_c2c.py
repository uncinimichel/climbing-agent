"""Extraction gold from camptocamp.org: the same facts as a readable page and as data.

camptocamp.org (CC BY-SA) serves every route document as structured fields (ratings,
heights) plus prose per language, and its API renders ("cooks") that prose to the HTML
the site shows (`GET /routes/<id>?cook=<lang>`), pitch tables included: the site's
`L#` markup becomes a table whose first cell is the pitch number (L1, L2 ... or L3-4
for one row covering two pitches). So the expected values are mechanical truth:

    input     the page's readable text for ONE language: route title, the labelled facts
              as the site shows them, then the cooked prose; written as HTML and run
              through capture.clean_html, the cleaning every captured page goes through.
    expected  name = the title; grade = the free-climbing rating, else the global
              rating; grade_parts = every rating row the page prints, under the key
              of its own scale (alpine, free, obligatory, aid, commitment ...); heights_m = every height row, under its own name; length_m =
              only a climbing length the prose states in so many words (a height is
              never the length); pitches and
              pitch grades = the rows of the cooked pitch table, or a count the prose
              states in so many words. A value goes in only when it is verifiably in the
              input text; otherwise it is null. Nothing about descent is ever expected.

A page is left out (never guessed) when its gold would be arguable: a grade, length or
pitch count stated twice with different values, a pitch row whose grade cell is not a
plain grade ("5c/6a ou A0", "6a obl."), pitch grades written in prose when there is no
pitch table, a numbering the site could not render, duplicated pitch numbers, or the
German/Spanish label clash (both height fields carry the same label there).

Items carry a "tags" list (harness ignores it) naming what makes them hard. The split is
a stable hash of the route's document id, so the language versions of one route all land
on the same side (no route is in both dev and test).

Raw API responses are cached under research-data/_gold/extraction/c2c-cache/ (git-ignored);
a rebuild reads the cache and fetches only what is missing, at most one request per
second, with the ingest adapter's User-Agent. A refusal (HTTP 403/429) stops the build.

    agent/.venv/bin/python research/agents/extraction/gold_c2c.py [--max-requests N]

writes only _gold/extraction/c2c-items.jsonl (+ c2c-split.json); build_gold.py merges it
with the private-repo items into items.jsonl / split.json.
"""
from __future__ import annotations

import hashlib
import html
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from bs4 import BeautifulSoup  # noqa: E402

from ingest.sources import camptocamp as c2c  # noqa: E402
from research.core import store  # noqa: E402
from research.stages.capture import clean_html  # noqa: E402
from research.stages.extract import NUMBER_WORDS, derived_pitch_count, loose, ws  # noqa: E402

OUT = "_gold/extraction"
CACHE = f"{OUT}/c2c-cache"
SITE = "https://www.camptocamp.org"
LANGS = ("it", "fr", "de", "es", "en")
QUOTA = {"it": 45, "fr": 50, "de": 45, "es": 30, "en": 30}  # items wanted per language
AREA_CAP = 24          # at most this many items from one mountain range
MIN_PROSE = 150        # characters of the language's own prose a page must have


class Blocked(RuntimeError):
    """The site refused a request (403/429): stop, do not work around it."""


# --- fetching (cached, polite) ---------------------------------------------------------

def _cache_key(path: str, params: dict | None) -> str:
    q = urllib.parse.urlencode(sorted((params or {}).items()))
    h = hashlib.sha1(f"{path}?{q}".encode()).hexdigest()[:20]
    return f"{CACHE}/{path.strip('/').replace('/', '_')}-{h}.json"


class Fetcher:
    def __init__(self, max_requests: int = 800, offline: bool = False):
        self.max_requests, self.offline, self.requests = max_requests, offline, 0

    def get(self, path: str, params: dict | None = None) -> dict | None:
        key = _cache_key(path, params)
        if store.exists(key):
            return store.read_json(key)
        if self.offline or self.requests >= self.max_requests:
            return None
        url = f"{c2c.API}{path}" + ("?" + urllib.parse.urlencode(params) if params else "")
        req = urllib.request.Request(url, headers={"User-Agent": c2c.UA})
        c2c._throttle()  # the adapter's one-request-per-second throttle
        self.requests += 1
        try:
            with urllib.request.urlopen(req, timeout=45) as r:
                doc = json.load(r)
        except urllib.error.HTTPError as e:
            if e.code in (401, 403, 429):
                raise Blocked(f"{e.code} on {url}") from e
            if e.code == 404:
                doc = {"_missing": True}
            else:
                raise
        store.write_json(key, doc)
        return doc


# --- labels the site shows (from the camptocamp UI's own translation files) ----------

LABELS = {
    "fr": {"activities": "Activités", "type": "Type de voie", "ratings": "Cotations",
           "global_rating": "Cotation globale", "rock_free_rating": "Cotation libre",
           "rock_required_rating": "Cotation obligatoire", "aid_rating": "Cotation artif",
           "engagement_rating": "Engagement", "risk_rating": "Risques objectifs",
           "equipment_rating": "Qualité de l'équipement", "exposition_rock_rating": "Exposition rocher",
           "elevation_min": "Altitude minimale", "elevation_max": "Altitude maximale",
           "height_diff_up": "Dénivelé positif", "height_diff_down": "Dénivelé négatif",
           "height_diff_difficulties": "Dénivelé des difficultés",
           "difficulties_height": "Altitude du début des difficultés",
           "height_diff_access": "Dénivelé de l'approche", "durations": "Durée", "days": "jour(s)",
           "orientations": "Orientations", "rock_types": "Type de rocher",
           "summary": "Résumé", "route_history": "Historique de l'itinéraire", "description": "Description",
           "remarks": "Remarques", "gear": "Matériel", "external_resources": "Ressources externes",
           "rock_climbing": "escalade", "mountain_climbing": "rocher haute montagne", "multi": "grande voie"},
    "it": {"activities": "Attività", "type": "Tipo di via", "ratings": "Difficoltà",
           "global_rating": "Valutazione globale", "rock_free_rating": "Difficoltà in libera",
           "rock_required_rating": "Difficoltà obbligatoria", "aid_rating": "Difficoltà arrampicata artificiale",
           "engagement_rating": "Impegno", "risk_rating": "Valutazione del rischio",
           "equipment_rating": "Chiodatura", "exposition_rock_rating": "Esposizione in arrampicata",
           "elevation_min": "Quota minima", "elevation_max": "Quota massima",
           "height_diff_up": "Dislivello positivo", "height_diff_down": "Dislivello negativo",
           "height_diff_difficulties": "Dislivello delle difficoltà",
           "difficulties_height": "Quota dell'inizio delle difficoltà",
           "height_diff_access": "Dislivello dell'avvicinamento", "durations": "Durata", "days": "giorno(i)",
           "orientations": "Esposizioni", "rock_types": "Tipo di rocce",
           "summary": "Riassunto", "route_history": "Cenni storici", "description": "Descrizione",
           "remarks": "Osservazioni", "gear": "Materiale", "external_resources": "Risorse esterne",
           "rock_climbing": "Arrampicata", "mountain_climbing": "Roccia alta montagna", "multi": "via lunga"},
    "de": {"activities": "Aktivitäten", "type": "Art des Outdoor-Kletterns", "ratings": "Schwierigkeitsgrade",
           "global_rating": "Globale Schwierigkeit", "rock_free_rating": "Schwierigkeitsgrad Freiklettern",
           "rock_required_rating": "Schwierigkeitsgrad (obligatorisch)",
           "aid_rating": "Schwierigkeitsgrad technisches Klettern", "engagement_rating": "Ernsthaftigkeit",
           "risk_rating": "Risikobewertung", "equipment_rating": "Ausrüstungsqualität",
           "exposition_rock_rating": "Ausgesetztheit (Klettern)",
           "elevation_min": "Minimale Höhe", "elevation_max": "Maximale Höhe",
           "height_diff_up": "Aufstieg", "height_diff_down": "Abstieg",
           "height_diff_difficulties": "Höhenunterschied der Schwierigkeiten",
           "difficulties_height": "Höhenunterschied der Schwierigkeiten",  # sic: the site's own label clash
           "height_diff_access": "Höhenunterschied des Zustiegs", "durations": "Zeiten", "days": "Tag(e)",
           "orientations": "Ausrichtungen", "rock_types": "Gestein",
           "summary": "Überblick", "route_history": "Routengeschichte", "description": "Beschreibung",
           "remarks": "Bemerkungen", "gear": "Ausrüstung", "external_resources": "externe Ressourcen",
           "rock_climbing": "Klettern", "mountain_climbing": "Alpinklettern", "multi": "Mehrseillängen"},
    "es": {"activities": "Actividades", "type": "Tipo de ruta", "ratings": "Cotaciones",
           "global_rating": "Cotación global", "rock_free_rating": "Cotación libre",
           "rock_required_rating": "Cotación libre obligatoria", "aid_rating": "Cotación escalada artificial",
           "engagement_rating": "Compromiso", "risk_rating": "Evaluación de riesgos",
           "equipment_rating": "Calidad del equipamiento", "exposition_rock_rating": "Exposición",
           "elevation_min": "Altitud mínima", "elevation_max": "Altitud máxima",
           "height_diff_up": "Desnivel positivo", "height_diff_down": "Desnivel negativo",
           "height_diff_difficulties": "Desnivel de las dificultades",
           "difficulties_height": "Desnivel de las dificultades",  # sic: the site's own label clash
           "height_diff_access": "Desnivel de la aproximación", "durations": "Duración", "days": "día(s)",
           "orientations": "Orientaciones", "rock_types": "Tipo de roca",
           "summary": "Resumen", "route_history": "Historia de la ruta", "description": "Descripción",
           "remarks": "Observaciones", "gear": "Equipamiento", "external_resources": "Recursos externos",
           "rock_climbing": "Escalada", "mountain_climbing": "Roca alta montaña", "multi": "ruta de varios largos"},
    "en": {"activities": "Activities", "type": "Climbing type", "ratings": "Ratings",
           "global_rating": "Global rating", "rock_free_rating": "Rock climbing free rating",
           "rock_required_rating": "Rock climbing required rating", "aid_rating": "Aid rating",
           "engagement_rating": "Engagement rating", "risk_rating": "Risk rating",
           "equipment_rating": "Quality of in-place protections", "exposition_rock_rating": "Rock exposition rating",
           "elevation_min": "Min altitude", "elevation_max": "Max altitude",
           "height_diff_up": "Elevation gain", "height_diff_down": "Elevation loss",
           "height_diff_difficulties": "Difficulties height difference",
           "difficulties_height": "Difficulties start altitude",
           "height_diff_access": "Access height difference", "durations": "Durations", "days": "day(s)",
           "orientations": "Orientations", "rock_types": "Rock types",
           "summary": "Summary", "route_history": "Route history", "description": "Description",
           "remarks": "Remarks", "gear": "Gear", "external_resources": "External resources",
           "rock_climbing": "rock climbing", "mountain_climbing": "mountain climbing", "multi": "multi-pitch"},
}
RATINGS = ("global_rating", "rock_free_rating", "rock_required_rating", "aid_rating", "engagement_rating",
           "risk_rating", "equipment_rating", "exposition_rock_rating")
HEIGHTS = ("elevation_min", "elevation_max", "height_diff_up", "height_diff_down", "height_diff_difficulties",
           "difficulties_height", "height_diff_access")
SECTIONS = ("summary", "route_history", "description", "remarks", "gear", "external_resources")

# Routes kept for the separate integration check: never in this gold set.
EXCLUDED_NAMES = re.compile(r"lavaredo|tre cime|drei zinnen|vajolet|sella|ciavazes|pordoi|piz miara|"
                            r"boe\b|sass da ciampac", re.I)
EXCLUDED_BOXES = [(46.60, 12.26, 46.64, 12.34),   # Tre Cime di Lavaredo
                  (46.44, 11.59, 46.48, 11.65),   # Vajolet towers
                  (46.48, 11.70, 46.57, 11.88)]   # Sella group

# Discovery: every multi-pitch rock route with an Italian or German version, plus French,
# Spanish and English versions from these ranges (camptocamp is mostly French).
BBOX_AREAS = {
    "verdon": (43.72, 6.30, 43.80, 6.45), "calanques": (43.19, 5.38, 43.24, 5.55),
    "mont-blanc": (45.83, 6.85, 45.95, 7.02), "bernese-limestone": (46.62, 8.05, 46.78, 8.40),
    "ratikon": (47.02, 9.70, 47.10, 9.95), "wetterstein": (47.35, 10.95, 47.45, 11.25),
    "kaiser": (47.53, 12.25, 47.60, 12.40), "montserrat": (41.57, 1.78, 41.63, 1.86),
    "riglos": (42.33, -0.75, 42.37, -0.70), "picos": (43.15, -4.90, 43.25, -4.75),
    "pedriza": (40.73, -3.92, 40.78, -3.86), "cortina": (46.48, 11.98, 46.58, 12.15),
    "civetta-marmolada": (46.33, 11.80, 46.45, 12.10), "sarca": (45.90, 10.84, 46.05, 10.95),
}

# --- grades, lengths, counts as written ---------------------------------------------

_FR = r"[1-9][abc][+-]?"
_UIAA = r"(?:XII|XI|X|IX|VIII|VII|VI|V|IV|III|II|I)[+-]?"
_TOKEN = rf"(?:{_FR}|{_UIAA}|A[0-5][+]?|[1-9][+-]?)"
GRADE_CELL = re.compile(rf"^{_TOKEN}(?:\s*/\s*{_TOKEN})*$")
LENGTH_CELL = re.compile(r"^(?:ca\.?\s*|env\.?\s*|~\s*)?\d+(?:[.,]\d+)?\s*(?:m|mt|mts|mètres|metri|meter|metres|metros)\.?$", re.I)
# a grade written inside running text: French letter grades or UIAA roman with +/- (bare
# digits and bare roman numerals are too common in prose to count)
_PROSE = rf"(?:[3-9][abc][+-]?|(?:XI|X|IX|VIII|VII|VI|V|IV|III)[+-]|VIII|VII|VI|IV|IX|III)"
PROSE_GRADE = re.compile(rf"(?<![\w/+-]){_PROSE}(?![\w+-])")
STARTS_WITH_GRADE = re.compile(rf"^{_PROSE}(?![\w+])")
PITCH_REF = re.compile(
    r"(?<![\w])(?:L|SL|Lg|T|P)\s?\d{1,2}(?!\w)|"
    r"\b\d{1,2}\s*(?:°|º|ª|\.|e|è|ème|ère|er|re|st|nd|rd|th|a|o)?\s*(?:tiro|lunghezza|longueur|seillänge|pitch|largo|tirada)\b|"
    r"\b(?:tiro|lunghezza|longueur|seillänge|pitch|largo|tirada)\s*(?:n\.?\s*)?\d{1,2}\b", re.I)
GRADE_LIST = re.compile(rf"(?<![\w/+-]){_FR}(?:\s*[,;–-]\s*{_FR}){{2,}}(?![\w+])")
_NUM_WORDS = {w: n for n, ws_ in NUMBER_WORDS.items() for w in ws_.split() if n >= 2}
_N = r"(\d{1,2}|" + "|".join(sorted(_NUM_WORDS, key=len, reverse=True)) + r")"
# a number WORD needs a space before the unit ("sei SL"), so the name "Seisl" is not a count
_PITCHES = r"(?:(?<=\d)\s*|\s+)(?:lunghezze|tiri|longueurs|seillängen|sl|pitches|largos|tiradas)\b"
COUNT = re.compile(r"(?<![\w.,])" + _N + _PITCHES, re.I)  # any "N pitches" phrase
# ... and the ones that state the route's total: at the start of a line or list item
# ("- 5 lunghezze", "6 Seillängen:"), after "route of / voie en / via di" or after
# "alle / insgesamt / total". "the first two pitches", "per 2 lunghezze" are not totals.
TOTAL_COUNT = re.compile(
    r"(?:^[ \t]*(?:[-•*][ \t]*)?|\b(?:via|voie|route|weg|tour|vía|ruta|itinéraire|itinerario)\s+"
    r"(?:di|de|en|of|in|mit|con|à|a|with|von)\s+|\b(?:alle|insgesamt|total|en total|in totale|totale|"
    r"fait|compte|comporte|has|ha|conta|hat|umfasst|tiene|consta de)\s*:?\s*)"
    + _N + _PITCHES, re.I | re.M)
# a pitch-by-pitch list written in prose: "1:6a 2:5c", "L1 6a", "1) 5b"
PROSE_PITCH_LIST = re.compile(rf"(?<![\w.,])(?:L|SL)?\d{{1,2}}\s*[:)=]\s*{_FR}(?![\w])")
# a pitch description naming its own grade: "(tiro di III)", "longueur en 5c"
OWN_GRADE = re.compile(rf"\b(?:tiro|lunghezza|longueur|seillänge|pitch|largo)\s+(?:di|de|en|in|im|of)\s+"
                       rf"({_FR}|(?:XI|X|IX|VIII|VII|VI|V|IV|III|II|I)[+-]?)(?![\w+-])", re.I)
GRADE_WORD = re.compile(
    r"\b(?:cotations?|difficultés?|difficoltà|difficolta|grado|schwierigkeit(?:en|sgrad)?|grad|"
    r"difficulty|dificultad|cotación|graduación)\s*(?:max\.?|massima|maximale?|maxi)?\s*[:=]?\s*"
    rf"({_FR}|{_UIAA})(?![\w+])", re.I)
LENGTH_WORD = re.compile(
    r"\b(?:sviluppo|développement|longueur totale|longueur de la voie|länge|kletterlänge|routenlänge|"
    r"wandhöhe|length|longitud|desarrollo)\s*(?:de la voie|totale?|della via|total|:)?\s*:?\s*"
    r"(?:ca\.?|env\.?|circa|~)?\s*(\d{2,4})\s*(?:m|mt|mètres|metri|meter|metros|metres)\b", re.I)

STOPWORDS = {
    "fr": " le la les des du et une est pour dans sur puis par au relais voie ",
    "it": " il lo la gli le dei della del che una per sulla nel sosta via si con alla ",
    "de": " der die das und ist ein eine mit auf im zum zur den dem über nach stand ",
    "es": " el la los las del que una por para con reunión vía se al y ",
    "en": " the and of to is on with from a an pitch belay route up ",
}


def _words(text: str) -> list[str]:
    return re.findall(r"[a-zà-ÿßäöü]+", text.lower())


def language_ok(text: str, lang: str) -> bool:
    """The prose is written in `lang`: more of its common words than of any other's."""
    words = _words(text)
    hits = {lg: sum(1 for w in words if f" {w} " in sw) for lg, sw in STOPWORDS.items()}
    return hits[lang] >= 5 and hits[lang] >= max(hits.values())


def ngrade(g):
    return None if g is None else re.sub(r"\s+", " ", str(g)).strip().lower()


# --- the pitch table --------------------------------------------------------------------

def parse_pitch_table(fragment: str) -> dict:
    """Rows of the cooked pitch tables in one HTML fragment.

    Returns {"rows": [{"numbers": [n...], "grade": str|None, "length": str|None,
    "linked": bool}], "problems": [why the table is not mechanical truth]}. R# rows
    (belays), L#~ rows (text between pitches) and L#= header rows are skipped."""
    soup = BeautifulSoup(fragment or "", "html.parser")
    rows, problems = [], []
    if soup.find("code", string=re.compile(r"[LR]#")):
        problems.append("pitch numbering the site could not render")
    for table in soup.select('table[c2c\\:role="ltag"]'):
        for tr in table.find_all("tr"):
            cells = tr.find_all(["td", "th"], recursive=False)
            if not cells or cells[0].name == "th" or cells[0].get("colspan"):
                continue
            pitch = cells[0].find("span", class_="pitch")
            if pitch is None:
                continue
            label = pitch.get_text("", strip=True)
            m = re.fullmatch(r"([LR])(\d+)(?:-(\d+))?", label)
            if not m:
                problems.append(f"pitch label {label!r}")
                continue
            if m.group(1) == "R":
                continue
            a, b = int(m.group(2)), int(m.group(3) or m.group(2))
            grade = length = None
            texts = [ws(c.get_text(" ", strip=True)) for c in cells[1:]]
            grades = [t for t in texts if GRADE_CELL.match(t)]
            lengths = [t for t in texts if LENGTH_CELL.match(t)]
            others = [t for t in texts if t and t not in grades and t not in lengths]
            if len(grades) > 1:
                problems.append(f"L{label[1:]}: two grade cells {grades}")
            elif grades:
                grade = grades[0]
            if lengths:
                length = lengths[0]
            for t in others:
                own = OWN_GRADE.search(t)
                if own and (grade is None or ngrade(own.group(1)) != ngrade(grade)):
                    problems.append(f"L{label[1:]}: the description names another grade: {own.group(0)!r}")
                if re.fullmatch(r"[0-9IVXA][^\n]{0,7}", t):
                    problems.append(f"L{label[1:]}: a short cell that is not a plain grade or length: {t!r}")
                elif STARTS_WITH_GRADE.match(t):
                    problems.append(f"L{label[1:]}: grade cell not a plain grade: {t[:40]!r}")
                elif grade is None and PROSE_GRADE.search(t):
                    problems.append(f"L{label[1:]}: no grade cell but a grade in the text: {t[:60]!r}")
            rows.append({"numbers": list(range(a, b + 1)), "grade": grade, "length": length,
                         "linked": b > a})
    nums = [n for r in rows for n in r["numbers"]]
    if len(nums) != len(set(nums)):
        problems.append("a pitch number appears twice (variant or restarted numbering)")
    return {"rows": rows, "problems": problems}


def _without_tables(fragment: str) -> str:
    soup = BeautifulSoup(fragment or "", "html.parser")
    for t in soup.select('table[c2c\\:role="ltag"]'):
        t.decompose()
    return soup.get_text("\n")


# --- the page ---------------------------------------------------------------------------

def _labelled(lang: str, doc: dict) -> list[tuple[str, str]]:
    L = LABELS[lang]
    out = []
    acts = [L.get(a, a) for a in doc.get("activities") or []]
    if acts:
        out.append((L["activities"], ", ".join(acts)))
    if doc.get("climbing_outdoor_type"):
        out.append((L["type"], L.get(doc["climbing_outdoor_type"], doc["climbing_outdoor_type"])))
    for r in RATINGS:
        if doc.get(r):
            out.append((L[r], str(doc[r])))
    for h in HEIGHTS:
        if doc.get(h) is not None:
            out.append((L[h], f"{doc[h]} m"))
    if doc.get("durations"):
        out.append((L["durations"], ", ".join(doc["durations"]) + " " + L["days"]))
    if doc.get("orientations"):
        out.append((L["orientations"], ", ".join(doc["orientations"])))
    if doc.get("rock_types"):
        out.append((L["rock_types"], ", ".join(doc["rock_types"])))
    return out


def page_html(doc: dict, lang: str) -> str:
    """The route page for one language as HTML: title, labelled facts, then the cooked prose."""
    loc = doc["cooked"]
    L = LABELS[lang]
    e = html.escape
    parts = [f"<html><head><title>{e(loc['title'])} - camptocamp.org</title></head><body><main>"]
    prefix = BeautifulSoup(loc.get("title_prefix") or "", "html.parser").get_text(" ", strip=True)
    if prefix:  # the summit or crag the route belongs to (cooked as markdown by the API)
        parts.append(f"<p>{e(prefix)}</p>")
    parts.append(f"<h1>{e(loc['title'])}</h1>")
    parts.append("<section>" + "".join(f"<div>{e(k)}: {e(v)}</div>" for k, v in _labelled(lang, doc)) + "</section>")
    for s in SECTIONS:
        if (loc.get(s) or "").strip():
            parts.append(f"<section><h2>{e(L[s])}</h2>{loc[s]}</section>")
    parts.append("</main></body></html>")
    return "".join(parts)


def page_url(doc_id: int, lang: str) -> str:
    return f"{SITE}/routes/{doc_id}/{lang}"


# the site's rating fields -> the grade part each one is (research/grades.py)
PART_OF = {"global_rating": "alpine", "rock_free_rating": "free", "rock_required_rating": "obligatory",
           "aid_rating": "aid", "engagement_rating": "commitment", "risk_rating": "objective_danger",
           "equipment_rating": "equipment", "exposition_rock_rating": "exposure"}


# the site's height fields -> the height each one is (research/stages/extract.py HEIGHT_KEYS)
HEIGHT_OF = {"height_diff_up": "elevation_gain", "height_diff_down": "elevation_loss",
             "height_diff_difficulties": "climbing_height", "height_diff_access": "approach_height",
             "elevation_min": "elevation_min", "elevation_max": "elevation_max",
             "difficulties_height": "climbing_start_elevation"}


def described(doc: dict, lang: str, text: str) -> dict:
    """The site's own fields for the rock, the kind of route and the history, each only
    when the page text shows it: {"rock_type", "climbing_type", "history"}."""
    L, out = LABELS[lang], {}
    rock = ", ".join(doc.get("rock_types") or [])
    if rock and f"{L['rock_types']}: {rock}" in text:
        out["rock_type"] = rock
    kind = L.get(doc.get("climbing_outdoor_type") or "")
    if kind and f"{L['type']}: {kind}" in text:
        out["climbing_type"] = kind
    m = re.search(rf"(?m)^## {re.escape(L['route_history'])}\s*$", text)
    if m:
        body = re.split(r"(?m)^## ", text[m.end():], maxsplit=1)[0].strip()
        if body:
            out["history"] = body
    return out


def grade_parts(doc: dict) -> dict:
    """The rating rows the page prints, each under the key of its own scale."""
    return {PART_OF[r]: str(doc[r]) for r in RATINGS if r in PART_OF and doc.get(r)}


def _in_text(value: str, text: str) -> bool:
    return bool(value) and ws(value) in text


def _number_m_in(n: int, text: str) -> bool:
    return re.search(rf"(?<![\d.,]){n}\s*m\b", text) is not None


def build_item(doc: dict, lang: str) -> tuple[dict | None, list[str]]:
    """(item, []) or (None, [reasons it is left out])."""
    loc = doc.get("cooked") or {}
    why = []
    if loc.get("lang") != lang:
        return None, [f"no {lang} version"]
    prose_html = "".join(loc.get(s) or "" for s in SECTIONS)
    prose = _without_tables(prose_html)
    if len(ws(prose)) < MIN_PROSE:
        why.append("too little prose")
    elif not language_ok(prose, lang):
        why.append(f"prose not written in {lang}")
    if lang in ("de", "es") and doc.get("difficulties_height") is not None:
        why.append("two height rows with the same label (site label clash)")

    url = page_url(doc["document_id"], lang)
    text = clean_html(page_html(doc, lang).encode(), url, mode="minimal")
    wtext = ws(text)
    tags = []

    # name
    name = loc["title"].strip()
    prefix = loose(BeautifulSoup(loc.get("title_prefix") or "", "html.parser").get_text(" ", strip=True))
    if " : " in name or (prefix and prefix in loose(name) and loose(name) != prefix):
        why.append("the title embeds the crag or summit name: which part is the route name is arguable")
    if PROSE_GRADE.search(name) or re.search(r"\(\s*[^)]*\d[^)]*\)", name):
        why.append("the title carries a grade or figures in brackets: the route name is arguable")
    if not _in_text(name, wtext):
        why.append("title not in text")

    # grade: the free rating, else the global rating
    free, glob, req = doc.get("rock_free_rating"), doc.get("global_rating"), doc.get("rock_required_rating")
    grade = free or glob
    if grade is None:
        why.append("no rating")
    elif not _in_text(grade, wtext):
        why.append("grade not in text")
    if free and req and req != free:
        tags.append("two_grades:free+obligatory")
    if free and glob:
        tags.append("two_grades:alpine+free")
    if not free and glob:
        tags.append("alpine_grade_only")

    # heights: each row the page prints, under its own name. None of them is the route
    # length (decided 2026-12-04): a vertical height is not a climbing length.
    heights = {HEIGHT_OF[h]: doc[h] for h in HEIGHTS if h in HEIGHT_OF and doc.get(h) is not None}
    for k, v in heights.items():
        if not _number_m_in(v, wtext):
            why.append(f"{k} not in text")
    if len(heights) > 1:
        tags.append("two_heights")
    # length: only a climbing length the prose states in so many words; two different
    # ones are arguable
    stated_len = {int(m.group(1)) for m in LENGTH_WORD.finditer(prose)}
    if len(stated_len) > 1:
        why.append(f"prose states two lengths {sorted(stated_len)}")
    length = next(iter(stated_len)) if len(stated_len) == 1 else None

    # pitches
    table = parse_pitch_table(prose_html)
    why += table["problems"]
    rows = table["rows"]
    pitch_grades: dict[str, str | None] = {}
    for r in rows:
        for n in r["numbers"]:
            pitch_grades[str(n)] = r["grade"]
    listed = derived_pitch_count([{"number": int(n)} for n in pitch_grades])
    if rows and listed is None:
        why.append("pitch list is not 1..n")
    for g in {r["grade"] for r in rows if r["grade"]}:
        if not _in_text(g, wtext):
            why.append(f"pitch grade {g!r} not in text")
    stated = set()
    for m in TOTAL_COUNT.finditer(prose):
        w = m.group(1).lower()
        stated.add(int(w) if w.isdigit() else _NUM_WORDS[w])
    if len(list(COUNT.finditer(prose))) > len(list(TOTAL_COUNT.finditer(prose))):
        tags.append("partial_count_phrase")  # "the first two pitches": not a total
    if listed is not None:
        other = {m.group(1).lower() for m in COUNT.finditer(prose)}
        other = {int(w) if w.isdigit() else _NUM_WORDS[w] for w in other}
        if other - {listed}:
            why.append(f"a pitch-count phrase {sorted(other)} beside a table of {listed}")
        refs = [int(x) for x in re.findall(r"(?<![\w])(?:L|SL|P)\s?(\d{1,2})(?!\w)", prose)]
        if refs and max(refs) > listed:  # the table lists only part of the route
            why.append(f"the prose names pitch {max(refs)} beyond a table of {listed}")
    if len(PROSE_PITCH_LIST.findall(prose)) >= 2:
        why.append(f"a pitch list written in prose: {PROSE_PITCH_LIST.search(prose).group(0)!r}")
    pitches = listed
    if stated:
        tags.append("stated_count")
        if len(stated) > 1:
            why.append(f"two pitch counts stated {sorted(stated)}")
        elif listed is not None and stated != {listed}:
            why.append(f"stated count {stated} != listed pitches {listed}")
        else:
            pitches = next(iter(stated))
    if rows:
        if any(r["linked"] for r in rows):
            tags.append("linked_pitches")
        if all(r["grade"] is None for r in rows):
            tags.append("pitch_list_no_grades" if not any(r["length"] for r in rows) else "pitch_lengths_no_grades")
    else:
        tags.append("no_pitch_list")
        n_grades = len(PROSE_GRADE.findall(prose))
        if n_grades >= 3:  # pitch grades in some free format ("P1 4b", "1° tiro ... VI", "(50 m, 4a)")
            why.append(f"{n_grades} grades in prose without a pitch table")
        for sentence in re.split(r"[.\n;]", prose):
            if PITCH_REF.search(sentence) and PROSE_GRADE.search(sentence):
                why.append(f"pitch grades in prose without a table: {ws(sentence)[:80]!r}")
                break
        if GRADE_LIST.search(prose):
            why.append(f"a grade list in prose without a table: {GRADE_LIST.search(prose).group(0)!r}")
    if re.search(r"(?:enchaîn|enchain|concaten|collegar|unire|zusammenhängen|verbinden|link(?:ed|ing)?\b|"
                 r"empalm|juntar)", prose, re.I) and rows:
        tags.append("linked_pitches")

    # an overall grade stated in the prose must not disagree
    allowed = {ngrade(grade)}  # an overall grade in the prose must be the expected one, as written
    for m in GRADE_WORD.finditer(prose):
        if ngrade(m.group(1)) not in allowed:
            why.append(f"prose states a grade {m.group(0)!r} != {grade}")
            break
    if re.search(r"\bvariant", prose, re.I):
        tags.append("variant")

    if why:
        return None, why
    item_id = f"c2c-{doc['document_id']}-{lang}"
    route = {"name": name, "grade": grade, "grade_parts": grade_parts(doc), "length_m": length,
             "heights_m": heights, **described(doc, lang, text),
             "pitches": pitches, "pitch_grades": pitch_grades}
    return {"id": item_id,
            "input": {"capture": f"{OUT}/{item_id}", "url": url, "language_hint": None,
                      "text": text, "pictures": []},
            "expected": {"routes": [route]},
            "tags": sorted(set(tags)),
            "source": "camptocamp", "kind": "database", "domain": "camptocamp.org",   # evalkit labels
            "origin": {"site": "camptocamp.org", "document_id": doc["document_id"], "lang": lang,
                       "area": area_of(doc), "country": country_of(doc),
                       "license": (doc.get("license") or {}).get("id", "CC-BY-SA")}}, []


# --- areas, split ---------------------------------------------------------------------------

def _area_title(a: dict) -> str:
    locs = {l["lang"]: l["title"] for l in a.get("locales") or []}
    return locs.get("fr") or locs.get("en") or next(iter(locs.values()), "?")


def area_of(doc: dict) -> str:
    ranges = [_area_title(a) for a in doc.get("areas") or [] if a.get("area_type") == "range"]
    admin = [_area_title(a) for a in doc.get("areas") or [] if a.get("area_type") == "admin_limits"]
    return (ranges or admin or ["?"])[0]


def country_of(doc: dict) -> str:
    c = [_area_title(a) for a in doc.get("areas") or [] if a.get("area_type") == "country"]
    return c[0] if c else "?"


def split_of(item_id: str) -> str:
    """dev or test from a stable hash of the route (document id): all language versions of
    one route fall on the same side."""
    m = re.match(r"c2c-(\d+)-", item_id)
    key = m.group(1) if m else item_id
    return "dev" if int(hashlib.sha256(f"c2c-split:{key}".encode()).hexdigest(), 16) % 2 == 0 else "test"


def _excluded(doc: dict) -> bool:
    titles = " ".join(f"{l.get('title_prefix') or ''} {l.get('title') or ''}" for l in doc.get("locales") or [])
    if EXCLUDED_NAMES.search(titles):
        return True
    lat, lon = c2c._point(doc)
    return lat is not None and any(s <= lat <= n and w <= lon <= e for s, w, n, e in EXCLUDED_BOXES)


# --- discovery and build --------------------------------------------------------------------

def _list(f: Fetcher, params: dict, cap: int = 1000) -> list[dict]:
    docs, off = [], 0
    while off < cap:
        d = f.get("/routes", dict(params, limit=100, offset=off))
        if not d or not d.get("documents"):
            break
        docs += d["documents"]
        off += len(d["documents"])
        if off >= (d.get("total") or 0):
            break
    return docs


def candidates(f: Fetcher) -> list[tuple[int, str, dict]]:
    """(document id, language, listing doc) for every route version worth a look."""
    seen, out = set(), []

    def add(doc, langs):
        if doc.get("climbing_outdoor_type") not in (None, "multi") or _excluded(doc):
            return
        if not (doc.get("rock_free_rating") or doc.get("global_rating")):
            return
        for lg in langs:
            if lg in (doc.get("available_langs") or []) and (doc["document_id"], lg) not in seen:
                seen.add((doc["document_id"], lg))
                out.append((doc["document_id"], lg, doc))

    for lang in ("de", "it", "en"):
        for act in ("rock_climbing", "mountain_climbing"):
            for doc in _list(f, {"act": act, "l": lang}):
                add(doc, [lang])
    for name, (s, w, n, e) in BBOX_AREAS.items():
        xmin, ymin = c2c._to_merc(s, w)
        xmax, ymax = c2c._to_merc(n, e)
        for doc in _list(f, {"act": "rock_climbing", "crtyp": "multi",
                             "bbox": f"{xmin:.0f},{ymin:.0f},{xmax:.0f},{ymax:.0f}"}, cap=300):
            add(doc, ["fr", "es", "it", "de", "en"])
    # stable order: a hash, so the sample is spread over areas, not listing order
    out.sort(key=lambda x: hashlib.sha256(f"{x[0]}-{x[1]}".encode()).hexdigest())
    return out


def build(max_requests: int = 800, offline: bool = False, log=print) -> dict:
    f = Fetcher(max_requests, offline)
    got = {lg: 0 for lg in LANGS}
    per_area: dict[str, int] = {}
    routes_used: set[int] = set()
    items, skipped = [], {}
    cands = candidates(f)
    # first pass: one language per route; second pass: other languages of used routes
    for second in (False, True):
        for doc_id, lang, listing in cands:
            if got[lang] >= QUOTA[lang] or ((doc_id in routes_used) != second):
                continue
            area = area_of(listing)
            if per_area.get(area, 0) >= AREA_CAP:
                continue
            doc = f.get(f"/routes/{doc_id}", {"cook": lang})
            if doc is None:
                continue
            if doc.get("_missing"):
                skipped[f"c2c-{doc_id}-{lang}"] = ["404"]
                continue
            item, why = build_item(doc, lang)
            if item is None:
                skipped[f"c2c-{doc_id}-{lang}"] = why
                continue
            items.append(item)
            got[lang] += 1
            per_area[area] = per_area.get(area, 0) + 1
            routes_used.add(doc_id)
    items.sort(key=lambda x: x["id"])
    split = {"dev": [i["id"] for i in items if split_of(i["id"]) == "dev"],
             "test": [i["id"] for i in items if split_of(i["id"]) == "test"]}
    store.write_bytes(f"{OUT}/c2c-items.jsonl",
                      "".join(json.dumps(i, ensure_ascii=False) + "\n" for i in items).encode())
    store.write_json(f"{OUT}/c2c-split.json", split)
    store.write_json(f"{OUT}/c2c-skipped.json", skipped)
    summary = {"items": len(items), "dev": len(split["dev"]), "test": len(split["test"]),
               "by_language": got, "by_area": per_area, "requests": f.requests, "skipped": len(skipped)}
    log(json.dumps(summary, ensure_ascii=False))
    return {"items": items, "split": split, "summary": summary}


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-requests", type=int, default=800)
    ap.add_argument("--offline", action="store_true", help="cache only, no network")
    a = ap.parse_args()
    try:
        build(a.max_requests, a.offline)
    except Blocked as e:
        print(f"camptocamp refused a request, stopping: {e}", file=sys.stderr)
        sys.exit(2)
