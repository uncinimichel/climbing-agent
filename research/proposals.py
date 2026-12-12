"""Two things a person settles on the Agents screen, beside the gold queues.

1. PROPOSED CHANGES to what a route record can hold. A change to the record is never made
   on an agent's or a tuner's own say (the owner's rule): it is written here as a proposal,
   with the words of the page that showed the gap, what the record holds today and what it
   would hold, and the person accepts it, rejects it or asks for more. An accepted change
   is then built by a code change; `python -m research.proposals` prints what was decided.

2. CORRECTIONS made while working on a research (Michel, 2026-12-06: corrections on live
   researches become tuning cases, never test pages). When the person types a value over
   what the sources' candidates held, that is a place where an agent or the gold was not
   good enough. Each one is listed and the person says whether it is a lesson for the
   agents ("use for tuning") or particular to that route ("not a lesson"). Confirmed
   cases are tuning material only: whoever tunes an agent reads them, no gate ever scores
   them, so the held-back half stays clean and the research's own area stays out of it.

    changes()                    the proposals with the decision on each
    decide_change(actor, ...)    human only
    corrections()                typed-over values of every research, with the decision
    decide_correction(actor,...) human only
    tuning_cases()               the confirmed lessons, for the tuner
"""
from __future__ import annotations

from datetime import datetime, timezone

from research.core import store

CHANGES_FILE = "_proposals/changes.json"
CORRECTIONS_FILE = "_gold/live-cases.json"
DECISIONS = {"accept": "Accept: build it", "reject": "Reject", "more_context": "Ask for more"}
USES = {"tuning": "A lesson for the agents: use it for tuning", "not_a_lesson": "Particular to this route: not a lesson"}
MIN_NOTE = 5

