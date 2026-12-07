"""Storage by key. Same keys on disk locally and in S3 later.

Keys are POSIX-style relative paths ("research/italy/veneto/tre-cime-a1b2/brief.json").
The root is RESEARCH_DATA_DIR, else <repo>/research-data/ (git-ignored: raw
captures are private).

Only `DiskBackend` exists. An S3 backend implements the same six methods and
is installed with `set_backend()`; nothing else changes.

Key layout (spec "Ids and storage keys"):

    research/<country>/<region>/<place>-<suffix>/
        brief.json  leads.json  roster.json  log.jsonl
        runs/<stage>-<n>.json            one file per run (lineage.start_run)
        capture/<source>/...             raw, private
        extract/<source>/...             native records
        match/...                        groups, scores, confirmations
        draft/<crag>/<route>.json        normalised drafts
    record/<country>/<region>/<crag>/<route>.json   curated (decision #40)
    _evals/<agent>/<date>-<model>-<split>.md       eval reports
"""
from __future__ import annotations

import json
import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def root() -> Path:
    return Path(os.environ.get("RESEARCH_DATA_DIR") or REPO_ROOT / "research-data")


def _check(key: str) -> str:
    if not key or key.startswith("/") or ".." in key.split("/") or "\\" in key:
        raise ValueError(f"bad store key: {key!r}")
    return key


def written_at(key: str) -> int:
    """When a key was last written (nanoseconds), 0 when unknown. Used to order two eval
    reports of the same day: their numbering restarts for each model, so the number alone
    put a later run on another model behind an earlier one (found 2026-12-07)."""
    try:
        return (root() / key).stat().st_mtime_ns
    except OSError:
        return 0


class DiskBackend:
    """Files under root(). Writes are atomic (tmp + rename)."""

    def _path(self, key: str) -> Path:
        return root() / _check(key)

    def read(self, key: str) -> bytes:
        p = self._path(key)
        if not p.is_file():
            raise KeyError(key)
        return p.read_bytes()

    def write(self, key: str, data: bytes, *, overwrite: bool = True) -> None:
        p = self._path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        if not overwrite:
            try:  # exclusive create: two writers never get the same numbered key
                with open(p, "xb") as f:
                    f.write(data)
            except FileExistsError:
                raise FileExistsError(key) from None
            return
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_bytes(data)
        os.replace(tmp, p)

    def append(self, key: str, data: bytes) -> None:
        p = self._path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "ab") as f:
            f.write(data)

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()

    def delete(self, key: str) -> None:
        p = self._path(key)
        if not p.is_file():
            raise KeyError(key)
        p.unlink()

    def list(self, prefix: str) -> list[str]:
        base = root()
        start = base / prefix.rstrip("/") if prefix else base
        if not start.exists():
            return []
        if start.is_file():
            return [prefix]
        # os.walk with plain strings: pathlib's relative_to on every file made listing a
        # research's captures take seconds (the inbox lists them on every screen)
        cut = len(str(base)) + 1
        out = []
        for folder, _dirs, files in os.walk(start):
            rel = folder[cut:].replace(os.sep, "/")
            out += [f"{rel}/{f}" if rel else f for f in files if not f.endswith(".tmp")]
        return sorted(out)


_backend = DiskBackend()


def set_backend(backend) -> None:
    global _backend
    _backend = backend


def get_backend():
    return _backend


# -- public API ----------------------------------------------------------------

def read_bytes(key: str) -> bytes:
    return _backend.read(key)


def write_bytes(key: str, data: bytes, *, overwrite: bool = True) -> str:
    _backend.write(key, data, overwrite=overwrite)
    return key


def read_json(key: str):
    return json.loads(_backend.read(key))


def write_json(key: str, doc, *, overwrite: bool = True) -> str:
    data = json.dumps(doc, indent=2, ensure_ascii=False).encode()
    _backend.write(key, data, overwrite=overwrite)
    return key


def append_jsonl(key: str, doc) -> None:
    _backend.append(key, (json.dumps(doc, ensure_ascii=False) + "\n").encode())


def read_jsonl(key: str) -> list:
    if not _backend.exists(key):
        return []
    return [json.loads(line) for line in _backend.read(key).decode().splitlines() if line.strip()]


def exists(key: str) -> bool:
    return _backend.exists(key)


def delete(key: str) -> None:
    """Remove one key (KeyError when missing). Only for derived files a stage moves
    (normalise moving a draft and its review files): raw captures are never deleted."""
    _backend.delete(key)


def list_keys(prefix: str) -> list[str]:
    """Every key under prefix (recursive), sorted."""
    return _backend.list(prefix)


def write_json_numbered(prefix: str, stem: str, doc, *, ext: str = "json", start: int = 1) -> str:
    """Write <prefix>/<stem>-<n>.<ext> with the next free n (from `start`); never
    overwrites an earlier file. Returns the key written."""
    n = max(_next_number(prefix, stem, ext), start)
    while True:
        key = f"{prefix.rstrip('/')}/{stem}-{n}.{ext}"
        try:
            return write_json(key, doc, overwrite=False)
        except FileExistsError:
            n += 1


def write_bytes_numbered(prefix: str, stem: str, data: bytes, *, ext: str, start: int = 1) -> str:
    n = max(_next_number(prefix, stem, ext), start)
    while True:
        key = f"{prefix.rstrip('/')}/{stem}-{n}.{ext}"
        try:
            return write_bytes(key, data, overwrite=False)
        except FileExistsError:
            n += 1


def _next_number(prefix: str, stem: str, ext: str) -> int:
    head = f"{prefix.rstrip('/')}/{stem}-"
    nums = []
    for k in list_keys(prefix):
        if k.startswith(head) and k.endswith(f".{ext}"):
            mid = k[len(head):-len(ext) - 1]
            if mid.isdigit():
                nums.append(int(mid))
    return max(nums, default=0) + 1
