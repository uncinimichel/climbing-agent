# Every property of a climb: what we know, what the research app reads, what is missing

Written 2026-12-05 at Michel's request ("make sure to retrieve all the possible properties
of a climb ... just in case you missed"). It brings three lists together:

- **Dictionary**: the project's own data dictionary and route schema, built for the trip
  planner ([`taxonomy.md`](taxonomy.md), [`route-schema.md`](route-schema.md), live values
  in `taxonomy-values.json`). This is the richest list we have.
- **Research record**: what the research app (decision #41) reads off a source today
  (`research/core/schemas/native-record.json`), and which agent or scraper reads it.
- **Sources**: where sites give the property (seen in Camptocamp's published field lists,
  OpenStreetMap's climbing tags, the multi-pitch.com records, UKC and theCrag).

Status words: **read** = the research app reads it today; **dictionary only** = defined
for the planner but the research app does not read it yet; **new** = seen on sources, in
neither list.

## 1. Identity and place

| Property | Dictionary | Research record | Status |
|---|---|---|---|
| Route name, other names | `routeName` | `name`, `alternate_names` | read |
| Crag, sector | `cliff` | `crag`, `sector` | read |
| Link-up of other routes | no | `link_up` | read |
| Country, region | `country`, `county` | from the research's place | read |
| Position (latitude, longitude) | `geoLocation` | map features of approach, parking and descent; the roster's crag position | read |
| Time zone | `timeZone` | no | dictionary only |
| Ids on other sites (UKC, theCrag, OpenBeta, Mountain Project) | proposed | `source_route_id` per record | read |

## 2. The kind of climbing and its form

| Property | Dictionary | Research record | Status |
|---|---|---|---|
| Kind: trad, sport, bouldering, aid, top rope, deep water solo, alpine, ice, mixed, snow, via ferrata, scrambling | `discipline` (a set) | `climbing_type`, the source's own words; `research/climbtypes.py` names the kind | read |
| Form: single pitch, multi-pitch, big wall | `discipline` (same set) | the same field; the catalogue keeps form apart from kind | read |
| Dry tooling, free solo, winter | no | recognised, marked "proposed" | new |

## 3. Difficulty

| Property | Dictionary | Research record | Status |
|---|---|---|---|
| Grade as printed | `originalGrade` | `grade.original` | read |
| Grading system | `gradeSys` | `grade.system`, and a system per free grade | read |
| Free grade, obligatory grade, aid grade | partly (`tradGrade`, `techGrade`) | `grade.parts` | read |
| Overall alpine grade | no | `grade.parts.alpine` | read |
| British adjectival and technical | `tradGrade`, `techGrade` | `grade.parts.british_adjectival`, a `free` grade with system `uk_technical` | read |
| Commitment, objective danger, gear quality, exposure (Camptocamp's ratings) | `commitmentGrade` (NCCS I to VII) | `grade.parts` | read |
| One number to compare across systems | `dataGrade` 1 to 7 | the ladder position (Normalise) | read |
| Protection quality: G, PG, PG-13, R, X, runout, terrain | `protection` | only as `grade.parts.other` when printed in the grade | dictionary only |
| Per-pitch grade | in prose | `pitches[].grade` | read |

## 4. Size

| Property | Dictionary | Research record | Status |
|---|---|---|---|
| Climbing length | `length` | `length` (never filled from a height) | read |
| Number of pitches | `pitches` | `pitch_count`, or a complete pitch list | read |
| Per-pitch length | in prose | `pitches[].length` | read |
| Height of the climbing, height gain and loss, approach height | no | `heights` | read |
| Altitude: lowest, highest, start of the climbing | `elevation_m` | `heights` | read |
| Time the route or outing takes | no | Camptocamp's durations under `other_stated` | new (as a field) |

## 5. Protection and gear

| Property | Dictionary | Research record | Status |
|---|---|---|---|
| How the route is protected: gear, bolted, mixed, none | `protectionStyle` | `protection.style` (the page's words); derived gear/bolted/mixed in `climbtypes.protection_style` | read; the derived value is not stored yet |
| Belays: gear, bolted, mixed | `belays` | `protection.belays` (the page's words) | read |
| Fixed gear on the pitches | no | `protection.fixed_gear` | read |
| Gear to carry | `rack` | `gear` | read |
| Number of bolts | `boltsCount` | no | dictionary only |
| Rope: single, double, length | `rope` | `descent.rope_length` only | partly read |
| Can the party retreat mid-route | `escapable` | no | dictionary only |

## 6. Approach and descent

| Property | Dictionary | Research record | Status |
|---|---|---|---|
| Approach text, steps, time | `approach` prose, `approachTime` | `approach` (text, time, steps) | read |
| Approach difficulty 1 to 3 | `approachDifficulty` | no | dictionary only |
| Parking | in prose | `parking` | read |
| Way down: walk off, abseil, lower off | `descent.method` | `descent.methods` (the page's words, tagged by code) | read |
| Abseils: how many, each length, each anchor | `descent.abseils` | `descent.abseil_count`, `descent.abseils[]` | read |
| Abseil stations on the descent | no | `descent.stations` | read |
| Lift, boat or cable car access | `boat` flag | Camptocamp's `lift_access` under `other_stated` | partly |

## 7. The rock and how it climbs

| Property | Dictionary | Research record | Status |
|---|---|---|---|
| Rock type | `rock` (18 values) | `rock_type` (the page's word); the catalogue names the rock | read |
| Steepness: slab, vertical, overhanging | `incline` | no (Camptocamp's `climbing_styles` under `other_stated`) | dictionary only |
| Features: arête, chimney, corner, crack, face, flake, groove, gully, offwidth, pillar, pockets, ramp, ridge, roof, slab, tufa, bulge | `feature` (17 values) | no | dictionary only |
| Shape of the terrain: ridge, pillar, face, couloir, goulotte, glacier | partly in `feature` | Camptocamp's `configuration` under `other_stated` | dictionary only |
| Character: crimpy, delicate, exposed, fingery, powerful, pumpy, reachy, rounded, sustained, technical | `character` (11 values) | no | dictionary only |

## 8. Conditions: when the route is good to climb

This is the family the research app reads least of, and the planner needs most.

| Property | Dictionary | Research record | Status |
|---|---|---|---|
| Aspect: which way the route faces (N, NE, E ... NW) | `face` | Camptocamp's `orientations` under `other_stated` | dictionary only |
| Sun: morning, afternoon, all day, shade | `sunWindow` | no | dictionary only |
| Exposed to wind | `windExposed` | no | dictionary only |
| Tidal: the base or the approach needs a tide window | `tidal` flag | no | dictionary only |
| Seepage: stays wet after rain | `seepage` flag | no | dictionary only |
| Best months | `bestSeason` | no | dictionary only |
| Monthly climate at the route | `weatherData` | no (computed, not read from a source) | dictionary only |

## 9. Hazards

| Property | Dictionary | Research record | Status |
|---|---|---|---|
| Loose rock, polished rock, vegetated or grassy ledges | `loose`, `polished`, `grassLedges`, `vegetated` | no | dictionary only |
| Needs an abseil to reach or leave; a significant traverse | `abseil`, `traverse` | no (the descent section holds abseils) | dictionary only |
| Rockfall, avalanche, serac, crevasse, cornice | objective hazards | no | dictionary only |
| Altitude effects, exposed to storms | `altitude`, `stormExposed` | no | dictionary only |
| Nesting birds | `nesting-birds` | `restriction_text` when the page states a ban | partly read |

## 10. Access and rules

| Property | Dictionary | Research record | Status |
|---|---|---|---|
| Access notes | proposed | `access_text` | read |
| Restrictions and closures | proposed | `restriction_text` | read |
| Local climbing organisation, stewardship | proposed | no | new |

## 11. Story and quality

| Property | Dictionary | Research record | Status |
|---|---|---|---|
| Description of the route and of each pitch | `intro`, `pitchInfo` | `description`, `pitches[].description` | read |
| First ascent | proposed as structured `fa`, `ffa` | `first_ascent` (the page's words) | read |
| History | in `intro` | `history` | read |
| Style of the first ascent (onsight, ground up ...) | ascent-style vocabulary | no | dictionary only |
| Stars, quality score | proposed | no | new |
| Comments, logged ascents, grade votes | no | no | new |

## 12. Pictures, maps and references

| Property | Dictionary | Research record | Status |
|---|---|---|---|
| Pictures and what each shows | `tileImage`, `topo` | `pictures` on the route, pitches, approach, parking, descent | read |
| Topo | `topo` | a picture the picture agent labels | read |
| Map features: parking, start, belay and abseil anchors, paths | `mapImg` | `map_features` | read |
| Guidebooks and links | `guideBooks`, `references` | the source address and evidence of each record | partly |

## What this shows

1. **The research app reads the route itself well** (identity, kind, difficulty, size,
   protection, approach, descent, story) and since 2026-12-04 in more detail than the
   dictionary holds: grade parts, named heights, protection statements.
2. **It reads almost nothing of the conditions and hazards** (sections 8 and 9): aspect,
   sun, wind, tide, seepage, season, loose or polished rock, objective dangers. These are
   exactly what the planner uses to say when a route is good to climb, and several are
   safety facts. The dictionary's own rule applies: a safety flag is set only from explicit
   source evidence.
3. **Nor the "how it climbs" tags** (section 7): steepness, features, character.

Proposed next step, in the pattern of the other topic agents: one new independent agent,
**conditions and hazards**, that reads aspect, sun, wind, tide, seepage, season and the
hazard flags as the page's own words with quotes, with code naming the dictionary value
(as `climbtypes.py` does for kinds). Camptocamp (`orientations`), the multi-pitch.com
records (`face`, `tidal`, `seepage`, `loose`, `polished`, `grassLedges`, `boat`,
`traverse`) and OpenStreetMap give mechanical gold for it. Steepness, features and
character could ride with the description agent.
