"""Read-only provenance for late delivery of the still-current published day.

This is not late detection and grants no publication or source authority.
The caller still requires accepted activation and both primary readiness checks.
"""
import datetime as dt
from contextlib import closing
import json
from pathlib import Path
import re

from .files import digest, file_sha, private_root, read

JST = dt.timezone(dt.timedelta(hours=9))
HEX = re.compile(r"[a-f0-9]{64}")
ENTRY = "new-a-verified-daily-v1"


def _now():
    return dt.datetime.now(dt.timezone.utc)


def _check(ok):
    if not ok:
        raise ValueError("late notification requires the unchanged current published daily origin")


def _instant(value):
    _check(isinstance(value, str))
    try:
        result = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("late notification origin timestamp is invalid") from None
    _check(result.tzinfo is not None)
    return result


def _daily(runtime, path, value, date, snapshot, now, *, allow_running=False):
    started = value.get("startedAt")
    start = _instant(started)
    expected = runtime / ("daily-" + started.replace(":", "-").replace(".", "-")) / "result.json"
    _check(path == expected and path.resolve(strict=True) == path
           and value.get("identity") == "WEAK_EARLY_CLOUD_DAILY_V1"
           and value.get("date") == value.get("latestSession") == date
           and value.get("businessDay") is True
           and start <= _instant(snapshot["observed_at"]) <= now)
    observed = value.get("new_a", {})
    _check(observed.get("entry") == ENTRY and observed.get("strategy") == "A_BASE"
           and observed.get("snapshot_sha256") == snapshot["payload_sha256"])
    if value.get('completedAt'):
        completed = _instant(value['completedAt'])
        _check(_instant(snapshot['observed_at']) <= completed <= now)
    else:
        _check(allow_running and value.get('stage') == 'notification'
               and observed.get('owner_publication_verified') is True
               and (runtime/'daily.lock').read_text(encoding='utf8') == started)


def late_context(root, date, run, snapshot, publication):
    root = Path(root).resolve(strict=True)
    repo = root.parents[2]
    _check(root == private_root(repo))
    now = _now()
    _check(now.tzinfo is not None and isinstance(date, str))
    try:
        target = dt.date.fromisoformat(date)
    except ValueError:
        raise ValueError("late notification target date is invalid") from None
    _check(target.isoformat() == date and target < now.astimezone(JST).date())
    _check(run == read(root / "latest-run.json") and publication == read(root / "latest-publication.json"))
    _check(run.get("identity") == "NEW_A_CLOUD_DAILY_V1" and run.get("strategy") == "A_BASE"
           and run.get("latest_session") == date and run.get("detection_executed") is True
           and run.get("dry_run") is False and run.get("same_run_replay") is False
           and "delayed_recovery" not in run)
    _check(snapshot.get("strategy") == "A_BASE" and snapshot.get("as_of") == date
           and snapshot.get("observation_kind") == "LIVE_OBSERVATION"
           and snapshot.get("data_status") in {"COMPLETED", "COMPLETED_WITH_HELD_SYMBOLS"}
           and HEX.fullmatch(snapshot.get("source_sha256", ""))
           and digest({k: v for k, v in snapshot.items() if k != "payload_sha256"}) == snapshot.get("payload_sha256")
           and run.get("snapshot_sha256") == snapshot["payload_sha256"]
           and run.get("source_sha256") == snapshot["source_sha256"])
    observed = _instant(snapshot.get("observed_at"))
    _check(observed <= now and observed.astimezone(JST).date() == target)
    declared = Path(run.get("snapshot_file", ""))
    expected = root / "runs" / date / snapshot["source_sha256"] / "live" / "snapshot.json"
    _check(declared.is_absolute() and declared == expected and declared.resolve(strict=True) == expected)
    snapshot_pin = file_sha(declared)
    _check(read(declared) == snapshot)
    _check(publication.get("schema") == "NEW_A_PRIVATE_PUBLICATION_RECEIPT_V1"
           and publication.get("as_of") == date
           and publication.get("snapshot_sha256") == snapshot["payload_sha256"]
           and publication.get("source_version") == run.get("source_version")
           and HEX.fullmatch(run.get("source_version", ""))
           and all(publication.get(k) is True for k in
                   ("published", "active_readback_verified", "existing_owner_gate_verified"))
           and publication.get("local_d1_emulation") is False
           and "delayed_recovery" not in publication and "operational_admission" not in publication)
    config = read(repo / ".cache/weak_early_beta/daily-runner.config.json")
    runtime = Path(config.get("runtimeDir", ""))
    _check(Path(config.get("repoPath", "")).resolve() == repo and runtime.is_absolute()
           and runtime.resolve(strict=True) == runtime and runtime.is_relative_to(repo))
    latest_path = runtime / "daily-latest.json"
    terminal_pin = file_sha(latest_path)
    terminal = read(latest_path)
    _check(terminal.get("date") == date)
    if terminal.get("identity") == "WEAK_EARLY_CLOUD_DAILY_V1":
        started = terminal.get("startedAt")
        _instant(started)
        origin_path = runtime / ("daily-" + started.replace(":", "-").replace(".", "-")) / "result.json"
        origin = read(origin_path)
        _check(file_sha(origin_path) == terminal_pin and origin == terminal)
    else:
        _check(terminal.get("identity") in {"NEW_A_UNPUBLISHED_FUNDAMENTAL_DELIVERY_V1", "NEW_A_LATE_NOTIFICATION_DELIVERY_V1"}
               and terminal.get("detectionExecuted") is False and terminal.get("productionPublished") is True
               and ((terminal.get("status") == "PUBLICATION_COMPLETE_NOTIFICATION_DATE_HELD"
                     and terminal.get("ok") is False and terminal.get("analysisComplete") is True
                     and terminal.get("notificationDeferred") is True)
                    or (terminal.get("status") == "COMPLETE" and terminal.get("ok") is True)))
        if terminal['identity'] == 'NEW_A_LATE_NOTIFICATION_DELIVERY_V1':
            _check(terminal.get('status') == 'COMPLETE' and terminal.get('ok') is True
                   and terminal.get('analysisComplete') is True)
        selected = terminal.get("new_a", {})
        _check(selected.get("entry") == ENTRY and selected.get("strategy") == "A_BASE"
               and selected.get("owner_publication_verified") is True
               and selected.get("snapshot_sha256") == snapshot["payload_sha256"]
               and selected.get("source_version") == publication.get("source_version")
               and selected.get("dataset_id") == publication.get("dataset_id"))
        origin_path = Path(terminal.get("origin_file", ""))
        _check(origin_path.is_absolute() and origin_path.is_relative_to(runtime)
               and origin_path.resolve(strict=True) == origin_path
               and HEX.fullmatch(terminal.get("origin_sha256", ""))
               and file_sha(origin_path) == terminal["origin_sha256"])
        origin = read(origin_path)
        _check(terminal.get("originalDailyStartedAt") == origin.get("startedAt"))
    origin_pin = file_sha(origin_path)
    _daily(runtime, origin_path, origin, date, snapshot, now,
           allow_running=terminal.get('identity') == 'WEAK_EARLY_CLOUD_DAILY_V1')
    _check(file_sha(latest_path) == terminal_pin and file_sha(declared) == snapshot_pin
           and read(root / "latest-run.json") == run and read(root / "latest-publication.json") == publication)
    return {"mode": "LATE_PUBLISHED_DAY", "target_date": date,
            "delivery_started_at": now.isoformat(), "observed_at": snapshot["observed_at"],
            "snapshot_sha256": snapshot["payload_sha256"], "origin_sha256": origin_pin}


