"""Retire complete, previously published display generations in the new live store only."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
import re

from . import member_archive, publisher
from .member_publisher import (
    _checked_marker, _fundamental_shape, _hash, _identity, _int, _json, _public_part_shape, _sha,
)
from .member_reference_publication import READY_INDEX, SCHEMA, reference_identity, validated_display

_LIVE_ID = "b2dd18ff-3424-4132-8d38-f10596902d8a"
_LIVE_NAME = "tentei-cloud-member-live"
_BINDING = "CLOUD_MEMBER_DB"
_ROOT = Path(r"D:\Codex\案件\Cloud 2.0\保管\会員画面世代")
_RECOVERY_DAY = "2026-12-29"
# Normalized sqlite_master definitions in 0001_history.sql. Missing
# or modified triggers must never reduce the concurrency guarantee silently.
_TRIGGER_SHA256 = "5154df364eb1f76ca408935285516612547c949b2e2f950d0e789f565788d27b"
_TRIGGERS = """SELECT sql FROM sqlite_master
  WHERE type='trigger' AND tbl_name GLOB 'private_projection_*' ORDER BY name"""
_HEAD = """SELECT c.epoch,c.retiring,r.identity,r.digest FROM private_projection_clock c
  LEFT JOIN private_projection_ready r ON r.singleton=1 WHERE c.singleton=1"""
_INDEX = """SELECT m.identity,m.digest,m.json,h.digest AS published,p.json AS marker,
  (SELECT count(*) FROM private_projection_part WHERE identity=m.identity) AS parts,
  (SELECT count(*) FROM private_projection_fundamental WHERE identity=m.identity) AS reports
  FROM private_projection_manifest m
  LEFT JOIN private_projection_published h ON h.identity=m.identity
  LEFT JOIN private_projection_part p ON p.identity=m.identity AND p.kind='analytics' AND p.idx=?
  ORDER BY m.identity"""
_PRIVATE = re.compile(
    r'["\'](?:discord_?(?:user_?)?id|user_?id|account_?id|device_?id|access_?token|refresh_?token|'
    r'subscription|push_?endpoint|endpoint|p256dh|authorization|cookie|session|email)["\']\s*:',
    re.I,
)


def _check(ok, code="member_retention_inconsistent"):
    if not ok:
        raise ValueError(code)


def _target(db, root):
    _check(type(db) is publisher.WranglerD1 and db.external is True and db.require_primary is True
           and db.binding == _BINDING and publisher._MEMBER_DATABASE_ID == _LIVE_ID,
           "member_retention_wrong_database")
    config = publisher.read(publisher._canonical_member_config(db.repo, db.binding))
    matches = [r for r in config["d1_databases"] if r["binding"] == _BINDING
               or r["database_name"] in (_BINDING, _LIVE_NAME) or r["database_id"] == _LIVE_ID]
    _check(len(matches) == 1 and matches[0]["database_id"] == _LIVE_ID
           and matches[0]["binding"] == _BINDING and matches[0]["database_name"] == _LIVE_NAME
           and matches[0]["remote"] is False, "member_retention_wrong_database")
    _check(root == _ROOT and root.is_absolute() and root.is_dir()
           and root.resolve(strict=True) == root, "member_retention_wrong_archive")


def _snapshot(db):
    head, inventory, triggers = db.batch([(_HEAD, ()), (_INDEX, (READY_INDEX,)), (_TRIGGERS, ())])
    _check(len(head) == 1 and head[0]["retiring"] == 0 and _int(head[0]["epoch"]))
    definition = "\n".join(" ".join(t["sql"].split()) for t in triggers)
    _check(_sha(definition.encode()) == _TRIGGER_SHA256, "member_retention_trigger_mismatch")
    index = {r["identity"]: r for r in inventory}
    _check(len(index) == len(inventory))
    epoch, key, digest = (head[0][k] for k in ("epoch", "identity", "digest"))
    if key is None:
        _check(digest is None)
        return epoch, None, index
    _checked_marker({"identity": key, "digest": digest})
    _check(key in index and index[key]["digest"] == index[key]["published"] == digest,
           "member_retention_ready_history_mismatch")
    return epoch, key, index


def _complete(index, key):
    """Do not infer historical publication from row counts or status=READY."""
    base = index[key]
    if base["published"] is None or base["published"] != base["digest"]:
        return None
    try:
        source = _json(key)
        if _identity(source) != key:
            return None
        keys = (key, *(reference_identity(source, n) for n in range(4)))
        # A V11 sibling, an unknown format or a partially staged family protects the entire source.
        if {k for k in index if k.partition("\n")[0] == key} != set(keys):
            return None
        for n, k in enumerate(keys):
            row = index[k]
            info = _json(row["json"])
            if (_identity(info["source"]) != key or not _hash(row["digest"])
                    or _sha(row["json"].encode()) != row["digest"]):
                return None
            if n == 0:
                if (info["schema"] != "NEW_A_SHARED_READONLY_VIEW_V3" or row["marker"] is not None
                        or not 5 <= row["parts"] == len(info["parts"]) <= 405
                        or not 1 <= row["reports"] == info["fundamental_reports"] <= 20_000):
                    return None
            elif (info["schema"] != SCHEMA or type(info["filter"]) is not int or info["filter"] != n-1
                  or row["reports"] != 0 or row["published"] is not None or not row["marker"]
                  or _json(row["marker"]) != {"digest": row["digest"]}
                  or not 2 <= row["parts"] == 1 + sum(len(v["parts"]) for v in info["variants"]) <= READY_INDEX+1):
                return None
        return source, keys
    except (KeyError, TypeError, ValueError, AttributeError):
        return None


def _plan(state, source, protected):
    _, active, index = state
    if active is None or not _complete(index, active):
        return []
    live = _json(active)
    today = datetime.now(timezone(timedelta(hours=9))).date().isoformat()
    last_day = min(today, live["as_of"], source["as_of"])
    last_revision = min(live["revision"], source["revision"])
    complete = []
    for key in index:
        family = _complete(index, key)
        if family and family[0]["as_of"] <= last_day and family[0]["revision"] <= last_revision:
            complete.append(family)
    keep_days = sorted({s["as_of"] for s, _ in complete}, reverse=True)[:3]
    return sorted((s["as_of"], keys) for s, keys in complete
                  if s["as_of"] < last_day and s["revision"] < last_revision
                  and s["as_of"] not in keep_days and s["as_of"] != _RECOVERY_DAY
                  and keys[0] not in protected)


def _read_family(db, keys, index):
    # Pull only the selected five manifests' children. Fixed keys and ordered
    # pages keep each result bounded. Page skew invalidates the snapshot.
    jobs = []
    rows = {k: ({f: index[k][f] for f in ("identity", "digest", "json")}, [], []) for k in keys}
    for key in keys:
        for column, table, order, size in (("parts", "part", "kind,idx", 48),
                                          ("reports", "fundamental", "sha256", 256)):
            count = index[key][column]
            sql = (f"SELECT identity,{order},json FROM private_projection_{table} "
                   f"WHERE identity=? ORDER BY {order} LIMIT ? OFFSET ?")
            for offset in range(0, count, size):
                jobs.append((key, column, sql, min(size, count-offset), offset))

    def fetch(job):
        key, column, sql, size, offset = job
        page = db.query(sql, (key, size, offset))
        _check(len(page) == size and all(r["identity"] == key for r in page))
        return page

    with ThreadPoolExecutor(max_workers=3) as pool:
        for job, page in zip(jobs, pool.map(fetch, jobs)):
            rows[job[0]][1 if job[1] == "parts" else 2].extend(page)
    return rows


def _check_public(manifest, parts, reports):
    # The archive validates every pin and FK and restores into fresh SQLite.
    # Also enforce the publisher's public-only schemas before any disk write.
    info = _json(manifest["json"])
    source = info["source"]
    if info["schema"] == SCHEMA:
        variants = {}
        for item in info["variants"]:
            text = "".join(_json(parts[p["index"]]["json"])["markup"] for p in item["parts"])
            _check(not _PRIVATE.search(text), "member_retention_private_data")
            variants[item["item"]] = text
        checked = validated_display({"source": source, "filter": info["filter"], "variants": variants}, source)
        _check(checked == (manifest["json"], [r["json"] for r in parts[:-1]]))
        return
    _check(set(info) == {"schema", "audience", "basis", "source", "history_layout", "fundamental_reports", "parts"}
           and info["audience"] == "AUTHENTICATED_TIERED_DISCORD_VIEW"
           and info["basis"] == "SHARED_SIMULATION_DEFAULTS_NOT_OWNER_SETTINGS")
    layout = info["history_layout"]
    _check(set(layout) == {"premium_pages", "completed_pages"})
    premium, completed = layout["premium_pages"], layout["completed_pages"]
    _check(_int(premium, 1, 200) and _int(completed, 0, premium))
    for desc in info["parts"]:
        _check(set(desc) == {"kind", "index", "rows", "bytes", "sha256"})
    for row in parts:
        kind, idx, part = row["kind"], row["idx"], _json(row["json"])
        view = kind
        if kind == "history" and idx >= premium:
            view = "dashboard" if idx == premium + completed else "completed"
        _public_part_shape(part, kind, idx, len(part["rows"]), source["as_of"], view, True)
    for row in reports:
        report = _json(row["json"])
        _fundamental_shape(report, (report["date"], report["symbol"]))


def _backup(root, rows):
    for projection in rows.values():
        _check_public(*projection)
    for key, projection in rows.items():
        path = member_archive.archive_projection(root, *projection)
        _check(path == member_archive.archive_path(root, key), "member_retention_archive_path")
    for key, projection in rows.items():
        restored = member_archive.load_projection(member_archive.archive_path(root, key))
        _check(restored == projection, "member_retention_archive_mismatch")


def _retire_batch(state, keys):
    epoch, active, index = state
    _check(active not in keys and len(keys) == len(set(keys)) == 5)
    current = "EXISTS (SELECT 1 FROM private_projection_ready WHERE singleton=1 AND identity=? AND digest=?)"
    pointer = (active, index[active]["digest"])
    placeholders = ",".join("?" for _ in keys)
    where = f"identity IN ({placeholders})"
    guards = ["retiring=0", "epoch=?", current,
              "(SELECT count(*) FROM private_projection_manifest)=?",
              "EXISTS (SELECT 1 FROM private_projection_published WHERE identity=? AND digest=?)"]
    args = [epoch, *pointer, len(index), keys[0], index[keys[0]]["digest"]]
    for key in keys:
        guards.append("EXISTS (SELECT 1 FROM private_projection_manifest WHERE identity=? AND digest=?)")
        args.extend((key, index[key]["digest"]))
    tables = ("private_projection_part", "private_projection_fundamental", "private_projection_manifest")
    for table, name in zip(tables, ("parts", "reports")):
        guards.append(f"(SELECT count(*) FROM {table} WHERE {where})=?")
        args.extend((*keys, sum(index[k][name] for k in keys)))
    # CASE's impossible values deliberately fail the clock CHECK constraint.
    # Do not split these five statements into separate imports or retry them.
    before = " AND ".join(guards)
    statements = [(f"""UPDATE private_projection_clock
        SET retiring=CASE WHEN {before} THEN 1 ELSE 2 END WHERE singleton=1""", tuple(args))]
    after = ["retiring=1", "epoch=?", current, "(SELECT count(*) FROM private_projection_manifest)=?"]
    args = [epoch, *pointer, len(index)-len(keys)]
    for table in tables:
        statements.append((f"""DELETE FROM {table} WHERE {where} AND
          (SELECT retiring FROM private_projection_clock WHERE singleton=1)=1""", keys))
        after.append(f"NOT EXISTS (SELECT 1 FROM {table} WHERE {where})")
        args.extend(keys)
    finished = " AND ".join(after)
    statements.append((f"""UPDATE private_projection_clock
        SET epoch=CASE WHEN {finished} THEN epoch+1 ELSE -1 END,retiring=0 WHERE singleton=1""", tuple(args)))
    return statements


def retain_member_history(member_db, archive_root: Path, source: dict, official_ready, *, protected=()) -> dict:
    """Before staging, protect three published dates plus all explicit source dictionaries.

    The owner callback must read its primary. A failed write is reconciled
    once on the member primary; it is never resubmitted by this operation.
    """
    root = Path(archive_root)
    identity = _identity(source)
    held = {_identity(row) for row in protected} | {identity}
    _target(member_db, root)

    def owner():
        _check(_identity(official_ready()) == identity, "member_retention_owner_changed")

    owner()
    state = _snapshot(member_db)
    plan = _plan(state, _json(identity), held)
    retired, reconciled = [], 0
    for day, keys in plan:
        epoch, active, index = state
        _check((day, keys) in _plan(state, _json(identity), held))
        rows = _read_family(member_db, keys, index)
        _backup(root, rows)
        del rows
        batch = _retire_batch(state, keys)
        expected = epoch+1, active, {k: v for k, v in index.items() if k not in keys}
        _check(_snapshot(member_db) == state, "member_retention_changed")
        owner()
        _target(member_db, root)
        uncertain = False
        try:
            member_db.batch(batch)
        except Exception:
            uncertain = True
        try:
            observed = _snapshot(member_db)
        except Exception:
            raise RuntimeError("member_retention_unconfirmed_reconcile_before_retry") from None
        if observed != expected:
            raise RuntimeError("member_retention_unconfirmed_reconcile_before_retry")
        owner()
        state = observed
        reconciled += int(uncertain)
        retired.append(day)
    return {"status": "retired" if retired else "retained", "generations": len(retired),
            "projections": 5 * len(retired), "days": retired, "reconciled": reconciled}
