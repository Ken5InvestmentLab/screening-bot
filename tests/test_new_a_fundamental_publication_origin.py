"""Isolated provenance fixtures only; no live DB, source, lease or account."""
import ast
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

TREE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TREE))
from weak_early_beta.new_a import fundamental_publication_origin as origin
from weak_early_beta.new_a.files import digest, encode


class OriginFixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.runtime = self.root / 'runtime'; self.output = self.root / 'output'
        self.output.mkdir(); self.private = self.root / 'private'; self.private.mkdir()
        self.archive = self.runtime / ('daily-' + origin.RUN.replace(':', '-').replace('.', '-'))
        self.archive.mkdir(parents=True)
        self.path = self.output / 'origin.json'
        claim_path = self.private / 'claim.json'
        self.claim = {'claimedCount': 6, 'analysisStartedAt': '2026-12-11T10:28:00Z',
                      'alerts': [{'symbolCode':str(1000+i)} for i in range(6)]}
        self.write(claim_path, self.claim)
        self.ctx = {'root':self.private, 'day':'2026-12-11','claim_path':claim_path,'claim':self.claim,
                    'snapshot_file':self.private/'snapshot.json','target':self.private/'target',
                    'snapshot':{'payload_sha256':origin.SNAPSHOT,'source_sha256':'a'*64}}
        # Synthetic provenance, explicitly isolated from the actual PC artifacts.
        self.failed = {
            'identity':'WEAK_EARLY_CLOUD_DAILY_V1','ok':False,
            'date':'2026-12-11','latestSession':'2026-12-11','startedAt':origin.RUN,
            'completedAt':'2026-12-11T12:16:59.570Z','stage':'private-data-publication',
            'error':'new-a-publish failed; inspect bounded local logs','selectorRows':6,
            'startCommit':origin.ORIGINAL_SOURCE,'businessDay':True,
            'new_a':{'strategy':'A_BASE','owner_publication_verified':False},
            'fundamental':{'status':'HELD','imported':0,'posted':0,'claimRetained':True},
            'approvedWorkerPreflight':{'sourceCommit':origin.ORIGINAL_SOURCE,
                'versionId':'synthetic-worker-version','buildInputSha256':'4'*64},
        }
        self.write(self.archive/'result.json', self.failed)
        failed_patch=patch.object(origin,'FAILED',self.sha(self.archive/'result.json'))
        failed_patch.start(); self.addCleanup(failed_patch.stop)
        self.host_script=b'# synthetic host script, never executed\n'
        host_patch=patch.object(origin,'HOST_SCRIPT',hashlib.sha256(self.host_script).hexdigest())
        host_patch.start(); self.addCleanup(host_patch.stop)
        self.reconcile_script=b'# synthetic read-only reconciliation, never executed\n'
        reconcile_patch=patch.object(origin,'RECONCILE_SCRIPT',hashlib.sha256(self.reconcile_script).hexdigest())
        reconcile_patch.start(); self.addCleanup(reconcile_patch.stop)
        preflight = self.failed['approvedWorkerPreflight']
        self.release = {'schema':'NEW_A_ORDINARY_RUNTIME_RELEASE_V1','source_commit':origin.ORIGINAL_SOURCE,
            'worker':'tentei-kyokuchi-cloud','database':'tentei-cloud-settings','version_id':preflight['versionId'],
            'build_input_sha256':preflight['buildInputSha256'],'activation_sha256':'1'*64,'policy_sha256':'2'*64,
            'ci_run_id':1,'tag':'cloud-deploy-synthetic'}
        self.ready = {'status':'READY','dataset_id':'a-synthetic','revision':33,'as_of':'2026-12-11','source_version':'b'*64}
        self.policy = {'mode':'enabled','revision':64,'source_commit':origin.ORIGINAL_SOURCE,
                       'worker_version_id':preflight['versionId'],'row_sha256':'3'*64}
        self.logical={'as_of':'2026-12-11','daily_snapshot_sha256':origin.SNAPSHOT,'source_version':'b'*64,'collections':{},'quotes':[]}
        owner_text = encode(self.logical)
        member_text = encode({'source':self.ready})
        self.owner = {'schema':'NEW_A_PRIVATE_PUBLICATION_RECEIPT_V1','published':True,'active_readback_verified':True,
            'existing_owner_gate_verified':True,'local_d1_emulation':False,'notifications_sent':0,**self.ready,
            'snapshot_sha256':origin.SNAPSHOT,'manifest_sha256':hashlib.sha256(owner_text.encode()).hexdigest()}
        self.member = {'schema':'NEW_A_MEMBER_PUBLICATION_V1','published':True,'active_readback_verified':True,
            'source':self.ready,'worker_version_id':preflight['versionId'],'projection_sha256':hashlib.sha256(member_text.encode()).hexdigest(),'parts':161}
        self.ledger = {'schema':'CLOUD_RETAINED_ORIGIN_LEDGER_ROWS_V1','as_of':'2026-12-11','pipeline':{},'outbox':{}}
        self.audit_tables = {'pipeline':{},'outbox':{}}
        for name,tables,filename in [('pipeline',origin._ledger_rows.__globals__['PIPELINE'],'daily-live.sqlite'),
                                     ('outbox',origin._ledger_rows.__globals__['SENT'],'notification-outbox.sqlite')]:
            db = sqlite3.connect(self.private/filename)
            for table in tables:
                if table=='new_a_delivery':db.execute('CREATE TABLE new_a_delivery(event_id TEXT,payload_json TEXT,status TEXT,receipt_json TEXT)')
                elif table=='new_a_discord_batch':db.execute('CREATE TABLE new_a_discord_batch(batch_id TEXT,signal_date TEXT,payload_json TEXT,status TEXT,receipt_json TEXT)')
                else:db.execute('CREATE TABLE '+table+'(id INTEGER)');db.execute('INSERT INTO '+table+' VALUES(1)')
                cols=[r[1] for r in db.execute('PRAGMA table_info('+table+')')]
                rows=[list(r) for r in db.execute('SELECT * FROM '+table)]
                self.ledger[name][table]={'columns':cols,'rows':rows}
                self.audit_tables[name][table]={'columns':cols,'rows':len(rows),'sha256':digest(rows)}
            db.commit();db.close()
        kept={str(self.private/n):hashlib.sha256((self.private/n).read_bytes()).hexdigest() for n in ('daily-live.sqlite','notification-outbox.sqlite')}
        self.completion={'schema':'CLOUD_DEC11_REPAIRED_DATA_PUBLISHED_ANALYSIS_HELD_V1','ok':True,'date':'2026-12-11',
            'overall_task_complete':False,'analysis_complete':False,'original_failed_sha256':origin.FAILED,'snapshot_sha256':origin.SNAPSHOT,
            'owner':self.ready,'member':self.member,'policy':self.policy,'source_commit':origin.ORIGINAL_SOURCE,'analysis_claims_held':6,
            'prior_reports_preserved':405,'new_retrospective_reports':3,'no_notifications_sent':True,
            'presentation_only_initial_repair':True,'immutable_databases':kept,'held_claim_sha256':self.sha(claim_path)}
        previous={**self.ready,'revision':32,'as_of':'2026-12-10'}
        self.dispatch={'schema':'CLOUD_DEC11_REPAIRED_DATA_DISPATCH_V1','date':'2026-12-11','failed_sha256':origin.FAILED,
            'before_owner':previous,'before_member':{'identity':encode(previous)},'before_policy':self.policy,'preserved_databases':kept}
        self.primary={'owner':{'dataset_id':'a-synthetic','revision':33,'status':'READY','source_version':'b'*64,
                       'manifest_sha256':self.owner['manifest_sha256'],'manifest_json':owner_text},
                      'member':{'digest':self.member['projection_sha256'],'json':member_text}}
        self.raw_reports={}
        for i in range(408):
            raw=encode({'symbol':str(i),'date':'2026-12-10','content':i})
            self.raw_reports[hashlib.sha256(raw.encode()).hexdigest()]=raw
        at=datetime.now(timezone.utc).isoformat()
        self.audit={'schema':origin.AUDIT,'ok':True,'date':'2026-12-11','at':at,'overall_task_complete':False,
            'analysis_complete':False,'ready':self.ready,'release':self.release,'original_daily_failed_sha256':origin.FAILED,
            'held_claim_original_sha256':self.sha(claim_path),'snapshot_sha256':origin.SNAPSHOT,'held_claims':6,
            'prior_fundamental_raw_unchanged':True,'unverified_claim_reports_not_published':True,
            'prices_decisions_performance_unchanged':True,'fundamentals':408,'D1_writes':0,
            'new_research_or_analysis_or_POST_or_PATCH_calls':0,'policy':self.policy,'owner_active_sha256':'8'*64,
            'deployment':{'schema':'NEW_A_HOST_VERIFIED_DEPLOYMENT_V1','source_commit':origin.ORIGINAL_SOURCE,
              'version_id':self.release['version_id'],'build_input_sha256':self.release['build_input_sha256'],
              'policy_sha256':self.release['policy_sha256'],'ci_run_id':self.release['ci_run_id'],
              'deployment_succeeded':True,'live_traffic_percent':100,'raw_receipt_sha256':'9'*64,'active_owner_sha256':'8'*64},
            'notifications':{'date':'2026-12-11','notification_staged':False,'external_sends':0,'new_POST_or_PATCH_calls':0,
                             'logical_rows':0,'physical_batches':0},**self.audit_tables}
        self.value={'schema':origin.SCHEMA,'date':'2026-12-11','recorded_at':at,'original_run_id':origin.RUN,
            'original_failed':self.ref(self.archive/'result.json'),'claim_sha256':self.sha(claim_path),
            'analysis_cutoff':self.claim['analysisStartedAt'],'snapshot_sha256':origin.SNAPSHOT,'analysis_status':'HELD',
            'analysis_complete':False,'overall_task_complete':False,'original_scheduled_run_unchanged':True,
            'new_run_or_retry_authorization':False,'publication_complete':True,'notice_staged':False,'notice_sent':False,
            'source':self.ready,'release':self.release,'artifacts':{}}
        detect={'identity':'NEW_A_CLOUD_DAILY_V1','strategy':'A_BASE','latest_session':'2026-12-11','detection_executed':True,
            'dry_run':False,'source_sha256':'a'*64,'snapshot_sha256':origin.SNAPSHOT,'snapshot_file':str(self.ctx['snapshot_file']),'selector_rows_latest':6}
        proc=lambda at,code=0:{'identity':'CLOUD_CHILD_PROCESS_V1','pid':123,'status':'exited','code':code,'completedAt':at}
        self.artifact('detect-1.stdout',detect,base=self.archive)
        self.artifact('detect-1.process.json',proc('2026-12-11T10:27:59Z'),base=self.archive)
        self.artifact('detect-1.stderr',b'',base=self.archive)
        self.artifact('new-a-publish.process.json',proc('2026-12-11T12:16:55.648Z',1),base=self.archive)
        self.artifact('new-a-publish.stdout',b'',base=self.archive)
        self.artifact('new-a-publish.stderr',b'editorial correction has no matching verified analysis',base=self.archive)
        self.artifact('resume-dec11-repaired-data-v2.py',self.host_script)
        self.artifact('dec11-data-repair-publish-retry-2.stderr.log',b'_,previous=verify_dataset(db,active')
        self.artifact('dec11-data-repair-resume-v2.process.json',proc('2026-12-11T12:17:01Z',1))
        self.transient={'read_only_transient':{'binding':'CLOUD_DB','attempt':1,'exception':'RemoteD1Error','returncode':1}}
        self.artifact('dec11-data-repair-resume-v2.stdout.log',encode(self.transient).encode())
        self.artifact('dec11-data-repair-resume-v2.stderr.log',
            b"Traceback synthetic current_member_bytes\nparsed['source'] == source\nKeyError: 'source'\n")
        self.artifact('reconcile-dec11-published-data.py',self.reconcile_script)
        self.reconciliation={
            'schema':'CLOUD_DEC11_PUBLISHED_POSTAUDIT_SCHEMA_RECONCILIATION_V1','ok':True,
            'date':'2026-12-11','observed_at':'2026-12-11T12:18:00Z','prior_exit_code':1,
            'prior_failure':'legacy_v3_part_reader_expected_source_on_each_part',
            'independent_readback_only':True,'d1_writes':0,'external_sends':0,
            'current_owner':self.ready,'current_member':self.ready,'published_source':origin.ORIGINAL_SOURCE,
            'projection_sha256':self.member['projection_sha256'],'verified_member_report_count':408,
            'original_failed_sha256':origin.FAILED,'held_claim_sha256':self.sha(claim_path),
            'policy':self.policy,'active_owner_sha256':'8'*64,'native_reports_read_back':[],
        }
        self.refresh()

    @staticmethod
    def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
    @staticmethod
    def write(path,value):path.write_bytes(value if isinstance(value,bytes) else encode(value).encode())
    def ref(self,path):return {'path':str(path),'sha256':self.sha(path)}
    def artifact(self,name,value,base=None):
        path=(base or self.output)/name;self.write(path,value);self.value['artifacts'][name]=self.ref(path)
    def refresh(self):
        self.artifact('dec11-repaired-data-completion.json',self.completion)
        self.artifact('dec11-repaired-data-dispatch.json',self.dispatch)
        self.artifact('dec11-repaired-owner-readback.json',self.owner)
        retained=self.ctx['target']/'bundle-fundamental-test'
        retained.mkdir(parents=True,exist_ok=True)
        self.write(retained/'manifest.json',self.logical)
        self.write(retained/'receipt.json',{'as_of':'2026-12-11','source_version':'b'*64,'manifest_sha256':self.sha(retained/'manifest.json')})
        self.value['retained_manifest']=self.ref(retained/'manifest.json')
        self.value['retained_receipt']=self.ref(retained/'receipt.json')
        self.artifact('dec11-repaired-data-resume-dispatch.json',{'schema':'CLOUD_DEC11_REPAIRED_DATA_RESUME_DISPATCH_V1',
            'date':'2026-12-11','pid':123,'started':'2026-12-11T12:17:00Z','prior_error_read_only_verified':True,
            'original_dispatch_sha256':self.value['artifacts']['dec11-repaired-data-dispatch.json']['sha256'],
            'before_owner':self.dispatch['before_owner'],'before_member':self.dispatch['before_member'],
            'retained_manifest_sha256':self.sha(retained/'manifest.json')})
        self.reconciliation.update({
            key:self.value['artifacts'][name]['sha256'] for key,name in (
                ('prior_process_sha256','dec11-data-repair-resume-v2.process.json'),
                ('prior_resume_dispatch_sha256','dec11-repaired-data-resume-dispatch.json'),
                ('prior_stdout_sha256','dec11-data-repair-resume-v2.stdout.log'),
                ('prior_stderr_sha256','dec11-data-repair-resume-v2.stderr.log'),
                ('owner_receipt_sha256','dec11-repaired-owner-readback.json'))})
        # The exact member body must be pinned, not inferred from a projection count.
        member_path=self.output/'dec11-repaired-member-readback.json'
        self.artifact('dec11-repaired-member-readback.json',self.member)
        self.reconciliation['member_receipt_sha256']=self.sha(member_path)
        self.artifact('dec11-repaired-postpublication-audit-recovery.json',self.reconciliation)
        self.artifact('dec11-reconcile-postpublication-retry.stdout.log',encode({
            'ok':True,'ready':self.ready,'retrospective_reports':3,'today_analysis_held':6,
            'd1_writes':0,'notifications':0}).encode())
        self.artifact('dec11-reconcile-postpublication-retry.stderr.log',b'')
        for key,name,value in [('primary_manifests','primary.json',self.primary),('fundamental_raw','reports.json',self.raw_reports),
                               ('ledger_rows','ledger.json',self.ledger)]:
            self.write(self.output/name,value);self.value[key]=self.ref(self.output/name)
        self.audit.update(publication_completion_sha256=self.value['artifacts']['dec11-repaired-data-completion.json']['sha256'],
            normal_owner_receipt_sha256=self.value['artifacts']['dec11-repaired-owner-readback.json']['sha256'],
            primary_manifests_file_sha256=self.value['primary_manifests']['sha256'],full_fundamental_raw_file_sha256=self.value['fundamental_raw']['sha256'])
        self.write(self.output/'audit.json',self.audit);self.value['independent_final']=self.ref(self.output/'audit.json')
    def validate(self):return origin.validate_failed_publication(self.root,self.runtime,self.ctx,self.path,self.value,{})

    def test_synthetic_valid_origin_is_provenance_only(self):
        result=self.validate();self.assertEqual(result['kind'],'FAILED_PUBLICATION_DATA_HELD_NO_NOTICE');self.assertEqual(result['started_at'],origin.RUN)
    def test_failed_original_modified_rejected(self):
        self.write(self.archive/'result.json',{**self.failed,'ok':True})
        with self.assertRaises(ValueError):self.validate()
    def test_claim_cutoff_modified_rejected(self):
        self.value['analysis_cutoff']='2026-12-11T10:29:00Z'
        with self.assertRaises(ValueError):self.validate()
    def test_false_daily_complete_rejected(self):
        self.value['overall_task_complete']=True
        with self.assertRaises(ValueError):self.validate()
    def test_unknown_origin_field_rejected(self):
        self.value['authority']=True
        with self.assertRaises(ValueError):self.validate()
    def test_recovery_nonzero_rejected(self):
        self.artifact('dec11-data-repair-resume-v2.process.json',{'identity':'CLOUD_CHILD_PROCESS_V1','status':'exited','pid':1,'code':1,'completedAt':'2026-12-11T12:17:01Z'})
        with self.assertRaises(ValueError):self.validate()
    def test_missing_actual_stdout_rejected(self):
        (self.output/'dec11-data-repair-resume-v2.stdout.log').unlink()
        with self.assertRaises(ValueError):self.validate()
    def test_host_script_changed_rejected(self):
        self.artifact('resume-dec11-repaired-data-v2.py',b'changed')
        with self.assertRaises(ValueError):self.validate()
    def test_completed_analysis_claim_rejected(self):
        self.completion['analysis_complete']=True;self.refresh()
        with self.assertRaises(ValueError):self.validate()
    def test_wrong_member_generation_rejected(self):
        self.completion['member']={**self.member,'source':{**self.ready,'revision':34}};self.refresh()
        with self.assertRaises(ValueError):self.validate()
    def test_audit_notice_unmeasured_rejected(self):
        del self.audit['notifications']['logical_rows'];self.refresh()
        with self.assertRaises(ValueError):self.validate()
    def test_current_claim_report_leak_rejected(self):
        self.raw_reports.pop(next(iter(self.raw_reports)))
        raw=encode({'symbol':'1000','date':'2026-12-11'});self.raw_reports[hashlib.sha256(raw.encode()).hexdigest()]=raw;self.refresh()
        with self.assertRaises(ValueError):self.validate()
    def test_primary_bytes_changed_rejected(self):
        self.primary['member']['json']+=' ';self.refresh()
        with self.assertRaises(ValueError):self.validate()
    def test_sent_row_changed_rejected(self):
        self.ledger['outbox']['new_a_delivery']['rows']=[['x','{}','SENT','{}']];self.refresh()
        with self.assertRaises(ValueError):self.validate()
    def test_current_day_staging_after_origin_rejected(self):
        db=sqlite3.connect(self.private/'notification-outbox.sqlite');db.execute('INSERT INTO new_a_delivery VALUES(?,?,?,?)',('x',encode({'signal_date':'2026-12-11'}),'PENDING',None));db.commit();db.close()
        with self.assertRaises(ValueError):self.validate()
    def test_later_unrelated_append_preserves_origin(self):
        db=sqlite3.connect(self.private/'daily-live.sqlite');db.execute('INSERT INTO events VALUES(2)');db.commit();db.close()
        self.assertEqual(self.validate()['kind'],'FAILED_PUBLICATION_DATA_HELD_NO_NOTICE')
    def test_old_decision_rewrite_rejected(self):
        db=sqlite3.connect(self.private/'daily-live.sqlite');db.execute('UPDATE events SET id=2');db.commit();db.close()
        with self.assertRaises(ValueError):self.validate()
    def test_original_failed_run_later_phase_rejected(self):
        self.write(self.archive/'notify.process.json',{'anything':True})
        with self.assertRaises(ValueError):self.validate()
    def test_unknown_publication_artifact_rejected(self):
        self.artifact('unexpected.json',{})
        with self.assertRaises(ValueError):self.validate()


    def test_only_observed_readonly_transients_are_preserved(self):
        events=[self.transient,self.transient]
        self.artifact('dec11-data-repair-resume-v2.stdout.log',('\n'.join(encode(x) for x in events)).encode())
        self.refresh()
        self.assertEqual(self.validate()['kind'],'FAILED_PUBLICATION_DATA_HELD_NO_NOTICE')
    def test_fabricated_resume_success_rejected(self):
        process=json.loads((self.output/'dec11-data-repair-resume-v2.process.json').read_bytes())
        process['code']=0
        self.artifact('dec11-data-repair-resume-v2.process.json',process)
        self.refresh()
        with self.assertRaises(ValueError):self.validate()
    def test_unrelated_code_one_failure_rejected(self):
        self.artifact('dec11-data-repair-resume-v2.stderr.log',b'RemoteD1Error: failed before publication')
        self.refresh()
        with self.assertRaises(ValueError):self.validate()
    def test_missing_postpublication_reconciliation_rejected(self):
        (self.output/'dec11-repaired-postpublication-audit-recovery.json').unlink()
        with self.assertRaises(ValueError):self.validate()
    def test_postpublication_reconciliation_changed_rejected(self):
        self.reconciliation['prior_failure']='different_error'
        self.refresh()
        with self.assertRaises(ValueError):self.validate()
    def test_code_one_before_member_publication_rejected(self):
        self.completion['member']={**self.member,'published':False}
        self.refresh()
        with self.assertRaises(ValueError):self.validate()
    def test_reconciliation_writes_rejected(self):
        self.reconciliation['d1_writes']=1
        self.refresh()
        with self.assertRaises(ValueError):self.validate()
    def test_reconciliation_source_bytes_changed_rejected(self):
        self.artifact('reconcile-dec11-published-data.py',b'changed')
        with self.assertRaises(ValueError):self.validate()
    def test_reconciliation_precedes_failed_audit_rejected(self):
        self.reconciliation['observed_at']='2026-12-11T12:16:59Z'
        self.refresh()
        with self.assertRaises(ValueError):self.validate()
    def test_corrected_stdout_cannot_claim_a_write(self):
        self.artifact('dec11-reconcile-postpublication-retry.stdout.log',encode({
            'ok':True,'ready':self.ready,'retrospective_reports':3,'today_analysis_held':6,
            'd1_writes':1,'notifications':0}).encode())
        with self.assertRaises(ValueError):self.validate()
    def test_corrected_stderr_is_not_ignored(self):
        self.artifact('dec11-reconcile-postpublication-retry.stderr.log',b'Traceback: unresolved')
        with self.assertRaises(ValueError):self.validate()
    def test_member_receipt_body_is_required(self):
        self.artifact('dec11-repaired-member-readback.json',{**self.member,'published':False})
        with self.assertRaises(ValueError):self.validate()
    def test_unknown_resume_stdout_rejected(self):
        self.artifact('dec11-data-repair-resume-v2.stdout.log',(encode({'write_retry':True})+'\n'+encode({'ok':True,'ready':self.ready,'retrospective_reports':3,'today_analysis_held':6,'notifications':0})).encode())
        with self.assertRaises(ValueError):self.validate()
    def test_wrong_deployment_worker_rejected(self):
        self.audit['deployment']['version_id']='different';self.refresh()
        with self.assertRaises(ValueError):self.validate()
    def test_missing_reconciliation_rejected(self):
        (self.output/'dec11-repaired-data-resume-dispatch.json').unlink()
        with self.assertRaises(ValueError):self.validate()
    def test_retained_logical_primary_different_rejected(self):
        self.logical['source_version']='f'*64;self.refresh()
        with self.assertRaises(ValueError):self.validate()


