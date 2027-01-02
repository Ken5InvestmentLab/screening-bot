"""Recover a verified current member generation without replaying publication."""
import argparse
from contextlib import closing
import os
from pathlib import Path
import re

from . import member_push_host as host, member_rollout as rollout
from .cloud_worker_release_readback import read_active_production_release
from .files import digest, encode, file_sha, private_root, read
from .late_notifications import late_context
from .member_publication import _verified_release, current_owner_input, ready_identity
from .member_publisher import _identity, _json, _read, read_member_marker
from .planned_notice_delivery import _clock, _hash, _require
from .publisher import WranglerD1


def _record(path, base, limit=4 * 1024 * 1024):
    path = Path(path)
    _require(path.is_absolute() and path.is_relative_to(base) and path.resolve(strict=True) == path
             and path.is_file() and not path.is_symlink() and path.stat().st_size <= limit,
             "invalid retained publication path")
    return read(path)


def _create(path, value):
    raw = (encode(value) + "\n").encode("utf-8")
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    _require(path.read_bytes() == raw, "member recovery journal changed")



def _owner_ancestor(owner_pid):
    """A Windows venv may launch a second Python process below Node."""
    parent = os.getppid()
    if parent == owner_pid:
        return True
    if os.name != "nt":
        return False
    import ctypes
    from ctypes import wintypes
    class ProcessEntry(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("usage", wintypes.DWORD),
                    ("pid", wintypes.DWORD), ("heap", ctypes.c_size_t),
                    ("module", wintypes.DWORD), ("threads", wintypes.DWORD),
                    ("parent", wintypes.DWORD), ("priority", wintypes.LONG),
                    ("flags", wintypes.DWORD), ("exe", wintypes.WCHAR * 260)]
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    kernel.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(ProcessEntry)]
    kernel.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(ProcessEntry)]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    snapshot = kernel.CreateToolhelp32Snapshot(0x00000002, 0)
    if snapshot == ctypes.c_void_p(-1).value:
        return False
    try:
        entry = ProcessEntry()
        entry.size = ctypes.sizeof(entry)
        parents = {}
        ok = kernel.Process32FirstW(snapshot, ctypes.byref(entry))
        while ok:
            parents[entry.pid] = entry.parent
            ok = kernel.Process32NextW(snapshot, ctypes.byref(entry))
        for _ in range(4):
            if parent == owner_pid:
                return True
            parent = parents.get(parent, 0)
            if not parent:
                break
        return False
    finally:
        kernel.CloseHandle(snapshot)


def _arbitration(runtime, pin):
    _require(_hash(pin), "current task arbitration required")
    path = runtime / "task-entry.lock"
    value = _record(path, runtime, 4096)
    _require(file_sha(path) == pin and value.get("schema") == "CLOUD_TASK_ENTRY_ARBITRATION_V1"
             and value.get("owner_kind") == "RETAINED_LATE_MEMBER_PUSH"
             and type(value.get("pid")) is int and value["pid"] > 0 and _owner_ancestor(value["pid"])
             and re.fullmatch(r"[a-f0-9-]{36}", value.get("nonce", "")), "different task owner")
    _require(not any((runtime / name).exists() for name in
                     ("daily.lock", "fundamental-recovery.lock", "fundamental-correction.lock")),
             "another daily owner exists")


def _prior_publication(runtime, terminal):
    """Bind the latest notification terminal to its genuine publication archive."""
    kind = terminal.get("identity")
    if kind == "NEW_A_LATE_NOTIFICATION_DELIVERY_V1":
        folder = runtime / "late-notifications"
        path = Path(terminal.get("prior_result_file", ""))
        _require(path.name == "prior-result.json" and path.parent.parent == folder
                 and re.fullmatch(r"[a-f0-9-]{36}", path.parent.name)
                 and _hash(terminal.get("prior_result_sha256"))
                 and file_sha(path) == terminal["prior_result_sha256"], "late notification origin differs")
        prior = _record(path, folder)
        matching = [p for p in (runtime / "fundamental-backlog").glob("*/delivery/*/result.json")
                    if file_sha(p) == terminal["prior_result_sha256"]]
        _require(len(matching) == 1 and _record(matching[0], runtime) == prior,
                 "original publication archive is not unique")
        return prior, [path, matching[0]]
    _require(kind == "NEW_A_UNPUBLISHED_FUNDAMENTAL_DELIVERY_V1", "unrecognized publication terminal")
    matching = [p for p in (runtime / "fundamental-backlog").glob("*/delivery/*/result.json")
                if _record(p, runtime) == terminal]
    _require(len(matching) == 1, "original publication archive is not unique")
    return terminal, matching


