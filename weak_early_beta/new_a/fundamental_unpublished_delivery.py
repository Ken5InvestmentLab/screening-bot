"""Continue one genuine unpublished LIVE day after its retained research finishes.

The original daily archive never becomes a fabricated success. Only normal
publisher/member/notification functions may advance the retained day, in order.
"""
import argparse
import json
import os
from pathlib import Path
import sys
from uuid import uuid4

from .files import atomic_write, file_sha, private_root, read
from .fundamental_backlog import (_authority, context, validate_origin, owned, check,
                                  LOCKS, HEX)
from .fundamentals import publication_readiness, _manifest
from .member_publication import _verified_release, ready_identity
from .operational_admission import read_active_metadata
from .member_publisher import read_member_marker

SCHEMA = "NEW_A_UNPUBLISHED_FUNDAMENTAL_DELIVERY_V1"


def delivery_context(repo, runtime, lease_file, lease_sha256, arbitration_sha256):
    repo, runtime, lease_file = Path(repo).resolve(), Path(runtime).resolve(), Path(lease_file)
    root = private_root(repo)
    check(HEX.fullmatch(lease_sha256 or "") and file_sha(lease_file) == lease_sha256,
          "unpublished admitted lease changed")
    lease = owned(lease_file, limit=256 * 1024)
    work = Path(lease["work"])
    check(lease_file == work / "admitted-unpublished-lease.json" and work.resolve() == work
          and work.parent == runtime / "fundamental-backlog" and lease.get("unpublished") is True,
          "unpublished delivery requires its genuine saved admission")
    ctx = context(repo, lease["claim_path"])
    origin = validate_origin(repo, runtime, ctx, lease["origin_file"], lease["origin_sha256"])
    check(origin.get("unpublished") is True and lease.get("day") == ctx["day"]
          and file_sha(ctx["claim_path"]) == lease["claim_sha256"]
          and file_sha(ctx["snapshot_file"]) == lease["snapshot_sha256"],
          "unpublished claim, cutoff or snapshot differs")
    config = owned(repo / ".cache/weak_early_beta/daily-runner.config.json")
    check(Path(config["repoPath"]).resolve() == repo and Path(config["runtimeDir"]).resolve() == runtime
          and runtime.is_relative_to(repo), "unpublished delivery checkout differs")
    check(read(repo / "weak-early-beta-gate/wrangler.jsonc").get("vars", {}).get("CLOUD_MEMBER_VIEW_ENABLED") == "true",
          "the existing canonical member view must remain enabled")
    check(_authority(repo) == lease["source_commit"]
          and file_sha(root / "activation.json") == lease["activation_sha256"],
          "unpublished approved source changed")
    guard(repo, runtime, lease, arbitration_sha256)
    run = owned(root / "latest-run.json")
    check(run["latest_session"] == ctx["day"] and run["snapshot_sha256"] == ctx["snapshot"]["payload_sha256"]
          and run["source_sha256"] == ctx["snapshot"]["source_sha256"],
          "another detection superseded unpublished delivery")
    verified_research(repo, root, work, lease, lease_sha256, ctx)
    return {"repo": repo, "runtime": runtime, "root": root, "lease": lease, "lease_sha256": lease_sha256,
            "ctx": ctx, "config": config, "arbitration_sha256": arbitration_sha256}


