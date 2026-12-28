"""Synthetic retained claims and real isolated SQLite; no HTTP or real sending."""

from copy import deepcopy
import json
import sqlite3
import unittest
from pathlib import Path
from unittest.mock import patch

from tests import test_new_a_fundamentals as fundamental_fixture
from weak_early_beta.new_a import notification_fundamentals as gate, notifications
from weak_early_beta.new_a.files import atomic_write, file_sha, read
from weak_early_beta.new_a.publisher import LocalD1, publish_bundle, hash_text

REPO = Path(__file__).resolve().parents[1]


def js(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


class NotificationFundamentals(unittest.TestCase):
    def setUp(self):
        self.f = fundamental_fixture.NewAFundamentalTests()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.root, self.repo, self.day = self.f.root, self.f.repo, self.f.day
        # Keep the complete snapshot/manifest chain real for notify_day integration.
        from weak_early_beta.new_a.files import digest
        snapshot = read(self.f.target / "snapshot.json")
        snapshot["data_status"] = "COMPLETED"
        snapshot["payload_sha256"] = digest({k: v for k, v in snapshot.items() if k != "payload_sha256"})
        atomic_write(self.f.target / "snapshot.json", snapshot)
        manifest = read(self.f.base / "manifest.json")
        manifest["daily_snapshot_sha256"] = snapshot["payload_sha256"]
        atomic_write(self.f.base / "manifest.json", manifest)
        receipt = read(self.f.base / "receipt.json")
        receipt.update(daily_snapshot_sha256=snapshot["payload_sha256"], manifest_sha256=file_sha(self.f.base / "manifest.json"))
        atomic_write(self.f.base / "receipt.json", receipt)
        run = read(self.root / "latest-run.json"); run["snapshot_sha256"] = snapshot["payload_sha256"]
        atomic_write(self.root / "latest-run.json", run)
        prepared = self.f.prepare()
        self.claim = Path(prepared["claimPath"])
        report = self.f.report(read(self.claim)["alerts"][0])
        self.f.finish(self.f.emit_reports(prepared, [report]))
        run = read(self.root / "latest-run.json")
        run.pop("delayed_recovery", None)
        atomic_write(self.root / "latest-run.json", run)
        self.owner = LocalD1(self.repo / "owner.sqlite", REPO / "weak-early-beta-gate/schema/new-a-private.sql")
        self.addCleanup(self.owner.close)
        self.member = LocalD1(self.repo / "member.sqlite", REPO / "weak-early-beta-gate/member-migrations/0001_new_a_member_storage.sql")
        self.addCleanup(self.member.close)
        self.member.db.executescript((REPO / "weak-early-beta-gate/member-migrations/0005_new_a_member_fundamental_reports.sql").read_text())
        self.member.db.commit()
        with sqlite3.connect(self.root / "daily-live.sqlite") as db:
            db.execute("CREATE TABLE events(event_id TEXT PRIMARY KEY,event_json TEXT)")
            db.execute("INSERT INTO events VALUES(?,?)", (self.f.event["event_id"], js(self.f.event)))
        self.publish()

    def publish(self):
        self.run = read(self.root / "latest-run.json")
        self.bundle = Path(self.run["bundle_directory"])
        self.snapshot = read(self.run["snapshot_file"])
        self.publication = publish_bundle(self.owner, self.bundle)
        self.publication.update(published=True, active_readback_verified=True, existing_owner_gate_verified=True)
        atomic_write(self.root / "latest-publication.json", self.publication)
        self.published = read(self.bundle / "presentation-000.json")[0]
        report = self.published["fundamental"]
        member_report = {"date": self.day, "symbol": self.f.row["symbol"], "company_name": "テスト社",
                         "analysis_cutoff": report["analysisCutoff"], "fields": report["fields"]}
        self.report_json = js(member_report)
        self.report_sha = hash_text(self.report_json)
        self.source = {"status": "READY", **{key: self.publication[key] for key in
                       ("dataset_id", "revision", "as_of", "source_version")}}
        self.identity = js(self.source)
        self.history_part = js({"kind": "history", "index": 0, "rows": [
            {"date": self.day, "symbol": self.f.row["symbol"], "state": "WATCHING", "fundamental_sha256": self.report_sha}]})
        manifest = {"schema": "NEW_A_SHARED_READONLY_VIEW_V3", "audience": "AUTHENTICATED_TIERED_DISCORD_VIEW",
                    "source": self.source, "history_layout": {"premium_pages": 1, "completed_pages": 0},
                    "parts": [{"kind": "history", "index": 0, "rows": 1,
                               "bytes": len(self.history_part.encode()), "sha256": hash_text(self.history_part)}]}
        self.member_manifest = js(manifest)
        self.member_digest = hash_text(self.member_manifest)
        self.member.query("INSERT OR REPLACE INTO private_projection_manifest VALUES(?,?,?)",
                          (self.identity, self.member_digest, self.member_manifest))
        self.member.query("INSERT OR REPLACE INTO private_projection_part VALUES(?,'history',0,?)", (self.identity, self.history_part))
        self.member.query("INSERT OR REPLACE INTO private_projection_fundamental VALUES(?,?,?)", (self.identity, self.report_sha, self.report_json))
        self.member.query("INSERT OR REPLACE INTO private_projection_ready VALUES(1,?,?)", (self.identity, self.member_digest))
        atomic_write(self.root / "latest-member-publication.json", {
            "published": True, "active_readback_verified": True, "source": self.source,
            "projection_sha256": self.member_digest})

    def ready(self, **kwargs):
        return gate.notification_readiness(self.root, date=self.day, run=self.run, snapshot=self.snapshot,
                                           publication=self.publication, owner_db=self.owner, member_db=self.member, **kwargs)

    def held(self):
        result = self.ready()
        self.assertEqual(result["status"], gate.WAITING)
        self.assertFalse(result["ready"])
        return result

    def change_member_report(self, report):
        self.member.query("UPDATE private_projection_fundamental SET json=? WHERE identity=? AND sha256=?",
                          (js(report), self.identity, self.report_sha))

    def test_exact_original_claim_seven_fields_and_both_primary_views_are_ready(self):
        before = {p: file_sha(p) for p in (self.claim, self.root / "latest-run.json",
                  self.root / "fundamentals/verified" / (self.day + ".json"))}
        result = self.ready()
        self.assertTrue(result["ready"])
        self.assertEqual((result["required"], result["verified"], result["publication_verified"]), (1, 1, 1))
        self.assertEqual(result["owner_source"], self.source)
        self.assertEqual(before, {p: file_sha(p) for p in before})

    def test_held_research_blocks_even_if_visible_body_looks_successful(self):
        receipt = self.root / "fundamentals/verified" / (self.day + ".json")
        receipt.unlink()
        self.held()

    def test_changed_verified_receipt_is_unknown_not_zero(self):
        receipt = self.root / "fundamentals/verified" / (self.day + ".json")
        value = read(receipt); value["reports"][0]["auditStatus"] = "fail"
        atomic_write(receipt, value)
        self.held()

    def test_verified_not_published_holds_with_honest_verified_count(self):
        actual = gate.fundamental_backlog.coverage(self.repo)
        actual["items"][0]["status"] = "VERIFIED_NOT_PUBLISHED"
        with patch.object(gate.fundamental_backlog, "coverage", return_value=actual):
            self.assertEqual(self.held()["verified"], 1)

    def test_partial_batch_keeps_actual_verified_count_instead_of_claiming_zero(self):
        actual = gate.fundamental_backlog.coverage(self.repo)
        second = {**actual["items"][0], "symbol": "2222", "episode_identity": "2222|" + self.day + "|1",
                  "event_id": "d" * 64, "status": "RESEARCH_HELD"}
        actual["items"].append(second)
        self.snapshot = deepcopy(self.snapshot)
        self.snapshot["events"].append({**self.snapshot["events"][0], "symbol": "2222", "event_id": "d" * 64})
        self.snapshot["new_live_signals"] = 2
        with patch.object(gate.fundamental_backlog, "coverage", return_value=actual):
            result = self.held()
        self.assertEqual((result["required"], result["verified"], result["publication_verified"]), (2, 1, 0))

    def test_reviewed_editorial_text_is_normalized_to_verified_original(self):
        original = deepcopy(self.published["fundamental"])
        corrected = deepcopy(original)
        corrected["fields"][4]["text"] = "明示された校正済み注意点"
        values = read(self.bundle / "presentation-000.json")
        values[0]["fundamental"] = corrected
        text = js(values)
        (self.bundle / "presentation-000.json").write_bytes(text.encode())
        manifest = read(self.bundle / "manifest.json")
        manifest["source_version"] = "f" * 64
        manifest["input_header"]["source_version"] = "f" * 64
        manifest["collections"]["presentation"][0].update(sha256=hash_text(text), bytes=len(text.encode()))
        from weak_early_beta.new_a.files import encode
        (self.bundle / "manifest.json").write_bytes(encode(manifest).encode())
        receipt = read(self.bundle / "receipt.json")
        receipt.update(manifest_sha256=file_sha(self.bundle / "manifest.json"), source_version="f" * 64)
        atomic_write(self.bundle / "receipt.json", receipt)
        self.run["source_version"] = "f" * 64
        atomic_write(self.root / "latest-run.json", self.run)
        self.publish()
        self.held()  # A prose difference without a reviewed correction is never accepted.
        ledger = {"entries": {self.f.episode: {"original": original, "corrected": corrected}}}
        with patch.object(gate.editorial, "retained", return_value=ledger):
            self.assertTrue(self.ready()["ready"])

    def test_unknown_or_missing_coverage_is_not_zero(self):
        for error in (ValueError("unknown coverage"), OSError("read unavailable")):
            with self.subTest(error=type(error).__name__), patch.object(gate.fundamental_backlog, "coverage", side_effect=error):
                self.held()
        actual = gate.fundamental_backlog.coverage(self.repo)
        actual["items"] = []
        with patch.object(gate.fundamental_backlog, "coverage", return_value=actual):
            self.held()

    def test_changed_claim_or_cutoff_cannot_use_another_successful_receipt(self):
        original = self.claim.read_bytes()
        value = read(self.claim); value["analysisStartedAt"] = self.day + "T08:15:00Z"
        atomic_write(self.claim, value)
        self.held()
        self.claim.write_bytes(original)
        report = json.loads(self.report_json); report["analysis_cutoff"] = self.day + "T08:15:00Z"
        self.change_member_report(report)
        self.held()

    def test_owner_part_corruption_and_unpublished_local_generation_are_rejected(self):
        descriptor = read(self.bundle / "manifest.json")["collections"]["presentation"][0]
        self.owner.query("UPDATE new_a_private_parts SET payload_json='[]' WHERE dataset_id=? AND name=?",
                         (self.publication["dataset_id"], descriptor["name"]))
        self.held()

    def test_member_missing_changed_text_or_orphaned_report_is_not_published(self):
        original = self.report_json
        self.member.query("DELETE FROM private_projection_fundamental WHERE identity=?", (self.identity,))
        self.held()
        self.member.query("INSERT INTO private_projection_fundamental VALUES(?,?,?)", (self.identity, self.report_sha, original))
        value = json.loads(original); value["fields"][2]["text"] += " changed"
        self.change_member_report(value)
        self.held()
        self.member.query("UPDATE private_projection_fundamental SET json=? WHERE identity=?", (original, self.identity))
        self.member.query("DELETE FROM private_projection_part WHERE identity=?", (self.identity,))
        self.held()

    def group_fixture(self, count, page_size=7, amend=None):
        published, links, bodies = {}, [], []
        template = json.loads(self.report_json)
        for i in range(count):
            symbol = f"{1000 + i:04}"
            identity = f"{symbol}|{self.day}|test-episode"
            report = dict(self.published["fundamental"], symbol=symbol, identity=f"{self.day}|{symbol}")
            published[identity] = dict(self.published, symbol=symbol, identity=identity, fundamental=report)
            raw = js(dict(template, symbol=symbol))
            sha = hash_text(raw)
            bodies.append((self.identity, sha, raw))
            links.append({"date": self.day, "symbol": symbol, "state": "WATCHING", "fundamental_sha256": sha})
        if amend:
            amend(links)
        manifest = json.loads(self.member_manifest)
        manifest["parts"] = []
        self.member.db.execute("BEGIN")
        self.member.db.executemany("INSERT OR REPLACE INTO private_projection_fundamental VALUES(?,?,?)", bodies)
        for idx, start in enumerate(range(0, len(links), page_size)):
            rows = links[start:start + page_size]
            text = js({"kind": "history", "index": idx, "rows": rows})
            manifest["parts"].append({"kind": "history", "index": idx, "rows": len(rows),
                                      "bytes": len(text.encode()), "sha256": hash_text(text)})
            self.member.query("INSERT OR REPLACE INTO private_projection_part VALUES(?,'history',?,?)",
                              (self.identity, idx, text))
        manifest["history_layout"]["premium_pages"] = len(manifest["parts"])
        digest = hash_text(js(manifest))
        self.member.query("UPDATE private_projection_manifest SET digest=?,json=? WHERE identity=?",
                          (digest, js(manifest), self.identity))
        self.member.db.commit()
        return {"identity": self.identity, "digest": digest}, published

    def test_grouped_reports_check_every_page_with_bounded_selects(self):
        for count, batches in ((12, 1), (257, 17)):
            marker, published = self.group_fixture(count)
            with self.subTest(count=count), patch.object(self.member, "batch", wraps=self.member.batch) as batch:
                gate._member_reports(self.member, marker, self.source, published)
                self.assertEqual(batch.call_count, batches)
                for call in batch.call_args_list:
                    body, pages = call.args[0]
                    self.assertLessEqual(len(body[1]), 17)
                    self.assertLessEqual(len(pages[1]), 20)
                self.member.query("UPDATE private_projection_fundamental SET json='{}' "
                                  "WHERE identity=? AND json_extract(json,'$.symbol')=?",
                                  (self.identity, str(1000 + count - 1)))
                with self.assertRaises(ValueError):
                    gate._member_reports(self.member, marker, self.source, published)

    def test_missing_reordered_and_conflicting_results_cannot_pass(self):
        marker, published = self.group_fixture(12, 4)
        with patch.object(self.member, "batch", wraps=self.member.batch) as batch:
            gate._member_reports(self.member, marker, self.source, published)
        reports, pages = self.member.batch(batch.call_args.args[0])
        for case, reply in {
            "missing set": [reports],
            "swapped sets": [pages, reports],
            "missing body": [reports[:-1], pages],
            "swapped bodies": [reports[::-1], pages],
            "missing page": [reports, pages[:-1]],
            "swapped pages": [reports, pages[::-1]],
            "duplicate page": [reports, [pages[0], pages[0], pages[2]]],
            "wrong page bytes": [reports, [*pages[:2], dict(pages[2], json="[]")]],
            "missing page bytes": [reports, [*pages[:2], dict(pages[2], json=None)]],
        }.items():
            with self.subTest(case=case), patch.object(self.member, "batch", return_value=reply):
                with self.assertRaises(ValueError):
                    gate._member_reports(self.member, marker, self.source, published)

    def test_rehashed_history_rejects_orphan_wrong_link_and_duplicates_within_or_across_pages(self):
        for size, change in ((4, lambda rows: rows.pop()), (4, lambda rows: rows[1].update(fundamental_sha256="f" * 64)),
                             (4, lambda rows: rows.append(rows[0])), (1, lambda rows: rows.append(rows[0])),
                             (4, lambda rows: rows.append(dict(rows[0], symbol="9999", state="invalid")))):
            marker, published = self.group_fixture(3, size, change)
            with self.subTest(size=size, change=change), self.assertRaises(ValueError):
                gate._member_reports(self.member, marker, self.source, published)

    def test_unavailable_batch_or_changed_member_marker_holds(self):
        with patch.object(self.member, "batch", side_effect=RuntimeError("unavailable")):
            self.held()
        marker = gate.read_member_marker(self.member)
        with patch.object(gate, "read_member_marker", side_effect=[marker, dict(marker, digest="f" * 64)]):
            self.held()

    def test_member_current_ready_and_manifest_digest_must_match(self):
        self.member.query("UPDATE private_projection_ready SET digest=?", ("e" * 64,))
        self.held()

    def test_generation_change_during_independent_reads_holds(self):
        original = gate.current_owner_input
        calls = []
        def changing(*args):
            value = original(*args)
            calls.append(1)
            return (*value[:2], "changed-active" if len(calls) == 2 else value[2], value[3])
        with patch.object(gate, "current_owner_input", side_effect=changing):
            self.held()
        self.assertEqual(len(calls), 2)

    def test_ready_check_uses_selects_only_on_both_adapters(self):
        with patch.object(self.owner, "query", wraps=self.owner.query) as owner, \
             patch.object(self.member, "query", wraps=self.member.query) as member:
            self.assertTrue(self.ready()["ready"])
        self.assertTrue(owner.call_args_list and member.call_args_list)
        self.assertTrue(all(call.args[0].lstrip().startswith("SELECT ")
                            for call in owner.call_args_list + member.call_args_list))

    def test_current_verified_zero_needs_no_database_and_does_not_hide_prior_hold(self):
        self.f.build("2026-11-19", [])
        run = read(self.root / "latest-run.json"); run.pop("delayed_recovery", None)
        atomic_write(self.root / "latest-run.json", run)
        snapshot = read(run["snapshot_file"])
        with patch.object(gate, "WranglerD1", side_effect=AssertionError("zero requires no remote access")):
            result = gate.notification_readiness(self.root, date="2026-11-19", run=run, snapshot=snapshot, publication={})
        self.assertTrue(result["ready"])
        self.assertEqual(result["status"], "NO_NEW_SIGNALS")
        self.assertEqual(result["required"], 0)

    def test_direct_notify_holds_before_outbox_creation_or_transport(self):
        # Use the real gate, but supply only our isolated DB adapters at its dependency boundary.
        actual_gate = notifications.notification_readiness
        def check(root, **kwargs):
            return actual_gate(root, owner_db=self.owner, member_db=self.member, **kwargs)
        with patch.object(notifications, "notification_readiness", side_effect=check):
            (self.root / "fundamentals/verified" / (self.day + ".json")).unlink()
            for dry in (True, False):
                result = notifications.notify_day(self.root, date=self.day, dry_run=dry,
                    report_url="https://synthetic.invalid/", transport=lambda _: self.fail("no sending"))
                self.assertEqual(result["status"], gate.WAITING)
                self.assertIsNone(result["pending_discord_messages"])
                self.assertFalse(result["existing_outbox_checked"])
                self.assertFalse((self.root / "notification-outbox.sqlite").exists())

    def test_direct_notify_sends_once_only_after_real_publication_readback(self):
        actual_gate = notifications.notification_readiness
        def check(root, **kwargs):
            return actual_gate(root, owner_db=self.owner, member_db=self.member, **kwargs)
        calls = []
        def send(batch):
            calls.append(batch)
            return {"confirmed": True, "message_id": "synthetic-confirmation"}
        with patch.object(notifications, "notification_readiness", side_effect=check):
            first = notifications.notify_day(self.root, date=self.day, dry_run=False,
                    report_url="https://synthetic.invalid/", transport=send)
            again = notifications.notify_day(self.root, date=self.day, dry_run=False,
                    report_url="https://synthetic.invalid/", transport=send)
        self.assertEqual(first["fundamental_readiness"]["status"], "READY")
        self.assertEqual((first["external_sends"], again["external_sends"]), (1, 0))
        self.assertEqual(len(calls), 1)


class NotificationGateTransport(unittest.TestCase):
    def setUp(self):
        from tests.test_new_a_connection import BatchedDiscord
        self.fixture = BatchedDiscord(methodName="runTest")
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.events(1)
        self.waiting = {"schema": gate.SCHEMA, "date": self.fixture.day, "ready": False, "status": gate.WAITING,
                        "required": 1, "verified": 0, "publication_verified": 0}

    def rows(self):
        with sqlite3.connect(self.fixture.root / "notification-outbox.sqlite") as db:
            return {table: db.execute(f"SELECT * FROM {table} ORDER BY 1").fetchall()
                    for table in ("new_a_delivery", "new_a_discord_batch")}

    def test_existing_sent_rows_are_preserved_when_new_gate_holds(self):
        self.assertEqual(self.fixture.call()["external_sends"], 1)
        before = self.rows()
        with patch.object(notifications, "notification_readiness", return_value=self.waiting):
            self.assertEqual(self.fixture.call()["external_sends"], 0)
            self.assertEqual(self.fixture.call(dry_run=True)["status"], gate.WAITING)
        self.assertEqual(self.rows(), before)
        self.assertEqual(len(self.fixture.posts), 1)

    def test_new_gate_failure_just_before_claim_does_not_post_or_mark_attempted(self):
        with patch.object(notifications, "notification_readiness", side_effect=[{"ready": True}, self.waiting]):
            result = self.fixture.call()
        self.assertEqual(result["status"], gate.WAITING)
        self.assertTrue(result["notification_staged"])
        self.assertTrue(result["existing_outbox_checked"])
        self.assertEqual(result["pending_discord_messages"], 1)
        self.assertEqual(len(self.fixture.posts), 0)
        self.assertTrue(all(row[2] == "PENDING" for row in self.rows()["new_a_delivery"]))
        self.assertEqual(self.rows()["new_a_discord_batch"], [])

    def test_existing_unknown_delivery_can_reconcile_with_get_while_research_holds(self):
        from weak_early_beta.new_a.outbox import ATTEMPTED
        from weak_early_beta.new_a.files import digest
        self.fixture.call(dry_run=True)
        # Retain an actual-shaped attempted batch produced by the normal outbox.
        def lose_receipt(batch):
            raise RuntimeError("synthetic uncertain outcome")
        with self.assertRaises(RuntimeError):
            self.fixture.call(transport=lose_receipt)
        before = self.rows()
        self.assertTrue(any(row[2] == ATTEMPTED for row in before["new_a_delivery"]))
        with patch.object(notifications, "notification_readiness", side_effect=AssertionError("reconcile does not stage/send")), \
             patch.object(notifications, "_lookup_discord", return_value="987654321") as get:
            result = self.fixture.call(reconcile_only=True)
        self.assertTrue(result["reconciled_batch"])
        self.assertEqual(result["external_sends"], 0)
        self.assertEqual(len(self.fixture.posts), 0)
        get.assert_called_once()
        self.assertEqual(len(self.rows()["new_a_delivery"]), len(before["new_a_delivery"]))


if __name__ == "__main__":
    unittest.main()
