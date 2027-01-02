"""One-shot, post-publication member notifications. Only D1 and the Worker see devices."""

import argparse
from datetime import datetime, time
from contextlib import closing
import hashlib
import http.client
import re
import secrets
from pathlib import Path

from ..bank_calendar import add_bank_business_days, is_bank_business_day
from .files import atomic_write, encode, file_sha, private_root, read
from .member_publication import _verified_release, current_owner_input, ready_identity
from .member_publisher import _identity, _json, _read, read_member_marker
from .operational_admission import observe_normal_response
from .owner_notice_producer import _terminal_result
from .planned_notice_delivery import JST, _clock, _day, _hash, _instant, _require
from .publisher import WranglerD1, hash_text

_HOST = "tentei-kyokuchi-cloud.ipo-ken5-5489.workers.dev"
_LEVELS = ("defensive", "medium", "return_priority")
# entry_ex is the ex-date subset of entry. The four notification preferences stay unchanged.
# rights counts positions on their last cum-rights trading day.
_COUNT_KEYS = {"entry", "entry_ex", "exit", "rights", "earnings"}
_OUTCOMES = ("accepted", "suppressed", "rejected", "expired", "unknown")
_PLAN = "latest-member-notice-plan.json"


def _validate_plan(plan, source):
    _require(set(plan) == {"source", "for_date", "plans"}
             and _identity(plan["source"]) == _identity(source), "notice source differs")
    today = _day(source["as_of"])
    _require(is_bank_business_day(today) and _day(plan["for_date"]) == add_bank_business_days(today, 1),
             "next trading session not confirmed")
    plans = plan["plans"]
    _require(isinstance(plans, dict) and set(plans) == {
        f"{level}:{mask}" for level in _LEVELS for mask in range(4)
    }, "incomplete member notice plan")
    for counts in plans.values():
        _require(isinstance(counts, dict) and set(counts) == _COUNT_KEYS
                 and all(type(n) is int and 0 <= n <= 1000 for n in counts.values())
                 and counts["entry_ex"] <= counts["entry"],
                 "member notice counts unavailable")


def retain_plan(root, directory, source, projection_sha256, release):
    """Pin one complete set of counts in the private publication, never public assets."""
    plan = {"source": source, "plans": {}}
    for mask in range(4):
        path = directory / str(mask) / "notice-counts.json"
        _require(path.resolve(strict=True) == path, "unexpected notice plan path")
        item = _json(_read(path, 8192)[1])
        _require(set(item) == {"source", "filter", "for_date", "levels"}
                 and type(item["filter"]) is int and item["filter"] == mask
                 and _identity(item["source"]) == _identity(source)
                 and set(item["levels"]) == set(_LEVELS)
                 and plan.setdefault("for_date", item["for_date"]) == item["for_date"],
                 "member notice builds differ")
        for level in _LEVELS:
            plan["plans"][f"{level}:{mask}"] = item["levels"][level]
    _validate_plan(plan, source)
    document = {
        "plan": plan, "projection_sha256": projection_sha256,
        "source_commit": release["source_commit"], "worker_version": release["version_id"],
    }
    atomic_write(root / _PLAN, document)
    raw, text = _read(root / _PLAN, 16384)
    _require(text.rstrip("\r\n") == encode(document), "notice plan changed during publication")
    return hashlib.sha256(raw).hexdigest()


def _post(token):
    """No redirects, proxy environment, login cookie, query string, logging or retries."""
    _require(_hash(token), "invalid notification handoff")
    client = http.client.HTTPSConnection(_HOST, port=443, timeout=60)
    try:
        client.request("POST", "/cloud-app/notify-dispatch",
                       body=encode({"token": token}).encode("ascii"),
                       headers={"Content-Type": "application/json", "Accept": "application/json"})
        response = client.getresponse()
        _require(response.status == 200 and response.headers.get_content_type() == "application/json",
                 "dispatch unavailable")
        body = response.read(1025)
        _require(0 < len(body) <= 1024, "invalid dispatch receipt")
        return _json(body.decode("utf-8"))
    finally:
        client.close()


# The device list is assembled in D1. No endpoint, ciphertext, subject, device
# identifier, hash of a device, or setting ever crosses the host boundary.
_PROVEN = """g.phase='paid' AND t.singleton=1 AND t.status='accepted'
  AND t.accepted_at_ms BETWEEN t.reserved_at_ms AND g.updated_at_ms
  AND t.clicked_at_ms BETWEEN t.reserved_at_ms AND g.updated_at_ms
  AND t.display_failed_at_ms IS NULL"""
_ELIGIBLE = """FROM new_a_push_devices d
  WHERE d.enabled=1 AND d.revoked_at_ms IS NULL AND d.enrolled_at_ms<=? AND d.updated_at_ms<=?
    AND (d.expires_at_ms IS NULL OR d.expires_at_ms>?)
    AND NOT EXISTS (SELECT 1 FROM new_a_push_deliveries x
                    WHERE x.device_hash=d.device_hash AND x.as_of=?)"""