def verified_research(repo, root, work, lease, lease_sha256, ctx):
    """Read the same full HTML-only validation evidence accepted by finish."""
    from .fundamental_backlog import SCHEMA as BACKLOG
    claim = ctx["claim"]
    saved = owned(root / "fundamentals/verified" / (ctx["day"] + ".json"))
    completed = owned(work / "verified-result.json")
    check(completed.get("schema") == BACKLOG and completed.get("ok") is True
          and completed.get("status") == "VERIFIED_NOT_PUBLISHED" and completed.get("day") == ctx["day"]
          and completed.get("claimId") == claim["claimId"]
          and completed.get("imported") == claim["claimedCount"] and completed.get("posted") == 0
          and completed.get("productionPublished") is False and completed.get("detectionExecuted") is False
          and completed.get("receiptSha256") == saved["sha256"], "saved unpublished finish proof differs")
    folder = work / "fundamental-analysis"
    reports = folder / "reports.json"
    raw_reports = owned(reports)
    research = owned(work / "research-result.json")
    check(file_sha(folder / "claim.json") == lease["claim_sha256"] and raw_reports.get("claimId") == claim["claimId"]
          and saved.get("claim") == claim and saved.get("reports") == raw_reports.get("reports")
          and research.get("schema") == "NEW_A_BACKLOG_FULL_RESEARCH_RESULT_V1" and research.get("ok") is True
          and research.get("claim_sha256") == lease["claim_sha256"]
          and research.get("reports_sha256") == file_sha(reports) and research.get("lease_sha256") == lease_sha256
          and research.get("posted") == 0
          and research.get("stage_sha256") == file_sha(repo / "scripts/windows/new-a-fundamental-stage.mjs"),
          "saved unpublished full research bytes differ")
    targets = owned(folder / "validation-targets.json")
    check(targets.get("claimId") == claim["claimId"] and targets.get("repairTargets") == []
          and type(targets.get("pass")) is int and targets["pass"] >= 0, "unpublished repair targets remain")
    full = work / "fundamental-validation" / f'legacy-{targets["pass"]}-full.stdout'
    result = owned(full)
    check(file_sha(full) == research.get("full_validation_stdout_sha256")
          and result.get("ok") is True and result.get("posted") == 0
          and isinstance(result.get("results"), list) and len(result["results"]) == claim["claimedCount"]
          and {row.get("alertId") for row in result["results"]} == {alert["alertId"] for alert in claim["alerts"]}
          and all(row.get("dryRun") is True and not row.get("skipped") for row in result["results"]),
          "saved unpublished full HTML-only validation is incomplete")


def guard(repo, runtime, lease, arbitration_sha256):
    arbitration = runtime / "task-entry.lock"
    check(HEX.fullmatch(arbitration_sha256 or "") and file_sha(arbitration) == arbitration_sha256,
          "unpublished delivery arbitration changed")
    owner = owned(arbitration, limit=4096)
    check(owner.get("schema") == "CLOUD_TASK_ENTRY_ARBITRATION_V1"
          and owner.get("owner_kind") == "RETAINED_FUNDAMENTAL_RECOVERY"
          and type(owner.get("pid")) is int and owner["pid"] > 0
          and not any((runtime / name).exists() for name in LOCKS if name != arbitration.name),
          "another owner prevents unpublished delivery")
    from .fundamental_backlog import _source_guard
    _source_guard(repo, lease)
    root = private_root(repo)
    mutable = {str(root / name) for name in ("latest-run.json", "latest-publication.json", "latest-member-publication.json")}
    mutable.add(str(runtime / "daily-latest.json"))
    check(all(file_sha(path) == pin for path, pin in lease["preserved"]["files"].items() if path not in mutable),
          "unpublished preserved prices, original inputs or prior reports changed")
    from .fundamental_backlog import _ledger
    check(_ledger(root / "daily-live.sqlite") == lease["preserved"]["pipeline"],
          "unpublished pipeline history changed")
    from .fundamental_unpublished_origin import verify_predecessor_sent
    verify_predecessor_sent(root, lease["predecessor_sent_rows"])


def verify_primaries(value, owner, member, *, require_current=False):
    """Only the original predecessor or this exact newly verified day is allowed."""
    root, lease, ctx = value["root"], value["lease"], value["ctx"]
    row, manifest, active = read_active_metadata(owner)
    ready = ready_identity(row, manifest)
    predecessor = lease["primary"]
    from . import member_rollout
    policy = member_rollout._policy(member)
    # As in ordinary member publication, batch only immutable Git blob reads
    # inside each full approval check. Never reuse the release between stages.
    release = _verified_release(value["repo"])
    check(policy == predecessor["member_policy"] and release is not None
          and member_rollout._mode(policy, release) == "enabled", "unpublished member policy changed or is not enabled")
    run = read(root / "latest-run.json")
    current = (ready["as_of"] == ctx["day"]
               and manifest.get("daily_snapshot_sha256") == ctx["snapshot"]["payload_sha256"]
               and ready["source_version"] == run["source_version"])
    if current:
        from .publisher import logical_manifest
        check(publication_readiness(root, run)["ready"]
              and logical_manifest(manifest) == logical_manifest(_manifest(Path(run["bundle_directory"]))[0]),
              "unpublished active owner differs from the exact verified bundle")
    old = ready == predecessor["ready"] and active == predecessor["owner_active_sha256"]
    check(current or old and not require_current, "unpublished owner primary is unrelated")
    marker = read_member_marker(member)
    member_current = marker is not None and json.loads(marker["identity"]) == ready and current
    check(member_current or marker == predecessor["member"] and not require_current,
          "unpublished member primary is unrelated")
    if member_current:
        rows = member.query("SELECT digest,json FROM private_projection_manifest WHERE identity=?", (marker["identity"],))
        import hashlib
        check(len(rows) == 1 and rows[0]["digest"] == marker["digest"]
              and hashlib.sha256(rows[0]["json"].encode()).hexdigest() == marker["digest"]
              and json.loads(rows[0]["json"]).get("source") == ready,
              "unpublished current member manifest differs")
    return ready


