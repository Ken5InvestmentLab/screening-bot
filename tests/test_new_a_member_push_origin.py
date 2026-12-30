"""Synthetic runner journals. No publication, provider, or notification calls."""

from pathlib import Path
import tempfile
import unittest

from weak_early_beta.new_a.files import atomic_write, read
from weak_early_beta.new_a.member_push_origin import verify_resume


class MemberPushOriginTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.runtime = Path(temp.name).resolve()
        self.original = self.runtime / "daily-2026-12-30T08-00-00-000Z"
        self.resume = self.runtime / "daily-2026-12-30T14-59-00-000Z"
        self.claim = self.runtime / "recovery-2026-12-30T080000000Z.json"
        self.input = self.runtime / "recovery-input-2026-12-30T080000000Z.json"
        self.prior = {
            "identity": "WEAK_EARLY_CLOUD_DAILY_V1", "date": "2026-12-30", "businessDay": True,
            "startedAt": "2026-12-30T08:00:00.000Z", "completedAt": "2026-12-30T10:00:00.000Z",
            "pid": 151, "ok": False, "stage": "detection", "privateSourceCacheRetained": True,
            "new_a": {"strategy": "A_BASE", "entry": "new-a-verified-daily-v1",
                      "owner_publication_verified": False},
            "fundamentals": [], "fundamental": {"status": "NOT_REQUESTED", "imported": 0, "posted": 0},
        }
        self.terminal = {
            "identity": self.prior["identity"], "date": self.prior["date"], "businessDay": True,
            "originalRunId": self.prior["startedAt"], "pid": 152, "ok": True,
            "startedAt": "2026-12-30T14:59:00.000Z", "completedAt": "2026-12-31T01:00:00.000Z",
            "stage": "notification", "latestSession": self.prior["date"],
            "recoveryCache": {"date": self.prior["date"], "sha256": "a" * 64},
        }
        self.reservation = {"priorStartedAt": self.prior["startedAt"],
                            "invocation": "2026-12-30T14-00-00-000Z-00000000-0000-4000-8000-000000000003"}
        atomic_write(self.claim, self.reservation)
        self.write_prior(self.prior)
        for folder, result in [(self.original, self.prior), (self.resume, self.terminal)]:
            invoked = {k: result[k] for k in ("startedAt", "date", "pid", "originalRunId") if k in result}
            atomic_write(folder / "invoked.json", {**invoked, "identity": "CLOUD_RUNNER_INVOKED_V1", "ok": False})

    def write_prior(self, value):
        atomic_write(self.input, value)
        atomic_write(self.original / "result.json", value)

    def reject(self, **change):
        with self.assertRaises(ValueError):
            verify_resume(self.runtime, {**self.terminal, **change})

    def test_uninterrupted_run_has_no_recovery_evidence_dependency(self):
        self.assertIsNone(verify_resume(self.runtime / "absent", {}))

    def test_original_date_survives_jst_and_utc_midnight_without_rewriting_journals(self):
        files = {path: path.read_bytes() for path in self.runtime.rglob("*.json")}
        for completed in ("2026-12-30T14:59:59.999Z", "2026-12-30T15:00:00.000Z", "2026-12-31T01:00:00.000Z"):
            verify_resume(self.runtime, {**self.terminal, "completedAt": completed})
        self.assertEqual(files, {path: path.read_bytes() for path in self.runtime.rglob("*.json")})

    def test_pre_provider_recovery_binds_the_one_shot_source_and_original_proof(self):
        proof = {"schema": "CLOUD_ORDINARY_PRE_PROVIDER_FAILURE_V1", "sourceSha256": "b" * 64,
                 "childReceiptSha256": "c" * 64, "stderrSha256": "d" * 64}
        self.write_prior({**self.prior, "preProviderCacheFailure": proof})
        self.terminal.pop("recoveryCache")
        self.terminal["preProviderRecovery"] = proof
        self.reject()
        atomic_write(self.claim, {**self.reservation, "preProviderSourceSha256": proof["sourceSha256"]})
        verify_resume(self.runtime, self.terminal)
        self.reject(preProviderRecovery={**proof, "stderrSha256": "e" * 64})
        atomic_write(self.claim, {**self.reservation, "preProviderSourceSha256": "f" * 64})
        self.reject()

    def test_require_original_failure_and_absence_of_downstream_outcomes(self):
        for change in (
            {"ok": True}, {"ok": 0}, {"stage": "notification"}, {"date": "2026-12-29"},
            {"originalRunId": self.prior["startedAt"]}, {"privateSourceCacheRetained": False},
            {"new_a": {**self.prior["new_a"], "owner_publication_verified": True}},
            {"new_a": {**self.prior["new_a"], "snapshot_sha256": "e" * 64}},
            {"fundamentals": [{}]}, {"fundamental": {"posted": 1, "imported": 0}},
            {"systemLogEvents": ["started", "detected", "error"]}, {"systemLogErrors": ["detected"]},
            {"completedAt": "2026-12-30T14:01:00.000Z"}, {"completedAt": "2026-12-30T07:59:59.000Z"},
            {"status": "WAITING_FOR_FUNDAMENTALS"}, {"deployment": None}, {"memberPublication": {}},
            {"notificationPreview": {}}, {"notificationReconciliation": {}}, {"notifications": {}},
            {"skippedAlreadyPublished": True}, {"delivery": "unknown"},
        ):
            with self.subTest(change=change):
                self.write_prior({**self.prior, **change})
                self.reject()

    def test_reject_invalid_or_changed_reservation_input_and_run_archives(self):
        for changed in ({"invocation": "retry"}, {"priorStartedAt": self.terminal["startedAt"]},
                        {"invocation": self.reservation["invocation"].replace("T14-", "T15-")},
                        {"other": True}):
            with self.subTest(changed=changed):
                atomic_write(self.claim, {**self.reservation, **changed})
                self.reject()
        atomic_write(self.claim, self.reservation)
        for path in (self.claim, self.input, self.original / "result.json",
                     self.original / "invoked.json", self.resume / "invoked.json"):
            with self.subTest(path=path):
                saved = read(path)
                path.unlink()
                self.reject()
                atomic_write(path, {**saved, "pid": 999})
                self.reject()
                atomic_write(path, saved)
        self.claim.write_text('{"invocation":"old",' + self.claim.read_text(encoding="utf-8")[1:], encoding="utf-8")
        self.reject()

    def test_no_previous_claim_dispatch_or_ambiguous_notification_process(self):
        for marker in ("member-push-claimed.json", "member-push-dispatch.json", "member-push-host.stderr",
                       "notify.process.json", "owner-notices-staging.json", "new-a-publish.stdout",
                       "new-a-member-publish.process.json"):
            with self.subTest(marker=marker):
                path = self.original / marker
                path.touch()
                self.reject()
                path.unlink()

    def test_wrong_entry_time_date_or_terminal_state_is_not_a_resumed_delivery(self):
        for origin in (None, "retry", "../escape", "2026-12-30T08:00:00+00:00", "2026-12-29T08:00:00.000Z"):
            self.reject(originalRunId=origin)
        for change in ({"startedAt": "2026-12-30T15:00:00.000Z"}, {"completedAt": "2026-12-30T14:58:00.000Z"},
                       {"stage": "detection"}, {"latestSession": "2026-12-31"}, {"ok": False},
                       {"preflightReconciliation": {}}, {"skippedAlreadyCompleted": True},
                       {"nativeAdmissionContinuation": {}}, {"delayedClaim": {}}, {"recoveryCache": {}}):
            with self.subTest(change=change):
                self.reject(**change)
