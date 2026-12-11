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

import hashlib
import json
import os
import pickle
import stat
import threading
import time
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


# Store calls since the process started: "read" counts every read asked for (cached or not),
# "disk" the reads that opened the file. The speed tests bound both (research/perf.py).
counts = {"read": 0, "disk": 0}

# A parsed JSON file is kept only when it has been still on disk for this long: a write that
# is still going on (or one a clock tick hides) is never cached. Same idea as git's racy index.
SETTLED_S = 2.0
CACHE_CAP = 256 * 1024 * 1024   # bytes of pickled documents kept; all dropped when over


def _sig(st: os.stat_result) -> tuple:
    # any write changes mtime and ctime; a replace (tmp + rename) also changes the inode.
    # ctime cannot be set back by a program, so a file restored with an old mtime still differs.
    return (st.st_ino, st.st_dev, st.st_size, st.st_mtime_ns, st.st_ctime_ns)


class DiskBackend:
    """Files under root(). Writes are atomic (tmp + rename).

    read_json keeps the parsed document of a file that is not changing, and gives it back
    only while the file's inode, size, mtime and ctime are all unchanged: each call checks
    the file on disk first, so a change by any process (a background run, another server)
    is always seen. Each caller gets its own copy."""

    def __init__(self):
        self._memo: dict[tuple[str, str], tuple[tuple, bytes]] = {}   # (path, what) -> (stat, pickle)
        self._memo_bytes = 0
        self._lock = threading.Lock()
        self._root = (None, "")

    def _path(self, key: str) -> Path:
        return Path(self._spath(key))

    def _spath(self, key: str) -> str:
        # plain strings: pathlib here cost a tenth of every read (profile 2026-12-11)
        env = os.environ.get("RESEARCH_DATA_DIR")
        if self._root[0] != (env,):
            self._root = ((env,), str(root()))
        return os.path.join(self._root[1], _check(key))

    def _read_file(self, path: str, key: str) -> tuple[bytes, os.stat_result | None]:
        """The file's bytes, and its stat when the bytes are known to match it (the stat
        before and after the read agree and the size is what was read), else None."""
        try:
            fd = os.open(path, os.O_RDONLY)
        except (FileNotFoundError, NotADirectoryError, IsADirectoryError, PermissionError):
            raise KeyError(key) from None
        try:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode):
                raise KeyError(key)
            counts["disk"] += 1
            with os.fdopen(os.dup(fd), "rb") as f:
                data = f.read()
            st2 = os.fstat(fd)
        finally:
            os.close(fd)
        same = _sig(st) == _sig(st2) and len(data) == st.st_size
        return data, (st if same else None)

    def read(self, key: str) -> bytes:
        return self._read_file(self._spath(key), key)[0]

    def _hit(self, path: str, what: str):
        """The remembered value when the file is unchanged since it was remembered."""
        try:
            st = os.stat(path)    # always asked of the disk, before anything is read
        except OSError:
            return None
        hit = self._memo.get((path, what))
        return hit[1] if hit is not None and hit[0] == _sig(st) else None

    def _keep(self, path: str, what: str, st, value) -> None:
        if st is None or time.time() - max(st.st_mtime, st.st_ctime) < SETTLED_S:
            return    # changing now, or the bytes read may not match the stat: never kept
        blob = pickle.dumps(value, protocol=pickle.HIGHEST_PROTOCOL)
        with self._lock:
            old = self._memo.pop((path, what), None)
            self._memo_bytes -= len(old[1]) if old else 0
            if self._memo_bytes + len(blob) > CACHE_CAP:
                self._memo.clear()
                self._memo_bytes = 0
            self._memo[(path, what)] = (_sig(st), blob)
            self._memo_bytes += len(blob)

    def _load(self, path: str, key: str):
        """(document, the stat it matches or None)."""
        blob = self._hit(path, "json")
        if blob is not None:
            return pickle.loads(blob), None
        data, st = self._read_file(path, key)
        doc = json.loads(data)
        self._keep(path, "json", st, doc)
        return doc, st

    def read_json(self, key: str):
        return self._load(self._spath(key), key)[0]

    def derived(self, key: str, what: str, fn):
        """fn(document at key), remembered under `what` while the file is unchanged."""
        path = self._spath(key)
        blob = self._hit(path, what)
        if blob is not None:
            return pickle.loads(blob)
        doc, st = self._load(path, key)
        if st is None:      # the document came from memory: take the stat that goes with it
            data, st = self._read_file(path, key)
            doc = json.loads(data)
        out = fn(doc)
        self._keep(path, what, st, out)
        return out

    def tree_stamp(self, prefixes) -> str:
        """A short text that changes when a file is added, removed or replaced under the
        prefixes (each folder's mtime), or when a .jsonl file there grows. Only a hint that
        something changed, never a cache key: log.jsonl is left out, as every call adds to it."""
        h = hashlib.blake2b(digest_size=12)
        base = self._spath("x")[:-1]
        for prefix in prefixes:
            start = base + prefix.strip("/")
            for folder, dirs, files in os.walk(start):
                dirs.sort()
                try:
                    h.update(f"{folder}\0{os.stat(folder).st_mtime_ns}\0{len(files)}\n".encode())
                    for f in sorted(files):
                        if f.endswith(".jsonl") and not f.endswith("log.jsonl"):
                            s = os.stat(os.path.join(folder, f))
                            h.update(f"{f}\0{s.st_size}\0{s.st_mtime_ns}\n".encode())
                except OSError:
                    h.update(b"gone\n")
        return h.hexdigest()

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
        return os.path.isfile(self._spath(key))

    def delete(self, key: str) -> None:
        p = self._spath(key)
        if not os.path.isfile(p):
            raise KeyError(key)
        os.unlink(p)

    def list(self, prefix: str, max_depth: int | None = None) -> list[str]:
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
        top = str(start).count(os.sep)
        for folder, dirs, files in os.walk(start):
            if max_depth is not None and folder.count(os.sep) - top >= max_depth:
                dirs.clear()     # files at this depth are listed, deeper folders are not walked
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
    counts["read"] += 1
    return _backend.read(key)


