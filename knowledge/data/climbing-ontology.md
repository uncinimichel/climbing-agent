# The climbing vocabulary of the research app

> **This page is made from the code, not written by hand.** Every table below is printed from the
> objects the research app runs on (`research/climbtypes.py`, `research/grades.py`,
> `research/conditions.py`, `research/grades_ladder.json`, `research/stages/extract.py`, `research/core/schemas/`). A test
> (`research/tests/test_ontology.py`) fails when this page and the code differ, so the two cannot
> drift apart. To change a value, change the code and run `python -m research.ontology`.

Three rules hold everywhere on this page:

- **The source's own words are kept.** A code below only names what those words say, so records in different languages can be compared and filtered.
- **Nothing is made up.** A word the lists do not know gives no code; a route whose source names no kind has none.
- **Systems stay distinct.** A grade is read only on its own scale: V is not 5.

## 1. Kinds of climbing

How a route is climbed and protected. The codes are the project's data dictionary
([taxonomy](taxonomy.md), family `discipline`). "In dictionary" is checked against
`taxonomy-values.json` when this page is made.

| Code | What it is | In dictionary | Words that name it (English, French, Italian, German, Spanish) |
|---|---|---|---|
| `trad` | the leader places and removes the protection | yes | trad, traditional, adventure climbing, terrain d'aventure, terrain d aventure, tradizionale, clean climbing, klassisch, clasica, clásica, autoproteccion, autoprotección, a proteggere, da proteggere |
| `sport` | protected by bolts already in place | yes | sport, sport climbing, bolted, sportive, sportiva, deportiva, sportklettern, sportkletterei, equipada, équipée, attrezzata, spittata, plaisir |
| `bouldering` | short problems climbed without a rope, above pads | yes | boulder, bouldering, escalade de bloc, búlder, bulder, sassismo |
| `aid` | progress by pulling or standing on gear | yes | aid, aid climbing, artificial, artificielle, artif, artificiale, technisch, technische kletterei, escalada artificial |
| `tr` | top rope: climbed with the rope already through an anchor above | yes | top rope, top-rope, toprope, moulinette, in moulinette, top roping |
| `deepwatersolo` | climbed without a rope above deep water | yes | deep water solo, deep water soloing, dws, psicobloc, psicobloque |
| `alpine` | a mountain route over rock, snow or ice, where reaching the top and getting down are part of it | yes | alpine climbing, alpine route, alpinism, alpinisme, alpinismo, alpinklettern, hochtour, rocher haute montagne, roccia alta montagna, roca alta montaña, mountaineering |
| `ice` | frozen waterfalls and ice | yes | ice climbing, ice route, icefall, cascade de glace, eisklettern, eisfall, cascata di ghiaccio, escalada en hielo |
| `mixed` | rock and ice together, climbed with ice tools | yes | mixed climbing, mixed route, escalade mixte, terrain mixte, misto, mixedklettern |
| `snow` | snow climbing | yes | snow climbing, snow route, course de neige, via di neve, schneetour, firnflanke |
| `via-ferrata` | a route fixed with cables, rungs and ladders | yes | via ferrata, ferrata, klettersteig, vía ferrata, via ferrada |
| `scrambling` | easy climbing where the hands are used, usually without a rope | yes | scramble, scrambling, grimpée, kraxeln, trepada, facile arrampicata |
| `free-solo` | climbed alone without a rope or protection | yes | free solo, free soloing, solo intégral, solo integral |
| `winter` | a rock or mixed route climbed in winter conditions | yes | winter climbing, winter route, scottish winter, hivernale, invernale, winterbegehung |

### Proposed kinds (recognised, not yet accepted into the dictionary)

| Code | What it is | In dictionary | Words that name it |
|---|---|---|---|
| `dry-tooling` | climbing with ice axes and crampons where there is no ice: outdoors mostly on rock walls and in large caves, indoors on walls with special holds | no | dry tooling, drytooling, dry-tooling |

## 2. Form: one pitch or several

A property of the route, not a kind of climbing.

| Code | What it is | In dictionary | Words that name it |
|---|---|---|---|
| `single-pitch` | one rope length | yes | single pitch, single-pitch, couenne, monotiro, einseillänge, einseillängen, una longitud, un largo |
| `multi-pitch` | several rope lengths | yes | multi-pitch, multi pitch, multipitch, grande voie, grandes voies, via lunga, vie lunghe, mehrseillängen, mehrseillänge, mehrseillängenroute, varios largos, ruta de varios largos, via de varios largos, vía larga |
| `big-wall` | a long route that normally takes more than a day on the wall | yes | big wall, bigwall, grande parete, gran pared |

## 3. Protection

### Protection style: the one derived value

`gear`, `bolted` or `mixed`, derived by code from the page's words and always shown with the words it
came from, never as something the source states. The rule (Michel, 2026-12-05): a route you are told
to bring nuts and cams for is trad, with or without some protection already in place.