def verify_live_worker(value, owner):
    from .cloud_worker_release_readback import read_active_production_release
    release = _verified_release(value["repo"])
    check(release is not None and release["source_commit"] == value["lease"]["source_commit"],
          "unpublished ordinary Worker approval differs")
    before = read_active_metadata(owner)
    proof = read_active_production_release(value["repo"], release, unpublished_recovery=True)
    check(proof["active_owner_sha256"] == before[2], "unpublished live owner challenge differs")
    check(read_active_metadata(owner) == before and _verified_release(value["repo"]) == release,
          "unpublished Worker or primary raced during fresh verification")
    return proof


def notification_date_current(day):
    from .operational_admission import now
    from .fundamentals import JST
    return now().astimezone(JST).date().isoformat() == day


BOUNDARY = "NEW_A_UNPUBLISHED_NOTICE_BOUNDARY_V1"


class _PreparedDiscord:
    def __init__(self, notify, current):
        self.notify, self.current = notify, current

    def reconcile(self):
        self.current()
        self.notify(dry_run=False, reconcile_only=True)
        final = self.notify(dry_run=True)
        pending = final.get("pending_discord_messages")
        check(final.get("status") != "WAITING_FOR_FUNDAMENTALS" and type(pending) is int
              and 0 <= pending <= 1, "normal Discord reconciliation is unresolved")
        return {"status": "pending" if pending else "complete", "common_ready": True,
                "receipt": {"notificationReconciliation": final}}

    def send(self):
        self.current()
        sent = self.notify(dry_run=False)
        final = self.notify(dry_run=True)
        check(final.get("status") != "WAITING_FOR_FUNDAMENTALS"
              and final.get("pending_discord_messages") == 0,
              "normal Discord notification remains unresolved")
        return {"status": "complete", "common_ready": True, "receipt": {
            "notifications": sent, "notificationReconciliation": final}}


