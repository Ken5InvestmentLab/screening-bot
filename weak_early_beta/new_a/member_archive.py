"""Immutable, local backup of one private member projection. Never activates a view.

The caller supplies an absolute, private local directory. A file contains a format
tag, a SHA-256 checksum of the compressed bytes and a gzip stream of UTF-8 JSON
lines. Inner D1 JSON strings are *not* re-encoded or normalized on restoration.
No archive provides paths, SQL, or an executable database. A checksum detects
corruption; compare with the original D1 rows before retiring a generation.
"""

import datetime
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import tempfile
import zlib


_MAGIC = b"NEW_A_MEMBER_ARCHIVE_V1\n"
_MAX_BYTES = 512 * 1024 * 1024
_MAX_LINE = 512 * 1024
_PART_KINDS = ("analytics", "chart", "history")
_KEY = ("status", "dataset_id", "revision", "as_of", "source_version")
_DIGEST = re.compile("[0-9a-f]{64}")
_READY = 10_000
# Only the three display tables from member-migrations/0001 and 0005.
# In particular, neither personal settings nor a ready pointer is restorable here.
_SCHEMA = """
PRAGMA foreign_keys=ON;
CREATE TABLE private_projection_manifest (
  identity TEXT PRIMARY KEY NOT NULL,
  digest TEXT UNIQUE NOT NULL CHECK (length(digest) = 64),
  json TEXT NOT NULL CHECK (json_valid(json))
);
CREATE TABLE private_projection_part (
  identity TEXT NOT NULL REFERENCES private_projection_manifest(identity),
  kind TEXT NOT NULL CHECK (kind IN ('history', 'analytics', 'chart')),
  idx INTEGER NOT NULL CHECK (idx >= 0),
  json TEXT NOT NULL CHECK (json_valid(json)),
  PRIMARY KEY (identity, kind, idx)
);
CREATE TABLE private_projection_fundamental (
  identity TEXT NOT NULL REFERENCES private_projection_manifest(identity),
  sha256 TEXT NOT NULL CHECK (length(sha256) = 64 AND sha256 NOT GLOB '*[^0-9a-f]*'),
  json TEXT NOT NULL CHECK (json_valid(json) AND length(CAST(json AS BLOB)) BETWEEN 1 AND 16384),
  PRIMARY KEY (identity, sha256)
);
"""


def _check(condition):
    if not condition:
        raise ValueError("member_archive_mismatch")


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _json(text):
    def unique(pairs):
        result = dict(pairs)
        _check(len(result) == len(pairs))
        return result

    def invalid(_):
        raise ValueError("member_archive_nonfinite")

    try:
        return json.loads(text, object_pairs_hook=unique, parse_constant=invalid)
    except (ValueError, RecursionError):
        raise ValueError("member_archive_json_invalid") from None


def _directory(root, *, create=False):
    root = Path(root)
    _check(root.is_absolute() and ".." not in root.parts and root != Path(root.anchor))
    if os.name == "nt":
        _check(not root.drive.startswith("\\\\") and all(":" not in p and p.rstrip(" .") == p
                                                       for p in root.parts[1:]))
    # resolve() alone misses a redirection in the middle that leads back to the same tree.
    for node in (*reversed(root.parents), root):
        if create and node == root:
            root.mkdir(mode=0o700, exist_ok=True)
        info = node.lstat()
        _check(stat.S_ISDIR(info.st_mode) and not _redirect(info))
    _check(root.resolve(strict=True) == root)
    return root


def _redirect(info):
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    )


def archive_path(root: Path, identity: str) -> Path:
    """Only the identity fingerprint is used as a file name."""
    _check(type(identity) is str and 0 < len(identity) <= 512)
    return Path(root) / (_sha(identity.encode("utf-8")) + ".naarc")


def _ordered(manifest, parts, reports):
    _check(type(manifest) is dict and set(manifest) == {"identity", "digest", "json"})
    identity = manifest["identity"]
    _check(type(identity) is str and 0 < len(identity) <= 512)
    _check(type(parts) is list and 0 < len(parts) <= _READY + 1)
    _check(type(reports) is list and len(reports) <= 20_000)
    _check(type(manifest["json"]) is str and 0 < len(manifest["json"].encode()) <= 65_536)
    _check(_sha(manifest["json"].encode()) == manifest["digest"])
    part_keys = set()
    for r in parts:
        _check(type(r) is dict and set(r) == {"identity", "kind", "idx", "json"})
        _check(r["identity"] == identity and r["kind"] in _PART_KINDS
               and type(r["idx"]) is int and 0 <= r["idx"] <= _READY
               and type(r["json"]) is str and 0 < len(r["json"].encode()) <= 196_608)
        part_keys.add((r["kind"], r["idx"]))
    report_keys = set()
    for r in reports:
        _check(type(r) is dict and set(r) == {"identity", "sha256", "json"})
        _check(r["identity"] == identity and type(r["sha256"]) is str and _DIGEST.fullmatch(r["sha256"])
               and type(r["json"]) is str and 0 < len(r["json"].encode()) <= 16_384)
        report_keys.add(r["sha256"])
    _check(len(part_keys) == len(parts) and len(report_keys) == len(reports))
    return (manifest, sorted(parts, key=lambda row: (row["kind"], row["idx"])),
            sorted(reports, key=lambda row: row["sha256"]))