_PRIOR = "(SELECT COUNT(*) FROM new_a_push_batches WHERE json_extract(plan_json,'$.source.as_of')=?)"
_GATE = f"""EXISTS (SELECT 1 FROM new_a_push_gate g JOIN new_a_push_test t ON t.singleton=1
    WHERE g.singleton=1 AND g.revision=? AND {_PROVEN})"""
_START = f"""SELECT g.phase,g.revision,CASE WHEN {_PROVEN} THEN 1 ELSE 0 END AS proven,
    {_PRIOR} AS prior,(SELECT COUNT(*) {_ELIGIBLE}) AS remaining
    FROM new_a_push_gate g LEFT JOIN new_a_push_test t ON t.singleton=1 WHERE g.singleton=1"""
_ISSUE = f"""INSERT INTO new_a_push_batches
    (token_hash,created_at_ms,expires_at_ms,worker_version,source_commit,gate_revision,plan_json,devices_json)
    SELECT ?,?,?,?,?,?,?,json_group_array(json_object('device_hash',device_hash,'revision',revision))
    FROM (SELECT d.device_hash,d.revision {_ELIGIBLE} ORDER BY d.device_hash LIMIT 3)
    HAVING COUNT(*)>0 AND {_GATE} AND {_PRIOR}=?"""
_READBACK = f"""SELECT json_array_length(devices_json) AS devices FROM new_a_push_batches
    WHERE token_hash=? AND created_at_ms=? AND expires_at_ms=? AND worker_version=? AND source_commit=?
      AND gate_revision=? AND plan_json=? AND used_at_ms IS NULL AND {_GATE}"""
_TALLIES = ",".join(f"SUM(CASE WHEN d.status='{key}' THEN 1 ELSE 0 END) AS {key}" for key in _OUTCOMES)
_CONFIRM = f"""SELECT {_TALLIES}, COUNT(*) AS matched,
    (SELECT COUNT(*) FROM new_a_push_deliveries x WHERE x.token_hash=b.token_hash) AS total,
    (SELECT COUNT(*) {_ELIGIBLE}) AS remaining
    FROM new_a_push_batches b JOIN new_a_push_deliveries d ON d.token_hash=b.token_hash
    JOIN json_each(b.devices_json) e ON d.device_hash=json_extract(e.value,'$.device_hash')
       AND d.device_revision=json_extract(e.value,'$.revision')
    WHERE b.token_hash=? AND d.as_of=? AND b.used_at_ms>=b.created_at_ms AND b.used_at_ms<b.expires_at_ms
      AND d.updated_at_ms>=b.used_at_ms GROUP BY b.token_hash"""


# Reconciliation never reads device identifiers or capabilities out of D1.
# Every prior batch must have a complete, terminal, matching device ledger.
_HISTORY = """SELECT COUNT(*) AS invalid FROM new_a_push_batches b
  WHERE json_extract(b.plan_json,'$.source.as_of')=? AND (
    b.plan_json<>? OR b.worker_version<>? OR b.source_commit<>?
    OR b.used_at_ms IS NULL OR b.used_at_ms<b.created_at_ms OR b.used_at_ms>=b.expires_at_ms
    OR json_type(b.devices_json) IS NOT 'array' OR json_array_length(b.devices_json) NOT BETWEEN 1 AND 3
    OR (SELECT COUNT(DISTINCT json_extract(e.value,'$.device_hash')) FROM json_each(b.devices_json) e)
       <>json_array_length(b.devices_json)
    OR (SELECT COUNT(*) FROM new_a_push_deliveries d WHERE d.token_hash=b.token_hash AND d.as_of=?)
       <>json_array_length(b.devices_json)
    OR EXISTS (SELECT 1 FROM json_each(b.devices_json) e LEFT JOIN new_a_push_deliveries d
      ON d.device_hash=json_extract(e.value,'$.device_hash') AND d.as_of=? AND d.token_hash=b.token_hash
       AND d.device_revision=json_extract(e.value,'$.revision')
       AND d.status IN ('accepted','suppressed','rejected','expired') AND d.updated_at_ms>=b.used_at_ms
      WHERE d.device_hash IS NULL))"""
_ORPHANS = """SELECT COUNT(*) AS invalid FROM new_a_push_deliveries d
  LEFT JOIN new_a_push_batches b ON b.token_hash=d.token_hash
  WHERE d.as_of=? AND (b.token_hash IS NULL OR json_extract(b.plan_json,'$.source.as_of') IS NOT d.as_of)"""


