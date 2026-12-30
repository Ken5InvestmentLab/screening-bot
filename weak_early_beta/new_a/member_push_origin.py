"""Read-only origin check for the first member publication after detection recovery."""

import re
from pathlib import Path

from .member_publisher import _json, _read
from .planned_notice_delivery import JST, _day, _hash, _instant, _require


_UTC = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3}Z")
_INVOCATION = re.compile(
    r"([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2})-([0-9]{2})-([0-9]{2})-([0-9]{3})Z-"
    r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}"
)
# This is deliberately the pre-publication subset of WEAK_EARLY_CLOUD_DAILY_V1.
# A new downstream outcome, even a null one, requires review before delivery.
_DETECTION_FIELDS = {
    "identity", "startedAt", "pid", "ok", "date", "stage", "progressAt", "businessDay",
    "networkPreflight", "startCommit", "fundamentals", "fundamental", "previousSuccessfulDeployment",
    "approvedWorkerPreflight", "systemLogEvents", "systemLogErrors", "new_a", "acquisitionEvidence",
    "preProviderCacheFailure", "error", "failureType", "privateSourceCacheRetained", "completedAt",
}
_DOWNSTREAM = ("new-a-publish", "new-a-member-publish", "notify", "owner-notice", "member-push")


def _utc(value):
    _require(isinstance(value, str) and _UTC.fullmatch(value), "invalid daily runner timestamp")
    return _instant(value)


def _record(path, limit=4096):
    _require(path.resolve() == path, "unexpected detection recovery path")
    raw, text = _read(path, limit)
    value = _json(text)
    _require(isinstance(value, dict), "invalid detection recovery evidence")
    return raw, value


def _check_invocation(runtime, result):
    pid = result.get("pid")
    _require(type(pid) is int and 0 < pid < 2**53, "missing runner process identity")
    folder = runtime / ("daily-" + result["startedAt"].replace(":", "-").replace(".", "-"))
    invoked = _record(folder / "invoked.json")[1]
    expected = {"identity": "CLOUD_RUNNER_INVOKED_V1", "startedAt": result["startedAt"],
                "pid": pid, "date": result["date"], "ok": False}
    if "originalRunId" in result:
        expected["originalRunId"] = result["originalRunId"]
    _require(invoked == expected and invoked["ok"] is False and type(invoked["pid"]) is int,
             "daily invocation differs from detection recovery")
    return folder


def verify_resume(runtime, terminal):
    """Allow only a same-session initial failure followed by its reserved retry."""
    if "originalRunId" not in terminal:
        return
    runtime = Path(runtime)
    origin = terminal["originalRunId"]
    start, resumed = _utc(origin), _utc(terminal.get("startedAt"))
    day = _day(terminal.get("date"))
    _require(start.astimezone(JST).date() == day == resumed.astimezone(JST).date()
             and start < resumed <= _utc(terminal.get("completedAt"))
             and terminal.get("identity") == "WEAK_EARLY_CLOUD_DAILY_V1"
             and terminal.get("businessDay") is True and terminal.get("ok") is True
             and terminal.get("latestSession") == terminal["date"] and terminal.get("stage") == "notification"
             and not {"delayedClaim", "delayedRecovery", "observationKind", "nativeAdmissionContinuation",
                      "preflightReconciliation", "skippedAlreadyCompleted", "skippedAlreadyPublished",
                      "skipped", "publicationBlocked", "status"} & terminal.keys(),
             "ordinary completed detection recovery required")
    _check_invocation(runtime, terminal)
    key = re.sub("[^0-9TZ-]", "", origin)
    claim = _record(runtime / f"recovery-{key}.json")[1]
    invocation = claim.get("invocation")
    matched = isinstance(invocation, str) and _INVOCATION.fullmatch(invocation)
    _require(matched and claim.get("priorStartedAt") == origin, "wrong detection recovery reservation")
    claimed = _utc(matched.expand(r"\1:\2:\3.\4Z"))
    raw, prior = _record(runtime / f"recovery-input-{key}.json", 4 * 1024 * 1024)
    _require(prior.keys() <= _DETECTION_FIELDS and prior.get("identity") == terminal["identity"]
             and prior.get("date") == terminal["date"] and prior.get("startedAt") == origin
             and start <= _utc(prior.get("completedAt")) <= claimed <= resumed
             and prior.get("businessDay") is True and prior.get("ok") is False
             and prior.get("stage") == "detection" and prior.get("privateSourceCacheRetained") is True
             and prior.get("new_a") == {"strategy": "A_BASE", "entry": "new-a-verified-daily-v1",
                                        "owner_publication_verified": False}
             and prior["new_a"]["owner_publication_verified"] is False
             and prior.get("fundamentals") == [] and isinstance(prior.get("fundamental"), dict)
             and prior["fundamental"].get("status") in ("NOT_REQUESTED", "HELD")
             and all(type(prior["fundamental"].get(k)) is int and prior["fundamental"][k] == 0
                     for k in ("imported", "posted")), "unpublished detection failure required")
    for key in ("systemLogEvents", "systemLogErrors"):
        events = prior.get(key, [])
        _require(isinstance(events, list) and all(event in ("started", "error") for event in events),
                 "downstream event recorded before detection recovery")
    original = _check_invocation(runtime, prior)
    _require(_record(original / "result.json", 4 * 1024 * 1024)[0] == raw
             and not any(path.name.lower().startswith(_DOWNSTREAM) for path in original.iterdir()),
             "original detection receipt changed or delivery may have started")
    expected = {"invocation": invocation, "priorStartedAt": origin}
    if "preProviderCacheFailure" in prior:
        proof = prior["preProviderCacheFailure"]
        _require(isinstance(proof, dict) and proof.get("schema") == "CLOUD_ORDINARY_PRE_PROVIDER_FAILURE_V1"
                 and all(_hash(proof.get(k)) for k in ("sourceSha256", "childReceiptSha256", "stderrSha256"))
                 and terminal.get("preProviderRecovery") == proof and "recoveryCache" not in terminal,
                 "pre-provider recovery proof differs")
        expected["preProviderSourceSha256"] = proof["sourceSha256"]
    else:
        cache = terminal.get("recoveryCache")
        _require(isinstance(cache, dict) and cache.get("date") == terminal["date"]
                 and _hash(cache.get("sha256")) and "preProviderRecovery" not in terminal,
                 "verified detection cache required")
    _require(claim == expected, "unexpected detection recovery reservation")