| The page names | Style | Kind derived |
|---|---|---|
| leader protection to bring, nothing in place | `gear` | `trad` |
| leader protection to bring and protection in place | `mixed` | `trad` |
| a "partly equipped" phrase, with leader protection to bring | `mixed` | `trad` |
| a "partly equipped" phrase alone | `mixed` | none |
| protection in place only | `bolted` | none |
| neither | not stated | none |

| Word list | Words |
|---|---|
| Leader protection to bring (`RACK_WORDS`) | nuts, nut, wires, stoppers, hexes, cams, cam, camalots, camalot, friends, friend, fisureros, fisurero, empotradores, coinceurs, coinceur, câblés, cables, dadi, nut e friend, klemmkeile, keile, klemmgeräte, rack, trad rack, aliens, totems, tricams, micros |
| Protection in place (`FIXED_WORDS`) | bolt, bolts, bolted, parabolt, parabolts, spit, spits, químico, químicos, quimicos, chapa, chapas, bohrhaken, klebehaken, goujon, goujons, broche, broches, piton, pitons, pitón, pitones, peg, pegs, clavo, clavos, chiodo, chiodi, haken, normalhaken, fix, fixe, equipada, équipée, équipé, attrezzata, eingerichtet, resinati |
| Partly equipped (`PARTLY_WORDS`) | mixed trad, partly bolted, partially bolted, partly equipped, semiequipada, semi-equipada, semi equipada, semiequipado, partiellement équipé, partiellement équipée, parzialmente attrezzata, teilweise eingerichtet, da integrare, à compléter, a completar |

### Protection statements on a record

How the route is protected, only as the source states it (a safety section, like the descent): `style` the route as a whole, `fixed_gear` gear in place on the pitches, `belays` the belays and anchors on the way up, `own_gear` what the source says about placing your own protection on a pitch (since 2026-12-09; absent on older records). An empty list means the source does not say, never 'trad'. Absent on records written before 2026-12-04.

| Part | Holds |
|---|---|
| `style` | how the route as a whole is protected |
| `fixed_gear` | gear in place on the pitches |
| `belays` | the belays and anchors on the way up |
| `own_gear` | what the source says about placing your own protection on a pitch |

One statement about how a route is protected: value = the source's own words, with its quote. `tags` are attached by code only, from keywords in those words (bolt, piton, thread, chain, own_gear); they are never a category the source states.

| Tag | Keywords that attach it |
|---|---|
| `bolt` | parabolt, parabolts, bolt, bolts, bolted, spit, spits, químico, químicos, quimico, quimicos, chapa, chapas, bohrhaken, klebehaken, fix, fixe, goujon, goujons, broche, broches, resinati |
| `piton` | clavo, clavos, pitón, pitones, piton, pitons, peg, pegs, chiodo, chiodi, haken, normalhaken |
| `thread` | thread, threads, sling, slings, cordino, cordinos, cordini, cinta, cintas, clessidra, clessidre, sanduhr, sanduhren, lunule, lunules, baga, bagas, puente, puentes |
| `chain` | chain, chains, cadena, cadenas, catena, catene, kette, ketten, chaîne, maillon, maillons, anilla, anillas, ring, rings, anello, anelli |
| `own_gear` | friends, friend, fisureros, nuts, cams, camalots, wires, desequipada, desequipado, clean, trad, autoprotección, selbst, attrezzare, integrare, proteggere, équiper, coinceurs, keile |

## 4. Rock

| Code | In dictionary | Words that name it |
|---|---|---|
| `limestone` | yes | limestone, calcaire, calcare, kalk, kalkstein, caliza, calcari |
| `dolomite` | yes | dolomite, dolomie, dolomia, dolomit, dolomía |
| `granite` | yes | granite, granit, granito |
| `gneiss` | yes | gneiss, gneis |
| `sandstone` | yes | sandstone, grès, gres, arenaria, sandstein, arenisca |
| `gritstone` | yes | gritstone, grit |
| `conglomerate` | yes | conglomerate, conglomerat, conglomérat, conglomerato, konglomerat, conglomerado, pouding, poudingue, puddingstone |
| `quartzite` | yes | quartzite, quartzit, cuarcita, quarzite |
| `schist` | yes | schist, schiste, scisto, schiefer, esquisto |
| `slate` | yes | slate, ardoise, pizarra, ardesia |
| `basalt` | yes | basalt, basalte, basalto |
| `rhyolite` | yes | rhyolite, riolite, rhyolith, riolita |
| `dolerite` | yes | dolerite, dolérite, dolerit |
| `gabbro` | yes | gabbro, gabro |
| `andesite` | yes | andesite, andesit, andesita |
| `phonolite` | yes | phonolite, phonolith, fonolite |
| `chalk` | yes | chalk, craie, kreide, creta |
| `volcanic` | yes | volcanic, volcanique, vulcanico, vulkanisch, volcánica, tuff, tufo |
| `trachyte` | yes | trachyte, trachite, trachyt, traquita |
| `migmatite` | yes | migmatite, migmatit |
| `molasse` | yes | molasse, mollasse, mollasse calcaire, mollasse_calcaire |

