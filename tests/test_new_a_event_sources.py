from datetime import date
from pathlib import Path
import socket
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from weak_early_beta.new_a import event_sources as sources
from weak_early_beta.new_a.files import atomic_write, digest


DAY = date(2026, 12, 29)
HOST = "www.issuer.example"
ROOT = "https://" + HOST + "/ir/"
SIGNAL = "2026-12-25"


def parse(markup, role="calendar"):
    return sources._parse([(role, sources._Page(ROOT, markup))], DAY)


class EarningsDates(unittest.TestCase):
    def test_same_table_year_with_only_explicit_scheduled_times(self):
        result = parse("""<table>
          <tr><th>2027年3月31日（水）</th><td>期末配当基準日</td></tr>
          <tr><th>2月4日（木）</th><td>2027年3月期　第３四半期 決算発表</td></tr>
          <tr><th>2026年12月30日</th><td>第２四半期決算説明会</td></tr></table>""")
        self.assertEqual(result["events"], [{"kind": "earnings", "date": "2027-02-04"}])
        self.assertEqual(result["coverage"], ["earnings"])
        self.assertEqual(result["sources"], [ROOT])
        self.assertIsNone(parse("<dl><dt>2月4日</dt><dd>決算発表</dd></dl>"))

    def test_explicit_year_clock_and_multiple_rows(self):
        for label, clock in (("15時30分", "15:30"), ("８：４５", "08:45")):
            result = parse("<h2>2027年</h2><dl><dt>1月7日" + label
                           + "</dt><dd>通期決算発表</dd></dl>")
            self.assertEqual(result["events"], [{"kind": "earnings", "date": "2027-01-07", "time": clock}])
        result = parse("<p>2027/01/07 15:00頃  決算発表予定</p>")
        self.assertNotIn("time", result["events"][0])

    def test_conflicting_times_drop_clock_conflicting_nearby_days_drop_date(self):
        calendar = "<p>2027年1月4日　9:30　決算発表</p>"
        result = parse(calendar + "<p>2027年1月4日 12:00 決算発表</p>")
        self.assertEqual(result["events"], [{"kind": "earnings", "date": "2027-01-04"}])
        self.assertIsNone(parse(calendar + "<p>2027年1月8日 決算発表</p>"))

    def test_clock_pending_does_not_erase_an_explicit_day(self):
        result = parse("<p>2027年1月8日 決算発表（時刻未定）</p>")
        self.assertEqual(result["events"], [{"kind": "earnings", "date": "2027-01-08"}])

    def test_later_supplement_under_a_second_accounting_basis_is_not_a_new_result(self):
        html = """<ul>
            <li>2026年12月28日 <a href="/us.pdf">2026年11月期 決算短信〔米国基準〕</a></li>
            <li>2026年12月18日 <a href="/jp.pdf">2026年11月期 決算短信〔日本基準〕</a></li>
            <li>2026年12月29日 <a href="/audit.pdf">公認会計士等による決算短信</a></li></ul>"""
        self.assertEqual(parse(html)["events"], [{"kind": "earnings", "date": "2026-12-18", "released": True}])

    def test_schedule_does_not_confirm_actual_release(self):
        today = "<li>2026年12月29日 15:30 決算発表</li>"
        expected = {"kind": "earnings", "date": "2026-12-29"}
        self.assertEqual(parse(today)["events"], [{**expected, "time": "15:30"}])
        item = '<li>2026/12/29 15:08 <a href="/statement.pdf">2027年4月期 第2四半期決算短信</a></li>'
        actual = parse(today + item + item)
        self.assertEqual(actual["events"], [{**expected, "released": True}])
        self.assertEqual(actual["coverage"], [])
        self.assertIsNone(parse("<li>2026年12月28日 決算発表</li>"))

    def test_secondary_disclosures_non_events_and_scripts_are_not_schedules(self):
        for text in ("決算短信（期中レビューの完了）", "決算短信（監査法人によるレビュー）",
                     "決算短信（再掲）", "決算短信の訂正", "決算短信追加開示", "決算説明会",
                     "決算発表に関する説明資料", "決算発表延期", "決算発表日の変更",
                     "株主総会", "決算期末", "業績予想の修正", "決算発表予定時刻未定（開催日未定）"):
            with self.subTest(text=text):
                html = '<li>2026年12月29日 <a href="/file.pdf">' + text + "</a></li>"
                self.assertIsNone(parse(html))
        self.assertIsNone(parse("<script><p>2027/1/4 決算発表</p></script>"))
        self.assertIsNone(parse("<li>2027/2/30 決算発表</li>"))
        self.assertIsNone(parse("<li>2027/1/4</li><li>決算発表</li>"))


