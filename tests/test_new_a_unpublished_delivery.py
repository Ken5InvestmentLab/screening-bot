"""Real local claims/receipts with isolated publication and transport boundaries."""
from contextlib import contextmanager, redirect_stderr
from io import StringIO
import json
from pathlib import Path
from unittest.mock import patch
import unittest

from tests import test_new_a_fundamentals as fixtures
from weak_early_beta.new_a import cloud_worker_release_readback, fundamental_unpublished_delivery as delivery
from weak_early_beta.new_a import member_publication, member_push_recovery, member_rollout
from weak_early_beta.new_a.files import atomic_write, file_sha, read
from weak_early_beta.new_a.fundamental_unpublished_delivery import continue_delivery, verified_research, SCHEMA


class UnpublishedDeliveryTests(unittest.TestCase):
    def setUp(self):
        f = fixtures.NewAFundamentalTests(methodName="runTest")
        f.setUp()
        self.addCleanup(f.doCleanups)
        self.f = f
        prepared = f.prepare()
        self.claim_path = Path(prepared["claimPath"])
        self.prepared = prepared
        self.origin = f.runtime / "original-archive/result.json"
        atomic_write(self.origin, {"startedAt": f.start, "date": f.day, "ok": False})
        self.original = self.origin.read_bytes()
        latest = f.runtime / "daily-latest.json"
        latest.write_bytes(self.original)
        work = f.runtime / "fundamental-backlog/actual-lease"
        work.mkdir(parents=True)
        self.value = {"repo": f.repo, "runtime": f.runtime, "root": f.root, "config": {"nodePath": "synthetic"},
                      "arbitration_sha256": "a" * 64,
                      "ctx": {"day": f.day, "claim": read(self.claim_path), "claim_path": self.claim_path,
                              "snapshot": read(f.target / "snapshot.json"), "snapshot_file": f.target / "snapshot.json"},
                      "lease": {"work": str(work), "source_commit": "e" * 40, "origin_file": str(self.origin),
                                "origin_sha256": file_sha(self.origin), "claim_sha256": file_sha(self.claim_path),
                                "snapshot_sha256": file_sha(f.target / "snapshot.json")}}
        lease_file = work / "admitted-unpublished-lease.json"
        atomic_write(lease_file, self.value["lease"])
        self.value["lease_sha256"] = file_sha(lease_file)
        self.web_status = "complete"
        self.web_action = None
        self.calls = []
        self.ready = {"status": "READY", "as_of": f.day, "dataset_id": "a-fixture", "source_version": "c" * 64, "revision": 8}
        self.transport_pending = True
        self.unknown = False

    def complete(self):
        atomic_write(self.f.runtime / "daily-latest.json", {"startedAt": self.f.start, "date": self.f.day, "stage": "fundamental"})
        self.f.finish(self.f.emit_reports(self.prepared, [self.f.report(self.value["ctx"]["claim"]["alerts"][0])]))
        (self.f.runtime / "daily-latest.json").write_bytes(self.original)
        self.ready["source_version"] = read(self.f.root / "latest-run.json")["source_version"]

    def owner(self, *, expected_revision):
        self.assertEqual(expected_revision, self.ready["revision"])
        self.calls.append("owner")
        return {"published": True, "active_readback_verified": True, "existing_owner_gate_verified": True,
                "as_of": self.f.day, "snapshot_sha256": self.value["ctx"]["snapshot"]["payload_sha256"],
                "dataset_id": self.ready["dataset_id"], "source_version": self.ready["source_version"]}

    def member(self):
        self.calls.append("member")
        return {"published": True, "active_readback_verified": True, "source": self.ready}

    def notify(self, *, dry_run, reconcile_only=False):
        self.calls.append("GET-reconcile" if reconcile_only else "preview" if dry_run else "POST")
        if reconcile_only and self.unknown:
            raise ValueError("existing unknown ATTEMPTED outcome")
        if not dry_run and not reconcile_only:
            self.transport_pending = False
        return {"date": self.f.day, "pending_discord_messages": int(self.transport_pending),
                "external_sends": int(not dry_run and not reconcile_only)}

    def prepare_push(self, *args, **kwargs):
        test = self
        class Prepared:
            def reconcile(self):
                return {"status": test.web_status, "common_ready": True, "receipt": {}}
            def send(self):
                test.calls.append("WEB")
                if test.web_action:
                    test.web_action()
                test.web_status = "complete"
                return {"status": "complete", "common_ready": True, "receipt": {}}
        return Prepared()

    def deliver(self):
        with patch("weak_early_beta.new_a.fundamental_unpublished_delivery.guard"), patch(
                "weak_early_beta.new_a.fundamental_unpublished_delivery.verify_primaries", return_value=self.ready), patch(
                "weak_early_beta.new_a.fundamental_unpublished_delivery.verify_live_worker", return_value="e" * 64), patch(
                "weak_early_beta.new_a.fundamental_unpublished_delivery.notification_date_current", return_value=True):
            return continue_delivery(self.value, object(), object(), notify=self.notify,
                                     publish_owner=self.owner, publish_member=self.member, prepare_push=self.prepare_push)

    def test_incomplete_receipt_never_calls_publication_or_transport(self):
        with patch.object(member_push_recovery, "after_continuation") as push:
            with self.assertRaisesRegex(ValueError, "all retained fundamentals"):
                self.deliver()
            push.assert_not_called()
        self.assertEqual(self.calls, [])

        self.assertEqual(self.origin.read_bytes(), self.original)

    def test_recovery_batches_each_approval_separately_and_rechecks_the_worker(self):
        repo = self.f.repo
        release = {"source_commit": self.value["lease"]["source_commit"], "version_id": "fixture-worker"}
        old = {**self.ready, "as_of": "2026-11-17"}
        active = "7" * 64
        marker = {"identity": json.dumps(old), "digest": "8" * 64}
        policy = {"mode": "enabled", "worker_version_id": release["version_id"],
                  "source_commit": release["source_commit"]}
        self.value["lease"]["primary"] = {"ready": old, "owner_active_sha256": active,
                                           "member": marker, "member_policy": policy}
        events = []

        @contextmanager
        def blobs(path):
            self.assertEqual(path, repo)
            events.append("begin")
            yield
            events.append("end")

        def approved(path):
            self.assertEqual(path, repo)
            self.assertEqual(events[-1], "begin")
            events.append("approve")
            return release

        def observed(path, current, *, unpublished_recovery):
            self.assertEqual((path, current), (repo, release))
            self.assertIs(unpublished_recovery, True)
            self.assertEqual(events[-1], "end")
            events.append("observe")
            return {"active_owner_sha256": active}

        with (patch.object(member_publication, "approval_blobs", side_effect=blobs),
              patch.object(member_publication, "ordinary_runtime_release", side_effect=approved),
              patch.object(member_rollout, "_policy", return_value=policy),
              patch.object(delivery, "read_member_marker", return_value=marker),
              patch.object(delivery, "read_active_metadata", return_value=(old, old, active)) as primary,
              patch.object(cloud_worker_release_readback, "read_active_production_release", side_effect=observed)):
            self.assertEqual(delivery.verify_primaries(self.value, object(), object()), old)
            self.assertEqual(delivery.verify_live_worker(self.value, object()), {"active_owner_sha256": active})
        one_check = ["begin", "approve", "end"]
        self.assertEqual(events, one_check * 2 + ["observe"] + one_check)
        self.assertEqual(primary.call_count, 3)

    def test_approval_change_after_recovery_probe_is_not_cached(self):
        original = {"source_commit": self.value["lease"]["source_commit"], "version_id": "old"}
        active = "7" * 64
        with (patch.object(member_publication, "approval_blobs") as batch,
              patch.object(member_publication, "ordinary_runtime_release",
                           side_effect=[original, {**original, "version_id": "different"}]),
              patch.object(delivery, "read_active_metadata", return_value=({}, {}, active)),
              patch.object(cloud_worker_release_readback, "read_active_production_release",
                           return_value={"active_owner_sha256": active})):
            with self.assertRaisesRegex(ValueError, "raced"):
                delivery.verify_live_worker(self.value, object())
            self.assertEqual(batch.call_count, 2)

    def test_management_permission_denied_keeps_unpublished_archive_without_side_effects(self):
        self.complete()
        release = {"source_commit": self.value["lease"]["source_commit"]}
        with (patch.object(delivery, "guard"), patch.object(delivery, "verify_primaries", return_value=self.ready),
              patch.object(delivery, "_verified_release", return_value=release),
              patch.object(delivery, "read_active_metadata", return_value=({}, {}, "7" * 64)),
              patch.object(cloud_worker_release_readback, "read_active_production_release",
                           side_effect=PermissionError("refused")) as status):
            with self.assertRaises(PermissionError):
                continue_delivery(self.value, object(), object(), notify=self.notify,
                                  publish_owner=self.owner, publish_member=self.member, prepare_push=self.prepare_push)
        status.assert_called_once_with(self.f.repo, release, unpublished_recovery=True)
        self.assertEqual(self.calls, [])
        self.assertEqual(self.origin.read_bytes(), self.original)
        self.assertEqual((self.f.runtime / "daily-latest.json").read_bytes(), self.original)
        attempts = list(Path(self.value["lease"]["work"]).glob("delivery/*/result.json"))
        self.assertEqual(len(attempts), 1)
        self.assertEqual(read(attempts[0])["status"], "RECONCILE_RETAINED_STAGES")

    def test_complete_continuation_orders_normal_stages_and_preserves_original_failure(self):
        self.complete()
        result = self.deliver()
        self.assertEqual(self.calls, ["owner", "member", "GET-reconcile", "preview", "GET-reconcile", "preview", "POST", "preview"])
        self.assertTrue(result["ok"])
        self.assertEqual(result["identity"], SCHEMA)
        self.assertFalse(result["detectionExecuted"])
        self.assertEqual(result["notificationsSent"], 1)
        self.assertEqual(self.origin.read_bytes(), self.original)
        self.assertEqual(read(self.f.runtime / "daily-latest.json"), result)

    def test_unknown_attempted_blocks_post_and_keeps_original_terminal(self):
        self.complete()
        self.unknown = True
        with patch.object(member_push_recovery, "after_continuation") as push:
            with self.assertRaisesRegex(ValueError, "parallel notification outcomes"):
                self.deliver()
            push.assert_not_called()
        self.assertEqual(self.calls, ["owner", "member", "GET-reconcile", "GET-reconcile"])
        self.assertEqual((self.f.runtime / "daily-latest.json").read_bytes(), self.original)

    def test_partial_delivery_keeps_first_boundary_and_never_republishes_or_resends(self):
        self.complete()
        self.web_status = "pending"
        def interrupted():
            self.web_status = "unknown"
            raise OSError("private transport error")
        self.web_action = interrupted
        with self.assertRaisesRegex(ValueError, "parallel notification outcomes"):
            self.deliver()
        self.assertEqual(self.calls.count("POST"), 1)
        self.assertEqual(self.calls.count("WEB"), 1)
        self.assertFalse(self.transport_pending)
        self.assertEqual((self.f.runtime / "daily-latest.json").read_bytes(), self.original)
        boundaries = list(Path(self.value["lease"]["work"]).glob("delivery/*/notification-boundary.json"))
        self.assertEqual(len(boundaries), 1)
        raw = boundaries[0].read_bytes()
        # A separate transport readback confirms the interrupted Web outcome.
        self.web_status = "complete"
        self.web_action = None
        result = self.deliver()
        self.assertTrue(result["ok"])
        self.assertEqual(self.calls.count("owner"), 1)
        self.assertEqual(self.calls.count("member"), 1)
        self.assertEqual(self.calls.count("POST"), 1)
        self.assertEqual(self.calls.count("WEB"), 1)
        self.assertEqual(boundaries[0].read_bytes(), raw)
        self.assertEqual(self.origin.read_bytes(), self.original)
        self.assertNotIn("private transport error", json.dumps(result))

    def test_already_sent_reconciliation_does_not_send_again(self):
        self.complete()
        self.transport_pending = False
        result = self.deliver()
        self.assertEqual(self.calls, ["owner", "member", "GET-reconcile", "preview", "GET-reconcile", "preview"])
        self.assertEqual(result["notificationsSent"], 0)

    def test_member_failure_prevents_any_notification_and_allows_exact_stage_retry(self):
        self.complete()
        with patch.object(self, "member", side_effect=ValueError("member interrupted")):
            with self.assertRaisesRegex(ValueError, "member interrupted"):
                self.deliver()
        self.assertEqual(self.calls, ["owner"])
        self.calls.clear()
        self.assertTrue(self.deliver()["ok"])
        self.assertEqual(self.origin.read_bytes(), self.original)

    def test_live_worker_failure_and_changed_terminal_stop_before_owner_mutation(self):
        self.complete()
        with patch("weak_early_beta.new_a.fundamental_unpublished_delivery.guard"), patch(
                "weak_early_beta.new_a.fundamental_unpublished_delivery.verify_primaries", return_value=self.ready), patch(
                "weak_early_beta.new_a.fundamental_unpublished_delivery.verify_live_worker", side_effect=ValueError("live Worker changed")):
            with self.assertRaisesRegex(ValueError, "live Worker changed"):
                continue_delivery(self.value, object(), object(), notify=self.notify,
                                  publish_owner=self.owner, publish_member=self.member, prepare_push=self.prepare_push)
        self.assertEqual(self.calls, [])
        atomic_write(self.f.runtime / "daily-latest.json", {"date": "2026-11-19", "other": True})
        with self.assertRaisesRegex(ValueError, "another daily terminal"):
            self.deliver()
        self.assertEqual(self.calls, [])

    def test_past_day_uses_the_verified_notification_path_without_research(self):
        self.complete()
        with patch("weak_early_beta.new_a.fundamental_unpublished_delivery.guard"), patch(
                "weak_early_beta.new_a.fundamental_unpublished_delivery.verify_primaries", return_value=self.ready), patch(
                "weak_early_beta.new_a.fundamental_unpublished_delivery.verify_live_worker", return_value="e" * 64), patch(
                "weak_early_beta.new_a.fundamental_unpublished_delivery.notification_date_current", return_value=False):
            result = continue_delivery(self.value, object(), object(), notify=self.notify,
                                       publish_owner=self.owner, publish_member=self.member, prepare_push=self.prepare_push)
        self.assertEqual(self.calls, ["owner", "member", "GET-reconcile", "preview", "GET-reconcile", "preview", "POST", "preview"])
        self.assertEqual(result["status"], "COMPLETE")
        self.assertTrue(result["ok"])
        self.assertTrue(result["productionPublished"])
        self.assertEqual(result['notificationsSent'], 1)
        self.assertEqual(self.origin.read_bytes(), self.original)

    def test_direct_delivery_requires_exact_saved_full_validation_and_finish(self):
        self.complete()
        f, ctx, lease = self.f, self.value["ctx"], self.value["lease"]
        work = Path(lease["work"])
        stage = f.repo / "scripts/windows/new-a-fundamental-stage.mjs"
        stage.parent.mkdir(parents=True)
        stage.write_bytes(b"// selected synthetic stage")
        folder = work / "fundamental-analysis"
        folder.mkdir()
        (folder / "claim.json").write_bytes(self.claim_path.read_bytes())
        saved = read(f.root / "fundamentals/verified" / (f.day + ".json"))
        atomic_write(folder / "reports.json", {"claimId": ctx["claim"]["claimId"], "reports": saved["reports"]})
        atomic_write(folder / "validation-targets.json", {"claimId": ctx["claim"]["claimId"], "pass": 0, "repairTargets": []})
        full = work / "fundamental-validation/legacy-0-full.stdout"
        atomic_write(full, {"ok": True, "posted": 0,
                           "results": [{"alertId": ctx["claim"]["alerts"][0]["alertId"], "dryRun": True}]})
        lease_sha = "e" * 64
        atomic_write(work / "research-result.json", {"schema": "NEW_A_BACKLOG_FULL_RESEARCH_RESULT_V1", "ok": True,
                     "claim_sha256": lease["claim_sha256"], "reports_sha256": file_sha(folder / "reports.json"),
                     "lease_sha256": lease_sha, "posted": 0, "stage_sha256": file_sha(stage),
                     "full_validation_stdout_sha256": file_sha(full)})
        atomic_write(work / "verified-result.json", {"schema": "NEW_A_RETAINED_FUNDAMENTAL_RECOVERY_V1", "ok": True,
                     "status": "VERIFIED_NOT_PUBLISHED", "day": f.day, "claimId": ctx["claim"]["claimId"],
                     "imported": 1, "posted": 0, "productionPublished": False, "detectionExecuted": False,
                     "receiptSha256": saved["sha256"]})
        verified_research(f.repo, f.root, work, lease, lease_sha, ctx)
        with self.assertRaisesRegex(ValueError, "full research bytes differ"):
            verified_research(f.repo, f.root, work, lease, "f" * 64, ctx)
        atomic_write(full, {"ok": True, "posted": 0, "results": []})
        with self.assertRaisesRegex(ValueError, "validation is incomplete"):
            verified_research(f.repo, f.root, work, lease, lease_sha, ctx)

    def test_midnight_crossing_after_preview_uses_one_verified_send(self):
        self.complete()
        with patch("weak_early_beta.new_a.fundamental_unpublished_delivery.guard"), patch(
                "weak_early_beta.new_a.fundamental_unpublished_delivery.verify_primaries", return_value=self.ready), patch(
                "weak_early_beta.new_a.fundamental_unpublished_delivery.verify_live_worker", return_value="e" * 64), patch(
                "weak_early_beta.new_a.fundamental_unpublished_delivery.notification_date_current", side_effect=[True, False]):
            result = continue_delivery(self.value, object(), object(), notify=self.notify,
                                       publish_owner=self.owner, publish_member=self.member, prepare_push=self.prepare_push)
        self.assertEqual(self.calls, ["owner", "member", "GET-reconcile", "preview", "GET-reconcile", "preview", "POST", "preview"])
        self.assertEqual(result["status"], "COMPLETE")
        self.assertTrue(result["ok"])


if __name__ == "__main__":
    unittest.main()