def _matches(raw, spec):
    _check(type(spec["bytes"]) is int and len(raw) == spec["bytes"] and _sha(raw) == spec["sha256"])


def _check_projection(manifest, parts, reports):
    """Check native UTF-8 pins, including the history-to-report join and reference markup."""
    info = _json(manifest["json"])
    source, schema = info["source"], info["schema"]
    _check(set(source) == set(_KEY) and source["status"] == "READY"
           and re.fullmatch("a-[0-9a-f]{20,64}", source["dataset_id"])
           and type(source["revision"]) is int and source["revision"] > 0
           and datetime.date.fromisoformat(source["as_of"]).isoformat() == source["as_of"]
           and _DIGEST.fullmatch(source["source_version"]))
    base = json.dumps({k: source[k] for k in _KEY}, separators=(",", ":"))
    if schema in ("NEW_A_MEMBER_REFERENCE_V11", "NEW_A_MEMBER_REFERENCE_V12"):
        mask = info["filter"] if schema.endswith("V12") else 0
        _check(type(mask) is int and 0 <= mask <= 3)
        _check(manifest["identity"] == base + "\n" + schema + (f"\nfilter={mask}" if mask else ""))
        _check(not reports and all(r["kind"] == "analytics" for r in parts))
        _check(parts[-1]["idx"] == _READY and _json(parts[-1]["json"]) == {"digest": manifest["digest"]})
        pos = 0
        names = set()
        for item in info["variants"]:
            _check(type(item["item"]) is str and item["item"] not in names and 0 < len(item["parts"]) <= 96)
            names.add(item["item"])
            markup = bytearray()
            for descriptor in item["parts"]:
                _check(type(descriptor["index"]) is int and descriptor["index"] == pos < len(parts) - 1)
                part = parts[pos]
                _check(part["idx"] == pos)
                _matches(part["json"].encode(), descriptor)
                chunk = _json(part["json"])
                _check(set(chunk) == {"markup"} and type(chunk["markup"]) is str)
                markup.extend(chunk["markup"].encode())
                pos += 1
            _matches(markup, item)
        _check(0 < pos == len(parts) - 1)
        return

    _check(schema in {f"NEW_A_SHARED_READONLY_VIEW_V{i}" for i in (1, 2, 3)} and manifest["identity"] == base)
    inventory = {(r["kind"], r["idx"]): r["json"] for r in parts}
    expected = {}
    for descriptor in info["parts"]:
        k, i = descriptor["kind"], descriptor["index"]
        _check(type(i) is int and (k, i) in inventory)
        raw = inventory.pop((k, i))
        _matches(raw.encode(), descriptor)
        part = _json(raw)
        _check(part["kind"] == k and type(part["index"]) is int and part["index"] == i
               and type(part["rows"]) is list and type(descriptor["rows"]) is int
               and len(part["rows"]) == descriptor["rows"])
        if k == "history":
            for row in part["rows"]:
                if "fundamental_sha256" in row:
                    pin = row["fundamental_sha256"]
                    _check(pin not in expected)
                    expected[pin] = (row["date"], row["symbol"])
    count = info["fundamental_reports"] if schema.endswith("V3") else 0
    _check(not inventory and type(count) is int and count == len(expected) == len(reports))
    for report in reports:
        pin = report["sha256"]
        _check(_sha(report["json"].encode()) == pin)
        item = _json(report["json"])
        _check(expected.pop(pin) == (item["date"], item["symbol"]))


def _sqlite_check(rows):
    """Independently restore into empty SQLite and check every stored UTF-8 value and key."""
    manifest, parts, reports = rows
    db = sqlite3.connect(":memory:")
    try:
        db.executescript(_SCHEMA)
        with db:
            db.execute("INSERT INTO private_projection_manifest VALUES (:identity,:digest,:json)", manifest)
            db.executemany("INSERT INTO private_projection_part VALUES (:identity,:kind,:idx,:json)", parts)
            db.executemany("INSERT INTO private_projection_fundamental VALUES (:identity,:sha256,:json)", reports)
        _check(db.execute("PRAGMA foreign_keys").fetchone() == (1,))
        _check(not db.execute("PRAGMA foreign_key_check").fetchall())
        _check(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)])
        db.text_factory = bytes
        for sql, group in (
            ("SELECT identity,digest,json FROM private_projection_manifest", [manifest]),
            ("SELECT identity,kind,idx,json FROM private_projection_part ORDER BY kind,idx", parts),
            ("SELECT identity,sha256,json FROM private_projection_fundamental ORDER BY sha256", reports),
        ):
            cursor = db.execute(sql)
            keys = [col[0] for col in cursor.description]
            for row, expected in zip(cursor, group, strict=True):
                _check(tuple(v.encode("utf-8") if isinstance(v, str) else v
                             for v in (expected[k] for k in keys)) == row)
        _check_projection(*rows)
    finally:
        db.close()


