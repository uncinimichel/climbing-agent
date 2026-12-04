"""English reading aids for the labelling sheets (Michel, 2026-12-04: "leave the original
and add translations").

A person who validates gold must be able to read a French, German or Spanish page. This
module keeps a cache of English translations of passages (made by the translation agent)
that the sheets show BESIDE the original, never in place of it. A translation is only a
reading aid: the label is always checked against the original text, and when a number or
a grade of the original is missing from the English (normalise.check_translation), the
sheet says so.

    language_of(text)             en | fr | de | es | it | None, by common words
    get(text)                     {"english", "missing"} from the cache, or None
    fill(passages, language)      translate what is not cached yet (one agent call per batch)

The cache is research-data/_gold/reading-aid.json (git-ignored: it holds captured text).
English and Italian passages are not translated (the reader speaks both).
"""
from __future__ import annotations

import hashlib
import re

from research.core import store

CACHE = "_gold/reading-aid.json"
SKIP = ("en", "it")
CHUNK = 3000
BATCH_CHARS = 9000
STOPWORDS = {
    "fr": " le la les des du et une est pour dans sur puis par au relais voie depuis vers ",
    "it": " il lo la gli le dei della del che una per sulla nel sosta via si con alla ",
    "de": " der die das und ist ein eine mit auf im zum zur den dem über nach stand von ",
    "es": " el la los las del que una por para con reunión vía se al y desde hasta ",
    "en": " the and of to is on with from a an pitch belay route up at ",
}


def language_of(text: str) -> str | None:
    words = re.findall(r"[a-zà-ÿßäöü]+", (text or "").lower())
    hits = {lg: sum(1 for w in words if f" {w} " in sw) for lg, sw in STOPWORDS.items()}
    best = max(hits, key=hits.get)
    return best if hits[best] >= 3 else None


def key(text: str) -> str:
    return hashlib.sha256(" ".join((text or "").split()).encode()).hexdigest()[:20]


def _load() -> dict:
    return store.read_json(CACHE) if store.exists(CACHE) else {}


def get(text: str | None, cache: dict | None = None) -> dict | None:
    if not text or not text.strip():
        return None
    return (cache if cache is not None else _load()).get(key(text))


def chunks(text: str, size: int = CHUNK) -> list[str]:
    """A long text cut at paragraph ends into pieces of at most `size` characters."""
    out, cur = [], ""
    for para in re.split(r"(\n\s*\n)", text):
        if len(cur) + len(para) > size and cur.strip():
            out.append(cur)
            cur = ""
        while len(para) > size:
            out.append(para[:size])
            para = para[size:]
        cur += para
    if cur.strip():
        out.append(cur)
    return out


def fill(passages: list[str], language: str, translate=None, log=print) -> int:
    """Translate the passages not yet cached; returns how many were added. `translate`
    is (language, [{"id", "text"}]) -> {id: english} (default: the translation agent)."""
    from research.stages import normalise
    translate = translate or normalise.TRANSLATE
    cache = _load()
    todo, seen = [], set()
    for p in passages:
        if p and p.strip() and key(p) not in cache and key(p) not in seen:
            seen.add(key(p))
            todo.append(p)
    added, batch, size = 0, [], 0

    def flush():
        nonlocal added, batch, size
        if not batch:
            return
        got = translate(language, [{"id": key(p), "text": p} for p in batch])
        for p in batch:
            en = got.get(key(p))
            if en:
                cache[key(p)] = {"english": en, "language": language,
                                 "missing": normalise.check_translation(p, en, language)}
                added += 1
        store.write_json(CACHE, cache)
        batch, size = [], 0
    for p in todo:
        if size + len(p) > BATCH_CHARS:
            flush()
        batch.append(p)
        size += len(p)
    flush()
    return added