def _plan(root, prior, owner_receipt, member_receipt, snapshot, terminal):
    """Validate the original plan before binding it to the currently live release."""
    worker = prior.get("workerBeforeNotification", {})
    original = prior.get("memberPublication", {})
    source = original.get("source")
    _identity(source)
    # Preserve the original terminal and plan when a later release rebinds
    # the same generation. Its receipt normally has no new notice-plan pin.
    _require(member_receipt == original or member_receipt.get("same_generation_replay") is True,
             "current member receipt is not a verified rebind")
    _require(member_receipt.get("schema") == "NEW_A_MEMBER_PUBLICATION_V1"
             and member_receipt.get("published") is member_receipt.get("active_readback_verified") is True
             and member_receipt.get("source") == source
             and member_receipt.get("projection_sha256") == original.get("projection_sha256")
             and member_receipt.get("notice_plan_sha256", original.get("notice_plan_sha256"))
                 == original.get("notice_plan_sha256"), "current member generation differs")
    _require(prior.get("identity") == "NEW_A_UNPUBLISHED_FUNDAMENTAL_DELIVERY_V1"
             and prior.get("productionPublished") is True and prior.get("detectionExecuted") is False
             and prior.get("ownerPublication") == owner_receipt
             and prior.get("new_a", {}).get("owner_publication_verified") is True
             and prior["new_a"].get("snapshot_sha256") == snapshot
             and prior["new_a"].get("dataset_id") == source["dataset_id"]
             and prior["new_a"].get("source_version") == source["source_version"]
             and original.get("schema") == "NEW_A_MEMBER_PUBLICATION_V1"
             and original.get("published") is original.get("active_readback_verified") is True
             and original.get("same_generation_replay") is False
             and owner_receipt.get("published") is owner_receipt.get("active_readback_verified") is True
             and owner_receipt.get("existing_owner_gate_verified") is True
             and owner_receipt.get("snapshot_sha256") == snapshot
             and owner_receipt.get("dataset_id") == source["dataset_id"]
             and owner_receipt.get("revision") == source["revision"]
             and owner_receipt.get("source_version") == source["source_version"]
             and worker.get("source_commit") == prior.get("source_commit")
             and worker.get("version_id") == original.get("worker_version_id"),
             "original publication and member receipt differ")
    final = terminal.get("notificationReconciliation", {})
    proof = final.get("fundamental_readiness", {})
    _require(terminal.get("ok") is True and terminal.get("status") == "COMPLETE"
             and terminal.get("productionPublished") is True and terminal.get("analysisComplete") is True
             and final.get("dry_run") is True and final.get("pending_discord_messages") == 0
             and final.get("snapshot_sha256") == snapshot and proof.get("ready") is True
             and proof.get("owner_source") == source
             and proof.get("member_projection_sha256") == original.get("projection_sha256")
             and type(proof.get("required")) is int
             and proof["required"] == proof.get("verified") == proof.get("publication_verified"),
             "publication or Discord completion is not verified")
    path = root / host._PLAN
    raw, text = _read(path, 16384)
    _require(_hash(original.get("notice_plan_sha256")) and file_sha(path) == original["notice_plan_sha256"],
             "original member notice plan changed")
    document = _json(text)
    _require(set(document) == {"plan", "projection_sha256", "source_commit", "worker_version"}
             and document["source_commit"] == prior["source_commit"]
             and document["worker_version"] == original["worker_version_id"]
             and document["projection_sha256"] == original["projection_sha256"],
             "original notice plan binding differs")
    host._validate_plan(document["plan"], source)
    return document


def _other_attempt(runtime, day):
    folders = [*runtime.glob("daily-*"), *runtime.glob("fundamental-backlog/*/delivery/*")]
    for folder in folders:
        if not folder.is_dir():
            continue
        markers = [folder / name for name in ("member-push-dispatch.json", "member-push-claimed.json",
                                               "member-push-result.json") if (folder / name).exists()]
        if not markers:
            continue
        records = markers + ([folder / "result.json"] if (folder / "result.json").exists() else [])
        for path in records:
            value = _record(path, runtime)
            date = value.get("date")
            _require(isinstance(date, str), "unrecognized prior member push journal")
            if day == date:
                return True
    return False


def _current_member(receipt, release, source, marker, policy):
    _require(receipt.get("schema") == "NEW_A_MEMBER_PUBLICATION_V1"
             and receipt.get("published") is receipt.get("active_readback_verified") is True
             and receipt.get("worker_version_id") == release["version_id"]
             and receipt.get("source") == source
             and marker == {"identity": _identity(source), "digest": receipt.get("projection_sha256")}
             and rollout._mode(policy, release) == "enabled",
             "current member receipt, policy or projection is not verified")