def _checksum(stream):
    # No dependency on hashlib.file_digest (the publisher can run on 3.10).
    checksum = hashlib.sha256()
    while chunk := stream.read(1024 * 1024):
        checksum.update(chunk)
    return checksum.digest()


def _write(stream, rows):
    manifest, parts, reports = rows
    stream.write(_MAGIC + bytes(32))
    offset = stream.tell()
    with gzip.GzipFile(fileobj=stream, filename="", mode="wb", compresslevel=6, mtime=0) as data:
        total = 0
        for row in ([len(parts), len(reports)], manifest, *parts, *reports):
            line = (json.dumps(row, ensure_ascii=False, separators=(",", ":"), sort_keys=True,
                               allow_nan=False) + "\n").encode("utf-8")
            total += len(line)
            _check(len(line) <= _MAX_LINE and total <= _MAX_BYTES)
            data.write(line)
    _check(stream.tell() <= _MAX_BYTES)
    stream.seek(offset)
    pin = _checksum(stream)
    stream.seek(len(_MAGIC))
    stream.write(pin)
    stream.flush()
    os.fsync(stream.fileno())


def _read(stream):
    stream.seek(0)
    _check(stream.read(len(_MAGIC)) == _MAGIC)
    expected = stream.read(32)
    offset = stream.tell()
    _check(_checksum(stream) == expected)
    stream.seek(offset)
    with gzip.GzipFile(fileobj=stream, mode="rb") as data:
        def line():
            raw = data.readline(_MAX_LINE + 1)
            _check(len(raw) <= _MAX_LINE and raw.endswith(b"\n") and data.tell() <= _MAX_BYTES)
            return _json(raw.decode("utf-8"))

        counts = line()
        _check(type(counts) is list and len(counts) == 2 and all(type(i) is int for i in counts)
               and 0 < counts[0] <= _READY + 1 and 0 <= counts[1] <= 20_000)
        rows = _ordered(line(), [line() for _ in range(counts[0])], [line() for _ in range(counts[1])])
        _check(not data.read(1))
    return rows


def _restore(path, *, temporary=False):
    _directory(path.parent)
    info = path.lstat()
    _check(stat.S_ISREG(info.st_mode) and not _redirect(info) and 0 < info.st_size <= _MAX_BYTES)
    with path.open("rb") as stream:
        _check(os.path.samestat(info, os.fstat(stream.fileno())))
        rows = _read(stream)
        after = path.lstat()
        _check(os.path.samestat(after, info) and after.st_mtime_ns == info.st_mtime_ns
               and after.st_size == info.st_size and not _redirect(after))
    _check(temporary or path == archive_path(path.parent, rows[0]["identity"]))
    _sqlite_check(rows)
    return rows


def _load(path, *, temporary=False):
    try:
        return _restore(path, temporary=temporary)
    except (gzip.BadGzipFile, EOFError, zlib.error, sqlite3.Error, KeyError, TypeError,
            ValueError, OverflowError, RecursionError, AttributeError):
        raise ValueError("member_archive_restore_failed") from None


def load_projection(path: Path) -> tuple[dict, list[dict], list[dict]]:
    """Return the D1 rows after a complete local restore. Never contact a remote service."""
    path = Path(path)
    _check(re.fullmatch(r"[0-9a-f]{64}\.naarc", path.name))
    return _load(path)


def archive_projection(root: Path, manifest: dict, parts: list[dict], reports: list[dict]) -> Path:
    """Write once, tolerate only exact replays, and verify the final path by reading it back."""
    rows = _ordered(manifest, parts, reports)
    path = archive_path(root, manifest["identity"])
    root = path.parent
    _directory(root, create=True)
    if not os.path.lexists(path):
        fd, name = tempfile.mkstemp(prefix=".new-a-", suffix=".tmp", dir=root)
        temp = Path(name)
        written = os.fstat(fd)
        try:
            with os.fdopen(fd, "w+b") as stream:
                _write(stream, rows)
            _check(_load(temp, temporary=True) == rows)
            _directory(root)
            _check(os.path.samestat(written, temp.lstat()))
            try:
                if os.name == "nt":
                    # Windows rename has CREATE_NEW semantics for an existing destination.
                    os.rename(temp, path)
                else:
                    # POSIX rename would overwrite an existing generation.
                    os.link(temp, path, follow_symlinks=False)
                    directory = os.open(root, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
                    try:
                        os.fsync(directory)
                    finally:
                        os.close(directory)
            except FileExistsError:
                pass  # A concurrent writer won. Its exact bytes must still be verified.
        finally:
            if os.path.lexists(temp):
                _directory(root)
                if os.path.samestat(written, temp.lstat()):
                    temp.unlink()
    _check(load_projection(path) == rows)
    return path