# Each proposal: what you said, what the page shows, what the record holds today and would
# hold, what changes for agents and screens, and whether it touches a safety fact.
CHANGES = [
    {"id": "project",
     "title": "A route nobody has climbed yet (\"Proyecto\")",
     "asked": "Michel, 2026-12-06, on a Costa Blanca sector table: \"Proyecto is project, which means that someone has created this route but it is a project because no one has climbed it yet, so leave it as project: it is a climbing term\".",
     "page": "A row of a route table reads: 12. Proyecto ... 8a?",
     "today": "The grade field holds only a grade. The agent either drops the row or records \"8a\" as if the route had been climbed and graded.",
     "then": "The route gets status: project, with the page's word (\"Proyecto\", \"project\", \"projet\", \"progetto\", \"Projekt\") and its quote. A grade printed beside it is kept as a proposed grade, apart from the grade field, and is never used as the route's grade.",
     "touches": ["the route record (one new field)", "the description agent (it returns the word)", "the data dictionary (a new value: project)", "the review screen (a \"project\" mark)"],
     "safety": True},
    {"id": "approximate",
     "title": "A number the page says is approximate (\"circa 7 pitches\")",
     "asked": "Michel, 2026-12-06: \"circa, so it says 7 but it is not sure, so we should keep the circa or a symbol to identify that\".",
     "page": "\"circa 7 tiri\", \"ca. 250 m\", \"about 45 minutes\", \"env. 30 m\"",
     "today": "The record holds 7, 250, 45 and 30 as if the page were exact. The word beside the number is only in the quote.",
     "then": "Every number (length, heights, pitch count, pitch length, approach time, abseil length, rope length) can carry approximate, set by code when one of a fixed list of words stands right beside the number in its quote (circa, ca., about, approx., roughly, env., environ, etwa, unos, casi, quasi, ~). No agent decides it. Screens show \"about 7\". For an abseil or a rope length the mark is shown in the safety check and is never dropped.",
     "touches": ["the route record (one optional mark on number fields)", "the extract checks (code sets the mark)", "the review, safety-check and published pages (\"about\")", "no agent prompt"],
     "safety": True},
    {"id": "descent-options",
     "title": "A descent with two ways down, each with its own numbers",
     "asked": "Michel, 2026-12-06: \"2 rápeles or 1 of 50 m, that is what I get from the website\".",
     "page": "\"en 2 rápeles en la misma vía, o en un rápel de 50 m justo justo\"; \"5 abseils on the Jean Aubert route ... or descend in 4 raps from there\"",
     "today": "The descent holds one abseil count, one rope length and one list of abseils. With two ways down the agent leaves the numbers empty (which is safe) and they are lost; the gold was written with the first way's numbers.",
     "then": "The descent can hold options: each way down in the page's words with its own abseil count, rope length and abseils, each number with its quote. When the page gives a choice, the numbers live inside the options and the top-level numbers stay empty. Nothing is merged or chosen by code: the safety check shows every option and you decide.",
     "touches": ["the route record (descent.options)", "the descent agent and its checks (zero tolerance holds for each option)", "the descent gold and scorer", "the review and safety-check screens"],
     "safety": True},
    {"id": "terrain",
     "title": "Terrain words: slab, overhanging, crack, chimney...",
     "asked": "Michel, 2026-12-06: \"it also mentions leggermente inclinato, that means more slab, which is a nice thing to capture ... you have stuff like slab, overhanging and what else\".",
     "page": "\"placca leggermente inclinata\", \"dalle compacte\", \"overhanging crack\", \"Kamin\"",
     "today": "The description agent already copies each pitch's description in the page's words. Nothing reads the terrain out of it, so routes cannot be filtered by it.",
     "then": "Code tags the route's and each pitch's description with terrain codes from a word catalogue in five languages (slab, wall, overhang, roof, crack, chimney, corner, arete, ridge), the way hazards and aspects are tagged today: a tag is a filter, never a claim, and unknown words stay untagged. The data dictionary's feature family is used; a code it lacks is proposed as a word on this screen first.",
     "touches": ["a new word catalogue (code, with tests)", "the route record (tags beside descriptions)", "the review filters", "no new agent, no agent prompt"],
     "safety": False},
    # -- from the end-to-end run of climb 26 (Piaz Arete, Delagokante), 2026-12-06 --------------
    {"id": "e2e-26-differences",
     "title": "Climb 26: three numbers where the sources differ from your own record",
     "asked": "Michel, 2026-12-06, on the end-to-end result: \"Yes I will review, put it into the decisions\".",
     "page": "Pitch 3: two sources say 22 m (alpenverein.de, a topo PDF on stadler-markus.de). Pitch 5: the same two say 20 m. Route length: bergsteigen.com says 100 m.",
     "today": "Your record of the route (the trusted record the end-to-end test scores against) says pitch 3 is 25 m, pitch 5 is 25 m and the route is 156 m. The test counts all three as conflicts.",
     "then": "Accept: your record is to be corrected to the sources' numbers (you make the change in your own record; nothing is changed for you). Reject: your record stands and the three rows stay marked as known differences. Either way no agent is tuned towards them.",
     "touches": ["your own record of climb 26 (only if you accept, and only by you)", "the end-to-end report (the rows are marked as judged)", "no agent, no prompt"],
     "safety": False},
    {"id": "e2e-26-approach-time",
     "title": "Climb 26: approach time, measured from different starting points",
     "asked": "Michel, 2026-12-06: \"Yes I will review, put it into the decisions\".",
     "page": "alpenverein.de: 3 Std. 30 Min. (from the valley). A blog: 1,5 h. bergsteigen.com: 0:15 Min. (from the hut).",
     "today": "The approach holds one time. Your record says 160 minutes. The test counts the sources as in conflict with it and with each other, although each may be right for its own starting point.",
     "then": "The approach can hold several times, each with the place it starts from in the page's words (\"from the hut\", \"from the car park\") and its quote. The approach agent returns every stated time with its start; none is chosen or added up by code. In Review you see them side by side.",
     "touches": ["the route record (approach.times, each with its start)", "the approach agent, its gold and scorer", "the review screen", "the end-to-end scorer (a time is compared only with a time from the same start)"],
     "safety": False},
    {"id": "grade-system-not-stated",
     "title": "A grade printed without its system (\"IV+\" with no \"UIAA\")",
     "asked": "Raised by the end-to-end run of climb 26, 2026-12-06. Your rule stands: a grade system is never inferred (\"V is not 5\").",
     "page": "Four of the six sources print IV, IV+ or 4+ and never name the scale. Your record says IV+ (UIAA).",
     "today": "The reader keeps the grade as printed with no system, which is right. The end-to-end test then counts \"IV+ (no system)\" against \"IV+ (UIAA)\" as a conflict: 6 of the 10 conflicts of that run.",
     "then": "The test gets a fourth verdict, \"same value, system not stated\", beside agreed, conflict and missing. Nothing is inferred and no record changes: the test only stops calling it a conflict. In Review such a grade keeps its \"no system\" mark and you choose the system.",
     "touches": ["the end-to-end scorer and its report", "no agent, no prompt, no route record"],
     "safety": False},
    {"id": "pitch-count-from-list",
     "title": "Pitch count when a page lists every pitch but never states the number",
     "asked": "Raised by the end-to-end run of climb 26, 2026-12-06: the one missing fact was the pitch count (5).",
     "page": "A topo lists pitches 1 to 5, each with its grade and length, and nowhere says \"5 pitches\".",
     "today": "The reader returns the five pitches and no count (it never derives one). Normalise already has a rule for this: a count is derived by code only when the listed pitch numbers are exactly 1 to n, and it is marked as derived. The end-to-end test does not use it, so the fact scores as missing.",
     "then": "The end-to-end test counts the code-derived count, shown as \"derived from the pitch list\", when no source states a number. Never for anything in the descent. No agent changes.",
     "touches": ["the end-to-end scorer and its report", "no agent, no prompt"],
     "safety": False},
    # -- from Michel's notes on the test answers of 2026-12-07 ---------------------------------
    {"id": "abseil-purpose",
     "title": "An abseil that is not the way down: escaping the route, or linking two parts of it",
     "asked": "Michel, 2026-12-07, on two descent answers: \"this is about escaping the route before completing it ... the descent is here: a via ferrata that you can use to go all the way back\", and \"at pitch 7 you need to do an 8 m abseil so you can reach another pitch and complete the route: this is not about abseiling for the descent\".",
     "page": "\"raggiunta la sosta, ci si può calare con due doppie da 27 metri\" (a way to retreat); \"rappel de 8 m\" inside the description of pitch 7.",
     "today": "The record has one place for abseils: the descent. An agent that finds an abseil anywhere on the page puts it there, so a retreat or a mid-route abseil is read as the way down. On the test this counted as a mistake, rightly.",
     "then": "Three separate places, each in the page's words with its quote: the descent (the way down after the top), retreat options (where the route can be abandoned and how), and abseils that are part of the climb (on which pitch, how long). The descent agent returns an abseil as descent only when the page says it is the way down; the others go to their own place and are shown apart in Review and in the safety check.",
     "touches": ["the route record (retreat options; an abseil on a pitch)", "the descent agent, its gold and scorer", "the review and safety-check screens"],
     "safety": True},
    {"id": "ropes-needed",
     "title": "How many ropes and of what kind (\"two half ropes of 50 m\")",
     "asked": "Michel, 2026-12-07, on three rope answers: \"yes 50 but also you have to have 2, climbing with half rope\".",
     "page": "\"2 mezze corde da 50 m\", \"corde à double 2 x 50 m\", \"two 60 m ropes\", \"50m-Einfachseil\" (a single rope).",
     "today": "The record holds one number, the rope length. \"50\" is stored whether the page asks for one single rope of 50 m or two half ropes of 50 m, which are very different things to carry and to abseil on.",
     "then": "Beside the length the record holds the number of ropes and their kind (single, half, twin), each only when the page states it, with its quote. Nothing is worked out from the abseil lengths. The safety check shows \"2 half ropes of 50 m\" as one line.",
     "touches": ["the route record (rope count and kind beside rope length)", "the descent and protection agents, their gold and scorers", "the data dictionary (rope kinds)", "the review and safety-check screens"],
     "safety": True},
    {"id": "route-warning",
     "title": "A warning the page gives about the whole route (\"strongly recommend not to climb this route\")",
     "asked": "Michel, 2026-12-07: \"it also says: Strongly recommend not to climb this route. That is something you do not want to miss when climbing\".",
     "page": "\"Strongly recommend not to climb this route\"; \"itinéraire déconseillé\"; \"via pericolosa, roccia marcia\".",
     "today": "Such a sentence may be copied inside a description, or caught as a hazard word by the conditions agent, or missed. Nothing guarantees it reaches you, and nothing marks the route.",
     "then": "A warning field of its own on the route: the page's sentence, word for word, with its quote and source. Any warning puts a mark on the route everywhere it is listed and a red row in the safety check that only you can clear. No agent decides whether the warning is justified.",
     "touches": ["the route record (warnings)", "the conditions agent (it returns them), its gold and scorer", "the review screen, the safety check and the published page"],
     "safety": True},
    {"id": "pitch-notes",
     "title": "The crux, and short words about a pitch (\"crux\", \"corto\", \"un paso explosivo\")",
     "asked": "Michel, 2026-12-07, on two grade answers: \"it says crux: it is important to take this on a route, as crux means the hardest section of the whole route ... you can have only one crux for a route even when multi-pitch\", and \"corto and un paso explosivo are also adjectives worth taking ... as long as it does not complicate too much\".",
     "page": "\"L6 4b (crux)\"; \"L2 5c corto, un paso explosivo\".",
     "today": "The grade is kept (5c, 4b). The words beside it stay in the pitch description if the description agent copied them; nothing marks which pitch is the crux.",
     "then": "Code marks a pitch as the crux when the page uses the word for it (crux, paso clave, passo chiave, Schlüsselstelle, pas clé), from a fixed word list, with the quote. If a page names more than one, all are kept and shown for you to settle: code never picks. The other short words stay in the pitch description as written; the terrain proposal above covers tagging them.",
     "touches": ["the route record (a crux mark on a pitch)", "a word list in five languages (code, with tests)", "the review screen", "no agent prompt"],
     "safety": True},
    # -- from the look at the approach agent on multi-pitch.com, 2026-12-08 --------------------
    {"id": "coordinate-order",
     "answered_in_chat": "Michel, 2026-12-08, asked in the Claude Code session because he could not open the browser: \"We always capture the original and code normalised after\". Not recorded on this screen: a human key is set and only he can record it.",
     "title": "Which number of a map point comes first: latitude or longitude",
     "asked": "Found on 2026-12-08 on the tuning pages of multi-pitch.com. Michel: \"3 goes to me\".",
     "page": "\"https://www.google.com/maps/place/44.961162,6.243941\" (Aiguille Dibona: latitude 44.96, longitude 6.24).",
     "today": "A map point is stored as two numbers in the order the agent returned them, and nothing says which is which. On that page the agent returned 6.243941 first; on four other pages of the same site it returned the latitude first. The checks only ask that both numbers are written in the quote, so both orders pass. A map that reads the pair the other way round puts the point in another country.",
     "then": "Every stored point is longitude first, then latitude (the order of the GeoJSON standard that the record's geometry already follows), and code sets it, not the agent. Code tells the two apart only from the page: a letter or word beside the number (N, S, E, W, lat, lon), or a map link of a known form (Google Maps \"place/lat,lon\", \"?loc=lat,lon\", OpenStreetMap \"#map=zoom/lat/lon\"), or a number above 90, which can only be a longitude. When the page gives none of these, the point is kept with the mark \"order not known\", is not drawn on a map, and is shown to you in Review to settle. Nothing is guessed from where the crag ought to be.",
     "touches": ["the extract checks (code sets the order and the mark)", "the route record (a mark on a point whose order is not known)", "the approach and descent scorers (order is scored)", "the review map", "the agents' instructions (one sentence: copy the numbers in the page's order)"],
     "safety": True},
    {"id": "terrain-steepness",
     "answered_in_chat": "Michel, 2026-12-08, asked in the Claude Code session because he could not open the browser: \"We do capturing everything and as we go along we build our dictionary its a human decision if add terms in there or not\". Not recorded on this screen: a human key is set and only he can record it.",
     "title": "Steepness words: overhanging, vertical, steep",
     "asked": "Michel, 2026-12-06, on terrain: \"you have stuff like slab, overhanging and what else\". Raised while building the terrain tags you accepted.",
     "page": "\"overhanging crack\", \"strapiombante\", \"leicht überhängend\", \"muro desplomado\", \"vertical wall\".",
     "today": "The terrain tags use the data dictionary's feature family (slab, face, crack, offwidth, chimney, corner, groove, arête, ridge, roof, bulge, flake, pillar, gully, ramp, tufa, pockets). It has no word for overhanging rock: the dictionary keeps steepness apart, as one value per route (Slab, Vertical, Overhanging), set by a curator. So \"overhanging crack\" is tagged crack and nothing else.",
     "then": "Code also tags steepness from the page's words, per pitch and per route, with the dictionary's three steepness values (slab, vertical, overhanging), in the same five languages. A route may carry several (a slab pitch and an overhanging pitch). It stays a filter made by code, never the curator's one value for the route and never a statement of a source. Reject if you would rather keep steepness as the curator's judgment only.",
     "touches": ["the terrain word catalogue (code, with tests)", "the review filters", "no agent prompt, no route record"],
     "safety": False},
    {"id": "descent-ways",
     "answered_in_chat": "Michel, 2026-12-08, asked in the Claude Code session because he could not open the browser: \"Accept\". Not recorded on this screen: a human key is set and only he can record it.",
     "title": "Every way down the page gives, of any kind: abseil, walk off, scramble, via ferrata",
     "asked": "Michel, 2026-12-07, saying no to \"a descent with two ways down\": \"there are multiple ways to descend, well 2 ways: 2 abseils or 1 of 50 m, so we need to make the system flexible and if a page states multiple ways to descend that is what we need to display, all of them; it could also say to scramble or walk around, that is very often happening that you have some alternatives; let's find those alternatives and put them in the test data as well\".",
     "page": "\"en 2 rápeles en la misma vía, o en un rápel de 50 m justo justo\"; \"abseil the route, or walk off left down the gully in 20 minutes\"; \"descent by the via ferrata, or 5 abseils on the Jean Aubert route\".",
     "today": "The descent holds one way down: one method, one abseil count, one rope length. With two ways the numbers are left empty (safe, but lost) and a second way on foot has no place at all.",
     "then": "The descent is a list of ways down. Each way is the page's own words with its quote, its kind (abseil, walk, scramble, down-climb, via ferrata: tagged by code from the page's words, as today) and its own numbers (abseils, rope length, time), each with its quote. One way on the page gives a list of one. Nothing is merged, ranked or chosen by code; Review and the safety check show every way, and you choose. The descent gold and the test get pages with two and three ways down, on foot as well as by abseil; the zero-tolerance marks hold for each way. This differs from the proposal you said no to in one thing: a way down need not be an abseil.",
     "touches": ["the route record (descent.ways replaces the single descent)", "the descent agent, its checks, its gold and its scorer", "the descent gold: pages with alternatives, found and confirmed by you", "the review and safety-check screens, the published page"],
     "safety": True},
    {"id": "approach-ways",
     "answered_in_chat": "Michel, 2026-12-08, asked in the Claude Code session because he could not open the browser: \"Accept\". Not recorded on this screen: a human key is set and only he can record it.",
     "title": "Every approach the page gives, each from its own starting point",
     "asked": "Michel, 2026-12-07, saying no to \"approach time from different starting points\": \"same here as we did for the descent, we just need to capture all the possible ways to approach it from different points, let's just capture all of them\".",
     "page": "\"From the valley 3 Std. 30 Min., from the hut 0:15 Min.\"; \"From Les Etages allow a few hours; or sleep at the Refuge du Soreiller, 20 minutes from the base\".",
     "today": "The approach holds one text and one time. A page with an approach from the valley and another from the hut gets one of them, or both run together.",
     "then": "The approach is a list of ways in. Each way is the page's own words with its quote, the place it starts from in the page's words, and its own time, parking and map points. One approach on the page gives a list of one. None is chosen, and no times are added up by code. The end-to-end test compares a time only with a time from the same start. This differs from the proposal you said no to in one thing: the whole approach is kept for each start, not only its time.",
     "touches": ["the route record (approach.ways replaces the single approach)", "the approach agent, its checks, its gold and its scorer", "the review screen and the published page", "the end-to-end scorer"],
     "safety": True},
    {"id": "protection-own-gear",
     "answered_in_chat": "Michel, 2026-12-08, asked in the Claude Code session while confirming protection pages: \"A new list: own gear\". Not recorded on this screen: a human key is set and only he can record it.",
     "title": "What the page says about placing your own gear, as its own list",
     "asked": "Michel, 2026-12-08, on the page 'Voie Salluard': sentences about own gear on one pitch have no list of their own; he chose a new list over putting them under style or leaving them out.",
     "page": "\"Ici des micros friends sont bien utiles.\"; \"une fissure qui prend bien les friends #4\"; \"wenig Bohrhaken riss beschützen\" (few bolts, protect the crack yourself); \"Se prête très bien à la pose de friends.\"",
     "today": "Protection has three lists: belays, fixed gear, and how the route is protected overall. A sentence about placing your own gear on a pitch goes under the overall list or is lost. On the ten pages he confirmed in chat, such sentences were put under the overall list for want of a better place.",
     "then": "A fourth list, own gear: the page's sentences about placing your own protection, each word for word with its quote and, where the page ties it to a pitch, that pitch. Whole-route sentences that say own gear is needed, useless or optional stay under the overall list too (his rule of the same day). Nothing is worked out: a gear list with no sentence about placing it is not a statement. The pages already confirmed are shown to him again with the sentences moved.",
     "touches": ["the route record (protection.own_gear)", "the protection agent's prompt and answer format: its gate closes until a new test", "its checks, gold and scorer", "the facts queue (a fourth list to confirm)", "the review screen and the published page"],
     "safety": True},
    # -- from the look at the test research's pictures, 2026-12-12 ---------------------------------
    {"id": "pictures-label-all-credit",
     "answered_in_chat": "Michel, 2026-12-12, asked in the Claude Code session what to do next about pictures: \"Label all and add credit everything\". Not recorded on this screen: a human key is set and only he can record it.",
     "title": "Label every captured picture, and carry the credit printed on it",
     "asked": "Michel, 2026-12-12, on the test research: what to do next about pictures.",
     "page": "306 pictures captured. The readers linked pictures on 25 of 83 drafts. One topo is tagged open licence from its page while its own caption credits another site.",
     "today": "The picture agent had never been run. A picture takes its rights and credit from the page it sits on, even when that page republished it from someone else. Pictures the readers did not link are not shown in review.",
     "then": "The picture agent labels every captured picture and its label is kept per picture. It also copies any credit printed on the picture, word for word, or nothing. The published tag shows that printed credit next to the page's credit, and says so when it does not name the page's site: such pictures are listed for you to look at. The recorded rights never change by themselves. In review each draft offers the pictures of its own pages that no reader linked. A person may attach one to the route, a pitch, the approach, the parking or the descent. Nothing is attached by the app.",
     "touches": ["the picture agent's prompt and answer format: its gate closes until a new test", "its scorer and gold", "a picture labels file per research", "the review decisions (attached pictures)", "the curated record (attached_by on a picture)", "the review screen and the published page"],
     "safety": True},
    # -- from the end-to-end publishing run on a test copy, 2026-12-12 --------------------------
    {"id": "descent-quote-with-credit",
     "answered_in_chat": "Michel, 2026-12-12, asked in the Claude Code session: \"Quote with credit\". Not recorded on this screen: a human key is set and only he can record it.",
     "title": "A descent from a copyrighted page, published in the page's own words",
     "asked": "Found on 2026-12-12 in an end-to-end run on a test copy: publishing refused every value that copies copyrighted prose word for word, while the safety check wants the descent in the page's own words. Most routes from copyrighted pages could not carry their descent.",
     "page": "A guidebook site's descent sentence of ten words or more, picked as it stands in Review.",
     "today": "Publish refuses the route (\"verbatim copy of copyrighted prose: rewrite it\"). A person must type the descent again in other words, which is where a wrong number can creep in.",
     "then": "Descent, abseil and rope facts (the descent fields, ways down and stations, abseils, abseil count, rope length, ropes, retreat, abseils on the route) may be published in the page's exact words, as a quote with the source named. The value keeps its attribution and evidence quote, and gains one mark: quoted_from, the site and page it is quoted from. The published pages show it as a quote with the site's name. Every other text (description, history, approach, access) is still refused when copied. The safety check is unchanged.",
     "touches": ["the route record (one optional mark on a value: quoted_from)", "the publish check", "the published page and the multi-pitch.com view"],
     "safety": True},
    {"id": "names-grades-not-copied-text",
     "answered_in_chat": "Michel, 2026-12-12, asked in the Claude Code session: \"Leave them out\". Not recorded on this screen: a human key is set and only he can record it.",
     "title": "Names and grades are facts, not copied text",
     "asked": "Found on 2026-12-12 in the same run: a route whose name is eight words or more was refused for copying its own name.",
     "page": "A route name of eight words or more on a copyrighted page.",
     "today": "The copied text check reads names and grades like prose, so a long name is refused as a copy.",
     "then": "Names (route, crag, sector, other names), grades (route, pitch, proposed) and first ascent names are never checked as copied text. Descriptions and other prose still are.",
     "touches": ["the publish check only"],
     "safety": False},
    {"id": "same-name-warn-and-ask",
     "answered_in_chat": "Michel, 2026-12-12, asked in the Claude Code session: \"Warn and ask\". Not recorded on this screen: a human key is set and only he can record it.",
     "title": "A route published twice under the same name",
     "asked": "Found on 2026-12-12 in the same run: one route name was published three times, under slugs with a hash on the end, and nothing warned.",
     "page": "Three published records with one name in one research.",
     "today": "Publish writes a second record with the same name and says nothing.",
     "then": "When a published route with the same name (folded as matching folds names: case, accents, punctuation) is in the same crag or anywhere in the research, publishing shows it beside the new one and waits for your answer. Same route: it is not published, and you merge the two in Match. A different route with the same name: you write a note of a few words, and the answer, with your name and the time, is kept beside the draft and with the record, so it is not asked again. A new version of the same record is never asked.",
     "touches": ["the route record (same_name_answers)", "the publish check and the publish screen", "the inbox"],
     "safety": False},
    {"id": "unknown-crag-you-place-it",
     "answered_in_chat": "Michel, 2026-12-12, asked in the Claude Code session: \"You place it first\". Not recorded on this screen: a human key is set and only he can record it.",
     "title": "A route no source places at a crag, and crags spelled two ways",
     "asked": "Found on 2026-12-12 in the same run: many drafts landed in a folder called unknown-crag, and near twin crag folders exist (one crag spelled two ways).",
     "page": "A route page that names no crag the app can match, and two crag names one letter apart.",
     "today": "The route is published under unknown-crag, flagged on the Published screen, with no position on the map. Twin folders are listed in a note and nothing more.",
     "then": "A draft with no known crag waits for you in Review: pick a crag from the research's roster (or one its sources name), or mark the crag not known with a note. A picked crag moves the route there and gives it the crag's position on the map. Two crag folders with nearly the same name are one question: same crag or not. If the same, you pick the name and the routes of both go under it. The app never picks a crag or joins folders by itself.",
     "touches": ["the route record (crag_placement)", "crag groups (main: the name you picked)", "the review and publish checks", "the inbox and a crag questions screen"],
     "safety": True},
    {"id": "website-fields-from-stated-words",
     "answered_in_chat": "Michel, 2026-12-12, asked in the Claude Code session: \"Everything, you fill the rest\". Not recorded on this screen: a human key is set and only he can record it.",
     "title": "The multi-pitch.com fields the record had no place for",
     "asked": "Found on 2026-12-12: the multi-pitch.com view left about twenty fields empty because the record had no place for them (flags, compass face, approach difficulty, British grade parts, guidebooks, references).",
     "page": "A published route whose page says \"accessible at low tide\", \"Orientación Sur\" and \"easy approach\".",
     "today": "Those fields read \"the record has no place for it\". Facing and seepage show only as words under conditions.",
     "then": "Flags (tidal, seepage, polished, loose, grass ledges, traverse, boat) are facts filled only when a page says so in words, with the quote. The conditions reader states the first six, the approach reader the boat and the approach difficulty in words. A flag stands only when its quote holds a word of the vocabulary for it, and \"no\" only with a word of negation. A flag no page states is \"not stated\", never \"no\". Traverse and boat words wait on the words queue for you. The abseil flag comes from the descent the record already holds. The compass face and the approach difficulty fill only through explicit tables of printed words a person can extend; other words stay as words. The British trad and tech grades fill only when the grade is printed with both parts. The cross system grade number stays empty: it would be a conversion. Guidebooks come from the research's own guidebook list, references from the pages the values came from. You can fill or correct any of these in review as your own value, marked as entered by you.",
     "touches": ["the conditions and approach readers' prompts and answer formats: their gates close until a new test", "the page record (flags, approach difficulty)", "the draft and the route record (a flag on a value, website fields typed in review)", "the vocabulary queue (traverse and boat words)", "the review screen, the published page and the multi-pitch.com view"],
     "safety": True},
    {"id": "out-of-date-mark-both",
     "answered_in_chat": "Michel, 2026-12-12, asked in the Claude Code session: \"Mark both\". Not recorded on this screen: a human key is set and only he can record it.",
     "title": "When something upstream changes after a decision or after publishing",
     "asked": "Found on 2026-12-12 in a trace of the code: a change upstream was mostly not noticed downstream. Only the safety check and confirmed matches noticed one.",
     "page": "A route published from two pages, then one page read again with a new length, a match rejected, or a draft moved to another crag.",
     "today": "A review decision keeps the value it was made on, even when the draft now says something else. A published route never learns that its draft, its match or its decisions changed. A record left in an old crag folder stays published.",
     "then": "A review decision is marked out of date when the value behind it changes, gone when its field or source is gone, and new information when a source adds a value. You look again and confirm it or change it. A published route is marked out of date when its draft, match or decisions change, and left behind when its draft moved or is gone. A route published before this check reads not known. The marks show in review, on the publish screen, on the Published list and map, on the route card and page, and in the inbox. Nothing changes by itself and nothing is blocked: you look again and publish.",
     "touches": ["the review decisions (what each was decided on)", "the route record (built_from)", "the review, publish and Published screens and the multi-pitch.com view", "the inbox"],
     "safety": True},
    # -- second round of answers, 2026-12-12 ---------------------------------------------------
    {"id": "protection-approach-quote-with-credit",
     "answered_in_chat": "Michel, 2026-12-12, asked in the Claude Code session: \"Protection and approach\". Not recorded on this screen: a human key is set and only he can record it.",
     "title": "Protection, gear, approach and parking from a copyrighted page, published in the page's own words",
     "asked": "Found on 2026-12-12 on a test copy after the descent quote rule: 18 of 30 refused routes were still refused, for copied approach, protection, parking, description, conditions or access text.",
     "page": "A guidebook site's approach step, parking line or protection sentence of eight words or more, picked as it stands in Review.",
     "today": "Only descent, abseil, rope and retreat facts may keep the page's words. A copied approach, parking, gear or protection value is refused (\"verbatim copy of copyrighted prose: rewrite it\"), and a person must type it again in other words.",
     "then": "Protection (every list, own gear too), gear, approach (text, time, steps, ways, difficulty) and parking join the descent on the credited quote list. They are safety facts, and exact words are safest. The same rule as the descent: the value was picked from a source, its own page holds the words, it gains quoted_from, and the published pages show it as a quote with the site's name. Descriptions, history, conditions text, flags, access text, restriction text and pitch descriptions are still refused when copied, and are written in other words. A value a person typed that copies a page is still refused.",
     "touches": ["the publish check (the quote list)", "the published page and the multi-pitch.com view (the quote shown on these fields)"],
     "safety": True},
]


