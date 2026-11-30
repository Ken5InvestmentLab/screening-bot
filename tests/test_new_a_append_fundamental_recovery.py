"""An append receipt never turns a stopped runner into a successful daily."""

import json
import hashlib
from pathlib import Path
import sqlite3
import unittest
from unittest.mock import patch

from tests import test_new_a_fundamentals as fixture_module
from weak_early_beta.new_a import fundamental_append_recovery as recovery
from weak_early_beta.new_a.files import atomic_write, digest, file_sha, read
from weak_early_beta.new_a.fundamentals import make_claim, stage


class AppendFundamentalRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixture_module.NewAFundamentalTests()
        self.fixture.day = "2026-11-30"
        self.fixture.episode = "3133|2026-11-30|test-episode"
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        f = self.fixture
        self.repo, self.root, self.runtime = f.repo, f.root, f.runtime
        (self.runtime / "daily.lock").unlink()
        self.started = "2026-11-30T08:00:00Z"
        atomic_write(self.runtime / "daily-latest.json", {
            "startedAt": self.started, "date": f.day, "ok": False, "stage": "detection", "completedAt": None,
        })
        run = read(self.root / "latest-run.json")
        run.pop("delayed_recovery")
        run.update(fundamentals="NOT_REQUESTED", selector_rows_latest=1)
        atomic_write(self.root / "latest-run.json", run)
        self.ready = {"status": "READY", "dataset_id": "a-" + "d" * 24, "revision": 21,
                      "as_of": f.day, "source_version": run["source_version"]}
        publication = {"schema": "NEW_A_PRIVATE_PUBLICATION_RECEIPT_V1", **self.ready,
                       "snapshot_sha256": run["snapshot_sha256"], "published": True,
                       "active_readback_verified": True, "existing_owner_gate_verified": True,
                       "manifest_sha256": file_sha(f.base / "manifest.json")}
        publication.pop("status")
        atomic_write(self.root / "latest-publication.json", publication)
        self.member = {"schema": "NEW_A_MEMBER_PUBLICATION_V1", "source": self.ready,
                       "projection_sha256": "f" * 64, "published": True, "active_readback_verified": True}
        atomic_write(self.root / "latest-member-publication.json", self.member)
        db = sqlite3.connect(self.root / "notification-outbox.sqlite")
        for table in ("new_a_delivery", "new_a_discord_batch"):
            db.execute("CREATE TABLE " + table + " (status TEXT)")
            db.execute("INSERT INTO " + table + " VALUES ('SENT')")
        db.commit()
        db.close()
        atomic_write(self.repo / ".cache/weak_early_beta/daily-runner.config.json", {
            "repoPath": str(self.repo), "runtimeDir": str(self.runtime), "nodePath": "synthetic-node",
        })
        self.folder = self.repo / "append-evidence"
        self.folder.mkdir()
        self.completion = self.folder / "append-completion.json"
        (self.folder / "stopped-owned-daily.lock").write_text(self.started, encoding="utf-8")
        stop = {"schema": "CLOUD_OWNER_REQUESTED_STOP_RECONCILIATION_V1", "processes_absent": True,
                "original_progress_preserved": True, "original_completion_claimed": False,
                "automatic_recovery_reservation_reset": False, "stopped_run": self.started,
                "original_run": "2026-11-30T07:00:00Z",
                "progress_sha256": file_sha(self.runtime / "daily-latest.json"),
                "lock_sha256": file_sha(self.folder / "stopped-owned-daily.lock")}
        atomic_write(self.folder / "stopped-owned-daily.lock.json", stop)
        atomic_write(self.folder / "append-native-owner.json", {"test": "retained-native-owner-proof"})
        for action, result in (
            ("detect", run), ("owner", publication), ("member", self.member), ("preview", {}),
            ("send", {"dry_run": False, "date": f.day, "pending_discord_messages": 0,
                      "snapshot_sha256": run["snapshot_sha256"]}),
        ):
            atomic_write(self.folder / f"owner-append-{action}.json", {
                "schema": "CLOUD_OWNER_APPEND_STAGE_V1", "action": action, "date": f.day,
                "ok": True, "completedAt": "2026-11-30T09:00:00Z", "source_commit": "e" * 40,
                "automatic_retry_counter_reset": False, "originalRunId": stop["original_run"],
                "ownerStopSha256": file_sha(self.folder / "stopped-owned-daily.lock.json"),
                "nativeOwnerReadbackSha256": file_sha(self.folder / "append-native-owner.json"), "result": result,
            })
        audit = {"source": self.ready, "primary_readback_verified": True}
        notices = {"published_generation_unchanged": self.ready, "past_notification_resends": 0,
                   "messages": [{"exact_message_readback": True}]}
        for name, data in (("final-readback.json", audit), ("notification-readback.json", notices),
                           ("free-paid-parity.json", {}), ("frozen-closed-economics.json", {})):
            atomic_write(self.folder / "final-publication" / name, data)
        self.repin_completion()
        primary = {"ready": self.ready, "owner_active_sha256": "a" * 64,
                   "member": {"identity": json.dumps(self.ready), "digest": "f" * 64}}
        self.real_primary = recovery._primary
        self.primary = patch.object(recovery, "_primary", return_value=primary)
        self.primary_mock = self.primary.start()
        self.addCleanup(self.primary.stop)
        self.approved = patch("weak_early_beta.new_a.fundamentals.approved_recovery_source", return_value="e" * 40)
        self.approved_mock = self.approved.start()
        self.addCleanup(self.approved.stop)

    def repin_completion(self):
        atomic_write(self.completion, {
            "schema": recovery.COMPLETION, "date": "2026-11-30", "source_commit": "e" * 40,
            "completed_at": "2026-11-30T09:15:00Z", "original_stopped_runner_completion_rewritten": False,
            "past_notification_resends": 0, "new_fundamental_research": "NOT_REQUESTED_EXISTING_386_RETAINED",
            "new_detections": 1, "no_owned_daily_lock": True,
            "evidence": {name: {"file": str(self.folder / name), "sha256": file_sha(self.folder / name)}
                         for name in recovery.EVIDENCE},
        })

    def begin(self, **kwargs):
        return recovery.begin(self.repo, self.runtime, "2026-11-30", self.completion, **kwargs)

    def test_append_imports_exactly_one_without_rewriting_stopped_daily_snapshot_or_sent(self):
        f = self.fixture
        frozen = [self.runtime / "daily-latest.json", f.target / "snapshot.json", self.root / "notification-outbox.sqlite"]
        pins = [file_sha(p) for p in frozen]
        prepared = self.begin()
        claim = read(prepared["claimPath"])
        self.assertEqual(claim["claimedCount"], 1)
        self.assertFalse((self.runtime / "daily.lock").exists())
        self.assertGreaterEqual(self.primary_mock.call_count, 2)
        again = stage(self.repo, self.runtime, f.day, self.started, "prepare",
                      "2099-01-01T00:00:00Z", recovery_sha256=prepared["leaseSha256"])
        self.assertEqual(read(again["claimPath"]), claim)
        sha = f.emit_reports(again, [f.report(claim["alerts"][0])])
        result = stage(self.repo, self.runtime, f.day, self.started, "finish", reports_sha256=sha,
                       recovery_sha256=prepared["leaseSha256"])
        self.assertEqual((result["status"], result["imported"], result["posted"]), ("COMPLETE", 1, 0))
        self.assertEqual([file_sha(p) for p in frozen], pins)
        self.assertFalse(read(self.runtime / "daily-latest.json")["ok"])

    def test_rejects_missing_changed_or_unsuccessful_append_evidence_before_claim(self):
        f = self.fixture
        target = self.folder / "owner-append-send.json"
        original = target.read_bytes()
        value = read(target)
        value["ok"] = False
        atomic_write(target, value)
        with self.assertRaisesRegex(ValueError, "completion evidence changed"):
            self.begin()
        self.repin_completion()
        with self.assertRaisesRegex(ValueError, "successful append stage"):
            self.begin()
        target.write_bytes(original)
        self.repin_completion()
        target.unlink()
        with self.assertRaises(FileNotFoundError):
            self.begin()
        self.assertFalse((f.target / "fundamental-analysis/claim.json").exists())

    def test_rejects_fake_success_changed_current_primary_or_unresolved_delivery(self):
        daily = self.runtime / "daily-latest.json"
        original = daily.read_bytes()
        value = read(daily)
        value.update(ok=True, completedAt="2026-11-30T09:00:00Z")
        atomic_write(daily, value)
        with self.assertRaisesRegex(ValueError, "stopped daily differs"):
            self.begin()
        daily.write_bytes(original)
        self.primary_mock.return_value["ready"] = {**self.ready, "revision": 22}
        with self.assertRaisesRegex(ValueError, "current primary generation"):
            self.begin()
        self.primary_mock.return_value["ready"] = self.ready
        db = sqlite3.connect(self.root / "notification-outbox.sqlite")
        db.execute("UPDATE new_a_delivery SET status='ATTEMPTED'")
        db.commit()
        db.close()
        with self.assertRaisesRegex(ValueError, "unresolved delivery"):
            self.begin()

    def test_lease_rejects_changed_claim_stopped_daily_source_or_new_daily_owner(self):
        prepared = self.begin()
        claim_path = Path(prepared["claimPath"])
        original = claim_path.read_bytes()
        claim_path.write_text("{}", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "retained append claim changed"):
            stage(self.repo, self.runtime, "2026-11-30", self.started, "prepare",
                  recovery_sha256=prepared["leaseSha256"])
        claim_path.write_bytes(original)
        self.approved_mock.return_value = "f" * 40
        with self.assertRaisesRegex(ValueError, "selected source changed"):
            stage(self.repo, self.runtime, "2026-11-30", self.started, "prepare",
                  recovery_sha256=prepared["leaseSha256"])
        self.approved_mock.return_value = "e" * 40
        (self.runtime / "daily.lock").write_text("new daily owner", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "active work differs"):
            stage(self.repo, self.runtime, "2026-11-30", self.started, "prepare",
                  recovery_sha256=prepared["leaseSha256"])

    def research(self):
        f = self.fixture
        run = read(self.root / "latest-run.json")
        claim = make_claim(read(f.target / "snapshot.json"), [f.row], "2026-11-30T09:30:00Z")
        folder = self.repo / "research-only"
        path = folder / "claim.json"
        atomic_write(path, claim)
        atomic_write(folder / "origin.json", {
            "schema": "CLOUD_APPEND_RESEARCH_ONLY_CLAIM_V1", "research_started_at": claim["analysisStartedAt"],
            "claim_sha256": file_sha(path), "claim_path": str(path), "date": f.day,
            "snapshot_file": run["snapshot_file"], "snapshot_sha256": run["snapshot_sha256"],
            "producer_sha256": file_sha(self.root / "latest-run.json"),
            "source_version": run["source_version"], "bundle_directory": run["bundle_directory"],
            "production_claim_created": False, "production_imported": False,
            "detection_executed": False, "notifications_sent": 0,
        })
        return path, claim

    def test_out_only_research_claim_keeps_its_actual_cutoff_and_rejects_different_scope(self):
        path, claim = self.research()
        prepared = self.begin(research_claim=path)
        self.assertEqual(read(prepared["claimPath"]), claim)
        (self.runtime / "fundamental-recovery.lock").unlink()
        self.assertEqual(read(self.begin(research_claim=path)["claimPath"]), claim)
        (self.runtime / "fundamental-recovery.lock").unlink()
        bad = read(path)
        bad["alerts"][0]["symbolCode"] = "9999"
        atomic_write(path, bad)
        origin = read(path.parent / "origin.json")
        origin["claim_sha256"] = file_sha(path)
        atomic_write(path.parent / "origin.json", origin)
        with self.assertRaisesRegex(ValueError, "exact detection batch"):
            self.begin(research_claim=path)

    def test_foreign_recovery_lease_is_preserved(self):
        lock = self.runtime / "fundamental-recovery.lock"
        lock.write_text("another owner", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "another recovery owner"):
            self.begin()
        self.assertEqual(lock.read_text(encoding="utf-8"), "another owner")

    def test_current_both_primary_reads_are_mandatory_and_member_bytes_are_verified(self):
        manifest_text = (self.fixture.base / "manifest.json").read_bytes().decode("utf-8")
        ready = self.ready
        member_identity = json.dumps(ready, separators=(",", ":"))
        member_text = json.dumps({"source": ready}, separators=(",", ":")) + "\n"
        member_sha = hashlib.sha256(member_text.encode()).hexdigest()
        atomic_write(self.root / "latest-member-publication.json", {
            **self.member, "projection_sha256": member_sha,
        })
        state = {"member_text": member_text, "member_identity": member_identity, "owner_exists": True}
        adapters = []

        class FakeDB:
            def __init__(self, repo, folder, **kwargs):
                self.binding = kwargs.get("binding", "CLOUD_DB")
                self.options = kwargs
                self.closed = False
                adapters.append(self)

            def query(self, sql, params=()):
                if self.binding == "CLOUD_DB":
                    return [{"dataset_id": ready["dataset_id"], "revision": ready["revision"], "status": "READY",
                             "source_version": ready["source_version"], "manifest_json": manifest_text,
                             "manifest_sha256": hashlib.sha256(manifest_text.encode()).hexdigest()}] if state["owner_exists"] else []
                if "private_projection_ready" in sql:
                    return [{"identity": state["member_identity"], "digest": member_sha}]
                return [{"digest": member_sha, "json": state["member_text"]}]

            def close(self):
                self.closed = True

        run = read(self.root / "latest-run.json")
        with patch("weak_early_beta.new_a.publisher.WranglerD1", FakeDB):
            result = self.real_primary(self.repo, self.root, run, {"nodePath": "synthetic-node"})
            self.assertEqual(result["ready"], ready)
            self.assertTrue(adapters[0].options["require_primary"])
            self.assertEqual(adapters[1].binding, "CLOUD_MEMBER_DB")
            state["member_text"] = member_text + " "
            with self.assertRaisesRegex(ValueError, "member manifest integrity"):
                self.real_primary(self.repo, self.root, run, {"nodePath": "synthetic-node"})
            state["member_text"] = member_text
            state["member_identity"] = json.dumps({**ready, "revision": 22}, separators=(",", ":"))
            with self.assertRaisesRegex(ValueError, "current member primary"):
                self.real_primary(self.repo, self.root, run, {"nodePath": "synthetic-node"})
            state["owner_exists"] = False
            with self.assertRaisesRegex(ValueError, "active D1 state unavailable"):
                self.real_primary(self.repo, self.root, run, {"nodePath": "synthetic-node"})
        self.assertTrue(all(adapter.closed for adapter in adapters))

    def test_primary_race_under_lease_cleans_only_own_lease_before_claim_creation(self):
        expected = self.primary_mock.return_value
        self.primary_mock.side_effect = [expected, {**expected, "owner_active_sha256": "b" * 64}]
        with self.assertRaisesRegex(ValueError, "frozen append, producer, primary or SENT"):
            self.begin()
        self.assertFalse((self.runtime / "fundamental-recovery.lock").exists())
        self.assertFalse((self.fixture.target / "fundamental-analysis/claim.json").exists())

    def test_edited_stopped_receipt_with_same_status_and_unselected_source_are_rejected(self):
        daily = self.runtime / "daily-latest.json"
        original = daily.read_bytes()
        atomic_write(daily, {**read(daily), "invented": "later edit"})
        with self.assertRaisesRegex(ValueError, "original stopped daily differs"):
            self.begin()
        daily.write_bytes(original)
        self.approved_mock.side_effect = ValueError("selected approved source unavailable")
        with self.assertRaisesRegex(ValueError, "selected approved source unavailable"):
            self.begin()
        self.assertFalse((self.fixture.target / "fundamental-analysis/claim.json").exists())


if __name__ == "__main__":
    unittest.main()
