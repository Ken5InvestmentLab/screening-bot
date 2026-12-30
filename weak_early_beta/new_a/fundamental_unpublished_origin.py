"""Read-only provenance for a genuine daily held before owner publication.

The original failed/waiting archive remains unchanged. This adapter grants no
authority, creates no research pass and reads no provider. The ordinary backlog
lease verifies the actual predecessor primaries and preserves them during research.
"""
import datetime as dt
from pathlib import Path

from collections import Counter

from .files import encode, file_sha, read
from .detection_output import parse_detection_stdout
from .fundamental_mixed_origin import HEX, SOURCE, _detect, _process, bounded, instant, require

KIND = "ARCHIVED_UNPUBLISHED_WAITING_FUNDAMENTALS"
WAITING = "WAITING_FOR_FUNDAMENTALS"
READINESS = "NEW_A_LOCAL_PUBLICATION_FUNDAMENTALS_V1"


def verify_predecessor_sent(root, descriptor):
    """Allow new delivery rows while preserving every exact prior SENT value."""
    root = Path(root).resolve()
    config = read(root.parents[2] / ".cache/weak_early_beta/daily-runner.config.json")
    runtime = Path(config["runtimeDir"]).resolve()
    require(Path(config["repoPath"]).resolve() == root.parents[2] and runtime.is_relative_to(root.parents[2])
            and isinstance(descriptor, dict) and set(descriptor) == {"path", "sha256"}
            and HEX.fullmatch(descriptor.get("sha256", "")), "original SENT evidence binding differs")
    path = bounded(descriptor["path"], limit=8 * 1024 * 1024)
    require(path.name == "predecessor-sent-rows.json" and path.parent.parent == runtime / "fundamental-backlog"
            and file_sha(path) == descriptor["sha256"], "original SENT evidence path or bytes changed")
    previous = read(path)
    require(isinstance(previous, dict) and set(previous).issubset({"new_a_delivery", "new_a_discord_batch"}),
            "original SENT table inventory differs")
    from .fundamental_backlog import _sent_rows
    actual = _sent_rows(root / "notification-outbox.sqlite")
    for name, old in previous.items():
        require(isinstance(old, dict) and set(old) == {"columns", "rows"}
                and isinstance(old["columns"], list) and isinstance(old["rows"], list)
                and name in actual and actual[name]["columns"] == old["columns"],
                "a previous SENT table or its columns changed")
        retained = Counter(encode(row) for row in old["rows"])
        current = Counter(encode(row) for row in actual[name]["rows"])
        require(not retained - current, "a previous SENT value changed or disappeared")
    return True


