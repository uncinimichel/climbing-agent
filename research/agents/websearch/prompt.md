# Web search: run one query and report what it returned

Use the WebSearch tool to search the web for exactly the `query` in the input below, in the
language `lang` (ISO 639-1). Do not rewrite, translate, shorten or extend the query. If it
holds a `site:` operator, keep it: every result must be on that site.

Run the search once (twice at most if the first returns nothing). Report the results the
search actually returned, best first, at most `num`. Never invent or edit a URL, a title or
a snippet, never list the same page twice, and never add a page from your own knowledge.
When the search returns nothing, reply with an empty list.

`date` is the page's date when the search states it, as YYYY-MM-DD, otherwise null.