def _known_history(state, document):
    day = document["plan"]["source"]["as_of"]
    row = _one(state, _HISTORY, (day, encode(document["plan"]), document["worker_version"],
                               document["source_commit"], day, day))
    orphan = _one(state, _ORPHANS, (day,))
    _require(row["invalid"] == orphan["invalid"] == 0,
             "prior member push is unknown or belongs to another publication")


def _one(db, statement, values):
    rows = db.query(statement, values)
    _require(len(rows) == 1, "exact member dispatch readback required")
    return rows[0]


def _timestamp(clock, day):
    local = _instant(clock()).astimezone(JST)
    # Current owner/member identity, not a calendar cutoff, decides relevance.
    _require(is_bank_business_day(_day(day)) and local >= datetime.combine(_day(day), time(15, 30), JST),
             "publication predates the session close")
    return int(local.timestamp() * 1000)


def _check_projection(member, document):
    _require(read_member_marker(member) == {
        "identity": _identity(document["plan"]["source"]), "digest": document["projection_sha256"],
    }, "current member projection changed")


def _run_batches(state, document, *, member, clock, post, current, recover=False):
    _require(state is not member, "independent state and publication databases required")
    plan = document["plan"]
    source = plan["source"]
    _validate_plan(plan, source)
    day = source["as_of"]
    cutoff = _timestamp(clock, day)

    def eligible(now):
        return cutoff, cutoff, now, day

    start = _one(state, _START, (day, *eligible(cutoff)))
    if start["phase"] in ("off", "owner_test"):
        return {"status": "disabled"}
    _require(start["phase"] == "paid" and start["proven"] == 1 and start["revision"] > 0,
             "unverified member release")
    _require(type(start["prior"]) is int and start["prior"] >= 0, "invalid prior batch count")
    if recover:
        _known_history(state, document)
    else:
        _require(start["prior"] == 0, "prior attempt requires reconciliation")
    remaining = start["remaining"]
    _require(type(remaining) is int and remaining >= 0, "invalid recipient count")
    totals = dict.fromkeys(_OUTCOMES, 0)
    attempts = start["prior"]
    while remaining:
        # Two separate primaries cannot share a SQL transaction. Check the
        # exact READY marker on both sides of issuing the one-shot capability.
        # The Worker still verifies the live publication before sending.
        _check_projection(member, document)
        current()
        issued = _timestamp(clock, day)
        token = secrets.token_hex(32)
        batch = (hash_text(token), issued, issued + 120_000, document["worker_version"],
                 document["source_commit"], start["revision"], encode(plan))
        state.query(_ISSUE, (*batch, *eligible(issued), start["revision"], day, attempts))
        count = _one(state, _READBACK, (*batch, start["revision"]))["devices"]
        _require(type(count) is int and 1 <= count <= min(3, remaining), "invalid batch size")
        _check_projection(member, document)
        current()
        _require(issued <= _timestamp(clock, day) < batch[2], "batch no longer current")
        try:
            result = post(token)
        finally:
            # Even an interrupted POST may have reached the Worker. An unused,
            # incomplete, unknown or contradictory receipt never authorizes a retry.
            checked = _one(state, _CONFIRM, (*eligible(_timestamp(clock, day)), batch[0], day))
        _require(isinstance(result, dict) and set(result) == set(_OUTCOMES)
                 and all(type(result[k]) is int and 0 <= result[k] <= count
                         and result[k] == checked[k] for k in _OUTCOMES)
                 and sum(result.values()) == checked["total"] == checked["matched"] == count
                 and result["unknown"] == 0
                 and type(checked["remaining"]) is int and 0 <= checked["remaining"] <= remaining - count,
                 "dispatch receipt requires reconciliation")
        for key in _OUTCOMES:
            totals[key] += result[key]
        attempts += 1
        remaining = checked["remaining"]
    return {"status": "verified", "counts": totals}


