"""Notification assets use one selected portfolio and immutable staged details."""
from contextlib import closing
import json
from pathlib import Path
import subprocess
import sqlite3
import unittest
from unittest.mock import patch

from weak_early_beta.new_a import notifications

DAY = "2026-06-01"
SNAPSHOT = {"as_of": DAY, "payload_sha256": "a" * 64, "observation_kind": "LIVE_OBSERVATION"}


def assets(**changes):
    return {"schema": "NEW_A_PORTFOLIO_ASSETS_V1", "as_of": DAY, "snapshot_sha256": "a" * 64,
            "period": ["2026-01-05", DAY], "initial_cash_yen": 2_000_000,
            "resolved": True, "cash_yen": 1_250_000, "holdings_value_yen": 800_000,
            "total_assets_yen": 2_050_000, **changes}


class NotificationAssets(unittest.TestCase):
    def test_whole_yen_rounding_matches_dashboard_half_up_without_changing_money(self):
        for fraction in (.49, .5, .51, .9489135742):
            value = assets(cash_yen=1_250_000 + fraction, total_assets_yen=2_050_000 + fraction)
            field = notifications._asset_field(notifications._verified_assets(value, SNAPSHOT))
            increment = 1 if fraction >= .5 else 0
            self.assertIn(f"**{2_050_000 + increment:,}円**", field["value"])
            self.assertIn(f"現金資産 {1_250_000 + increment:,}円", field["value"])
            self.assertEqual(value["cash_yen"], 1_250_000 + fraction)

    def test_asset_field_is_aggregate_only_and_total_is_prominent(self):
        value = notifications._verified_assets(assets(), SNAPSHOT)
        field = notifications._asset_field(value)
        self.assertEqual(field["name"], "合計資産")
        self.assertEqual(field["value"], "**2,050,000円**\n株式資産（時価）800,000円 · 現金資産 1,250,000円")
        self.assertNotIn("1,000,000", field["value"])
        self.assertNotIn("symbol", json.dumps(field))

    def test_mismatched_or_unresolved_amounts_never_look_confirmed(self):
        for changes in ({"total_assets_yen": 2_050_001}, {"cash_yen": True},
                        {"cash_yen": float("nan")}, {"as_of": "2026-05-29"},
                        {"snapshot_sha256": "b" * 64}, {"initial_cash_yen": None},
                        {"period": ["2026-06-02", DAY]}, {"period": ["2026-01-05", "2026-05-29"]},
                        {"resolved": False}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                notifications._verified_assets(assets(**changes), SNAPSHOT)
        unknown = assets(resolved=False, cash_yen=None, holdings_value_yen=None, total_assets_yen=None)
        field = notifications._asset_field(notifications._verified_assets(unknown, SNAPSHOT))
        self.assertIn("未確定", field["value"])
        self.assertNotIn("円", field["value"])

    def test_staged_asset_snapshot_is_used_without_recalculation(self):
        summary = {"kind": notifications.SUMMARY, "event_id": "s" * 64, "signal_date": DAY,
                   "portfolio_assets": assets()}
        snapshot = {**SNAPSHOT, "source_sha256": "c" * 64, "observation_kind": "LIVE_OBSERVATION"}
        with patch.object(notifications, "_verified_entry_plan", side_effect=AssertionError("no replay on batch retry")):
            first = notifications._batch(snapshot, [("s" * 64, summary, "PENDING")], "https://example.invalid/")
            second = notifications._batch(snapshot, [("s" * 64, summary, "PENDING")], "https://example.invalid/")
        self.assertEqual(first, second)
        embed = first["payload"]["embeds"][0]
        self.assertEqual(embed["description"], "**合計資産**\n" + notifications._asset_field(assets())["value"])
        self.assertNotIn("合計資産", [field["name"] for field in embed["fields"]])

    def test_discord_render_order_is_assets_stocks_then_one_final_conditions_block(self):
        snapshot = {**SNAPSHOT, "source_sha256": "c" * 64}
        symbols = ["1873", "2121", "4828", "5031", "7520", "7613"]
        names = {symbol: "確認済み" + symbol for symbol in symbols}
        rows = [(symbol, {"symbol": symbol, "signal_date": DAY}, "PENDING") for symbol in symbols]
        entries = {"session": "2026-06-02", "symbols": ["2345"], "snapshot_sha256": SNAPSHOT["payload_sha256"],
                   "fixed_zero_cost": True,
                   "shared_order": {"base_shares": 100, "per_order_cap_yen": 500000,
                                    "max_positions": 10, "profit_daily_fill_cap": 3},
                   "entry_plan": {"rows": [{"symbol": "2345", "status": "PLANNED_CONDITIONAL", "max_opening_yen": 4542.99}]}}
        openings = {"rows": [["9876", 1250]], "snapshot_sha256": SNAPSHOT["payload_sha256"]}
        summary = {"kind": notifications.SUMMARY, "event_id": "s" * 64, "signal_date": DAY,
                   "portfolio_assets": assets(), "next_session_entries": entries, "closing_openings": openings}
        rows.append(("s" * 64, summary, "PENDING"))
        batch = notifications._batch(snapshot, rows, "https://example.invalid/", names)
        payload = batch["payload"]
        embed = payload["embeds"][0]
        self.assertTrue(embed["description"].startswith("**合計資産**\n**2,050,000円**"))
        self.assertIn("\n\n🔎 **監視開始**\n", embed["description"])
        self.assertNotIn("監視開始（", embed["description"])
        for symbol in symbols:
            self.assertIn("[" + symbol + " " + names[symbol] + "](https://jp.tradingview.com/chart/", embed["description"])
        fields = embed["fields"]
        self.assertEqual([field["name"] for field in fields],
                         ["🟦 仮想保有開始候補｜2026-06-02", "本日の始値（取引終了後に確認）", "開始条件"])
        self.assertIn("始値4,542.99円以下", fields[0]["value"])
        self.assertNotIn("開始条件", fields[0]["value"])
        self.assertIn("100株・1注文50万円まで", fields[-1]["value"])
        self.assertIn("利益優先：優先順で1日最大3件", fields[-1]["value"])
        self.assertEqual(payload["allowed_mentions"], {"parse": []})
        self.assertEqual(payload["content"], "")
        self.assertEqual(batch["signal_notifications"], 6)
        self.assertEqual(batch["completion_notifications"], 1)
        self.assertTrue(all(len(field["value"]) <= 1024 for field in fields))

    def test_zero_result_does_not_compute_assets_or_create_a_notice(self):
        with patch.object(notifications, "_verified_entry_plan", side_effect=AssertionError("zero stays silent")):
            self.assertEqual(notifications._summary_details(Path("isolated/.cache/weak_early_beta/new-a-private"),
                {**SNAPSHOT, "events": []}), {})

    def test_assets_only_plan_is_fixed_for_signal_notice_without_entry_candidates(self):
        from datetime import date
        from weak_early_beta.new_a import owner_notice_producer
        snapshot = {**SNAPSHOT, "observed_at": DAY + "T18:00:00+09:00", "events": [{
            "event_id": "d" * 64, "kind": "WATCH_STARTED", "symbol": "1234", "session": DAY,
            "is_new_live_signal": True}]}
        with patch.object(owner_notice_producer, "_verified_calendar", return_value=[date(2026, 6, 1)]), \
             patch.object(notifications, "_verified_entry_plan", return_value={"available": False, "rows": [],
                "portfolio_assets": assets()}) as producer:
            details = notifications._summary_details(Path("isolated/.cache/weak_early_beta/new-a-private"), snapshot)
        self.assertEqual(details, {"portfolio_assets": assets()})
        producer.assert_called_once_with(Path("isolated/.cache/weak_early_beta/new-a-private"), snapshot, "")

    def test_node_producer_uses_actual_initial_cash_and_rejects_stale_or_unbalanced_rows(self):
        repo = Path(__file__).resolve().parents[1]
        script = r"""
const {portfolioAssets}=require('./weak-early-beta-gate/scripts/prepare-new-a-entry-plan.cjs');
const base={resolved:true,period:['2026-01-05','2026-06-01'],metrics:{initialCash:2000000},
 open_positions:{'1234':{last_mark:300000},'5678':{last_mark:500000}},
 daily:[{date:'2026-06-01',cash:1250000,holdings_value:800000,equity_diagnostic:2050000,unresolved:false,stale_marks:0,positions:2}]};
const variants=[base,...['stale','date','unresolved','total','initial','position_count','mark_total','missing_positions'].map(kind=>{
 const v=structuredClone(base);if(kind==='stale')v.daily[0].stale_marks=1;
 if(kind==='date')v.period[1]='2026-05-29';if(kind==='unresolved')v.resolved=false;
 if(kind==='total')v.daily[0].equity_diagnostic++;if(kind==='initial')delete v.metrics.initialCash;
 if(kind==='position_count')v.daily[0].positions++;if(kind==='mark_total')v.open_positions['1234'].last_mark+=0.01;
 if(kind==='missing_positions')delete v.open_positions;return v;})];
console.log(JSON.stringify(variants.map(v=>portfolioAssets(v,'2026-06-01','a'.repeat(64)))));
"""
        response = subprocess.run(["node", "-e", script], cwd=repo, capture_output=True, text=True,
                                  encoding="utf-8", timeout=30, check=True)
        rows = json.loads(response.stdout)
        self.assertEqual(rows[0], assets())
        for row in rows[1:]:
            self.assertFalse(row["resolved"])
            self.assertIsNone(row["total_assets_yen"])
            self.assertIsNone(row["cash_yen"])
            self.assertIsNone(row["holdings_value_yen"])

    def test_empty_next_session_keeps_assets_only_plan_and_uses_selected_portfolio_once(self):
        repo = Path(__file__).resolve().parents[1]
        script = r"""
const assert=require('node:assert/strict');
const fs=require('node:fs/promises');
const model={resolved:true,period:['2026-01-05','2026-06-01'],metrics:{initialCash:2000000},
 open_positions:{},daily:[{date:'2026-06-01',cash:2000000,holdings_value:0,
 equity_diagnostic:2000000,unresolved:false,stale_marks:0,positions:0}]};
let simulations=0,portfolios=0;
const full={resolved:false};
const manifest={as_of:'2026-06-01',daily_snapshot_sha256:'a'.repeat(64),source_version:'verified-source'};
const bundleModule=require.resolve('./weak-early-beta-gate/scripts/prepare-new-a-member-projection.cjs');
require.cache[bundleModule]={exports:{openVerifiedBundle:async()=>({
 current:{as_of:manifest.as_of,source_snapshot_sha256:manifest.daily_snapshot_sha256},
 runtime:{input:{calendar:model.period},
 simulate(_trial,options){assert.equal(options.monthlySizing,true);simulations++;return full;},
 currentPortfolio(_trial,_asof,options){
 assert.equal(options.monthlySizing,true);assert.equal(options.fullResult,full);portfolios++;return {result:model};}}
})}};
const privateModule=require.resolve('./weak-early-beta-gate/src/new-a-private.ts');
require.cache[privateModule]={exports:{validateManifest:value=>value}};
const {prepareEntryPlan}=require('./weak-early-beta-gate/scripts/prepare-new-a-entry-plan.cjs');
fs.readFile=async()=>JSON.stringify(manifest);
prepareEntryPlan('/isolated-synthetic-bundle',manifest.as_of,'',manifest.daily_snapshot_sha256)
 .then(plan=>console.log(JSON.stringify({plan,simulations,portfolios})));
"""
        response = subprocess.run(["node", "-e", script], cwd=repo, capture_output=True, text=True,
                                  encoding="utf-8", timeout=30, check=True)
        result = json.loads(response.stdout)
        self.assertEqual((result["simulations"], result["portfolios"]), (1, 1))
        plan = result["plan"]
        self.assertFalse(plan["available"])
        self.assertEqual(plan["rows"], [])
        self.assertEqual(plan["portfolio_assets"], assets(cash_yen=2_000_000, holdings_value_yen=0,
                                                        total_assets_yen=2_000_000))
        with patch.object(notifications, "read", return_value={
                "bundle_directory": "/isolated-synthetic-bundle", "source_version": "verified-source"}), \
             patch("weak_early_beta.new_a.dividend_ledger.prepare_payments") as prepare, \
             patch.object(notifications.subprocess, "run", return_value=subprocess.CompletedProcess(
                 args=[], returncode=0, stdout=json.dumps(plan))):
            self.assertEqual(notifications._verified_entry_plan(Path("isolated/root"), SNAPSHOT, ""), plan)
        prepare.assert_called_once_with(repo, Path("/isolated-synthetic-bundle"))

    def fixture(self):
        from tests.test_new_a_connection import BatchedDiscord
        fixture = BatchedDiscord(methodName="runTest")
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        fixture.events(1)
        fixture.prepare_next_session(symbols=("2345",))
        return fixture

    def saved_rows(self, root):
        with closing(sqlite3.connect(root / "notification-outbox.sqlite")) as db:
            return {table: db.execute(f"SELECT * FROM {table} ORDER BY 1").fetchall()
                    for table in ("new_a_delivery", "new_a_discord_batch")}

    def test_monthly_order_is_frozen_even_if_no_cash_remains(self):
        fixture = self.fixture()
        plan = {"available": True, "monthly_sizing": True, "as_of": fixture.day, "next_session": "2026-06-03",
                "base_shares": 200, "per_order_cap_yen": 680_000, "cash_yen": 0,
                "rows": [{"symbol": "2345", "status": "CASH_INSUFFICIENT", "max_opening_yen": None}]}
        with patch.object(notifications, "_verified_entry_plan", return_value=plan):
            details = notifications._summary_details(fixture.root, fixture.snapshot)
        entries = details["next_session_entries"]
        self.assertEqual(entries["shared_order"], {"base_shares": 200, "per_order_cap_yen": 680_000,
                                                  "max_positions": 10, "profit_daily_fill_cap": 3})
        summary = {"kind": notifications.SUMMARY, "signal_date": fixture.day, **details}
        staged = [("s" * 64, summary, "PENDING")]
        with patch.object(notifications, "_verified_entry_plan", side_effect=AssertionError("no recalculation")), \
             patch.object(notifications, "_shared_trial_order_rule", side_effect=AssertionError("frozen order")):
            batch = notifications._batch(fixture.snapshot, staged, "https://example.invalid/")
            self.assertEqual(batch, notifications._batch(fixture.snapshot, staged, "https://example.invalid/"))
        fields = batch["payload"]["embeds"][0]["fields"]
        self.assertIn("見送り予定", fields[0]["value"])
        self.assertIn("200株・1注文68万円まで（始値3,400円以下）", fields[-1]["value"])
        self.assertIn("月末の総資産100万円ごとに", fields[-1]["value"])
        self.assertNotIn("手数料込み", fields[-1]["value"])
        fixture.post.assert_not_called()

    def test_cash_limited_monthly_order_shows_the_lower_opening_price_only(self):
        fixture = self.fixture()
        plan = {"available": True, "monthly_sizing": True, "as_of": fixture.day, "next_session": "2026-06-03",
                "base_shares": 200, "per_order_cap_yen": 680_000, "cash_yen": 220_000,
                "rows": [{"symbol": "2345", "status": "PLANNED_CONDITIONAL", "max_opening_yen": 1100}]}
        with patch.object(notifications, "_verified_entry_plan", return_value=plan):
            entries = notifications._summary_details(fixture.root, fixture.snapshot)["next_session_entries"]
        self.assertIn("始値1,100円以下", notifications._entry_field(entries, False)["value"])
        conditions = notifications._entry_conditions_field(entries)["value"]
        self.assertIn("200株・1注文68万円まで", conditions)
        self.assertNotIn("始値3,400円以下", conditions)
        fixture.post.assert_not_called()

    def test_monthly_order_never_substitutes_a_single_lot_for_missing_or_invalid_terms(self):
        fixture = self.fixture()
        unavailable = {"available": False, "rows": []}
        with patch.object(notifications, "_verified_entry_plan", return_value=unavailable):
            entries = notifications._summary_details(fixture.root, fixture.snapshot)["next_session_entries"]
        conditions = notifications._entry_conditions_field(entries)["value"]
        self.assertIn("株数・注文上限は未確定", conditions)
        self.assertNotIn("100株・1注文34万円", conditions)
        for shares, cap in ((0, 0), (150, 510_000), (200, 340_000), (None, 680_000), (200, 680_000.0)):
            plan = {"available": True, "monthly_sizing": True, "base_shares": shares,
                    "per_order_cap_yen": cap, "rows": [{"symbol": "2345"}]}
            with self.subTest(shares=shares, cap=cap), \
                 patch.object(notifications, "_verified_entry_plan", return_value=plan), \
                 self.assertRaisesRegex(ValueError, "shared unit rule"):
                notifications._summary_details(fixture.root, fixture.snapshot)
        fixture.post.assert_not_called()

    def test_fresh_order_must_use_monthly_sizing_and_the_verified_next_session(self):
        plan = {"available": True, "as_of": DAY, "next_session": "2026-06-02", "monthly_sizing": True,
                "snapshot_sha256": SNAPSHOT["payload_sha256"], "source_version": "verified-source", "rows": []}
        for change in ({"monthly_sizing": False}, {"as_of": "2026-05-29"}, {"next_session": "2026-06-03"}):
            with self.subTest(change=change), patch.object(notifications, "read", return_value={
                    "bundle_directory": "/isolated-synthetic-bundle", "source_version": "verified-source"}), \
                 patch("weak_early_beta.new_a.dividend_ledger.prepare_payments"), \
                 patch.object(notifications.subprocess, "run", return_value=subprocess.CompletedProcess(
                     args=[], returncode=0, stdout=json.dumps({**plan, **change}))), \
                 self.assertRaisesRegex(ValueError, "monthly entry plan"):
                notifications._verified_entry_plan(Path("isolated/root"), SNAPSHOT, "2026-06-02")

    def test_existing_sent_payload_does_not_gain_assets_or_become_resend_candidate(self):
        fixture = self.fixture()
        with patch.object(notifications, "_summary_details", return_value={}):
            self.assertEqual(fixture.call()["external_sends"], 1)
        saved = self.saved_rows(fixture.root)
        with patch.object(notifications, "_summary_details", side_effect=AssertionError("existing payload wins")):
            self.assertEqual(fixture.call(dry_run=True)["pending_discord_messages"], 0)
            self.assertEqual(fixture.call(reconcile_only=True)["external_sends"], 0)
            self.assertEqual(fixture.call()["external_sends"], 0)
        self.assertEqual(self.saved_rows(fixture.root), saved)
        self.assertEqual(len(fixture.posts), 1)

    def test_legacy_pending_summary_keeps_its_body_and_batch_identity(self):
        from weak_early_beta.new_a.files import digest, read
        from weak_early_beta.new_a.outbox import Outbox

        fixture = self.fixture()
        legacy = {"kind": notifications.SUMMARY, "signal_date": fixture.day, "count": 1,
                  "event_id": digest(["A_BASE", fixture.day, notifications.SUMMARY]),
                  "portfolio_assets": assets(snapshot_sha256=fixture.snapshot["payload_sha256"])}
        with closing(Outbox(fixture.root / "notification-outbox.sqlite")) as box:
            box.stage(fixture.snapshot, read(fixture.root / "latest-publication.json"),
                      existing_notifications_enabled=True, summary=legacy)
            rows = box.day_rows(fixture.day)
        expected = notifications._batch(fixture.snapshot, rows, fixture.report)
        self.assertNotIn("利益優先モード", expected["payload"]["embeds"][0]["description"])
        with patch.object(notifications, "_summary_details", side_effect=AssertionError("no re-staging")):
            self.assertEqual(fixture.call(dry_run=True)["pending_discord_messages"], 1)
            self.assertEqual(fixture.call()["external_sends"], 1)
            self.assertEqual(fixture.call()["external_sends"], 0)
        saved = self.saved_rows(fixture.root)
        self.assertEqual(json.loads(saved["new_a_discord_batch"][0][2]), expected)
        self.assertEqual([(row[0], json.loads(row[1])) for row in saved["new_a_delivery"]],
                         [(event, payload) for event, payload, _ in rows])
        self.assertEqual(len(fixture.posts), 1)

    def entry_day_fixture(self):
        from datetime import date
        from weak_early_beta.new_a import event_calendar
        from weak_early_beta.new_a.files import atomic_write, digest

        f = self.fixture()
        day, entry = "2026-12-29", "2026-12-30"
        f.day = f.fixture.day = f.snapshot["as_of"] = day
        f.events(0)
        f.prepare_next_session(symbols=("7128", "2222", "3333"), entry_date=entry).return_value = [
            date.fromisoformat(day), date.fromisoformat(entry)]
        f.update_receipt("latest-publication.json", dataset_id="synthetic", revision=9)
        source = {"status": "READY", "dataset_id": "synthetic", "revision": 9, "as_of": day,
                  "source_version": "c"*64}
        receipt = {"schema": "NEW_A_MEMBER_PUBLICATION_V1", "source": source,
                   "published": True, "active_readback_verified": True, "projection_sha256": "f"*64}
        atomic_write(f.root / "latest-member-publication.json", receipt)
        def issuer(symbol, record):
            incoming = {"coverage": ["rights"], "sources": ["https://issuer.example/ir/"],
                        "events": [{"kind": "rights", "record": record, "benefit": "dividend"}]}
            return event_calendar._snapshot(symbol, day, incoming, {})
        rows = [issuer("7128", "2027-01-04"), issuer("2222", "2027-01-05"),
                issuer("9999", "2027-01-04"),
                {**issuer("3333", "2027-01-04"), "observed": "2026-12-28"},
                {"symbol": "3333", "observed": day, "coverage": ["earnings"],
                 "events": [{"kind": "earnings", "date": entry}]}]
        generation = {"schema": event_calendar.GENERATION_SCHEMA, "source": source,
                      "historyThrough": event_calendar.HISTORY_THROUGH,
                      "historical": [dict(rows[0]["events"][0], symbol="3333")], "observations": rows}
        path = f.root / "member-events" / "generations" / (source["source_version"] + ".json")
        atomic_write(path, {**generation, "sha256": digest(generation)})
        return f, receipt, path

    def test_entry_day_rights_uses_only_todays_matching_member_calendar_and_freezes_the_notice(self):
        from weak_early_beta.new_a.files import atomic_write

        f, _, path = self.entry_day_fixture()
        plan = {"available": True, "rows": [{"symbol": symbol, "status": "PLANNED_CONDITIONAL",
                                             "max_opening_yen": 3400} for symbol in ("7128", "2222", "3333")]}
        with patch.object(notifications, "_verified_entry_plan", return_value=plan):
            self.assertEqual(f.call(dry_run=True)["pending_discord_messages"], 1)
        f.post.assert_not_called()
        atomic_write(path, {"no": "new observation on retry"})
        with patch.object(notifications, "_entry_day_rights", side_effect=AssertionError("frozen summary")):
            self.assertEqual(f.call()["external_sends"], 1)
            self.assertEqual(f.call()["external_sends"], 0)
        embed = f.posts[0][0]["embeds"][0]
        self.assertIn("利益優先モード（決算跨ぎ・権利落ち日を含む）", embed["description"])
        field = embed["fields"][0]
        self.assertIn("仮想保有開始候補", field["name"])
        lines = field["value"].split("\n\n")
        self.assertIn("[7128]", lines[0])
        self.assertIn("開始日は権利落ち日", lines[0])
        self.assertIn("始値3,400円以下", lines[0])
        self.assertEqual(field["value"].count("開始日は権利落ち日"), 1)
        self.assertNotIn("9999", field["value"])

    def test_unverified_calendar_skips_only_the_entry_day_warning(self):
        from weak_early_beta.new_a.files import atomic_write, read

        f, receipt, path = self.entry_day_fixture()
        entries = {"symbols": ["7128"], "session": "2026-12-30"}
        marker = f.root / "latest-member-publication.json"
        self.assertEqual(notifications._entry_day_rights(f.root, f.snapshot, entries), ["7128"])
        for change in ({"published": False}, {"active_readback_verified": False},
                       {"source": {**receipt["source"], "revision": 8}},
                       {"source": {**receipt["source"], "as_of": "2026-12-28"}},
                       {"source": {**receipt["source"], "source_version": "d"*64}}):
            with self.subTest(change=change):
                atomic_write(marker, {**receipt, **change})
                self.assertEqual(notifications._entry_day_rights(f.root, f.snapshot, entries), [])
        atomic_write(marker, receipt)
        atomic_write(path, {**read(path), "sha256": "0"*64})
        self.assertEqual(f.call()["external_sends"], 1)
        field = f.posts[0][0]["embeds"][0]["fields"][0]
        self.assertIn("[7128]", field["value"])
        self.assertNotIn("開始日は権利落ち日", field["value"])

    def test_shared_mode_label_survives_late_delivery_and_csv_fallback_with_long_names(self):
        snapshot = {**SNAPSHOT, "source_sha256": "b" * 64}
        symbols = [f"{i:04}" for i in range(130)]
        names = {s: "𠮷" * 60 for s in symbols}
        meta = {"snapshot_sha256": snapshot["payload_sha256"], "session": "2026-06-02"}
        summary = {"kind": notifications.SUMMARY, "profit_including_events_v1": True,
                   "portfolio_assets": assets(), "signal_date": DAY,
                   "closing_openings": {**meta, "rows": [[s, 123456789.12] for s in symbols]},
                   "next_session_entries": {**meta, "symbols": symbols,
                       "entry_day_rights": [symbols[0], symbols[-1]],
                       "shared_order": {"base_shares": 100, "per_order_cap_yen": 340000,
                                        "max_positions": 10, "profit_daily_fill_cap": 3}},
                   "next_session_exits": {**meta, "symbols": symbols}}
        rows = [(s, {"symbol": s}, "PENDING") for s in symbols] + [("summary", summary, "PENDING")]
        late = {"target_date": DAY, "snapshot_sha256": snapshot["payload_sha256"],
                "delivery_started_at": "2026-06-02T08:00:00+09:00"}
        def units(text):
            return len(text.encode("utf-16-le")) // 2
        for delivery in (None, late):
            with self.subTest(late=delivery is not None):
                batch = notifications._batch(snapshot, rows, "https://example.invalid/", names,
                                              late_delivery=delivery)
                embed = batch["payload"]["embeds"][0]
                body = embed["description"]
                self.assertEqual(body.count("**利益優先モード（決算跨ぎ・権利落ち日を含む）**"), 1)
                self.assertIn("添付CSV", body)
                self.assertIn(symbols[-1], batch["attachment"]["text"])
                entries = next(f["value"] for f in embed["fields"] if "開始候補" in f["name"])
                self.assertIn("開始日は権利落ち日", entries)
                self.assertIn(symbols[-1], entries)
                self.assertEqual(batch["attachment"]["text"].count("開始日は権利落ち日"), 2)
                self.assertNotIn("profit_including_events_v1", json.dumps(batch["payload"]))
                self.assertEqual(batch["batch_id"], notifications._delivery_sha(batch))
                self.assertLessEqual(units(body), 4096)
                total = units(embed["title"]) + units(body) + units(notifications.FOOTER_PREFIX) + 64
                for field in embed["fields"]:
                    self.assertLessEqual(units(field["value"]), 1024)
                    total += units(field["name"]) + units(field["value"])
                self.assertLessEqual(total, 6000)

    def test_existing_pending_payload_keeps_original_bytes_on_future_send(self):
        fixture = self.fixture()
        with patch.object(notifications, "_summary_details", return_value={}):
            self.assertEqual(fixture.call(dry_run=True)["pending_discord_messages"], 1)
        pending = self.saved_rows(fixture.root)["new_a_delivery"]
        with patch.object(notifications, "_summary_details", side_effect=AssertionError("do not rebuild pending details")):
            self.assertEqual(fixture.call()["external_sends"], 1)
        after = self.saved_rows(fixture.root)["new_a_delivery"]
        self.assertEqual([(row[0], row[1]) for row in pending], [(row[0], row[1]) for row in after])
        self.assertNotIn("合計資産", str(fixture.posts[0][0]["embeds"]))
        self.assertTrue(fixture.posts[0][0]["embeds"][0]["description"].startswith(
            "**利益優先モード（決算跨ぎ・権利落ち日を含む）**\n\n🔎 **監視開始**"))

    def test_new_summary_fixes_one_assets_block_for_batch_and_retries(self):
        fixture = self.fixture()
        fixed = assets(snapshot_sha256=fixture.snapshot["payload_sha256"])
        with patch.object(notifications, "_verified_entry_plan", return_value={
                "available": False, "rows": [], "portfolio_assets": fixed}) as producer:
            self.assertEqual(fixture.call(dry_run=True)["pending_discord_messages"], 1)
        producer.assert_called_once()
        with patch.object(notifications, "_verified_entry_plan", side_effect=AssertionError("staged assets are immutable")):
            self.assertEqual(fixture.call()["external_sends"], 1)
            self.assertEqual(fixture.call(dry_run=True)["pending_discord_messages"], 0)
        embed = fixture.posts[0][0]["embeds"][0]
        self.assertEqual(embed["description"].count("**合計資産**"), 1)
        self.assertTrue(embed["description"].startswith("**合計資産**\n**2,050,000円**"))
        self.assertIn("\n\n**利益優先モード（決算跨ぎ・権利落ち日を含む）**\n\n🔎 **監視開始**", embed["description"])
        self.assertNotIn("合計資産", [field["name"] for field in embed["fields"]])

    def test_opening_only_summary_at_calendar_end_still_includes_assets(self):
        from datetime import date
        from weak_early_beta.new_a import owner_notice_producer
        fixture = self.fixture()
        fixture.events(0)
        fixture.add_closing_opening("5001", 1271.5)
        fixed = assets(snapshot_sha256=fixture.snapshot["payload_sha256"])
        with patch.object(owner_notice_producer, "_verified_calendar", return_value=[date(2026, 5, 29), date(2026, 6, 1)]), \
             patch.object(notifications, "_verified_entry_plan", return_value={
                 "available": False, "rows": [], "portfolio_assets": fixed}) as producer:
            self.assertEqual(fixture.call(dry_run=True)["pending_discord_messages"], 1)
        producer.assert_called_once_with(fixture.root, fixture.snapshot, "")
        with patch.object(notifications, "_verified_entry_plan", side_effect=AssertionError("staged opening stays fixed")):
            self.assertEqual(fixture.call()["external_sends"], 1)
        embed = fixture.posts[0][0]["embeds"][0]
        fields = embed["fields"]
        self.assertEqual(embed["description"].count("**合計資産**"), 1)
        self.assertIn("本日の始値（取引終了後に確認）", [field["name"] for field in fields])


class MonthlyChangeNotification(unittest.TestCase):
    def setUp(self):
        self.day = "2026-12-30"
        self.next_day = "2027-01-04"
        self.snapshot = {"as_of": self.day, "payload_sha256": "a" * 64, "source_sha256": "b" * 64,
                         "observed_at": self.day + "T18:00:00+09:00", "events": [],
                         "observation_kind": "LIVE_OBSERVATION"}
        self.assets = assets(as_of=self.day, period=["2026-01-05", self.day], cash_yen=1_223_280,
                             holdings_value_yen=780_000, total_assets_yen=2_003_280)
        self.change = {"schema": "NEW_A_MONTHLY_ORDER_CHANGE_V1", "as_of": self.day,
                       "next_session": self.next_day, "snapshot_sha256": "a" * 64,
                       "previous_base_shares": 100, "previous_per_order_cap_yen": 340_000,
                       "base_shares": 200, "per_order_cap_yen": 680_000}

    def test_summary_without_candidates_freezes_change_and_preserves_one_batch(self):
        import tempfile
        from datetime import date
        from weak_early_beta.new_a import owner_notice_producer
        from weak_early_beta.new_a.outbox import Outbox
        from weak_early_beta.new_a.files import digest

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "private"
            root.mkdir()
            (root / "latest-run.json").write_text('{"bundle_directory":"synthetic"}', encoding="utf-8")
            plan = {"available": True, "monthly_sizing": True, "as_of": self.day, "next_session": self.next_day,
                    "rows": [], "base_shares": 200, "per_order_cap_yen": 680_000,
                    "portfolio_assets": self.assets, "monthly_order_change": self.change}
            summary = {"kind": notifications.SUMMARY, "signal_date": self.day, "count": 0,
                       "event_id": digest(["A_BASE", self.day, notifications.SUMMARY])}
            publication = {"published": True, "snapshot_sha256": "a" * 64}
            with patch.object(owner_notice_producer, "_verified_calendar", return_value=[
                    date(2026, 12, 30), date(2027, 1, 4)]), \
                 patch.object(notifications, "_verified_entry_plan", return_value=plan) as producer, \
                 patch("weak_early_beta.new_a.operational_admission.publication_gate_verified", return_value=True), \
                 closing(Outbox(root / "outbox.sqlite")) as box:
                details = lambda: notifications._summary_details(root, self.snapshot)
                self.assertEqual(len(box.stage(self.snapshot, publication, existing_notifications_enabled=True,
                                               summary=summary, build_summary_details=details)), 1)
                self.assertEqual(box.stage(self.snapshot, publication, existing_notifications_enabled=True,
                                           summary=summary, build_summary_details=details), [])
                batch = box.claim_batch(self.day, lambda rows: notifications._batch(
                    self.snapshot, rows, "https://example.invalid/"))
                embed = batch["payload"]["embeds"][0]
                description = embed["description"]
                sections = description.split("\n\n")
                self.assertTrue(sections[0].startswith("**合計資産**\n**"))
                self.assertTrue(sections[1].startswith("**仮想購入株数変更**\n"))
                self.assertIn("現金資産", sections[0])
                self.assertIn("100株 → 200株", description)
                self.assertIn("保有中の株数は変更しません。", description)
                self.assertEqual(description.count("2,003,280円"), 1)
                self.assertNotIn("確定資産", description)
                self.assertFalse(any(field["name"] == "仮想購入株数変更" for field in embed["fields"]))
                box.confirm_batch(batch, "123456")
                self.assertIsNone(box.claim_batch(self.day, lambda _: self.fail("no resend")))
                self.assertEqual(box.stage(self.snapshot, publication, existing_notifications_enabled=True,
                                           summary=summary, build_summary_details=details), [])
                producer.assert_called_once()

    def test_monthly_change_immediately_precedes_monitoring(self):
        summary = {"kind": notifications.SUMMARY, "signal_date": self.day, "count": 0,
                   "portfolio_assets": self.assets, "monthly_order_change": self.change,
                   "profit_including_events_v1": True}
        signal = {"kind": "SIGNAL", "symbol": "1234"}
        embed = notifications._batch(self.snapshot, [("summary", summary, "PENDING"), ("signal", signal, "PENDING")],
                                     "https://example.invalid/")["payload"]["embeds"][0]
        sections = embed["description"].split("\n\n")
        self.assertTrue(sections[0].startswith("**合計資産**\n"))
        self.assertIn("現金資産", sections[0])
        self.assertIn("利益優先モード", sections[1])
        self.assertTrue(sections[-2].startswith("**仮想購入株数変更**\n"))
        self.assertTrue(sections[-1].startswith("🔎 **監視開始**\n"))

    def test_rejects_wrong_source_month_or_amount_and_accepts_decrease_and_multiple_steps(self):
        field = notifications._monthly_change_field(self.change, self.assets, self.snapshot)
        self.assertIn("2027年1月", field["value"])
        for changes in ({"snapshot_sha256": "c" * 64}, {"next_session": self.day}, {"base_shares": True},
                        {"base_shares": 100}, {"per_order_cap_yen": 1}, {"as_of": "2026-12-29"}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                notifications._verified_monthly_change({**self.change, **changes}, self.assets,
                                                     self.snapshot, self.next_day)
        for old, new in ((300, 100), (100, 400)):
            change = {**self.change, "previous_base_shares": old, "base_shares": new,
                      "previous_per_order_cap_yen": old * 3400, "per_order_cap_yen": new * 3400}
            self.assertIn(f"{old}株 → {new}株",
                          notifications._monthly_change_field(change, self.assets, self.snapshot)["value"])
        with self.assertRaises(ValueError):
            notifications._monthly_change_field(self.change, {**self.assets, "resolved": False}, self.snapshot)


if __name__ == "__main__": unittest.main()