def write_bytes(key: str, data: bytes, *, overwrite: bool = True) -> str:
    _backend.write(key, data, overwrite=overwrite)
    return key


def read_json(key: str):
    counts["read"] += 1
    cached = getattr(_backend, "read_json", None)   # the disk keeps parsed files (see DiskBackend)
    return cached(key) if cached else json.loads(_backend.read(key))


def write_json(key: str, doc, *, overwrite: bool = True) -> str:
    data = json.dumps(doc, indent=2, ensure_ascii=False).encode()
    _backend.write(key, data, overwrite=overwrite)
    return key


def append_jsonl(key: str, doc) -> None:
    _backend.append(key, (json.dumps(doc, ensure_ascii=False) + "\n").encode())


def derived(key: str, what: str, fn):
    """fn(read_json(key)), remembered while the file is unchanged on disk (DiskBackend), so
    a small part of a large file (its lineage) does not cost the whole file on every read.
    fn must depend on the document only. Each caller gets its own copy."""
    counts["read"] += 1
    keep = getattr(_backend, "derived", None)
    return keep(key, what, fn) if keep else fn(json.loads(_backend.read(key)))


def read_jsonl(key: str) -> list:
    if not _backend.exists(key):
        return []
    counts["read"] += 1
    return [json.loads(line) for line in _backend.read(key).decode().splitlines() if line.strip()]


def exists(key: str) -> bool:
    return _backend.exists(key)


def delete(key: str) -> None:
    """Remove one key (KeyError when missing). Only for derived files a stage moves
    (normalise moving a draft and its review files): raw captures are never deleted."""
    _backend.delete(key)


def list_keys(prefix: str, max_depth: int | None = None) -> list[str]:
    """Every key under prefix (recursive), sorted. max_depth: only keys at most that many
    folders below prefix."""
    if max_depth is None:
        return _backend.list(prefix)
    try:
        return _backend.list(prefix, max_depth=max_depth)
    except TypeError:     # a backend without depth: list all, keep the shallow ones
        base = prefix.rstrip("/").count("/") + 1 if prefix else 0
        return [k for k in _backend.list(prefix) if k.count("/") - base <= max_depth]


def tree_stamp(prefixes) -> str | None:
    """See DiskBackend.tree_stamp. None when the backend cannot say (then assume changed)."""
    f = getattr(_backend, "tree_stamp", None)
    return f(list(prefixes)) if f else None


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