def _load_handoff(repo, path):
    root = private_root(repo)
    day = _terminal_result(repo, path, _clock()).isoformat()
    _timestamp(_clock, day)
    terminal = read(path)
    runtime = path.parent.parent
    receipt = terminal["memberPublication"]
    deployment = terminal["deployment"]
    owner = terminal["new_a"]
    source = receipt["source"]
    _identity(source)
    _require(receipt["schema"] == "NEW_A_MEMBER_PUBLICATION_V1"
             and receipt["published"] is True and receipt["active_readback_verified"] is True
             and receipt["same_generation_replay"] is False and _hash(receipt["notice_plan_sha256"])
             and _hash(receipt["projection_sha256"]) and source["as_of"] == day
             and owner["strategy"] == "A_BASE" and owner["entry"] == "new-a-verified-daily-v1"
             and owner["dataset_id"] == source["dataset_id"] and owner["source_version"] == source["source_version"]
             and deployment["worker"] == "tentei-kyokuchi-cloud"
             and deployment["versionId"] == receipt["worker_version_id"]
             and re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", deployment["versionId"])
             and re.fullmatch(r"[0-9a-f]{40}", deployment["headSha"])
             and not {"originalRunId", "preflightReconciliation", "skippedAlreadyCompleted",
                      "skippedAlreadyPublished", "delayedClaim", "nativeAdmissionContinuation"} & terminal.keys(),
             "fresh ordinary member publication required")
    raw, text = _read(root / _PLAN, 16384)
    document = _json(text)
    _require(hashlib.sha256(raw).hexdigest() == receipt["notice_plan_sha256"]
             and document["source_commit"] == deployment["headSha"]
             and document["worker_version"] == deployment["versionId"]
             and document["projection_sha256"] == receipt["projection_sha256"],
             "notice plan differs from verified publication")
    _validate_plan(document["plan"], source)
    handoff_path = path.parent / "member-push-dispatch.json"
    handoff = {"identity": "CLOUD_MEMBER_PUSH_DISPATCH_V1", "date": day,
               "startedAt": terminal["startedAt"], "resultSha256": file_sha(path), "status": "pending"}

    def current():
        _require(read(handoff_path) == handoff and read(root / "latest-member-publication.json") == receipt
                 and (runtime / "daily.lock").read_text(encoding="utf-8") == terminal["startedAt"]
                 and file_sha(path) == file_sha(runtime / "daily-latest.json") == handoff["resultSha256"]
                 and file_sha(root / _PLAN) == receipt["notice_plan_sha256"],
                 "member notification handoff changed")

    current()
    with (path.parent / "member-push-claimed.json").open("x", encoding="utf-8") as claim:
        claim.write(encode(handoff))
    return document, owner["snapshot_sha256"], current


def after_publication(repo, path):
    repo = Path(repo).resolve(strict=True)
    _require(repo == Path(__file__).resolve().parents[2], "canonical daily checkout required")
    document, snapshot, current = _load_handoff(repo, path)
    return _deliver(repo, path.parent.parent, document, snapshot, current)


def _deliver(repo, runtime, document, snapshot, current, *, recover=False):
    _require(repo == Path(__file__).resolve().parents[2] and runtime.is_absolute()
             and runtime.is_relative_to(repo) and _hash(snapshot), "canonical daily checkout required")
    root = private_root(repo)
    config = repo / ".cache/weak_early_beta/daily-runner.config.json"
    settings = read(config)
    node = Path(settings["nodePath"])
    worker = read(repo / "weak-early-beta-gate/wrangler.jsonc")
    _require(config.resolve() == config and Path(settings["repoPath"]).resolve() == repo
             and Path(settings["runtimeDir"]).resolve() == runtime
             and node.is_absolute() and node.is_file() and worker["name"] == "tentei-kyokuchi-cloud"
             and worker["vars"]["CLOUD_MEMBER_VIEW_ENABLED"] == "true"
             and worker["vars"]["CLOUD_PUSH_MEMBERSHIP_POLICY"] == "whop_managed_discord_role",
             "canonical member configuration required")
    with closing(WranglerD1(repo, root / "sql", execute=True, node=str(node), binding="CLOUD_MEMBER_STATE_DB")) as state:
        # The pre-release phase needs no access to the legacy notification path.
        phase = _one(state, "SELECT phase FROM new_a_push_gate WHERE singleton=1", ())["phase"]
        if phase in ("off", "owner_test"):
            return {"status": "disabled"}
        _require(phase == "paid", "member notification gate unavailable")
        release = _verified_release(repo)
        _require(release and release["source_commit"] == document["source_commit"]
                 and release["version_id"] == document["worker_version"],
                 "approved member release changed")
        owner = WranglerD1(repo, root / "sql", execute=True, node=str(node), require_primary=True)
        try:
            row, manifest, active, _ = current_owner_input(root, owner)
        finally:
            owner.close()
        source = document["plan"]["source"]
        _require(ready_identity(row, manifest) == source and manifest["daily_snapshot_sha256"] == snapshot,
                 "current publication changed")
        with closing(WranglerD1(repo, root / "sql", execute=True, node=str(node), binding="CLOUD_MEMBER_DB")) as member:
            _check_projection(member, document)
            observe_normal_response(source=release["source_commit"], version_id=release["version_id"],
                                    build_input_sha256=release["build_input_sha256"],
                                    policy_sha256=release["policy_sha256"], active=active)
            current()
            return _run_batches(state, document, member=member, clock=_clock, post=_post, current=current, recover=recover)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--after-publication", required=True, type=Path)
    args = parser.parse_args()
    try:
        print(encode(after_publication(Path.cwd(), args.after_publication)))
    except Exception:
        # Child streams are retained in the daily journal. Never expose errors,
        # HTTP responses, identifiers, plans or capabilities there.
        print(encode({"status": "reconcile-required"}))


if __name__ == "__main__":
    main()