class RecordDates(unittest.TestCase):
    def test_qualified_benefit_and_positive_dividend_with_matching_period_combine(self):
        stock = "<table><tr><th>期末配当金受領株主確定日</th><td>12月31日</td></tr></table>"
        benefit = "<h2>株主優待</h2><p>毎年12月31日時点の株主名簿に記載の方に記念品を進呈します。</p>"
        summary = """<table><tr><th>中間</th><th>期末</th><th>合計</th></tr>
            <tr><th>2026年12月期（予想）</th><td>30円</td>
            <td>151円00銭<br>うち記念配当80円00銭</td><td>181円00銭</td></tr></table>"""
        pages = [("stock", sources._Page(ROOT + "stock/", stock)),
                 ("dividend", sources._Page(ROOT + "return/", benefit + summary))]
        result = sources._parse(pages, DAY)
        self.assertEqual(result["events"], [{"kind": "rights", "record": "2026-12-31", "benefit": "both"}])
        self.assertEqual(result["coverage"], ["rights"])
        self.assertIsNone(parse(stock))
        self.assertIsNone(parse(stock + summary.replace("151円", "0円"), "dividend"))
        self.assertIsNone(parse(stock + summary.replace("2026年", "2025年"), "dividend"))

    def test_positive_forecast_binds_to_its_own_cell_not_annual_amount(self):
        row = """<h3>一株当たり配当金</h3><table><tr>
            <td>40円（基準日：2026年9月30日）（支払開始日：2026年12月30日）</td>
            <td>55円（予想）（基準日：2027年3月31日）</td><td>95円（予想）</td></tr></table>"""
        self.assertEqual(parse(row)["events"], [{"kind": "rights", "record": "2027-03-31",
                                                  "benefit": "dividend"}])
        self.assertIsNone(parse(row.replace("55円", "0円")))
        self.assertIsNone(parse(row.replace("55円", "未定")))

    def test_pay_date_only_stopped_benefits_and_non_dividend_dates_do_not_qualify(self):
        for desc in ("株主優待制度廃止 基準日", "株主総会基準日", "株主優待発送日",
                     "無配 1株0円（予想）配当基準日", "配当金支払開始日20円（予想）",
                     "権利付最終日", "株主確定基準日", "普通株式の配当基準日"):
            self.assertIsNone(parse("<p>2027年1月6日 " + desc + "</p>"))

    def test_recurring_benefit_uses_current_and_next_year_omitting_historical_text(self):
        html = "<p>毎年、6月末日及び12月末日に権利が確定いたします。2020年12月末日まで遡ります。</p>"
        self.assertIsNone(parse(html))
        self.assertEqual([e["record"] for e in parse(html, "benefit")["events"]],
                         ["2026-12-31", "2027-06-30"])


