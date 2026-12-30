"""Strict provenance for a scheduled run completed by normal publication CLIs.

These read-only adapters establish where a retained claim came from. They never
authorize recovery, make a failed daily successful, or provide a research pass.
Current activation, primaries, arbitration and the full research validator remain
the responsibility of fundamental_backlog's normal begin/verify/finish path.
"""
from collections import Counter
from contextlib import closing
import datetime as dt
import hashlib
import json
from pathlib import Path
import re
import sqlite3

from .files import digest, file_sha, private_root, read
from .detection_output import parse_detection_stdout

MIXED = "CLOUD_SCHEDULED_NORMAL_PUBLICATION_COMPLETION_V1"
WAITING = "WAITING_FOR_FUNDAMENTALS"
AUDITS = {"CLOUD_20261203_DATA_NOTIFICATION_RECOVERY_INDEPENDENT_AUDIT_V1",
          "CLOUD_DATA_NOTIFICATION_RECOVERY_INDEPENDENT_AUDIT_V1"}
LEDGER = "CLOUD_RETAINED_ORIGIN_LEDGER_ROWS_V1"
PIPELINE = ("events", "symbol_days", "observed_quotes", "runs")
SENT = ("new_a_delivery", "new_a_discord_batch")
HEX = re.compile(r"[a-f0-9]{64}")
SOURCE = re.compile(r"[a-f0-9]{40}")


def require(ok, message):
    if not ok:
        raise ValueError("Retained mixed origin: " + message)


def instant(value):
    require(isinstance(value, str), "timestamp type differs")
    result = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    require(result.tzinfo is not None, "timestamp has no timezone")
    return result


def bounded(path, *, empty=False, limit=32 * 1024 * 1024):
    path = Path(path)
    require(path.is_absolute() and path.resolve() == path and not path.is_symlink()
            and path.is_file() and (0 if empty else 1) <= path.stat().st_size <= limit,
            "evidence is not an exact bounded regular file")
    return path


def reference(ref, pins, *, expected=None, raw=False, limit=32 * 1024 * 1024):
    require(isinstance(ref, dict) and set(ref) == {"path", "sha256"}
            and HEX.fullmatch(ref.get("sha256", "")), "evidence reference differs")
    path = bounded(ref["path"], empty=raw, limit=limit)
    require((expected is None or path == expected) and file_sha(path) == ref["sha256"],
            "evidence path or bytes changed")
    result = path.read_bytes() if raw else read(path)
    require(file_sha(path) == ref["sha256"], "evidence changed while reading")
    pins[str(path)] = ref["sha256"]
    return result


def _held(value):
    require(value.get("status") == "HELD" and type(value.get("imported")) is int
            and type(value.get("posted")) is int and value["imported"] == value["posted"] == 0,
            "research was not genuinely held without import/post")


def _detect(value, ctx):
    require(value.get("identity") == "NEW_A_CLOUD_DAILY_V1" and value.get("strategy") == "A_BASE"
            and value.get("latest_session") == ctx["day"] and value.get("detection_executed") is True
            and value.get("dry_run") is False
            and value.get("source_sha256") == ctx["snapshot"]["source_sha256"]
            and value.get("snapshot_sha256") == ctx["snapshot"]["payload_sha256"]
            and Path(value.get("snapshot_file", "")) == ctx["snapshot_file"]
            and type(value.get("selector_rows_latest")) is int
            and value["selector_rows_latest"] == ctx["claim"]["claimedCount"],
            "scheduled detection differs from original claim/snapshot")


def _process(process, *, after=None, before=None):
    require(process.get("identity") == "CLOUD_CHILD_PROCESS_V1" and process.get("status") == "exited"
            and type(process.get("code")) is int and process["code"] == 0
            and type(process.get("pid")) is int and process["pid"] > 0,
            "child process did not complete successfully")
    at = instant(process["completedAt"])
    require((after is None or at >= after) and (before is None or at <= before),
            "child process completion order differs")
    return at


