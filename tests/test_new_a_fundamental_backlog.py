"""Synthetic claims and real local SQLite only. No provider, model, auth or sends."""
from pathlib import Path
from contextlib import closing
from unittest.mock import patch
import copy
import json
import os
import sqlite3
import unittest

from tests import test_new_a_fundamentals as fundamental_fixtures
from weak_early_beta.new_a import fundamental_backlog as backlog
from weak_early_beta.new_a.files import atomic_write, digest, file_sha, read
from weak_early_beta.new_a.fundamentals import make_claim


class RetainedBacklogTests(unittest.TestCase):
    def setUp(self):
        self.f = fundamental_fixtures.NewAFundamentalTests()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        f = self.f
        self.repo, self.root, self.runtime = f.repo, f.root, f.runtime
        prepared = f.prepare()
        self.claim_path = Path(prepared["claimPath"])
        self.claim = read(self.claim_path)
        self.original_run = read(self.root / "latest-run.json")
        (self.runtime / "daily.lock").unlink()
        self.current_day = "2026-11-19"
        target = self.root / "runs" / self.current_day / ("d" * 64) / "live"
        base = target / "bundle"
        base.mkdir(parents=True)
        snap = {**read(f.target / "snapshot.json"), "as_of": self.current_day, "source_sha256": "d" * 64,
                "events": [], "new_live_signals": 0, "observed_at": self.current_day + "T08:10:00Z"}
        snap.pop("payload_sha256")
        snap["payload_sha256"] = digest(snap)
        atomic_write(target / "snapshot.json", snap)
        for file in f.base.iterdir():
            if file.is_file():
                (base / file.name).write_bytes(file.read_bytes())
        manifest = read(base / "manifest.json")
        manifest.update(as_of=self.current_day, daily_snapshot_sha256=snap["payload_sha256"])
        atomic_write(base / "manifest.json", manifest)
        receipt = read(base / "receipt.json")
        receipt.update(as_of=self.current_day, daily_snapshot_sha256=snap["payload_sha256"],
                       manifest_sha256=file_sha(base / "manifest.json"))
        atomic_write(base / "receipt.json", receipt)
        run = {**self.original_run, "latest_session": self.current_day, "source_sha256": "d" * 64,
               "snapshot_file": str(target / "snapshot.json"), "snapshot_sha256": snap["payload_sha256"],
               "bundle_directory": str(base)}
        atomic_write(self.root / "latest-run.json", run)
        for name in ("latest-publication.json", "latest-member-publication.json"):
            atomic_write(self.root / name, {"test": "unchanged-published-current"})
        self.origin = backlog.archive_path(self.runtime, f.start)
        self.archive = {"identity": "WEAK_EARLY_CLOUD_DAILY_V1", "startedAt": f.start, "date": f.day,
                        "ok": True, "completedAt": f.day + "T09:00:00Z", "selectorRows": 1,
                        "fundamental": {"status": "HELD", "imported": 0, "posted": 0},
                        "new_a": {"strategy": "A_BASE", "owner_publication_verified": True,
                                  "snapshot_sha256": self.original_run["snapshot_sha256"]}}
        for key in ("notifications", "notificationReconciliation"):
            self.archive[key] = {"date": f.day, "snapshot_sha256": self.original_run["snapshot_sha256"],
                                 "pending_discord_messages": 0}
        atomic_write(self.origin, self.archive)
        self.config = self.repo / ".cache/weak_early_beta/daily-runner.config.json"
        atomic_write(self.config, {"repoPath": str(self.repo), "runtimeDir": str(self.runtime), "nodePath": "synthetic"})
        cache = self.config.parent
        (cache / "tse_daily.csv").write_text("frozen-price-input", encoding="utf8")
        atomic_write(cache / "tse_daily.source-quality.json", {"frozen": True})
        atomic_write(cache / "fundamental-runner.config.json", {"test": True})
        stage = self.repo / "scripts/windows/new-a-fundamental-stage.mjs"
        stage.parent.mkdir(parents=True)
        stage.write_text("// isolated test stage fingerprint", encoding="utf8")
        for name in ("daily-live.sqlite", "notification-outbox.sqlite"):
            with closing(sqlite3.connect(self.root / name)) as db:
                db.execute("CREATE TABLE events(event_id TEXT PRIMARY KEY,event_json TEXT)")
                if name == "daily-live.sqlite":
                    db.execute("INSERT INTO events VALUES(?,?)", (f.event["event_id"], json.dumps(f.event)))
                db.commit()
        self.primary = {"ready": {"as_of": self.current_day}, "owner_active_sha256": "a" * 64,
                        "member": {"digest": "f" * 64}}
        atomic_write(self.root / "activation.json", {"test": "accepted-in-isolated-fixture"})
        patcher = patch.object(backlog, "_clean_head", return_value=None)
        patcher.start(); self.addCleanup(patcher.stop)
        for name, value in (("_authority", "e" * 40), ("_primary", self.primary)):
            patcher = patch.object(backlog, name, return_value=value)
            patcher.start(); self.addCleanup(patcher.stop)

    def arbitration(self):
        file = self.runtime / "task-entry.lock"
        atomic_write(file, {"schema": "CLOUD_TASK_ENTRY_ARBITRATION_V1",
                           "owner_kind": "RETAINED_FUNDAMENTAL_RECOVERY", "pid": os.getpid(),
                           "nonce": "11111111-1111-4111-8111-111111111111"})
        return file_sha(file)

    def begin(self, **kw):
        sha = self.arbitration() if not (self.runtime / "task-entry.lock").exists() else file_sha(self.runtime / "task-entry.lock")
        return backlog.begin(self.repo, self.runtime, self.claim_path, arbitration_sha256=sha, **kw)

    def validated_reports(self, prepared):
        report = self.f.report(self.claim["alerts"][0])
        file = Path(prepared["reportPath"])
        atomic_write(file, {"claimId": self.claim["claimId"], "reports": [report]})
        work = Path(prepared["work"])
        log = work / "fundamental-validation/legacy-0-full.stdout"
        atomic_write(log, {"ok": True, "posted": 0, "results": [
            {"alertId": report["alertId"], "dryRun": True}]})
        atomic_write(Path(prepared["claimPath"]).parent / "validation-targets.json",
                     {"claimId": self.claim["claimId"], "pass": 0, "repairTargets": []})
        atomic_write(work / "research-result.json", {"schema": "NEW_A_BACKLOG_FULL_RESEARCH_RESULT_V1", "ok": True,
                     "claim_sha256": file_sha(self.claim_path), "reports_sha256": file_sha(file),
                     "lease_sha256": prepared["leaseSha256"], "posted": 0,
                     "stage_sha256": file_sha(self.repo / "scripts/windows/new-a-fundamental-stage.mjs"),
                     "full_validation_stdout_sha256": file_sha(log)})
        return file

    def manual_origin(self):
        folder = self.repo / "manual-origin"
        folder.mkdir()
        stopped = {"ok": False, "date": self.f.day, "startedAt": self.f.start,
                   "error": "original native failure retained"}
        atomic_write(self.origin, stopped)
        stopped_sha = file_sha(self.origin)
        ready = {"as_of": self.f.day, "status": "READY", "revision": 1}
        stages = {}
        for action in backlog.ACTIONS:
            result = {}
            if action == "detect": result = {**self.original_run, "selector_rows_latest": 1}
            if action == "fundamental": result = {"status": "HELD", "imported": 0, "posted": 0}
            if action == "owner": result = {"published": True, "active_readback_verified": True,
                "snapshot_sha256": self.original_run["snapshot_sha256"]}
            if action == "member": result = {"published": True, "active_readback_verified": True, "source": ready}
            native = self.runtime / ("manual-" + action) / "native-owner.json"
            atomic_write(native, {"test": "retained observation, not current permission"})
            file = folder / ("owner-stage-" + action + ".json")
            atomic_write(file, {"schema": "CLOUD_OWNER_APPEND_STAGE_V1", "action": action,
                "date": self.f.day, "ok": True, "completedAt": self.f.day + "T10:00:00Z",
                "source_commit": "e" * 40, "automatic_retry_counter_reset": False,
                "original_runner_rewritten": False, "originalRunId": self.f.start,
                "original_stopped_daily_sha256": stopped_sha,
                "nativeOwnerReadbackFile": str(native), "nativeOwnerReadbackSha256": file_sha(native),
                "result": result})
            stages[action] = {"path": str(file), "sha256": file_sha(file)}
        audit = folder / "independent-final.json"
        atomic_write(audit, {"schema": "CLOUD_OWNER_MANUAL_DAY_INDEPENDENT_READBACK_V1", "ok": True,
            "source": ready, "original_scheduled_run_unchanged": True,
            "original_stopped_daily_sha256": stopped_sha, "actual_manual_actions": list(backlog.ACTIONS),
            "new_live_signals": 1, "notifications": {"past_resends": 0, "physical_sent": 1,
                "messages": [{"exact_message_readback": True}]}})
        completion = folder / "manual-completion.json"
        atomic_write(completion, {"schema": backlog.MANUAL, "date": self.f.day,
            "scope": "DAILY_PUBLICATION_AND_NOTIFICATION_COMPLETE_ANALYSIS_HELD",
            "publication_and_notification_complete": True, "analysis_complete": False,
            "analysis_status": "HELD", "original_scheduled_run_unchanged": True,
            "new_run_or_retry_authorization": False, "recorded_at": self.f.day + "T10:01:00Z",
            "source_commit": "e" * 40, "source": ready, "actual_stages": stages,
            "original_stopped_daily_sha256": stopped_sha,
            "independent_final": {"path": str(audit), "sha256": file_sha(audit)}})
        return completion

    def test_past_day_finish_preserves_current_and_original_everything(self):
        before_run = file_sha(self.root / "latest-run.json")
        before_claim = file_sha(self.claim_path)
        before_archive = file_sha(self.origin)
        prepared = self.begin()
        self.assertEqual(prepared["date"], self.f.day)
        self.assertNotEqual(prepared["date"], self.current_day)
        file = self.validated_reports(prepared)
        result = backlog.finish(self.repo, self.runtime, prepared["leaseSha256"], file_sha(file))
        self.assertEqual((result["status"], result["imported"], result["posted"]), ("VERIFIED_NOT_PUBLISHED", 1, 0))
        self.assertEqual(file_sha(self.root / "latest-run.json"), before_run)
        self.assertEqual(file_sha(self.claim_path), before_claim)
        self.assertEqual(file_sha(self.origin), before_archive)
        self.assertFalse((self.runtime / "daily.lock").exists())
        coverage = backlog.coverage(self.repo)
        self.assertEqual((coverage["pending_research"], coverage["pending_publication"]), (0, 1))
        self.assertFalse(coverage["publication_complete"])

    def test_coverage_surfaces_held_and_unclaimed_and_true_zero(self):
        result = backlog.coverage(self.repo)
        self.assertEqual((result["pending_research"], result["items"][0]["status"]), (1, "RESEARCH_HELD"))
        self.claim_path.unlink()
        self.assertEqual(backlog.coverage(self.repo)["items"][0]["status"], "UNCLAIMED")
        current = read(self.root / "latest-run.json")
        snap = read(current["snapshot_file"])
        manifest, _ = backlog._manifest(Path(current["bundle_directory"]))
        zero = make_claim(snap, backlog._rows(Path(current["bundle_directory"]), manifest), self.current_day + "T08:15:00Z")
        atomic_write(Path(current["snapshot_file"]).parent / "fundamental-analysis/claim.json", zero)
        after = backlog.coverage(self.repo)
        self.assertEqual(after["zero_claims"][0]["status"], "NO_NEW_SIGNALS")
        self.assertEqual(after["pending_research"], 1)

    def test_query_failure_or_missing_snapshot_never_becomes_zero_success(self):
        (self.root / "daily-live.sqlite").unlink()
        with self.assertRaises(sqlite3.OperationalError):
            backlog.coverage(self.repo)

    def test_coverage_rejects_escaped_current_input_and_corrupt_claim(self):
        original = read(self.root / "latest-run.json")
        atomic_write(self.root / "latest-run.json", {**original, "bundle_directory": str(self.f.base)})
        with self.assertRaisesRegex(ValueError, "escaped"):
            backlog.coverage(self.repo)
        atomic_write(self.root / "latest-run.json", original)
        self.claim_path.write_text("not JSON", encoding="utf8")
        with self.assertRaises(json.JSONDecodeError):
            backlog.coverage(self.repo)

    def test_current_zero_snapshot_missing_corrupt_or_conflicting_is_unknown_not_complete(self):
        run = read(self.root / "latest-run.json")
        file = Path(run["snapshot_file"])
        before = file.read_bytes()
        self.assertEqual(read(file)["new_live_signals"], 0)
        file.unlink()
        with self.assertRaises(ValueError):
            backlog.coverage(self.repo)
        file.write_text("not JSON", encoding="utf8")
        with self.assertRaises(json.JSONDecodeError):
            backlog.coverage(self.repo)
        file.write_bytes(before)
        conflict = read(file); conflict["source_sha256"] = "e" * 64
        conflict.pop("payload_sha256"); conflict["payload_sha256"] = digest(conflict)
        atomic_write(file, conflict)
        with self.assertRaisesRegex(ValueError, "current coverage snapshot differs"):
            backlog.coverage(self.repo)

    def test_claim_cutoff_or_origin_scope_cannot_change(self):
        before = read(self.claim_path)
        bad = copy.deepcopy(before); bad["alerts"][0]["analysisCutoff"] = self.current_day + "T10:00:00Z"
        atomic_write(self.claim_path, bad)
        with self.assertRaisesRegex(ValueError, "cutoff|claim"):
            self.begin()
        atomic_write(self.claim_path, before)
        archive = read(self.origin); archive["new_a"]["snapshot_sha256"] = "0" * 64
        atomic_write(self.origin, archive)
        with self.assertRaisesRegex(ValueError, "missing or ambiguous"):
            self.begin()

    def test_unknown_or_incomplete_origins_fail_closed(self):
        arbitrary = self.repo / "untrusted-completion.json"
        atomic_write(arbitrary, {"schema": "UNKNOWN", "ok": True})
        with self.assertRaisesRegex(ValueError, "unsupported origin"):
            self.begin(origin_path=arbitrary, origin_sha256=file_sha(arbitrary))
        self.assertFalse((self.runtime / "fundamental-recovery.lock").exists())

    def test_active_owner_and_unknown_lock_are_preserved(self):
        lock = self.runtime / "fundamental-recovery.lock"
        lock.write_text("OTHER-UNKNOWN-OWNER", encoding="utf8")
        with self.assertRaisesRegex(ValueError, "another daily"):
            self.begin()
        self.assertEqual(lock.read_text(), "OTHER-UNKNOWN-OWNER")

    def test_failed_admission_cleans_only_its_own_lease(self):
        with patch.object(backlog, "_verify", side_effect=ValueError("isolated refused before research")):
            with self.assertRaisesRegex(ValueError, "isolated refused"):
                self.begin()
        self.assertFalse((self.runtime / "fundamental-recovery.lock").exists())
        self.assertTrue((self.runtime / "task-entry.lock").exists())

    def test_finish_keeps_failed_empty_stdout_and_registers_exact_repaired_pass(self):
        prepared = self.begin()
        file = self.validated_reports(prepared)
        directory = Path(prepared["work"]) / "fundamental-validation"
        first = directory / "legacy-0-full.stdout"
        final = directory / "legacy-1-full.stdout"
        final.write_bytes(first.read_bytes())
        first.write_bytes(b"")
        atomic_write(file.parent / "validation-targets.json",
                     {"claimId": self.claim["claimId"], "pass": 1, "repairTargets": []})
        result = backlog.finish(self.repo, self.runtime, prepared["leaseSha256"], file_sha(file))
        self.assertEqual(result["status"], "VERIFIED_NOT_PUBLISHED")
        self.assertEqual(first.read_bytes(), b"")
        self.assertEqual(result["posted"], 0)

    def test_finish_rejects_missing_empty_or_changed_final_even_with_prior_success(self):
        prepared = self.begin()
        file = self.validated_reports(prepared)
        directory = Path(prepared["work"]) / "fundamental-validation"
        prior = directory / "legacy-0-full.stdout"
        final = directory / "legacy-1-full.stdout"
        atomic_write(file.parent / "validation-targets.json",
                     {"claimId": self.claim["claimId"], "pass": 1, "repairTargets": []})
        for raw in (None, b"", prior.read_bytes() + b" "):
            with self.subTest(raw=raw):
                if raw is not None:
                    final.write_bytes(raw)
                with self.assertRaises(ValueError):
                    backlog.finish(self.repo, self.runtime, prepared["leaseSha256"], file_sha(file))
                self.assertFalse((self.root / "fundamentals/verified" / (self.f.day + ".json")).exists())

    def test_finish_requires_full_pass_and_never_registers_pending_text(self):
        prepared = self.begin(); file = self.validated_reports(prepared)
        result_file = Path(prepared["work"]) / "research-result.json"
        result_file.unlink()
        with self.assertRaises(ValueError):
            backlog.finish(self.repo, self.runtime, prepared["leaseSha256"], file_sha(file))
        self.assertFalse((self.root / "fundamentals/verified" / (self.f.day + ".json")).exists())

    def test_finish_rejects_changed_current_ready_or_old_SENT_or_price(self):
        prepared = self.begin(); file = self.validated_reports(prepared)
        (self.config.parent / "tse_daily.csv").write_text("changed price", encoding="utf8")
        with self.assertRaisesRegex(ValueError, "current data"):
            backlog.finish(self.repo, self.runtime, prepared["leaseSha256"], file_sha(file))
        self.assertFalse((self.root / "fundamentals/verified" / (self.f.day + ".json")).exists())

    def test_unknown_lease_is_never_removed(self):
        prepared = self.begin()
        lock = self.runtime / "fundamental-recovery.lock"
        lock.write_text("DIFFERENT-OWNER", encoding="utf8")
        with self.assertRaisesRegex(ValueError, "owner changed"):
            backlog.close(self.repo, self.runtime, prepared["leaseSha256"])
        self.assertEqual(lock.read_text(), "DIFFERENT-OWNER")

    def test_manual_adapter_is_not_tied_to_december_first_or_fabricated_daily_success(self):
        origin = self.manual_origin()
        prepared = self.begin(origin_path=origin, origin_sha256=file_sha(origin))
        self.assertEqual(prepared["date"], "2026-11-18")
        self.assertFalse(read(self.origin)["ok"])
        self.assertEqual(read(prepared["claimPath"]), self.claim)

    def test_manual_inventory_or_original_stopped_bytes_cannot_be_changed(self):
        origin = self.manual_origin()
        ctx = backlog.context(self.repo, self.claim_path)
        pin = file_sha(origin)
        archive = read(self.origin); archive["ok"] = True; atomic_write(self.origin, archive)
        with self.assertRaisesRegex(ValueError, "stopped"):
            backlog.validate_origin(self.repo, self.runtime, ctx, origin, pin)

    def test_manual_missing_stage_and_unknown_final_schema_are_rejected(self):
        origin = self.manual_origin(); value = read(origin); value["actual_stages"].pop("reconcile")
        atomic_write(origin, value)
        with self.assertRaisesRegex(ValueError, "manual completion"):
            self.begin(origin_path=origin, origin_sha256=file_sha(origin))

    def test_changed_activation_or_source_or_primary_prevents_finish(self):
        prepared = self.begin(); file = self.validated_reports(prepared)
        atomic_write(self.root / "activation.json", {"test": "different actual acceptance"})
        with self.assertRaisesRegex(ValueError, "activation changed"):
            backlog.finish(self.repo, self.runtime, prepared["leaseSha256"], file_sha(file))

    def test_changed_clean_source_or_fresh_primary_prevents_registration(self):
        prepared = self.begin(); file = self.validated_reports(prepared)
        with patch.object(backlog, "_clean_head", side_effect=ValueError("selected source changed")):
            with self.assertRaisesRegex(ValueError, "source changed"):
                backlog.finish(self.repo, self.runtime, prepared["leaseSha256"], file_sha(file))
        with patch.object(backlog, "_primary", return_value={"ready": {"revision": "advanced"}}):
            with self.assertRaisesRegex(ValueError, "primary changed"):
                backlog.finish(self.repo, self.runtime, prepared["leaseSha256"], file_sha(file))
        self.assertFalse((self.root / "fundamentals/verified" / (self.f.day + ".json")).exists())

    def test_modified_SENT_rows_and_unresolved_final_targets_are_rejected(self):
        prepared = self.begin(); file = self.validated_reports(prepared)
        targets = Path(prepared["claimPath"]).parent / "validation-targets.json"
        atomic_write(targets, {"claimId": self.claim["claimId"], "pass": 0,
                              "repairTargets": [{"alertId": self.claim["alerts"][0]["alertId"]}]})
        with self.assertRaisesRegex(ValueError, "repair targets"):
            backlog.finish(self.repo, self.runtime, prepared["leaseSha256"], file_sha(file))
        atomic_write(targets, {"claimId": self.claim["claimId"], "pass": 0, "repairTargets": []})
        with closing(sqlite3.connect(self.root / "notification-outbox.sqlite")) as db:
            db.execute("INSERT INTO events VALUES('unexpected','{}')"); db.commit()
        with self.assertRaisesRegex(ValueError, "SENT changed"):
            backlog.finish(self.repo, self.runtime, prepared["leaseSha256"], file_sha(file))

    def test_finish_reconciles_registration_then_interruption_without_reanalysis(self):
        prepared = self.begin(); file = self.validated_reports(prepared)
        immutable = backlog._immutable
        def interrupted(path, value):
            if Path(path).name == "verified-result.json": raise RuntimeError("isolated process interruption after registration")
            return immutable(path, value)
        with patch.object(backlog, "_immutable", side_effect=interrupted):
            with self.assertRaisesRegex(RuntimeError, "interruption"):
                backlog.finish(self.repo, self.runtime, prepared["leaseSha256"], file_sha(file))
        receipt = self.root / "fundamentals/verified" / (self.f.day + ".json")
        before = file_sha(receipt)
        result = backlog.finish(self.repo, self.runtime, prepared["leaseSha256"], file_sha(file))
        self.assertTrue(result["ok"])
        self.assertEqual(file_sha(receipt), before)
        self.assertEqual(read(self.claim_path), self.claim)

    def test_finish_cannot_replace_a_conflicting_registered_day(self):
        prepared = self.begin(); file = self.validated_reports(prepared)
        backlog.finish(self.repo, self.runtime, prepared["leaseSha256"], file_sha(file))
        receipt = self.root / "fundamentals/verified" / (self.f.day + ".json")
        value = read(receipt); value["reports"][0]["symbolCode"] = "9999"; atomic_write(receipt, value)
        conflict = file_sha(receipt)
        with self.assertRaisesRegex(ValueError, "conflicting day receipt"):
            backlog.finish(self.repo, self.runtime, prepared["leaseSha256"], file_sha(file))
        self.assertEqual(file_sha(receipt), conflict)

    def legacy_v1(self, current=None):
        """Synthetic pre-65ec8d3 wire format; original claims are never migrated."""
        value = copy.deepcopy(current if current is not None else self.claim)
        value.update(capitalRiskReviewVersion=1, longTermMaterialReviewVersion=1)
        for alert in value["alerts"]:
            alert.update(capitalRiskReviewVersion=1, longTermMaterialReviewVersion=1)
        value["rules"] = {"destination": "html", "model": "gpt-6.1-sol", "reasoningEffort": "xhigh"}
        value["claimId"] = digest([value["snapshotSha256"], value["analysisStartedAt"], value["alerts"]])
        return value

    def test_original_legacy_v1_claim_is_recognized_without_changing_any_bytes(self):
        legacy = self.legacy_v1()
        self.assertNotEqual(legacy["claimId"], self.claim["claimId"])
        atomic_write(self.claim_path, legacy)
        before = self.claim_path.read_bytes()
        ctx = backlog.context(self.repo, self.claim_path)
        self.assertEqual(backlog.retained_claim_profile(ctx["snapshot"], ctx["rows"], legacy),
                         "capital-long-material-v1")
        self.assertEqual(ctx["claim"], legacy)
        self.assertEqual(backlog.coverage(self.repo)["items"][0]["status"], "RESEARCH_HELD")
        self.assertEqual(self.claim_path.read_bytes(), before)

    def test_legacy_profile_does_not_ignore_unknown_fields_rules_versions_or_original_identities(self):
        ctx = backlog.context(self.repo, self.claim_path)
        changes = {
            "top-version2": lambda c: c.update(capitalRiskReviewVersion=2),
            "top-boolean-version": lambda c: c.update(capitalRiskReviewVersion=True),
            "top-float-version": lambda c: c.update(longTermMaterialReviewVersion=1.0),
            "alert-mixed-version": lambda c: c["alerts"][0].update(capitalRiskReviewVersion=2),
            "alert-boolean-version": lambda c: c["alerts"][0].update(longTermMaterialReviewVersion=True),
            "alert-float-version": lambda c: c["alerts"][0].update(capitalRiskReviewVersion=1.0),
            "missing-alert-version": lambda c: c["alerts"][0].pop("capitalRiskReviewVersion"),
            "hybrid-workflow": lambda c: c["rules"].update(workflow="premium-legacy-1fa6d89"),
            "different-model": lambda c: c["rules"].update(model="unapproved-model"),
            "different-effort": lambda c: c["rules"].update(reasoningEffort="high"),
            "different-destination": lambda c: c["rules"].update(destination="discord"),
            "extra-top-field": lambda c: c.update(unreviewed=True),
            "extra-alert-field": lambda c: c["alerts"][0].update(unreviewed=True),
            "changed-alert-id": lambda c: c["alerts"][0].update(alertId="new-a:" + "e" * 64),
            "changed-cutoff": lambda c: c["alerts"][0].update(analysisCutoff=self.current_day + "T10:00:00Z"),
            "changed-source": lambda c: c.update(snapshotSha256="0" * 64),
            "changed-generated-at": lambda c: c.update(generatedAt=self.current_day + "T10:00:00Z"),
            "false-zero": lambda c: c.update(claimedCount=0),
            "float-count": lambda c: c.update(claimedCount=1.0),
            "boolean-count": lambda c: c.update(claimedCount=True),
        }
        for name, change in changes.items():
            with self.subTest(name=name):
                candidate = self.legacy_v1()
                change(candidate)
                # Even a self-consistent altered legacy ID cannot authorize a
                # changed profile/alert: regenerate against the original source.
                candidate["claimId"] = digest([candidate["snapshotSha256"], candidate["analysisStartedAt"], candidate["alerts"]])
                with self.assertRaises(ValueError):
                    backlog.retained_claim_profile(ctx["snapshot"], ctx["rows"], candidate)
        candidate = self.legacy_v1(); candidate["claimId"] = "f" * 64
        with self.assertRaises(ValueError):
            backlog.retained_claim_profile(ctx["snapshot"], ctx["rows"], candidate)

    def test_current_profile_and_zero_claim_remain_exact_not_python_numeric_equivalence(self):
        ctx = backlog.context(self.repo, self.claim_path)
        self.assertEqual(backlog.retained_claim_profile(ctx["snapshot"], ctx["rows"], self.claim),
                         "premium-legacy-1fa6d89")
        wrong = copy.deepcopy(self.claim); wrong["claimedCount"] = 1.0
        with self.assertRaises(ValueError):
            backlog.retained_claim_profile(ctx["snapshot"], ctx["rows"], wrong)
        run = read(self.root / "latest-run.json")
        snapshot = read(run["snapshot_file"])
        manifest, _ = backlog._manifest(Path(run["bundle_directory"]))
        rows = backlog._rows(Path(run["bundle_directory"]), manifest)
        zero = make_claim(snapshot, rows, self.current_day + "T08:15:00Z")
        for candidate in (zero, self.legacy_v1(zero)):
            self.assertEqual(candidate["claimedCount"], 0)
            backlog.retained_claim_profile(snapshot, rows, candidate)
            for invalid in (False, 0.0):
                wrong = copy.deepcopy(candidate); wrong["claimedCount"] = invalid
                with self.assertRaises(ValueError):
                    backlog.retained_claim_profile(snapshot, rows, wrong)

    def test_legacy_context_still_rejects_a_changed_original_source_snapshot(self):
        atomic_write(self.claim_path, self.legacy_v1())
        file = self.claim_path.parent.parent / "snapshot.json"
        snapshot = read(file)
        snapshot["source_sha256"] = "e" * 64
        snapshot.pop("payload_sha256")
        snapshot["payload_sha256"] = digest(snapshot)
        atomic_write(file, snapshot)
        with self.assertRaises(ValueError):
            backlog.context(self.repo, self.claim_path)


if __name__ == "__main__":
    unittest.main()
