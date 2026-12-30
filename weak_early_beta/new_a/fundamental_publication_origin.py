"""Read-only provenance for the reviewed Dec11 failed-then-published boundary.

This adapter does not authorize recovery or turn a failed daily into WAITING or
success. Existing begin/verify/finish still verify the current source, both D1
primaries, leases, original claim/cutoff, full validation and immutable receipt.
"""
import datetime as dt
import hashlib
import json
from pathlib import Path
import sqlite3
from contextlib import closing

from .files import file_sha
from .detection_output import parse_detection_stdout
from .fundamental_mixed_origin import (
    HEX, _detect, _held, _ledger_rows, _process, _publication, _release,
    bounded, instant, reference, require,
)

SCHEMA = "CLOUD_DEC11_FAILED_PUBLICATION_DATA_HELD_NO_NOTICE_ORIGIN_V1"
AUDIT = "CLOUD_DEC11_REPAIRED_DATA_HELD_NO_NOTICE_INDEPENDENT_AUDIT_V1"
RUN = "2026-12-11T10:18:22.306Z"
FAILED = "2d0517c3529f28326cdfe3beb63e73b4b289517fa340d5a77bf4957d698f539b"
SNAPSHOT = "96099084e370e7a0e6814f202037891f63906f418f640e049e09429eca5003af"
ORIGINAL_SOURCE = "0c059d12cfe61bd33706d8a0d5d96196311b0f88"
HOST_SCRIPT = "ddfc05a0cee8055b67d4948e656ae5bab586807e9c2d117d133641aa18e9d7fb"
RECONCILE_SCRIPT = "a89fee06f86a0d2b69d706aa68d5e1f2aa341fab613684d17f3fa46fbfc503ca"
TOP = {"schema", "date", "recorded_at", "original_run_id", "original_failed", "claim_sha256",
       "analysis_cutoff", "snapshot_sha256", "analysis_status", "analysis_complete", "overall_task_complete",
       "original_scheduled_run_unchanged", "new_run_or_retry_authorization", "publication_complete",
       "notice_staged", "notice_sent", "source", "release", "artifacts", "independent_final",
       "primary_manifests", "fundamental_raw", "ledger_rows", "retained_manifest", "retained_receipt"}


