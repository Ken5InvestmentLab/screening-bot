"""Recover retained research claims without replaying their historical daily runs.

Coverage is derived evidence, never permission. A write requires the current
accepted activation, unchanged current primary generation and a real analysis
lease. The only publication write here is an immutable, validated day receipt.
"""
from contextlib import closing
import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
from uuid import uuid4

from .files import atomic_write, digest, encode, file_sha, private_root, read
from .fundamentals import _manifest, _rows, _receipt, _history, make_claim, approved_recovery_source
from .publication import validate_for_owner_read

SCHEMA = "NEW_A_RETAINED_FUNDAMENTAL_RECOVERY_V1"
COVERAGE = "NEW_A_FUNDAMENTAL_COVERAGE_V1"
MANUAL = "CLOUD_OWNER_MANUAL_DAY_COMPLETION_V1"
MANUAL_FINAL = {"CLOUD_20261201_MANUAL_DAILY_INDEPENDENT_READBACK_V1",
                "CLOUD_OWNER_MANUAL_DAY_INDEPENDENT_READBACK_V1"}
ACTIONS = ("detect", "fundamental", "owner", "member", "preview", "send", "reconcile")
LOCKS = ("daily.lock", "task-entry.lock", "fundamental-recovery.lock", "fundamental-correction.lock")
HEX = re.compile(r"[a-f0-9]{64}")


def check(ok, message):
    if not ok:
        raise ValueError("Retained fundamental recovery: " + message)


def owned(path, limit=8 * 1024 * 1024):
    path = Path(path)
    check(path.is_absolute() and path.resolve() == path and path.is_file()
          and not path.is_symlink() and 0 < path.stat().st_size <= limit,
          "expected a bounded exact regular file")
    return read(path)


def instant(value):
    parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    check(parsed.tzinfo is not None, "timestamp requires timezone")
    return parsed


def archive_path(runtime, started):
    instant(started)
    return Path(runtime) / ("daily-" + started.replace(":", "-").replace(".", "-")) / "result.json"


def retained_claim_profile(snapshot, presentation, claim):
    """Regenerate one of the two exact recorded claim formats, without editing it.

    Before 65ec8d382cc2b200a18a81d2f70130fa277f4b18, make_claim included
    capital/long-material version1 at both levels and no workflow rule. Those
    alert fields also participate in the original claimId. Compare canonical
    JSON hashes, not Python numeric equality (True/1.0 are not version1).
    """
    check(isinstance(claim, dict), "retained claim must be an object")
    current = make_claim(snapshot, presentation, claim.get("analysisStartedAt"))
    if digest(claim) == digest(current):
        return "premium-legacy-1fa6d89"
    alerts = [{**alert, "capitalRiskReviewVersion": 1, "longTermMaterialReviewVersion": 1}
              for alert in current["alerts"]]
    legacy = {**current, "alerts": alerts, "capitalRiskReviewVersion": 1,
              "longTermMaterialReviewVersion": 1,
              "rules": {"destination": "html", "model": "gpt-6.1-sol", "reasoningEffort": "xhigh"},
              "claimId": digest([snapshot["payload_sha256"], current["analysisStartedAt"], alerts])}
    check(digest(claim) == digest(legacy), "retained claim differs from both exact recorded profiles")
    return "capital-long-material-v1"


def context(repo, claim_path):
    """Bind an existing claim to its actual immutable original snapshot/bundle."""
    repo = Path(repo).resolve()
    root = private_root(repo)
    claim_path = Path(claim_path)
    claim = owned(claim_path)
    target = claim_path.parent.parent
    relative = target.relative_to(root / "runs")
    check(len(relative.parts) == 3 and relative.parts[2] == "live"
          and dt.date.fromisoformat(relative.parts[0]).isoformat() == relative.parts[0]
          and HEX.fullmatch(relative.parts[1])
          and claim_path == target / "fundamental-analysis/claim.json", "claim escaped a retained live episode")
    day, source = relative.parts[:2]
    snapshot_file = target / "snapshot.json"
    snapshot = validate_for_owner_read(owned(snapshot_file),
                                      {"owner": True, "role_authorized": True, "current": True})
    check(snapshot["as_of"] == day and snapshot["source_sha256"] == source
          and snapshot["observation_kind"] == "LIVE_OBSERVATION", "retained snapshot identity differs")
    base = target / "bundle"
    manifest, _ = _manifest(base)
    check(manifest["as_of"] == day and manifest["daily_snapshot_sha256"] == snapshot["payload_sha256"],
          "retained base bundle differs")
    rows = _rows(base, manifest)
    retained_claim_profile(snapshot, rows, claim)
    check(type(claim.get("claimedCount")) is int and claim["claimedCount"] > 0
          and instant(claim["analysisStartedAt"]) <= dt.datetime.now(dt.timezone.utc),
          "retained claim, count or original cutoff differs")
    evidence_files = {str(file): file_sha(file) for file in
                      [claim_path, snapshot_file, base / "manifest.json", base / "receipt.json",
                       *(base / part["name"] for part in manifest["collections"]["presentation"]),
                       *(file for file in claim_path.parent.iterdir() if file.is_file() and file.suffix == ".json")]}
    return {"root": root, "target": target, "claim_path": claim_path, "claim": claim,
            "evidence_files": evidence_files,
            "day": day, "snapshot": snapshot, "snapshot_file": snapshot_file, "rows": rows}


