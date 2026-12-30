"""Strict calendar-envelope compatibility at real retained-origin boundaries."""
import copy
import io
import json
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from weak_early_beta.new_a.detection_output import parse_detection_stdout
from weak_early_beta.new_a.files import file_sha, read


def enveloped(receipt, *, status='READY_ACCEPTED'):
    receipt = copy.deepcopy(receipt)
    day = receipt['latest_session']
    year = int(day[:4]) + 1 if status != 'NOT_ANNUAL_PREPARATION_WINDOW' else None
    header = {'status': status, 'date': day, 'year': year}
    receipt['calendar_preparation'] = {**header, 'action_required': status != 'READY_ACCEPTED'}
    return (json.dumps({'calendarPreparation': header}) + '\n' + json.dumps(receipt) + '\n').encode()


class DetectionOutputTests(unittest.TestCase):
    def receipt(self, day='2026-12-30'):
        return {'identity': 'NEW_A_CLOUD_DAILY_V1', 'strategy': 'A_BASE', 'latest_session': day}

    def test_legacy_pretty_json_bom_and_calendar_envelope(self):
        r = self.receipt()
        self.assertEqual(parse_detection_stdout(b'\xef\xbb\xbf' + json.dumps(r, indent=2).encode()), r)
        parsed = parse_detection_stdout(enveloped(r))
        self.assertEqual({k: parsed[k] for k in r}, r)
        self.assertEqual(parsed['calendar_preparation']['year'], 2027)

    def test_all_known_preparation_outcomes_are_bound_to_final(self):
        for status in ('READY_ACCEPTED', 'NEXT_YEAR_NOT_PUBLISHED', 'PREPARED_REQUIRES_ACCEPTANCE',
                       'OFFICIAL_SCHEDULE_CHANGED', 'PREPARATION_UNAVAILABLE'):
            with self.subTest(status=status):
                self.assertEqual(parse_detection_stdout(enveloped(self.receipt(), status=status))
                                 ['calendar_preparation']['status'], status)
        self.assertEqual(parse_detection_stdout(enveloped(self.receipt('2026-06-01'),
            status='NOT_ANNUAL_PREPARATION_WINDOW'))['calendar_preparation']['year'], None)

    def test_unknown_duplicate_extra_and_untyped_records_are_rejected(self):
        raw = enveloped(self.receipt())
        head, final = raw.decode().splitlines()
        for bad in (raw+b'{}\n', (final+'\n'+final).encode(),
                    ('log\n'+final).encode(), ('{}\n'+final).encode(),
                    (head+'\n'+head+'\n'+final).encode(), b'[]', b'{}', b'',
                    b'{"identity":"NEW_A_CLOUD_DAILY_V1","identity":"NEW_A_CLOUD_DAILY_V1"}',
                    b'{"identity":"NEW_A_CLOUD_DAILY_V1","x":NaN}'):
            with self.subTest(bad=bad[:80]), self.assertRaises(ValueError):parse_detection_stdout(bad)

    def test_progress_mismatch_unknown_status_fields_and_year_are_rejected(self):
        original = enveloped(self.receipt()).decode().splitlines()
        for key,value in (('date','2026-12-29'),('year',True),('year',2028),
                          ('status','UNKNOWN'),('status',{}),('extra','unbound')):
            head = json.loads(original[0]);head['calendarPreparation'][key] = value
            with self.subTest(key=key,value=value), self.assertRaises(ValueError):
                parse_detection_stdout((json.dumps(head)+'\n'+original[1]).encode())
        final=json.loads(original[1]);del final['calendar_preparation']
        with self.assertRaises(ValueError):parse_detection_stdout((original[0]+'\n'+json.dumps(final)).encode())

    def test_annual_progress_cannot_claim_a_different_window(self):
        with self.assertRaises(ValueError):
            parse_detection_stdout(enveloped(self.receipt('2026-06-01')))
        with self.assertRaises(ValueError):
            parse_detection_stdout(enveloped(self.receipt(),status='NOT_ANNUAL_PREPARATION_WINDOW'))

    def test_final_calendar_year_type_and_presence_are_not_coerced(self):
        for status,day in (('READY_ACCEPTED','2026-12-30'),
                           ('NOT_ANNUAL_PREPARATION_WINDOW','2026-06-01')):
            head,body=enveloped(self.receipt(day),status=status).decode().splitlines()
            final=json.loads(body)
            del final['calendar_preparation']['year']
            with self.subTest(status=status),self.assertRaises(ValueError):
                parse_detection_stdout((head+'\n'+json.dumps(final)).encode())
        head,body=enveloped(self.receipt()).decode().splitlines()
        final=json.loads(body);final['calendar_preparation']['year']=2027.0
        with self.assertRaises(ValueError):
            parse_detection_stdout((head+'\n'+json.dumps(final)).encode())

    def test_future_progress_uses_stderr_before_acquisition(self):
        from weak_early_beta.new_a import run, operational_admission
        class StopBeforeAcquire(Exception):pass
        out,err=io.StringIO(),io.StringIO()
        args=SimpleNamespace(new_a_isolated=False,as_of='2026-12-30')
        with (patch.object(run,'verify_bootstrap',return_value=({}, {'calendar':Path('fixture')})),
              patch.object(run,'verify_code_contract'),patch.object(run,'require_activation'),
              patch.object(operational_admission,'source_context'),
              patch.object(run,'verified_calendar',return_value=['2026-12-30','2027-01-04']),
              patch.object(run,'prepare_next_year',return_value={'status':'READY_ACCEPTED','year':2027}),
              patch.object(run,'require_next_session',side_effect=StopBeforeAcquire),
              redirect_stdout(out),redirect_stderr(err),self.assertRaises(StopBeforeAcquire)):
            run.command_daily(args,root=Path.cwd()/'synthetic-new-a-private')
        self.assertEqual(out.getvalue(),'')
        self.assertEqual(json.loads(err.getvalue()), {'calendarPreparation':{
            'status':'READY_ACCEPTED','date':'2026-12-30','year':2027}})


