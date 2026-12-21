"""Use the real notification/outbox entry point with synthetic Discord responses."""
import csv
from datetime import date
import io
import unittest
from unittest.mock import patch

from weak_early_beta.new_a import notifications as notices


class NextSessionExitNotices(unittest.TestCase):
    def setup_day(self, watches=0, entries=()):
        from tests.test_new_a_connection import BatchedDiscord

        f = BatchedDiscord(methodName="runTest")
        f.setUp()
        self.addCleanup(f.doCleanups)
        f.events(watches)
        calendar = f.prepare_next_session(symbols=entries)
        f.update_receipt("latest-run.json", bundle_directory="synthetic")
        self.enterContext(patch.object(notices, "_company_names", return_value={"123A": "試験会社"}))
        self.f = f
        self.calendar = calendar
        self.next_day = "2026-06-03"

    def plan(self, symbols=("123A",), **kwargs):
        return {"available": True, "rows": [], "as_of": self.f.day, "next_session": self.next_day,
                "next_session_exits": {"symbols": list(symbols), "session": self.next_day,
                                       "snapshot_sha256": self.f.snapshot["payload_sha256"]}, **kwargs}

    def test_exit_only_uses_next_verified_session_and_no_extra_signal_or_second_send(self):
        self.setup_day()
        self.next_day = "2026-06-08"
        self.calendar.return_value = [date.fromisoformat(self.f.day), date.fromisoformat(self.next_day)]
        with patch.object(notices, "_verified_entry_plan", return_value=self.plan()) as build:
            preview = self.f.call(dry_run=True)
            self.assertEqual(preview["pending_discord_messages"], 1)
            self.assertEqual(preview["signal_notifications"], 0)
            self.assertEqual(preview["completion_notifications"], 1)
            self.f.post.assert_not_called()
            build.assert_called_once_with(self.f.root, self.f.snapshot, self.next_day)
        with patch.object(notices, "_verified_entry_plan", side_effect=AssertionError("immutable plan")):
            self.assertEqual(self.f.call()["external_sends"], 1)
            self.assertEqual(self.f.call(reconcile_only=True)["external_sends"], 0)
            self.assertEqual(self.f.call()["external_sends"], 0)
        self.assertEqual(len(self.f.posts), 1)
        message, files = self.f.posts[0]
        self.assertFalse(files)
        field, = message["embeds"][0]["fields"]
        self.assertEqual(field["name"], "🟧 仮想保有終了予定｜2026-06-08 始値")
        self.assertIn("[123A 試験会社](https://jp.tradingview.com/chart/", field["value"])
        self.assertNotIn("終了済", str(message))
        self.assertEqual(len(message["components"]), 1)

    def test_exits_join_same_batch_as_watches_entries_and_openings(self):
        self.setup_day(2, ("2345",))
        plan = self.plan(("123A", "9999"), rows=[{"symbol": "2345", "status": "CAPACITY"}])
        with patch.object(notices, "_verified_entry_plan", return_value=plan):
            details = notices._summary_details(self.f.root, self.f.snapshot)
            self.assertNotIn("next_session_exits", details["next_session_entries"]["entry_plan"])
            result = self.f.call()
        self.assertEqual((result["signal_notifications"], result["completion_notifications"],
                          result["external_sends"]), (2, 1, 1))
        message, _ = self.f.posts[0]
        embed, = message["embeds"]
        self.assertIn("監視開始", embed["description"])
        entries, exits, conditions = embed["fields"]
        self.assertIn("仮想保有開始候補", entries["name"])
        self.assertNotIn("123A", entries["value"])
        self.assertIn("仮想保有終了予定", exits["name"])
        self.assertNotIn("2345", exits["value"])
        self.assertIn("9999", exits["value"])
        self.assertEqual(conditions["name"], "開始条件")

    def test_no_events_still_confirms_update_without_claiming_unavailable_assets_or_exits(self):
        self.setup_day()
        for index, plan in enumerate(({"available": True, "rows": [], "portfolio_assets": {}},
                     {"available": False, "rows": [], "next_session_exits_status": "UNAVAILABLE"})):
            with patch.object(notices, "_verified_entry_plan", return_value=plan):
                self.assertEqual(self.f.call()["external_sends"], int(index == 0))
        self.assertEqual(self.f.post.call_count, 1)
        embed = self.f.posts[0][0]["embeds"][0]
        self.assertIn("新規検出：0件", embed["description"])
        self.assertNotIn("円", embed["description"])
        self.assertEqual(embed["fields"], [])

    def test_unavailable_portfolio_never_claims_zero_or_hides_real_watch(self):
        self.setup_day(1)
        with patch.object(notices, "_verified_entry_plan", return_value={
                "available": False, "rows": [], "next_session_exits_status": "UNAVAILABLE"}):
            self.assertEqual(self.f.call()["external_sends"], 1)
        self.assertNotIn("終了予定", str(self.f.posts))

    def test_bad_dates_snapshot_symbols_or_ambiguous_schedule_never_stage(self):
        self.setup_day(1)
        for update in ({"session": self.f.day}, {"session": "2026-06-04"}, {"session": "2026-02-31"},
                       {"snapshot_sha256": "b" * 64}, {"symbols": ["123A", "123A"]}, {"symbols": []},
                       {"symbols": ["9999", "123A"]}, {"symbols": ["@everyone"]}, {"symbols": [1234]},
                       {"exit_price": 100}):
            plan = self.plan()
            plan["next_session_exits"].update(update)
            with self.subTest(update=update), patch.object(notices, "_verified_entry_plan", return_value=plan):
                with self.assertRaises(ValueError):
                    self.f.call(dry_run=True)
        for update in ({"available": False}, {"next_session": "2026-06-04"},
                       {"next_session_exits_status": "UNAVAILABLE"}, {"as_of": "2025-06-01"}):
            with self.subTest(update=update), patch.object(notices, "_verified_entry_plan",
                                                          return_value=self.plan(**update)):
                with self.assertRaises(ValueError):
                    self.f.call()
        self.assertFalse(self.f.receipts())
        self.f.post.assert_not_called()

    def test_long_list_uses_existing_csv_and_preserves_openings(self):
        self.setup_day()
        symbols = [str(i) for i in range(1000, 1040)]
        snapshot = self.f.snapshot
        openings = {"snapshot_sha256": snapshot["payload_sha256"], "rows": [["7777", 320.0]]}
        summary = {"kind": notices.SUMMARY, "next_session_exits": self.plan(symbols)["next_session_exits"],
                   "closing_openings": openings}
        rows = [("summary", summary, "PENDING")]
        batch = notices._batch(snapshot, rows, self.f.report)
        self.assertTrue(all(len(field["value"]) <= 1024 for field in batch["payload"]["embeds"][0]["fields"]))
        csv_rows = list(csv.reader(io.StringIO(batch["attachment"]["text"].lstrip("\ufeff"))))
        self.assertEqual([row[2] for row in csv_rows[1:-1]], symbols)
        self.assertTrue(all(row[:2] == ["仮想保有終了予定（始値）", self.next_day]
                            and len(row) == 5 and row[-1] == "" for row in csv_rows[1:-1]))
        self.assertEqual(csv_rows[-1][2], "7777")
        self.assertEqual(batch["batch_id"], notices._delivery_sha(batch))
        with self.assertRaises(ValueError):
            notices._batch({**snapshot, "observation_kind": notices.DELAYED}, rows, self.f.report)
        with self.assertRaises(ValueError):
            notices._batch({**snapshot, "payload_sha256": "b" * 64}, rows, self.f.report)
