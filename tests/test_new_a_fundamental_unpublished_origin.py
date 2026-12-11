"""Isolated archived WAITING provenance and save-only recovery; no live services."""
from contextlib import closing
from copy import deepcopy
import json
import os
from pathlib import Path
import sqlite3
import unittest
from unittest.mock import patch

from tests import test_new_a_fundamentals as fixtures
from weak_early_beta.new_a import fundamental_backlog as backlog
from weak_early_beta.new_a import fundamental_unpublished_origin as origin
from weak_early_beta.new_a.files import atomic_write, digest, file_sha, read


class UnpublishedOriginTests(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.NewAFundamentalTests()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        f = self.f
        self.repo, self.root, self.runtime = f.repo, f.root, f.runtime
        prepared = f.prepare()
        self.claim_path = Path(prepared["claimPath"])
        self.claim = read(self.claim_path)
        self.run = read(self.root / "latest-run.json")
        (self.runtime / "daily.lock").unlink()
        self.archive = backlog.archive_path(self.runtime, f.start)
        self.readiness = {"schema": origin.READINESS, "date": f.day,
                          "snapshot_sha256": self.run["snapshot_sha256"], "required": 1, "verified": 0,
                          "ready": False, "status": origin.WAITING, "published": False, "notifications_sent": 0}
        self.terminal = {"identity": "WEAK_EARLY_CLOUD_DAILY_V1", "date": f.day, "latestSession": f.day,
                         "startedAt": f.start, "completedAt": f.day + "T09:00:00Z", "businessDay": True,
                         "ok": False, "status": origin.WAITING, "selectorRows": 1, "startCommit": "e" * 40,
                         "dataPublicationComplete": False, "publicationBlocked": True,
                         "stage": "fundamental-publication-readiness", "publicationReadiness": self.readiness,
                         "fundamental": {"status": "HELD", "imported": 0, "posted": 0},
                         "new_a": {"strategy": "A_BASE", "entry": "new-a-verified-daily-v1",
                                   "owner_publication_verified": False, "snapshot_sha256": self.run["snapshot_sha256"]},
                         "notifications": {"external_sends": 0, "notification_staged": False},
                         "approvedWorkerPreflight": {"sourceCommit": "e" * 40, "versionId": "synthetic-version",
                                                     "buildInputSha256": "f" * 64}}
        self.store_terminal()
        atomic_write(self.archive.parent / "detect-1.stdout", {**self.run, "selector_rows_latest": 1})
        self.process("detect-1", f.day + "T08:12:00Z")
        atomic_write(self.archive.parent / "fundamental-claim.stdout", {
            "claimed": 1, "claimPath": str(self.claim_path), "reportsPath": str(self.claim_path.parent / "reports.json")})
        self.process("fundamental-claim", f.day + "T08:14:00Z")
        atomic_write(self.archive.parent / "new-a-publication-readiness.stdout", self.readiness)
        self.process("new-a-publication-readiness", f.day + "T08:59:00Z")
        self.ctx = backlog.context(self.repo, self.claim_path)

    def process(self, name, at, code=0):
        atomic_write(self.archive.parent / (name + ".process.json"), {
            "identity": "CLOUD_CHILD_PROCESS_V1", "pid": 123, "status": "exited", "code": code, "completedAt": at})
        (self.archive.parent / (name + ".stderr")).write_bytes(b"")

    def store_terminal(self):
        atomic_write(self.archive, self.terminal)

    def validate(self):
        return backlog.validate_origin(self.repo, self.runtime, self.ctx, self.archive, file_sha(self.archive))

    def test_authentic_unpublished_archive_is_read_only_and_pins_original_logs(self):
        before = {path: file_sha(path) for path in self.archive.parent.iterdir() if path.is_file()}
        result = self.validate()
        self.assertEqual(result["kind"], origin.KIND)
        self.assertTrue(result["unpublished"])
        self.assertEqual(result["started_at"], self.f.start)
        self.assertIn(str(self.archive.parent / "detect-1.process.json"), result["files"])
        self.assertEqual(before, {path: file_sha(path) for path in before})
        self.assertNotIn(str(self.root / "latest-publication.json"), result["files"])

    def test_rejects_published_success_notification_or_mismatched_batch(self):
        original = deepcopy(self.terminal)
        changes = (("ok", True), ("publicationBlocked", False), ("dataPublicationComplete", True),
                   ("new_a", {**original["new_a"], "owner_publication_verified": True}),
                   ("notifications", {"external_sends": 1, "notification_staged": True}),
                   ("publicationReadiness", {**self.readiness, "required": 2}),
                   ("completedAt", self.f.day + "T08:11:00Z"), ("memberPublication", {"published": True}))
        for key, value in changes:
            with self.subTest(key=key):
                self.terminal = {**original, key: value}
                self.store_terminal()
                with self.assertRaises((ValueError, KeyError)):
                    self.validate()
        self.terminal = original
        self.store_terminal()

    def test_rejects_actual_later_stage_files_or_failed_readiness_process(self):
        for name in ("new-a-publish", "new-a-member-publish", "notify-preview", "notify", "notify-reconcile"):
            path = self.archive.parent / (name + ".stdout")
            path.write_text("{}", encoding="utf-8")
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "attempted owner/member"):
                self.validate()
            path.unlink()
        self.process("new-a-publication-readiness", self.f.day + "T08:59:00Z", 1)
        with self.assertRaisesRegex(ValueError, "process did not complete"):
            self.validate()

    def test_resolver_accepts_only_one_actual_matching_waiting_archive(self):
        path, pin = backlog._resolve_origin(self.repo, self.runtime, self.ctx, None, None)
        self.assertEqual((path, pin), (self.archive, file_sha(self.archive)))
        duplicate = backlog.archive_path(self.runtime, self.f.day + "T08:01:00Z")
        atomic_write(duplicate, {**self.terminal, "startedAt": self.f.day + "T08:01:00Z"})
        with self.assertRaisesRegex(ValueError, "missing or ambiguous"):
            backlog._resolve_origin(self.repo, self.runtime, self.ctx, None, None)

    def recovery_inputs(self):
        cache = self.repo / ".cache/weak_early_beta"
        atomic_write(cache / "daily-runner.config.json", {"repoPath": str(self.repo), "runtimeDir": str(self.runtime), "nodePath": "synthetic"})
        (cache / "tse_daily.csv").write_text("frozen-quotes", encoding="utf-8")
        atomic_write(cache / "tse_daily.source-quality.json", {"frozen": True})
        atomic_write(cache / "fundamental-runner.config.json", {"synthetic": True})
        atomic_write(self.root / "latest-publication.json", {"synthetic_prior_day": "2026-11-17"})
        atomic_write(self.root / "latest-member-publication.json", {"synthetic_prior_day": "2026-11-17"})
        atomic_write(self.root / "activation.json", {"synthetic": True})
        stage = self.repo / "scripts/windows/new-a-fundamental-stage.mjs"
        stage.parent.mkdir(parents=True)
        stage.write_text("// isolated shared stage", encoding="utf-8")
        for name in ("daily-live.sqlite", "notification-outbox.sqlite"):
            with closing(sqlite3.connect(self.root / name)) as db:
                db.execute("CREATE TABLE events(event_id TEXT,event_json TEXT)")
                if name == "daily-live.sqlite":
                    db.execute("INSERT INTO events VALUES(?,?)", (self.f.event["event_id"], json.dumps(self.f.event)))
                db.commit()
        atomic_write(self.runtime / "task-entry.lock", {"schema": "CLOUD_TASK_ENTRY_ARBITRATION_V1",
                     "owner_kind": "RETAINED_FUNDAMENTAL_RECOVERY", "pid": os.getpid(),
                     "nonce": "11111111-1111-4111-8111-111111111111"})

    def test_actual_save_only_registers_without_changing_unpublished_producer_or_prior_primary(self):
        self.recovery_inputs()
        primary = {"ready": {"as_of": "2026-11-17"}, "owner_active_sha256": "a" * 64,
                   "member": {"digest": "f" * 64}, "member_policy": {"mode": "enabled"}}
        pins = {str(path): file_sha(path) for path in (self.archive, self.claim_path, self.root / "latest-run.json",
                self.root / "latest-publication.json", self.root / "latest-member-publication.json",
                self.root / "daily-live.sqlite", self.root / "notification-outbox.sqlite")}
        with (patch.object(backlog, "_authority", return_value="e" * 40),
              patch.object(backlog, "_clean_head", return_value=None),
              patch.object(backlog, "_primary", return_value=primary) as current):
            prepared = backlog.begin(self.repo, self.runtime, self.claim_path,
                         arbitration_sha256=file_sha(self.runtime / "task-entry.lock"))
            self.assertTrue(prepared["unpublished"])
            self.assertEqual(prepared["predecessor"], primary)
            current.assert_called_with(self.repo, self.root, self.run,
                                      read(self.repo / ".cache/weak_early_beta/daily-runner.config.json"), unpublished=True)
            self.assertEqual(file_sha(prepared["admittedLeaseFile"]), prepared["admittedLeaseSha256"])
            self.assertEqual(prepared["admittedLeaseSha256"], prepared["leaseSha256"])
            admitted = read(prepared["admittedLeaseFile"])
            sent_ref = admitted["predecessor_sent_rows"]
            self.assertEqual(file_sha(sent_ref["path"]), sent_ref["sha256"])
            self.assertEqual(read(sent_ref["path"]), backlog._sent_rows(self.root / "notification-outbox.sqlite"))
            report = Path(prepared["reportPath"])
            atomic_write(report, {"claimId": self.claim["claimId"], "reports": [self.f.report(self.claim["alerts"][0])]})
            work = Path(prepared["work"])
            log = work / "fundamental-validation/legacy-0-full.stdout"
            atomic_write(log, {"ok": True, "posted": 0, "results": [{"alertId": self.claim["alerts"][0]["alertId"], "dryRun": True}]})
            atomic_write(report.parent / "validation-targets.json", {"claimId": self.claim["claimId"], "pass": 0, "repairTargets": []})
            atomic_write(work / "research-result.json", {"schema": "NEW_A_BACKLOG_FULL_RESEARCH_RESULT_V1", "ok": True,
                         "claim_sha256": file_sha(self.claim_path), "reports_sha256": file_sha(report),
                         "lease_sha256": prepared["leaseSha256"], "posted": 0,
                         "stage_sha256": file_sha(self.repo / "scripts/windows/new-a-fundamental-stage.mjs"),
                         "full_validation_stdout_sha256": file_sha(log)})
            result = backlog.finish(self.repo, self.runtime, prepared["leaseSha256"], file_sha(report))
            self.assertEqual(result["status"], "VERIFIED_NOT_PUBLISHED")
            self.assertFalse(result["productionPublished"])
            backlog.close(self.repo, self.runtime, prepared["leaseSha256"])
        self.assertEqual(pins, {path: file_sha(path) for path in pins})
        self.assertFalse((self.runtime / "fundamental-recovery.lock").exists())

    def test_sent_evidence_uses_actual_columns_and_values_without_mutation(self):
        self.recovery_inputs()
        file = self.root / "notification-outbox.sqlite"
        with closing(sqlite3.connect(file)) as db:
            db.execute("CREATE TABLE new_a_delivery(event_id TEXT,payload_json TEXT,status TEXT,receipt_json TEXT)")
            db.execute("CREATE TABLE new_a_discord_batch(batch_id TEXT,signal_date TEXT,payload_json TEXT,status TEXT,receipt_json TEXT)")
            db.execute("INSERT INTO new_a_delivery VALUES(?,?,?,?)", ("prior", '{"symbol":"1234"}', "SENT", '{"message_id":"999"}'))
            db.execute("INSERT INTO new_a_delivery VALUES(?,?,?,?)", ("pending", '{}', "PENDING", None))
            db.execute("INSERT INTO new_a_discord_batch VALUES(?,?,?,?,?)", ("batch", "2026-11-17", '{}', "SENT", '{"message_id":"999"}'))
            db.commit()
        before = file_sha(file)
        actual = backlog._sent_rows(file)
        self.assertEqual(actual["new_a_delivery"]["columns"], ["event_id", "payload_json", "status", "receipt_json"])
        self.assertEqual(actual["new_a_delivery"]["rows"], [["prior", '{"symbol":"1234"}', "SENT", '{"message_id":"999"}']])
        self.assertEqual(actual["new_a_discord_batch"]["rows"][0][0], "batch")
        self.assertEqual(file_sha(file), before)
        evidence = self.runtime / "fundamental-backlog/isolated/predecessor-sent-rows.json"
        atomic_write(evidence, actual)
        descriptor = {"path": str(evidence), "sha256": file_sha(evidence)}
        self.assertTrue(origin.verify_predecessor_sent(self.root, descriptor))
        with closing(sqlite3.connect(file)) as db:
            db.execute("INSERT INTO new_a_delivery VALUES(?,?,?,?)", ("new", '{}', "SENT", '{"message_id":"1000"}'))
            db.commit()
        self.assertTrue(origin.verify_predecessor_sent(self.root, descriptor))
        with closing(sqlite3.connect(file)) as db:
            db.execute("UPDATE new_a_delivery SET receipt_json='{}' WHERE event_id='prior'")
            db.commit()
        with self.assertRaisesRegex(ValueError, "previous SENT value changed"):
            origin.verify_predecessor_sent(self.root, descriptor)

    def test_predecessor_primary_is_verified_as_previous_day_and_never_relabelled(self):
        self.recovery_inputs()
        from weak_early_beta.new_a import member_publisher, operational_admission, publisher, member_rollout
        manifest = read(self.f.base / "manifest.json")
        manifest.update(as_of="2026-11-17", daily_snapshot_sha256="1" * 64)
        row = {"dataset_id": "a-synthetic-previous", "revision": 7, "source_version": manifest["source_version"],
               "manifest_sha256": "2" * 64}
        ready = {"status": "READY", "as_of": manifest["as_of"],
                 **{key: row[key] for key in ("dataset_id", "revision", "source_version")}}
        member_raw = json.dumps({"source": ready}, ensure_ascii=False, separators=(",", ":"))
        import hashlib
        marker = {"identity": json.dumps(ready), "digest": hashlib.sha256(member_raw.encode()).hexdigest()}
        publication = {"schema": "NEW_A_PRIVATE_PUBLICATION_RECEIPT_V1", **row, "as_of": manifest["as_of"],
                       "snapshot_sha256": manifest["daily_snapshot_sha256"], "published": True,
                       "active_readback_verified": True, "existing_owner_gate_verified": True}
        member_receipt = {"schema": "NEW_A_MEMBER_PUBLICATION_V1", "source": ready,
                          "projection_sha256": marker["digest"], "published": True, "active_readback_verified": True}
        atomic_write(self.root / "latest-publication.json", publication)
        atomic_write(self.root / "latest-member-publication.json", member_receipt)
        class Database:
            def query(self, sql, params=()):
                return [{"digest": marker["digest"], "json": member_raw}]
            def close(self):
                pass
        with (patch.object(publisher, "WranglerD1", side_effect=lambda *a, **k: Database()),
              patch.object(operational_admission, "read_active_metadata", return_value=(row, manifest, "3" * 64)),
              patch.object(member_publisher, "read_member_marker", return_value=marker),
              patch.object(member_rollout, "_policy", return_value={"mode": "enabled", "revision": 1})):
            result = backlog._unpublished_primary(self.repo, self.root, self.run, {"nodePath": "synthetic"})
            self.assertEqual(result["ready"], ready)
            self.assertLess(result["ready"]["as_of"], self.run["latest_session"])
            self.assertEqual(read(self.root / "latest-publication.json"), publication)
            invalid = {**publication, "source_version": "f" * 64}
            atomic_write(self.root / "latest-publication.json", invalid)
            with self.assertRaisesRegex(ValueError, "predecessor owner primary differs"):
                backlog._unpublished_primary(self.repo, self.root, self.run, {"nodePath": "synthetic"})
            atomic_write(self.root / "latest-publication.json", publication)
            manifest["as_of"] = self.run["latest_session"]
            with self.assertRaisesRegex(ValueError, "predecessor owner primary differs"):
                backlog._unpublished_primary(self.repo, self.root, self.run, {"nodePath": "synthetic"})


if __name__ == "__main__":
    unittest.main()