class OriginEnvelopeTests(unittest.TestCase):
    def fixture(self, cls):
        f=cls();f.setUp();self.addCleanup(f.doCleanups);return f

    def test_unpublished_envelope_pins_original_bytes_and_keeps_detect_guards(self):
        from tests.test_new_a_fundamental_unpublished_origin import UnpublishedOriginTests
        f=self.fixture(UnpublishedOriginTests)
        p=f.archive.parent/'detect-1.stdout';r=read(p);p.write_bytes(enveloped(r))
        before=file_sha(p);result=f.validate()
        self.assertEqual(result['files'][str(p)],before)
        self.assertEqual(file_sha(p),before)
        r['source_sha256']='0'*64;p.write_bytes(enveloped(r))
        with self.assertRaisesRegex(ValueError,'scheduled detection differs'):f.validate()

    def test_mixed_envelope_preserves_full_original_provenance(self):
        from tests.test_new_a_fundamental_mixed_origin import MixedOriginTests
        f=self.fixture(MixedOriginTests)
        p=Path(f.origin['artifacts']['detect-1.stdout']['path']);p.write_bytes(enveloped(read(p)))
        f.origin['artifacts']['detect-1.stdout']=f.ref(p);f.save()
        self.assertEqual(f.validate()['kind'],'SCHEDULED_NORMAL_PUBLICATION_COMPLETION')

    def test_published_waiting_envelope_remains_waiting_not_success(self):
        from tests.test_new_a_fundamental_mixed_origin import MixedOriginTests
        from weak_early_beta.new_a import fundamental_backlog as backlog
        f=self.fixture(MixedOriginTests);f.waiting()
        p=f.fixture.origin.parent/'detect-1.stdout';p.write_bytes(enveloped(read(p)))
        result=backlog.validate_origin(f.repo,f.runtime,f.ctx,f.fixture.origin,file_sha(f.fixture.origin))
        self.assertEqual(result['kind'],'ARCHIVED_PUBLISHED_WAITING_FUNDAMENTALS')
        self.assertFalse(read(f.fixture.origin)['ok'])

    def test_failed_publication_envelope_keeps_its_independent_artifact_pin(self):
        from tests.test_new_a_fundamental_publication_origin import OriginFixture
        f=self.fixture(OriginFixture)
        p=Path(f.value['artifacts']['detect-1.stdout']['path']);p.write_bytes(enveloped(read(p)))
        f.value['artifacts']['detect-1.stdout']=f.ref(p)
        self.assertEqual(f.validate()['kind'],'FAILED_PUBLICATION_DATA_HELD_NO_NOTICE')

    def test_new_recovery_authority_keeps_original_source_preflight(self):
        from tests.test_new_a_fundamental_unpublished_origin import UnpublishedOriginTests
        from weak_early_beta.new_a import fundamental_backlog as backlog
        f=self.fixture(UnpublishedOriginTests);f.recovery_inputs()
        p=f.archive.parent/'detect-1.stdout';p.write_bytes(enveloped(read(p)))
        old=file_sha(f.archive)
        primary={'ready':{'as_of':'2026-11-17'},'owner_active_sha256':'a'*64,
                 'member':{'digest':'f'*64},'member_policy':{'mode':'enabled'}}
        with (patch.object(backlog,'_authority',return_value='a'*40),
              patch.object(backlog,'_clean_head'),patch.object(backlog,'_primary',return_value=primary)):
            prepared=backlog.begin(f.repo,f.runtime,f.claim_path,
                arbitration_sha256=file_sha(f.runtime/'task-entry.lock'))
        lease=read(prepared['admittedLeaseFile'])
        self.assertEqual(lease['source_commit'],'a'*40)
        self.assertEqual(file_sha(f.archive),old)
        self.assertEqual(read(f.archive)['startCommit'],'e'*40)


if __name__=='__main__':unittest.main()
