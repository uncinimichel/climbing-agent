"""JSON Schemas for every artefact kind, and validate(kind, doc).

Kinds are the file names here without .json: brief, lead, leads, roster,
capture, native-record, match-group, draft, curated-record (common holds the
shared $defs). Any schema, including an agent's input/output schema, may $ref
these by their $id, e.g. "https://schemas.research.invalid/native-record.json".
"""
from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from pathlib import Path

import jsonschema
from referencing import Registry, Resource

DIR = Path(__file__).resolve().parent
KINDS = sorted(p.stem for p in DIR.glob("*.json") if p.stem != "common")


class SchemaError(ValueError):
    pass


@lru_cache(maxsize=1)
def registry() -> Registry:
    resources = []
    for p in DIR.glob("*.json"):
        doc = json.loads(p.read_text())
        resources.append((doc["$id"], Resource.from_contents(doc)))
    return Registry().with_resources(resources)


def schema(kind: str) -> dict:
    if kind not in KINDS:
        raise SchemaError(f"unknown schema kind {kind!r} (known: {', '.join(KINDS)})")
    return json.loads((DIR / f"{kind}.json").read_text())


def errors(schema_doc: dict, doc) -> list[str]:
    """All problems, [] if valid. Each as '<json path>: <message>'."""
    v = jsonschema.Draft202012Validator(schema_doc, registry=registry())
    out = []
    for e in sorted(v.iter_errors(doc), key=lambda e: e.json_path):
        out.append(f"{(e := _specific(e)).json_path}: {e.message}")
    return out


def _specific(e):
    """anyOf/oneOf: the most specific reason, ignoring the "or null" branch."""
    while e.context:
        subs = [c for c in e.context if not (c.validator == "type" and c.validator_value == "null")]
        if not subs:
            break
        e = max(subs, key=lambda c: (len(c.absolute_path), len(c.absolute_schema_path)))
    return e


def validate_with(schema_doc: dict, doc) -> None:
    problems = errors(schema_doc, doc)
    if problems:
        raise SchemaError("; ".join(problems[:10]))


def validate(kind: str, doc) -> None:
    """Raise SchemaError if doc is not a valid `kind`."""
    validate_with(schema(kind), doc)


_VALID: set = set()


def validate_parsed(kind: str, doc) -> None:
    """validate() for a document just parsed from JSON (only dicts, lists, strings, numbers,
    booleans, null): one that passed before with the same schema text and the same content
    is not checked again. A native record took 12 ms to check, and match.list checked every
    record on every call (profile 2026-12-11). Failures are never remembered."""
    text = (DIR / f"{kind}.json").read_text()
    try:   # parsed JSON writes back exactly, so equal text means an equal document
        key = hashlib.blake2b(f"{kind}\0{text}\0{json.dumps(doc, sort_keys=True)}".encode(), digest_size=20).digest()
    except (TypeError, ValueError):
        return validate(kind, doc)
    if key in _VALID:
        return
    validate_with(json.loads(text), doc)
    if len(_VALID) > 200_000:
        _VALID.clear()
    _VALID.add(key)
