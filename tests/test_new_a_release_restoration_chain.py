"""Synthetic normal core4 originals; no provider, owner, CI or live DB calls."""
import copy
import datetime as dt
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from weak_early_beta.new_a import continuing_acceptance as ca
from weak_early_beta.new_a import member_ordinary_acceptance as ordinary
from weak_early_beta.new_a import member_release_continuity as continuity
from weak_early_beta.new_a import release_maintenance as normal
from weak_early_beta.new_a import release_restoration_chain as chain
from weak_early_beta.new_a.files import digest, private_root, read


def fixture(repo, count=2, *, historical=None, baseline=None, acceptance=None, start=None):
    """Write only a synthetic fixture's canonical normal receipts and provider originals."""
    start = start or dt.datetime(2026, 1, 1, 1, tzinfo=dt.timezone.utc)
    historical = copy.deepcopy(historical or dict(source_commit='a'*40,
        version_id='00000000-0000-4000-8000-000000000001',
        deployment_id='00000000-0000-4000-9000-000000000001',
        build_input_sha256='c'*64, policy_sha256='d'*64, ci_run_id=1,
        tag='cloud-deploy-restoration-fixture', target={'synthetic_fixture': True},
        active_owner_sha256='e'*64, deployed_at=(start-dt.timedelta(minutes=1)).isoformat()))
    baseline = baseline or dict(source_commit=historical['source_commit'], activation_sha256='f'*64)
    acceptance = acceptance or dict(id='1'*64, sha256='2'*64)
    pair = {key: historical[key] for key in chain.DEPLOYMENT}
    pair.update(activation_sha256=baseline['activation_sha256'], acceptance_sha256=acceptance['sha256'])
    references=[]
    for index in range(count):
        at=start+dt.timedelta(seconds=index*10)
        intent=dict(schema='NEW_A_RELEASE_MAINTENANCE_INTENT_V1',scope=normal._SCOPE,
            repository=str(repo),candidate_source='b'*40,old=copy.deepcopy(pair),
            not_after=(at+dt.timedelta(minutes=10)).isoformat())
        operation=digest(intent)
        admitted=dict(schema='NEW_A_RELEASE_MAINTENANCE_ADMISSION_V1',operation_sha256=operation,
            candidate_source=intent['candidate_source'],not_after=intent['not_after'],
            admitted_at=at.isoformat(),provider_sha256='3'*64)
        pair={**pair,'deployment_id':f'00000000-0000-4000-9000-{index+200:012d}'}
        terminal=dict(schema='NEW_A_RELEASE_MAINTENANCE_TERMINAL_V1',operation_sha256=operation,
            outcome='old-restored',pair=copy.deepcopy(pair),terminal_proof_sha256='4'*64,
            provider_before_sha256='5'*64,provider_after_sha256='6'*64)
        raw_terminal=json.dumps(terminal,ensure_ascii=False,indent=2).encode()
        released=dict(schema='NEW_A_RELEASE_MAINTENANCE_RELEASED_V1',operation_sha256=operation,
            outcome='old-restored',starts=0,terminal_sha256=hashlib.sha256(raw_terminal).hexdigest())
        folder=private_root(repo)/'release-maintenance'/operation
        folder.mkdir(parents=True)
        for key,value in [('intent',intent),('admitted',admitted),('released',released)]:
            (folder/(key+'.json')).write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf8')
        (folder/'terminal.json').write_bytes(raw_terminal)
        provider={**historical,'deployment_id':pair['deployment_id'],
            'schema':'NEW_A_HOST_VERIFIED_DEPLOYMENT_V1','deployment_succeeded':True,
            'synthetic':False,'platform_signature_claimed':False,'live_traffic_percent':100,
            'normal_origin':ordinary.ORIGIN,'raw_receipt_sha256':digest(['provider',index]),
            'deployed_at':(at+dt.timedelta(seconds=1)).isoformat(),
            'observed_at':(at+dt.timedelta(seconds=2)).isoformat()}
        path=repo/f'original-provider-{index}.json'
        path.write_text(json.dumps(provider,ensure_ascii=False,indent=2),encoding='utf8')
        references.append(dict(normal_release=dict(operation_sha256=operation,
            released_sha256=hashlib.sha256((folder/'released.json').read_bytes()).hexdigest()),
            restored_provider=dict(path=str(path),sha256=hashlib.sha256(path.read_bytes()).hexdigest())))
    ref=dict(schema=chain.SCHEMA,restorations=references)
    return ref,historical,baseline,acceptance


class RestorationChainTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='normal-restoration-fixture-')
        self.addCleanup(self.temp.cleanup);self.repo=Path(self.temp.name).resolve()
        self.ref,self.history,self.baseline,self.acceptance=fixture(self.repo)
        self.when=dt.datetime(2026,1,1,2,tzinfo=dt.timezone.utc)
    def verify(self,evidence=None,history=None):
        return chain.verify_chain(evidence or chain.read_chain(self.repo,self.ref),baseline=self.baseline,
            prior_acceptance=self.acceptance,historical_deployment=history or self.history,as_of=self.when)
    def test_real_live_core_reader_and_offline_verifier_keep_original_bytes(self):
        raw=chain.read_chain(self.repo,self.ref);saved=copy.deepcopy(raw)
        verified=self.verify(raw)
        self.assertEqual(verified.hop_count,2);self.assertEqual(verified.historical_pair['deployment_id'],self.history['deployment_id'])
        self.assertNotEqual(verified.current_pair['deployment_id'],self.history['deployment_id'])
        self.assertEqual(chain.checked_chain(verified,historical_deployment=self.history,as_of=self.when).evidence,raw)
        self.assertEqual(raw,saved)
        # Archived bytes still verify after live originals have gone; no new live scan is claimed.
        for row in self.ref['restorations']:
            Path(row['restored_provider']['path']).unlink()
        self.assertEqual(self.verify(raw).evidence,saved)
        with self.assertRaises((ValueError,FileNotFoundError)):chain.read_chain(self.repo,self.ref)
    def test_one_and_three_hops_are_supported_zero_is_not_a_restoration(self):
        for count in (1,3):
            with tempfile.TemporaryDirectory(prefix='normal-restoration-size-') as folder:
                ref,h,b,a=fixture(Path(folder).resolve(),count)
                result=chain.verify_chain(chain.read_chain(Path(folder),ref),baseline=b,prior_acceptance=a,
                    historical_deployment=h,as_of=self.when)
                self.assertEqual(result.hop_count,count)
        with self.assertRaises(ValueError):chain.read_chain(self.repo,dict(schema=chain.SCHEMA,restorations=[]))
    def test_omitted_root_reordered_duplicate_and_broken_bytes_are_rejected(self):
        for rows in (self.ref['restorations'][1:],list(reversed(self.ref['restorations'])),[self.ref['restorations'][0]]*2):
            with self.subTest(rows=rows),self.assertRaises(ValueError):
                self.verify(chain.read_chain(self.repo,dict(schema=chain.SCHEMA,restorations=rows)))
        raw=chain.read_chain(self.repo,self.ref)
        for field in ('intent','admitted','terminal','released'):
            changed=copy.deepcopy(raw);changed['hops'][0]['normal_release']['receipts'][field]+=' '
            # Intent/admitted whitespace can retain semantic digest; original-byte SHA protection of
            # terminal/released and semantic validation remain normal core's existing contract.
            if field in ('terminal','released'):
                with self.subTest(field=field),self.assertRaises(ValueError):self.verify(changed)
        changed=copy.deepcopy(raw);changed['hops'][0]['restored_provider_raw']+=' '
        with self.assertRaises(ValueError):self.verify(changed)
    def test_root_scope_and_actual_metadata_cannot_be_replaced(self):
        raw=chain.read_chain(self.repo,self.ref)
        for key in chain.DEPLOYMENT:
            changed=copy.deepcopy(self.history);changed[key]='unknown'
            with self.subTest(key=key),self.assertRaises((ValueError,TypeError)):self.verify(raw,changed)
        for key in ('activation_sha256','source_commit'):
            b={**self.baseline,key:'0'*64}
            with self.subTest(key=key),self.assertRaises(ValueError):chain.verify_chain(raw,baseline=b,
                prior_acceptance=self.acceptance,historical_deployment=self.history,as_of=self.when)
        with self.assertRaises(ValueError):chain.verify_chain(raw,baseline=self.baseline,
            prior_acceptance={**self.acceptance,'sha256':'0'*64},historical_deployment=self.history,as_of=self.when)
        with self.assertRaises(ValueError):chain.checked_chain({'verified':True},historical_deployment=self.history,as_of=self.when)
    def test_private_verified_value_cannot_be_mutated_or_used_for_other_archive(self):
        verified=self.verify();verified._payload['current_pair']['deployment_id']='unknown'
        with self.assertRaises(ValueError):chain.checked_chain(verified,historical_deployment=self.history,as_of=self.when)
        with self.assertRaises(ValueError):chain.VerifiedRestorationChain({},object())
    def test_normal_recovery_after_original_expiry_is_a_fact_not_new_authority(self):
        raw=chain.read_chain(self.repo,{**self.ref,'restorations':self.ref['restorations'][:1]})
        provider=json.loads(raw['hops'][0]['restored_provider_raw'])
        provider.update(deployed_at='2026-01-01T01:11:00+00:00',observed_at='2026-01-01T01:12:00+00:00')
        encoded=json.dumps(provider,indent=2);raw['hops'][0]['restored_provider_raw']=encoded
        raw['reference']['restorations'][0]['restored_provider']['sha256']=hashlib.sha256(encoded.encode()).hexdigest()
        self.assertEqual(self.verify(raw).hop_count,1)
        with self.assertRaises(ValueError):chain.verify_chain(raw,baseline=self.baseline,prior_acceptance=self.acceptance,
            historical_deployment=self.history,as_of=dt.datetime(2026,1,1,1,10,tzinfo=dt.timezone.utc))
    def test_provider_semantics_are_checked_even_if_caller_rehashes_json(self):
        original=chain.read_chain(self.repo,self.ref)
        for key,value in [('normal_origin','https://example.invalid'),('synthetic',True),('live_traffic_percent',0),
                          ('deployment_succeeded',False),('source_commit','0'*40),('active_owner_sha256','0'*64)]:
            raw=copy.deepcopy(original);p=json.loads(raw['hops'][0]['restored_provider_raw']);p[key]=value
            encoded=json.dumps(p,indent=2);raw['hops'][0]['restored_provider_raw']=encoded
            raw['reference']['restorations'][0]['restored_provider']['sha256']=hashlib.sha256(encoded.encode()).hexdigest()
            with self.subTest(key=key),self.assertRaises(ValueError):self.verify(raw)
    def test_new_scope_is_explicit_and_legacy_predecessor_mapping_unchanged(self):
        review=dict(schema=ordinary.RESTORED_NOTICE_REVIEW_SCHEMA,restored_continuity=True,
            restoration_chain_required=True,restoration_chain_schema=chain.SCHEMA)
        self.assertEqual(ordinary.MEMBER_SUCCESSORS[ordinary.MARKET_CALENDAR_REVIEW_SCHEMA],ordinary.INTERNAL_CONTINUITY_REVIEW_SCHEMA)
        self.assertEqual(ordinary._successor_review_schema(ordinary.INTERNAL_CONTINUITY_REVIEW_SCHEMA,review,self.ref),review['schema'])
        for expected,ref in ((ordinary.NOTICE_REVIEW_SCHEMA,self.ref),(ordinary.INTERNAL_CONTINUITY_REVIEW_SCHEMA,None)):
            with self.assertRaises(ValueError):ordinary._successor_review_schema(expected,review,ref)
        with self.assertRaises(ValueError):ordinary._successor_review_schema(ordinary.NOTICE_REVIEW_SCHEMA,
            dict(schema=ordinary.NOTICE_REVIEW_SCHEMA),self.ref)


