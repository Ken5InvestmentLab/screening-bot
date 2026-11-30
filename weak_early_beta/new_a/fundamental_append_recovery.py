"""Analyze an independently completed append without rewriting its stopped runner."""

import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path
import sqlite3
from uuid import uuid4

from .files import atomic_write, digest, file_sha, private_root, read

SCHEMA = "NEW_A_APPEND_FUNDAMENTAL_RECOVERY_V1"
COMPLETION = "CLOUD_NOV30_OWNER_APPEND_COMPLETION_V1"
EVIDENCE = (
    "owner-append-detect.json", "owner-append-owner.json", "owner-append-member.json",
    "owner-append-preview.json", "owner-append-send.json",
    "final-publication/final-readback.json", "final-publication/free-paid-parity.json",
    "final-publication/frozen-closed-economics.json", "final-publication/notification-readback.json",
)


def check(value, message):
    if not value:
        raise ValueError("Append fundamental recovery: " + message)


def owned_json(path, limit=8 * 1024 * 1024):
    path = Path(path)
    check(path.is_absolute() and path.resolve() == path and path.is_file()
          and path.stat().st_size <= limit, "evidence must be a bounded exact regular file")
    return read(path)


def instant(value):
    from .fundamentals import _instant
    return _instant(value)


def _completion(path, day, daily, daily_sha256):
    value = owned_json(path)
    check(value.get("schema") == COMPLETION and day == "2026-11-30" and value.get("date") == day
          and value.get("original_stopped_runner_completion_rewritten") is False
          and value.get("past_notification_resends") == 0
          and value.get("new_fundamental_research") == "NOT_REQUESTED_EXISTING_386_RETAINED"
          and value.get("no_owned_daily_lock") is True
          and set(value.get("evidence", {})) == set(EVIDENCE), "independent completion contract differs")
    check(instant(value["completed_at"]) <= dt.datetime.now(dt.timezone.utc), "completion is in the future")
    artifacts = {}
    for name in EVIDENCE:
        expected = path.parent / name
        pin = value["evidence"][name]
        check(set(pin) == {"file", "sha256"} and Path(pin["file"]) == expected
              and file_sha(expected) == pin["sha256"], "completion evidence changed: " + name)
        artifacts[name] = owned_json(expected)
    stop_path = path.parent / "stopped-owned-daily.lock.json"
    stop = owned_json(stop_path)
    check(stop.get("schema") == "CLOUD_OWNER_REQUESTED_STOP_RECONCILIATION_V1"
          and stop.get("processes_absent") is True and stop.get("original_progress_preserved") is True
          and stop.get("original_completion_claimed") is False
          and stop.get("automatic_recovery_reservation_reset") is False
          and stop.get("progress_sha256") == daily_sha256
          and stop.get("lock_sha256") == file_sha(path.parent / "stopped-owned-daily.lock")
          and daily.get("startedAt") == stop.get("stopped_run") and daily.get("date") == day
          and daily.get("ok") is False and not daily.get("completedAt"), "original stopped daily differs")
    for action in ("detect", "owner", "member", "preview", "send"):
        stage = artifacts[f"owner-append-{action}.json"]
        check(stage.get("schema") == "CLOUD_OWNER_APPEND_STAGE_V1" and stage.get("action") == action
              and stage.get("date") == day and stage.get("ok") is True and stage.get("completedAt")
              and stage.get("source_commit") == value.get("source_commit")
              and stage.get("automatic_retry_counter_reset") is False
              and stage.get("originalRunId") == stop.get("original_run")
              and stage.get("ownerStopSha256") == file_sha(stop_path)
              and stage.get("nativeOwnerReadbackSha256") == file_sha(path.parent / "append-native-owner.json"),
              "successful append stage provenance differs: " + action)
    detect = artifacts["owner-append-detect.json"]["result"]
    owner = artifacts["owner-append-owner.json"]["result"]
    member = artifacts["owner-append-member.json"]["result"]
    send = artifacts["owner-append-send.json"]["result"]
    audit = artifacts["final-publication/final-readback.json"]
    notices = artifacts["final-publication/notification-readback.json"]
    check(detect.get("identity") == "NEW_A_CLOUD_DAILY_V1" and detect.get("strategy") == "A_BASE"
          and detect.get("detection_executed") is True and detect.get("dry_run") is False
          and detect.get("latest_session") == day and detect.get("fundamentals") == "NOT_REQUESTED"
          and type(detect.get("selector_rows_latest")) is int and detect["selector_rows_latest"] > 0
          and detect["selector_rows_latest"] == value.get("new_detections"), "append detection differs")
    check(owner.get("published") is True and owner.get("active_readback_verified") is True
          and owner.get("snapshot_sha256") == detect.get("snapshot_sha256")
          and member.get("published") is True and member.get("active_readback_verified") is True
          and member.get("source") == audit.get("source") == notices.get("published_generation_unchanged")
          and audit.get("primary_readback_verified") is True
          and send.get("dry_run") is False and send.get("date") == day
          and send.get("pending_discord_messages") == 0
          and send.get("snapshot_sha256") == detect["snapshot_sha256"]
          and notices.get("past_notification_resends") == 0
          and all(item.get("exact_message_readback") is True for item in notices.get("messages", []))
          and notices.get("messages"), "append publication or SENT readback differs")
    return value, detect, owner, member