class IssuerFetch(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.saved = self.home / "fundamentals/verified" / (SIGNAL + ".json")
        self.candidates = {"0001": SIGNAL}
        self.alert = {"symbolCode": "0001", "signalDate": SIGNAL, "alertId": "first"}
        self.report = {**self.alert, "auditStatus": "pass",
                       "sourceChecks": [{"role": "official_ir", "checked": True, "url": ROOT}]}
        self.store()

    def store(self, bad_signature=False):
        receipt = {"schema": "NEW_A_FORWARD_FUNDAMENTAL_RECEIPT_V1", "day": SIGNAL, "reports": [self.report],
                   "claim": {"alerts": [self.alert], "snapshotSha256": "a" * 64}, "snapshotSha256": "a" * 64}
        receipt["sha256"] = "b" * 64 if bad_signature else digest(receipt)
        atomic_write(self.saved, receipt)

    def collect(self, today=DAY):
        with patch.object(sources, "_today", return_value=today):
            return sources.collect_observations(self.home, self.candidates, DAY.isoformat())

    def test_only_exact_passed_report_and_same_day_may_look_up_dates(self):
        with patch.object(sources, "_fetch") as fetch:
            self.assertEqual(self.collect(date(2026, 12, 30)), {})
            self.store(bad_signature=True)
            self.assertEqual(self.collect(), {})
            for key, value in (("auditStatus", "hold"), ("symbolCode", "0002"),
                               ("signalDate", "2026-12-24"), ("alertId", "other")):
                with patch.dict(self.report, {key: value}):
                    self.store()
                    self.assertEqual(self.collect(), {})
            for key, value in (("role", "other"), ("checked", False), ("url", "https://127.0.0.1/")):
                with patch.dict(self.report["sourceChecks"][0], {key: value}):
                    self.store()
                    self.assertEqual(self.collect(), {})
            fetch.assert_not_called()

    def test_static_same_origin_only_with_no_nested_crawl_or_arbitrary_paths(self):
        main = """<a href="https://outside.example/ir/">IRカレンダー</a>
            <a href="http://www.issuer.example/insecure">配当</a><a href="/data.pdf">配当</a>
            <a href="calendar/">IRカレンダー</a><a href="/form?gift=1">株主優待</a>
            <a href="/auth">ログイン</a>"""
        calendar = '<p>2027/1/5 決算発表</p><a href="/more">株主優待</a>'
        with patch.object(sources, "_fetch", side_effect=[main, calendar]) as fetch:
            result = self.collect()
        self.assertEqual([c.args[0] for c in fetch.call_args_list], [ROOT, ROOT + "calendar/"])
        self.assertEqual(result["0001"]["events"], [{"kind": "earnings", "date": "2027-01-05"}])

    def test_navigation_hint_cannot_change_authority_and_lookups_are_bounded(self):
        hints = {HOST: {"calendar": ROOT + "calendar/", "dividend": "https://external.example/",
                        "stock": "https://127.0.0.1/", "news": ROOT + "news/", "misc": ROOT + "other"}}
        atomic_write(self.home / "member-events/issuer-links.json", hints)
        with patch.object(sources, "_fetch", side_effect=[TimeoutError(), "<p>2027/1/5 決算発表</p>", OSError()]) as fetch:
            result = self.collect()
        self.assertEqual([c.args[0] for c in fetch.call_args_list], [ROOT, ROOT + "calendar/", ROOT + "news/"])
        self.assertEqual(result["0001"]["sources"], [ROOT + "calendar/"])
        self.assertLessEqual(fetch.call_count, sources._MAX_PAGES)

    def test_issuer_limit_and_midnight_are_strict(self):
        viewed = {"events": [{"kind": "earnings", "date": "2027-01-07"}]}
        issuers = [("0001", ROOT), ("0002", ROOT)]
        with patch.object(sources, "_roots", return_value=issuers), patch.object(sources, "_MAX_ISSUERS", 1), \
                patch.object(sources, "_observe", return_value=viewed) as observe:
            self.assertEqual(self.collect(), {"0001": viewed})
            observe.assert_called_once()
            with patch.object(sources, "_today", side_effect=[DAY, date(2026, 12, 30)]):
                self.assertEqual(sources.collect_observations(self.home, self.candidates, DAY.isoformat()), {})

    def test_invalid_endpoint_or_address_never_connects(self):
        for url in ("http://www.issuer.example/", "https://user@www.issuer.example/",
                    "https://www.issuer.example:8443/", ROOT + "../path", ROOT + "?q=1",
                    "https://www.issuer.example\n/", "https://www.issuer.example\\test", "https://[::1]/"):
            self.assertIsNone(sources._host(url))
        with self.assertRaises(ValueError):
            sources._fetch(ROOT, "other.example", time.monotonic() + 5)
        conn = sources._IssuerConnection(HOST)
        conn.deadline = time.monotonic() + 1
        for bad in ("127.0.0.1", "169.254.169.254", "192.168.1.10", "::1", "fe80::1", "::ffff:10.0.0.1"):
            records = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (s, 443)) for s in ("1.1.1.1", bad)]
            with patch.object(socket, "getaddrinfo", return_value=records), patch.object(socket, "socket") as create:
                with self.assertRaises(OSError):
                    conn.connect()
                create.assert_not_called()

    def test_response_status_length_and_clock_are_bounded(self):
        with self.assertRaises(TimeoutError):
            sources._fetch(ROOT, HOST, time.monotonic() - 1)
        for status, size, encoding in ((302, 0, "identity"), (200, sources._PAGE_BYTES + 1, "identity"),
                                       (200, 1, "gzip"), (200, 30, "identity")):
            conn, response = Mock(), Mock()
            conn.getresponse.return_value.__enter__ = Mock(return_value=response)
            conn.getresponse.return_value.__exit__ = Mock(return_value=False)
            response.status, response.length = status, size
            response.headers.get_content_type.return_value = "text/html"
            response.headers.get.return_value = encoding
            response.read1.return_value = b""
            with patch.object(sources, "_IssuerConnection", return_value=conn), self.assertRaises(ValueError):
                sources._fetch(ROOT, HOST, time.monotonic() + 2)
            conn.request.assert_called_once()
            conn.close.assert_called_once()