class RestoredContinuityBoundaryTests(unittest.TestCase):
    def setUp(self):
        from tests.test_new_a_member_ordinary_acceptance import NotificationConcurrentAcceptanceTests
        self.f=NotificationConcurrentAcceptanceTests();self.f.setUp();f=self.f
        self.enterContext(patch.object(ca,'now',return_value=f.when))
        self.temp=tempfile.TemporaryDirectory(prefix='restored-continuity-boundary-');self.addCleanup(self.temp.cleanup)
        repo=Path(self.temp.name).resolve()
        self.history={**f.f.old,**{k:f.deployment[k] for k in ('target','active_owner_sha256','ci_run_id','tag','policy_sha256')},
            'deployed_at':(f.when-dt.timedelta(minutes=3)).isoformat()}
        ref,h,b,a=fixture(repo,historical=self.history,start=f.when-dt.timedelta(minutes=2))
        self.chain=chain.verify_chain(chain.read_chain(repo,ref),baseline=b,prior_acceptance=a,
            historical_deployment=h,as_of=f.when)
        f.f.review.update(schema=ordinary.RESTORED_NOTICE_REVIEW_SCHEMA,restored_continuity=True,
            restoration_chain_required=True,restoration_chain_schema=chain.SCHEMA)
        f.proof.update(source_review_sha256=digest(f.f.review),restoration_chain_sha256=self.chain.evidence_sha256)
        f.proof['transition']['approved_review_sha256']=digest(f.f.review)
        f.incumbent.update(deployment_id=self.chain.current_pair['deployment_id'],
            observed_at=(f.when-dt.timedelta(seconds=30)).isoformat())
    def inspect(self,*,incumbent=None,proof=None,chain_value=None,live=True):
        f=self.f
        return continuity.checked_continuous_handover(proof or f.proof,continuity.BINDINGS['member_database_id'],
            f.deployment,(self.history,incumbent or f.incumbent),now_ms=f.f.now,live=live,source_review=f.f.review,
            restoration_chain=self.chain if chain_value is None else chain_value,as_of=f.when)
    def test_actual_endpoint_is_required_for_live_and_historical_boundary(self):
        for live in (True,False):self.assertEqual(self.inspect(live=live),self.f.f.policy)
        with self.assertRaises(ValueError):self.inspect(incumbent={**self.f.incumbent,'deployment_id':self.history['deployment_id']})
        with self.assertRaises(ValueError):self.inspect(proof={**self.f.proof,'restoration_chain_sha256':'0'*64})
        with self.assertRaises(ValueError):self.inspect(chain_value={})
    def test_partial_chain_cannot_hide_the_last_actual_incumbent(self):
        raw=self.chain.evidence;raw['hops']=raw['hops'][:1];raw['reference']['restorations']=raw['reference']['restorations'][:1]
        partial=chain.verify_chain(raw,baseline=self.chain._checked()['baseline'],
            prior_acceptance=self.chain._checked()['prior_acceptance'],historical_deployment=self.history,as_of=self.f.when)
        with self.assertRaises(ValueError):self.inspect(chain_value=partial,
            proof={**self.f.proof,'restoration_chain_sha256':partial.evidence_sha256})
    def test_legacy_restored_tuple_off_canary_and_unbound_contract_stay_rejected(self):
        f=self.f
        with self.assertRaises(ValueError):ordinary._normal_evidence(f.f.new['source_commit'],f.deployment['target'],
            continuity.BINDINGS['member_database_id'],f.f.ci,f.deployment,f.proof,f.when,live=True,
            handover=(self.history,f.incumbent),source_review_schema=ordinary.RESTORED_NOTICE_REVIEW_SCHEMA,
            exact_source_review=f.f.review,restored=('old',f.when),restoration_chain=self.chain)
        for mode in ('off','canary'):
            with self.assertRaises(ValueError):self.inspect(incumbent={**f.incumbent,'policy':{**f.f.policy,'mode':mode}})