class ProposalError(Exception):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# --- proposed changes --------------------------------------------------------------

def _changes_doc() -> dict:
    return store.read_json(CHANGES_FILE) if store.exists(CHANGES_FILE) else {"decisions": {}, "history": []}


def changes() -> dict:
    dec = _changes_doc()["decisions"]
    rows = [{**c, "decision": dec.get(c["id"])} for c in CHANGES]
    waiting = [r["id"] for r in rows if not r["decision"] or r["decision"]["decision"] == "more_context" and r["decision"].get("answered")]
    return {"changes": rows, "waiting": waiting, "decisions": DECISIONS, "where": CHANGES_FILE,
            "accepted": [r["id"] for r in rows if r["decision"] and r["decision"]["decision"] == "accept"]}


def decide_change(actor: dict, id_: str, decision: str, note: str | None = None) -> dict:
    if id_ not in {c["id"] for c in CHANGES}:
        raise ProposalError(f"no proposed change called {id_!r}")
    if decision not in DECISIONS:
        raise ProposalError(f"decision must be one of {', '.join(DECISIONS)}")
    note = (note or "").strip()
    if decision != "accept" and len(note) < MIN_NOTE:
        raise ProposalError("say in a few words why, or what you want to know")
    doc = _changes_doc()
    entry = {"decision": decision, "note": note or None, "actor": actor, "at": _now()}
    doc["decisions"][id_] = entry
    doc["history"].append({"id": id_, **entry})
    store.write_json(CHANGES_FILE, doc)
    return {"id": id_, **entry, "waiting": changes()["waiting"]}