### Proposed rocks (named by Camptocamp's rock list, not yet in the dictionary)

| Code | In dictionary | Words that name it |
|---|---|---|

## 5. Coded values of the databases

A database's own coded value, read by the scraper, never by an agent. An empty result means the
value names no kind (Camptocamp's `rock_climbing` says only that it is rock climbing).

| Site | Field | Value | Kind or form |
|---|---|---|---|
| camptocamp | `climbing_outdoor_type` | `single` | `single-pitch` |
| camptocamp | `climbing_outdoor_type` | `multi` | `multi-pitch` |
| camptocamp | `climbing_outdoor_type` | `bloc` | `bouldering` |
| camptocamp | `climbing_outdoor_type` | `psicobloc` | `deepwatersolo` |
| camptocamp | `activities` | `rock_climbing` | none |
| camptocamp | `activities` | `mountain_climbing` | `alpine` |
| camptocamp | `activities` | `ice_climbing` | `ice` |
| camptocamp | `activities` | `snow_ice_mixed` | `mixed` |
| camptocamp | `activities` | `via_ferrata` | `via-ferrata` |
| osm | `climbing:sport` | `yes` | `sport` |
| osm | `climbing:trad` | `yes` | `trad` |
| osm | `climbing:boulder` | `yes` | `bouldering` |
| osm | `climbing:toprope` | `yes` | `tr` |
| osm | `climbing:ice` | `yes` | `ice` |
| osm | `climbing:mixed` | `yes` | `mixed` |
| osm | `climbing:deepwater` | `yes` | `deepwatersolo` |
| osm | `climbing:aid` | `yes` | `aid` |
| osm | `climbing:multipitch` | `yes` | `multi-pitch` |
| osm | `climbing:dry` | `yes` | `dry-tooling` |
| ukc | `gradetype+gradesystem` | `2+2` | `trad` |
| ukc | `gradetype+gradesystem` | `3+6` | `sport` |

## 6. Grades

A grade keeps the passage the source prints (`original`) and, beside it, the parts read from it. A
symbol alone is often ambiguous (`E1`, `D`, `II`, `6+`), so the catalogue answers "which scales could
this be", never "which one it is"; the reader of the page picks, and code refuses a pick the
catalogue rules out.

### The parts of a grade

| Part | What it holds | Scales it may hold | Closed list |
|---|---|---|---|
| `free` | free-climbing grades as printed, each with its system (french, uiaa, yds, uk_technical, ewbank ...) | `french`, `french_roman`, `uiaa`, `uiaa_arabic`, `yds`, `uk_technical`, `ewbank`, `saxon`, `nordic`, `brazilian`, `font`, `v_scale` |  |
| `obligatory` | the hardest free grade that cannot be avoided by pulling on gear ("6a obl.", the 6a of "7a>6a") | `french`, `french_roman`, `uiaa`, `uiaa_arabic`, `yds`, `uk_technical`, `ewbank`, `saxon`, `nordic`, `brazilian`, `font`, `v_scale` |  |
| `aid` | aid grade (A0 ... A5, C0 ... C5) | `aid` | yes |
| `alpine` | overall alpine grade (F, PD, AD, D, TD, ED ...) | `alpine`, `alpine_german` |  |
| `british_adjectival` | British adjectival grade (M, D, VD, S, HS, VS, HVS, E1 ...) | `british_adjectival` |  |
| `commitment` | commitment or engagement grade (I ... VI) | `commitment` | yes |
| `objective_danger` | objective danger (X1 ...) | `objective_danger` | yes |
| `equipment` | quality of the gear in place (P1, P1+, P2 ...) | `equipment` | yes |
| `exposure` | exposure (E1 ... on the Camptocamp scale) | `exposure` | yes |
| `other` | any other grade printed in the passage (ice, mixed, seriousness letters ...) | any |  |
| `unassigned` | grade symbols the passage prints that no part holds (found by code): the reading is incomplete and a person should look |  |  |

A closed list means a symbol the catalogue does not know cannot be that part (an "E" beside a
compass direction is East, not an exposure grade).

### The scales the catalogue recognises

**Free climbing**

| Scale | What it is, with examples |
|---|---|
| `french` | French sport: 4, 5+, 6a, 7b+ |
| `french_roman` | French and Spanish lower grades written in roman: IV+, V-, V, V+ (then 6a) |
| `uiaa` | UIAA roman: IV+, VI-, VIII |
| `uiaa_arabic` | UIAA in figures: 6+, 7- |
| `yds` | Yosemite Decimal: 5.9, 5.10a, 5.11+ |
| `uk_technical` | British technical: 4c, 5b, 6a |
| `ewbank` | Ewbank (Australia, New Zealand, South Africa): 14, 22 |
| `saxon` | Saxon: VIIb, IXa |
| `nordic` | Norwegian and Swedish: 5-, 6+ |
| `brazilian` | Brazilian: VIsup, 7a |
| `font` | Fontainebleau boulder: 6A, 7C+ |
| `v_scale` | Hueco boulder: V4, V10 |

**Overall and seriousness**

| Scale | What it is, with examples |
|---|---|
| `alpine` | Alpine overall (IFAS): PD+, AD, TD-, ED2 |
| `alpine_german` | Alpine overall, German letters: WS+, ZS, SS- |
| `british_adjectival` | British adjectival: VD, HS, VS, HVS, E3 |
| `commitment` | Commitment or engagement: I to VII |
| `objective_danger` | Objective danger (Camptocamp): X1 to X5 |
| `equipment` | Gear in place (Camptocamp): P1, P1+, P2 |
| `exposure` | Exposure (Camptocamp): E1 to E6 |
| `yds_protection` | Protection (North America): PG13, R, X |

**Other media**

| Scale | What it is, with examples |
|---|---|
| `aid` | Aid: A0, A2+, C1 |
| `ice` | Ice: WI4, AI3 |
| `mixed` | Mixed and dry tooling: M6, D8 |
| `via_ferrata` | Via ferrata (Hüsler): K1 to K6 |
| `hiking` | Alpine hiking (SAC): T4 |

The exact pattern each scale accepts (a symbol must match the whole pattern):

```
french               [Ff]?[1-9](?:[abcABC]\+?|\+)?
french_roman         (?:III|II|I|IV|V)[+-]?
uiaa                 (?:XII|XI|X|IX|VIII|VII|VI|V|IV|III|II|I)[+-]?
uiaa_arabic          (?:1[0-2]|[1-9])[+-]?
yds                  5\.(?:1[0-5]|\d)(?:[abcd](?:/[abcd])?|[+-])?
uk_technical         [1-7][abc]
ewbank               (?:[1-3]\d|[1-9])
saxon                (?:XII|XI|X|IX|VIII|VII)[abc]
nordic               [3-9][+-]
brazilian            (?:(?:XII|XI|X|IX|VIII|VII|VI|V|IV|III|II|I)sup|(?:[1-9]|1[0-3])[abc])
font                 [Ff]?[3-9][ABC]\+?
v_scale              V(?:B|1[0-7]|\d)[+-]?
alpine               (?:F|PD|AD|D|TD|ED|ABO|EX)[+-]?|ED[1-7]
alpine_german        (?:L|WS|ZS|S|SS|AS)[+-]?|AS[1-7]
british_adjectival   (?:M|D|HD|VD|HVD|MS|S|HS|MVS|VS|HVS|XS|E(?:1[0-2]|[1-9]))[+-]?
commitment           (?:VII|VI|V|IV|III|II|I)
objective_danger     X[1-5]
equipment            P[1-4]\+?
exposure             E[1-6]
yds_protection       (?:G|PG|PG-?13|R|X|R/X)
aid                  [AC][0-6][+-]?
ice                  (?:WI|AI)\d{1,2}[+-]?
mixed                (?:M|D)\d{1,2}[+-]?
via_ferrata          K[1-6]
hiking               T[1-6][+-]?
```

### The difficulty ladder

One internal difficulty ladder for free climbing, anchored on the UIAA scale. Rewritten 2026-12-04 from two published comparison tables that agree with each other (see sources); a cell the tables leave blank is placed between its neighbours. Every conversion is approximate. Systems stay distinct: a symbol is placed only by the table of its own system, so a roman numeral is never read as a French numeral (V is not 5) and a French-style roman grade (Spanish 'V+') is not placed at all. French plain numerals without a letter (4, 4+, 5, 5+) are read as the middle of their letter grades. Aid grades are on their own scale and never mixed with free grades. British adjectival grades are read when a source states them, never produced by a conversion.

Scale: UIAA-anchored: UIAA I = 1 ... XII = 12; a '+' or '-' is one third of a grade.

Sources:

- [Wikipedia, Grade (climbing), Free climbing comparison table (main sources: Rockfax grade table 2021, theCrag 2023, American Alpine Journal)](https://en.wikipedia.org/wiki/Grade_(climbing)#Free_climbing_comparison), read 2026-12-04
- [Mountain Project, International Climbing Grade Comparison Chart](https://www.mountainproject.com/international-climbing-grades), read 2026-12-04

| position | `uiaa` | `french` | `yds` | `uk_technical` | `uk_adjectival_typical` | `ewbank` |
|---|---|---|---|---|---|---|
| 1 | I | 1 |  | 1a | M | 1 |
| 1.25 |  |  |  |  |  | 2 |
| 1.33 | I+ |  |  | 1b |  |  |
| 1.5 |  |  | 5.0 |  |  | 3 |
| 1.67 | II- |  |  | 1c |  |  |
| 1.75 |  |  |  |  |  | 4 |
| 2 | II | 2 | 5.1 | 2a |  | 5 |
| 2.25 |  |  |  |  |  | 6 |
| 2.33 | II+ |  |  | 2b |  |  |
| 2.5 |  |  | 5.2 |  | D | 7 |
| 2.67 | III- |  |  | 2c |  |  |
| 3 | III | 3 , 3a | 5.3 | 3a |  | 8 |
| 3.17 |  | 3b |  |  |  |  |
| 3.25 |  |  |  |  | HD |  |
| 3.33 | III+ | 3+ , 3c |  | 3b |  | 9 |
| 3.67 | IV- |  |  | 3c |  |  |
| 4 | IV | 4a | 5.4 |  | VD | 10 |
| 4.25 |  |  |  |  | HVD |  |
| 4.33 | IV+ |  |  |  |  | 11 |
| 4.38 |  |  |  |  | MS |  |
| 4.5 |  | 4 , 4b | 5.5 | 4a | S |  |
| 4.67 | V- |  |  |  |  | 12 |
| 5 | V | 4+ , 4c | 5.6 | 4b | HS | 13 |
| 5.17 |  |  |  |  | MVS |  |
| 5.33 | V+ | 5a | 5.7 | 4c | VS | 14 |
| 5.5 |  |  |  |  |  | 15 |
| 5.67 | VI- | 5 , 5b | 5.8 |  | HVS | 16 |
| 6 | VI | 5+ , 5c | 5.9 | 5a |  | 17 |
| 6.33 | VI+ | 6a | 5.10a |  | E1 | 18 |
| 6.67 | VII- | 6a+ | 5.10b | 5b |  | 19 |
| 6.83 |  |  | 5.10 |  |  |  |
| 7 | VII | 6b | 5.10c |  | E2 | 20 |
| 7.33 | VII+ | 6b+ | 5.10d | 5c |  |  |
| 7.5 |  | 6c | 5.11a |  | E3 | 21 |
| 7.67 | VIII- | 6c+ | 5.11b |  |  | 22 |
| 7.75 |  |  | 5.11 |  |  |  |
| 7.83 |  |  | 5.11c | 6a | E4 | 23 |
| 8 | VIII | 7a | 5.11d |  |  |  |
| 8.33 | VIII+ | 7a+ | 5.12a |  | E5 | 24 |
| 8.5 |  | 7b | 5.12b | 6b |  | 25 |
| 8.58 |  |  | 5.12 |  |  |  |
| 8.67 | IX- | 7b+ | 5.12c |  | E6 | 26 |
| 9 | IX | 7c | 5.12d |  |  | 27 |
| 9.33 | IX+ | 7c+ | 5.13a | 6c |  | 28 |
| 9.67 | X- | 8a | 5.13b |  | E7 | 29 |
| 9.75 |  |  | 5.13 |  |  |  |
| 9.83 |  | 8a+ | 5.13c | 7a |  | 30 |
| 10 | X | 8b | 5.13d |  | E8 | 31 |
| 10.33 | X+ | 8b+ | 5.14a |  |  | 32 |
| 10.67 | XI- | 8c | 5.14b | 7b | E9 | 33 |
| 11 | XI | 8c+ | 5.14c |  |  | 34 |
| 11.33 | XI+ | 9a | 5.14d | 7c | E10 | 35 |
| 11.67 | XII- | 9a+ | 5.15a |  | E11 | 36 |
| 11.83 |  | 9b | 5.15b |  |  | 37 |
| 12 | XII | 9b+ | 5.15c |  |  | 38 |
| 12.33 | XII+ | 9c | 5.15d |  |  | 39 |

`uk_adjectival_typical` is read only when a source states an adjectival grade; no conversion ever
produces one.

**Aid** is on its own scale and never mixed with free grades:

| Aid grade | Position |
|---|---|
| `A0` | 0 |
| `A1` | 1 |
| `A1+` | 1.5 |
| `A2` | 2 |
| `A2+` | 2.5 |
| `A3` | 3 |
| `A3+` | 3.5 |
| `A4` | 4 |
| `A4+` | 4.5 |
| `A5` | 5 |
| `C0` | 0 |
| `C1` | 1 |
| `C1+` | 1.5 |
| `C2` | 2 |
| `C2+` | 2.5 |
| `C3` | 3 |
| `C3+` | 3.5 |
| `C4` | 4 |
| `C4+` | 4.5 |
| `C5` | 5 |

**System names a source may use**, and the ladder system each one means:

| Ladder system | Names accepted |
|---|---|
| `uiaa` | `uiaa`, `UIAA` |
| `french` | `french`, `FS`, `fr`, `french_sport` |
| `yds` | `yds`, `YDS` |
| `uk_technical` | `uk_technical`, `uk_tech`, `british_technical` |
| `uk_adjectival` | `uk_adjectival_tech`, `uk_adjectival`, `BAS`, `british_adjectival` |
| `ewbank` | `ewbank`, `EW` |
| `aid` | `aid`, `A`, `C` |

## 7. Lengths, heights and altitudes

Heights and altitudes the source states, each under its own name, as written. None of them is the route length: a vertical height is not a climbing length, and `length` is never filled from one. Absent on records written before 2026-12-04.

| Field | What it is |
|---|---|
| `elevation_gain` | height gain of the whole outing, approach included |
| `elevation_loss` | height loss of the whole outing |
| `climbing_height` | vertical height of the climbing section (the difficulties) |
| `approach_height` | height gain of the approach |
| `elevation_min` | lowest altitude |
| `elevation_max` | highest altitude |
| `climbing_start_elevation` | altitude where the climbing starts |

## 8. Ways down

The way down is kept in the source's own words and nothing about it is ever inferred. A tag is
attached by code only when one of these keyword patterns is in those words; no keyword, no tag.

**`abseil`**

```
abseil(?:s|ing|ed)?
rappel(?:s|ling|ing|led|ed)?
raps?
abseilen
abseilt
abgeseilt
abseilend
abseilfahrt(?:en)?
seil(?:en|t|te|ten) (?:[a-z0-9]+ ){0,6}?ab
(?:in|a) (?:corda )?doppia
\d+ doppie
doppie da
calata in doppia
descente en rappel
rappels?
rapel(?:es|ar|ando|s)?
rapelan\w*
po vrvi
abzajl\w*
spust\w* z vrvjo
```

**`walk_off`**

```
walk(?:ed|ing)? (?:off|down)
walk-off
on foot
zu fuss
abwandern
gehgelande
a piedi
a pied
a pie
caminando
a peu
caminant
sestop\w* pes
pes sestop\w*
pes po (?:poti|stezi)
```

**`scramble_down`**

```
scrambl\w*
down ?climb\w*
climb(?:ing)? down
abklettern\w*
abgeklettert
abkletter\w*
disarrampic\w*
desescalad\w*
destrep\w*
desgrimp\w*
plezanj\w* navzdol
navzdol plez\w*
```

**`lower_off`**

```
lower(?:ed|ing)? off
lower-off
ablassen
abgelassen
farsi calare
moulinette
```

**`via_ferrata`**

```
via ferrata
ferrata
ferrate
klettersteig\w*
ferata
zavarovana pot
```

Counts written as words that the code reads as numbers (abseil counts, pitch counts):

| Number | Words read as it |
|---|---|
| 1 | one, un, una, uno, un, une, ein, eine, eins, jeden, single, seul, seule, einzige, einziger, einzigen, unico, unica |
| 2 | two, dos, due, deux, zwei |
| 3 | three, tres, tre, trois, drei |
| 4 | four, cuatro, quattro, quatre, vier |
| 5 | five, cinco, cinque, cinq, funf, fünf |
| 6 | six, seis, sei, sechs |
| 7 | seven, siete, sette, sept, sieben |
| 8 | eight, ocho, otto, huit, acht |
| 9 | nine, nueve, nove, neuf, neun |
| 10 | ten, diez, dieci, dix, zehn |

## 9. Conditions and hazards

When the route is good to climb and what threatens it, only as the source states it, under seven questions. An empty list means the source does not say; nothing is worked out from the area, the season or another route. Absent on records written before 2026-12-05.

| Question | What the statement says | Tags code attaches |
|---|---|---|
| `aspect` | which way the route or wall faces | aspect |
| `sun` | when the route is in the sun or in the shade | sun |
| `wind` | whether the route is exposed to the wind or sheltered from it | none |
| `tide` | whether the sea or the tide affects the approach, the base or the route | hazard |
| `seepage` | whether the route stays wet, seeps or dries slowly after rain | hazard |
| `season` | the months or season the page recommends, or says to avoid | none |
| `hazards` | dangers the page names: loose or polished rock, stonefall, vegetation, birds, snow and ice dangers | hazard |
| `warnings` | a warning the page gives about the whole route: advice not to climb it, or that it is dangerous | warning |

One statement about when a route is good to climb or what threatens it: value = the source's own words, with its quote. `tags` are attached by code only, from keywords in those words (research/conditions.py: a compass code for an aspect, the dictionary's sun_window or hazard code); they are never a category the source states.

**Aspect: compass points.** Two-word points are read before one-word ones, so "sud-est" is never
south and east.

| Code | Words that name it (accents folded) |
|---|---|
| `NE` | northeast, north east, north eastern, nord est, nordest, nordost, noreste, nordeste, nord oriental |
| `NW` | northwest, north west, north western, nord ouest, nord ovest, nordovest, nordwest, noroeste |
| `SE` | southeast, south east, south eastern, sud est, sudest, sudost, sureste, sudeste |
| `SW` | southwest, south west, south western, sud ouest, sud ovest, sudovest, sudwest, suroeste, sudoeste |
| `N` | north, northern, north facing, nord, norte, nordseite, nordwand |
| `S` | south, southern, south facing, sud, sudseite, sudwand |
| `E` | east, eastern, east facing, ost, ostseite, ostwand |
| `W` | west, western, west facing, ouest, ovest, oeste, westseite, westwand |

| Rule | Detail |
|---|---|
| Compass letters as printed | `NE`, `NW`, `SE`, `SW`, `N`, `E`, `S`, `W`, capitals standing alone |
| `O`, `SO`, `NO` | west in fr, it, es, ca, pt; east in de; not read when the record's language is neither |
| Words with another everyday meaning | `est` = E, `este` = E, `sur` = S, read only right after: face, versant, orientation, exposition, plein, paroi, cara, orientacion, pared, vertiente, parete, esposizione, esposta, esposto, versante, a, al, all, lado |

**Sun.** Codes are the dictionary's `sun_window`.

| Code | In dictionary | Words that name it |
|---|---|---|
| `morning` | yes | morning sun, sun in the morning, soleil le matin, soleil du matin, sole al mattino, sole la mattina, morgensonne, sol de manana, sol por la manana |
| `afternoon` | yes | afternoon sun, sun in the afternoon, soleil l'apres midi, soleil de l'apres midi, sole al pomeriggio, sole nel pomeriggio, nachmittagssonne, sol de tarde, sol por la tarde |
| `all-day` | yes | sun all day, all day sun, soleil toute la journee, sole tutto il giorno, ganztagig sonne, den ganzen tag sonne, sol todo el dia, sol durante todo el dia |
| `shade` | yes | shade, shady, in the shade, ombre, a l'ombre, ombra, all'ombra, in ombra, schatten, schattig, sombra, a la sombra |

**Hazards.** Codes are the dictionary's `hazard`.

| Code | In dictionary | Words that name it |
|---|---|---|
| `loose` | yes | loose, loose rock, choss, chossy, rocher delite, roche delitee, rocher pourri, rocher peteux, roccia friabile, friabile, roccia marcia, bruchig, bruchiger fels, roca suelta, roca descompuesta, descompuesta, roca rota |
| `polished` | yes | polished, patine, patinee, roccia unta, levigata, abgespeckt, speckig, pulida, pulido, patinada, lavada |
| `vegetated` | yes | vegetated, vegetation, vegetazione, bewachsen, vegetacion |
| `grassLedges` | yes | grass ledges, grassy ledges, vires herbeuses, cenge erbose, grasbander, repisas herbosas, repisas de hierba |
| `rockfall` | yes | rockfall, stonefall, falling rocks, chutes de pierres, chute de pierres, caduta sassi, caduta pietre, caduta di pietre, steinschlag, caida de piedras, desprendimientos |
| `avalanche` | yes | avalanche, avalanches, valanga, valanghe, lawine, lawinen, avalancha, alud, aludes |
| `serac` | yes | serac, seracs, seracchi, seracco |
| `crevasse` | yes | crevasse, crevasses, crepaccio, crepacci, gletscherspalte, gletscherspalten, grieta, grietas |
| `cornice` | yes | cornice, cornices, corniche, corniches, cornici di neve, wechte, wechten, cornisa de nieve |
| `nesting-birds` | yes | nesting, nesting birds, bird ban, nidification, nidificazione, brutzeit, vogelschutz, nidificacion |
| `seepage` | yes | seepage, seeps, seeping, suintement, suintements, suintante, colate d'acqua, sickerwasser, rezuma, chorreras de agua |
| `tidal` | yes | tidal, tide, low tide, high tide, maree, maree basse, maree haute, marea, marea bassa, marea alta, gezeiten, ebbe, flut, marea baja |

Dictionary hazard codes that are not recognised from words (they come from the record's own
sections, or from a person): `abseil`, `altitude`, `boat`, `stormExposed`, `traverse`.

## 10. The fields of a record read from one source

From `research/core/schemas/native-record.json`. The wider list of every property of a climb, and
which of them the app does not read yet, is in [climb-properties](climb-properties.md).

| Field | What it holds |
|---|---|
| `lineage` | see `lineage` |
| `source` |  |
| `source_url` |  |
| `source_route_id` |  |
| `capture` | see `key` |
| `language` | see `language` |
| `name` |  |
| `link_up` | Set when this record is a link-up of other routes: value = their names as written. Optional; absent or null = not a link-up. |
| `crag` | see `text_field` |
| `sector` | see `text_field` |
| `grade` | see `grade_field` |
| `length` | see `length_field` |
| `heights` | Heights and altitudes the source states, each under its own name, as written. None of them is the route length: a vertical height is not a climbing length, and `length` is never filled from one. Absent on records written before 2026-12-04. |
| `pitch_count` | see `int_field` |
| `pitches` |  |
| `gear` | see `text_field` |
| `protection` | How the route is protected, only as the source states it (a safety section, like the descent): `style` the route as a whole, `fixed_gear` gear in place on the pitches, `belays` the belays and anchors on the way up, `own_gear` what the source says about placing your own protection on a pitch (since 2026-12-09; absent on older records). An empty list means the source does not say, never 'trad'. Absent on records written before 2026-12-04. |
| `conditions` | When the route is good to climb and what threatens it, only as the source states it, under seven questions. An empty list means the source does not say; nothing is worked out from the area, the season or another route. Absent on records written before 2026-12-05. |
| `flags` | Yes or no flags the source states in words (tidal, seepage, polished, loose, grass ledges, a traverse, reached by boat), each with its words and quote. An empty list or no list means no flag is stated. Absent on records written before 2026-12-12. |
| `ropes` | How many ropes the source asks for and of what kind, set by code (research/ropes.py), never by an agent: each entry is a sentence of the source, word for word, that names a number of ropes or a kind (single, half, twin), with what code read in it. Nothing is worked out from an abseil length. Absent on records written before 2026-12-08. |
| `approach` | Approach or parking: full text, steps, pictures, map features. Null when not stated. |
| `parking` | Approach or parking: full text, steps, pictures, map features. Null when not stated. |
| `descent` | Descent: only what the source states (the descent rule). Null when not stated. |
| `access_text` | see `text_field` |
| `restriction_text` | see `text_field` |
| `first_ascent` | see `text_field` |
| `history` | The source's own account of the route's history beyond the first ascent (who tried, later free ascents, how it got its name), verbatim. Absent on records written before 2026-12-04. |
| `rock_type` | The rock the source names for the route (granite, calcaire, gneiss ...), in its own words. |
| `climbing_type` | The kind of climbing the source names for the route, in its own words (sport, trad, deportiva, grande voie, terrain d'aventure ...). Never worked out from the grade, the gear or the area. |
| `description` | see `text_field` |
| `pictures` |  |
| `alternate_names` | Other names the source gives for this route (of=route) or its crag/summit (of=crag): other-language titles, name:<lang>, alt_name, old_name... language from the source's key where it gives one. |
| `other_stated` | Structured sources: values the source states under keys that have no record field or whose meaning is not the field's (height gain, elevation, other ratings), kept with their key. |
| `leftovers` | Climbing facts on the page the record had no field for (the leftovers check). |
| `status` | Set by code, never by an agent: "project" when the page calls the route a project (a line someone has prepared and nobody has climbed yet), with the page's word and its quote. Null otherwise. |
| `proposed_grade` | The grade printed beside a project: a guess by whoever prepared it, kept apart and never used as the route's grade (the grade field is then null). |
| `retreat` | Where the source says the route can be abandoned and how, in its own words, each with its quote. Kept apart from the descent (decided 2026-12-08): a way to retreat is never read as the way down. Absent on records written before 2026-12-09. |
| `abseils_on_route` | Abseils that are part of the climb or of reaching its start (inside a pitch, between two parts of the route, on the approach), never the way down. Absent on records written before 2026-12-09. |

### Closed lists in the shared schema

| Where | Allowed values |
|---|---|
| `actor.kind` | `human`, `agent` |
| `lineage.gate` | `ungated` |
| `protection_fact.tags.value` | `bolt`, `piton`, `thread`, `chain`, `own_gear` |
| `geometry.type` | `Point`, `LineString` |
| `map_feature_kind` | `parking`, `route_start`, `belay_anchor`, `abseil_anchor`, `top_out`, `approach_path`, `descent_path`, `other` |
| `map_feature.order` | `lon_lat`, `not_known` |
| `descent.method.value` | `walk_off`, `scramble`, `abseil`, `mixed` |
| `ropes_statement.kind` | `single`, `half`, `twin` |
| `descent_method.tag.value` | `abseil`, `walk_off`, `scramble_down`, `lower_off`, `via_ferrata` |
| `permission.status` | `allowed`, `ask_first`, `blocked` |
| `rights` | `own`, `open_licence`, `permission_held`, `copyrighted` |
| `source_kind` | `database`, `blog`, `guidebook`, `forum`, `scan` |
| `source_check.state` | `measured`, `kind measured`, `source not measured`, `by scraper` |
| `source_check.kind_from` | `lead`, `table` |
| `condition_fact.tags.family` | `aspect`, `sun`, `hazard`, `warning` |
| `route_abseil.where` | `approach`, `climb` |
| `flag_fact.flag` | `tidal`, `seepage`, `polished`, `loose`, `grassLedges`, `traverse`, `boat` |
| `flag_fact.stated` | `yes`, `no` |
| `flag_fact.tag.value` | `tidal`, `seepage`, `polished`, `loose`, `grassLedges`, `traverse`, `boat` |
