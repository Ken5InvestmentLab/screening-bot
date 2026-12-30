"""Synthetic isolated continuity contracts. No provider, credentials or live DB."""
import copy
import json
import sqlite3
from pathlib import Path
import unittest

from weak_early_beta.new_a import member_release_continuity as c
from weak_early_beta.new_a.files import digest


class ContinuityTests(unittest.TestCase):
    def setUp(self):
        self.now=1800000000000
        self.old=dict(source_commit='a'*40,version_id='00000000-0000-4000-8000-000000000001',
                      deployment_id='00000000-0000-4000-9000-000000000001',build_input_sha256='c'*64,activation_sha256='7'*64)
        self.new=dict(source_commit='b'*40,version_id='00000000-0000-4000-8000-000000000002',
                      deployment_id='00000000-0000-4000-9000-000000000002',build_input_sha256='d'*64)
        self.policy=dict(mode='enabled',revision=108,source_commit=self.old['source_commit'],worker_version_id=self.old['version_id'])
        self.marker=dict(identity=json.dumps(dict(status='READY',dataset_id='a-'+'e'*24,revision=48,
            as_of='2026-12-29',source_version='e'*64),separators=(',',':')),digest='f'*64)
        self.review=dict(schema=c.REVIEW_SCHEMA,accepted_owner_source=self.old['source_commit'],
            candidate_source=self.new['source_commit'],unchanged_auth_sha256='3'*64,transition_kind='reviewed_worker')
        self.owner=dict(schema='NEW_A_NATIVE_CONTINUITY_REVIEW_V1',current_owner_verified=True,
            same_creator_official_desktop=True,later_inputs_reviewed=True,withdrawn=False,
            source_review_sha256=digest(self.review),message_sha256='4'*64)
        self.ci=dict(schema=c.CI_SCHEMA,source_commit=self.new['source_commit'],worker='tentei-kyokuchi-cloud',
            workflow='weak-early-beta-report-deploy.yml',status='completed',conclusion='success',
            versions_upload=True,standard_wrangler_deploy=False,published=False,synthetic=False,run_id=1,
            tag='cloud-deploy-continuity-test',version_id=self.new['version_id'],
            build_input_sha256=self.new['build_input_sha256'],raw_log_sha256='5'*64)

    def plan(self,**kw):
        params=dict(old=self.old,new=self.new,policy=self.policy,marker=self.marker,source_review=self.review,
            owner_review=self.owner,upload_ci=self.ci,unchanged_auth_sha256='3'*64,starts_at_ms=self.now,
            expires_at_ms=self.now+c.MAX_OPERATION_MS,watchdog_reader=lambda *_:True,now_ms=self.now,
            release_hold_not_after_ms=self.now+c.MAX_OPERATION_MS)
        params.update(kw)
        return c.prepare(**params)

    def test_exact_reviewed_bootstrap_and_same_build_runner_have_separate_contracts(self):
        original=copy.deepcopy((self.old,self.new,self.policy,self.marker,self.review,self.owner,self.ci))
        plan=self.plan()
        self.assertEqual(plan['row']['transition_kind'],'reviewed_worker')
        self.assertEqual(plan['rollback_at_ms'],self.now+54*60_000)
        self.assertEqual(original,(self.old,self.new,self.policy,self.marker,self.review,self.owner,self.ci))
        self.new['build_input_sha256']=self.old['build_input_sha256']
        self.ci['build_input_sha256']=self.new['build_input_sha256']
        with self.assertRaisesRegex(ValueError,'interchanged'): self.plan()
        self.review['transition_kind']='runner_only';self.owner['source_review_sha256']=digest(self.review)
        self.assertEqual(self.plan()['row']['transition_kind'],'runner_only')

    def test_no_deadline_extension_missing_watchdog_or_reused_owner_review(self):
        for changes in ({'expires_at_ms':self.now+c.MAX_WINDOW_MS+1}, {'now_ms':self.now+60001},
                        {'watchdog_reader':lambda *_:False}, {'starts_at_ms':self.now+1}):
            with self.subTest(changes=changes),self.assertRaises(ValueError): self.plan(**changes)
        for field,value in [('withdrawn',True),('same_creator_official_desktop',False),
                            ('source_review_sha256','0'*64),('later_inputs_reviewed',False)]:
            owner={**self.owner,field:value}
            with self.subTest(field=field),self.assertRaises(ValueError):self.plan(owner_review=owner)

    def test_internal_scope_requires_the_new_direct_owner_review(self):
        self.review['schema']='NEW_A_MEMBER_INTERNAL_CONTINUITY_AND_DETECTION_OUTPUT_REVIEW_V1'
        with self.assertRaisesRegex(ValueError,'fresh verified owner'):self.plan()
        self.owner['source_review_sha256']=digest(self.review)
        self.assertEqual(self.plan()['row']['approved_review_sha256'],digest(self.review))
        self.review['schema']='UNREVIEWED_INTERNAL_COMPATIBILITY'
        self.owner['source_review_sha256']=digest(self.review)
        with self.assertRaisesRegex(ValueError,'source review'):self.plan()

    def test_old_off_canary_and_mismatched_bindings_never_authorize_overlap(self):
        plan=self.plan()
        for field,value in [('owner_database_id','wrong'),('member_database_id','wrong'),
            ('state_database_id','wrong'),('old_policy_revision',99),('new_build_sha256','9'*64),
            ('projection_digest','9'*64),('approved_review_sha256','9'*64)]:
            row={**plan['row'],field:value}
            with self.subTest(field=field),self.assertRaises(ValueError):
                c.validate_transition(row,policy=self.policy,old=self.old,new=self.new,marker=self.marker,
                    review_sha256=digest(self.review),approval_sha256='4'*64,auth_sha256='3'*64,now_ms=self.now)
        for mode in ['off','canary']:
            with self.subTest(mode=mode),self.assertRaises(ValueError):self.plan(policy={**self.policy,'mode':mode})

    def test_watchdog_restores_exact_predecessor_before_expiry_and_does_not_retry_unknowns(self):
        plan=self.plan();events=[]
        observed=dict(marker=self.marker,policy=self.policy,version_id=self.new['version_id'])
        provider=dict(version_id=self.new['version_id'],live_traffic_percent=100)
        runtime=dict(source_commit=self.new['source_commit'],activation_verified=True,activation_sha256='8'*64,
            remote_source_commit=self.new['source_commit'])
        def restore(old):
            events.append(old);provider['version_id']=old['version_id'];runtime.update(source_commit=old['source_commit'],
                activation_sha256=old['activation_sha256'],remote_source_commit=old['source_commit'])
        read=lambda:provider.copy()
        reserve=lambda *_:True
        self.assertEqual(c.watchdog_step(plan,observed=observed,now_ms=plan['rollback_at_ms']-1,
            restore_predecessor=restore,read_provider=read,reserve_rollback=reserve,read_runtime=lambda:runtime.copy()),'monitor')
        self.assertEqual(events,[])
        self.assertEqual(c.watchdog_step(plan,observed=observed,now_ms=plan['rollback_at_ms'],
            restore_predecessor=restore,read_provider=read,reserve_rollback=reserve,read_runtime=lambda:runtime.copy()),'rolled_back')
        self.assertEqual(events,[self.old])
        with self.assertRaisesRegex(ValueError,'unconfirmed'):
            c.watchdog_step(plan,observed=observed,now_ms=plan['rollback_at_ms'],restore_predecessor=restore,
                read_provider=lambda:dict(version_id=self.new['version_id'],live_traffic_percent=100),reserve_rollback=reserve,read_runtime=lambda:runtime.copy())
        self.assertEqual(len(events),2,'one attempt per invocation; host retains the attempt before calling')
        observed['policy']={**self.policy,'mode':'off'}
        with self.assertRaisesRegex(ValueError,'do not override'):
            c.watchdog_step(plan,observed=observed,now_ms=plan['rollback_at_ms'],restore_predecessor=restore,read_provider=read,reserve_rollback=reserve,read_runtime=lambda:runtime.copy())
        self.assertEqual(len(events),2)
        observed['policy']=self.policy
        with self.assertRaisesRegex(ValueError,'already attempted'):
            c.watchdog_step(plan,observed=observed,now_ms=plan['rollback_at_ms'],restore_predecessor=restore,
                read_provider=lambda:dict(version_id=self.new['version_id'],live_traffic_percent=100),reserve_rollback=lambda *_:False,read_runtime=lambda:runtime.copy())
        self.assertEqual(len(events),2)

    def test_finalized_requires_actual_new_provider_and_accepted_runtime(self):
        plan=self.plan();policy=dict(mode='enabled',revision=109,source_commit=self.new['source_commit'],worker_version_id=self.new['version_id'])
        observed=dict(marker=self.marker,policy=policy,version_id=self.new['version_id'])
        args=dict(observed=observed,now_ms=self.now,restore_predecessor=lambda _:self.fail('unexpected rollback'),
            reserve_rollback=lambda _:self.fail('unexpected reservation'),
            read_runtime=lambda:dict(source_commit=self.new['source_commit'],activation_verified=True,remote_source_commit=self.new['source_commit']))
        with self.assertRaisesRegex(ValueError,'policy alone'):
            c.watchdog_step(plan,**args,read_provider=lambda:dict(version_id=self.old['version_id'],live_traffic_percent=100))
        self.assertEqual(c.watchdog_step(plan,**args,read_provider=lambda:dict(version_id=self.new['version_id'],live_traffic_percent=100)),'finalized')

    def database(self):
        db=sqlite3.connect(':memory:',isolation_level=None);db.row_factory=sqlite3.Row;self.addCleanup(db.close)
        gate=Path(__file__).resolve().parents[1]/'weak-early-beta-gate'
        for name in ['0001_new_a_member_storage','0002_new_a_member_release_policy','0004_new_a_member_access_tiers',
                     '0009_new_a_member_runner_transition']:
            db.executescript((gate/'member-migrations'/(name+'.sql')).read_text(encoding='utf8'))
        db.execute('INSERT INTO new_a_member_release_policy VALUES(1,108,?,?,?,?,?,?)',
            ('enabled',self.old['source_commit'],self.old['version_id'],None,None,None))
        db.execute('INSERT INTO private_projection_manifest VALUES(?,?,?)',(self.marker['identity'],self.marker['digest'],'{}'))
        db.execute('INSERT INTO private_projection_ready VALUES(1,?,?)',(self.marker['identity'],self.marker['digest']))
        class Adapter:
            def query(self,sql,values=()):
                result=db.execute(sql,values)
                return [dict(row) for row in result.fetchall()] if result.description else []
        return db,Adapter()

    def test_exact_arm_and_cleanup_allow_the_next_same_build_calendar_change_without_off(self):
        db,member=self.database();plan=self.plan();arms=[];cleanups=[]
        def arm(plan):
            actual=dict(source_review=plan['source_review'],owner_review=plan['owner_review'],upload_ci=plan['upload_ci'],
                watchdog_armed=True,provider_version_id=plan['old']['version_id'],live_traffic_percent=100,
                policy=plan['policy'],marker=plan['marker'])
            return c.arm_transition(plan,member_db=member,fresh_reader=lambda:copy.deepcopy(actual),owner_is_current=lambda:True,
                reserve_arm=lambda value:False if value in arms else arms.append(value) is None,now_ms=self.now)
        arm(plan)
        self.assertEqual(member.query('SELECT mode,revision FROM new_a_member_release_policy'),[dict(mode='enabled',revision=108)])
        with self.assertRaisesRegex(ValueError,'already attempted'):arm(plan)
        db.execute('UPDATE new_a_member_release_policy SET revision=109,source_commit=?,worker_version_id=?',
            (self.new['source_commit'],self.new['version_id']))
        actual=dict(marker=self.marker,live_traffic_percent=100,version_id=self.new['version_id'],
            policy=dict(mode='enabled',revision=109,source_commit=self.new['source_commit'],worker_version_id=self.new['version_id']),
            runtime=dict(source_commit=self.new['source_commit'],activation_verified=True,activation_sha256='8'*64,
                remote_source_commit=self.new['source_commit']))
        result=c.cleanup_transition(plan,member_db=member,fresh_reader=lambda:copy.deepcopy(actual),owner_is_current=lambda:True,
            reserve_cleanup=lambda *args:cleanups.append(args) is None)
        self.assertEqual(result['outcome'],'finalized');self.assertEqual(len(cleanups),1)
        self.old={**self.new,'activation_sha256':'8'*64};self.new={**self.new,'source_commit':'c'*40,
            'version_id':'00000000-0000-4000-8000-000000000003'}
        self.policy=actual['policy'];self.review.update(accepted_owner_source=self.old['source_commit'],
            candidate_source=self.new['source_commit'],transition_kind='runner_only')
        self.owner['source_review_sha256']=digest(self.review)
        self.ci.update(source_commit=self.new['source_commit'],version_id=self.new['version_id'])
        second=self.plan();arm(second)
        self.assertEqual(member.query('SELECT transition_kind,old_policy_revision FROM new_a_member_runner_transition'),
            [dict(transition_kind='runner_only',old_policy_revision=109)])

    def test_rollback_cleanup_preserves_the_original_enabled_row_and_refuses_off(self):
        db,member=self.database();plan=self.plan()
        row=plan['row'];keys=tuple(row)
        member.query('INSERT INTO new_a_member_runner_transition ('+','.join(keys)+') VALUES ('+','.join('?' for _ in keys)+')',
            tuple(row[key] for key in keys))
        actual=dict(marker=self.marker,policy=self.policy,version_id=self.old['version_id'],live_traffic_percent=100,
            runtime=dict(source_commit=self.old['source_commit'],activation_sha256=self.old['activation_sha256'],
                activation_verified=True,remote_source_commit=self.old['source_commit']))
        off={**actual,'policy':{**self.policy,'mode':'off'}}
        with self.assertRaisesRegex(ValueError,'OFF/canary'):
            c.cleanup_transition(plan,member_db=member,fresh_reader=lambda:off,owner_is_current=lambda:True,reserve_cleanup=lambda *_:True)
        result=c.cleanup_transition(plan,member_db=member,fresh_reader=lambda:copy.deepcopy(actual),
            owner_is_current=lambda:True,reserve_cleanup=lambda *_:True)
        self.assertEqual(result['outcome'],'rolled_back')
        self.assertEqual(member.query('SELECT mode,revision,source_commit,worker_version_id FROM new_a_member_release_policy'),[self.policy])

    def test_continuous_proof_is_bound_to_actual_regenerated_review_and_original_primary(self):
        plan=self.plan()
        incumbent=dict(schema='NEW_A_HOST_MEMBER_POLICY_INCUMBENT_V1',database_id=c.BINDINGS['member_database_id'],
            primary=True,synthetic=False,platform_signature_claimed=False,source_commit=self.old['source_commit'],
            worker_version_id=self.old['version_id'],deployment_id=self.old['deployment_id'],raw_receipt_sha256='1'*64,policy=self.policy)
        proof=dict(schema=c.SCHEMA,database_id=c.BINDINGS['member_database_id'],primary=True,synthetic=False,
            platform_signature_claimed=False,raw_receipt_sha256='2'*64,watchdog_armed=True,transition=plan['row'],
            marker=self.marker,source_review_sha256=digest(self.review),owner_message_sha256='4'*64,
            unchanged_auth_sha256='3'*64,policy=self.policy,old_worker_verified=True,new_worker_verified=True,
            unchanged_authorization=True,notifications_sent=0,observed_at_ms=self.now)
        def check(proof=proof,review=self.review,live=True,now=None):
            return c.checked_continuous_handover(proof,c.BINDINGS['member_database_id'],self.new,
                (self.old,incumbent),now_ms=now or self.now,live=live,source_review=review)
        self.assertEqual(check(),self.policy)
        for key,value in [('source_review_sha256','9'*64),('watchdog_armed',False),('new_worker_verified',False),
                           ('notifications_sent',1)]:
            with self.subTest(key=key),self.assertRaises(ValueError):check({**proof,key:value})
        with self.assertRaises(ValueError):check(now=plan['row']['expires_at_ms'])
        self.assertEqual(check(live=False,now=plan['row']['expires_at_ms']+1),self.policy,'historical original remains verifiable')



    def test_notification_schema_keeps_identical_plan_and_fresh_ci_boundaries(self):
        self.review['schema']='NEW_A_MEMBER_NOTIFICATION_CONCURRENT_RELEASE_REVIEW_V1'
        self.owner['source_review_sha256']=digest(self.review)
        plan=self.plan();self.assertEqual(plan['row']['transition_kind'],'reviewed_worker')
        self.assertEqual(plan['source_review'],self.review)
        for changes in ({'published':True},{'standard_wrangler_deploy':True},{'versions_upload':False}):
            with self.subTest(changes=changes),self.assertRaises(ValueError):self.plan(upload_ci={**self.ci,**changes})
        with self.assertRaises(ValueError):self.plan(policy={**self.policy,'mode':'off'})
    def test_notification_schema_does_not_remove_original_schema_or_unknown_rejection(self):
        self.assertIn(c.REVIEW_SCHEMA,c.REVIEW_SCHEMAS)
        self.assertIn('NEW_A_MEMBER_INTERNAL_CONTINUITY_AND_DETECTION_OUTPUT_REVIEW_V1',c.REVIEW_SCHEMAS)
        self.review['schema']='UNREVIEWED_NOTIFICATION_SCHEMA';self.owner['source_review_sha256']=digest(self.review)
        with self.assertRaises(ValueError):self.plan()


if __name__=='__main__':unittest.main()