class DispatchTests(unittest.TestCase):
    def test_original_backlog_ast_unchanged_except_new_dispatch(self):
        candidate = ast.parse((TREE / 'weak_early_beta/new_a/fundamental_backlog.py').read_text(encoding='utf-8'))
        functions = {node.name: node for node in candidate.body if isinstance(node, ast.FunctionDef)}

        def fingerprint(node):
            return hashlib.sha256(ast.dump(node).encode()).hexdigest()

        def restore(body, label, added='', published='', *, exact_hash=None):
            """Undo only one exact reviewed statement in its original block."""
            if exact_hash is None:
                node, = ast.parse(added).body
                exact_hash = fingerprint(node)
            matches = [index for index, node in enumerate(body) if fingerprint(node) == exact_hash]
            self.assertEqual(len(matches), 1, label)
            index, = matches
            body[index:index + 1] = ast.parse(published).body

        def expression(source):
            return ast.parse(source, mode='eval').body

        # The existing data-held dispatch and the new unpublished-origin dispatch
        # are distinct. Restore the module as it was before either was added.
        validate = functions['validate_origin'].body
        restore(validate, 'data-held import',
                'from .fundamental_publication_origin import SCHEMA as DATA_HELD_ORIGIN, validate_failed_publication')
        restore(validate, 'data-held dispatch',
                'if value.get("schema") == DATA_HELD_ORIGIN:\n'
                '    return validate_failed_publication(repo, runtime, ctx, path, value, pins)')
        restore(validate, 'unpublished import', 'from .fundamental_unpublished_origin import validate_unpublished')
        restore(validate, 'unpublished dispatch',
                'if (value.get("identity") == "WEAK_EARLY_CLOUD_DAILY_V1"\n'
                '    and value.get("status") == "WAITING_FOR_FUNDAMENTALS"\n'
                '    and value.get("dataPublicationComplete") is False):\n'
                '    return validate_unpublished(repo, runtime, ctx, path, value, pins)')

        restore(candidate.body, 'unpublished lease fsync import', 'import os')
        restore(candidate.body, 'unpublished SENT-size import',
                'from .files import atomic_write, digest, encode, file_sha, private_root, read',
                'from .files import atomic_write, digest, file_sha, private_root, read')
        restore(candidate.body, 'unpublished-only SENT evidence reader',
                exact_hash='442a26ebf5103aa96f8f9ba823ef6a48ec7a88c86fe538fa79d248ed071ab55e')
        restore(candidate.body, 'unpublished-only primary reader',
                exact_hash='f0393e5089e08d50205d3946ff20378e416d287e38e3f81ccf6c53bd10774c48')

        primary = functions['_primary']
        self.assertEqual([ast.dump(arg) for arg in primary.args.kwonlyargs], [ast.dump(ast.arg(arg='unpublished'))])
        self.assertEqual([ast.dump(value) for value in primary.args.kw_defaults], [ast.dump(ast.Constant(value=False))])
        primary.args.kwonlyargs.clear()
        primary.args.kw_defaults.clear()
        restore(primary.body, 'unpublished primary dispatch',
                'if unpublished:\n    return _unpublished_primary(repo, root, run, config)')

        search, = (node for node in functions['_resolve_origin'].body if isinstance(node, ast.For)
                   and ast.dump(node.iter) == ast.dump(expression('Path(runtime).glob("daily-*/result.json")')))
        restore(search.body, 'unpublished origin archive eligibility',
                'unpublished = (value.get("status") == "WAITING_FOR_FUNDAMENTALS"\n'
                '               and value.get("dataPublicationComplete") is False\n'
                '               and value.get("publicationBlocked") is True)')
        eligible, = (node for node in search.body if isinstance(node, ast.If))
        self.assertEqual(ast.dump(eligible.test), ast.dump(expression(
            'value.get("date") == ctx["day"] and (value.get("ok") is True or unpublished)')))
        eligible.test = expression('value.get("date") == ctx["day"] and value.get("ok") is True')

        begin = functions['begin'].body
        restore(begin, 'unpublished origin flag', 'unpublished = origin.get("unpublished") is True')
        restore(begin, 'unpublished exact producer guard',
                'if unpublished:\n'
                '    check(run["latest_session"] == ctx["day"] and run["snapshot_sha256"] == ctx["snapshot"]["payload_sha256"]\n'
                '          and run["source_sha256"] == ctx["snapshot"]["source_sha256"],\n'
                '          "unpublished analysis requires the exact original current producer")')
        restore(begin, 'unpublished primary choice',
                'primary = _primary(repo, root, run, config, unpublished=True) if unpublished else _primary(repo, root, run, config)',
                'primary = _primary(repo, root, run, config)')
        restore(begin, 'unpublished SENT/lease evidence',
                exact_hash='e14c57ddbdbff8efc2080bc92becd8b020d54107968609db6a94d6ef8aa9ca86')

        admission, = (node for node in begin if isinstance(node, ast.Try))
        restore(admission.body, 'unpublished return fields initialized', 'extra = {}')
        restore(admission.body, 'unpublished admitted lease evidence',
                exact_hash='884fa91974cf1402f15e25d77e9f6f323c09aad55b257000bd3b43b8bbf7bd1d')
        result, = (node.value for node in admission.body if isinstance(node, ast.Return))
        self.assertIsInstance(result, ast.Dict)
        self.assertIsNone(result.keys[-1])
        self.assertEqual(ast.dump(result.values[-1]), ast.dump(expression('extra')))
        result.keys.pop()
        result.values.pop()

        verify = functions['_verify'].body
        restore(verify, 'unpublished validation retains lease kind',
                'check((origin.get("unpublished") is True) == (lease.get("unpublished") is True),\n'
                '      "research publication boundary changed")')
        full, = (node for node in verify if isinstance(node, ast.If)
                 and ast.dump(node.test) == ast.dump(expression('full')))
        restore(full.body, 'unpublished reconciles its original primary',
                'current_primary = (_primary(repo, ctx["root"], read(ctx["root"] / "latest-run.json"), config, unpublished=True)\n'
                '                   if lease.get("unpublished") is True else\n'
                '                   _primary(repo, ctx["root"], read(ctx["root"] / "latest-run.json"), config))')
        restore(full.body, 'published primary comparison remains exact',
                'check(current_primary == lease["primary"], "current owner/member primary changed")',
                'check(_primary(repo, ctx["root"], read(ctx["root"] / "latest-run.json"), config) == lease["primary"],\n'
                '      "current owner/member primary changed")')

        # Require the exact single verification path, then reconstruct the prior
        # redundant call. The historical whole-module fingerprint remains fixed.
        restore(candidate.body, 'one full approved recovery source check',
                'def _authority(repo):\n'
                '    source = approved_recovery_source(repo)\n'
                '    _clean_head(repo, source)\n'
                '    return source',
                'def _authority(repo):\n'
                '    from .run import require_activation\n'
                '    from .approval_git import approval_blobs\n'
                '    with approval_blobs(repo):\n'
                '        require_activation(private_root(repo), repo)\n'
                '        source = approved_recovery_source(repo)\n'
                '        _clean_head(repo, source)\n'
                '        return source')

        # Require the three consecutive host-review statements verbatim at
        # registration, then compare all other code to the original module.
        finish = functions["finish"].body
        expected_review = ast.parse("""
review = report_value.get("issuerReview")
if review is not None:
    checked = owned(matching[0]).get("issuerDateEvidence", {})
    records = [d for d in checked.get("documents", []) if d.get("verificationMethod") == "HOST_REVIEWED_ISSUER_DATA"
               and d.get("publication", {}).get("verifiedVisibleBy", {}).get("format") == "issuer-reviewed-public-by-v2"]
    check(digest(review) == digest({"claimId": checked.get("claimId"), "proofSha256": checked.get("sha256"),
                                  "documents": records}), "public-by review differs from the full worker observation")
saved = _receipt(ctx["day"], ctx["snapshot"], ctx["claim"], report_value["reports"], review)
""").body
        start, = (i for i, part in enumerate(finish) if ast.dump(part) == ast.dump(expected_review[0]))
        self.assertEqual(list(map(ast.dump, finish[start:start + 3])), list(map(ast.dump, expected_review)))
        finish[start:start + 3] = ast.parse(
            'saved = _receipt(ctx["day"], ctx["snapshot"], ctx["claim"], report_value["reports"])').body

        # Reconstruct the original final-name check only if it was moved before reading the file.
        logs, = (node for node in functions['finish'].body if isinstance(node, ast.For)
                 and ast.dump(node.iter) == ast.dump(expression('legacy_logs')))
        guard, reader, accepted = logs.body
        expected = expression('file.name != f\'legacy-{targets["pass"]}-full.stdout\'')
        self.assertEqual(ast.dump(guard.test), ast.dump(expected))
        self.assertEqual(ast.dump(guard), ast.dump(ast.If(test=expected, body=[ast.Continue()], orelse=[])))
        logs.body = [reader, accepted]
        accepted.test.values.insert(0, expression('file.name == f\'legacy-{targets["pass"]}-full.stdout\''))

        self.assertEqual(fingerprint(candidate), 'c5916263f67dc9783eea8752caa0346d18a9e3c50e3fbb48138a71232e56afd2')

if __name__=='__main__':unittest.main(verbosity=2)