class RestoredOrdinaryApplicationTests(unittest.TestCase):
    def test_real_prepare_apply_recursive_history_and_archived_originals(self):
        from tests.test_new_a_member_ordinary_acceptance import MemberOrdinaryAcceptanceTests
        from tests.test_new_a_member_release_continuity import ContinuityTests
        f=MemberOrdinaryAcceptanceTests();f.setUp();self.addCleanup(f.doCleanups)
        # Only the synthetic fixture's abbreviated source catalogue differs. The production
        # MARKET->INTERNAL mapping remains untouched and is separately asserted above.
        self.enterContext(patch.dict(ordinary.MEMBER_SUCCESSORS,
            {ordinary.INITIAL_REVIEW_SCHEMA:ordinary.INTERNAL_CONTINUITY_REVIEW_SCHEMA}))
        prior,audit=f.prepare_successor(ordinary.FUNDAMENTAL_POPUP_REVIEW_SCHEMA)
        history=read(audit)['deployment'];old_bytes=audit.read_bytes()
        ref,h,b,a=fixture(f.operating,historical=history,baseline=prior,acceptance=f.plan['prior_acceptance'],
                        start=f.now-dt.timedelta(seconds=50))
        f.plan['prior_release_restoration_chain']=ref
        verified=chain.verify_chain(chain.read_chain(f.operating,ref),baseline=b,prior_acceptance=a,
                                    historical_deployment=h,as_of=f.now)
        f.source_review.update(schema=ordinary.RESTORED_NOTICE_REVIEW_SCHEMA,member_audience='tiered',restored_continuity=True,restoration_chain_required=True,
            restoration_chain_schema=chain.SCHEMA,unchanged_auth_sha256='3'*64,transition_kind='reviewed_worker',
            member_database_id=continuity.BINDINGS['member_database_id'])
        f.plan['source_review']=copy.deepcopy(f.source_review)
        f.ci.update(schema=continuity.CI_SCHEMA,versions_upload=True,standard_wrangler_deploy=False,published=False,synthetic=False,
                    tag='cloud-deploy-continuity-restored-fixture')
        f.deployment['tag']=f.ci['tag']
        incumbent=f.plan['predecessor_member_policy']
        incumbent.update(deployment_id=verified.current_pair['deployment_id'],database_id=continuity.BINDINGS['member_database_id'])
        cf=ContinuityTests();cf.setUp()
        at=int((f.now-dt.timedelta(seconds=25)).timestamp()*1000)
        overlap=continuity.prepare(old={**history,'activation_sha256':prior['activation_sha256']},new=f.deployment,
            policy=incumbent['policy'],marker=cf.marker,source_review=f.source_review,
            owner_review={**cf.owner,'source_review_sha256':digest(f.source_review)},upload_ci=f.ci,
            unchanged_auth_sha256='3'*64,starts_at_ms=at,expires_at_ms=at+continuity.MAX_OPERATION_MS,
            watchdog_reader=lambda *_:True,now_ms=at,release_hold_not_after_ms=at+continuity.MAX_OPERATION_MS)
        f.policy=dict(schema=continuity.SCHEMA,database_id=continuity.BINDINGS['member_database_id'],primary=True,
            synthetic=False,platform_signature_claimed=False,raw_receipt_sha256='2'*64,watchdog_armed=True,
            transition=overlap['row'],marker=cf.marker,source_review_sha256=digest(f.source_review),
            owner_message_sha256='4'*64,unchanged_auth_sha256='3'*64,policy=incumbent['policy'],
            old_worker_verified=True,new_worker_verified=True,unchanged_authorization=True,notifications_sent=0,
            observed_at_ms=int(ca.timestamp(f.observed).timestamp()*1000),observed_at=f.observed,
            restoration_chain_sha256=verified.evidence_sha256)
        f.role_review.update(ordinary._review(f.plan,f.old,f.source_review,
            {k:f.deployment[k] for k in ordinary.DEPLOYMENT_KEYS},f.policy['policy'],None))
        ready=ordinary.prepare(f.operating,f.repo,f.plan,**f.readers())
        self.assertFalse(ready['apply_authorized'])
        issued=f.issue();result=f.apply(issued)
        self.assertEqual(audit.read_bytes(),old_bytes)
        # The real historical verifier reconstructs the archived chain without the old live originals.
        for row in ref['restorations']:
            Path(row['restored_provider']['path']).unlink()
        actual=ordinary.transition.ordinary_runtime_release(f.repo)
        self.assertEqual(actual['source_commit'],f.source)
        self.assertEqual(actual['activation_sha256'],result['after_sha256'])
        self.assertEqual(f.apply(issued)['same_operation_replay'],True)


if __name__ == '__main__':unittest.main()
