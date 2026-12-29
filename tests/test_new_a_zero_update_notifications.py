"""Completed zero-result days use one immutable batch; failures never become zero."""
import json
import unittest
from unittest.mock import patch

from tests import test_new_a_connection as connection_fixture
from weak_early_beta.new_a import notifications


class ZeroUpdateNotifications(unittest.TestCase):
    def setUp(self):
        self.f = connection_fixture.BatchedDiscord(methodName="runTest")
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.f.events(0)
        self.f.prepare_next_session(symbols=())

    def test_zero_day_creates_one_summary_post_with_dashboard_link_and_never_repeats(self):
        preview = self.f.call(dry_run=True)
        self.assertEqual((preview["signal_notifications"], preview["completion_notifications"],
                          preview["pending_discord_messages"]), (0, 1, 1))
        self.f.post.assert_not_called()
        before = self.f.receipts()
        with patch.object(notifications, "_summary_details", side_effect=AssertionError("keep staged bytes")):
            sent = self.f.call()
            self.assertEqual(sent["external_sends"], 1)
            self.assertEqual(self.f.call()["external_sends"], 0)
        self.assertEqual(self.f.post.call_count, 1)
        embed = self.f.posts[0][0]["embeds"][0]
        self.assertEqual(embed["description"],
                         "**利益優先モード（決算跨ぎ・権利落ち日を含む）**\n\n"
                         f"ダッシュボードを更新しました\n新規検出：0件\n{self.f.day}分の更新が完了しました")
        self.assertEqual(self.f.posts[0][0]["components"][0]["components"][0]["url"], embed["url"])
        self.assertEqual([r[0] for r in before], [r[0] for r in self.f.receipts()])
        self.assertEqual({r[1] for r in self.f.receipts()}, {"SENT"})

    def test_incomplete_or_missing_detection_count_does_not_stage_zero(self):
        for changes in ({"data_status": "INCOMPLETE"}, {"new_live_signals": None}):
            with self.subTest(changes=changes):
                original = dict(self.f.snapshot)
                self.f.snapshot.update(changes)
                self.f.fixture.save()
                with self.assertRaisesRegex(ValueError, "completed"):
                    self.f.call(dry_run=True)
                self.f.snapshot.clear()
                self.f.snapshot.update(original)
        self.f.post.assert_not_called()

    def test_waiting_research_or_publication_never_stages_zero_completion(self):
        for status in ("RESEARCH_HELD", "VERIFIED_NOT_PUBLISHED", "UNKNOWN"):
            with self.subTest(status=status), patch.object(notifications, "notification_readiness",
                    return_value={"ready": False, "status": status}):
                result = self.f.call()
                self.assertEqual(result["external_sends"], 0)
                self.assertFalse((self.f.root / "notification-outbox.sqlite").exists())
        self.f.post.assert_not_called()

    def test_unpublished_zero_is_rejected_before_outbox(self):
        self.f.update_receipt("latest-publication.json", published=False)
        with self.assertRaisesRegex(ValueError, "verified private publication"):
            self.f.call()
        self.assertFalse((self.f.root / "notification-outbox.sqlite").exists())
        self.f.post.assert_not_called()

    def test_same_day_replay_does_not_create_a_new_update_notice(self):
        self.f.update_receipt("latest-run.json", same_run_replay=True)
        result = self.f.call()
        self.assertEqual((result["completion_notifications"], result["external_sends"]), (0, 0))
        self.f.post.assert_not_called()

    def test_update_marker_cannot_promote_replay_or_unknown_detection_in_outbox(self):
        from weak_early_beta.new_a.files import read
        from weak_early_beta.new_a.outbox import Outbox
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from copy import deepcopy
        from contextlib import closing
        publication = read(self.f.root / "latest-publication.json")
        marker = {"dashboard_updated": True, "count": 0, "signal_date": self.f.day}
        for change in ("replay", "unknown", "positive"):
            with self.subTest(change=change), TemporaryDirectory() as temp:
                # The outbox must validate a proposed marker against the original run.
                from weak_early_beta.new_a.files import atomic_write
                snapshot = deepcopy(self.f.snapshot)
                run = read(self.f.root / "latest-run.json")
                if change == "replay":
                    run["same_run_replay"] = True
                elif change == "unknown":
                    snapshot["data_status"] = "UNKNOWN"
                else:
                    snapshot["new_live_signals"] = 1
                atomic_write(Path(temp) / "latest-run.json", run)
                with closing(Outbox(Path(temp) / "notification-outbox.sqlite")) as box:
                    with self.assertRaisesRegex(ValueError, "fresh completed zero-result"):
                        box.stage(snapshot, publication, existing_notifications_enabled=True,
                                  summary=marker, build_summary_details=lambda: {})
                    self.assertEqual(box.day_rows(self.f.day), [])

    def test_existing_legacy_summary_keeps_its_frozen_payload(self):
        # Create an older zero-watch notice that has entry details but no update marker.
        self.f.update_receipt("latest-run.json", same_run_replay=True)
        self.f.events(1)
        self.f.call(dry_run=True)
        import sqlite3
        from contextlib import closing
        with closing(sqlite3.connect(self.f.root / "notification-outbox.sqlite")) as db:
            saved = db.execute("SELECT event_id,payload_json FROM new_a_delivery ORDER BY event_id").fetchall()
        self.f.update_receipt("latest-run.json", same_run_replay=False)
        self.f.call()
        with closing(sqlite3.connect(self.f.root / "notification-outbox.sqlite")) as db:
            actual = db.execute("SELECT event_id,payload_json FROM new_a_delivery ORDER BY event_id").fetchall()
        self.assertEqual(actual, saved)
        self.assertTrue(all("dashboard_updated" not in json.loads(raw) for _, raw in actual))


if __name__ == "__main__":
    unittest.main()
