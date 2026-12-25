"""Offline contract for dividend schedules; never contact an issuer in CI."""
from datetime import date
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from weak_early_beta.new_a import dividend_updates as div


TITLE = "2027年3月期 第2四半期（中間期）決算短信〔日本基準〕（連結）"
LINK = "https://www.release.tdnet.info/inbs/140120261115123456.pdf"
TEXT = """
2027年3月期　第２四半期（中間期）決算短信〔日本基準〕（連結）
コード番号 123A ＵＲＬ https://example.com
配当支払開始予定日 2026年12月3日
年間配当金 第１四半期末 第２四半期末 第３四半期末 期末 合計
2026年３月期 － 12.50 － 22.00 34.50
2027年３月期 － 14.50
2027年３月期（予想） － 50.00 64.50
"""


class DividendLookupTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cache = Path(tmp.name)
        self.item = {"pubdate": "2026-11-15 10:30:00", "company_code": "123A0",
                     "title": TITLE, "company_name": "テスト社", "document_url": LINK}

    def lookup(self, asof="2026-11-16", amount=14.5):
        return div.lookup_payment("123A", "2026-09-29", amount, asof, self.cache)

    @staticmethod
    def body(*items):
        return json.dumps(dict(items=items, total_count=len(items))).encode()

    @staticmethod
    def parse(text=TEXT, symbol="123A", ex="2026-09-29"):
        return div._summary(symbol, date.fromisoformat(ex), TITLE, text)

    def test_match_only_realized_quarter_and_exact_security(self):
        self.assertEqual(self.parse(), {"pay": "2026-12-03", "yen": 14.5})
        self.assertIsNone(self.parse(ex="2026-06-29"))
        for text in (TEXT.replace("14.50", "－"), TEXT.replace("123A", "123B"),
                     TEXT.replace("配当支払開始予定日", "総会予定日"),
                     TEXT.replace("2027年３月期 －", "2027年３月期（予想） －"),
                     TEXT.replace("第１四半期末", "第３四半期末")):
            with self.subTest(text=text), self.assertRaises(div.DividendLookupError):
                self.parse(text)

    def test_annual_cell_not_total_and_fiscal_era(self):
        doc = (TEXT.replace("2027年3月期　第２四半期（中間期）", "令和9年3月期")
               .replace("2027年３月期 － 14.50", "9年３月期 － 14.50 － 22.50 37.00")
               .replace("2026年12月3日", "令和9年6月25日"))
        self.assertEqual(self.parse(doc, ex="2027-03-30"), {"pay": "2027-06-25", "yen": 22.5})

    def test_no_future_info_and_one_index_per_day(self):
        with patch.object(div, "_get", return_value=self.body(self.item)) as get, \
                patch.object(div, "_document", return_value=(self.parse(), "official")) as pdf:
            self.assertIsNone(self.lookup("2026-09-29"))
            get.assert_not_called()
            self.assertIsNone(self.lookup("2026-11-14"))
            self.assertIsNone(self.lookup("2026-11-14"))
            self.assertEqual(get.call_count, 1)
            pdf.assert_not_called()
            row = self.lookup("2026-11-15")
            self.assertEqual(get.call_count, 2)
            self.assertEqual(row, dict(symbol="123A", ex="2026-09-29", pub="2026-11-15",
                                       name="テスト社", yen=14.5, pay="2026-12-03", source="official"))
            with self.assertRaises(div.DividendLookupError):
                self.lookup("2026-11-15", 14.51)

    def test_conflicting_or_retracted_data_cannot_book(self):
        for item in (dict(title="（訂正）" + TITLE), dict(document_url="https://invalid.test/"),
                     dict(company_code="123B0"), dict(update_history="changed")):
            with self.subTest(item=item), patch.object(div, "_get", return_value=self.body({**self.item, **item})), \
                    self.assertRaises(div.DividendLookupError):
                self.lookup()
            for path in self.cache.glob("*.json"):
                path.unlink()

    def test_pending_is_distinct_from_transport_failure_and_overdue(self):
        with patch.object(div, "_get", side_effect=TimeoutError()), self.assertRaises(div.DividendLookupError):
            self.lookup()
        with patch.object(div, "_get", return_value=self.body({**self.item, "title": "説明会資料"})):
            self.assertIsNone(self.lookup())
            with self.assertRaises(div.DividendLookupError):
                self.lookup("2027-02-01")

    def test_source_is_rebuilt_from_validated_code_and_document_id(self):
        with patch.object(div, "_get", side_effect=[self.body(self.item), b"not a pdf"]) as get, \
                self.assertRaises(div.DividendLookupError):
            self.lookup()
        self.assertEqual(get.call_args_list[-1].args[0],
                         "https://www2.jpx.co.jp/disc/123A0/140120261115123456.pdf")


if __name__ == "__main__":
    unittest.main()
