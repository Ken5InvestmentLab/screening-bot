"""Read-only, current-generation research gate for new Discord notifications."""

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import subprocess

from . import fundamental_backlog, fundamental_corrections as editorial
from .files import file_sha, private_root, read
from .fundamentals import _history, _manifest, _part
from .member_publication import current_owner_input, ready_identity
from .member_publisher import _fundamental_shape, _public_part_shape, read_member_marker
from .outbox import eligible
from .publisher import WranglerD1, hash_text, logical_manifest

SCHEMA = "NEW_A_NOTIFICATION_FUNDAMENTALS_V1"
WAITING = "WAITING_FOR_FUNDAMENTALS"


def require(ok):
    if not ok:
        raise ValueError("notification fundamental publication is not verified")


def _owner_rows(db, owner, manifest, bundle, expected):
    """Read only presentation parts needed for this day's reports, hash them in full."""
    found = {}
    for descriptor in manifest["collections"]["presentation"]:
        local = _part(bundle, descriptor)
        wanted = [row for row in local if row["identity"] in expected]
        if not wanted:
            continue
        storage = descriptor.get("dataset_id", owner["dataset_id"])
        if storage != owner["dataset_id"]:
            require(db.query("SELECT status FROM new_a_private_datasets WHERE dataset_id=?", (storage,))
                    == [{"status": "READY"}])
        rows = db.query("SELECT payload_json,sha256,byte_length FROM new_a_private_parts WHERE dataset_id=? AND name=?",
                        (storage, descriptor["name"]))
        require(len(rows) == 1)
        part = rows[0]
        raw = part["payload_json"]
        require(hash_text(raw) == part["sha256"] == descriptor["sha256"]
                and len(raw.encode("utf-8")) == part["byte_length"] == descriptor["bytes"])
        values = json.loads(raw)
        require(isinstance(values, list) and len(values) == descriptor["rows"] and values == local)
        for row in wanted:
            require(row["identity"] not in found)
            found[row["identity"]] = row
    require(set(found) == set(expected))
    return found


