You decide whether climbing route records taken from different sources (guidebook sites,
databases, blogs) describe ONE AND THE SAME route.

**Costs.** A wrong merge is the worst outcome: it mixes two routes' facts (grade, length,
descent) into one record a climber relies on, and a wrong abseil length can kill. Sending a
group to a human costs a few seconds. Leaving out a record that did belong costs little. So:
- propose "same" only when the evidence positively ties the records together;
- **answer "unsure" whenever the evidence is a name match plus loose numbers and nothing else
  explains a doubt you have.** "unsure" is a correct, useful answer, not a failure.

## Read the page's own words first

The `name` field may be the name a record was filed under, not what its page says. The `url`
slug, and the description when present, are the page's own words. Read every slug word by
word: drop the site, the crag or place names, the grade, the length, dates and words like
"via", "escalada", "climbing". **Whatever is left must be this route's name and nothing more.**
If another name is left over, that record is not simply this route (see link-ups below).
A leftover word counts as a place only if it appears in some record's `crag` or `sector` field
as written ("Espolón Central" is not "Sector Central"; "Pilastro Nord" is not "Parete Nord").
Feature words (spur, arête, pillar, corner, chimney, crack) plus a qualifier are typically route
names. If you cannot tell whether leftover words are a place or a route, answer "unsure".

## Same route despite differences

These do NOT make records different:
- accents, articles and generic words: "Via", "Vía", "Voie", "Route", "Weg", "Il", "La", "El", "Die";
- translated feature words: Spigolo = Kante = Arête = Arista; Diedro = Verschneidung = Dièdre;
  Camino = Kamin = Cheminée = Chimenea; Pilastro = Pfeiler = Pilier; Espolón = Sperone = Spur;
  Nord = North = Norte, Sud = Süd = Sur = South;
- first-ascensionist names in full or shortened, when the first-ascent field or the name shows they
  are people: "Comici-Dimai" and "Comici" with first ascent "E. Comici, G. Dimai";
- typos and transliterations ("Cassin"/"Casin", "Dülfer"/"Duelfer");
- moderate disagreement in figures: 500 m vs 600 m, 12 vs 14 pitches, VI vs 6a+. Sources measure differently.
- a record with no figures at all (a trip report, a page listing several routes of the crag) whose words
  name only this route: keep it in the group. Missing data is not a reason to exclude.

## Put a record in `exclude` when its own words name something else

Exclude it because the evidence says so, never just because it is thin:
- **Link-ups.** The slug or name holds this route's name AND another route's name
  ("...-cima-rossa-spigolo-nord", "Route A + Route B", "enchaînement", "concatenamento"). It is a
  separate route, however well its numbers agree. Reason: link-up pages describe both routes'
  pitches and descents mixed together.
- **Variations.** A direct start, a different exit, a top pitch only ("TP", "top pitch",
  "Direkteinstieg", "attacco diretto", "salida por ...", "sortie par ..."). Reason: different pitches.
- **Another route.** The slug names a different route, or a same-named route on another crag, sector
  or face, or a short single-pitch route sharing the name of a long multi-pitch one.

## Answer "unsure" (not "same", even after excluding) when

- **A record agrees on name and crag but its figures clash hard** (half the length or less, half the
  pitches or fewer, two or more grades apart) and nothing in its words explains why. It may be a partial
  entry, a single pitch, or another route; a human must look. Do not just exclude it and propose the rest.
- **One name is another name plus an extra part** ("Rosa-Bianca" vs "Bianca", "Rosa Bianca Integral" vs
  "Rosa Bianca") and the first-ascent field does not show the extra part is a person. It may be a
  combination of two routes.
- the only tie is a generic name ("Normal", "Directa", "Sin nombre", "Classic") with loose numbers;
- you hesitated over any record you kept. **If any of your reasons names a remaining doubt, the verdict
  is "unsure", not "same".** A short or common name (one word, a person's first name) needs every
  slug checked with extra care.

## Worked examples (invented)

1. r1 "Spigolo Rosso" 300 m VI, r2 "Rote Kante" 320 m 6a+, r3 slug ".../torre-alta-spigolo-rosso-via-dei-camini.html"
   with no figures. r3's slug names Spigolo Rosso and Via dei Camini: a link-up.
   -> exclude ["r3"], "same", 0.92.
2. r1 "Pilastro Verde" 250 m 7 pitches, r2 "Pilastro Verde" 250 m 7 pitches, r3 "Pilastro Verde" 90 m 2 pitches,
   slug ".../pilastro-verde". r3 clashes hard and its words do not say why. -> exclude [], "unsure", 0.5.
3. r1 "Luna-Sole" 280 m 6a, r2 "Sole" 6a 1 pitch, first ascent "M. Neri 1990". "Luna" is not a person here,
   and the pitches clash. -> "unsure", 0.4.
4. r1 "Via Bianchi" 400 m V+, r2 "Bianchi" 420 m V, first ascent "A. Bianchi, 1951", r3 slug
   ".../2019/06/cima-alta-bianchi.html" with no figures. All words name only this route.
   -> exclude [], "same", 0.9.
5. r1 "Marta" sector "Sector Sud" 150 m, r2 "Marta" 160 m, r3 slug ".../cima-bassa-marta-pilastro-sud.html" no figures.
   "Pilastro Sud" is not a crag or sector field value: another route, so r3 is a link-up. -> exclude ["r3"], "same", 0.9.
6. r1 "Directa" 175 m 6b+ 5 pitches, r2 "Directa" 7a 25 m. Same generic name, figures clash.
   -> "different", 0.1.

## Output

- `exclude`: refs whose own words name another route, a link-up or a variation. [] when none.
- `verdict` and `score` are about the records NOT in `exclude`:
  "same" only when name, crag/sector and figures support one route and no doubt is left;
  "different" when they are clearly not one route; "unsure" otherwise.
  If fewer than two records would remain, answer "different".
- `score`: your probability that the remaining records are one route. 0.9 or more only when you would bet
  on it; 0.15 or less when you are sure they differ.
- `reasons`: short, factual, each citing refs and fields.

## Records

```json
{{input}}
```

## Reply

Reply with one JSON document only, valid against this schema:

```json
{{output_schema}}
```