def _pin(path, pins):
    owned(path)
    pins[str(path)] = file_sha(path)
    return read(path)


def validate_origin(repo, runtime, ctx, origin_path, origin_sha256):
    """Explicit origin adapters; no fabricated daily success or arbitrary receipts."""
    path = Path(origin_path)
    check(HEX.fullmatch(origin_sha256 or "") and file_sha(path) == origin_sha256, "origin bytes changed")
    pins = dict(ctx["evidence_files"])
    value = _pin(path, pins)
    day, claim, snapshot = ctx["day"], ctx["claim"], ctx["snapshot"]
    from .fundamental_publication_origin import SCHEMA as DATA_HELD_ORIGIN, validate_failed_publication
    if value.get("schema") == DATA_HELD_ORIGIN:
        return validate_failed_publication(repo, runtime, ctx, path, value, pins)
    from .fundamental_unpublished_origin import validate_unpublished
    if (value.get("identity") == "WEAK_EARLY_CLOUD_DAILY_V1"
            and value.get("status") == "WAITING_FOR_FUNDAMENTALS"
            and value.get("dataPublicationComplete") is False):
        return validate_unpublished(repo, runtime, ctx, path, value, pins)
    from .fundamental_mixed_origin import MIXED, WAITING, validate_mixed, validate_waiting
    if value.get("schema") == MIXED:
        return validate_mixed(repo, runtime, ctx, path, value, pins)
    if value.get("identity") == "WEAK_EARLY_CLOUD_DAILY_V1" and value.get("status") == WAITING:
        return validate_waiting(repo, runtime, ctx, path, value, pins)
    if value.get("identity") == "WEAK_EARLY_CLOUD_DAILY_V1":
        check(path == archive_path(runtime, value.get("startedAt")), "standard result is not its actual archive")
        check(value.get("ok") is True and value.get("date") == day and value.get("completedAt")
              and value.get("selectorRows") == claim["claimedCount"]
              and value.get("fundamental", {}).get("status") == "HELD"
              and value["fundamental"].get("imported") == value["fundamental"].get("posted") == 0,
              "standard archive does not retain the held research outcome")
        check(value.get("new_a", {}).get("strategy") == "A_BASE"
              and value["new_a"].get("owner_publication_verified") is True
              and value["new_a"].get("snapshot_sha256") == snapshot["payload_sha256"],
              "standard published detection differs from retained claim")
        for key in ("notifications", "notificationReconciliation"):
            notice = value.get(key, {})
            check(notice.get("date") == day and notice.get("snapshot_sha256") == snapshot["payload_sha256"]
                  and notice.get("pending_discord_messages") == 0, "standard delivery is unresolved")
        check(instant(value["completedAt"]) <= dt.datetime.now(dt.timezone.utc), "archive completion is in the future")
        return {"kind": "ARCHIVED_COMPLETED_DAILY", "started_at": value["startedAt"], "files": pins}
    check(value.get("schema") == MANUAL, "unsupported origin schema")
    check(value.get("date") == day and value.get("publication_and_notification_complete") is True
          and value.get("scope") == "DAILY_PUBLICATION_AND_NOTIFICATION_COMPLETE_ANALYSIS_HELD"
          and value.get("analysis_complete") is False and value.get("analysis_status") == "HELD"
          and value.get("original_scheduled_run_unchanged") is True
          and value.get("new_run_or_retry_authorization") is False
          and set(value.get("actual_stages", {})) == set(ACTIONS), "manual completion contract differs")
    stages = {}
    for action in ACTIONS:
        reference = value["actual_stages"][action]
        stage_path = path.parent / ("owner-stage-" + action + ".json")
        check(set(reference) == {"path", "sha256"} and Path(reference["path"]) == stage_path
              and file_sha(stage_path) == reference["sha256"], "manual stage inventory changed")
        stage = _pin(stage_path, pins)
        check(stage.get("schema") == "CLOUD_OWNER_APPEND_STAGE_V1" and stage.get("action") == action
              and stage.get("date") == day and stage.get("ok") is True and stage.get("completedAt")
              and stage.get("original_runner_rewritten") is False
              and stage.get("automatic_retry_counter_reset") is False
              and stage.get("source_commit") == value.get("source_commit")
              and stage.get("original_stopped_daily_sha256") == value.get("original_stopped_daily_sha256"),
              "manual stage provenance differs")
        native_path = Path(stage["nativeOwnerReadbackFile"])
        check(native_path.is_relative_to(Path(runtime)) and file_sha(native_path) == stage["nativeOwnerReadbackSha256"],
              "retained native observation changed")
        _pin(native_path, pins)  # Historical evidence only; it does not authorize this new recovery.
        stages[action] = stage
    original_run = stages["detect"]["originalRunId"]
    check(all(stage["originalRunId"] == original_run for stage in stages.values()), "manual stages mix original runs")
    stopped_file = archive_path(runtime, original_run)
    stopped = _pin(stopped_file, pins)
    check(file_sha(stopped_file) == value["original_stopped_daily_sha256"] and stopped.get("ok") is False
          and stopped.get("date") == day and stopped.get("startedAt") == original_run,
          "the original stopped scheduled result changed or was made successful")
    detect = stages["detect"]["result"]
    check(detect.get("identity") == "NEW_A_CLOUD_DAILY_V1" and detect.get("strategy") == "A_BASE"
          and detect.get("latest_session") == day and detect.get("detection_executed") is True
          and detect.get("dry_run") is False and detect.get("snapshot_sha256") == snapshot["payload_sha256"]
          and detect.get("source_sha256") == snapshot["source_sha256"]
          and detect.get("selector_rows_latest") == claim["claimedCount"], "manual detection differs")
    held = stages["fundamental"]["result"]
    check(held.get("status") == "HELD" and held.get("imported") == held.get("posted") == 0,
          "manual research outcome was not held")
    owner, member = stages["owner"]["result"], stages["member"]["result"]
    check(owner.get("published") is owner.get("active_readback_verified") is True
          and owner.get("snapshot_sha256") == snapshot["payload_sha256"]
          and member.get("published") is member.get("active_readback_verified") is True
          and member.get("source") == value.get("source"), "manual publication differs")
    audit_ref = value["independent_final"]
    audit_path = Path(audit_ref["path"])
    check(set(audit_ref) == {"path", "sha256"} and audit_path.parent == path.parent
          and file_sha(audit_path) == audit_ref["sha256"], "manual independent audit changed")
    audit = _pin(audit_path, pins)
    check(audit.get("schema") in MANUAL_FINAL and audit.get("ok") is True
          and audit.get("original_scheduled_run_unchanged") is True
          and audit.get("original_stopped_daily_sha256") == value["original_stopped_daily_sha256"]
          and audit.get("source") == value["source"] and audit.get("source", {}).get("as_of") == day
          and audit.get("actual_manual_actions") == list(ACTIONS)
          and audit.get("new_live_signals") == claim["claimedCount"], "manual independent final differs")
    notices = audit.get("notifications", {})
    check(notices.get("past_resends") == 0 and notices.get("physical_sent", 0) > 0
          and notices.get("messages") and all(x.get("exact_message_readback") is True for x in notices["messages"]),
          "manual original delivery was not independently confirmed")
    check(instant(value["recorded_at"]) <= dt.datetime.now(dt.timezone.utc), "manual completion is in the future")
    return {"kind": "INDEPENDENT_MANUAL_APPEND", "started_at": original_run, "files": pins}


