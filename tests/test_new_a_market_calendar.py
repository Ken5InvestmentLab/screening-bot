import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from weak_early_beta.new_a import market_calendar as calendar, restriction_exits as exits
from weak_early_beta.new_a.files import encode
from weak_early_beta.new_a.pipeline import Pipeline
from weak_early_beta.new_a import monitor


class MarketCalendarTests(unittest.TestCase):
    def test_year_end_extends_exact_prefix_and_skips_jpx_closures(self):
        old = [d for d in calendar.published_sessions() if d <= '2026-12-30']
        frozen = list(old)
        expanded = calendar.extend_verified_calendar(old)
        self.assertEqual(old, frozen)
        self.assertEqual(expanded[:len(old)], old)
        self.assertEqual(expanded[len(old):len(old)+2], ['2027-01-04', '2027-01-05'])
        self.assertEqual(expanded[-1], '2027-12-30')
        for day in ('2026-12-31', '2027-01-01', '2027-01-02', '2027-01-03',
                    '2027-01-11', '2027-03-22', '2027-12-31'):
            self.assertNotIn(day, expanded)
        calendar.require_next_session(expanded, '2026-12-30')
        calendar.require_next_session(expanded, '2027-01-04')
        self.assertEqual(calendar.extend_verified_calendar(expanded), expanded)

    def test_changed_overlap_duplicate_disorder_and_unreviewed_year_refused(self):
        old = [d for d in calendar.published_sessions() if d <= '2026-12-30']
        cases = [old + [old[-1]], list(reversed(old)), old[:-2] + old[-1:],
                 sorted(old + ['2026-12-31']), old + ['2028-01-04']]
        for values in cases:
            with self.subTest(last=values[-1]):
                with self.assertRaises(ValueError):
                    calendar.extend_verified_calendar(values)
        with self.assertRaisesRegex(ValueError, 'before acquisition'):
            calendar.require_next_session(old, old[-1])
        with self.assertRaisesRegex(ValueError, 'before acquisition'):
            calendar.require_next_session(calendar.published_sessions(), '2027-12-30')

    def test_unmodified_historical_input_keeps_hash_and_changed_raw_refused(self):
        raw = b'["2026-11-26","2026-11-27"]\n'
        pin = hashlib.sha256(raw).hexdigest()
        self.assertEqual(calendar.calendar_input(raw, pin), {'raw': raw.decode(), 'sha256': pin})
        with self.assertRaisesRegex(ValueError, 'changed'):
            calendar.calendar_input(raw + b' ', pin)

    def test_notice_inputs_and_detection_use_identical_derived_calendar(self):
        old = [d for d in calendar.published_sessions() if d <= '2026-12-30']
        raw = (encode(old) + '\n').encode()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'calendar.json'
            path.write_bytes(raw)
            values = calendar.verified_calendar(path)
            notice = calendar.calendar_input(raw, hashlib.sha256(raw).hexdigest())
            self.assertEqual(json.loads(notice['raw']), values)
            self.assertEqual(hashlib.sha256(notice['raw'].encode()).hexdigest(), notice['sha256'])
            self.assertEqual(path.read_bytes(), raw)

    def test_calendar_source_change_is_not_silently_used(self):
        with patch.object(Path, 'read_bytes', return_value=b'changed calendar'):
            with self.assertRaisesRegex(ValueError, 'published schedule bytes changed'):
                calendar.published_sessions()

    def _official(self, year=2027, omitted=(), extra=()):
        source = (Path(calendar.__file__).resolve().parents[2] / 'weak-early-beta-gate/src/new-a-market-calendar.ts').read_text('utf-8')
        values = calendar.re.findall(r"'(2027-\d{2}-\d{2})'", source)
        rows = []
        for value in sorted(set(values) - set(omitted) | set(extra)):
            day = calendar.date.fromisoformat(str(year) + value[4:])
            label = day.strftime('%Y/%m/%d')
            rows.append(f'<tr><td>{label}（{"月火水木金土日"[day.weekday()]}）</td><td>休日</td></tr>')
        return (f'<h3><span>{year}年</span></h3><table><tr><th>日付</th><th>名称</th></tr>' + ''.join(rows) + '</table>').encode()

    def test_annual_preparation_checks_all_days_and_never_activates(self):
        with tempfile.TemporaryDirectory() as folder:
            result = calendar.prepare_next_year(folder, '2026-11-02', fetch=lambda: self._official())
            self.assertEqual(result['status'], 'READY_ACCEPTED')
            self.assertEqual(result['all_days_checked'], 365)
            self.assertEqual(result['prepared']['sessions'], [d for d in calendar.published_sessions() if d.startswith('2027')])
            self.assertFalse(result['activated'])
            self.assertFalse(result['bootstrap_written'])
            self.assertFalse((Path(folder) / '.cache/weak_early_beta/new-a-private').exists())
            self.assertEqual(result, calendar.prepare_next_year(folder, '2026-11-02', fetch=lambda: self.fail('duplicate daily fetch')))

    def test_annual_unpublished_changed_and_unavailable_remain_distinct(self):
        with tempfile.TemporaryDirectory() as folder:
            unpublished = calendar.prepare_next_year(folder, '2026-11-02', fetch=lambda: self._official(2026))
            changed = calendar.prepare_next_year(folder, '2026-11-03', fetch=lambda: self._official(extra=['2027-06-01']))
            failed = calendar.prepare_next_year(folder, '2026-11-04', fetch=lambda: self._official(omitted=['2027-12-31']))
            self.assertEqual(unpublished['status'], 'NEXT_YEAR_NOT_PUBLISHED')
            self.assertEqual(changed['status'], 'OFFICIAL_SCHEDULE_CHANGED')
            self.assertEqual(failed['status'], 'PREPARATION_UNAVAILABLE')
            early = calendar.prepare_next_year(folder, '2026-10-30', fetch=lambda: self.fail('early fetch'))
            self.assertEqual(early['status'], 'NOT_ANNUAL_PREPARATION_WINDOW')

    def test_unreviewed_leap_year_prepared_separately_and_cached_raw_rechecked(self):
        with tempfile.TemporaryDirectory() as folder:
            result = calendar.prepare_next_year(folder, '2027-11-01', fetch=lambda: self._official(2028))
            self.assertEqual(result['status'], 'PREPARED_REQUIRES_ACCEPTANCE')
            self.assertEqual(result['all_days_checked'], 366)
            self.assertIn({'date': '2028-02-29', 'session': True}, result['prepared']['days'])
            Path(result['official_file']).write_bytes(b'changed original')
            with self.assertRaisesRegex(ValueError, 'bytes changed'):
                calendar.prepare_next_year(folder, '2027-11-01', fetch=lambda: self.fail('should recheck original'))
        with self.assertRaisesRegex(ValueError, 'incomplete'):
            calendar.prepare_published_year(b'<html>partial response</html>', 2027)

    def test_saved_status_cannot_hide_change_or_stay_stale_after_acceptance(self):
        with tempfile.TemporaryDirectory() as folder:
            result = calendar.prepare_next_year(folder, '2026-11-02', fetch=lambda: self._official(extra=['2027-06-01']))
            path = Path(folder) / '.cache/weak_early_beta/calendar-preparation/2027/2026-11-02.json'
            result['status'] = 'READY_ACCEPTED'
            path.write_text(json.dumps(result), encoding='utf8')
            reread = calendar.prepare_next_year(folder, '2026-11-02')
            self.assertEqual(reread['status'], 'OFFICIAL_SCHEDULE_CHANGED')
            self.assertEqual(json.loads(path.read_text())['status'], 'READY_ACCEPTED')
            with patch.object(calendar, 'published_sessions', return_value=result['prepared']['sessions']):
                self.assertEqual(calendar.prepare_next_year(folder, '2026-11-02')['status'], 'READY_ACCEPTED')
            del result['official_file']
            path.write_text(json.dumps(result), encoding='utf8')
            with self.assertRaisesRegex(ValueError, 'original is unavailable'):
                calendar.prepare_next_year(folder, '2026-11-02')

    def test_no_new_restriction_does_not_require_an_unneeded_future_exit(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Pipeline(Path(folder) / 'test.sqlite', monitor.initial(['2026-12-30'], ['1111'], 'TEST'))
            try:
                with patch.object(exits.datetime, 'datetime') as clock:
                    clock.now.return_value.date.return_value.isoformat.return_value = '2026-12-30'
                    self.assertEqual(exits.observe(p, [], ['2026-12-30'], '2026-12-30', live=True), [])
                    row = dict(code='1111', designation='上場廃止の決定・整理銘柄指定', designation_date='2026-12-30')
                    with self.assertRaisesRegex(ValueError, 'next verified market session'):
                        exits.observe(p, [row], ['2026-12-30'], '2026-12-30', live=True)
                    self.assertEqual(p.db.execute('SELECT COUNT(*) FROM restriction_exit_decisions').fetchone()[0], 0)
                    rules = exits.observe(p, [row], calendar.extend_verified_calendar(['2026-12-30']), '2026-12-30', live=True)
                    self.assertEqual(rules[0]['exit_date'], '2027-01-04')
                    self.assertEqual(rules, exits.observe(p, [row], ['2026-12-30'], '2026-12-30', live=True))
            finally:
                p.close()


if __name__ == '__main__':
    unittest.main()
