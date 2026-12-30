"""Independent, journalled notification transports released by one shared event.

The adapters own qualification and reconciliation. This coordinator never infers
that an exception means unsent, never retries a transport, and never cancels its
peer. Timestamps describe adapter invocation, not provider or handset receipt.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from threading import Barrier
from uuid import uuid4
import os

from .files import encode, file_sha

CHANNELS = ("discord", "web_push")
STATES = {"complete", "pending", "unknown", "disabled"}


def _now():
    return datetime.now(timezone.utc).isoformat()


def _save(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = (encode(value) + "\n").encode("utf-8")
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    if path.read_bytes() != raw:
        raise ValueError("notification journal changed during preservation")


def _safe_call(call):
    try:
        value = call()
        if (not isinstance(value, dict) or value.get("status") not in STATES
                or type(value.get("common_ready")) is not bool
                or not isinstance(value.get("receipt"), dict)):
            return {"status": "unknown", "common_ready": False, "receipt": {}}
        return value
    except Exception as error:
        # Provider messages, capabilities and device data never enter journals.
        common_invalid = (getattr(error, "code", None) == "NOTICE_COMMON_BOUNDARY_INVALID"
                          or str(error) == "NOTICE_COMMON_BOUNDARY_INVALID")
        return {"status": "unknown", "common_ready": not common_invalid, "receipt": {},
                "error": "notification outcome requires reconciliation"}


def deliver_parallel(directory, boundary_path, boundary_sha256, prepared, *, current_boundary,
                     before_go=None, clock=_now):
    """Reconcile both sides, then invoke only proven-unsent sides concurrently."""
    directory, boundary_path = Path(directory), Path(boundary_path)
    if set(prepared) != set(CHANNELS):
        raise ValueError("both notification transports must be prepared")

    def current():
        if Path(current_boundary()) != boundary_path or file_sha(boundary_path) != boundary_sha256:
            raise ValueError("immutable notification boundary changed")

    current()
    prepared_at = clock()
    summaries = {name: _safe_call(prepared[name].reconcile) for name in CHANNELS}
    current()
    if not all(item["common_ready"] for item in summaries.values()):
        raise ValueError("NOTICE_COMMON_BOUNDARY_INVALID")
    # Remote common-generation reads finish once, sequentially, before workers
    # start. The transports still enforce their own current qualification.
    common_readback = before_go() if before_go is not None else None
    current()
    round_dir = directory / "notifications" / uuid4().hex
    channels = {}
    for name, value in summaries.items():
        channels[name] = {"prepared_at": prepared_at, "started_at": None, "completed_at": None,
                          "status": value["status"], "result": value["receipt"]}
        if "error" in value:
            channels[name]["error"] = value["error"]
    pending = [name for name in CHANNELS if summaries[name]["status"] == "pending"]
    gate = Barrier(len(pending) + 1) if pending else None
    _save(round_dir / "prepared.json", {"boundary_path": str(boundary_path),
          "boundary_sha256": boundary_sha256, "channels": channels})

    def send(name):
        gate.wait()
        record = dict(channels[name])
        try:
            current()
            record["started_at"] = clock()
            _save(round_dir / name / "attempt.json", {"status": "ATTEMPTED",
                  "boundary_sha256": boundary_sha256, "started_at": record["started_at"]})
            outcome = _safe_call(prepared[name].send)
            # A send returning pending is not proof that no request escaped.
            record["status"] = outcome["status"] if outcome["common_ready"] and outcome["status"] != "pending" else "unknown"
            record["result"] = outcome["receipt"]
            if "error" in outcome:
                record["error"] = outcome["error"]
        except Exception:
            record.update(status="unknown", error="notification outcome requires reconciliation")
        record["completed_at"] = clock()
        _save(round_dir / name / "result.json", record)
        return record

    go_at = None
    if pending:
        # Await all futures. An error or unknown outcome never cancels its peer.
        with ThreadPoolExecutor(max_workers=len(pending)) as pool:
            futures = {}
            try:
                futures = {name: pool.submit(send, name) for name in pending}
                go_at = clock()
                _save(round_dir / "go.json", {"go_at": go_at, "boundary_sha256": boundary_sha256,
                      "channels": pending, "timing_kind": "prepared_adapter_invocation"})
                gate.wait(timeout=30)
            except BaseException:
                gate.abort()
                raise
            for name, future in futures.items():
                try:
                    channels[name] = future.result()
                except Exception:
                    channels[name] = {**channels[name], "status": "unknown",
                                      "error": "notification journal requires reconciliation"}
    starts = [datetime.fromisoformat(item["started_at"]) for item in channels.values() if item["started_at"]]
    spread = (max(starts) - min(starts)).total_seconds() * 1000 if len(starts) == 2 else None
    result = {"identity": "NEW_A_PARALLEL_NOTIFICATION_RESULT_V1", "go_at": go_at,
              "start_spread_ms": spread, "timing_kind": "prepared_adapter_invocation",
              "boundary_path": str(boundary_path), "boundary_sha256": boundary_sha256,
              "common_readback": common_readback, "channels": channels,
              "ok": all(item["status"] in {"complete", "disabled"} for item in channels.values())}
    _save(round_dir / "result.json", result)
    return result