def _ledger(path):
    path = Path(path)
    check(path.resolve() == path and path.is_file() and not path.is_symlink(), "ledger is not its exact private file")
    result = {}
    with closing(sqlite3.connect(Path(path).as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        for (table,) in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"):
            q = lambda name: '"' + name.replace('"', '""') + '"'
            columns = [r[1] for r in db.execute("PRAGMA table_info(" + q(table) + ")")]
            rows = db.execute("SELECT * FROM " + q(table) + " ORDER BY " + ",".join(map(q, columns))).fetchall()
            result[table] = {"columns": columns, "rows": len(rows), "sha256": digest(rows)}
    return result


def _sent_rows(path):
    """Actual original SENT values, kept separately from the bounded lease body."""
    path = Path(path)
    check(path.resolve() == path and path.is_file() and not path.is_symlink(), "SENT ledger path differs")
    result = {}
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for name, identity in (("new_a_delivery", "event_id"), ("new_a_discord_batch", "batch_id")):
            if name not in tables:
                continue  # Before the first standard Outbox() there can be no such SENT rows.
            columns = [row[1] for row in db.execute("PRAGMA table_info(" + name + ")")]
            expected_columns = (["event_id", "payload_json", "status", "receipt_json"] if name == "new_a_delivery" else
                                ["batch_id", "signal_date", "payload_json", "status", "receipt_json"])
            check(columns == expected_columns,
                  "original standard SENT columns differ")
            rows = db.execute("SELECT * FROM " + name + " WHERE status='SENT' ORDER BY " + identity).fetchall()
            result[name] = {"columns": columns, "rows": [list(row) for row in rows]}
    check(len(encode(result).encode("utf-8")) <= 8 * 1024 * 1024, "original SENT evidence is too large")
    return result


def coverage(repo, *, persist=False):
    root = private_root(Path(repo).resolve())
    producer_sha = file_sha(root / "latest-run.json")
    run = owned(root / "latest-run.json")
    base = Path(run["bundle_directory"])
    target = root / "runs" / run["latest_session"] / run["source_sha256"] / "live"
    check(run.get("identity") == "NEW_A_CLOUD_DAILY_V1" and run.get("strategy") == "A_BASE"
          and run.get("detection_executed") is True and run.get("dry_run") is False
          and HEX.fullmatch(run.get("source_sha256", "")) and base.resolve() == base
          and base.parent == target and (base.name == "bundle" or re.fullmatch(r"bundle-fundamental-[a-f0-9]{64}", base.name))
          and Path(run["snapshot_file"]) == target / "snapshot.json", "coverage input escaped its current live run")
    current_snapshot = validate_for_owner_read(owned(Path(run["snapshot_file"])),
                                               {"owner": True, "role_authorized": True, "current": True})
    check(current_snapshot["as_of"] == run["latest_session"]
          and current_snapshot["source_sha256"] == run["source_sha256"]
          and current_snapshot["payload_sha256"] == run["snapshot_sha256"],
          "current coverage snapshot differs from its producer")
    manifest, _ = _manifest(base)
    check(manifest["as_of"] == run["latest_session"] and manifest["source_version"] == run["source_version"]
          and manifest["daily_snapshot_sha256"] == current_snapshot["payload_sha256"], "current coverage generation differs")
    visible = {row["identity"]: row for row in _rows(base, manifest)}
    verified = _history(root, run["latest_session"])
    items, zero_claims = [], []
    for snapshot_file in sorted((root / "runs").glob("*/*/live/snapshot.json")):
        snapshot = validate_for_owner_read(owned(snapshot_file), {"owner": True, "role_authorized": True, "current": True})
        check(snapshot["as_of"] <= run["latest_session"], "a retained snapshot is after the current generation")
        claim_file = snapshot_file.parent / "fundamental-analysis/claim.json"
        claim = owned(claim_file) if claim_file.exists() else None
        if claim is not None:
            original_manifest, _ = _manifest(snapshot_file.parent / "bundle")
            retained_claim_profile(snapshot, _rows(snapshot_file.parent / "bundle", original_manifest), claim)
        if not snapshot["new_live_signals"]:
            if claim is not None:
                check(claim["claimedCount"] == 0, "zero snapshot conflicts with a nonzero claim")
                zero_claims.append({"day": snapshot["as_of"], "status": "NO_NEW_SIGNALS",
                                    "claim_path": str(claim_file), "claim_sha256": file_sha(claim_file)})
            continue
        for event in snapshot["events"]:
            if event.get("is_new_live_signal") is not True:
                continue
            identity = f'{event["symbol"]}|{snapshot["as_of"]}|{event["episode_id"]}'
            row = visible.get(identity, {})
            report = row.get("fundamental")
            status = ("PUBLISHED" if isinstance(report, dict) and report.get("auditStatus") == "pass"
                      else "VERIFIED_NOT_PUBLISHED" if identity in verified
                      else "RESEARCH_HELD" if claim is not None else "UNCLAIMED")
            check(status != "PUBLISHED" or identity in verified, "visible live research has no verified receipt")
            if status == "PUBLISHED":
                check(report.get("analysisCutoff") == verified[identity]["analysisCutoff"]
                      and report.get("symbol") == event["symbol"] and report.get("signalDate") == snapshot["as_of"],
                      "published live research identity or original cutoff differs")
            items.append({"day": snapshot["as_of"], "symbol": event["symbol"], "episode_identity": identity,
                          "event_id": event["event_id"], "status": status,
                          "claim_path": str(claim_file) if claim is not None else None,
                          "claim_sha256": file_sha(claim_file) if claim is not None else None,
                          "analysis_cutoff": claim["analysisStartedAt"] if claim is not None else None})
    check(len({item["event_id"] for item in items}) == len(items), "duplicate live coverage event")
    with closing(sqlite3.connect((root / "daily-live.sqlite").as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("PRAGMA query_only=ON")
        live_events = [json.loads(row[0]) for row in db.execute("SELECT event_json FROM events")]
    expected_events = {event["event_id"] for event in live_events if event.get("is_new_live_signal") is True}
    check(expected_events == {item["event_id"] for item in items},
          "live detection events have missing or conflicting immutable snapshots; coverage is unknown")
    check(file_sha(root / "latest-run.json") == producer_sha, "coverage generation changed while reading")
    result = {"schema": COVERAGE, "as_of": run["latest_session"], "source_version": run["source_version"],
              "producer_sha256": producer_sha, "items": items, "zero_claims": zero_claims,
              "pending_research": sum(x["status"] in {"UNCLAIMED", "RESEARCH_HELD"} for x in items),
              "pending_publication": sum(x["status"] == "VERIFIED_NOT_PUBLISHED" for x in items),
              "published": sum(x["status"] == "PUBLISHED" for x in items)}
    result["analysis_complete"] = result["pending_research"] == 0
    result["publication_complete"] = result["analysis_complete"] and result["pending_publication"] == 0
    if persist:
        _authority(Path(repo).resolve())
        _record_coverage(root, result)
    return result


def _record_coverage(root, result):
    _immutable(root / "fundamentals/backlog/coverage" / (digest(result) + ".json"), result)
    atomic_write(root / "fundamentals/backlog/latest.json", {"sha256": digest(result)})


def _immutable(path, value):
    path = Path(path)
    if path.exists():
        check(read(path) == value, "immutable recovery evidence conflict")
    else:
        atomic_write(path, value)


def _authority(repo):
    # The ordinary recovery reader already validates the entire activation,
    # binds the completed application and rechecks the activation bytes.
    source = approved_recovery_source(repo)
    _clean_head(repo, source)
    return source


def _clean_head(repo, source):
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip()
    dirty = subprocess.check_output(["git", "status", "--porcelain", "--untracked-files=all"], cwd=repo)
    check(head == source and not dirty, "the selected source or clean checkout changed")


def _source_guard(repo, lease):
    # The lease was admitted through the full activation validator. Reusing that
    # result requires the exact same raw activation and current clean source.
    check(file_sha(private_root(repo) / "activation.json") == lease["activation_sha256"],
          "the actual accepted activation changed")
    _clean_head(repo, lease["source_commit"])


def _unpublished_primary(repo, root, run, config):
    """Verify the genuine prior owner/member, without relabelling it as today."""
    from .member_publication import ready_identity
    from .member_publisher import read_member_marker
    from .operational_admission import read_active_metadata
    from .publisher import WranglerD1, validate_manifest
    from . import member_rollout
    owner = WranglerD1(repo, root / "sql", execute=True, node=config["nodePath"], require_primary=True)
    member = WranglerD1(repo, root / "sql", execute=True, node=config["nodePath"],
                        binding="CLOUD_MEMBER_DB", require_primary=True)
    try:
        publication = owned(root / "latest-publication.json")
        local = owned(root / "latest-member-publication.json")
        row, manifest, active = read_active_metadata(owner)
        validate_manifest(manifest)
        ready = ready_identity(row, manifest)
        check(publication.get("schema") == "NEW_A_PRIVATE_PUBLICATION_RECEIPT_V1"
              and all(publication.get(key) is True for key in (
                  "published", "active_readback_verified", "existing_owner_gate_verified"))
              and not any(key in publication for key in ("delayed_recovery", "operational_admission"))
              and all(publication.get(key) == row[key] for key in (
                  "dataset_id", "revision", "source_version", "manifest_sha256"))
              and publication.get("as_of") == manifest["as_of"] < run["latest_session"]
              and publication.get("snapshot_sha256") == manifest["daily_snapshot_sha256"],
              "unpublished research predecessor owner primary differs")
        marker = read_member_marker(member)
        check(marker is not None and json.loads(marker["identity"]) == ready
              and local.get("schema") == "NEW_A_MEMBER_PUBLICATION_V1"
              and local.get("source") == ready and marker["digest"] == local.get("projection_sha256")
              and local.get("published") is local.get("active_readback_verified") is True,
              "unpublished research predecessor member primary differs")
        stored = member.query("SELECT digest,json FROM private_projection_manifest WHERE identity=?", (marker["identity"],))
        check(len(stored) == 1 and stored[0]["digest"] == marker["digest"]
              and hashlib.sha256(stored[0]["json"].encode()).hexdigest() == marker["digest"]
              and json.loads(stored[0]["json"]).get("source") == ready,
              "unpublished research predecessor member manifest differs")
        return {"ready": ready, "owner_active_sha256": active, "member": marker,
                "member_policy": member_rollout._policy(member)}
    finally:
        member.close()
        owner.close()


def _primary(repo, root, run, config, *, unpublished=False):
    if unpublished:
        return _unpublished_primary(repo, root, run, config)
    from .member_publication import current_owner_input, ready_identity
    from .member_publisher import read_member_marker
    from .publisher import WranglerD1
    from . import member_rollout
    owner = WranglerD1(repo, root / "sql", execute=True, node=config["nodePath"], require_primary=True)
    member = WranglerD1(repo, root / "sql", execute=True, node=config["nodePath"],
                        binding="CLOUD_MEMBER_DB", require_primary=True)
    try:
        row, manifest, active, bundle = current_owner_input(root, owner)
        ready = ready_identity(row, manifest)
        local = owned(root / "latest-member-publication.json")
        marker = read_member_marker(member)
        check(marker is not None and json.loads(marker["identity"]) == ready
              and marker["digest"] == local.get("projection_sha256") and local.get("source") == ready
              and local.get("published") is local.get("active_readback_verified") is True,
              "current member primary differs")
        stored = member.query("SELECT digest,json FROM private_projection_manifest WHERE identity=?", (marker["identity"],))
        check(len(stored) == 1 and stored[0]["digest"] == marker["digest"]
              and hashlib.sha256(stored[0]["json"].encode()).hexdigest() == marker["digest"]
              and json.loads(stored[0]["json"]).get("source") == ready, "member primary manifest differs")
        return {"ready": ready, "owner_active_sha256": active, "member": marker,
                "member_policy": member_rollout._policy(member)}
    finally:
        member.close()
        owner.close()


def _preserved(repo, root, origin):
    run = owned(root / "latest-run.json")
    files = {str(path): file_sha(path) for path in (root / "latest-run.json", Path(run["snapshot_file"]),
             root / "latest-publication.json", root / "latest-member-publication.json")}
    files.update(origin["files"])
    cache = repo / ".cache/weak_early_beta"
    for path in (cache / "tse_daily.csv", cache / "tse_daily.source-quality.json",
                 cache / "daily-runner.config.json", cache / "fundamental-runner.config.json"):
        check(path.is_file() and path.resolve() == path and not path.is_symlink(), "required exact current price/config input missing")
        files[str(path)] = file_sha(path)
    runtime = Path(read(cache / "daily-runner.config.json")["runtimeDir"])
    if (runtime / "daily-latest.json").exists():
        files[str(runtime / "daily-latest.json")] = file_sha(runtime / "daily-latest.json")
    bundle = Path(run["bundle_directory"])
    manifest, _ = _manifest(bundle)
    for path in (bundle / "manifest.json", bundle / "receipt.json"):
        files[str(path)] = file_sha(path)
    for part in [*manifest["quotes"], *(part for group in manifest["collections"].values() for part in group)]:
        path = bundle / part["name"]
        check(path.resolve().parent == bundle, "current input part escaped its bundle")
        files[str(path)] = file_sha(path)
    for file in (root / "fundamentals/verified").glob("*.json"):
        files[str(file)] = file_sha(file)
    return {"files": files, "pipeline": _ledger(root / "daily-live.sqlite"),
            "outbox": _ledger(root / "notification-outbox.sqlite")}


def _resolve_origin(repo, runtime, ctx, origin_path, origin_sha256):
    if origin_path is not None:
        return Path(origin_path), origin_sha256
    registered = ctx["root"] / "fundamentals/backlog/origins" / (file_sha(ctx["claim_path"]) + ".json")
    if registered.exists():
        value = owned(registered)
        check(value.get("schema") == "NEW_A_RETAINED_FUNDAMENTAL_ORIGIN_V1"
              and value.get("claim_sha256") == file_sha(ctx["claim_path"]), "registered origin differs")
        return Path(value["origin_file"]), value["origin_sha256"]
    matches = []
    for file in Path(runtime).glob("daily-*/result.json"):
        value = owned(file)
        unpublished = (value.get("status") == "WAITING_FOR_FUNDAMENTALS"
                       and value.get("dataPublicationComplete") is False and value.get("publicationBlocked") is True)
        if value.get("date") == ctx["day"] and (value.get("ok") is True or unpublished):
            if value.get("new_a", {}).get("snapshot_sha256") == ctx["snapshot"]["payload_sha256"]:
                matches.append(file)
    check(len(matches) == 1, "the exact origin is missing or ambiguous; supply its supported original and fixed SHA")
    return matches[0], file_sha(matches[0])


def begin(repo, runtime, claim_path, *, origin_path=None, origin_sha256=None, arbitration_sha256=None,
          research_input_sha256=None):
    repo, runtime = Path(repo).resolve(), Path(runtime).resolve()
    config = owned(repo / ".cache/weak_early_beta/daily-runner.config.json")
    check(Path(config["repoPath"]).resolve() == repo and Path(config["runtimeDir"]).resolve() == runtime
          and runtime.is_relative_to(repo), "runtime checkout differs")
    arbitration = runtime / "task-entry.lock"
    check(HEX.fullmatch(arbitration_sha256 or "") and file_sha(arbitration) == arbitration_sha256,
          "the real task-entry arbitration is required")
    arbitrator = owned(arbitration, limit=4096)
    check(arbitrator.get("schema") == "CLOUD_TASK_ENTRY_ARBITRATION_V1"
          and arbitrator.get("owner_kind") == "RETAINED_FUNDAMENTAL_RECOVERY"
          and type(arbitrator.get("pid")) is int and arbitrator["pid"] > 0
          and re.fullmatch(r"[a-f0-9-]{36}", arbitrator.get("nonce", "")), "different arbitration owner")
    check(not any((runtime / name).exists() for name in LOCKS if name != arbitration.name), "another daily/research owner exists")
    source = _authority(repo)
    check(research_input_sha256 is None or HEX.fullmatch(research_input_sha256), "invalid fixed research seed hash")
    ctx = context(repo, claim_path)
    origin_path, origin_sha256 = _resolve_origin(repo, runtime, ctx, origin_path, origin_sha256)
    origin = validate_origin(repo, runtime, ctx, origin_path, origin_sha256)
    unpublished = origin.get("unpublished") is True
    root = ctx["root"]
    run = owned(root / "latest-run.json")
    check(run["latest_session"] >= ctx["day"], "retained day is after the current generation")
    if unpublished:
        check(run["latest_session"] == ctx["day"] and run["snapshot_sha256"] == ctx["snapshot"]["payload_sha256"]
              and run["source_sha256"] == ctx["snapshot"]["source_sha256"],
              "unpublished analysis requires the exact original current producer")
    manifest, _ = _manifest(Path(run["bundle_directory"]))
    current_rows = {row["identity"]: row for row in _rows(Path(run["bundle_directory"]), manifest)}
    check(all(alert["episodeIdentity"] in current_rows for alert in ctx["claim"]["alerts"]),
          "the current published input does not contain every retained episode")
    positive = root / "fundamentals/verified" / (ctx["day"] + ".json")
    check(not positive.exists(), "this day already has a verified receipt; publish or reconcile it without reanalysis")
    primary = _primary(repo, root, run, config, unpublished=True) if unpublished else _primary(repo, root, run, config)
    preserved = _preserved(repo, root, origin)
    work = runtime / "fundamental-backlog" / uuid4().hex
    lease = {"schema": SCHEMA, "source_commit": source, "day": ctx["day"],
             "activation_sha256": file_sha(root / "activation.json"),
             "origin_file": str(origin_path), "origin_sha256": origin_sha256,
             "claim_path": str(ctx["claim_path"]), "claim_sha256": file_sha(ctx["claim_path"]),
             "snapshot_sha256": file_sha(ctx["snapshot_file"]), "primary": primary,
             "preserved": preserved, "work": str(work), "token": uuid4().hex,
             "arbitration_sha256": arbitration_sha256, "host_pid": arbitrator["pid"], "host_nonce": arbitrator["nonce"],
             "research_input_sha256": research_input_sha256}
    if unpublished:
        sent = _sent_rows(root / "notification-outbox.sqlite")
        sent_file = work / "predecessor-sent-rows.json"
        sent_file.parent.mkdir(parents=True)
        _immutable(sent_file, sent)
        sent_sha = file_sha(sent_file)
        lease.update(unpublished=True, origin_kind=origin["kind"],
                     predecessor_sent_rows={"path": str(sent_file), "sha256": sent_sha})
    lock = runtime / "fundamental-recovery.lock"
    with lock.open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(lease, separators=(",", ":")) + "\n")
    lease_sha = file_sha(lock)
    try:
        _verify(repo, runtime, lease_sha, full=False)
        claim_copy = work / "fundamental-analysis/claim.json"
        claim_copy.parent.mkdir(parents=True)
        extra = {}
        if unpublished:
            check(file_sha(sent_file) == sent_sha, "saved original SENT evidence differs")
            admitted = work / "admitted-unpublished-lease.json"
            with admitted.open("xb") as stream:
                stream.write(lock.read_bytes())
                stream.flush()
                os.fsync(stream.fileno())
            check(file_sha(admitted) == lease_sha and owned(admitted, limit=256 * 1024) == lease,
                  "saved actual unpublished admission differs from the original lease bytes")
            extra = {"unpublished": True, "predecessor": primary,
                     "admittedLeaseFile": str(admitted), "admittedLeaseSha256": lease_sha,
                     "predecessorPublicationSha256": file_sha(root / "latest-publication.json"),
                     "predecessorMemberPublicationSha256": file_sha(root / "latest-member-publication.json")}
        claim_copy.write_bytes(ctx["claim_path"].read_bytes())
        pending = ctx["claim_path"].parent / "pending-reports.json"
        if pending.exists() and research_input_sha256 is None:
            (claim_copy.parent / "pending-reports.json").write_bytes(pending.read_bytes())
        _immutable(root / "fundamentals/backlog/origins" / (lease["claim_sha256"] + ".json"),
                   {"schema": "NEW_A_RETAINED_FUNDAMENTAL_ORIGIN_V1", "claim_sha256": lease["claim_sha256"],
                    "origin_file": str(origin_path), "origin_sha256": origin_sha256})
        _record_coverage(root, coverage(repo))
        return {"schema": SCHEMA, "source_commit": source, "leaseSha256": lease_sha,
                "claimPath": str(claim_copy), "reportPath": str(claim_copy.parent / "reports.json"),
                "claimedCount": ctx["claim"]["claimedCount"], "date": ctx["day"], "work": str(work), **extra}
    except BaseException:
        if lock.exists() and file_sha(lock) == lease_sha:
            lock.unlink()
        raise


def _verify(repo, runtime, lease_sha256, *, full=True, expected_receipt=None):
    repo, runtime = Path(repo).resolve(), Path(runtime).resolve()
    lock = runtime / "fundamental-recovery.lock"
    check(HEX.fullmatch(lease_sha256 or "") and file_sha(lock) == lease_sha256, "recovery ownership changed")
    lease = owned(lock, limit=256 * 1024)
    arbitration = runtime / "task-entry.lock"
    check(lease.get("schema") == SCHEMA
          and file_sha(arbitration) == lease.get("arbitration_sha256")
          and not any((runtime / name).exists() for name in LOCKS if name not in (lock.name, arbitration.name)),
          "selected source or recovery exclusivity changed")
    _source_guard(repo, lease)
    ctx = context(repo, lease["claim_path"])
    check(ctx["day"] == lease["day"] and file_sha(ctx["claim_path"]) == lease["claim_sha256"]
          and file_sha(ctx["snapshot_file"]) == lease["snapshot_sha256"], "original claim or snapshot changed")
    origin = validate_origin(repo, runtime, ctx, lease["origin_file"], lease["origin_sha256"])
    check((origin.get("unpublished") is True) == (lease.get("unpublished") is True),
          "research publication boundary changed")
    check(all(file_sha(path) == pin for path, pin in origin["files"].items()), "original origin evidence changed")
    check(file_sha(ctx["root"] / "latest-run.json") == lease["preserved"]["files"][str(ctx["root"] / "latest-run.json")],
          "current producer changed")
    if full:
        current = _preserved(repo, ctx["root"], origin)
        destination = ctx["root"] / "fundamentals/verified" / (ctx["day"] + ".json")
        if expected_receipt is not None and destination.exists():
            check(str(destination) not in lease["preserved"]["files"] and owned(destination) == expected_receipt,
                  "a conflicting day receipt exists; replacement is forbidden")
            current["files"].pop(str(destination))
        check(current == lease["preserved"], "current data, prior verified reports or SENT changed")
        config = owned(repo / ".cache/weak_early_beta/daily-runner.config.json")
        current_primary = (_primary(repo, ctx["root"], read(ctx["root"] / "latest-run.json"), config, unpublished=True)
                           if lease.get("unpublished") is True else
                           _primary(repo, ctx["root"], read(ctx["root"] / "latest-run.json"), config))
        check(current_primary == lease["primary"],
              "current owner/member primary changed")
    work = Path(lease["work"])
    check(work.resolve() == work and work.parent == runtime / "fundamental-backlog", "recovery work escaped its owner")
    return lease, ctx


def finish(repo, runtime, lease_sha256, reports_sha256):
    """No arbitrary report path: register only this admitted owner's exact full-validated bytes."""
    lease, ctx = _verify(repo, runtime, lease_sha256, full=False)
    work = Path(lease["work"])
    claim_copy = work / "fundamental-analysis/claim.json"
    reports_file = claim_copy.parent / "reports.json"
    check(file_sha(claim_copy) == lease["claim_sha256"] and HEX.fullmatch(reports_sha256 or "")
          and file_sha(reports_file) == reports_sha256, "exact admitted reports changed")
    report_value = owned(reports_file)
    check(report_value.get("claimId") == ctx["claim"]["claimId"], "report claim identity differs")
    research = owned(work / "research-result.json")
    check(research.get("schema") == "NEW_A_BACKLOG_FULL_RESEARCH_RESULT_V1" and research.get("ok") is True
          and research.get("claim_sha256") == lease["claim_sha256"]
          and research.get("reports_sha256") == reports_sha256 and research.get("lease_sha256") == lease_sha256
          and research.get("posted") == 0, "normal full HTML validation evidence missing")
    check(research.get("stage_sha256") == file_sha(Path(repo) / "scripts/windows/new-a-fundamental-stage.mjs"),
          "the selected full research implementation changed")
    legacy_logs = list((work / "fundamental-validation").glob("legacy-*-full.stdout"))
    targets = owned(claim_copy.parent / "validation-targets.json")
    check(targets.get("claimId") == ctx["claim"]["claimId"] and targets.get("repairTargets") == []
          and type(targets.get("pass")) is int and targets["pass"] >= 0,
          "the final full batch still has repair targets")
    matching = []
    for file in legacy_logs:
        # Earlier unsuccessful passes may have only stderr. Never parse or reuse their stdout.
        if file.name != f'legacy-{targets["pass"]}-full.stdout':
            continue
        value = owned(file)
        if (value.get("ok") is True and value.get("posted") == 0
            and isinstance(value.get("results"), list)
            and len(value["results"]) == ctx["claim"]["claimedCount"]
            and {r.get("alertId") for r in value["results"]} == {a["alertId"] for a in ctx["claim"]["alerts"]}
            and all(r.get("dryRun") is True and not r.get("skipped") for r in value["results"])):
            matching.append(file)
    check(matching and research.get("full_validation_stdout_sha256") in {file_sha(f) for f in matching},
          "the full shared HTML-only dry-run did not cover this exact owned claim")
    review = report_value.get("issuerReview")
    if review is not None:
        checked = owned(matching[0]).get("issuerDateEvidence", {})
        records = [d for d in checked.get("documents", []) if d.get("verificationMethod") == "HOST_REVIEWED_ISSUER_DATA"
                   and d.get("publication", {}).get("verifiedVisibleBy", {}).get("format") == "issuer-reviewed-public-by-v2"]
        check(digest(review) == digest({"claimId": checked.get("claimId"), "proofSha256": checked.get("sha256"),
                                      "documents": records}), "public-by review differs from the full worker observation")
    saved = _receipt(ctx["day"], ctx["snapshot"], ctx["claim"], report_value["reports"], review)
    _verify(repo, runtime, lease_sha256, expected_receipt=saved)
    destination = ctx["root"] / "fundamentals/verified" / (ctx["day"] + ".json")
    _immutable(destination, saved)
    check(owned(destination) == saved, "new verified receipt readback differs")
    _source_guard(Path(repo).resolve(), lease)
    check(all(file_sha(path) == pin for path, pin in lease["preserved"]["files"].items()
              if Path(path).parent == ctx["root"] / "fundamentals/verified"), "an old verified report changed")
    actual_receipts = {str(path) for path in (ctx["root"] / "fundamentals/verified").glob("*.json")}
    expected_receipts = {path for path in lease["preserved"]["files"]
                         if Path(path).parent == ctx["root"] / "fundamentals/verified"} | {str(destination)}
    check(actual_receipts == expected_receipts
          and _ledger(ctx["root"] / "daily-live.sqlite") == lease["preserved"]["pipeline"]
          and _ledger(ctx["root"] / "notification-outbox.sqlite") == lease["preserved"]["outbox"],
          "post-registration pipeline, old receipts or SENT readback differs")
    # Finish never advances the current producer or publishes; the usual publication
    # boundary attaches _history() with retain_verified_for_publication afterwards.
    result = {"schema": SCHEMA, "ok": True, "status": "VERIFIED_NOT_PUBLISHED", "day": ctx["day"],
              "claimId": ctx["claim"]["claimId"], "imported": ctx["claim"]["claimedCount"], "posted": 0,
              "receiptSha256": saved["sha256"], "detectionExecuted": False, "productionPublished": False}
    _immutable(work / "verified-result.json", result)
    _record_coverage(ctx["root"], coverage(repo))
    return result


def close(repo, runtime, lease_sha256):
    lock = Path(runtime) / "fundamental-recovery.lock"
    check(HEX.fullmatch(lease_sha256 or "") and file_sha(lock) == lease_sha256, "recovery owner changed; preserve lock")
    check(owned(lock, limit=256 * 1024).get("schema") == SCHEMA, "different lease schema")
    lock.unlink()


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("action", choices=("coverage", "begin", "finish", "close"))
    parser.add_argument("--runtime"); parser.add_argument("--claim")
    parser.add_argument("--origin"); parser.add_argument("--origin-sha256")
    parser.add_argument("--lease-sha256"); parser.add_argument("--reports-sha256")
    parser.add_argument("--arbitration-sha256")
    parser.add_argument("--research-input-sha256")
    parser.add_argument("--persist", action="store_true")
    args = parser.parse_args()
    repo = Path(__file__).resolve().parents[2]
    if args.action == "coverage":
        result = coverage(repo, persist=args.persist)
    elif args.action == "begin":
        result = begin(repo, args.runtime, args.claim, origin_path=args.origin, origin_sha256=args.origin_sha256,
                       arbitration_sha256=args.arbitration_sha256, research_input_sha256=args.research_input_sha256)
    elif args.action == "finish":
        result = finish(repo, args.runtime, args.lease_sha256, args.reports_sha256)
    else:
        close(repo, args.runtime, args.lease_sha256); result = {"ok": True, "lease_released": True}
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