def validate_unpublished(repo, runtime, ctx, path, value, pins):
    """Bind only the actual archived detect/claim/readiness/no-delivery boundary."""
    path, runtime = Path(path), Path(runtime)
    started = value.get("startedAt")
    start = instant(started)
    completed = instant(value.get("completedAt"))
    archive = runtime / ("daily-" + started.replace(":", "-").replace(".", "-")) / "result.json"
    snapshot, claim, day = ctx["snapshot"], ctx["claim"], ctx["day"]
    require(path == archive and value.get("identity") == "WEAK_EARLY_CLOUD_DAILY_V1"
            and value.get("ok") is False and value.get("status") == WAITING
            and value.get("date") == value.get("latestSession") == day
            and value.get("dataPublicationComplete") is False and value.get("publicationBlocked") is True
            and value.get("stage") in {"fundamental-publication-readiness", "private-data-publication"}
            and value.get("businessDay") is True and not value.get("error")
            and "error" not in value.get("systemLogEvents", [])
            and start <= instant(claim["analysisStartedAt"]) <= completed <= dt.datetime.now(dt.timezone.utc)
            and type(value.get("selectorRows")) is int and value["selectorRows"] == claim["claimedCount"] > 0,
            "unpublished waiting archive identity, cutoff or completion differs")
    observed = value.get("new_a", {})
    require(observed.get("strategy") == "A_BASE" and observed.get("entry") == "new-a-verified-daily-v1"
            and observed.get("owner_publication_verified") is False
            and observed.get("snapshot_sha256") == snapshot["payload_sha256"]
            and snapshot.get("observation_kind") == "LIVE_OBSERVATION"
            and not any(key in value for key in (
                "memberPublication", "notificationReadiness", "notificationReconciliation", "ownerNotice", "ownerNotices")),
            "unpublished archive contains a published or different observation")
    notice = value.get("notifications", {})
    require(type(notice.get("external_sends")) is int and notice["external_sends"] == 0
            and notice.get("notification_staged") is False
            and not any(notice.get(key) for key in ("signal_notifications", "completion_notifications", "new_discord_messages")),
            "unpublished archive contains a staged or attempted notification")
    readiness = value.get("publicationReadiness", {})
    require(readiness.get("schema") == READINESS and readiness.get("date") == day
            and readiness.get("snapshot_sha256") == snapshot["payload_sha256"]
            and readiness.get("ready") is False and readiness.get("status") == WAITING
            and type(readiness.get("required")) is int and readiness["required"] == claim["claimedCount"]
            and type(readiness.get("verified")) is int and 0 <= readiness["verified"] < claim["claimedCount"]
            and readiness.get("published") is False and type(readiness.get("notifications_sent")) is int
            and readiness["notifications_sent"] == 0,
            "unpublished readiness does not match the original complete claimed batch")
    source = value.get("startCommit")
    preflight = value.get("approvedWorkerPreflight", {})
    require(SOURCE.fullmatch(source or "") and preflight.get("sourceCommit") == source
            and isinstance(preflight.get("versionId"), str) and preflight["versionId"]
            and HEX.fullmatch(preflight.get("buildInputSha256", "")),
            "unpublished original selected-source preflight differs")

    def saved(name, *, raw=False):
        file = bounded(archive.parent / name, empty=raw)
        pins[str(file)] = file_sha(file)
        return file.read_bytes() if raw else read(file)

    matched = []
    for file in sorted(archive.parent.glob("detect-*.stdout")):
        if not file.stem.removeprefix("detect-").isdigit():
            continue
        raw = parse_detection_stdout(saved(file.name, raw=True))
        if raw.get("snapshot_sha256") == snapshot["payload_sha256"]:
            _detect(raw, ctx)
            process = saved(file.stem + ".process.json")
            _process(process, after=start, before=instant(claim["analysisStartedAt"]))
            saved(file.stem + ".stderr", raw=True)
            matched.append(file)
    require(len(matched) == 1, "unpublished original detection evidence is missing or ambiguous")
    prepared = saved("fundamental-claim.stdout")
    require(prepared == {"claimed": claim["claimedCount"], "claimPath": str(ctx["claim_path"]),
                         "reportsPath": str(ctx["claim_path"].parent / "reports.json")},
            "actual fundamental prepare differs from the retained original claim")
    claimed_at = _process(saved("fundamental-claim.process.json"),
                          after=instant(claim["analysisStartedAt"]), before=completed)
    saved("fundamental-claim.stderr", raw=True)
    gate = "new-a-publication-readiness" if value["stage"] == "fundamental-publication-readiness" else "new-a-publish"
    require(saved(gate + ".stdout") == readiness, "actual unpublished readiness output differs")
    _process(saved(gate + ".process.json"), after=claimed_at, before=completed)
    saved(gate + ".stderr", raw=True)
    prohibited = ["new-a-member-publish", "notify-preview", "notify", "notify-reconcile", "owner-notice-host"]
    if gate != "new-a-publish":
        prohibited.append("new-a-publish")
    require(not any((archive.parent / (name + suffix)).exists() for name in prohibited
                    for suffix in (".process.json", ".stdout", ".stderr")),
            "unpublished archive attempted owner/member publication or delivery")
    return {"kind": KIND, "started_at": started, "files": pins, "unpublished": True}