def _outbox(path):
    check(path.resolve() == path and path.is_file(), "SENT outbox missing")
    db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    try:
        for table in ("new_a_delivery", "new_a_discord_batch"):
            rows = db.execute("SELECT status,COUNT(*) FROM " + table + " GROUP BY status").fetchall()
            check(rows and all(status == "SENT" for status, count in rows), "unresolved delivery remains")
    finally:
        db.close()
    return file_sha(path)


def _primary(repo, root, run, config):
    """Read both current D1 primaries; an old local success receipt is insufficient."""
    from .member_publication import current_owner_input, ready_identity
    from .member_publisher import read_member_marker
    from .publisher import WranglerD1
    owner_db = WranglerD1(repo, root / "sql", execute=True, node=config["nodePath"], require_primary=True)
    member_db = WranglerD1(repo, root / "sql", execute=True, node=config["nodePath"], binding="CLOUD_MEMBER_DB")
    try:
        row, manifest, active, bundle = current_owner_input(root, owner_db)
        ready = ready_identity(row, manifest)
        local = read(root / "latest-member-publication.json")
        marker = read_member_marker(member_db)
        check(marker is not None and json.loads(marker["identity"]) == ready
              and marker["digest"] == local.get("projection_sha256")
              and local.get("source") == ready and local.get("published") is True
              and local.get("active_readback_verified") is True, "current member primary differs")
        stored = member_db.query("SELECT digest,json FROM private_projection_manifest WHERE identity=?", (marker["identity"],))
        check(len(stored) == 1 and stored[0]["digest"] == marker["digest"]
              and hashlib.sha256(stored[0]["json"].encode()).hexdigest() == marker["digest"]
              and json.loads(stored[0]["json"]).get("source") == ready, "member manifest integrity differs")
        return {"ready": ready, "owner_active_sha256": active, "member": marker}
    finally:
        member_db.close()
        owner_db.close()


