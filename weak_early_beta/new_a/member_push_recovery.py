"""One member push for a newly completed, previously unpublished LIVE day.

Only the continuation holding the original admission and the current task
arbitration can make this handoff. Never reopen a saved completion for retry.
"""
import os
from pathlib import Path
import re

from . import fundamental_unpublished_delivery as delivery
from . import member_push_host as host
from .continuing_transition import same_normal_deployment
from .files import encode, file_sha, private_root
from .fundamental_backlog import SCHEMA as LEASE, check, instant, owned, validate_origin
from .fundamental_mixed_origin import _detect, _publication
from .fundamental_unpublished_origin import KIND
from .notification_fundamentals import SCHEMA as READINESS
from .operational_admission import now


def _create(path, value):
    # A partial write is also an attempt. Do not replace a previous receipt.
    raw = (encode(value) + "\n").encode("utf-8")
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    check(path.read_bytes() == raw, "member push receipt changed")


def _first_attempt(runtime, attempt, lease):
    """Check the original archive and all retained deliveries of this day."""
    origin = Path(lease["origin_file"]).parent
    check(not any(origin.glob("member-push-*")), "original member dispatch already attempted")
    for prior in (runtime / "fundamental-backlog").glob("*/delivery/*"):
        if prior == attempt:
            continue
        if prior.parent == attempt.parent:
            check(not any(prior.glob("member-push-*")), "previous member dispatch exists")
            if (prior / "result.json").exists():
                saved = owned(prior / "result.json")
                check(saved.get("status") != "COMPLETE" and not saved.get("memberPublication"),
                      "previous continuation already published to members")
        elif any(prior.glob("member-push-*")):
            check(owned(prior / "result.json")["date"] != lease["day"], "previous daily member dispatch exists")
    for prior in runtime.glob("daily-*"):
        if prior.is_dir() and any(prior.glob("member-push-*")):
            check(owned(prior / "result.json")["date"] != lease["day"], "ordinary daily member dispatch exists")


def _publication_plan(value, owner, member, result):
    repo, root, runtime = value["repo"], value["root"], value["runtime"]
    ctx, lease, pin = value["ctx"], value["lease"], value["lease_sha256"]
    work = Path(lease["work"])
    admitted = work / "admitted-unpublished-lease.json"
    check(lease["schema"] == LEASE and lease["unpublished"] is True and lease["origin_kind"] == KIND
          and file_sha(admitted) == pin and owned(admitted, limit=256 * 1024) == lease
          and lease["day"] == ctx["day"] and Path(lease["claim_path"]) == ctx["claim_path"]
          and lease["preserved"]["files"][str(runtime / "daily-latest.json")] == lease["origin_sha256"],
          "original admission differs")
    origin = validate_origin(repo, runtime, ctx, lease["origin_file"], lease["origin_sha256"])
    check(origin["kind"] == KIND and origin["unpublished"] is True
          and result["originalDailyStartedAt"] == origin["started_at"]
          and result["origin_file"] == lease["origin_file"] and result["origin_sha256"] == lease["origin_sha256"]
          and result["claim_sha256"] == lease["claim_sha256"] and result["source_commit"] == lease["source_commit"],
          "unpublished member origin differs")
    delivery.verified_research(repo, root, work, lease, pin, ctx)
    run = owned(root / "latest-run.json")
    _detect(run, ctx)
    publication, receipt = result["ownerPublication"], result["memberPublication"]
    check(run.get("delayed_recovery") is None and run["source_version"] == publication["source_version"]
          and owned(root / "latest-publication.json") == publication
          and owned(root / "latest-member-publication.json") == receipt
          and receipt["same_generation_replay"] is False,
          "first ordinary member activation required")
    worker = result["workerBeforeNotification"]
    ready = _publication(publication, receipt, ctx, worker["version_id"])
    snapshot = ctx["snapshot"]["payload_sha256"]
    final = result["notificationReconciliation"]
    proof = final["fundamental_readiness"]
    check(result["new_a"] == {"strategy": "A_BASE", "entry": "new-a-verified-daily-v1",
          "owner_publication_verified": True, "snapshot_sha256": snapshot,
          "source_version": ready["source_version"], "dataset_id": ready["dataset_id"]}
          and final["date"] == proof["date"] == ctx["day"] and final["snapshot_sha256"] == snapshot
          and final["source_sha256"] == run["source_sha256"] and final["dry_run"] is True
          and type(final["pending_discord_messages"]) is int and final["pending_discord_messages"] == 0
          and proof["schema"] == READINESS and proof["ready"] is True and proof["status"] == "READY"
          and proof["required"] == proof["verified"] == proof["publication_verified"] == ctx["claim"]["claimedCount"]
          and proof["owner_source"] == ready and proof["member_projection_sha256"] == receipt["projection_sha256"],
          "unresolved publication or Discord reconciliation")
    check(delivery.verify_primaries(value, owner, member, require_current=True) == ready,
          "member push primaries changed")
    live = delivery.verify_live_worker(value, owner)
    check(same_normal_deployment(worker, live) and live["source_commit"] == lease["source_commit"]
          and live["active_owner_sha256"] == worker["active_owner_sha256"],
          "member push deployment changed")
    deployment = {"worker": live["target"]["service"], "headSha": live["source_commit"],
                  "versionId": live["version_id"]}
    return host._load_plan(root, receipt, deployment), snapshot


