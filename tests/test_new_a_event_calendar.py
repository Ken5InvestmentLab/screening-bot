"""Tests use isolated synthetic bundles. Nothing reads an actual account or calls an issuer."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from weak_early_beta.new_a import event_calendar as events
from weak_early_beta.new_a.files import atomic_write, file_sha, private_root, read, digest

DAY = '2026-12-29'
NEXT = '2026-12-30'
SOURCES = ['https://issuer.example/ir/calendar/']


def report(items, coverage=None):
    return {'sources': SOURCES, 'events': items,
            'coverage': sorted(set(e['kind'] for e in items)) if coverage is None else coverage}


def earnings(day, **kwargs):
    return {'kind': 'earnings', 'date': day, **kwargs}


def rights(record, benefit='dividend'):
    return {'kind': 'rights', 'record': record, 'benefit': benefit}


class CalendarTest(unittest.TestCase):
    def test_ex_dates_account_for_settlement_closures(self):
        for record, expected in [('2026-12-31', DAY), ('2026-12-30', DAY), ('2027-01-03', DAY),
                                 ('2027-01-04', NEXT), ('2026-03-31', '2026-03-30'),
                                 ('2026-05-07', '2026-05-01'), ('2026-10-31', '2026-10-29')]:
            with self.subTest(record=record):
                self.assertEqual(events.ex_date(record), expected)
        with self.assertRaises(ValueError):
            events.ex_date('2026-12-32')

    def test_entitlements_merge_and_do_not_multiply(self):
        records = [rights('2026-12-31'), rights('2026-12-31', 'benefit'), rights('2026-12-31')]
        self.assertEqual(events._normalized(records, DAY), [{'kind': 'rights', 'date': DAY, 'benefit': 'both'}])

    def test_reject_unconfirmed_or_malformed_facts(self):
        for row in [earnings('2026-02-30'), earnings(NEXT, released=True), earnings(DAY, time='29:00'),
                    earnings(DAY, time='8:30'), earnings(DAY, time='<script>'), earnings(DAY, released=False),
                    earnings(DAY, status='guess'), {'kind':'unknown'}, rights(NEXT,'coupon')]:
            with self.subTest(row=row), self.assertRaises(ValueError):
                events._normalized([row], DAY)
        with self.assertRaises(ValueError):
            events._normalized([earnings(DAY,time='14:00'),earnings(DAY,time='15:00')], DAY)

    def test_coverage_requires_evidence_and_never_replaces_a_missing_page_with_clear(self):
        for item in [{'coverage': ['invalid']}, {'coverage':['rights']},
                     {'events':[earnings(NEXT)],'sources':['http://issuer.example/']},
                     {'events':[earnings(NEXT)],'sources':['https://me@issuer.example/']}]:
            with self.subTest(item=item), self.assertRaises(ValueError):
                events._snapshot('123A', DAY, item, {})
        initial = events._snapshot('123A', DAY, report([rights('2027-01-05'), earnings('2027-01-06')]), {})
        outage = events._snapshot('123A', NEXT, {}, initial)
        self.assertEqual(outage['events'], initial['events'])
        self.assertEqual(outage['coverage'], [])
        # An explicit review can withdraw one schedule without changing the other one.
        clean = events._snapshot('123A', NEXT, report([], ['earnings']), outage, reviewed=True)
        self.assertEqual([e['kind'] for e in clean['events']], ['rights'])

    def test_a_subsequent_quarter_does_not_cancel_an_imminent_date(self):
        first = events._snapshot('123A', DAY, report([earnings('2027-01-06'),rights('2027-01-08')]), {})
        future = events._snapshot('123A', NEXT, report([earnings('2027-04-08'),rights('2027-03-31')]), first)
        self.assertEqual(len(future['events']), 4)
        new = events._snapshot('123A', NEXT, report([earnings('2027-01-07',time='13:00')]), first)
        self.assertNotIn(earnings('2027-01-06'), new['events'])
        self.assertIn(earnings('2027-01-07',time='13:00'), new['events'])
        released = events._snapshot('123A', '2027-01-07', report([earnings('2027-01-07',released=True)]), new)
        self.assertEqual(released['events'], [earnings('2027-01-07',released=True)])
        self.assertEqual(events._snapshot('123A','2027-01-08',{},released)['events'], [])


class FrozenPublicationTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo = Path(temp.name).resolve()
        self.root = private_root(self.repo)
        self.directory = self.root / 'member-events'
        self.baseline = self.directory / 'history.json'
        self.fact = dict(kind='rights',symbol='123A',date=DAY,benefit='dividend')
        atomic_write(self.baseline,[self.fact])
        self.pin = patch.object(events,'HISTORY_SHA256',file_sha(self.baseline))
        self.pin.start()
        self.addCleanup(self.pin.stop)
        self.live = patch('weak_early_beta.new_a.event_sources.collect_observations',
                          side_effect=AssertionError('No network in calendar tests'))
        self.live.start()
        self.addCleanup(self.live.stop)
        self.days = ['2026-12-16','2026-12-17','2026-12-18','2026-12-21','2026-12-22',
                     '2026-12-23','2026-12-24','2026-12-25','2026-12-28',DAY]
        self.first = self.bundle(self.days, 'a')
        self.second = self.bundle(self.days+[NEXT], 'b')

    def bundle(self, days, version):
        day = days[-1]
        source = {'status':'READY','as_of':day,'source_version':version*64,'revision':1 if day == DAY else 2}
        path = self.repo / ('bundle-'+version)
        orders = path / 'intents.json'
        atomic_write(orders,[{'symbol':'123A','trigger_date':DAY,'candidate_date':'2026-12-18'},
                             {'symbol':'9999','trigger_date':'2026-12-16','candidate_date':'2026-12-16'}])
        meta = {'name':orders.name,'sha256':file_sha(orders),'bytes':orders.stat().st_size,'rows':2}
        atomic_write(path / 'manifest.json',dict(as_of=day,source_version=source['source_version'],
                     input_header={'calendar':days},collections={'intents':[meta]}))
        return source, path

    def review(self, day, items, *, symbol='123A'):
        events._store(self.directory / 'reviews' / (day+'.json'),
                      {'day':day,'issuers':{symbol:report(items)}})

    def run_build(self, pair):
        source, bundle = pair
        return events.prepare_event_calendar(self.repo,bundle,self.root,source)

    def test_first_cut_frozen_across_retries_and_revisions(self):
        self.review(DAY,[earnings('2027-01-04')])
        initial = self.run_build(self.first)
        before = file_sha(initial)
        self.assertEqual(read(initial)['observations'][0]['symbol'],'123A')
        self.assertEqual(len(read(initial)['observations']),1)
        self.assertEqual(file_sha(self.run_build(self.first)),before)
        atomic_write(self.root / 'latest-member-publication.json',{'source':self.first[0]})
        self.review(NEXT,[earnings('2027-01-05',time='15:30')])
        new = self.run_build(self.second)
        result = read(new)
        self.assertEqual([row['observed'] for row in result['observations']], [DAY,NEXT])
        self.assertEqual(result['observations'][0],read(initial)['observations'][0])
        self.assertEqual(result['observations'][1]['events'],[earnings('2027-01-05',time='15:30')])
        self.assertEqual(file_sha(initial),before)

    def test_missing_predecessor_halts_before_rereading_today(self):
        with self.assertRaisesRegex(ValueError,'Prior member receipt'):
            self.run_build(self.second)
        atomic_write(self.root / 'latest-member-publication.json',{'source':dict(self.first[0],as_of='2026-12-28')})
        with self.assertRaisesRegex(ValueError,'Previous event generation'):
            self.run_build(self.second)

    def test_only_observations_of_verified_active_issuers(self):
        self.review(DAY,[earnings(NEXT)],symbol='9999')
        with self.assertRaisesRegex(ValueError,'outside the active'):
            self.run_build(self.first)

    def test_corrupted_source_and_history_fail_before_freeze(self):
        atomic_write(self.first[1] / 'intents.json',[])
        with self.assertRaisesRegex(ValueError,'order source'):
            self.run_build(self.first)
        atomic_write(self.baseline,[])
        with self.assertRaisesRegex(ValueError,'historical events'):
            self.run_build(self.first)

    def test_integrity_of_calendar_and_baseline_are_independent(self):
        self.review(DAY,[])
        target = self.run_build(self.first)
        data = read(target)
        data['historical'] = []
        atomic_write(target,data)
        with self.assertRaisesRegex(ValueError,'generation mismatch'):
            self.run_build(self.first)
        data.pop('sha256')
        data['sha256'] = digest(data)
        atomic_write(target,data)
        with self.assertRaisesRegex(ValueError,'pinned baseline'):
            self.run_build(self.first)

    def test_incompatible_observation_cannot_replace_prior_fact(self):
        path = self.directory / 'observations' / (DAY+'.json')
        events._store(path,{'as_of':DAY})
        with self.assertRaisesRegex(ValueError,'Cannot replace'):
            events._store(path,{'as_of':NEXT})
        atomic_write(path,{'body':{},'sha256':'incorrect'})
        with self.assertRaisesRegex(ValueError,'checksum'):
            events._read_pinned(path)


if __name__ == '__main__':
    unittest.main()