def validate_append(repo, runtime, day, completion_path, *, expected_pins=None):
    from .fundamentals import approved_recovery_source, _manifest, _rows
    from .publication import validate_for_owner_read
    repo, runtime, completion_path = Path(repo).resolve(), Path(runtime).resolve(), Path(completion_path)
    root = private_root(repo)
    config = read(repo / ".cache/weak_early_beta/daily-runner.config.json")
    check(Path(config["repoPath"]).resolve() == repo and Path(config["runtimeDir"]).resolve() == runtime
          and runtime.is_relative_to(repo) and not (runtime / "daily.lock").exists()
          and not (runtime / "fundamental-correction.lock").exists(), "runtime owner or active work differs")
    daily_file, producer = runtime / "daily-latest.json", root / "latest-run.json"
    daily, run = read(daily_file), read(producer)
    completion, detect, owner, member = _completion(completion_path, day, daily, file_sha(daily_file))
    check(run.get("identity") == "NEW_A_CLOUD_DAILY_V1" and run.get("strategy") == "A_BASE"
          and run.get("latest_session") == day and run.get("detection_executed") is True
          and run.get("dry_run") is False and not run.get("delayed_recovery")
          and all(run.get(key) == detect.get(key) for key in ("source_sha256", "snapshot_sha256", "snapshot_file"))
          and run.get("selector_rows_latest") == detect["selector_rows_latest"], "current producer differs from append")
    target = root / "runs" / day / run["source_sha256"] / "live"
    snapshot_path = target / "snapshot.json"
    check(target.resolve() == target and Path(run["snapshot_file"]) == snapshot_path, "snapshot escaped its exact run")
    snapshot = validate_for_owner_read(owned_json(snapshot_path), {"owner": True, "role_authorized": True, "current": True})
    check(snapshot["payload_sha256"] == run["snapshot_sha256"] and snapshot["as_of"] == day
          and snapshot["observation_kind"] == "LIVE_OBSERVATION"
          and snapshot["new_live_signals"] == detect["selector_rows_latest"], "current snapshot differs")
    base = Path(run["bundle_directory"])
    check(base.resolve() == base and base.parent == target, "bundle escaped its exact run")
    manifest, receipt = _manifest(base)
    check(manifest["daily_snapshot_sha256"] == snapshot["payload_sha256"], "bundle snapshot differs")
    publication = read(root / "latest-publication.json")
    check(all(publication.get(k) == owner.get(k) for k in
              ("dataset_id", "revision", "source_version", "manifest_sha256", "snapshot_sha256", "as_of")),
          "the append generation is no longer current")
    primary = _primary(repo, root, run, config)
    check(primary["ready"] == member["source"], "the current primary generation differs from append")
    pins = {"completion_sha256": file_sha(completion_path), "stopped_daily_sha256": file_sha(daily_file),
            "producer_sha256": file_sha(producer), "snapshot_file_sha256": file_sha(snapshot_path),
            "outbox_sha256": _outbox(root / "notification-outbox.sqlite"),
            "owner_publication_sha256": file_sha(root / "latest-publication.json"),
            "member_publication_sha256": file_sha(root / "latest-member-publication.json"),
            "primary_sha256": digest(primary)}
    if expected_pins is not None:
        check(pins == expected_pins, "frozen append, producer, primary or SENT evidence changed")
    source = approved_recovery_source(repo)
    return {"pins": pins, "source_commit": source, "daily": daily, "run": run, "snapshot": snapshot,
            "rows": _rows(base, manifest), "target": target}


def _research_claim(path, context):
    from .fundamentals import make_claim
    claim = owned_json(path)
    start = owned_json(Path(path).parent / "origin.json")
    snapshot, rows, run = context["snapshot"], context["rows"], context["run"]
    cutoff = claim.get("analysisStartedAt")
    check(start.get("schema") == "CLOUD_APPEND_RESEARCH_ONLY_CLAIM_V1"
          and start.get("claim_sha256") == file_sha(path)
          and start.get("claim_path") == str(path)
          and start.get("snapshot_sha256") == snapshot["payload_sha256"]
          and start.get("snapshot_file") == run["snapshot_file"]
          and start.get("producer_sha256") == context["pins"]["producer_sha256"]
          and start.get("source_version") == run["source_version"]
          and start.get("bundle_directory") == run["bundle_directory"]
          and start.get("date") == snapshot["as_of"]
          and start.get("production_claim_created") is False and start.get("production_imported") is False
          and start.get("detection_executed") is False and start.get("notifications_sent") == 0
          and start.get("research_started_at") == cutoff
          and instant(cutoff) <= dt.datetime.now(dt.timezone.utc),
          "research start evidence differs")
    check(claim == make_claim(snapshot, rows, cutoff), "research claim escaped the exact detection batch")
    return claim


