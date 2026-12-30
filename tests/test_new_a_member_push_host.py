"""No remote processes. All device rows, HTTP messages and receipts are synthetic."""

from datetime import datetime
from email.message import Message
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from weak_early_beta.new_a import member_push_host as host
from weak_early_beta.new_a.files import atomic_write, encode, file_sha, private_root, read
from weak_early_beta.new_a.publisher import LocalD1, _import_statement_allowed, hash_text, is_read_only_select


MIGRATIONS = Path(__file__).resolve().parents[1] / "weak-early-beta-gate/member-migrations"
DAY = "2026-12-30"
NOW = datetime.fromisoformat(DAY + "T17:01:00+09:00")
MIDNIGHT = datetime.fromisoformat("2026-12-31T00:00:00+09:00")
MS = int(NOW.timestamp() * 1000)
READY = {"status": "READY", "dataset_id": "a-" + "a" * 24, "revision": 17, "as_of": DAY, "source_version": "c" * 64}
RELEASE = {"source_commit": "d" * 40, "version_id": "12345678-1111-2222-3333-1234567890ab",
           "build_input_sha256": "a" * 64, "policy_sha256": "b" * 64}
PROJECTION = "4" * 64


class MemberPushHostTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.repo = Path(folder.name).resolve()
        self.root = private_root(self.repo)
        self.views = self.root / "private-reference"
        for mask in range(4):
            atomic_write(self.views / str(mask) / "notice-counts.json", {
                "source": READY, "filter": mask, "for_date": "2027-01-04",
                "levels": {level: {"entry": i, "entry_ex": min(i, 1), "exit": mask, "rights": 0, "earnings": 2}
                           for i, level in enumerate(host._LEVELS)},
            })
        self.pin = self.retain()
        self.doc = read(self.root / host._PLAN)
        # Neither SQLite connection can reach the other database's tables.
        self.member = LocalD1(":memory:", MIGRATIONS / "0001_new_a_member_storage.sql")
        self.addCleanup(self.member.close)
        self.db = LocalD1(":memory:", MIGRATIONS / "0007_new_a_member_push.sql")
        self.addCleanup(self.db.close)
        self.sql = self.db.query
        identity = host._identity(READY)
        self.member.query("INSERT INTO private_projection_manifest VALUES(?,?,'{}')", (identity, PROJECTION))
        self.member.query("INSERT INTO private_projection_ready VALUES(1,?,?)", (identity, PROJECTION))
        self.sql("UPDATE new_a_push_gate SET phase='paid',revision=2,updated_at_ms=?", (MS-10,))
        for n in range(1, 6):
            self.sql("""INSERT INTO new_a_push_devices
                (device_hash,scope,sealed,vapid_hash,revision,enabled,choices_json,enrolled_at_ms,updated_at_ms,test_device)
                VALUES (?,?,'private fixture',?,?,1,'{}',?,?,?)""",
                     (f"{n:064x}", "2"*64, "3"*64, n, MS-80, MS-75, int(n == 1)))
        self.sql("""INSERT INTO new_a_push_test
             (singleton,device_hash,scope,proof_hash,status,reason,reserved_at_ms,accepted_at_ms,clicked_at_ms)
             VALUES (1,?,?,?,'accepted','ok',?,?,?)""",
                 (f"{1:064x}", "2"*64, "a"*64, MS-60, MS-45, MS-15))
        self.tokens = []

    def retain(self):
        return host.retain_plan(self.root, self.views, READY, PROJECTION, RELEASE)

    def send(self, token, *, state="accepted", used_at=None):
        # Emulate the trusted Worker side; these SQL reads must never run in the host.
        self.tokens.append(token)
        sha = hash_text(token)
        rows = self.sql("SELECT * FROM new_a_push_batches WHERE token_hash=?", (sha,))
        self.assertEqual(len(rows), 1)
        batch = rows[0]
        self.assertNotIn(token, encode(batch))
        self.assertIsNone(batch["used_at_ms"])
        self.assertEqual(json.loads(batch["plan_json"]), self.doc["plan"])
        self.assertEqual(batch["expires_at_ms"] - batch["created_at_ms"], 120000)
        used = batch["created_at_ms"] if used_at is None else int(used_at.timestamp() * 1000)
        self.sql("UPDATE new_a_push_batches SET used_at_ms=? WHERE token_hash=?", (used, sha))
        devices = json.loads(batch["devices_json"])
        for item in devices:
            self.sql("INSERT INTO new_a_push_deliveries VALUES(?,?,?,?,?,?,?)",
                     (item["device_hash"], DAY, sha, item["revision"], 1, state, used))
        return {key: len(devices) if key == state else 0 for key in host._OUTCOMES}

    def dispatch(self, *, post=None, now=NOW, current=lambda: None):
        return host._run_batches(self.db, self.doc, member=self.member, clock=lambda: now,
                                 post=post or self.send, current=current)

    def test_four_builds_have_exact_counts_after_new_year(self):
        self.assertEqual(file_sha(self.root / host._PLAN), self.pin)
        plan = self.doc["plan"]
        self.assertEqual(len(plan["plans"]), 12)
        self.assertEqual(plan["plans"]["return_priority:3"],
                         {"entry": 2, "entry_ex": 1, "exit": 3, "rights": 0, "earnings": 2})
        for mask in range(4):
            self.assertEqual(plan["plans"][f"defensive:{mask}"]["entry_ex"], 0)
            self.assertEqual(plan["plans"][f"medium:{mask}"]["entry_ex"], 1)
        self.assertEqual(plan["for_date"], "2027-01-04")
        self.assertEqual(plan["source"], READY)

    def test_entry_ex_is_required_and_bounded_by_entry_at_build_and_dispatch(self):
        path = self.views / "2/notice-counts.json"
        source = read(path)
        original = source["levels"]["medium"]
        for invalid in ("missing", None, True, False, "1", 1.0, -1, 2, 1001):
            with self.subTest(invalid=invalid):
                counts = {**original, "entry_ex": invalid}
                if invalid == "missing":
                    del counts["entry_ex"]
                source["levels"]["medium"] = counts
                atomic_write(path, source)
                with self.assertRaisesRegex(ValueError, "counts unavailable"):
                    self.retain()
                self.doc["plan"]["plans"]["medium:2"] = counts
                with self.assertRaisesRegex(ValueError, "counts unavailable"):
                    self.dispatch()
        self.assertFalse(self.tokens)
        self.assertFalse(self.sql("SELECT * FROM new_a_push_batches"))
        self.assertEqual(file_sha(self.root / host._PLAN), self.pin)

    def test_final_entitlement_and_ex_date_entry_counts_are_independent(self):
        path = self.views / "0/notice-counts.json"
        source = read(path)
        source["levels"]["defensive"].update(entry=0, entry_ex=0, rights=3)
        source["levels"]["medium"].update(entry=1, entry_ex=1, rights=0)
        atomic_write(path, source)
        self.retain()
        self.doc = read(self.root / host._PLAN)
        self.assertEqual(self.dispatch()["status"], "verified")
        for row in self.sql("SELECT plan_json FROM new_a_push_batches"):
            plans = json.loads(row["plan_json"])["plans"]
            self.assertEqual(plans["defensive:0"], source["levels"]["defensive"])
            self.assertEqual(plans["medium:0"], source["levels"]["medium"])

    def test_unavailable_inconsistent_or_unsafe_build_is_never_zero_filled(self):
        path = self.views / "1/notice-counts.json"
        original = read(path)
        for change in ({"source": {**READY, "revision": 11}}, {"filter": True}, {"for_date": None},
                       {"for_date": DAY}, {"endpoint": "extra"}, {"levels": {}}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                atomic_write(path, {**original, **change})
                self.retain()
        for count in (None, False, 1.2, -1, 1001, "0"):
            with self.subTest(count=count), self.assertRaises(ValueError):
                original["levels"]["medium"]["entry"] = count
                atomic_write(path, original)
                self.retain()
        original["levels"]["medium"] = None
        atomic_write(path, original)
        with self.assertRaises(ValueError):
            self.retain()
        path.unlink()
        with self.assertRaises(OSError):
            self.retain()
        self.assertEqual(file_sha(self.root / host._PLAN), self.pin)

    def test_host_only_reads_aggregates_and_never_replays(self):
        def bounded_query(statement, args):
            self.assertTrue(_import_statement_allowed(statement) or is_read_only_select(statement))
            rows = self.sql(statement, args)
            for row in rows:
                self.assertFalse(set(row) - {"phase", "revision", "proven", "prior", "remaining", "devices",
                                             "matched", "total", *host._OUTCOMES})
            return rows

        with patch.object(self.db, "query", bounded_query):
            receipt = self.dispatch()
            self.assertEqual(receipt["status"], "verified")
            self.assertEqual(receipt["counts"]["accepted"], 5)
            self.assertEqual(len(set(self.tokens)), 2)
            with self.assertRaises(ValueError):
                self.dispatch()
        self.assertEqual(len(self.tokens), 2)

    def test_off_owner_only_and_unproven_paid_gate(self):
        for phase in ("off", "owner_test"):
            self.sql("UPDATE new_a_push_gate SET phase=?", (phase,))
            self.assertEqual(self.dispatch(), {"status": "disabled"})
        self.sql("UPDATE new_a_push_gate SET phase='paid'")
        for clicked, failed in [(None, None), (MS, None), (MS-15, MS-20)]:
            self.sql("UPDATE new_a_push_test SET clicked_at_ms=?,display_failed_at_ms=?", (clicked, failed))
            with self.assertRaises(ValueError):
                self.dispatch()
        self.assertEqual(self.tokens, [])
        self.assertFalse(self.sql("SELECT * FROM new_a_push_batches"))

    def test_omits_revoked_paused_expired_and_late_enrollments(self):
        self.sql("UPDATE new_a_push_devices SET revoked_at_ms=?,sealed='',enabled=0 WHERE revision=1", (MS,))
        self.sql("UPDATE new_a_push_devices SET enabled=0 WHERE revision=2")
        self.sql("UPDATE new_a_push_devices SET expires_at_ms=? WHERE revision=3", (MS,))
        self.sql("UPDATE new_a_push_devices SET enrolled_at_ms=?,updated_at_ms=? WHERE revision=4", (MS+1, MS+1))
        outcome = self.dispatch(post=lambda token: self.send(token, state="suppressed"))
        self.assertEqual(outcome["counts"]["suppressed"], 1)
        self.assertEqual(self.sql("SELECT device_revision FROM new_a_push_deliveries"), [{"device_revision": 5}])

    def test_no_batch_before_source_close_or_after_marker_drift(self):
        for instant in ("2026-12-30T15:29:59+09:00", "2026-12-29T22:00:00+09:00"):
            with self.assertRaises(ValueError):
                self.dispatch(now=datetime.fromisoformat(instant))
        close = datetime.fromisoformat("2026-12-30T06:30:00+00:00")
        self.assertEqual(host._timestamp(lambda: close, DAY), int(close.timestamp() * 1000))
        self.member.query("UPDATE private_projection_ready SET digest=?", ("9" * 64,))
        with self.assertRaises(ValueError):
            self.dispatch(now=MIDNIGHT)
        self.assertFalse(self.tokens)
        self.assertFalse(self.sql("SELECT * FROM new_a_push_batches"))

    def test_year_end_delay_is_valid_through_the_entire_next_trading_date_in_jst(self):
        self.assertEqual(self.doc["plan"]["for_date"], "2027-01-04")
        for instant in ("2026-12-31T00:00:00+09:00", "2027-01-01T12:00:00+09:00",
                        "2027-01-04T09:00:00+09:00", "2027-01-04T15:30:00+09:00",
                        "2027-01-04T23:59:59.999+09:00"):
            with self.subTest(instant=instant):
                now = datetime.fromisoformat(instant)
                self.assertEqual(host._timestamp(lambda: now, DAY), int(now.timestamp() * 1000))
        for instant in ("2027-01-05T00:00:00+09:00", "2027-01-04T15:00:00+00:00", "2027-01-06T12:00:00+09:00"):
            with self.subTest(instant=instant), self.assertRaisesRegex(ValueError, "plan date has passed"):
                self.dispatch(now=datetime.fromisoformat(instant))
        self.assertFalse(self.sql("SELECT * FROM new_a_push_batches"))
        self.assertFalse(self.tokens)

    def test_unused_batch_expires_when_its_plan_date_ends_even_with_token_time_left(self):
        before = datetime.fromisoformat("2027-01-04T23:59:59+09:00")
        after = datetime.fromisoformat("2027-01-05T00:00:00+09:00")
        with self.assertRaisesRegex(ValueError, "plan date has passed"):
            host._run_batches(self.db, self.doc, member=self.member, clock=Mock(side_effect=[before, before, after]),
                              post=self.send, current=lambda: None)
        self.assertEqual(self.sql("SELECT used_at_ms FROM new_a_push_batches"), [{"used_at_ms": None}])
        self.assertFalse(self.tokens)

    def test_midnight_between_issue_and_post_keeps_one_original_session(self):
        before = datetime.fromisoformat("2026-12-30T23:59:59+09:00")
        clock = Mock(side_effect=[before, before, MIDNIGHT, MIDNIGHT, MIDNIGHT, MIDNIGHT, MIDNIGHT])
        result = host._run_batches(self.db, self.doc, member=self.member, clock=clock,
                                   post=lambda token: self.send(token, used_at=MIDNIGHT), current=lambda: None)
        self.assertEqual(result["counts"]["accepted"], 5)
        self.assertEqual(len(self.tokens), 2)
        self.assertEqual(self.sql("SELECT as_of,COUNT(*) AS n FROM new_a_push_deliveries GROUP BY as_of"),
                         [{"as_of": DAY, "n": 5}])
        for row in self.sql("SELECT plan_json FROM new_a_push_batches"):
            self.assertEqual(json.loads(row["plan_json"])["for_date"], "2027-01-04")
        with self.assertRaisesRegex(ValueError, "prior attempt"):
            self.dispatch(now=MIDNIGHT)
        self.assertEqual(len(self.tokens), 2)

    def test_crossing_midnight_does_not_extend_an_expired_batch(self):
        before = datetime.fromisoformat("2026-12-30T23:58:00+09:00")
        with self.assertRaisesRegex(ValueError, "batch no longer current"):
            host._run_batches(self.db, self.doc, member=self.member,
                              clock=Mock(side_effect=[before, before, MIDNIGHT]),
                              post=self.send, current=lambda: None)
        with self.assertRaisesRegex(ValueError, "prior attempt"):
            self.dispatch(now=MIDNIGHT)
        self.assertFalse(self.tokens)

    def test_still_current_after_the_year_end_break_and_unknown_cannot_retry(self):
        late = datetime.fromisoformat("2027-01-04T10:00:00+09:00")
        with self.assertRaisesRegex(ValueError, "requires reconciliation"):
            self.dispatch(post=lambda token: self.send(token, state="unknown"), now=late)
        with self.assertRaisesRegex(ValueError, "prior attempt"):
            self.dispatch(now=late)
        self.assertEqual(len(self.tokens), 1)

    def test_projection_changed_between_state_insert_and_handoff_stops_without_replay(self):
        def replace_after_issue(statement, values):
            result = self.sql(statement, values)
            if statement == host._ISSUE:
                self.member.query("UPDATE private_projection_ready SET digest=?", ("9"*64,))
            return result

        with patch.object(self.db, "query", replace_after_issue), self.assertRaisesRegex(ValueError, "projection changed"):
            self.dispatch()
        self.assertEqual(self.sql("SELECT used_at_ms FROM new_a_push_batches"), [{"used_at_ms": None}])
        self.member.query("UPDATE private_projection_ready SET digest=?", (PROJECTION,))
        with self.assertRaisesRegex(ValueError, "prior attempt"):
            self.dispatch()
        self.assertFalse(self.tokens)

    def test_shared_database_or_unavailable_projection_cannot_issue_a_token(self):
        with self.assertRaisesRegex(ValueError, "independent"):
            host._run_batches(self.db, self.doc, member=self.db, clock=lambda: NOW, post=self.send, current=lambda: None)
        with patch.object(self.member, "query", side_effect=TimeoutError()), self.assertRaises(TimeoutError):
            self.dispatch()
        self.assertFalse(self.tokens)
        self.assertFalse(self.sql("SELECT * FROM new_a_push_batches"))

    def test_member_projection_is_read_only_and_rechecked_for_every_batch(self):
        def post(token):
            totals = self.send(token)
            self.member.query("DELETE FROM private_projection_ready")
            return totals

        with self.assertRaisesRegex(ValueError, "projection changed"):
            self.dispatch(post=post)
        self.assertEqual(len(self.tokens), 1)
        self.assertEqual(len(self.sql("SELECT * FROM new_a_push_batches")), 1)

    def test_gate_drift_before_issue_or_lock_loss_before_post(self):
        with self.assertRaises(ValueError):
            self.dispatch(current=lambda: self.sql("UPDATE new_a_push_gate SET revision=revision+1"))
        with self.assertRaisesRegex(ValueError, "lock"):
            self.dispatch(current=Mock(side_effect=[None, ValueError("lock")]))
        self.assertFalse(self.tokens)
        with self.assertRaises(ValueError):
            self.dispatch()

    def test_unknown_response_stops_at_first_batch(self):
        with self.assertRaises(ValueError):
            self.dispatch(post=lambda token: self.send(token, state="unknown"))
        self.assertEqual(len(self.tokens), 1)
        self.assertEqual(len(self.sql("SELECT * FROM new_a_push_deliveries")), 3)

    def test_timeout_after_acceptance_does_not_repeat(self):
        def dispatch_then_timeout(token):
            self.send(token)
            raise TimeoutError()

        with self.assertRaises(TimeoutError):
            self.dispatch(post=dispatch_then_timeout)
        with self.assertRaises(ValueError):
            self.dispatch()
        self.assertEqual(len(self.tokens), 1)

    def test_rejects_unconfirmed_or_forged_http_totals(self):
        def mismatched_post(token):
            return {**self.send(token), "accepted": 2, "rejected": 1}

        with self.assertRaises(ValueError):
            self.dispatch(post=mismatched_post)
        self.assertEqual(len(self.tokens), 1)

    def test_http_transport_is_fixed_token_only_bounded_no_redirect(self):
        with patch.object(host.http.client, "HTTPSConnection") as constructor:
            client = constructor.return_value
            response = client.getresponse.return_value
            response.headers = Message()
            response.headers["Content-Type"] = "application/json; charset=utf-8"
            response.status = 200
            response.read.return_value = b'{"accepted":1}'
            token = "5" * 64
            self.assertEqual(host._post(token), {"accepted": 1})
            constructor.assert_called_once_with("tentei-kyokuchi-cloud.ipo-ken5-5489.workers.dev", port=443, timeout=60)
            client.request.assert_called_once_with("POST", "/cloud-app/notify-dispatch",
                body=encode({"token": token}).encode("ascii"),
                headers={"Content-Type": "application/json", "Accept": "application/json"})
            for status, content in [(307, b'{}'), (500, b'{}'), (200, b"x"*1025), (200, b'{"a":0,"a":0}')]:
                response.status, response.read.return_value = status, content
                with self.assertRaises(ValueError):
                    host._post(token)
            self.assertEqual(client.request.call_count, 5)
            self.assertEqual(client.close.call_count, 5)

    def handoff(self, **changes):
        receipt = {"schema": "NEW_A_MEMBER_PUBLICATION_V1", "active_readback_verified": True, "published": True,
                   "projection_sha256": PROJECTION, "same_generation_replay": False, "notice_plan_sha256": self.pin,
                   "worker_version_id": RELEASE["version_id"], "source": READY}
        started = "2026-12-30T07:00:00.000Z"
        terminal = {"identity": "WEAK_EARLY_CLOUD_DAILY_V1", "ok": True, "latestSession": DAY,
                    "date": DAY, "startedAt": started, "completedAt": "2026-12-30T07:45:00.000Z",
                    "new_a": {"owner_publication_verified": True, "strategy": "A_BASE", "entry": "new-a-verified-daily-v1",
                              "dataset_id": READY["dataset_id"], "source_version": READY["source_version"],
                              "snapshot_sha256": "6"*64},
                    "deployment": {"reusedApprovedCodeOnly": True, "worker": "tentei-kyokuchi-cloud",
                                   "headSha": RELEASE["source_commit"], "versionId": RELEASE["version_id"]},
                    "memberPublication": receipt, **changes}
        runtime = self.repo / ".cache/weak_early_beta/daily_runtime"
        path = runtime / "daily-2026-12-30T07-00-00-000Z/result.json"
        atomic_write(path, terminal)
        atomic_write(runtime / "daily-latest.json", terminal)
        atomic_write(self.root / "latest-member-publication.json", terminal["memberPublication"])
        (runtime / "daily.lock").write_text(started, encoding="utf-8")
        atomic_write(path.parent / "member-push-dispatch.json", {
            "identity": "CLOUD_MEMBER_PUSH_DISPATCH_V1", "date": DAY, "startedAt": started,
            "resultSha256": file_sha(path), "status": "pending"})
        return path

    def test_terminal_pins_live_lock_receipt_plan_and_single_claim(self):
        with patch.object(host, "_clock", return_value=NOW):
            for changed in ({"originalRunId": "retry"}, {"ok": False}, {"latestSession": "2026-12-29"}):
                with self.assertRaises(ValueError):
                    host._load_handoff(self.repo, self.handoff(**changed))
            path = self.handoff()
            receipt = read(path)["memberPublication"]
            with self.assertRaises(ValueError):
                host._load_handoff(self.repo, self.handoff(memberPublication={**receipt, "same_generation_replay": True}))
            path = self.handoff()
            atomic_write(self.root / host._PLAN, {**self.doc, "source_commit": "7"*40})
            with self.assertRaises(ValueError):
                host._load_handoff(self.repo, path)
            self.retain()
            document, snapshot, current = host._load_handoff(self.repo, path)
            self.assertEqual(document, self.doc)
            self.assertEqual(snapshot, "6"*64)
            with self.assertRaises(FileExistsError):
                host._load_handoff(self.repo, path)
            (path.parent.parent / "daily.lock").write_text("another run", encoding="utf-8")
            with self.assertRaises(ValueError):
                current()

    def test_shared_plan_requires_exact_first_activation_and_approved_worker(self):
        terminal = read(self.handoff())
        receipt, deployment = terminal["memberPublication"], terminal["deployment"]
        self.assertEqual(host._load_plan(self.root, receipt, deployment), self.doc)
        for change in ({"same_generation_replay": True}, {"published": False}, {"active_readback_verified": False},
                       {"source": {**READY, "revision": 18}}, {"notice_plan_sha256": "0"*64},
                       {"projection_sha256": "0"*64}, {"worker_version_id": "0"*36}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                host._load_plan(self.root, {**receipt, **change}, deployment)
        for change in ({"worker": "another-worker"}, {"headSha": "e"*40},
                       {"versionId": "12345678-1111-2222-3333-1234567890ac"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                host._load_plan(self.root, receipt, {**deployment, **change})
        self.assertFalse(self.sql("SELECT * FROM new_a_push_batches"))

    def configure_host(self, runtime):
        node = self.repo / "node-fixture"
        node.touch()
        atomic_write(self.repo / ".cache/weak_early_beta/daily-runner.config.json",
                     {"repoPath": str(self.repo), "nodePath": str(node), "runtimeDir": str(runtime)})
        atomic_write(self.repo / "weak-early-beta-gate/wrangler.jsonc", {"name": "tentei-kyokuchi-cloud",
                     "vars": {"CLOUD_MEMBER_VIEW_ENABLED": "true", "CLOUD_PUSH_MEMBERSHIP_POLICY": "whop_managed_discord_role"}})

    def test_shared_delivery_rejects_changed_authority_owner_or_snapshot_after_midnight(self):
        runtime = self.repo / ".cache/weak_early_beta/daily_runtime"
        runtime.mkdir()
        self.configure_host(runtime)
        snapshot = "6"*64
        for fault in ("runtime", "release", "owner", "snapshot", "lease"):
            release = {**RELEASE, "source_commit": "e"*40} if fault == "release" else RELEASE
            ready = {**READY, "revision": 18} if fault == "owner" else READY
            manifest = {"as_of": DAY, "daily_snapshot_sha256": "5"*64 if fault == "snapshot" else snapshot}
            current = Mock(side_effect=ValueError("lost lease") if fault == "lease" else None)
            with (self.subTest(fault=fault), patch.object(host, "_clock", return_value=MIDNIGHT),
                  patch.object(host, "__file__", str(self.repo / "weak_early_beta/new_a/member_push_host.py")),
                  patch.object(self.db, "close"), patch.object(self.member, "close"),
                  patch.object(host, "WranglerD1", side_effect=[self.db, Mock(), self.member]),
                  patch.object(host, "_verified_release", return_value=release),
                  patch.object(host, "current_owner_input", return_value=(ready, manifest, "9"*64, None)),
                  patch.object(host, "observe_normal_response"), patch.object(host, "_post") as post):
                with self.assertRaises(ValueError):
                    host._deliver(self.repo, runtime / "other" if fault == "runtime" else runtime,
                                  self.doc, snapshot, current)
                post.assert_not_called()
                self.assertFalse(self.sql("SELECT * FROM new_a_push_batches"))
                if fault == "lease":
                    current.assert_called()

    def test_production_shape_with_isolated_approved_release_and_only_member_writes(self):
        path = self.handoff(completedAt="2026-12-30T15:00:00.000Z")
        self.configure_host(path.parent.parent)
        owner = Mock()
        with patch.object(host, "_clock", return_value=MIDNIGHT), \
             patch.object(host, "__file__", str(self.repo / "weak_early_beta/new_a/member_push_host.py")), \
             patch.object(host, "WranglerD1", side_effect=[self.db, owner, self.member]) as factory, \
             patch.object(host, "_verified_release", return_value=RELEASE), \
             patch.object(host, "current_owner_input", return_value=(
                 READY, {"as_of": DAY, "daily_snapshot_sha256": "6"*64}, "9"*64, None)), \
             patch.object(host, "observe_normal_response") as observed, patch.object(host, "_post", self.send):
            result = host.after_publication(self.repo, path)
        self.assertEqual(result["counts"]["accepted"], 5)
        self.assertEqual(factory.call_args_list[0].kwargs["binding"], "CLOUD_MEMBER_STATE_DB")
        self.assertTrue(factory.call_args_list[1].kwargs["require_primary"])
        self.assertEqual(factory.call_args_list[2].kwargs["binding"], "CLOUD_MEMBER_DB")
        self.assertEqual(observed.call_count, 1)
        owner.query.assert_not_called()
        owner.close.assert_called_once()

    def test_child_error_is_sanitized(self):
        with patch.object(host, "after_publication", side_effect=ValueError("sensitive endpoint and token")), \
             patch("sys.argv", ["module", "--after-publication", "result.json"]), patch("builtins.print") as output:
            host.main()
        output.assert_called_once_with('{"status":"reconcile-required"}')


if __name__ == "__main__":
    unittest.main()