def prepare(repo, runtime, arbitration_pin=None):
    repo, runtime = Path(repo).resolve(strict=True), Path(runtime).resolve(strict=True)
    root = private_root(repo)
    config = read(repo / ".cache/weak_early_beta/daily-runner.config.json")
    _require(Path(config["repoPath"]).resolve() == repo and Path(config["runtimeDir"]).resolve() == runtime
             and runtime.is_relative_to(repo), "canonical runtime required")
    if arbitration_pin is not None:
        _arbitration(runtime, arbitration_pin)
    terminal_path = runtime / "daily-latest.json"
    terminal = _record(terminal_path, runtime)
    run_path, owner_path, member_path = (root / name for name in
        ("latest-run.json", "latest-publication.json", "latest-member-publication.json"))
    run, owner_receipt, member_receipt = (_record(p, root) for p in (run_path, owner_path, member_path))
    day = run["latest_session"]
    snapshot_path = Path(run["snapshot_file"])
    snapshot = _record(snapshot_path, root)
    late_context(root, date=day, run=run, snapshot=snapshot, publication=owner_receipt)
    prior, archive_paths = _prior_publication(runtime, terminal)
    document = _plan(root, prior, owner_receipt, member_receipt, snapshot["payload_sha256"], terminal)
    host._timestamp(_clock, day)
    paths = [terminal_path, run_path, owner_path, member_path, root / host._PLAN,
             snapshot_path, root / "activation.json", *archive_paths, Path(terminal["origin_file"])]
    pins = {p: file_sha(p) for p in paths}
    release = _verified_release(repo)
    _require(release is not None, "approved current release required")
    live = read_active_production_release(repo, release, unpublished_recovery=True)
    _require(live.get("source_commit") == release["source_commit"]
             and live.get("version_id") == release["version_id"]
             and live.get("live_traffic_percent") == 100 and live.get("deployment_succeeded") is True,
             "approved release is not fully active")
    node = config["nodePath"]
    with closing(WranglerD1(repo, root / "sql", execute=True, node=node, require_primary=True)) as owner, \
         closing(WranglerD1(repo, root / "sql", execute=True, node=node, binding="CLOUD_MEMBER_DB")) as member:
        row, manifest, active, _ = current_owner_input(root, owner)
        source = ready_identity(row, manifest)
        marker, policy = read_member_marker(member), rollout._policy(member)
        _current_member(member_receipt, release, source, marker, policy)
        _require(active == live["active_owner_sha256"], "current owner is not verified")
        _require(current_owner_input(root, owner) == (row, manifest, active, _)
                 and read_member_marker(member) == marker and rollout._policy(member) == policy,
                 "publication changed while checking")
    # Original plan bytes and original receipt remain untouched. The new
    # capability binds the same counts to the currently verified release.
    rebound = {**document, "source_commit": release["source_commit"], "worker_version": release["version_id"]}

    def current():
        if arbitration_pin is not None:
            _arbitration(runtime, arbitration_pin)
        _require(all(file_sha(p) == pin for p, pin in pins.items()) and _verified_release(repo) == release,
                 "retained publication or approved release changed")
        host._timestamp(_clock, day)

    current()
    return rebound, snapshot["payload_sha256"], current


def _start(repo, document):
    root = private_root(repo)
    node = read(repo / ".cache/weak_early_beta/daily-runner.config.json")["nodePath"]
    day = document["plan"]["source"]["as_of"]
    with closing(WranglerD1(repo, root / "sql", execute=True, node=node, binding="CLOUD_MEMBER_STATE_DB")) as state:
        host._known_history(state, document)
        at = host._timestamp(_clock, day)
        start = host._one(state, host._START, (day, at, at, at, day))
    _require(start["phase"] == "paid" and start["proven"] == 1 and start["revision"] > 0
             and type(start["prior"]) is int and start["prior"] >= 0
             and type(start["remaining"]) is int and start["remaining"] >= 0, "unverified member release")
    return start


def _journal(runtime, document):
    source = document["plan"]["source"]
    return runtime / "late-member-push" / (source["as_of"] + "-" + source["source_version"])



