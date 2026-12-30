"""Exercise the actual saved WAITING admission, claim and completion without a network."""
from pathlib import Path
import inspect
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from tests import test_new_a_fundamental_unpublished_origin as fixtures
from weak_early_beta.new_a import fundamental_backlog as backlog
from weak_early_beta.new_a import fundamental_unpublished_delivery as delivery
from weak_early_beta.new_a import member_push_host as host, member_push_recovery as push
from weak_early_beta.new_a.files import atomic_write, file_sha, read
from weak_early_beta.new_a.fundamentals import retain_verified_for_publication
from weak_early_beta.new_a.notification_fundamentals import SCHEMA as READINESS


VERIFIED = {"status": "verified", "counts": {"accepted": 2, "suppressed": 1, "expired": 0,
                                            "rejected": 0, "unknown": 0}}


class RecoveryPushTests(unittest.TestCase):
    def setUp(self):
        case = fixtures.UnpublishedOriginTests()
        case.setUp()
        self.addCleanup(case.doCleanups)
        case.recovery_inputs()
        self.case = case
        self.repo, self.root, self.runtime = case.repo, case.root, case.runtime
        self.latest = self.runtime / "daily-latest.json"
        self.latest.write_bytes(case.archive.read_bytes())
        self.before = file_sha(case.archive)
        self.arbitration = self.runtime / "task-entry.lock"
        pin = file_sha(self.arbitration)
        atomic_write(self.repo / "weak-early-beta-gate/wrangler.jsonc",
                     {"vars": {"CLOUD_MEMBER_VIEW_ENABLED": "true"}})
        atomic_write(self.root / "latest-run.json", {**case.run, "selector_rows_latest": 1})
        self.enterContext(patch.object(backlog, "_clean_head"))
        self.enterContext(patch.object(backlog, "_authority", return_value="e" * 40))
        self.enterContext(patch.object(delivery, "_authority", return_value="e" * 40))
        self.enterContext(patch.object(backlog, "_primary", return_value={"ready": {"as_of": "2026-11-17"}}))
        prepared = backlog.begin(self.repo, self.runtime, case.claim_path, arbitration_sha256=pin)
        self.work = Path(prepared["work"])
        report = Path(prepared["reportPath"])
        claim_id = case.claim["claimId"]
        alert = case.claim["alerts"][0]
        atomic_write(report, {"claimId": claim_id, "reports": [case.f.report(alert)]})
        full = self.work / "fundamental-validation/legacy-0-full.stdout"
        atomic_write(full, {"ok": True, "posted": 0, "results": [{"alertId": alert["alertId"], "dryRun": True}]})
        atomic_write(report.parent / "validation-targets.json", {"claimId": claim_id, "pass": 0, "repairTargets": []})
        atomic_write(self.work / "research-result.json", {
            "schema": "NEW_A_BACKLOG_FULL_RESEARCH_RESULT_V1", "ok": True, "posted": 0,
            "claim_sha256": file_sha(case.claim_path), "reports_sha256": file_sha(report),
            "lease_sha256": prepared["leaseSha256"], "full_validation_stdout_sha256": file_sha(full),
            "stage_sha256": file_sha(self.repo / "scripts/windows/new-a-fundamental-stage.mjs")})
        backlog.finish(self.repo, self.runtime, prepared["leaseSha256"], file_sha(report))
        backlog.close(self.repo, self.runtime, prepared["leaseSha256"])
        self.value = delivery.delivery_context(self.repo, self.runtime, prepared["admittedLeaseFile"],
                                               prepared["admittedLeaseSha256"], pin)
        run = retain_verified_for_publication(self.root, read(self.root / "latest-run.json"))
        self.ready = {"status": "READY", "as_of": case.f.day, "dataset_id": "a-" + "2" * 24,
                      "revision": 8, "source_version": run["source_version"]}
        self.worker = {"schema": "NEW_A_HOST_VERIFIED_DEPLOYMENT_V1", "source_commit": "e" * 40,
                       "target": {"service": "tentei-kyokuchi-cloud"}, "version_id": "12345678-1111-2222-3333-1234567890ab",
                       "active_owner_sha256": "3" * 64, "build_input_sha256": "4" * 64, "policy_sha256": "5" * 64,
                       "ci_run_id": 3, "tag": "cloud-deploy-test", "deployed_at": "2026-11-17T12:00:00Z",
                       "observed_at": "2026-11-19T01:00:00Z"}
        self.owner = {"schema": "NEW_A_PRIVATE_PUBLICATION_RECEIPT_V1", "published": True, "local_d1_emulation": False,
                      "active_readback_verified": True, "existing_owner_gate_verified": True, "notifications_sent": 0,
                      "manifest_sha256": "6" * 64, "snapshot_sha256": run["snapshot_sha256"], "same_dataset_replay": False,
                      **{k: v for k, v in self.ready.items() if k != "status"}}
        self.plan = {"source_commit": "e" * 40, "worker_version": self.worker["version_id"], "projection_sha256": "7" * 64,
                     "plan": {"source": self.ready, "for_date": "2026-11-19",
                              "plans": {f"{level}:{mask}": dict.fromkeys(host._COUNT_KEYS, 0)
                                        for level in host._LEVELS for mask in range(4)}}}
        atomic_write(self.root / host._PLAN, self.plan)
        self.member = {"schema": "NEW_A_MEMBER_PUBLICATION_V1", "published": True, "active_readback_verified": True,
                       "source": self.ready, "parts": 1, "projection_sha256": "7" * 64, "same_generation_replay": False,
                       "notice_plan_sha256": file_sha(self.root / host._PLAN), "worker_version_id": self.worker["version_id"]}
        self.proof = {"schema": READINESS, "status": "READY", "date": case.f.day, "ready": True, "required": 1,
                      "verified": 1, "publication_verified": 1, "owner_source": self.ready, "member_projection_sha256": "7" * 64}
        self.primaries = self.enterContext(patch.object(delivery, "verify_primaries", return_value=self.ready))
        self.live = self.enterContext(patch.object(delivery, "verify_live_worker", return_value=self.worker))
        self.dispatch = self.enterContext(patch.object(host, "_deliver", return_value=VERIFIED))
        self.post = self.enterContext(patch.object(host, "_post", side_effect=AssertionError("no transport")))
        self.calls = []

    def notify(self, *, dry_run, reconcile_only=False):
        self.calls.append("GET" if reconcile_only else "preview" if dry_run else "POST")
        return {"date": self.case.f.day, "pending_discord_messages": int("POST" not in self.calls),
                "dry_run": dry_run, "source_sha256": self.case.run["source_sha256"],
                "snapshot_sha256": self.case.run["snapshot_sha256"], "fundamental_readiness": self.proof,
                "external_sends": int(not dry_run and not reconcile_only)}

    def complete(self):
        def publish(name, receipt):
            atomic_write(self.root / name, receipt)
            return receipt

        options = {}
        if 'prepare_push' in inspect.signature(delivery.continue_delivery).parameters:
            disabled = SimpleNamespace(reconcile=lambda: {'status': 'disabled', 'common_ready': True, 'receipt': {}},
                                       send=lambda: self.fail('disabled transport cannot send'))
            options['prepare_push'] = lambda *args, **kw: disabled
        old_handoff = push.after_continuation
        with patch.object(push, 'after_continuation', return_value=None):
            self.result = delivery.continue_delivery(
                self.value, object(), object(), notify=self.notify,
                publish_owner=lambda **_: publish("latest-publication.json", self.owner),
                publish_member=lambda: publish("latest-member-publication.json", self.member), **options)
        self.assertEqual(self.calls.count('POST'), 1)
        self.assertEqual((self.calls[0], self.calls[-1]), ('GET', 'preview'))
        self.assertEqual(self.result["status"], "COMPLETE")
        self.assertTrue(self.result["ok"])
        self.assertEqual(file_sha(self.case.archive), self.before)
        self.post.assert_not_called()
        self.attempt = next(self.work.glob("delivery/*/result.json")).parent
        def still_owned():
            delivery.guard(self.repo, self.runtime, self.value['lease'], self.value['arbitration_sha256'])
            backlog.check(file_sha(self.case.claim_path) == self.value['lease']['claim_sha256']
                and file_sha(self.value['ctx']['snapshot_file']) == self.value['lease']['snapshot_sha256'],
                'unpublished originals changed')
        old_handoff(self.value, object(), object(), self.attempt, self.result,
                    still_owned=still_owned, current_terminal=lambda: self.latest)
        self.assertEqual(read(self.attempt / "result.json"), self.result)
        receipt = read(self.attempt / "member-push-result.json")
        self.assertEqual(receipt["resultSha256"], file_sha(self.attempt / "result.json"))
        return receipt

    def test_after_midnight_keeps_original_plan_and_claim_after_owner_only_retry(self):
        self.owner["same_dataset_replay"] = True
        receipt = self.complete()
        self.dispatch.assert_called_once()
        repo, runtime, document, snapshot, current = self.dispatch.call_args.args
        self.assertEqual((repo, runtime, document, snapshot), (self.repo, self.runtime, self.plan,
                                                               self.case.run["snapshot_sha256"]))
        self.assertTrue(self.primaries.call_args.kwargs["require_current"])
        self.assertEqual((receipt["date"], receipt["status"], receipt["counts"]),
                         (self.case.f.day, "verified", VERIFIED["counts"]))
        self.assertGreater(self.result["completedAt"][:10], self.result["date"])
        self.assertEqual(read(self.attempt / "member-push-dispatch.json"), read(self.attempt / "member-push-claimed.json"))
        self.assertEqual(read(self.latest), self.result)
        with self.assertRaises(ValueError):
            current()  # A finished dispatch cannot be reused even while the lease is held.
        with self.assertRaises(ValueError):
            push.after_continuation(self.value, object(), object(), self.attempt, self.result,
                                    still_owned=Mock(), current_terminal=lambda: self.latest)
        self.dispatch.assert_called_once()

    def test_send_timeout_preserves_completion_and_redacts_error(self):
        self.dispatch.side_effect = TimeoutError("private token and endpoint")
        receipt = self.complete()
        self.dispatch.assert_called_once()
        self.assertEqual(receipt["status"], "reconcile-required")
        self.assertNotIn("private", str(receipt))
        self.assertEqual(read(self.latest), self.result)

    def test_same_generation_republication_is_silent(self):
        self.member["same_generation_replay"] = True
        self.assertEqual(self.complete()["status"], "held")
        self.dispatch.assert_not_called()
        self.assertFalse((self.attempt / "member-push-claimed.json").exists())

    def test_previous_unknown_dispatch_blocks_this_new_attempt(self):
        atomic_write(self.work / "delivery/another/member-push-claimed.json", {"status": "unknown"})
        self.assertEqual(self.complete()["status"], "held")
        self.dispatch.assert_not_called()

    def test_ordinary_day_reservation_also_blocks_recovery(self):
        old = self.runtime / "daily-previous"
        atomic_write(old / "result.json", {"date": self.case.f.day})
        atomic_write(old / "member-push-claimed.json", {"status": "pending"})
        self.assertEqual(self.complete()["status"], "held")
        self.dispatch.assert_not_called()

    def test_member_receipt_replacement_during_worker_check_is_not_a_new_baseline(self):
        def observe(*args):
            if read(self.latest).get("status") == "COMPLETE":
                atomic_write(self.root / "latest-member-publication.json", {**self.member, "same_generation_replay": True})
            return self.worker

        self.live.side_effect = observe
        self.assertEqual(self.complete()["status"], "reconcile-required")
        self.dispatch.assert_not_called()

    def test_broken_plan_and_changed_proof_are_not_authority(self):
        self.proof["member_projection_sha256"] = "8" * 64
        self.assertEqual(self.complete()["status"], "held")
        self.dispatch.assert_not_called()
        self.proof["member_projection_sha256"] = self.member["projection_sha256"]
        atomic_write(self.root / host._PLAN, {"changed": True})
        with self.assertRaises(ValueError):
            push._publication_plan(self.value, object(), object(), self.result)

    def test_authority_evidence_must_survive_the_completion_write(self):
        self.dispatch.return_value = {"status": "disabled"}
        self.assertEqual(self.complete()["status"], "disabled")
        for path in (self.case.archive.parent / "detect-1.stdout", self.work / "verified-result.json",
                     self.work / "admitted-unpublished-lease.json", self.root / "latest-run.json",
                     self.root / "latest-member-publication.json", self.root / "latest-publication.json"):
            with self.subTest(file=path.name):
                raw = path.read_bytes()
                atomic_write(path, {})
                with self.assertRaises((ValueError, KeyError)):
                    push._publication_plan(self.value, object(), object(), self.result)
                path.write_bytes(raw)
        self.live.return_value = {**self.worker, "version_id": "12345678-1111-2222-3333-1234567890ac"}
        with self.assertRaisesRegex(ValueError, "deployment"):
            push._publication_plan(self.value, object(), object(), self.result)
        self.primaries.return_value = {**self.ready, "revision": 9}
        with self.assertRaisesRegex(ValueError, "primaries"):
            push._publication_plan(self.value, object(), object(), self.result)

    def test_lost_ownership_or_changed_result_before_send_stops_the_handoff(self):
        blocked = []

        def simulate(repo, runtime, document, snapshot, current):
            attempt = next(self.work.glob("delivery/*/result.json")).parent
            current()
            for path in (self.arbitration, self.latest, self.case.claim_path, self.value["ctx"]["snapshot_file"],
                         self.root / host._PLAN, self.root / "latest-member-publication.json", attempt / "result.json",
                         attempt / "member-push-dispatch.json", attempt / "member-push-claimed.json"):
                raw = path.read_bytes()
                atomic_write(path, {})
                try:
                    current()
                except (ValueError, KeyError):
                    blocked.append(path)
                path.write_bytes(raw)
            raise TimeoutError()

        self.dispatch.side_effect = simulate
        self.assertEqual(self.complete()["status"], "reconcile-required")
        self.assertEqual(len(blocked), 9)
        self.assertEqual(read(self.latest), self.result)

    def test_unknown_totals_are_never_verified_or_retried(self):
        self.dispatch.return_value = {"status": "verified", "counts": {**VERIFIED["counts"], "unknown": 1}}
        self.assertEqual(self.complete()["status"], "reconcile-required")
        self.dispatch.assert_called_once()


if __name__ == "__main__":
    unittest.main()
