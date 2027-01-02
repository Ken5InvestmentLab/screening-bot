"""Local-only provenance, ownership and reconciliation checks."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from weak_early_beta.new_a import member_push_host as host, member_push_late_recovery as recovery
from weak_early_beta.new_a.files import atomic_write, digest, file_sha, read

DAY = "2026-12-30"
SOURCE = {"status": "READY", "dataset_id": "a-" + "a" * 24, "revision": 49,
          "as_of": DAY, "source_version": "c" * 64}
OLD = {"source_commit": "d" * 40, "version_id": "12345678-1111-2222-3333-1234567890ab"}
SNAPSHOT = "6" * 64
PROJECTION = "4" * 64


class LateMemberPushTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.root = self.base / "private"
        self.runtime = self.base / "runtime"
        self.root.mkdir()
        self.runtime.mkdir()
        self.document = {
            "source_commit": OLD["source_commit"], "worker_version": OLD["version_id"],
            "projection_sha256": PROJECTION,
            "plan": {"source": SOURCE, "for_date": "2027-01-04", "plans": {
                f"{level}:{mask}": {"entry": 1, "entry_ex": 0, "exit": 0, "rights": 0, "earnings": 0}
                for level in host._LEVELS for mask in range(4)}}}
        atomic_write(self.root / host._PLAN, self.document)
        self.owner = {"published": True, "active_readback_verified": True, "existing_owner_gate_verified": True,
                      "snapshot_sha256": SNAPSHOT, "dataset_id": SOURCE["dataset_id"],
                      "revision": SOURCE["revision"], "source_version": SOURCE["source_version"]}
        self.member = {"schema": "NEW_A_MEMBER_PUBLICATION_V1", "published": True,
                       "active_readback_verified": True, "same_generation_replay": False, "source": SOURCE,
                       "projection_sha256": PROJECTION, "worker_version_id": OLD["version_id"],
                       "notice_plan_sha256": file_sha(self.root / host._PLAN)}
        self.prior = {"identity": "NEW_A_UNPUBLISHED_FUNDAMENTAL_DELIVERY_V1", "productionPublished": True,
                      "detectionExecuted": False, "ownerPublication": self.owner, "memberPublication": self.member,
                      "source_commit": OLD["source_commit"], "workerBeforeNotification": OLD,
                      "new_a": {"owner_publication_verified": True, "snapshot_sha256": SNAPSHOT,
                                "dataset_id": SOURCE["dataset_id"], "source_version": SOURCE["source_version"]}}
        self.terminal = {"ok": True, "status": "COMPLETE", "productionPublished": True, "analysisComplete": True,
                         "notificationReconciliation": {"dry_run": True, "pending_discord_messages": 0,
                           "snapshot_sha256": SNAPSHOT, "fundamental_readiness": {
                             "ready": True, "owner_source": SOURCE, "member_projection_sha256": PROJECTION,
                             "required": 7, "verified": 7, "publication_verified": 7}}}

    def plan(self):
        return recovery._plan(self.root, self.prior, self.owner, self.member, SNAPSHOT, self.terminal)

    def test_original_plan_is_pinned_and_never_mutated(self):
        self.assertEqual(self.plan(), self.document)
        self.assertEqual(read(self.root / host._PLAN), self.document)
        atomic_write(self.root / host._PLAN, {**self.document, "worker_version": "other"})
        with self.assertRaisesRegex(ValueError, "plan changed"):
            self.plan()

    def test_publication_and_discord_must_both_be_proven(self):
        for key, value in (("productionPublished", False), ("detectionExecuted", True),
                           ("source_commit", "e" * 40)):
            with self.subTest(key=key), patch.dict(self.prior, {key: value}):
                with self.assertRaises(ValueError):
                    self.plan()
        for key, value in (("verified", 6), ("publication_verified", 6), ("ready", False),
                           ("owner_source", {**SOURCE, "revision": 50})):
            proof = self.terminal["notificationReconciliation"]["fundamental_readiness"]
            with self.subTest(key=key), patch.dict(proof, {key: value}):
                with self.assertRaises(ValueError):
                    self.plan()

    def test_rebound_receipt_uses_original_plan_and_requires_current_release(self):
        release = {"source_commit": "e" * 40, "version_id": "87654321-1111-2222-3333-1234567890ab"}
        current = {**self.member, "same_generation_replay": True, "worker_version_id": release["version_id"]}
        del current["notice_plan_sha256"]
        document = recovery._plan(self.root, self.prior, self.owner, current, SNAPSHOT, self.terminal)
        self.assertEqual(document, self.document)
        self.assertEqual(read(self.root / host._PLAN), self.document)
        marker = {"identity": host._identity(SOURCE), "digest": PROJECTION}
        policy = {"mode": "enabled", "source_commit": release["source_commit"],
                  "worker_version_id": release["version_id"]}
        recovery._current_member(current, release, SOURCE, marker, policy)
        for change in ({"worker_version_id": OLD["version_id"]}, {"published": False},
                       {"source": {**SOURCE, "revision": 50}}, {"projection_sha256": "9" * 64}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                recovery._current_member({**current, **change}, release, SOURCE, marker, policy)
        for change in ({"source": {**SOURCE, "revision": 50}}, {"projection_sha256": "9" * 64},
                       {"notice_plan_sha256": "9" * 64}, {"same_generation_replay": False}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                recovery._plan(self.root, self.prior, self.owner, {**current, **change}, SNAPSHOT, self.terminal)
        with self.assertRaises(ValueError):
            recovery._current_member(current, release, SOURCE, marker, {**policy, "mode": "off"})
        with self.assertRaises(ValueError):
            recovery._current_member(current, release, SOURCE, {**marker, "digest": "9" * 64}, policy)

    def test_archived_origin_must_match_exactly(self):
        folder = self.runtime / "fundamental-backlog" / "claim" / "delivery" / "attempt"
        folder.mkdir(parents=True)
        atomic_write(folder / "result.json", self.prior)
        archive = self.runtime / "late-notifications" / "12345678-1111-2222-3333-1234567890ab"
        archive.mkdir(parents=True)
        atomic_write(archive / "prior-result.json", self.prior)
        terminal = {"identity": "NEW_A_LATE_NOTIFICATION_DELIVERY_V1",
                    "prior_result_file": str(archive / "prior-result.json"),
                    "prior_result_sha256": file_sha(archive / "prior-result.json")}
        prior, paths = recovery._prior_publication(self.runtime, terminal)
        self.assertEqual(prior, self.prior)
        self.assertEqual(len(paths), 2)
        atomic_write(folder / "result.json", {**self.prior, "productionPublished": False})
        with self.assertRaises(ValueError):
            recovery._prior_publication(self.runtime, terminal)

    def test_arbitration_requires_current_parent_and_no_other_owner(self):
        pinfile = self.runtime / "task-entry.lock"
        record = {"schema": "CLOUD_TASK_ENTRY_ARBITRATION_V1", "owner_kind": "RETAINED_LATE_MEMBER_PUSH",
                  "pid": os.getppid(), "nonce": "12345678-1111-2222-3333-1234567890ab"}
        atomic_write(pinfile, record)
        recovery._arbitration(self.runtime, file_sha(pinfile))
        (self.runtime / "daily.lock").write_text("other", encoding="utf8")
        with self.assertRaisesRegex(ValueError, "another daily owner"):
            recovery._arbitration(self.runtime, file_sha(pinfile))
        (self.runtime / "daily.lock").unlink()
        atomic_write(pinfile, {**record, "pid": os.getppid() + 1})
        with self.assertRaisesRegex(ValueError, "different task owner"):
            recovery._arbitration(self.runtime, file_sha(pinfile))

    def test_execution_refuses_unproven_or_other_attempt_before_dispatch(self):
        with patch.object(recovery, "_arbitration"), \
             patch.object(recovery, "prepare", return_value=(self.document, SNAPSHOT, lambda: None)), \
             patch.object(recovery, "_start", side_effect=ValueError("unknown")), \
             patch.object(host, "_deliver") as deliver:
            with self.assertRaisesRegex(ValueError, "unknown"):
                recovery.execute(self.base, self.runtime, "a" * 64)
            deliver.assert_not_called()
        folder = self.runtime / "daily-claim"
        folder.mkdir()
        atomic_write(folder / "member-push-claimed.json", {"date": DAY})
        with patch.object(recovery, "_arbitration"), \
             patch.object(recovery, "prepare", return_value=(self.document, SNAPSHOT, lambda: None)), \
             patch.object(recovery, "_start", return_value={"remaining": 1}), \
             patch.object(host, "_deliver") as deliver:
            with self.assertRaisesRegex(ValueError, "other member push"):
                recovery.execute(self.base, self.runtime, "a" * 64)
            deliver.assert_not_called()

    def test_interrupted_claim_is_immutable_and_resume_requires_a_new_owner(self):
        result = {"status": "verified", "counts": dict.fromkeys(host._OUTCOMES, 0)}
        with patch.object(recovery, "_arbitration"), \
             patch.object(recovery, "prepare", return_value=(self.document, SNAPSHOT, lambda: None)), \
             patch.object(recovery, "_start", return_value={"remaining": 1}), \
             patch.object(host, "_deliver", side_effect=[TimeoutError(), result]) as deliver:
            with self.assertRaises(TimeoutError):
                recovery.execute(self.base, self.runtime, "a" * 64)
            journal = recovery._journal(self.runtime, self.document)
            original = (journal / "claim.json").read_bytes()
            self.assertEqual(read(journal / "claim.json")["plan_sha256"], digest(self.document))
            self.assertFalse((journal / "result.json").exists())
            with self.assertRaisesRegex(ValueError, "already attempted"):
                recovery.execute(self.base, self.runtime, "a" * 64)
            self.assertEqual(recovery.execute(self.base, self.runtime, "b" * 64), result)
            self.assertEqual((journal / "claim.json").read_bytes(), original)
            self.assertTrue((journal / ("attempt-" + "b" * 64 + ".json")).exists())
            self.assertEqual(recovery.execute(self.base, self.runtime, "c" * 64), {"status": "already-accounted"})
            self.assertEqual(deliver.call_count, 2)

    def test_unknown_history_blocks_resume_before_writing(self):
        with patch.object(recovery, "_arbitration"), \
             patch.object(recovery, "prepare", return_value=(self.document, SNAPSHOT, lambda: None)), \
             patch.object(recovery, "_start", return_value={"remaining": 1}), \
             patch.object(host, "_deliver", side_effect=TimeoutError()):
            with self.assertRaises(TimeoutError):
                recovery.execute(self.base, self.runtime, "a" * 64)
        journal = recovery._journal(self.runtime, self.document)
        with patch.object(recovery, "_arbitration"), \
             patch.object(recovery, "prepare", return_value=(self.document, SNAPSHOT, lambda: None)), \
             patch.object(recovery, "_start", side_effect=ValueError("unknown history")), \
             patch.object(host, "_deliver") as deliver:
            with self.assertRaisesRegex(ValueError, "unknown history"):
                recovery.execute(self.base, self.runtime, "b" * 64)
            self.assertFalse((journal / ("attempt-" + "b" * 64 + ".json")).exists())
            deliver.assert_not_called()
        atomic_write(journal / "claim.json", {"schema": "tampered"})
        with self.assertRaises(ValueError):
            recovery._journal_state(self.runtime, self.document, SNAPSHOT)


if __name__ == "__main__":
    unittest.main()