def _journal_state(runtime, document, snapshot):
    journal = _journal(runtime, document)
    if not journal.exists():
        return "new", {}, None
    _require(journal.is_dir() and journal.resolve(strict=True) == journal, "invalid recovery journal")
    base = _record(journal / "claim.json", runtime)
    expected = {"schema": "NEW_A_LATE_MEMBER_PUSH_CLAIM_V1",
                "date": document["plan"]["source"]["as_of"], "plan_sha256": digest(document),
                "snapshot_sha256": snapshot}
    claims = {}
    def add(claim):
        _require(set(claim) == set(expected) | {"arbitration_sha256"}
                 and all(claim[k] == v for k, v in expected.items())
                 and _hash(claim["arbitration_sha256"]) and claim["arbitration_sha256"] not in claims,
                 "recovery journal belongs to another publication")
        claims[claim["arbitration_sha256"]] = claim
    add(base)
    for path in journal.iterdir():
        if path.name in ("claim.json", "result.json"):
            continue
        match = re.fullmatch(r"attempt-([a-f0-9]{64})[.]json", path.name)
        _require(match is not None, "unrecognized recovery journal")
        attempt = _record(path, runtime)
        _require(attempt.get("schema") == "NEW_A_LATE_MEMBER_PUSH_RESUME_V1"
                 and attempt.get("original_claim_sha256") == file_sha(journal / "claim.json")
                 and attempt.get("claim", {}).get("arbitration_sha256") == match[1],
                 "recovery resume record differs")
        add(attempt["claim"])
    if (journal / "result.json").exists():
        result = _record(journal / "result.json", runtime)
        claim = result.get("claim", {})
        _require(claim == claims.get(claim.get("arbitration_sha256"))
                 and result.get("result", {}).get("status") == "verified",
                 "recovery result requires reconciliation")
        return "completed", claims, file_sha(journal / "claim.json")
    return "resume", claims, file_sha(journal / "claim.json")


def inspect(repo, runtime):
    repo, runtime = Path(repo).resolve(strict=True), Path(runtime).resolve(strict=True)
    document, snapshot, current = prepare(repo, runtime)
    # A resume is possible only after all prior batch and device outcomes are
    # independently proven terminal. _start rejects unknown and unused batches.
    start = _start(repo, document)
    journal_state, _, _ = _journal_state(runtime, document, snapshot)
    current()
    status = "reconcile-required" if _other_attempt(runtime, document["plan"]["source"]["as_of"]) \
        else ("already-accounted" if journal_state == "completed" or not start["remaining"] else
              "resume-ready" if journal_state == "resume" else "ready")
    return {"status": status, "date": document["plan"]["source"]["as_of"], "prior_batches": start["prior"],
            "remaining": start["remaining"], "source_commit": document["source_commit"], "snapshot_sha256": snapshot}


def execute(repo, runtime, pin):
    repo, runtime = Path(repo).resolve(strict=True), Path(runtime).resolve(strict=True)
    _arbitration(runtime, pin)
    document, snapshot, current = prepare(repo, runtime, pin)
    day = document["plan"]["source"]["as_of"]
    start = _start(repo, document)
    _require(not _other_attempt(runtime, day), "other member push attempt requires reconciliation")
    state, claims, original_pin = _journal_state(runtime, document, snapshot)
    current()
    if state == "completed" or not start["remaining"]:
        return {"status": "already-accounted"}
    _require(pin not in claims, "this recovery owner has already attempted delivery")
    journal = _journal(runtime, document)
    journal.parent.mkdir(exist_ok=True)
    _require(journal.parent.resolve() == journal.parent, "invalid member recovery journal")
    claim = {"schema": "NEW_A_LATE_MEMBER_PUSH_CLAIM_V1", "date": day, "plan_sha256": digest(document),
             "snapshot_sha256": snapshot, "arbitration_sha256": pin}
    if state == "new":
        journal.mkdir()
        attempt_path = journal / "claim.json"
        _create(attempt_path, claim)
    else:
        # Do not alter the original claim. A new owner may continue only after
        # _start has proved every prior batch terminal and no duplicate device.
        attempt_path = journal / ("attempt-" + pin + ".json")
        _create(attempt_path, {"schema": "NEW_A_LATE_MEMBER_PUSH_RESUME_V1", "claim": claim,
                              "original_claim_sha256": original_pin})
    attempt_pin = file_sha(attempt_path)

    def owned():
        current()
        _require(file_sha(journal / "claim.json") == (original_pin or attempt_pin)
                 and file_sha(attempt_path) == attempt_pin and not (journal / "result.json").exists(),
                 "member recovery claim changed")

    owned()
    result = host._deliver(repo, runtime, document, snapshot, owned, recover=True)
    owned()
    _require(result.get("status") == "verified", "member recovery outcome requires reconciliation")
    _create(journal / "result.json", {"claim": claim, "result": result, "observed_at": _clock().isoformat()})
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--runtime", required=True, type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--inspect", action="store_true")
    mode.add_argument("--arbitration-sha256")
    args = parser.parse_args()
    repo = Path(__file__).resolve().parents[2]
    try:
        print(encode(inspect(repo, args.runtime) if args.inspect else execute(repo, args.runtime, args.arbitration_sha256)))
    except Exception:
        print(encode({"status": "reconcile-required"}))
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