def verify_late_release(root):
    """Re-read accepted source, actual 100% Worker and enabled member policy.

    No cached approval or synthetic response can substitute for these readers.
    Fundamental attachment/readiness remains the ordinary sender's next gate.
    """
    from . import member_publication as member
    from . import member_rollout as rollout
    from .cloud_worker_release_readback import read_active_production_release
    from .operational_admission import read_active_metadata
    from .publisher import WranglerD1
    root = Path(root).resolve(strict=True)
    repo = root.parents[2]
    _check(root == private_root(repo))
    release = member._verified_release(repo)
    _check(release is not None)
    live = read_active_production_release(repo, release, unpublished_recovery=True)
    _check(live.get('source_commit') == release['source_commit']
           and live.get('version_id') == release['version_id']
           and live.get('live_traffic_percent') == 100 and live.get('deployment_succeeded') is True)
    node = read(repo/'.cache/weak_early_beta/daily-runner.config.json')['nodePath']
    receipt_path = root/'latest-member-publication.json'
    receipt_pin = file_sha(receipt_path)
    receipt = read(receipt_path)
    with closing(WranglerD1(repo, root/'sql', execute=True, node=node, require_primary=True)) as owner, \
         closing(WranglerD1(repo, root/'sql', execute=True, node=node, binding='CLOUD_MEMBER_DB',
                            require_primary=True)) as shared:
        row, manifest, active, _ = member.current_owner_input(root, owner)
        current = row, manifest, active
        ready = member.ready_identity(row, manifest)
        marker = member.read_member_marker(shared)
        policy = rollout._policy(shared)
        _check(active == live['active_owner_sha256'] and rollout._mode(policy, release) == 'enabled'
               and receipt.get('schema') == 'NEW_A_MEMBER_PUBLICATION_V1'
               and receipt.get('worker_version_id') == release['version_id']
               and receipt.get('published') is True and receipt.get('active_readback_verified') is True
               and receipt.get('source') == ready and marker is not None
               and json.loads(marker['identity']) == ready
               and receipt.get('projection_sha256') == marker['digest'])
        _check(read_active_metadata(owner) == current and member.read_member_marker(shared) == marker
               and rollout._policy(shared) == policy and file_sha(receipt_path) == receipt_pin
               and member._verified_release(repo) == release)
    return {'source_commit':release['source_commit'], 'worker_version_id':release['version_id'],
            'deployment_id':live['deployment_id'], 'active_owner_sha256':active,
            'member_policy_sha256':digest(policy)}