def begin(repo, runtime, day, completion_path, *, research_claim=None):
    """Acquire a real analysis-only lease, then create or retain the exact claim."""
    from .fundamentals import make_claim, _immutable
    repo, runtime = Path(repo).resolve(), Path(runtime).resolve()
    check(not (runtime / "fundamental-recovery.lock").exists(), "another recovery owner exists")
    context = validate_append(repo, runtime, day, Path(completion_path))
    claim_path = context["target"] / "fundamental-analysis/claim.json"
    check(claim_path.resolve() == claim_path, "claim escaped its exact run")
    cutoff = dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    if claim_path.exists():
        claim = owned_json(claim_path)
        check(claim == make_claim(context["snapshot"], context["rows"], claim.get("analysisStartedAt")),
              "retained claim differs from the exact detection batch")
    elif research_claim is not None:
        claim = _research_claim(Path(research_claim), context)
    else:
        claim = make_claim(context["snapshot"], context["rows"], cutoff)
    if research_claim is not None:
        check(_research_claim(Path(research_claim), context) == claim,
              "research claim conflicts with retained cutoff")
    check(claim["claimedCount"] == context["run"]["selector_rows_latest"] > 0
          and instant(claim["analysisStartedAt"]) <= dt.datetime.now(dt.timezone.utc), "invalid recovery claim or cutoff")
    # The start lease closes the gap before the first immutable claim write. No daily lock is created.
    lock = runtime / "fundamental-recovery.lock"
    token = str(uuid4())
    lease = {"schema": SCHEMA, "source_commit": context["source_commit"], "day": day,
             "original_daily_started_at": context["daily"]["startedAt"],
             "append_completion_file": str(Path(completion_path)), "pins": context["pins"],
             "claim_sha256": None, "token": token}
    with lock.open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(lease, separators=(",", ":")) + "\n")
    start_sha = file_sha(lock)
    try:
        # Check all pinned inputs again under our lease, before any claim is written.
        validate_append(repo, runtime, day, Path(completion_path), expected_pins=context["pins"])
        _immutable(claim_path, claim)
        check(file_sha(lock) == start_sha, "recovery ownership changed during claim creation")
        lease["claim_sha256"] = file_sha(claim_path)
        atomic_write(lock, lease)
        evidence_paths = [Path(completion_path), *(Path(completion_path).parent / name for name in EVIDENCE),
                          *(Path(completion_path).parent / name for name in
                            ("stopped-owned-daily.lock.json", "stopped-owned-daily.lock", "append-native-owner.json"))]
        return {"schema": SCHEMA, "source_commit": context["source_commit"], "leaseSha256": file_sha(lock),
                "claimPath": str(claim_path), "claimedCount": claim["claimedCount"],
                "startedAt": context["daily"]["startedAt"], "pins": context["pins"],
                "evidencePins": {str(path): file_sha(path) for path in evidence_paths}}
    except BaseException:
        if lock.exists() and file_sha(lock) == start_sha:
            lock.unlink()
        raise


def verify_owner(repo, runtime, day, started_at, lease):
    check(lease.get("schema") == SCHEMA and lease.get("day") == day
          and lease.get("original_daily_started_at") == started_at, "append lease identity differs")
    context = validate_append(repo, runtime, day, Path(lease["append_completion_file"]), expected_pins=lease["pins"])
    check(context["source_commit"] == lease.get("source_commit"), "selected source changed")
    claim_path = context["target"] / "fundamental-analysis/claim.json"
    check(claim_path.resolve() == claim_path and file_sha(claim_path) == lease.get("claim_sha256"),
          "retained append claim changed")
    return lease


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--runtime", required=True)
    parser.add_argument("--date", required=True)
    parser.add_argument("--append-completion", required=True)
    parser.add_argument("--research-claim")
    args = parser.parse_args()
    repo = Path(__file__).resolve().parents[2]
    print(json.dumps(begin(repo, args.runtime, args.date, args.append_completion, research_claim=args.research_claim)))


if __name__ == "__main__":
    main()
