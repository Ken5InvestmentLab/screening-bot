import unittest
import pandas as pd

from weak_early_beta.corporate_actions import ACTUAL_COLUMNS, CorporateActionError, normalize_daily
from weak_early_beta.new_a.append_source import append_session


class AppendSourceTests(unittest.TestCase):
    def setUp(self):
        self.raw = pd.DataFrame({
            "symbol": ["1234"] * 3, "date": pd.to_datetime(["2026-11-26", "2026-11-27", "2026-11-30"]),
            "open": [100., 102., 104.], "high": [103., 105., 107.],
            "low": [99., 101., 103.], "close": [101., 103., 105.],
            "volume": [10000., 11000., 12000.], "split_ratio": [0., 0., 0.],
            "provider_repaired": [False] * 3, "off_session_actions": [""] * 3,
        })
        self.old = normalize_daily(self.raw.iloc[:2], basis_asof="2026-11-27")
        self.old.attrs["source_sha256"] = "a" * 64

    def test_vendor_restatements_do_not_replace_any_historical_price_or_volume(self):
        incoming = self.raw.copy()
        incoming.loc[:1, ["open", "high", "low", "close", "volume"]] *= 7
        saved = self.old.copy(deep=True)
        result = append_session(self.old, incoming, "2026-11-30")
        columns = [c for c in self.old.columns if c != "basis_asof"]
        pd.testing.assert_frame_equal(result.iloc[:2][columns], saved[columns], check_dtype=False)
        pd.testing.assert_frame_equal(self.old, saved)
        self.assertEqual(result.iloc[-1].actual_close, 105)
        self.assertEqual(result.attrs["source_revision_receipt"]["appendedRows"], 1)

    def test_split_and_consolidation_preserve_original_cost_and_economic_value(self):
        for ratio in [2., .1]:
            with self.subTest(ratio=ratio):
                incoming = self.raw.copy()
                incoming.loc[:1, ["open", "high", "low", "close"]] /= ratio
                incoming.loc[:1, "volume"] *= ratio
                incoming.loc[2, ["open", "high", "low", "close"]] /= ratio
                incoming.loc[2, "split_ratio"] = ratio
                result = append_session(self.old, incoming, "2026-11-30")
                pd.testing.assert_frame_equal(result.iloc[:2][list(ACTUAL_COLUMNS)], self.old[list(ACTUAL_COLUMNS)])
                self.assertEqual(result.iloc[0].split_factor, ratio)
                self.assertAlmostEqual(100 * ratio * result.iloc[-1].actual_close, 100 * 105)
                self.assertEqual(result.attrs["source_revision_receipt"]["appendedRows"], 1)
                normalize_daily(result)  # Same action cannot be applied twice.

    def test_missing_quote_is_not_backfilled_and_future_rows_are_rejected(self):
        result = append_session(self.old, self.raw.iloc[:2], "2026-11-30")
        pd.testing.assert_frame_equal(result, self.old)
        with self.assertRaisesRegex(CorporateActionError, "after the target"):
            append_session(self.old, self.raw, "2026-11-29")
        with self.assertRaisesRegex(CorporateActionError, "follow the frozen"):
            append_session(self.old, self.raw, "2026-11-27")

    def test_changed_historical_action_and_truncated_relisted_identity_skip_only_new_observation(self):
        for change in ["action", "truncation"]:
            incoming = self.raw.copy()
            if change == "action":
                incoming.loc[0, "split_ratio"] = 2
            else:
                incoming = incoming.iloc[2:]
            result = append_session(self.old, incoming, "2026-11-30")
            pd.testing.assert_frame_equal(result, self.old)
            self.assertEqual(result.attrs["source_revision_receipt"]["appendedRows"], 0)

    def test_unknown_new_security_does_not_backfill_past_history(self):
        incoming = pd.concat([self.raw, self.raw.assign(symbol="5678")])
        result = append_session(self.old, incoming, "2026-11-30")
        self.assertEqual(set(result.symbol), {"1234", "5678"})
        self.assertEqual(result.loc[result.symbol.eq("5678"), "date"].tolist(), [pd.Timestamp("2026-11-30")])
        self.assertEqual(result.attrs["source_revision_receipt"]["newSecuritySeeds"], ["5678"])

    def test_isolated_old_invalid_bar_does_not_disable_a_valid_new_day(self):
        raw = self.raw.copy()
        raw.loc[0, "low"] = 110
        old = normalize_daily(raw.iloc[:2], basis_asof="2026-11-27")
        old.attrs["source_sha256"] = "b" * 64
        result = append_session(old, self.raw, "2026-11-30")
        self.assertEqual(len(result), 3)
        self.assertFalse(result.iloc[0].source_usable)
        self.assertTrue(result.iloc[-1].source_usable)

    def test_invalid_saved_actual_basis_is_rejected_even_when_today_is_missing(self):
        old = self.old.copy()
        old.loc[0, "actual_close"] = 999
        with self.assertRaisesRegex(CorporateActionError, "already been adjusted or changed"):
            append_session(old, self.raw.iloc[:2], "2026-11-30")

    def test_verified_whole_symbol_hold_is_carried_without_changing_historical_values(self):
        from types import SimpleNamespace
        from weak_early_beta.jpx_holds import apply, audit
        held = apply(self.old, "1234", [{"symbol":"1234", "held":True, "decision":"hold_symbol"}],
            previous_source_sha256="a" * 64, acquisition_manifest_sha256="b" * 64,
            acquisition_inventory_sha256="c" * 64)
        held.attrs.update(source_sha256="d" * 64,
            jpx_hold_lineage={"dailySha256":"d" * 64, "holds":audit(held)})
        archive = SimpleNamespace(verified_revision_info=lambda: {
            "manifestSha256":"e" * 64, "responseInventorySha256":"f" * 64})
        result = append_session(held, self.raw, "2026-11-30", archive=archive)
        self.assertEqual(len(result), 3)
        self.assertFalse(result.source_usable.any())
        self.assertTrue(audit(result)[0]["carried_from_sha256"])
        pd.testing.assert_frame_equal(result.iloc[:2][list(ACTUAL_COLUMNS)], held[list(ACTUAL_COLUMNS)])
        missing_proof = append_session(held, self.raw, "2026-11-30")
        self.assertEqual(len(missing_proof), 2)

    def test_old_split_can_drop_out_of_provider_window_without_being_deleted(self):
        old_raw = self.raw.iloc[:2].copy()
        old_raw.loc[0, "split_ratio"] = 2
        old = normalize_daily(old_raw, basis_asof="2026-11-27")
        old.attrs["source_sha256"] = "c" * 64
        result = append_session(old, self.raw.iloc[1:], "2026-11-30")
        self.assertEqual(result.iloc[0].split_ratio, 2)
        self.assertEqual(len(result), 3)

    def test_fetch_route_keeps_complete_action_journal_while_ignoring_old_numeric_revisions(self):
        from unittest.mock import patch
        from weak_early_beta.corporate_actions import fetch_daily
        incoming = self.raw.drop(columns="symbol").set_index("date").rename(columns={"split_ratio":"stock_splits"})
        incoming.loc[incoming.index < pd.Timestamp("2026-11-30"), ["open","high","low","close"]] *= 9
        with patch("yfinance.download", return_value=incoming):
            result = fetch_daily(pd.DataFrame({"ticker":["1234.T"]}),"5y",previous=self.old,append_session="2026-11-30")
        pd.testing.assert_frame_equal(result.iloc[:2][list(ACTUAL_COLUMNS)],self.old[list(ACTUAL_COLUMNS)])
        self.assertEqual(result.iloc[-1].actual_close,105)

    def test_frozen_missing_symbol_and_new_day_share_one_roundtrip_date_format(self):
        from io import StringIO
        old = pd.concat([self.old,self.old.assign(symbol="5678")],ignore_index=True)
        old["basis_asof"] = pd.to_datetime(old["basis_asof"]).dt.strftime("%Y-%m-%d")
        old.attrs["source_sha256"] = "a" * 64
        result = append_session(old,self.raw,"2026-11-30")
        self.assertTrue(pd.api.types.is_datetime64_dtype(result.basis_asof))
        buffer=StringIO();result.to_csv(buffer,index=False,date_format="%Y-%m-%d");buffer.seek(0)
        restored=normalize_daily(pd.read_csv(buffer,parse_dates=["date"],dtype={"symbol":str}))
        self.assertEqual(set(restored.basis_asof),{pd.Timestamp("2026-11-27"),pd.Timestamp("2026-11-30")})
        pd.testing.assert_frame_equal(restored.loc[restored.date.lt(pd.Timestamp("2026-11-30")),list(ACTUAL_COLUMNS)].reset_index(drop=True),
                                      old[list(ACTUAL_COLUMNS)],check_dtype=False)


if __name__ == "__main__":
    unittest.main()