def _publication(owner, member, ctx, worker):
    require(owner.get("schema") == "NEW_A_PRIVATE_PUBLICATION_RECEIPT_V1"
            and owner.get("published") is True and owner.get("active_readback_verified") is True
            and owner.get("existing_owner_gate_verified") is True
            and owner.get("local_d1_emulation") is False and owner.get("notifications_sent") == 0
            and owner.get("as_of") == ctx["day"]
            and owner.get("snapshot_sha256") == ctx["snapshot"]["payload_sha256"]
            and HEX.fullmatch(owner.get("manifest_sha256", ""))
            and HEX.fullmatch(owner.get("source_version", ""))
            and type(owner.get("revision")) is int and owner["revision"] > 0,
            "owner publication was not verified")
    ready = {key: owner[key] for key in ("dataset_id", "revision", "as_of", "source_version")}
    ready["status"] = "READY"
    require(member.get("schema") == "NEW_A_MEMBER_PUBLICATION_V1"
            and member.get("published") is True and member.get("active_readback_verified") is True
            and member.get("source") == ready and member.get("worker_version_id") == worker
            and HEX.fullmatch(member.get("projection_sha256", ""))
            and type(member.get("parts")) is int and member["parts"] > 0,
            "member publication is unresolved or a different generation")
    return ready


def _release(value, source):
    require(value.get("schema") == "NEW_A_ORDINARY_RUNTIME_RELEASE_V1"
            and value.get("source_commit") == source and SOURCE.fullmatch(source or "")
            and value.get("worker") == "tentei-kyokuchi-cloud"
            and value.get("database") == "tentei-cloud-settings"
            and isinstance(value.get("version_id"), str) and value["version_id"]
            and all(HEX.fullmatch(value.get(k, "")) for k in
                    ("activation_sha256", "build_input_sha256", "policy_sha256"))
            and type(value.get("ci_run_id")) is int and value["ci_run_id"] > 0
            and isinstance(value.get("tag"), str) and value["tag"].startswith("cloud-deploy-"),
            "historical ordinary source release differs")