def validate_failed_publication(repo, runtime, ctx, path, value, pins):
    require(set(value) == TOP and value.get("schema") == SCHEMA and value.get("date") == ctx["day"] == "2026-12-11"
            and value.get("original_run_id") == RUN and value.get("snapshot_sha256") == ctx["snapshot"]["payload_sha256"] == SNAPSHOT
            and value.get("claim_sha256") == file_sha(ctx["claim_path"])
            and value.get("analysis_cutoff") == ctx["claim"]["analysisStartedAt"]
            and value.get("analysis_status") == "HELD" and value.get("analysis_complete") is False
            and value.get("overall_task_complete") is False and value.get("publication_complete") is True
            and value.get("original_scheduled_run_unchanged") is True and value.get("new_run_or_retry_authorization") is False
            and value.get("notice_staged") is False and value.get("notice_sent") is False,
            "failed-publication/no-notice origin scope differs")
    archive = Path(runtime) / ("daily-" + RUN.replace(":", "-").replace(".", "-")) / "result.json"
    require(value["original_failed"]["sha256"] == FAILED, "reviewed failed daily hash differs")
    failed = reference(value["original_failed"], pins, expected=archive)
    require(failed.get("identity") == "WEAK_EARLY_CLOUD_DAILY_V1" and failed.get("ok") is False
            and failed.get("date") == failed.get("latestSession") == ctx["day"] and failed.get("startedAt") == RUN
            and failed.get("stage") == "private-data-publication"
            and failed.get("error") == "new-a-publish failed; inspect bounded local logs"
            and failed.get("selectorRows") == ctx["claim"]["claimedCount"] == 6
            and failed.get("startCommit") == ORIGINAL_SOURCE and failed.get("businessDay") is True
            and failed.get("new_a", {}).get("strategy") == "A_BASE"
            and failed["new_a"].get("owner_publication_verified") is False
            and not any(k in failed for k in ("memberPublication", "notifications", "notificationReadiness",
                                             "notificationReconciliation", "ownerNotice", "dataPublicationComplete")),
            "actual pre-publication failure was changed or moved")
    _held(failed.get("fundamental", {}))
    require(failed["fundamental"].get("claimRetained") is True
            and instant(RUN) <= instant(ctx["claim"]["analysisStartedAt"]) <= instant(failed["completedAt"]),
            "original held claim/cutoff differs")
    artifacts = value["artifacts"]
    require(isinstance(artifacts, dict), "actual publication artifact inventory missing")
    used = set()

    def artifact(name, *, base=path.parent, raw=False):
        used.add(name)
        require(name in artifacts, "actual publication artifact missing: " + name)
        return reference(artifacts[name], pins, expected=base / name, raw=raw)

    original = archive.parent
    _detect(parse_detection_stdout(artifact("detect-1.stdout", base=original, raw=True)), ctx)
    _process(artifact("detect-1.process.json", base=original), after=instant(RUN), before=instant(ctx["claim"]["analysisStartedAt"]))
    artifact("detect-1.stderr", base=original, raw=True)
    failed_process = artifact("new-a-publish.process.json", base=original)
    require(failed_process.get("identity") == "CLOUD_CHILD_PROCESS_V1" and failed_process.get("status") == "exited"
            and type(failed_process.get("pid")) is int and failed_process["pid"] > 0
            and type(failed_process.get("code")) is int and failed_process["code"] == 1
            and instant(ctx["claim"]["analysisStartedAt"]) <= instant(failed_process["completedAt"]) <= instant(failed["completedAt"]),
            "original owner publication did not genuinely fail")
    require(artifact("new-a-publish.stdout", base=original, raw=True) == b""
            and b"editorial correction has no matching verified analysis" in artifact("new-a-publish.stderr", base=original, raw=True),
            "reviewed pre-D1 failure logs differ")
    require(not any((original / (name + suffix)).exists() for name in
                    ("new-a-member-publish", "notify-preview", "notify", "notify-reconcile")
                    for suffix in (".process.json", ".stdout", ".stderr")),
            "original failed run attempted a later member/notice phase")

    # The initial host publisher failed in pre-staging verify_dataset. Its
    # durable dispatch is retained; only the genuinely reconciled resume must
    # complete. No failed attempt is relabelled as a successful process.
    prior_error = artifact("dec11-data-repair-publish-retry-2.stderr.log", raw=True)
    require(b"_,previous=verify_dataset(db,active" in prior_error,
            "initial stage-only failure is not the reviewed pre-staging read")
    script = artifact("resume-dec11-repaired-data-v2.py", raw=True)
    require(hashlib.sha256(script).hexdigest() == HOST_SCRIPT, "reviewed reconciled host publisher changed")
    resume = artifact("dec11-repaired-data-resume-dispatch.json")
    require(resume.get("schema") == "CLOUD_DEC11_REPAIRED_DATA_RESUME_DISPATCH_V1"
            and resume.get("date") == ctx["day"] and resume.get("prior_error_read_only_verified") is True
            and type(resume.get("pid")) is int and resume["pid"] > 0,
            "actual pre-staging reconciliation record is missing")
    process = artifact("dec11-data-repair-resume-v2.process.json")
    require(process.get("identity") == "CLOUD_CHILD_PROCESS_V1" and process.get("status") == "exited"
            and type(process.get("code")) is int and process["code"] == 1
            and process.get("pid") == resume["pid"]
            and instant(failed["completedAt"]) <= instant(resume["started"]) <= instant(process["completedAt"]),
            "actual post-publication audit failure is not the reconciled owner")
    completed = instant(process["completedAt"])
    raw_stdout = artifact("dec11-data-repair-resume-v2.stdout.log", raw=True)
    raw_stderr = artifact("dec11-data-repair-resume-v2.stderr.log", raw=True)
    require(raw_stderr.rstrip().endswith(b"KeyError: 'source'")
            and b"current_member_bytes" in raw_stderr and b"parsed['source'] == source" in raw_stderr,
            "resume did not fail at the reviewed read-only V3 part audit")
    events = [json.loads(line) for line in raw_stdout.decode("utf-8-sig").splitlines() if line.strip()]
    for event in events:
        require(set(event) == {"read_only_transient"} and isinstance(event["read_only_transient"], dict),
                "unknown or multiple completion output in resume stdout")
        observed = event["read_only_transient"]
        require(set(observed) == {"binding", "attempt", "exception", "returncode"}
                and observed["binding"] in ("CLOUD_DB", "CLOUD_MEMBER_DB")
                and type(observed["attempt"]) is int and 1 <= observed["attempt"] <= 4
                and observed["exception"] in ("RemoteD1Error", "TimeoutExpired")
                and (observed["returncode"] is None or type(observed["returncode"]) is int),
                "resume stdout claims a non-read-only or unsupported retry")
    reconciliation_script = artifact("reconcile-dec11-published-data.py", raw=True)
    require(hashlib.sha256(reconciliation_script).hexdigest() == RECONCILE_SCRIPT,
            "reviewed read-only post-publication reconciliation changed")
    reconciliation = artifact("dec11-repaired-postpublication-audit-recovery.json")
    corrected_stdout = artifact("dec11-reconcile-postpublication-retry.stdout.log", raw=True)
    corrected_stderr = artifact("dec11-reconcile-postpublication-retry.stderr.log", raw=True)
    completion = artifact("dec11-repaired-data-completion.json")
    dispatch = artifact("dec11-repaired-data-dispatch.json")
    owner = artifact("dec11-repaired-owner-readback.json")
    member = artifact("dec11-repaired-member-readback.json")
    require(member == completion.get("member"), "actual member publication receipt differs from completion")
    release = value["release"]
    _release(release, ORIGINAL_SOURCE)
    require(failed.get("approvedWorkerPreflight", {}).get("sourceCommit") == release["source_commit"]
            and failed["approvedWorkerPreflight"].get("versionId") == release["version_id"]
            and failed["approvedWorkerPreflight"].get("buildInputSha256") == release["build_input_sha256"],
            "actual historical ordinary release differs from failed run")
    ready = _publication(owner, member, ctx, release["version_id"])
    require(ready == value["source"] and ready["revision"] == 33,
            "stage-only actual owner/member READY differs")
    require(corrected_stderr == b"" and json.loads(corrected_stdout.decode("utf-8-sig")) == {
        "ok": True, "ready": ready, "retrospective_reports": 3, "today_analysis_held": 6,
        "d1_writes": 0, "notifications": 0}, "corrected read-only reconciliation did not complete")
    require(reconciliation.get("schema") == "CLOUD_DEC11_PUBLISHED_POSTAUDIT_SCHEMA_RECONCILIATION_V1"
            and reconciliation.get("ok") is True and reconciliation.get("date") == ctx["day"]
            and reconciliation.get("prior_exit_code") == 1
            and reconciliation.get("prior_failure") == "legacy_v3_part_reader_expected_source_on_each_part"
            and reconciliation.get("independent_readback_only") is True
            and reconciliation.get("d1_writes") == reconciliation.get("external_sends") == 0
            and reconciliation.get("prior_process_sha256") == artifacts["dec11-data-repair-resume-v2.process.json"]["sha256"]
            and reconciliation.get("prior_resume_dispatch_sha256") == artifacts["dec11-repaired-data-resume-dispatch.json"]["sha256"]
            and reconciliation.get("prior_stdout_sha256") == artifacts["dec11-data-repair-resume-v2.stdout.log"]["sha256"]
            and reconciliation.get("prior_stderr_sha256") == artifacts["dec11-data-repair-resume-v2.stderr.log"]["sha256"]
            and reconciliation.get("current_owner") == reconciliation.get("current_member") == ready
            and reconciliation.get("owner_receipt_sha256") == artifacts["dec11-repaired-owner-readback.json"]["sha256"]
            and reconciliation.get("published_source") == ORIGINAL_SOURCE
            and reconciliation.get("projection_sha256") == member.get("projection_sha256")
            and reconciliation.get("verified_member_report_count") == 408
            and reconciliation.get("original_failed_sha256") == FAILED
            and reconciliation.get("held_claim_sha256") == value["claim_sha256"]
            and completed <= instant(reconciliation["observed_at"]),
            "actual read-only correction is not bound to the failed post-publication audit and current receipts")
    require(completion.get("schema") == "CLOUD_DEC11_REPAIRED_DATA_PUBLISHED_ANALYSIS_HELD_V1"
            and completion.get("ok") is True and completion.get("date") == ctx["day"]
            and completion.get("overall_task_complete") is False and completion.get("analysis_complete") is False
            and completion.get("original_failed_sha256") == FAILED and completion.get("snapshot_sha256") == SNAPSHOT
            and completion.get("held_claim_sha256") == value["claim_sha256"]
            and completion.get("owner") == ready and completion.get("source_commit") == ORIGINAL_SOURCE
            and completion.get("analysis_claims_held") == 6 and completion.get("prior_reports_preserved") == 405
            and completion.get("new_retrospective_reports") == 3 and completion.get("no_notifications_sent") is True
            and completion.get("presentation_only_initial_repair") is True,
            "actual completed stage-only recovery makes a false completion/delivery claim")
    require(reconciliation.get("policy") == completion.get("policy")
            and reconciliation.get("member_receipt_sha256") == artifacts["dec11-repaired-member-readback.json"]["sha256"],
            "read-only correction did not preserve the actual member publication policy")
    before = dispatch.get("before_owner", {})
    require(dispatch.get("schema") == "CLOUD_DEC11_REPAIRED_DATA_DISPATCH_V1" and dispatch.get("date") == ctx["day"]
            and dispatch.get("failed_sha256") == FAILED and before.get("as_of") == "2026-12-10"
            and before.get("revision") == 32 and before.get("status") == "READY"
            and before == json.loads(dispatch.get("before_member", {}).get("identity", "null"))
            and resume.get("original_dispatch_sha256") == artifacts["dec11-repaired-data-dispatch.json"]["sha256"]
            and resume.get("before_owner") == before and resume.get("before_member") == dispatch.get("before_member")
            and dispatch.get("before_policy") == completion.get("policy")
            and dispatch.get("preserved_databases") == completion.get("immutable_databases")
            and set(completion.get("immutable_databases", {})) == {
                str(ctx["root"] / "daily-live.sqlite"), str(ctx["root"] / "notification-outbox.sqlite")}
            and all(HEX.fullmatch(v or "") for v in completion["immutable_databases"].values()),
            "actual dispatch/predecessor/unchanged ledger boundary differs")
    require(set(artifacts) == used, "unknown or missing publication artifact")

    audit = reference(value["independent_final"], pins)
    require(audit.get("schema") == AUDIT and audit.get("ok") is True and audit.get("date") == ctx["day"]
            and audit.get("overall_task_complete") is False and audit.get("analysis_complete") is False
            and audit.get("ready") == ready and audit.get("release") == release
            and audit.get("original_daily_failed_sha256") == FAILED and audit.get("held_claim_original_sha256") == value["claim_sha256"]
            and audit.get("snapshot_sha256") == SNAPSHOT and audit.get("held_claims") == 6
            and audit.get("prior_fundamental_raw_unchanged") is True and audit.get("unverified_claim_reports_not_published") is True
            and audit.get("prices_decisions_performance_unchanged") is True and audit.get("fundamentals") == 408
            and audit.get("D1_writes") == audit.get("new_research_or_analysis_or_POST_or_PATCH_calls") == 0,
            "independent primary/held/data-preservation audit differs")
    require(instant(reconciliation["observed_at"]) <= instant(audit["at"])
            and reconciliation.get("active_owner_sha256") == audit.get("owner_active_sha256"),
            "independent audit does not follow the actual read-only correction")
    require(audit.get("publication_completion_sha256") == artifacts["dec11-repaired-data-completion.json"]["sha256"]
            and audit.get("normal_owner_receipt_sha256") == artifacts["dec11-repaired-owner-readback.json"]["sha256"],
            "independent audit is not bound to actual publication outputs")
    policy = audit.get("policy", {})
    require(policy == completion["policy"] and policy.get("mode") == "enabled" and policy.get("revision") == 64
            and policy.get("source_commit") == ORIGINAL_SOURCE and policy.get("worker_version_id") == release["version_id"]
            and HEX.fullmatch(policy.get("row_sha256", "")), "historical publication policy differs")
    deployment = audit.get("deployment", {})
    require(deployment.get("schema") == "NEW_A_HOST_VERIFIED_DEPLOYMENT_V1"
            and deployment.get("source_commit") == release["source_commit"]
            and deployment.get("version_id") == release["version_id"]
            and deployment.get("build_input_sha256") == release["build_input_sha256"]
            and deployment.get("policy_sha256") == release["policy_sha256"]
            and deployment.get("ci_run_id") == release["ci_run_id"]
            and deployment.get("deployment_succeeded") is True and deployment.get("live_traffic_percent") == 100
            and HEX.fullmatch(deployment.get("raw_receipt_sha256", ""))
            and HEX.fullmatch(audit.get("owner_active_sha256", ""))
            and deployment.get("active_owner_sha256") == audit["owner_active_sha256"],
            "independent actual deployment/source readback differs")
    notice = audit.get("notifications", {})
    require(notice == {"date": ctx["day"], "notification_staged": False, "external_sends": 0,
                       "new_POST_or_PATCH_calls": 0, "logical_rows": 0, "physical_batches": 0},
            "current-day stock notice is staged, sent or unmeasured")
    primary = reference(value["primary_manifests"], pins)
    owner_row, member_row = primary.get("owner", {}), primary.get("member", {})
    owner_json, member_json = owner_row.get("manifest_json", ""), member_row.get("json", "")
    require(audit.get("primary_manifests_file_sha256") == value["primary_manifests"]["sha256"]
            and owner_row.get("dataset_id") == ready["dataset_id"] and owner_row.get("revision") == 33
            and owner_row.get("status") == "READY" and owner_row.get("source_version") == ready["source_version"]
            and hashlib.sha256(owner_json.encode()).hexdigest() == owner_row.get("manifest_sha256") == owner["manifest_sha256"]
            and json.loads(owner_json).get("as_of") == ctx["day"]
            and json.loads(owner_json).get("daily_snapshot_sha256") == SNAPSHOT
            and hashlib.sha256(member_json.encode()).hexdigest() == member_row.get("digest") == member["projection_sha256"]
            and json.loads(member_json).get("source") == ready,
            "actual independent owner/member manifest bytes differ")
    retained_manifest = reference(value["retained_manifest"], pins)
    retained_receipt = reference(value["retained_receipt"], pins)
    retained_path = Path(value["retained_manifest"]["path"])
    require(retained_path.name == "manifest.json" and retained_path.parent.is_relative_to(ctx["target"])
            and Path(value["retained_receipt"]["path"]) == retained_path.with_name("receipt.json")
            and value["retained_manifest"]["sha256"] == resume.get("retained_manifest_sha256")
            == retained_receipt.get("manifest_sha256")
            and retained_manifest.get("as_of") == retained_receipt.get("as_of") == ctx["day"]
            and retained_manifest.get("daily_snapshot_sha256") == SNAPSHOT
            and retained_manifest.get("source_version") == retained_receipt.get("source_version") == ready["source_version"],
            "reconciled immutable source manifest/receipt differs")
    logical = json.loads(owner_json)
    for descriptors in [*logical["collections"].values(), logical["quotes"]]:
        for descriptor in descriptors: descriptor.pop("dataset_id", None)
    require(logical == retained_manifest, "stored primary does not match the exact reconciled logical source")
    raw_reports = reference(value["fundamental_raw"], pins)
    require(audit.get("full_fundamental_raw_file_sha256") == value["fundamental_raw"]["sha256"]
            and isinstance(raw_reports, dict) and len(raw_reports) == 408
            and all(HEX.fullmatch(k) and isinstance(raw, str) and hashlib.sha256(raw.encode()).hexdigest() == k
                and (json.loads(raw).get("symbol"), json.loads(raw).get("date"))
                not in {(a["symbolCode"], ctx["day"]) for a in ctx["claim"]["alerts"]}
                for k, raw in raw_reports.items()), "unverified current claim report leaked into actual member bodies")
    ledger = reference(value["ledger_rows"], pins, limit=256 * 1024 * 1024)
    _ledger_rows(ctx["root"], ledger, audit)
    # This current no-notice check is in addition to the immutable row inventory;
    # later unrelated appends are permitted, current-day delivery is not inferred.
    dbfile = bounded(ctx["root"] / "notification-outbox.sqlite", limit=512 * 1024 * 1024)
    with closing(sqlite3.connect(dbfile.as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("PRAGMA query_only=ON")
        require(db.execute("SELECT COUNT(*) FROM new_a_delivery WHERE json_extract(payload_json, '$.signal_date')=?", (ctx["day"],)).fetchone()[0] == 0
                and db.execute("SELECT COUNT(*) FROM new_a_discord_batch WHERE signal_date=?", (ctx["day"],)).fetchone()[0] == 0,
                "current-day notice appeared after the retained no-notice audit")
    require(completed <= instant(audit["at"]) <= instant(value["recorded_at"]) <= dt.datetime.now(dt.timezone.utc),
            "stage-only independent audit/record order differs")
    return {"kind": "FAILED_PUBLICATION_DATA_HELD_NO_NOTICE", "started_at": RUN, "files": pins}
