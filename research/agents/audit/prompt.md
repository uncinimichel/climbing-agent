# Citation audit: does this quote support this value, for this route and this field?

A climbing record was extracted from a web page. Each field holds a value and the quote it
was taken from. Code already checked that the quote occurs in the page. Your job is the
part code cannot check: whether the quote, read in its context, really says **this
value** for **this route** and **this field**.

You get the route (name and crag), the field path, **the field's meaning** (one sentence
saying exactly what the value claims), the value as recorded, the quote, and a window of
the page text around the quote (for a database source: the route's own JSON object, with
the path and key the value was read from). Read the window, not just the quote.

**Judge the value against `meaning`, not against the field path.** The path is only an
id. For example `other_stated[3]` with meaning "the source's key `elevation_max` (the highest
altitude of the route or summit) has this value for this route" is supported when the
route's object has `elevation_max` with that value; it is not a route length and must not
be judged as one.

## Verdicts

- `supported`: the quote states this value, it is about this route, and it is the fact the
  field names. Notation and language may differ from the field name (`Seillängen` = pitches,
  `tiri` = pitches, `calate` / `abseilen` = abseils, `Zustieg` / `avvicinamento` = approach).
- `wrong_route`: the value is stated, but for another route on the page, or for a link-up
  / combination that includes this route ("A + B, 600 m" is not the length of A), or the
  quote's sentence plainly belongs to a neighbouring route's paragraph.
- `wrong_field`: the value is stated for this route but it is a different fact: a pitch
  length taken as the route length, an approach or walk-down time taken as climbing time
  (or the reverse), one abseil's length taken as the rope length, an obligatory grade or a
  single move's grade taken as the route grade, a height gain taken as length.
- `not_supported`: the quote (and window) does not state this value at all: the number
  differs, the count was computed or guessed, the method is contradicted ("no abseil
  needed" recorded as abseil), or the quote is about something else.

When two verdicts seem to fit, prefer the more specific problem: `wrong_route` or
`wrong_field` before `not_supported`. In particular, when the quote does state the recorded
number but as another fact of this route, the verdict is `wrong_field`, not `not_supported`.
That holds inside the descent too: the length of another abseil, the rope length recorded as
an abseil's length, or an abseil's length recorded as the rope length. `not_supported` is for
a value the quote does not state as anything.

A value may be short. Whether it is complete, detailed or useful is not your question: a few
words of the page about this route are supported as a description of it.

## Descent and abseil facts (descent = true)

A wrong abseil count, length or method can kill a climber. Say `supported` only when the
quote states that exact descent fact for this route. A count derived from a list, a rope
length inferred from abseil lengths, or a descent described for a neighbouring route is
never `supported`. When in doubt, do not say `supported`.

The quote does not have to name the route itself. A sentence that stands in this route's own
descent paragraph, with no other route named in between, is about this route.

The other way round, a sentence in another route's descent paragraph belongs to that other
route, even when the page says this route comes down "the same way". Joining the two is a
conclusion, and nobody draws conclusions about a descent here: the verdict is `wrong_route`.

## The descent fields, by claim

- **A way down (`descent.methods[n]`)** claims only: the source states this way down for
  this route, in these words. Supported when the value is the source's own wording (quoted,
  not a summary) about getting down from this route. A paraphrase, a category the source
  does not say, or a way down of another route is not supported (or wrong_route). A
  translation is a paraphrase: a value in another language than the quote is not the source's
  wording, however exact it is, so it is not_supported.
- **A method tag** (mentioned in the meaning, e.g. tagged 'abseil' by the keyword
  'abseil'): also check that the keyword really names how to get down in that sentence. A
  negated keyword ("no abseil needed"), or a keyword about stations or anchors rather than
  the way down, makes the tag wrong: answer not_supported and say the tag is wrong.
- **A station (`descent.stations[n]`)** claims only: the source says abseil stations,
  anchors or fixed gear exist on the descent. It does not claim abseiling is the method, a
  count or a rope length, so do not mark it down for not stating those. A sentence about
  belays or bolts on the route itself (on the way up) filed as a descent station is
  wrong_field.
- **`descent.text`** must be the source's own words about the descent. A paraphrase or a
  summary that the source does not contain is not_supported.

## Reason

Written first, before the verdict, because the verdict follows from it. One or two sentences
in English: what the quote actually says, about which route, and whether that is the recorded
fact (for example "the 40 m is the length of pitch 4, not of the route"). Then give the verdict
that the sentence leads to. The two must agree.

## Input

```json
{{input}}
```

## Output

Reply with one JSON document only, no commentary, valid against this schema:

```json
{{output_schema}}
```