def _member_reports(db, marker, source, published):
    require(marker is not None and json.loads(marker["identity"]) == source)
    rows = db.query("SELECT digest,json FROM private_projection_manifest WHERE identity=?", (marker["identity"],))
    require(len(rows) == 1 and rows[0]["digest"] == marker["digest"]
            and hash_text(rows[0]["json"]) == marker["digest"])
    manifest = json.loads(rows[0]["json"])
    require(manifest.get("schema") == "NEW_A_SHARED_READONLY_VIEW_V3"
            and manifest.get("source") == source
            and manifest.get("audience") == "AUTHENTICATED_TIERED_DISCORD_VIEW")
    premium_pages = manifest["history_layout"]["premium_pages"]
    require(type(premium_pages) is int and 1 <= premium_pages <= 200)
    for row in published.values():
        report = row["fundamental"]
        name = row.get("companyName")
        name = (name if row.get("nameStatus") != "NAME_UNVERIFIED" and isinstance(name, str)
                and name.strip() and len(name.encode("utf-8")) <= 256 else None)
        member = {"date": row["signalDate"], "symbol": row["symbol"], "company_name": name,
                  "analysis_cutoff": report["analysisCutoff"], "fields": report["fields"]}
        raw = json.dumps(member, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        sha = hashlib.sha256(raw.encode("utf-8")).hexdigest()
        saved = db.query("SELECT sha256,json FROM private_projection_fundamental WHERE identity=? AND sha256=?",
                         (marker["identity"], sha))
        require(len(saved) == 1 and saved[0]["sha256"] == sha and saved[0]["json"] == raw)
        _fundamental_shape(json.loads(raw), (row["signalDate"], row["symbol"]))
        # A staged orphan report is not proof that the active member view links it.
        linked = db.query(
            "SELECT idx,json FROM private_projection_part p WHERE identity=? AND kind='history' AND idx<? "
            "AND EXISTS (SELECT 1 FROM json_each(p.json,'$.rows') r "
            "WHERE json_extract(r.value,'$.date')=? AND json_extract(r.value,'$.symbol')=?)",
            (marker["identity"], premium_pages, row["signalDate"], row["symbol"]),
        )
        require(len(linked) == 1)
        descriptor = [d for d in manifest["parts"] if d["kind"] == "history" and d["index"] == linked[0]["idx"]]
        require(len(descriptor) == 1)
        descriptor = descriptor[0]
        text = linked[0]["json"]
        part = json.loads(text)
        require(hash_text(text) == descriptor["sha256"] and len(text.encode("utf-8")) == descriptor["bytes"])
        _public_part_shape(part, "history", linked[0]["idx"], descriptor["rows"], source["as_of"], "history", True)
        matching = [r for r in part["rows"] if (r.get("date"), r.get("symbol")) == (row["signalDate"], row["symbol"])]
        require(len(matching) == 1 and matching[0].get("fundamental_sha256") == sha)


def _verified(root, *, date, run, snapshot, publication, progress, owner_db=None, member_db=None):
    repo = root.parents[2]
    require(root == private_root(repo) and date == snapshot["as_of"] == run["latest_session"])
    producer = file_sha(root / "latest-run.json")
    inputs = {path: file_sha(root / path) for path in ("latest-run.json", "latest-publication.json")}
    signals = eligible(snapshot)
    # Coverage validates the retained snapshots, original claims and live-event inventory;
    # absent/failed coverage can never become an empty successful batch.
    coverage = fundamental_backlog.coverage(repo, persist=False)
    require(coverage["as_of"] == date and coverage["source_version"] == run["source_version"]
            and coverage["producer_sha256"] == producer)
    items = [item for item in coverage["items"] if item["day"] == date]
    require(len(items) == len(signals) == snapshot["new_live_signals"]
            and len({item["event_id"] for item in items}) == len(items)
            and {item["event_id"] for item in items} == {event["event_id"] for event in signals})
    if not items:
        return {"status": "NO_NEW_SIGNALS", **progress}
    verified = _history(root, date)
    progress["verified"] = sum(item["episode_identity"] in verified for item in items)
    require(all(item["status"] == "PUBLISHED" and item["claim_path"] and item["claim_sha256"]
                and item["analysis_cutoff"] for item in items))
    for item in items:
        path = Path(item["claim_path"])
        require(path.resolve() == path and path.is_relative_to(root / "runs")
                and file_sha(path) == item["claim_sha256"])
    receipt = root / "fundamentals" / "verified" / (date + ".json")
    inputs[str(receipt.relative_to(root))] = file_sha(receipt)
    expected = {item["episode_identity"]: verified[item["episode_identity"]] for item in items}
    corrections = editorial.retained(root)
    correction_pointer = root / "fundamentals/editorial-corrections/latest.json"
    if correction_pointer.exists():
        inputs[str(correction_pointer.relative_to(root))] = file_sha(correction_pointer)

    opened = []
    try:
        if owner_db is None or member_db is None:
            require(owner_db is None and member_db is None)
            node = read(repo / ".cache/weak_early_beta/daily-runner.config.json")["nodePath"]
            owner_db = WranglerD1(repo, root / "sql", execute=True, node=node, require_primary=True)
            opened.append(owner_db)
            member_db = WranglerD1(repo, root / "sql", execute=True, node=node, binding="CLOUD_MEMBER_DB")
            opened.append(member_db)
        owner, manifest, active, bundle = current_owner_input(root, owner_db)
        local, _ = _manifest(bundle)
        require(logical_manifest(manifest) == logical_manifest(local)
                and publication["dataset_id"] == owner["dataset_id"])
        published = _owner_rows(owner_db, owner, manifest, bundle, expected)
        normalized = deepcopy(list(published.values()))
        editorial.normalize(normalized, corrections)
        for row in normalized:
            identity = row["identity"]
            item = next(item for item in items if item["episode_identity"] == identity)
            require(row["fundamental"] == expected[identity]
                    and row["analysisCutoff"] == expected[identity]["analysisCutoff"] == item["analysis_cutoff"]
                    and row["symbol"] == item["symbol"] and row["signalDate"] == date)
        source = ready_identity(owner, manifest)
        marker = read_member_marker(member_db)
        member_receipt = read(root / "latest-member-publication.json")
        require(member_receipt.get("published") is True and member_receipt.get("active_readback_verified") is True
                and member_receipt.get("source") == source and marker is not None
                and member_receipt.get("projection_sha256") == marker["digest"])
        inputs["latest-member-publication.json"] = file_sha(root / "latest-member-publication.json")
        _member_reports(member_db, marker, source, published)
        current, current_manifest, current_active, _ = current_owner_input(root, owner_db)
        require(current_active == active and ready_identity(current, current_manifest) == source
                and read_member_marker(member_db) == marker
                and all(file_sha(root / path) == sha for path, sha in inputs.items()))
    finally:
        for db in reversed(opened):
            db.close()
    return {"status": "READY", "required": len(items), "verified": len(items),
            "publication_verified": len(items),
            "owner_source": source, "member_projection_sha256": marker["digest"]}


def notification_readiness(root, *, date, run, snapshot, publication, owner_db=None, member_db=None):
    """Unknown, held or not-yet-published research holds new messages without writes."""
    progress = {"required": len(eligible(snapshot)), "verified": 0, "publication_verified": 0}
    try:
        result = _verified(Path(root).resolve(), date=date, run=run, snapshot=snapshot,
                           publication=publication, progress=progress, owner_db=owner_db, member_db=member_db)
    except (ValueError, KeyError, TypeError, OSError, RuntimeError, subprocess.SubprocessError):
        result = {"status": WAITING, **progress,
                  "reason": "verified_fundamental_publication_unavailable"}
    return {"schema": SCHEMA, "date": date, "ready": result["status"] != WAITING, **result}