def continue_delivery(value, owner, member, *, notify=None, publish_owner=None, publish_member=None,
                      prepare_push=None):
    """Publish once, retain the real send boundary, and release both transports."""
    from .cli import publish
    from .member_publication import publish_current_member_view
    from .notifications import notify_day
    from .delivery_notifications import deliver_parallel, _save
    from .operational_admission import now
    publish_owner = publish_owner or (lambda *, expected_revision: publish(
        value["root"], owner, owner_verified=True, expected_revision=expected_revision))
    publish_member = publish_member or (lambda: publish_current_member_view(
        value["repo"], owner, member, node=value["config"]["nodePath"]))
    notify = notify or (lambda **options: notify_day(value["root"], date=value["ctx"]["day"],
        report_url=os.environ.get("WEAK_EARLY_BETA_REPORT_URL", ""),
        **({'allow_late': True} if not options.get('reconcile_only') else {}), **options))
    if prepare_push is None:
        from .member_push_boundary import prepare_member_push
        prepare_push = prepare_member_push
    root, ctx, lease = value["root"], value["ctx"], value["lease"]
    lease_path = Path(lease["work"]) / "admitted-unpublished-lease.json"
    lease_sha = value["lease_sha256"]
    check(file_sha(lease_path) == lease_sha, "original notification admission changed")
    delivery_dir = Path(lease["work"]) / "delivery"
    existing = list(delivery_dir.glob("*/notification-boundary.json"))
    check(len(existing) <= 1, "ambiguous original notification boundaries")
    result = {"identity": SCHEMA, "date": ctx["day"], "ok": False, "detectionExecuted": False,
              "origin_file": lease["origin_file"], "origin_sha256": lease["origin_sha256"],
              "claim_sha256": lease["claim_sha256"], "source_commit": lease["source_commit"],
              "originalDailyStartedAt": read(lease["origin_file"])["startedAt"],
              "new_a": {"strategy": "A_BASE", "entry": "new-a-verified-daily-v1",
                        "owner_publication_verified": False, "snapshot_sha256": ctx["snapshot"]["payload_sha256"]},
              "notificationsSent": 0, "productionPublished": False, "notificationsComplete": False,
              "startedAt": now().isoformat()}
    attempt = existing[0].parent if existing else delivery_dir / uuid4().hex
    attempt.mkdir(parents=True, exist_ok=True)

    def still_owned():
        guard(value["repo"], value["runtime"], lease, value["arbitration_sha256"])
        check(file_sha(ctx["claim_path"]) == lease["claim_sha256"]
              and file_sha(ctx["snapshot_file"]) == lease["snapshot_sha256"]
              and file_sha(lease_path) == lease_sha,
              "unpublished originals changed during continuation")

    def current_terminal():
        latest = value["runtime"] / "daily-latest.json"
        prior = read(latest)
        check(prior.get("date") == ctx["day"] and
              (file_sha(latest) == lease["origin_sha256"] or
               prior.get("identity") == SCHEMA and prior.get("origin_sha256") == lease["origin_sha256"]),
              "another daily terminal superseded the continued day")
        return latest

    try:
        still_owned()
        readiness = publication_readiness(root, read(root / "latest-run.json"), require_attached=False)
        check(readiness["ready"] is True and readiness["required"] == ctx["claim"]["claimedCount"]
              and readiness["verified"] == readiness["required"], "all retained fundamentals must finish before publication")
        current_terminal()
        boundary_path = attempt / "notification-boundary.json"
        if existing:
            boundary = owned(boundary_path)
            check(boundary.get("identity") == BOUNDARY and boundary.get("status") == "READY_TO_NOTIFY"
                  and boundary.get("date") == ctx["day"] and boundary.get("source_commit") == lease["source_commit"]
                  and boundary.get("origin_sha256") == lease["origin_sha256"]
                  and boundary.get("claim_sha256") == lease["claim_sha256"]
                  and boundary.get("lease_sha256") == lease_sha and boundary.get("lease_file") == str(lease_path)
                  and boundary.get("productionPublished") is True
                  and boundary.get("new_a", {}).get("owner_publication_verified") is True,
                  "saved original notification boundary differs")
            result = {key: val for key, val in boundary.items()
                      if key not in {"boundaryAt", "lease_file", "lease_sha256", "continuationIdentity"}}
            result.update(identity=SCHEMA, ok=False)
            result.pop("status", None)
            # Retain the initial member receipt and notice plan. Never republish
            # an already active generation and lose its initial plan binding.
            verify_primaries(value, owner, member, require_current=True)
            verify_live_worker(value, owner)
        else:
            prior_ready = verify_primaries(value, owner, member)
            result["workerBeforePublication"] = verify_live_worker(value, owner)
            result["ownerPublication"] = publish_owner(expected_revision=prior_ready["revision"])
            publication = result["ownerPublication"]
            check(publication.get("published") is publication.get("active_readback_verified") is True
                  and publication.get("existing_owner_gate_verified") is True
                  and publication.get("as_of") == ctx["day"]
                  and publication.get("snapshot_sha256") == ctx["snapshot"]["payload_sha256"],
                  "normal unpublished owner publication did not confirm")
            still_owned()
            result["workerAfterOwner"] = verify_live_worker(value, owner)
            check(publication_readiness(root, read(root / "latest-run.json"))["ready"],
                  "published presentation differs from verified analysis")
            result["memberPublication"] = publish_member()
            receipt = result["memberPublication"]
            check(receipt.get("published") is receipt.get("active_readback_verified") is True,
                  "normal unpublished member generation did not confirm")
            ready = verify_primaries(value, owner, member, require_current=True)
            check(receipt.get("source") == ready, "unpublished member generation differs")
            result["productionPublished"] = True
            result["new_a"].update(owner_publication_verified=True, source_version=publication["source_version"],
                                  dataset_id=publication["dataset_id"])
            still_owned()
            result["workerBeforeNotification"] = verify_live_worker(value, owner)
            # Only a normal GET reconciliation may resolve an old ATTEMPTED.
            try:
                result["priorNotificationReconciliation"] = notify(dry_run=False, reconcile_only=True)
                preview = notify(dry_run=True)
            except Exception:
                # Preserve the failure as such. Web independently proves the
                # common publication boundary; no synthetic preview is made.
                result["notificationPreparationError"] = {
                    "channel": "discord", "status": "unknown",
                    "reason": "notification reconciliation requires inspection"}
            else:
                check(preview.get("status") != "WAITING_FOR_FUNDAMENTALS"
                      and type(preview.get("pending_discord_messages")) is int
                      and 0 <= preview["pending_discord_messages"] <= 1,
                      "NOTICE_COMMON_BOUNDARY_INVALID")
                result["notificationPreview"] = preview
            boundary = {**result, "identity": BOUNDARY, "continuationIdentity": SCHEMA,
                        "status": "READY_TO_NOTIFY", "boundaryAt": now().isoformat(),
                        "lease_file": str(lease_path), "lease_sha256": lease_sha}
            _save(boundary_path, boundary)
        boundary_sha = file_sha(boundary_path)

        def current_boundary():
            still_owned()
            current_terminal()
            check(file_sha(boundary_path) == boundary_sha and read(boundary_path) == boundary,
                  "immutable original notification boundary changed")
            return boundary_path

        def before_go():
            # The shared D1 clients are used sequentially here, never from the
            # two send threads. Each ordinary transport retains fresh role,
            # source and unsent checks through its own independent clients.
            current_boundary()
            ready = verify_primaries(value, owner, member, require_current=True)
            worker = verify_live_worker(value, owner)
            check(ready == boundary["memberPublication"]["source"],
                  "notification generation changed before common start")
            path = attempt / "common-readbacks" / (uuid4().hex + ".json")
            _save(path, {"observed_at": now().isoformat(), "source": ready, "worker": worker,
                         "boundary_sha256": boundary_sha})
            return {"path": str(path), "sha256": file_sha(path)}

        result["notificationBoundary"] = {"path": str(boundary_path), "sha256": boundary_sha}
        web = prepare_push(value, owner, member, attempt, boundary,
                           still_owned=still_owned, current_boundary=current_boundary)
        discord = _PreparedDiscord(notify, current_boundary)
        parallel = deliver_parallel(attempt, boundary_path, boundary_sha,
                                    {"discord": discord, "web_push": web},
                                    current_boundary=current_boundary, before_go=before_go)
        result["notificationDispatch"] = parallel
        result["notificationsComplete"] = parallel["ok"]
        discord_receipt = parallel["channels"]["discord"]["result"]
        result["notificationReconciliation"] = discord_receipt.get("notificationReconciliation", {})
        if "notifications" in discord_receipt:
            result["notifications"] = discord_receipt["notifications"]
            result["notificationsSent"] = result["notifications"].get("external_sends", 0)
        result["memberPush"] = parallel["channels"]["web_push"]
        check(parallel["ok"] is True and result["notificationReconciliation"].get("pending_discord_messages") == 0,
              "parallel notification outcomes require reconciliation; do not resend unknown")
        still_owned()
        verify_primaries(value, owner, member, require_current=True)
        latest = current_terminal()
        result.update(ok=True, status="COMPLETE", completedAt=now().isoformat())
        atomic_write(attempt / "result.json", result)
        # Original raw daily archive is immutable; only this real continuation advances.
        atomic_write(latest, result)
        return result
    except BaseException:
        result.update(ok=False, status="RECONCILE_RETAINED_STAGES", completedAt=now().isoformat())
        atomic_write(attempt / "result.json", result)
        raise


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    for name in ("runtime", "lease-file", "lease-sha256", "arbitration-sha256"):
        parser.add_argument("--" + name, required=True)
    args = parser.parse_args()
    repo = Path(__file__).resolve().parents[2]
    value = delivery_context(repo, args.runtime, args.lease_file, args.lease_sha256, args.arbitration_sha256)
    from .publisher import WranglerD1
    owner = WranglerD1(repo, value["root"] / "sql", execute=True,
                       node=value["config"]["nodePath"], require_primary=True)
    member = WranglerD1(repo, value["root"] / "sql", execute=True,
                        node=value["config"]["nodePath"], binding="CLOUD_MEMBER_DB", require_primary=True)
    try:
        result = continue_delivery(value, owner, member)
    finally:
        member.close()
        owner.close()
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