# --- corrections made on live researches ----------------------------------------------

def _typed(values) -> list:
    """The values of a decision the person typed (review._typed marks them)."""
    return [v for v in values or [] if isinstance(v, dict) and v.get("entered_by_curator")]


def _decision_files() -> list[str]:
    return sorted(k for k in store.list_keys("research") if k.endswith(".decisions.json") and "/draft/" in k)


def _candidates(draft: dict | None, field: str, pitch) -> list[dict]:
    """What the sources held for this field: each candidate's value, its site and its quote."""
    from research.stages import review
    if not draft:
        return []
    try:
        df = review.draft_field(draft, field, pitch)
    except LookupError:
        return []
    out = []
    for c in df.get("candidates") or []:
        rec = c.get("record") or ""
        site = rec.split("/extract/", 1)[1].split("/", 1)[0] if "/extract/" in rec else None
        ev = review.evidence_of(c.get("original"))
        out.append({"value": c.get("value"), "source": site, "record": rec,
                    "quote": next((e.get("quote") for e in ev or [] if e.get("quote")), None)})
    return out


def corrections() -> dict:
    """Every field of every research where the person typed a value (review.decide with
    choice "type", or a typed value among "several"), beside what the sources' candidates
    held, with the decision on whether it is a lesson."""
    doc = store.read_json(CORRECTIONS_FILE) if store.exists(CORRECTIONS_FILE) else {}
    rows = []
    for k in _decision_files():
        dec = store.read_json(k)
        fields = dec.get("fields") if isinstance(dec, dict) else None
        if not isinstance(fields, dict):
            continue
        draft_key = dec.get("draft")
        draft = store.read_json(draft_key) if draft_key and store.exists(draft_key) else None
        for target, d in fields.items():
            if not isinstance(d, dict) or d.get("choice") not in ("type", "several"):
                continue
            typed = _typed(d.get("values"))
            if not typed:
                continue
            key = f"{k}|{target}"
            rows.append({"key": key, "research": dec.get("research_id"), "draft": draft_key,
                         "route": (draft or {}).get("route") or (draft_key or "").rsplit("/", 1)[-1].removesuffix(".json"),
                         "crag": (draft or {}).get("crag"),
                         "field": d.get("field"), "pitch": d.get("pitch"),
                         "yours": [v.get("value") for v in typed], "note": d.get("note"),
                         "by": (d.get("actor") or {}).get("name"), "at": d.get("at"),
                         "candidates": _candidates(draft, d.get("field"), d.get("pitch")),
                         "decision": doc.get(key)})
    rows.sort(key=lambda r: r["at"] or "", reverse=True)
    return {"corrections": rows, "waiting": [r["key"] for r in rows if not r["decision"]], "uses": USES, "where": CORRECTIONS_FILE}


