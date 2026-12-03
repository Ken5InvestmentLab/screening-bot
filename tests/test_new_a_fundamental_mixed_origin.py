"""Actual-shaped immutable artifacts and isolated SQLite; no provider or sends."""
from contextlib import closing
import copy
import json
from pathlib import Path
import sqlite3
import unittest

from tests import test_new_a_fundamental_backlog as retained_fixture
from weak_early_beta.new_a import fundamental_backlog as backlog
from weak_early_beta.new_a import fundamental_mixed_origin as mixed
from weak_early_beta.new_a.files import atomic_write, digest, file_sha, read


class MixedOriginTests(unittest.TestCase):
    def setUp(self):
        self.fixture = retained_fixture.RetainedBacklogTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        f = self.fixture
        self.repo, self.root, self.runtime = f.repo, f.root, f.runtime
        self.ctx = backlog.context(self.repo, f.claim_path)
        self.day, self.start = f.f.day, f.f.start
        self.folder = self.repo / "normal-origin"
        self.folder.mkdir()
        self.file = self.folder / "scheduled-normal-completion.json"
        self.source = "e" * 40
        self.worker = "11111111-1111-4111-8111-111111111111"
        self.release = {"schema": "NEW_A_ORDINARY_RUNTIME_RELEASE_V1", "source_commit": self.source,
                        "activation_sha256": "1" * 64, "worker": "tentei-kyokuchi-cloud",
                        "database": "tentei-cloud-settings", "version_id": self.worker,
                        "build_input_sha256": "2" * 64, "policy_sha256": "3" * 64,
                        "ci_run_id": 123, "tag": "cloud-deploy-synthetic"}
        self.failed = {"identity": "WEAK_EARLY_CLOUD_DAILY_V1", "ok": False,
                       "date": self.day, "latestSession": self.day, "startedAt": self.start,
                       "stage": "code-only-pre-deploy", "businessDay": True, "selectorRows": 1,
                       "error": "New A refuses any generated commit; reconcile local changes",
                       "startCommit": self.source, "completedAt": self.at("09:00"),
                       "new_a": {"strategy": "A_BASE", "owner_publication_verified": False},
                       "fundamental": {"status": "HELD", "imported": 0, "posted": 0, "claimRetained": True},
                       "approvedWorkerPreflight": {"sourceCommit": self.source,
                           "versionId": self.worker, "buildInputSha256": "2" * 64}}
        atomic_write(f.origin, self.failed)
        self.origin = {"schema": mixed.MIXED, "date": self.day, "analysis_complete": False,
                       "overall_task_complete": False, "analysis_status": "HELD",
                       "original_scheduled_run_unchanged": True, "new_run_or_retry_authorization": False,
                       "claim_sha256": file_sha(f.claim_path), "analysis_cutoff": f.claim["analysisStartedAt"],
                       "snapshot_sha256": self.ctx["snapshot"]["payload_sha256"],
                       "original_run_id": self.start, "original_failed": self.ref(f.origin),
                       "recorded_at": self.at("12:00"), "artifacts": {}}
        detection = {**f.original_run, "selector_rows_latest": 1}
        self.artifact("detect-1.stdout", detection, base=f.origin.parent)
        self.process("detect-1", "08:01", base=f.origin.parent)
        owner_manifest = {"as_of": self.day, "daily_snapshot_sha256": self.origin["snapshot_sha256"]}
        owner_json = json.dumps(owner_manifest)
        import hashlib
        owner_sha = hashlib.sha256(owner_json.encode()).hexdigest()
        self.ready = {"status": "READY", "dataset_id": "a-synthetic", "revision": 2,
                      "as_of": self.day, "source_version": "a" * 64}
        member_json = json.dumps({"source": self.ready})
        self.member_sha = hashlib.sha256(member_json.encode()).hexdigest()
        owner = {"schema": "NEW_A_PRIVATE_PUBLICATION_RECEIPT_V1", "published": True,
                 "active_readback_verified": True, "existing_owner_gate_verified": True,
                 "local_d1_emulation": False, "notifications_sent": 0,
                 "snapshot_sha256": self.origin["snapshot_sha256"], "manifest_sha256": owner_sha,
                 **{k: v for k, v in self.ready.items() if k != "status"}}
        member = {"schema": "NEW_A_MEMBER_PUBLICATION_V1", "published": True,
                  "active_readback_verified": True, "source": self.ready,
                  "worker_version_id": self.worker, "projection_sha256": self.member_sha, "parts": 1}
        notices = {}
        for key, dry, count, sends, pending in (("preview", True, 1, 0, 1),
                                               ("notifications", False, 1, 1, 0),
                                               ("remaining", True, 0, 0, 0)):
            notices[key] = {"date": self.day, "strategy": "A_BASE", "source_sha256": detection["source_sha256"],
                            "snapshot_sha256": detection["snapshot_sha256"], "old_ledger_written": False,
                            "dry_run": dry, "signal_notifications": count, "completion_notifications": count,
                            "external_sends": sends, "pending_discord_messages": pending}
        for phase, result, hour in (("owner", owner, "09"), ("member", member, "10"),
                                     ("notify", notices, "11")):
            prefix = "publication-" + phase
            self.artifact(prefix + ".invoked.json", {"schema": "CLOUD_RETAINED_DAY_PUBLICATION_INVOCATION_V1",
                          "phase": phase, "date": self.day, "source": self.source, "pid": 123,
                          "original_failure_sha256": self.origin["original_failed"]["sha256"],
                          "at": self.at(hour + ":01")})
            self.artifact(prefix + ".result.json", {"schema": "CLOUD_RETAINED_DAY_PUBLICATION_RESULT_V1",
                          "phase": phase, "date": self.day, "ok": True, "original_failure_preserved": True,
                          "at": self.at(hour + ":20"), "result": result})
            self.artifact(prefix + "-ordinary-inspection.stdout", self.release)
            self.process(prefix + "-ordinary-inspection", hour + ":02")
            self.artifact(prefix + ".approved-worker.json", {"release": self.release,
                          "live": {"sourceCommit": self.source, "versionId": self.worker,
                                   "buildInputSha256": "2" * 64, "observedAt": self.at(hour + ":03")}})
            if phase != "notify":
                self.artifact(prefix + "-cli.stdout", result)
                self.process(prefix + "-cli", hour + ":19")
        for key, suffix, receipt in (("preview", "preview", "preview"),
                                     ("notifications", "send", "sent"), ("remaining", "reconcile", "reconcile")):
            self.artifact("publication-notify-" + suffix + ".stdout", notices[key])
            self.process("publication-notify-" + suffix, "11:19")
            self.artifact("publication-notify-" + receipt + ".receipt.json", notices[key])
        self.origin["source"] = self.ready
        self.audit = {"schema": "CLOUD_DATA_NOTIFICATION_RECOVERY_INDEPENDENT_AUDIT_V1", "ok": True,
                      "overall_task_complete": False, "analysis_complete": False, "at": self.at("11:30"),
                      "ready": self.ready, "release": self.release, "snapshot_sha256": self.origin["snapshot_sha256"],
                      "original_daily_failed_sha256": self.origin["original_failed"]["sha256"],
                      "held_claim_original_sha256": self.origin["claim_sha256"], "held_claims": 1,
                      "prior_fundamental_raw_unchanged": True, "unverified_claim_reports_not_published": True,
                      "D1_writes": 0, "new_research_or_analysis_or_POST_or_PATCH_calls": 0,
                      "normal_recovery_result_files": {p: self.origin["artifacts"]["publication-" + p + ".result.json"]["sha256"]
                                                       for p in ("owner", "member", "notify")},
                      "owner_active_sha256": "4" * 64, "member": {"identity": json.dumps(self.ready), "digest": self.member_sha},
                      "policy": {"mode": "enabled", "source_commit": self.source, "worker_version_id": self.worker,
                                 "row_sha256": "5" * 64}, "deployment": {"schema": "NEW_A_HOST_VERIFIED_DEPLOYMENT_V1",
                          **{k: v for k, v in self.release.items() if k != "schema"},
                          "deployment_succeeded": True, "live_traffic_percent": 100,
                          "raw_receipt_sha256": "6" * 64, "active_owner_sha256": "4" * 64},
                      "immutable_pipeline_prefix": {t: {"old_typed_rows_missing_or_changed": 0} for t in mixed.PIPELINE}}
        primary = {"owner": {**{k: v for k, v in self.ready.items() if k != "as_of"},
                              "manifest_sha256": owner_sha, "manifest_json": owner_json},
                   "member": {"digest": self.member_sha, "json": member_json}}
        self.origin["primary_manifests"] = self.write_ref("primary.json", primary)
        self.audit["primary_manifests_file_sha256"] = self.origin["primary_manifests"]["sha256"]
        self.origin["fundamental_raw"] = self.write_ref("fundamental-raw.json", {})
        self.audit.update(fundamentals=0, full_fundamental_raw_file_sha256=self.origin["fundamental_raw"]["sha256"])
        batch = {"batch_id": "7" * 64, "signal_date": self.day, "source_sha256": detection["source_sha256"],
                 "snapshot_sha256": detection["snapshot_sha256"], "payload": {"content": "original", "embeds": [{"title": "original"}]}}
        self.origin["discord_batch"] = self.write_ref("batch.json", batch)
        self.origin["discord_message"] = self.write_ref("discord.json", {"id": "12345678901234567", "content": "original",
                                  "embeds": [{"title": "original", "type": "rich"}]})
        self.audit["notifications"] = {"past_resends": 0, "new_POST_or_PATCH_calls": 0, "physical_sent": 1,
            "messages": [{"batch_id": "7" * 64, "message_id": "12345678901234567", "method": "GET", "status_code": 200,
                          "exact_existing_message": True, "analysis_HELD_separate": True,
                          "observed_at": self.at("11:25"), "raw_response_sha256": self.origin["discord_message"]["sha256"],
                          "saved_batch_sha256": self.origin["discord_batch"]["sha256"]}]}
        ledger = {"schema": mixed.LEDGER, "as_of": self.day, "pipeline": {}, "outbox": {}}
        for kind, tables, name in (("pipeline", mixed.PIPELINE, "daily-live.sqlite"),
                                   ("outbox", mixed.SENT, "notification-outbox.sqlite")):
            with closing(sqlite3.connect(self.root / name)) as db:
                for table in tables:
                    if table != "events":
                        db.execute('CREATE TABLE "' + table + '"(id TEXT PRIMARY KEY,value TEXT)')
                        db.execute('INSERT INTO "' + table + '" VALUES(?,?)', ("old", "unchanged"))
                db.commit()
            self.audit[kind] = backlog._ledger(self.root / name)
            with closing(sqlite3.connect(self.root / name)) as db:
                for table in tables:
                    cols = [r[1] for r in db.execute('PRAGMA table_info("' + table + '")')]
                    rows = db.execute('SELECT * FROM "' + table + '" ORDER BY ' + ','.join('"' + c + '"' for c in cols)).fetchall()
                    ledger[kind][table] = {"columns": cols, "rows": rows}
        self.origin["ledger_rows"] = self.write_ref("ledger.json", ledger)
        self.save()

    def at(self, clock):
        return self.day + "T" + clock + ":00Z"

    @staticmethod
    def ref(path):
        return {"path": str(path), "sha256": file_sha(path)}

    def write_ref(self, name, value):
        file = self.folder / name
        atomic_write(file, value)
        return self.ref(file)

    def artifact(self, name, value, base=None):
        file = (base or self.folder) / name
        if isinstance(value, bytes):
            file.parent.mkdir(parents=True, exist_ok=True); file.write_bytes(value)
        else:
            atomic_write(file, value)
        self.origin["artifacts"][name] = self.ref(file)

    def process(self, prefix, clock, base=None):
        self.artifact(prefix + ".process.json", {"identity": "CLOUD_CHILD_PROCESS_V1", "pid": 123,
                      "status": "exited", "code": 0, "completedAt": self.at(clock)}, base)
        self.artifact(prefix + ".stderr", b"", base)

    def save(self):
        self.origin["independent_final"] = self.write_ref("audit.json", self.audit)
        atomic_write(self.file, self.origin)

    def validate(self):
        return backlog.validate_origin(self.repo, self.runtime, self.ctx, self.file, file_sha(self.file))

    def test_real_scheduled_failure_and_normal_clis_are_separate_valid_origin(self):
        result = self.validate()
        self.assertEqual(result["kind"], "SCHEDULED_NORMAL_PUBLICATION_COMPLETION")
        self.assertEqual(read(self.fixture.origin)["ok"], False)
        self.assertEqual(file_sha(self.fixture.claim_path), self.origin["claim_sha256"])

    def test_reject_unknown_or_false_completion_and_original_claim_changes(self):
        for field, bad in (("schema", "UNKNOWN"), ("date", "2026-11-17"),
                           ("analysis_complete", True), ("overall_task_complete", True),
                           ("analysis_cutoff", self.at("08:00")), ("claim_sha256", "0" * 64)):
            before = copy.deepcopy(self.origin)
            with self.subTest(field=field):
                self.origin[field] = bad; self.save()
                with self.assertRaises((ValueError, KeyError)):
                    self.validate()
            self.origin = before

    def test_original_failed_scope_or_process_cannot_be_relabelled(self):
        for field, bad in (("stage", "detection"), ("ok", True), ("startCommit", "f" * 40)):
            with self.subTest(field=field):
                changed = {**self.failed, field: bad}
                atomic_write(self.fixture.origin, changed)
                self.origin["original_failed"] = self.ref(self.fixture.origin); self.save()
                with self.assertRaises(ValueError): self.validate()
        atomic_write(self.fixture.origin, self.failed)

    def test_actual_artifact_change_unsafe_path_or_unknown_inventory_rejected(self):
        file = self.folder / "publication-owner-cli.stdout"
        file.write_text("{}", encoding="utf8")
        with self.assertRaisesRegex(ValueError, "bytes changed"): self.validate()

    def test_unknown_inventory_and_altered_typed_evidence_rejected(self):
        self.origin["artifacts"]["unknown.stdout"] = self.write_ref("unknown.stdout", {})
        self.save()
        with self.assertRaisesRegex(ValueError, "unknown or missing"): self.validate()
        self.origin["artifacts"].pop("unknown.stdout")
        ledger = read(self.origin["ledger_rows"]["path"])
        ledger["outbox"]["new_a_delivery"]["rows"][0][1] = "forged"
        self.origin["ledger_rows"] = self.write_ref("ledger.json", ledger); self.save()
        with self.assertRaisesRegex(ValueError, "reproduce"): self.validate()

    def test_unsent_recovery_or_cross_day_worker_and_process_rejected(self):
        for kind in ("unsent", "day", "worker", "process", "path"):
            before = copy.deepcopy(self.origin)
            changed_path = None; raw = None
            with self.subTest(kind=kind):
                name = {"unsent": "publication-notify.result.json", "day": "publication-member.invoked.json",
                        "worker": "publication-owner.approved-worker.json", "process": "detect-1.process.json",
                        "path": "detect-1.stdout"}[kind]
                ref = self.origin["artifacts"][name]
                if kind == "path":
                    self.origin["artifacts"][name] = self.write_ref("wrong-path.json", read(ref["path"]))
                else:
                    changed_path = Path(ref["path"]); raw = changed_path.read_bytes(); value = read(changed_path)
                    if kind == "unsent": value["result"]["notifications"]["external_sends"] = 0
                    if kind == "day": value["date"] = "2020-01-01"
                    if kind == "worker": value["live"]["versionId"] = "other"
                    if kind == "process": value["code"] = True
                    atomic_write(changed_path, value); self.origin["artifacts"][name] = self.ref(changed_path)
                self.save()
                with self.assertRaises(ValueError): self.validate()
            if changed_path: changed_path.write_bytes(raw)
            self.origin = before

    def test_unresolved_notification_and_unverified_primary_rejected(self):
        for change in ("unknown", "body", "primary", "old_decision", "old_sent"):
            before = copy.deepcopy(self.audit)
            with self.subTest(change=change):
                if change == "unknown": self.audit["notifications"]["messages"][0]["status_code"] = 404
                if change == "body": self.audit["notifications"]["messages"][0]["raw_response_sha256"] = "0" * 64
                if change == "primary": self.audit["deployment"]["deployment_succeeded"] = False
                if change == "old_decision": self.audit["immutable_pipeline_prefix"]["events"]["old_typed_rows_missing_or_changed"] = 1
                if change == "old_sent":
                    with closing(sqlite3.connect(self.root / "notification-outbox.sqlite")) as db:
                        db.execute("UPDATE new_a_delivery SET value='changed'"); db.commit()
                self.save()
                with self.assertRaises(ValueError): self.validate()
            self.audit = before

    def test_typed_old_rows_allow_appends_but_not_rewrites(self):
        with closing(sqlite3.connect(self.root / "notification-outbox.sqlite")) as db:
            db.execute("INSERT INTO new_a_delivery VALUES('later','append')"); db.commit()
        self.validate()
        with closing(sqlite3.connect(self.root / "daily-live.sqlite")) as db:
            db.execute("UPDATE symbol_days SET value='changed'"); db.commit()
        with self.assertRaisesRegex(ValueError, "old decisions"): self.validate()

    def test_live_sqlite_can_exceed_single_json_evidence_limit(self):
        # The actual ledger is 75MB. Read only the named typed tables, rather
        # than rejecting it under the unrelated 32MB JSON-artifact limit.
        with closing(sqlite3.connect(self.root / "daily-live.sqlite")) as db:
            db.execute("CREATE TABLE unrelated_large_blob(value BLOB)")
            db.execute("INSERT INTO unrelated_large_blob VALUES(zeroblob(33554433))")
            db.commit()
        self.assertGreater((self.root / "daily-live.sqlite").stat().st_size, 32 * 1024 * 1024)
        self.validate()

    def waiting(self):
        base = self.fixture.origin.parent
        def write(name, value): atomic_write(base / name, value)
        owner = read(self.folder / "publication-owner.result.json")["result"]
        member = read(self.folder / "publication-member.result.json")["result"]
        for prefix, body, clock in (("new-a-publish", owner, "09:10"),
                                    ("new-a-member-publish", member, "09:20")):
            write(prefix + ".stdout", body)
            write(prefix + ".process.json", {"identity": "CLOUD_CHILD_PROCESS_V1", "pid": 123,
                                            "status": "exited", "code": 0, "completedAt": self.at(clock)})
        readiness = {"schema": "NEW_A_NOTIFICATION_FUNDAMENTALS_V1", "date": self.day,
                     "ready": False, "status": mixed.WAITING, "required": 1, "verified": 0,
                     "publication_verified": 0, "reason": "verified_fundamental_publication_unavailable"}
        notice = {"status": mixed.WAITING, "date": self.day, "snapshot_sha256": self.origin["snapshot_sha256"],
                  "dry_run": True, "signal_notifications": 0, "completion_notifications": 0,
                  "external_sends": 0, "new_discord_messages": 0, "pending_discord_messages": None,
                  "existing_outbox_checked": False, "notification_staged": False, "fundamental_readiness": readiness}
        write("notify-preview.stdout", notice)
        write("notify-preview.process.json", {"identity": "CLOUD_CHILD_PROCESS_V1", "pid": 123,
                                              "status": "exited", "code": 0, "completedAt": self.at("09:25")})
        waiting = {**self.failed, "stage": "notification", "status": mixed.WAITING,
                   "dataPublicationComplete": True, "completedAt": self.at("09:30"),
                   "new_a": {"owner_publication_verified": True, "snapshot_sha256": self.origin["snapshot_sha256"],
                             "source_version": owner["source_version"]},
                   "memberPublication": member, "notificationReadiness": readiness,
                   "notificationPreview": notice, "notifications": {**notice, "dry_run": False}}
        waiting.pop("error")
        atomic_write(self.fixture.origin, waiting)
        return waiting

    def test_true_waiting_archive_is_not_completed_daily(self):
        self.waiting()
        result = backlog.validate_origin(self.repo, self.runtime, self.ctx,
                                        self.fixture.origin, file_sha(self.fixture.origin))
        self.assertEqual(result["kind"], "ARCHIVED_PUBLISHED_WAITING_FUNDAMENTALS")
        self.assertFalse(read(self.fixture.origin)["ok"])

    def test_waiting_all_research_verified_but_not_published_remains_recoverable(self):
        waiting = self.waiting()
        waiting["notificationReadiness"]["verified"] = 1
        for key in ("notificationPreview", "notifications"):
            waiting[key]["fundamental_readiness"]["verified"] = 1
        atomic_write(self.fixture.origin.parent / "notify-preview.stdout", waiting["notificationPreview"])
        atomic_write(self.fixture.origin, waiting)
        result = backlog.validate_origin(self.repo, self.runtime, self.ctx, self.fixture.origin, file_sha(self.fixture.origin))
        self.assertEqual(result["kind"], "ARCHIVED_PUBLISHED_WAITING_FUNDAMENTALS")

    def test_waiting_rejects_staged_unknown_send_or_false_primary(self):
        for change in ("staged", "unknown", "send", "member", "publication"):
            waiting = self.waiting()
            with self.subTest(change=change):
                if change == "staged": waiting["notifications"]["notification_staged"] = True
                if change == "unknown": waiting["notifications"]["pending_discord_messages"] = 0
                if change == "send": atomic_write(self.fixture.origin.parent / "notify.process.json", {"code": 0})
                if change == "member": waiting["memberPublication"] = {"published": False}
                if change == "publication": waiting["notificationReadiness"]["publication_verified"] = 1
                atomic_write(self.fixture.origin, waiting)
                with self.assertRaises(ValueError):
                    backlog.validate_origin(self.repo, self.runtime, self.ctx, self.fixture.origin, file_sha(self.fixture.origin))
            (self.fixture.origin.parent / "notify.process.json").unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
