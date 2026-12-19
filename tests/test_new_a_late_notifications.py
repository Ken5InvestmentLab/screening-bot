"""Isolated retained-origin fixtures; no provider, sender or publication calls."""
import copy
from contextlib import ExitStack, contextmanager
import datetime as dt
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock

from weak_early_beta.new_a import late_notifications as late
from weak_early_beta.new_a.files import atomic_write, digest, file_sha, private_root, read


class LateNotificationOrigins(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.repo = Path(self.temp.name).resolve()
        self.root = private_root(self.repo)
        self.runtime = self.repo/'.cache/weak_early_beta/daily_runtime'
        self.runtime.mkdir(parents=True)
        self.now = dt.datetime(2026, 12, 18, 16, tzinfo=dt.timezone.utc)
        self.build('2026-12-18')

    def build(self, date):
        self.date = date
        self.started = date+'T08:04:46.671Z'
        self.snapshot = {'schema':'NEW_A_DAILY_SNAPSHOT_V1','as_of':date,'strategy':'A_BASE',
            'observation_kind':'LIVE_OBSERVATION','data_status':'COMPLETED',
            'observed_at':date+'T08:45:00+00:00','source_sha256':'a'*64, 'events':[], 'new_live_signals':0}
        self.snapshot['payload_sha256'] = digest(self.snapshot)
        self.path = self.root/'runs'/date/('a'*64)/'live/snapshot.json'
        atomic_write(self.path, self.snapshot)
        self.run = {'identity':'NEW_A_CLOUD_DAILY_V1','strategy':'A_BASE','latest_session':date,
            'detection_executed':True,'dry_run':False,'same_run_replay':False,
            'snapshot_file':str(self.path),'snapshot_sha256':self.snapshot['payload_sha256'],
            'source_sha256':'a'*64,'source_version':'b'*64}
        self.pub = {'schema':'NEW_A_PRIVATE_PUBLICATION_RECEIPT_V1','as_of':date,
            'snapshot_sha256':self.snapshot['payload_sha256'],'source_version':'b'*64,
            'dataset_id':'a-retained','revision':40,'published':True,'active_readback_verified':True,
            'existing_owner_gate_verified':True,'local_d1_emulation':False}
        self.original = {'identity':'WEAK_EARLY_CLOUD_DAILY_V1','date':date,'latestSession':date,
            'businessDay':True,'ok':False,'status':'WAITING_FOR_FUNDAMENTALS','startedAt':self.started,
            'completedAt':date+'T09:30:00+00:00','new_a':{'entry':late.ENTRY,'strategy':'A_BASE',
                'snapshot_sha256':self.snapshot['payload_sha256']}}
        self.archive = self.runtime/('daily-'+self.started.replace(':','-').replace('.','-'))/'result.json'
        atomic_write(self.archive,self.original)
        atomic_write(self.runtime/'daily-latest.json',self.original)
        atomic_write(self.repo/'.cache/weak_early_beta/daily-runner.config.json',
                     {'repoPath':str(self.repo),'runtimeDir':str(self.runtime),'nodePath':'SYNTHETIC-NO-PROVIDER'})
        self.save()

    def save(self):
        atomic_write(self.root/'latest-run.json',self.run)
        atomic_write(self.root/'latest-publication.json',self.pub)

    def context(self, date=None):
        with patch.object(late, '_now', return_value=self.now):
            return late.late_context(self.root,date or self.date,self.run,self.snapshot,self.pub)

    def held(self, status='PUBLICATION_COMPLETE_NOTIFICATION_DATE_HELD'):
        terminal={'identity':'NEW_A_UNPUBLISHED_FUNDAMENTAL_DELIVERY_V1','date':self.date,
            'status':status,'ok':status=='COMPLETE','detectionExecuted':False,'productionPublished':True,
            'analysisComplete':True,'notificationDeferred':status!='COMPLETE',
            'origin_file':str(self.archive),'origin_sha256':file_sha(self.archive),
            'originalDailyStartedAt':self.started,'new_a':{**self.original['new_a'],
                'owner_publication_verified':True,'source_version':self.pub['source_version'],
                'dataset_id':self.pub['dataset_id']}}
        atomic_write(self.runtime/'daily-latest.json',terminal)
        return terminal

    def test_actual_retained_daily_is_generic_and_has_no_write_side_effects(self):
        for day in ('2026-12-18','2026-11-30'):
            self.build(day)
            pins={path:file_sha(path) for path in self.repo.rglob('*.json')}
            context=self.context()
            self.assertEqual(context,{'mode':'LATE_PUBLISHED_DAY','target_date':day,
                'delivery_started_at':self.now.isoformat(),'observed_at':self.snapshot['observed_at'],
                'snapshot_sha256':self.snapshot['payload_sha256'],'origin_sha256':file_sha(self.archive)})
            self.assertEqual(pins,{path:file_sha(path) for path in self.repo.rglob('*.json')})

    def test_saved_held_and_complete_continuations_use_the_original_archive(self):
        for status in ('PUBLICATION_COMPLETE_NOTIFICATION_DATE_HELD','COMPLETE'):
            self.held(status)
            self.assertEqual(self.context()['origin_sha256'],file_sha(self.archive))
        terminal=self.held('COMPLETE')
        terminal['identity']='NEW_A_LATE_NOTIFICATION_DELIVERY_V1'
        atomic_write(self.runtime/'daily-latest.json',terminal)
        self.assertEqual(self.context()['origin_sha256'],file_sha(self.archive))

    def test_actual_running_owner_can_cross_midnight_at_notification_stage_only(self):
        self.original.pop('completedAt')
        self.original['stage']='notification'
        self.original['new_a']['owner_publication_verified']=True
        atomic_write(self.archive,self.original)
        atomic_write(self.runtime/'daily-latest.json',self.original)
        (self.runtime/'daily.lock').write_text(self.started,encoding='utf8')
        self.assertEqual(self.context()['target_date'],self.date)
        for change in ('other-owner','absent'):
            if change=='absent':(self.runtime/'daily.lock').unlink()
            else:(self.runtime/'daily.lock').write_text(change,encoding='utf8')
            with self.assertRaises((ValueError,OSError)):self.context()
        (self.runtime/'daily.lock').write_text(self.started,encoding='utf8')
        self.original['stage']='detection'
        atomic_write(self.archive,self.original)
        atomic_write(self.runtime/'daily-latest.json',self.original)
        with self.assertRaises(ValueError):self.context()

    def test_today_future_or_noncanonical_dates_never_admit_late_delivery(self):
        for date in ('2026-12-19','2026-12-20','20261218','2026-02-30'):
            with self.subTest(date=date), self.assertRaises(ValueError):self.context(date)

    def test_historical_replay_dry_run_and_legacy_delayed_detection_are_rejected(self):
        for key,value in (('dry_run',True),('same_run_replay',True),('detection_executed',False),
                          ('identity','DRY_RUN'),('delayed_recovery',{})):
            old=copy.deepcopy(self.run)
            self.run[key]=value;self.save()
            with self.subTest(key=key),self.assertRaises(ValueError):self.context()
            self.run=old;self.save()
        self.snapshot['observation_kind']='DELAYED_SCHEDULED_OBSERVATION'
        with self.assertRaises(ValueError):self.context()

    def test_snapshot_byte_or_payload_tampering_is_rejected(self):
        atomic_write(self.path,{**self.snapshot,'events':[{'changed':True}]})
        with self.assertRaises(ValueError):self.context()
        atomic_write(self.path,self.snapshot)
        self.snapshot['source_sha256']='c'*64
        with self.assertRaises(ValueError):self.context()

    def test_snapshot_path_cannot_point_outside_the_retained_original(self):
        outside=self.repo/'different-snapshot.json'
        atomic_write(outside,self.snapshot)
        self.run['snapshot_file']=str(outside);self.save()
        with self.assertRaises(ValueError):self.context()

    def test_producer_and_publication_must_remain_current_and_identical(self):
        atomic_write(self.root/'latest-run.json',{**self.run,'source_version':'c'*64})
        with self.assertRaises(ValueError):self.context()
        self.save()
        for key,value in (('source_version','c'*64),('as_of','2026-12-17'),
                          ('active_readback_verified',False),('local_d1_emulation',True),
                          ('operational_admission',{})):
            old=copy.deepcopy(self.pub)
            self.pub[key]=value;self.save()
            with self.subTest(key=key),self.assertRaises(ValueError):self.context()
            self.pub=old;self.save()

    def test_original_archive_and_current_daily_must_match_exact_bytes(self):
        self.archive.write_bytes(self.archive.read_bytes()+b'\n')
        with self.assertRaises(ValueError):self.context()
        self.build(self.date)
        self.held()
        self.archive.write_bytes(self.archive.read_bytes()+b'\n')
        with self.assertRaises(ValueError):self.context()

    def test_changed_origin_identity_or_stale_terminal_is_rejected(self):
        for key,value in (('date','2026-12-17'),('productionPublished',False),('detectionExecuted',True),
                          ('status','RECONCILE_RETAINED_STAGES'),('originalDailyStartedAt','2026-12-17T08:00:00Z')):
            terminal=self.held();terminal[key]=value
            atomic_write(self.runtime/'daily-latest.json',terminal)
            with self.subTest(key=key),self.assertRaises(ValueError):self.context()

    def test_unrelated_origin_path_or_unconfirmed_selected_generation_is_rejected(self):
        terminal=self.held()
        unrelated=self.runtime/'other/result.json'
        atomic_write(unrelated,self.original)
        terminal['origin_file']=str(unrelated)
        atomic_write(self.runtime/'daily-latest.json',terminal)
        with self.assertRaises(ValueError):self.context()
        terminal=self.held();terminal['new_a']['dataset_id']='other'
        atomic_write(self.runtime/'daily-latest.json',terminal)
        with self.assertRaises(ValueError):self.context()

    def test_future_observation_or_incomplete_original_is_rejected(self):
        self.original['completedAt']='2026-12-20T09:30:00Z'
        atomic_write(self.archive,self.original)
        atomic_write(self.runtime/'daily-latest.json',self.original)
        with self.assertRaises(ValueError):self.context()


class LateReleaseReadback(unittest.TestCase):
    def setUp(self):
        self.f=LateNotificationOrigins(methodName='runTest')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.root=self.f.root
        self.release={'source_commit':'c'*40,'version_id':'version'}
        self.live={**self.release,'deployment_id':'deployment','live_traffic_percent':100,
                   'deployment_succeeded':True,'active_owner_sha256':'owner'}
        self.current=({'dataset_id':'dataset','revision':40,'source_version':'b'*64,'manifest_sha256':'e'*64},
                      {'schema':'A_BROWSER_PRIVATE_INPUT_V1','audience':'EXISTING_CLOUD_OWNER_ONLY',
                       'strategy':'A_BASE','source_version':'b'*64,'as_of':self.f.date,
                       'daily_snapshot_sha256':self.f.snapshot['payload_sha256'],'quotes':[],
                       'collections':{k:[] for k in ('episodes','intents','watches','presentation','current_daily')}},'owner')
        bundle=self.f.path.parent/'bundle'
        bundle.mkdir()
        self.f.run['bundle_directory']=str(bundle)
        self.f.pub.update({**self.current[0],'same_dataset_replay':False})
        self.f.save()
        from weak_early_beta.new_a.member_publication import ready_identity
        self.ready=ready_identity(*self.current[:2])
        import json
        self.marker={'identity':json.dumps(self.ready),'digest':'d'*64}
        self.policy={'mode':'enabled','source_commit':self.release['source_commit'],'worker_version_id':'version'}
        self.receipt={'schema':'NEW_A_MEMBER_PUBLICATION_V1','worker_version_id':'version',
                      'published':True,'active_readback_verified':True,'source':self.ready,'projection_sha256':'d'*64}
        atomic_write(self.root/'latest-member-publication.json',self.receipt)

    @contextmanager
    def network(self, *, owner_rows=None, policies=None, releases=None):
        from weak_early_beta.new_a import member_publication as mp, member_rollout as mr
        from weak_early_beta.new_a import cloud_worker_release_readback as worker, operational_admission as admission
        from weak_early_beta.new_a import publisher
        with ExitStack() as stack:
            stack.enter_context(patch.object(mp,'_verified_release',side_effect=releases or [self.release,self.release]))
            live=stack.enter_context(patch.object(worker,'read_active_production_release',return_value=self.live))
            db=stack.enter_context(patch.object(publisher,'WranglerD1',side_effect=lambda *a,**k:Mock()))
            sequence=owner_rows or [self.current,self.current]
            stack.enter_context(patch.object(mp,'read_active_metadata',return_value=sequence[0]))
            stack.enter_context(patch.object(admission,'read_active_metadata',side_effect=sequence[1:]))
            stack.enter_context(patch.object(mp,'read_member_marker',return_value=self.marker))
            stack.enter_context(patch.object(mr,'_policy',side_effect=policies or [self.policy,self.policy]))
            yield live,db

    def test_actual_boundaries_require_live_provider_and_both_first_primary_readers(self):
        with self.network() as (live,db):
            result=late.verify_late_release(self.root)
        live.assert_called_once_with(self.f.repo,self.release,unpublished_recovery=True)
        self.assertEqual(len(db.call_args_list),2)
        self.assertTrue(all(call.kwargs['require_primary'] is True for call in db.call_args_list))
        self.assertEqual(result['worker_version_id'],'version')

    def test_disabled_old_policy_or_unbound_member_receipt_rejects(self):
        for key,value in (('mode','off'),('source_commit','e'*40),('worker_version_id','old')):
            old=copy.deepcopy(self.policy);self.policy[key]=value
            with self.network(),self.subTest(key=key),self.assertRaises(ValueError):late.verify_late_release(self.root)
            self.policy=old
        self.receipt['worker_version_id']='old'
        atomic_write(self.root/'latest-member-publication.json',self.receipt)
        with self.network(),self.assertRaises(ValueError):late.verify_late_release(self.root)

    def test_changed_owner_policy_release_or_provider_rejects(self):
        changed=(*self.current[:2],'changed')
        with self.network(owner_rows=[self.current,changed]),self.assertRaises(ValueError):late.verify_late_release(self.root)
        with self.network(policies=[self.policy,{**self.policy,'mode':'off'}]),self.assertRaises(ValueError):late.verify_late_release(self.root)
        with self.network(releases=[self.release,{**self.release,'version_id':'old'}]),self.assertRaises(ValueError):late.verify_late_release(self.root)
        self.live['version_id']='old'
        with self.network(),self.assertRaises(ValueError):late.verify_late_release(self.root)

    def test_zero_signal_target_still_requires_remote_generation_to_match_local_publication(self):
        self.assertEqual(self.f.snapshot['new_live_signals'],0)
        for key,value in (('as_of','2026-12-17'),('dataset_id','old'),('revision',39),
                          ('source_version','c'*64),('snapshot_sha256','d'*64),('manifest_sha256','f'*64)):
            old=copy.deepcopy(self.f.pub)
            self.f.pub[key]=value;self.f.save()
            with self.subTest(key=key),self.network(),self.assertRaises(ValueError):late.verify_late_release(self.root)
            self.f.pub=old;self.f.save()


if __name__=='__main__':unittest.main()