def _summary(response):
    if response == {"status": "disabled"}:
        return {"status": "disabled"}
    counts = response["counts"]
    check(response["status"] == "verified" and set(counts) == set(host._OUTCOMES)
          and all(type(n) is int and n >= 0 for n in counts.values()) and counts["unknown"] == 0,
          "unconfirmed member push")
    return {"status": "verified", "counts": counts}


def after_continuation(value, owner, member, attempt, result, *, still_owned, current_terminal):
    """Called synchronously after both completion writes, before releasing the owner."""
    repo, runtime, root, lease = value["repo"], value["runtime"], value["root"], value["lease"]
    work, path = Path(lease["work"]), attempt / "result.json"
    latest = runtime / "daily-latest.json"
    still_owned()
    terminal_pin = file_sha(path)
    check(root == private_root(repo) and runtime.is_absolute() and runtime.is_relative_to(repo)
          and work.parent == runtime / "fundamental-backlog" and attempt.parent == work / "delivery"
          and attempt.resolve(strict=True) == attempt and re.fullmatch("[a-f0-9]{32}", attempt.name)
          and result["identity"] == delivery.SCHEMA and result["ok"] is True and result["status"] == "COMPLETE"
          and result["productionPublished"] is True and result["detectionExecuted"] is False
          and result["date"] == value["ctx"]["day"] and instant(result["startedAt"]) <= instant(result["completedAt"]) <= now()
          and encode(owned(path)) == encode(result) and current_terminal() == latest
          and file_sha(path) == file_sha(latest) == terminal_pin, "member push needs the original completed continuation")
    dispatch = attempt / "member-push-dispatch.json"
    claimed = attempt / "member-push-claimed.json"
    outcome = attempt / "member-push-result.json"
    handoff = {"identity": "CLOUD_MEMBER_PUSH_DISPATCH_V1", "date": result["date"],
               "startedAt": result["startedAt"], "resultSha256": terminal_pin, "status": "pending"}
    check(not any(attempt.glob("member-push-*")), "existing member push receipt requires reconciliation")
    _create(dispatch, handoff)
    summary = {"status": "held", "reason": "prior-dispatch-check"}
    try:
        _first_attempt(runtime, attempt, lease)
        summary = {"status": "held", "reason": "publication-check"}
        # Pin before any remote verification so a concurrent local replacement
        # cannot become the new baseline while the Worker challenge is in flight.
        pins = {file: file_sha(file) for file in (
            root / "latest-run.json", root / "latest-publication.json", root / "latest-member-publication.json",
            root / "fundamentals/verified" / (result["date"] + ".json"),
            work / "verified-result.json", work / "research-result.json")}
        pins[root / host._PLAN] = result["memberPublication"]["notice_plan_sha256"]
        pins[work / "admitted-unpublished-lease.json"] = value["lease_sha256"]
        pins[Path(lease["origin_file"])] = lease["origin_sha256"]
        pins[runtime / "task-entry.lock"] = value["arbitration_sha256"]
        document, snapshot = _publication_plan(value, owner, member, result)

        def current():
            still_owned()
            check(current_terminal() == latest and file_sha(path) == file_sha(latest) == handoff["resultSha256"]
                  and owned(dispatch) == owned(claimed) == handoff and not outcome.exists()
                  and all(file_sha(file) == pin for file, pin in pins.items()),
                  "member push handoff or daily owner changed")

        summary = {"status": "held", "reason": "handoff-check"}
        _create(claimed, handoff)
        summary = {"status": "reconcile-required"}
        current()
        response = host._deliver(repo, runtime, document, snapshot, current)
        current()
        summary = _summary(response)
    except Exception:
        # No retry. Never retain transport errors, credentials or device data.
        pass
    _create(outcome, {**handoff, **summary, "observedAt": now().isoformat()})
    return summary