def _ledger_rows(root, value, audit):
    """Compare actual old typed rows, allowing later appends but no old rewrites.

    The host row inventory must reproduce the audit's complete table hash first.
    No historical aggregate hash is relabelled as a freshly observed row set.
    """
    require(value.get("schema") == LEDGER and value.get("as_of") == audit["ready"]["as_of"]
            and set(value.get("pipeline", {})) == set(PIPELINE)
            and set(value.get("outbox", {})) == set(SENT), "ledger evidence inventory differs")
    for name, tables, filename in (("pipeline", PIPELINE, "daily-live.sqlite"),
                                   ("outbox", SENT, "notification-outbox.sqlite")):
        # The live ledger is larger than an individual JSON evidence artifact;
        # it is opened by SQLite read-only, not loaded as an unbounded byte blob.
        path = bounded(root / filename, limit=512 * 1024 * 1024)
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            db.execute("PRAGMA query_only=ON")
            db.execute("BEGIN")
            for table in tables:
                prior = value[name][table]
                require(set(prior) == {"columns", "rows"} and isinstance(prior["rows"], list),
                        "typed row evidence differs")
                q = lambda x: '"' + x.replace('"', '""') + '"'
                columns = [row[1] for row in db.execute("PRAGMA table_info(" + q(table) + ")")]
                rows = db.execute("SELECT * FROM " + q(table) + " ORDER BY " + ",".join(map(q, columns))).fetchall()
                observed = audit[name][table]
                require(prior["columns"] == columns == observed["columns"]
                        and len(prior["rows"]) == observed["rows"]
                        and digest(prior["rows"]) == observed["sha256"],
                        "old row evidence does not reproduce the independent audit")
                old = Counter(json.dumps(row, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
                              for row in prior["rows"])
                current = Counter(json.dumps(row, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
                                  for row in rows)
                require(not old - current, "old decisions or SENT rows changed")


def validate_mixed(repo, runtime, ctx, path, value, pins):
    """Check an explicitly pinned, historically failed scheduled run, read-only."""
    day, claim, snap = ctx["day"], ctx["claim"], ctx["snapshot"]
    require(value.get("schema") == MIXED and value.get("date") == day
            and value.get("analysis_complete") is False and value.get("overall_task_complete") is False
            and value.get("analysis_status") == "HELD"
            and value.get("original_scheduled_run_unchanged") is True
            and value.get("new_run_or_retry_authorization") is False
            and value.get("claim_sha256") == file_sha(ctx["claim_path"])
            and value.get("analysis_cutoff") == claim["analysisStartedAt"]
            and value.get("snapshot_sha256") == snap["payload_sha256"], "mixed completion contract differs")
    start = value["original_run_id"]
    started = instant(start)
    archive = Path(runtime) / ("daily-" + start.replace(":", "-").replace(".", "-")) / "result.json"
    failed = reference(value["original_failed"], pins, expected=archive)
    failed_sha = value["original_failed"]["sha256"]
    require(failed.get("identity") == "WEAK_EARLY_CLOUD_DAILY_V1" and failed.get("ok") is False
            and failed.get("startedAt") == start and failed.get("date") == day
            and failed.get("latestSession") == day and failed.get("stage") == "code-only-pre-deploy"
            and failed.get("error") == "New A refuses any generated commit; reconcile local changes"
            and failed.get("businessDay") is True and failed.get("selectorRows") == claim["claimedCount"]
            and failed.get("new_a", {}).get("strategy") == "A_BASE"
            and failed["new_a"].get("owner_publication_verified") is False
            and not any(k in failed for k in ("notifications", "memberPublication", "notificationReconciliation")),
            "scheduled failure is outside the supported post-detection boundary")
    _held(failed.get("fundamental", {}))
    require(failed["fundamental"].get("claimRetained") is True
            and started <= instant(claim["analysisStartedAt"]) <= instant(failed["completedAt"]),
            "claim was not retained at the scheduled cutoff")
    inventory = value["artifacts"]
    require(isinstance(inventory, dict), "normal phase artifact inventory is missing")
    used = set()

    def artifact(name, *, base=path.parent, raw=False):
        used.add(name)
        require(name in inventory, "required actual artifact is missing: " + name)
        return reference(inventory[name], pins, expected=base / name, raw=raw)

    detect = parse_detection_stdout(artifact("detect-1.stdout", base=archive.parent, raw=True))
    _detect(detect, ctx)
    _process(artifact("detect-1.process.json", base=archive.parent), after=started,
             before=instant(claim["analysisStartedAt"]))
    artifact("detect-1.stderr", base=archive.parent, raw=True)
    source, phases, release, previous = failed.get("startCommit"), {}, None, instant(failed["completedAt"])
    for phase in ("owner", "member", "notify"):
        prefix = "publication-" + phase
        invocation = artifact(prefix + ".invoked.json")
        result = artifact(prefix + ".result.json")
        require(invocation.get("schema") == "CLOUD_RETAINED_DAY_PUBLICATION_INVOCATION_V1"
                and invocation.get("phase") == phase and invocation.get("date") == day
                and invocation.get("source") == source and invocation.get("original_failure_sha256") == failed_sha
                and type(invocation.get("pid")) is int and invocation["pid"] > 0
                and result.get("schema") == "CLOUD_RETAINED_DAY_PUBLICATION_RESULT_V1"
                and result.get("phase") == phase and result.get("date") == day
                and result.get("ok") is True and result.get("original_failure_preserved") is True,
                "normal publication invocation/result differs")
        entered, ended = instant(invocation["at"]), instant(result["at"])
        require(previous <= entered <= ended <= dt.datetime.now(dt.timezone.utc), "normal phase order differs")
        ordinary = artifact(prefix + "-ordinary-inspection.stdout")
        _release(ordinary, source)
        require(release is None or ordinary == release, "normal phases mix accepted sources")
        release = ordinary
        _process(artifact(prefix + "-ordinary-inspection.process.json"), after=entered, before=ended)
        artifact(prefix + "-ordinary-inspection.stderr", raw=True)
        approved = artifact(prefix + ".approved-worker.json")
        live = approved.get("live", {})
        require(approved.get("release") == release and live.get("sourceCommit") == source
                and live.get("versionId") == release["version_id"]
                and live.get("buildInputSha256") == release["build_input_sha256"]
                and entered <= instant(live["observedAt"]) <= ended, "normal phase Worker observation differs")
        if phase != "notify":
            require(artifact(prefix + "-cli.stdout") == result["result"], "normal CLI stdout/result differ")
            _process(artifact(prefix + "-cli.process.json"), after=entered, before=ended)
            artifact(prefix + "-cli.stderr", raw=True)
        phases[phase], previous = result["result"], ended
    ready = _publication(phases["owner"], phases["member"], ctx, release["version_id"])
    require(value.get("source") == ready, "mixed completion READY differs")
    preflight = failed.get("approvedWorkerPreflight", {})
    require(preflight.get("sourceCommit") == source and preflight.get("versionId") == release["version_id"]
            and preflight.get("buildInputSha256") == release["build_input_sha256"],
            "original scheduled source and normal source differ")
    notices = phases["notify"]
    require(set(notices) == {"preview", "notifications", "remaining"}, "notification phases differ")
    for name, suffix, dry, signals, summaries, sends, pending in (
            ("preview", "preview", True, claim["claimedCount"], 1, 0, 1),
            ("notifications", "send", False, claim["claimedCount"], 1, 1, 0),
            ("remaining", "reconcile", True, 0, 0, 0, 0)):
        notice = notices[name]
        require(notice.get("date") == day and notice.get("strategy") == "A_BASE"
                and notice.get("source_sha256") == snap["source_sha256"]
                and notice.get("snapshot_sha256") == snap["payload_sha256"]
                and notice.get("dry_run") is dry and notice.get("old_ledger_written") is False
                and all(type(notice.get(k)) is int and notice[k] == v for k, v in
                        (("signal_notifications", signals), ("completion_notifications", summaries),
                         ("external_sends", sends), ("pending_discord_messages", pending))),
                "normal notification is unsent, unknown or a different snapshot")
        prefix = "publication-notify-" + suffix
        require(artifact(prefix + ".stdout") == notice, "notification stdout/result differ")
        _process(artifact(prefix + ".process.json"), before=previous)
        artifact(prefix + ".stderr", raw=True)
        receipt = "publication-notify-" + ("sent" if name == "notifications" else suffix) + ".receipt.json"
        require(artifact(receipt) == notice, "notification saved receipt differs")
    require(set(inventory) == used, "unknown or missing normal publication artifacts")
    audit = reference(value["independent_final"], pins)
    _audit(ctx, value, audit, phases, release, failed_sha, previous, pins)
    primary = reference(value["primary_manifests"], pins)
    raw_reports = reference(value["fundamental_raw"], pins)
    require(value["primary_manifests"]["sha256"] == audit.get("primary_manifests_file_sha256")
            and value["fundamental_raw"]["sha256"] == audit.get("full_fundamental_raw_file_sha256"),
            "independent primary/full-report originals changed")
    owner_row, member_row = primary.get("owner", {}), primary.get("member", {})
    owner_json = owner_row.get("manifest_json", "")
    member_json = member_row.get("json", "")
    require(owner_row.get("dataset_id") == ready["dataset_id"] and owner_row.get("status") == "READY"
            and owner_row.get("revision") == ready["revision"]
            and owner_row.get("source_version") == ready["source_version"]
            and hashlib.sha256(owner_json.encode("utf-8")).hexdigest()
            == owner_row.get("manifest_sha256") == phases["owner"]["manifest_sha256"]
            and json.loads(owner_json).get("as_of") == day
            and json.loads(owner_json).get("daily_snapshot_sha256") == snap["payload_sha256"]
            and hashlib.sha256(member_json.encode("utf-8")).hexdigest()
            == member_row.get("digest") == phases["member"]["projection_sha256"]
            and json.loads(member_json).get("source") == ready,
            "independent primary manifest bytes/identity differ")
    require(isinstance(raw_reports, dict) and len(raw_reports) == audit.get("fundamentals")
            and all(HEX.fullmatch(sha) and isinstance(raw, str)
                    and hashlib.sha256(raw.encode("utf-8")).hexdigest() == sha
                    and (json.loads(raw).get("symbol"), json.loads(raw).get("date"))
                    not in {(a["symbolCode"], day) for a in claim["alerts"]}
                    for sha, raw in raw_reports.items()), "held report leaked into published research")
    ledger = reference(value["ledger_rows"], pins, limit=256 * 1024 * 1024)
    _ledger_rows(private_root(Path(repo).resolve()), ledger, audit)
    require(previous <= instant(audit["at"]) <= instant(value["recorded_at"])
            <= dt.datetime.now(dt.timezone.utc), "mixed audit/record time differs")
    return {"kind": "SCHEDULED_NORMAL_PUBLICATION_COMPLETION", "started_at": start, "files": pins}


def _audit(ctx, value, audit, phases, release, failed_sha, completed, pins):
    ready = value["source"]
    require(audit.get("schema") in AUDITS and audit.get("ok") is True
            and audit.get("overall_task_complete") is False and audit.get("analysis_complete") is False
            and audit.get("ready") == ready and audit.get("release") == release
            and audit.get("snapshot_sha256") == ctx["snapshot"]["payload_sha256"]
            and audit.get("original_daily_failed_sha256") == failed_sha
            and audit.get("held_claim_original_sha256") == file_sha(ctx["claim_path"])
            and type(audit.get("held_claims")) is int and audit["held_claims"] >= 1
            and audit.get("old_393_full_raw_unchanged" if audit.get("schema") ==
                          "CLOUD_20261203_DATA_NOTIFICATION_RECOVERY_INDEPENDENT_AUDIT_V1"
                          else "prior_fundamental_raw_unchanged") is True
            and audit.get("unverified_7988_not_published" if audit.get("schema") ==
                          "CLOUD_20261203_DATA_NOTIFICATION_RECOVERY_INDEPENDENT_AUDIT_V1"
                          else "unverified_claim_reports_not_published") is True
            and audit.get("D1_writes") == audit.get("new_research_or_analysis_or_POST_or_PATCH_calls") == 0,
            "independent audit is unverified or makes a false completion claim")
    expected = {p: value["artifacts"]["publication-" + p + ".result.json"]["sha256"]
                for p in ("owner", "member", "notify")}
    require(audit.get("normal_recovery_result_files") == expected, "independent audit phase hashes differ")
    deployment, policy, member = audit.get("deployment", {}), audit.get("policy", {}), audit.get("member", {})
    require(deployment.get("schema") == "NEW_A_HOST_VERIFIED_DEPLOYMENT_V1"
            and deployment.get("source_commit") == release["source_commit"]
            and deployment.get("version_id") == release["version_id"]
            and deployment.get("build_input_sha256") == release["build_input_sha256"]
            and deployment.get("policy_sha256") == release["policy_sha256"]
            and deployment.get("ci_run_id") == release["ci_run_id"]
            and deployment.get("deployment_succeeded") is True
            and deployment.get("live_traffic_percent") == 100
            and HEX.fullmatch(deployment.get("raw_receipt_sha256", ""))
            and deployment.get("active_owner_sha256") == audit.get("owner_active_sha256")
            and HEX.fullmatch(audit.get("owner_active_sha256", ""))
            and policy.get("mode") == "enabled" and policy.get("source_commit") == release["source_commit"]
            and policy.get("worker_version_id") == release["version_id"]
            and HEX.fullmatch(policy.get("row_sha256", ""))
            and json.loads(member.get("identity", "null")) == ready
            and member.get("digest") == phases["member"]["projection_sha256"], "independent primary source differs")
    prefix = audit.get("immutable_pipeline_prefix", {})
    require(set(prefix) == set(PIPELINE) and all(type(r.get("old_typed_rows_missing_or_changed")) is int
            and r["old_typed_rows_missing_or_changed"] == 0 for r in prefix.values()), "old decisions changed")
    notice = audit.get("notifications", {})
    require(notice.get("past_resends") == notice.get("new_POST_or_PATCH_calls") == 0
            and notice.get("physical_sent") == 1 and len(notice.get("messages", [])) == 1,
            "independent original delivery is unresolved")
    message = notice["messages"][0]
    raw = reference(value["discord_message"], pins)
    batch = reference(value["discord_batch"], pins)
    require(message.get("method") == "GET" and message.get("status_code") == 200
            and message.get("exact_existing_message") is True and message.get("analysis_HELD_separate") is True
            and message.get("raw_response_sha256") == value["discord_message"]["sha256"]
            and message.get("saved_batch_sha256") == value["discord_batch"]["sha256"]
            and raw.get("id") == message.get("message_id") and re.fullmatch(r"[0-9]{16,22}", raw.get("id", ""))
            and batch.get("batch_id") == message.get("batch_id")
            and batch.get("signal_date") == ctx["day"]
            and batch.get("snapshot_sha256") == ctx["snapshot"]["payload_sha256"]
            and batch.get("source_sha256") == ctx["snapshot"]["source_sha256"]
            and raw.get("content", "") == batch.get("payload", {}).get("content", ""),
            "actual Discord GET/body does not match retained initial batch")
    # Discord adds harmless fields to embeds/components. Compare every original
    # authored field recursively; never discard or replace an authored value.
    def authored(expected, actual):
        if isinstance(expected, dict):
            return isinstance(actual, dict) and all(k in actual and authored(v, actual[k]) for k, v in expected.items())
        if isinstance(expected, list):
            return isinstance(actual, list) and len(expected) == len(actual) and all(map(lambda pair: authored(*pair), zip(expected, actual)))
        return type(expected) is type(actual) and expected == actual
    require(authored(batch["payload"].get("embeds", []), raw.get("embeds", []))
            and authored(batch["payload"].get("components", []), raw.get("components", [])),
            "Discord authored content changed")
    require(completed <= instant(message["observed_at"]) <= instant(audit["at"]), "Discord GET timing differs")


def validate_waiting(repo, runtime, ctx, path, value, pins):
    """A genuine standard terminal with data published and no notification attempt."""
    start = value["startedAt"]
    archive = Path(runtime) / ("daily-" + start.replace(":", "-").replace(".", "-")) / "result.json"
    require(path == archive and value.get("identity") == "WEAK_EARLY_CLOUD_DAILY_V1"
            and value.get("status") == WAITING and value.get("ok") is False
            and value.get("date") == ctx["day"] and value.get("latestSession") == ctx["day"]
            and value.get("dataPublicationComplete") is True and value.get("stage") == "notification"
            and not value.get("error") and "error" not in value.get("systemLogEvents", [])
            and not any(k in value for k in ("ownerNotice", "notificationReconciliation"))
            and value.get("selectorRows") == ctx["claim"]["claimedCount"], "waiting archive boundary differs")
    _held(value.get("fundamental", {}))
    source = value.get("startCommit")
    preflight = value.get("approvedWorkerPreflight", {})
    require(SOURCE.fullmatch(source or "") and preflight.get("sourceCommit") == source
            and isinstance(preflight.get("versionId"), str) and preflight["versionId"]
            and HEX.fullmatch(preflight.get("buildInputSha256", ""))
            and value["fundamental"].get("claimRetained") is True
            and instant(start) <= instant(ctx["claim"]["analysisStartedAt"]) <= instant(value["completedAt"])
            <= dt.datetime.now(dt.timezone.utc), "waiting cutoff/completion differs")
    run_dir = path.parent
    def saved(name, *, raw=False):
        file = bounded(run_dir / name)
        pins[str(file)] = file_sha(file)
        return file.read_bytes() if raw else read(file)
    detect = parse_detection_stdout(saved("detect-1.stdout", raw=True))
    _detect(detect, ctx)
    _process(saved("detect-1.process.json"), after=instant(start), before=instant(ctx["claim"]["analysisStartedAt"]))
    owner_at = _process(saved("new-a-publish.process.json"), after=instant(ctx["claim"]["analysisStartedAt"]),
                        before=instant(value["completedAt"]))
    owner = saved("new-a-publish.stdout")
    member_at = _process(saved("new-a-member-publish.process.json"), after=owner_at,
                         before=instant(value["completedAt"]))
    member = saved("new-a-member-publish.stdout")
    require(member == value.get("memberPublication"), "waiting member readback differs")
    worker = preflight["versionId"]
    _publication(owner, member, ctx, worker)
    require(value.get("new_a", {}).get("owner_publication_verified") is True
            and value["new_a"].get("snapshot_sha256") == ctx["snapshot"]["payload_sha256"]
            and value["new_a"].get("source_version") == owner["source_version"], "waiting owner readback differs")
    readiness, notice = value.get("notificationReadiness", {}), value.get("notifications", {})
    require(readiness.get("schema") == "NEW_A_NOTIFICATION_FUNDAMENTALS_V1"
            and readiness.get("date") == ctx["day"] and readiness.get("ready") is False
            and readiness.get("status") == WAITING and readiness.get("required") == ctx["claim"]["claimedCount"]
            and type(readiness.get("verified")) is int and 0 <= readiness["verified"] <= readiness["required"]
            and type(readiness.get("publication_verified")) is int
            and 0 <= readiness["publication_verified"] < readiness["required"]
            and notice.get("status") == WAITING and notice.get("notification_staged") is False
            and notice.get("existing_outbox_checked") is False
            and notice.get("pending_discord_messages") is None
            and notice.get("fundamental_readiness") == readiness
            and all(type(notice.get(k)) is int and notice[k] == 0 for k in
                    ("signal_notifications", "completion_notifications", "external_sends", "new_discord_messages"))
            and notice.get("date") == ctx["day"] and notice.get("snapshot_sha256") == ctx["snapshot"]["payload_sha256"],
            "waiting notification was staged, attempted or unknown")
    # The sole normal notify operation was the held preview, never its send entry.
    preview = saved("notify-preview.stdout")
    require(preview.get("dry_run") is True and notice.get("dry_run") is False
            and {**preview, "dry_run": False} == notice and value.get("notificationPreview") == preview,
            "waiting preview/result differ")
    _process(saved("notify-preview.process.json"), after=member_at, before=instant(value["completedAt"]))
    require(not any((run_dir / (name + suffix)).exists() for name in ("notify", "notify-reconcile")
                    for suffix in (".process.json", ".stdout", ".stderr")), "waiting archive has a send/reconcile attempt")
    return {"kind": "ARCHIVED_PUBLISHED_WAITING_FUNDAMENTALS", "started_at": start, "files": pins}