def decide_correction(actor: dict, key: str, use: str, note: str | None = None) -> dict:
    if use not in USES:
        raise ProposalError(f"use must be one of {', '.join(USES)}")
    row = next((r for r in corrections()["corrections"] if r["key"] == key), None)
    if row is None:
        raise ProposalError(f"no such correction: {key}")
    doc = store.read_json(CORRECTIONS_FILE) if store.exists(CORRECTIONS_FILE) else {}
    doc[key] = {"use": use, "note": (note or "").strip() or None, "by": actor.get("name"), "at": _now(),
                "research": row["research"], "route": row["route"], "field": row["field"], "pitch": row["pitch"],
                "yours": row["yours"], "candidates": row["candidates"]}
    store.write_json(CORRECTIONS_FILE, doc)
    return {"key": key, **doc[key], "waiting": len(corrections()["waiting"])}


def tuning_cases() -> list[dict]:
    """The lessons a person confirmed: tuning material only, never scored by a gate."""
    doc = store.read_json(CORRECTIONS_FILE) if store.exists(CORRECTIONS_FILE) else {}
    return [{"key": k, **v} for k, v in doc.items() if v.get("use") == "tuning"]


if __name__ == "__main__":
    import json
    c = changes()
    print(json.dumps({"changes": {r["id"]: (r["decision"] or {}).get("decision") for r in c["changes"]},
                      "notes": {r["id"]: r["decision"].get("note") for r in c["changes"] if r["decision"] and r["decision"].get("note")},
                      "tuning_cases": tuning_cases()}, indent=1, ensure_ascii=False))
