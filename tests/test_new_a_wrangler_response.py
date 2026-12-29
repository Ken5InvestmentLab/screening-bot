"""No credentials or network: query-result protocol and private CLI boundary tests."""
import json,subprocess,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from weak_early_beta.new_a.publisher import parse_wrangler_query_results,RemoteD1Error,WranglerD1,is_read_only_select

def response(*rows):return json.dumps([{'success':True,'results':r,'meta':{'changes':0}} for r in rows],ensure_ascii=False)

class QueryResponse(unittest.TestCase):
 def parse(self,text,count=1,**kw):return parse_wrangler_query_results(text,count,**kw)
 def reject(self,text,category,count=1,**kw):
  with self.assertRaises(RemoteD1Error) as caught:self.parse(text,count,**kw)
  self.assertEqual(str(caught.exception),category);return caught.exception
 def test_single_result_preserves_utf8_and_nested_json_text(self):
  rows=[{'label':'合成のみ','payload':'[{"success":false}]'}]
  self.assertEqual(self.parse(response(rows)),[rows])
 def test_multiple_results_preserve_order_and_empty_write_result(self):
  self.assertEqual(self.parse(response([], [{'connection_test':1}], [{'revision':2}]),3),[[],[{'connection_test':1}],[{'revision':2}]])
 def test_empty_query_rows_are_valid(self):self.assertEqual(self.parse(response([])),[[]])
 def test_known_env_notices_bom_sgr_and_whitespace(self):
  text='\ufeff\x1b[90mUsing secrets defined in process.env\x1b[0m\r\nUsing secrets defined in .env\n'+response([{'connection_test':1}])+'\n'
  self.assertEqual(self.parse(text),[[{'connection_test':1}]])
 def test_known_proxy_notice_and_known_trailing_notice(self):
  self.assertEqual(self.parse("Proxy environment variables detected. We'll use your proxy for fetch requests.\n"+response([])+'\nUsing secrets defined in process.env\n'),[[]])
 def test_nonzero_cannot_be_overridden_by_success_json(self):
  error=self.reject(response([]),'remote_d1_operation_failed_reconcile_before_retry',returncode=1,stderr='SYNTHETIC_PRIVATE_MARKER')
  self.assertNotIn('SYNTHETIC_PRIVATE_MARKER',str(error));self.assertEqual(error.returncode,1)
 def test_nonzero_authorization_code_preserved_without_raw_error(self):
  for body in ['{"error":{"code":7403,"text":"SYNTHETIC_PRIVATE_MARKER"}}','[code: 7403] SYNTHETIC_PRIVATE_MARKER']:
   with self.subTest(body=body):
    error=self.reject('', 'remote_d1_authorization_failed_reconcile_before_retry',returncode=1,stderr=body)
    self.assertEqual(error.provider_codes,(7403,));self.assertNotIn('SYNTHETIC_PRIVATE_MARKER',str(error))
 def test_empty_or_whitespace_output_rejected(self):
  for text in ['', ' \r\n','\ufeff']:
   with self.subTest(text=text):self.reject(text,'remote_d1_response_empty_reconcile_before_retry')
 def test_notices_only_rejected(self):self.reject('Using secrets defined in .env\n','remote_d1_response_unrecognized_reconcile_before_retry')
 def test_unknown_prefix_is_not_scanned_for_embedded_success(self):
  for prefix in ['Error: SYNTHETIC_PRIVATE_MARKER\n','[broken JSON\n','arbitrary diagnostic\n']:
   with self.subTest(prefix=prefix):self.reject(prefix+response([]),'remote_d1_response_unrecognized_reconcile_before_retry')
 def test_unknown_trailing_output_or_second_document_rejected(self):
  for tail in ['\nError: failure','\n'+response([]),'\n{"success":true}']:
   with self.subTest(tail=tail):self.reject(response([])+tail,'remote_d1_response_unrecognized_reconcile_before_retry')
 def test_truncated_invalid_and_non_json_constants_rejected(self):
  for text in ['[', '[{"success":true}] trailing', '[{"success":true,"results":[{"v":NaN}]}]']:
   with self.subTest(text=text):self.reject(text,'remote_d1_response_unrecognized_reconcile_before_retry')
 def test_duplicate_success_key_rejected(self):self.reject('[{"success":false,"success":true,"results":[]}]','remote_d1_response_unrecognized_reconcile_before_retry')
 def test_error_object_at_zero_exit_is_not_success(self):
  error=self.reject('{"error":{"code":7403,"text":"SYNTHETIC_PRIVATE_MARKER"}}','remote_d1_authorization_failed_reconcile_before_retry')
  self.assertEqual(error.provider_codes,(7403,))
 def test_generic_error_object_at_zero_exit_rejected(self):self.reject('{"error":{"text":"SYNTHETIC_PRIVATE_MARKER"}}','remote_d1_operation_unconfirmed')
 def test_authorization_failure_in_result_array_is_classified(self):
  error=self.reject('[{"success":false,"results":[],"errors":[{"code":7403,"message":"SYNTHETIC_PRIVATE_MARKER"}]}]','remote_d1_authorization_failed_reconcile_before_retry')
  self.assertEqual(error.provider_codes,(7403,));self.assertNotIn('SYNTHETIC_PRIVATE_MARKER',str(error))
 def test_single_object_and_empty_or_partial_result_list_rejected(self):
  for text,count in [('[]',1),(response([]),2),(response([],[]),1),('{"success":true,"results":[]}',1),('null',1)]:
   with self.subTest(text=text,count=count):self.reject(text,'remote_d1_query_result_count_mismatch_reconcile_before_retry',count)
 def test_failed_item_or_error_field_rejected(self):
  for item in [{'success':False,'results':[]},{'success':1,'results':[]},{'success':True,'results':[],'errors':[{'code':1}]},{'success':True,'results':[],'error':'failure'},'wrong']:
   with self.subTest(item=item):self.reject(json.dumps([item]),'remote_d1_operation_unconfirmed')
 def test_import_summary_never_masquerades_as_query_rows(self):
  summary=[{'success':True,'results':[{'Total queries executed':2,'Rows read':1,'Rows written':0}],'finalBookmark':'SYNTHETIC'}]
  self.reject(json.dumps(summary),'remote_d1_import_summary_not_query_results_reconcile_before_retry')
 def test_missing_or_wrong_results_shape_rejected(self):
  for item in [{'success':True},{'success':True,'results':None},{'success':True,'results':{}},{'success':True,'results':[1]}]:
   with self.subTest(item=item):self.reject(json.dumps([item]),'remote_d1_query_result_shape_invalid_reconcile_before_retry')
 def test_primary_opt_in_requires_boolean_true_on_every_result(self):
  primary={'success':True,'results':[],'meta':{'served_by_primary':True}}
  self.assertEqual(self.parse(json.dumps([primary,primary]),2,require_primary=True),[[],[]])
  for meta in [None,[],{}, {'served_by_primary':False},{'served_by_primary':1},{'served_by_primary':'true'}]:
   with self.subTest(meta=meta):
    self.reject(json.dumps([primary,{**primary,'meta':meta}]),'remote_d1_primary_read_unconfirmed',2,require_primary=True)

class UploadFailureRecognition(unittest.TestCase):
 def upload_error(self):
  return {'error':{'text':'File could not be uploaded. Please retry.\nGot response: '
   '<?xml version="1.0" encoding="UTF-8"?><Error><Code>InternalError</Code>'
   '<Message>We encountered an internal error. Please try again.</Message></Error>','notes':[]}}
 def category(self,text,*,query=False,stderr=''):
  from weak_early_beta.new_a.publisher import parse_wrangler_import_ack
  parse=parse_wrangler_query_results if query else parse_wrangler_import_ack
  with self.assertRaises(RemoteD1Error) as caught:parse(text,1,returncode=1,stderr=stderr)
  self.assertNotIn('<Error>',str(caught.exception))
  return str(caught.exception)
 def test_only_exact_pre_ingestion_internal_error_is_distinguished(self):
  text=json.dumps(self.upload_error())
  for prefix in ['', 'Using secrets defined in process.env\n├ Checking if file needs uploading\n│\n├ 🌀 Uploading synthetic.sql\n']:
   self.assertEqual(self.category(prefix+text),'remote_d1_upload_internal_error_reconcile_before_retry')
  self.assertEqual(self.category(text,query=True),'remote_d1_operation_failed_reconcile_before_retry')
 def test_authentication_and_other_unknown_outcomes_never_gain_upload_retry(self):
  text=json.dumps(self.upload_error())
  self.assertEqual(self.category(text,stderr='[code: 7403]'),'remote_d1_authorization_failed_reconcile_before_retry')
  for value in [text.replace('InternalError','AccessDenied'),text+' trailing',
                'untrusted prefix\n'+text,'{"error":{"text":"fetch failed"}}',
                text.replace('"notes": []','"text": "different"')]:
   with self.subTest(value=value):
    self.assertEqual(self.category(value),'remote_d1_operation_failed_reconcile_before_retry')
 def test_exact_upload_service_unavailable_uses_existing_reconciled_group_retry_category(self):
  value=self.upload_error()
  value['error']['text']=value['error']['text'].replace('InternalError','ServiceUnavailable').replace(
   'We encountered an internal error. Please try again.',
   'Please look at https://www.cloudflarestatus.com for issues or contact customer support.')
  text=json.dumps(value)
  self.assertEqual(self.category(text),'remote_d1_upload_internal_error_reconcile_before_retry')
  self.assertEqual(self.category(text,query=True),'remote_d1_operation_failed_reconcile_before_retry')
  for changed in [text.replace('ServiceUnavailable','Unknown'),text.replace('cloudflarestatus.com','example.com')]:
   self.assertEqual(self.category(changed),'remote_d1_operation_failed_reconcile_before_retry')
  self.assertEqual(self.category(text,stderr='[code: 10000]'),'remote_d1_operation_failed_reconcile_before_retry')
  self.assertEqual(self.category(text,stderr='[code: 7403]'),'remote_d1_authorization_failed_reconcile_before_retry')

class PrivateTransportFixture(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.repo=Path(self.tmp.name)
  cli=self.repo/'weak-early-beta-gate/node_modules/wrangler/bin/wrangler.js';cli.parent.mkdir(parents=True);cli.write_text('// fixture','utf8')
  self.root=self.repo/'.cache/weak_early_beta/new-a-private/sql';self.db=WranglerD1(self.repo,self.root,execute=True)
 def tearDown(self):self.tmp.cleanup()
 def fake(self,stdout,code=0):return SimpleNamespace(stdout=stdout,stderr='',returncode=code)

class PrivateTransport(PrivateTransportFixture):
 def test_query_uses_private_bridge_without_sql_in_os_arguments(self):
  value="合成?;値'";seen=[]
  def run(args,**kw):
   seen.append(args);self.assertEqual(kw['cwd'],self.repo/'weak-early-beta-gate');self.assertTrue(kw['capture_output']);self.assertEqual(len(args),4)
   self.assertTrue(args[1].endswith('wrangler-query.cjs'));self.assertNotIn('--command',args);self.assertNotIn(value,' '.join(args))
   self.assertEqual(Path(args[-1]).read_text('utf8'),"SELECT '合成?;値''' AS label;")
   return self.fake('Using secrets defined in process.env\n'+response([{'label':value}]))
  with patch('weak_early_beta.new_a.publisher.subprocess.run',side_effect=run):self.assertEqual(self.db.query('SELECT ? AS label',(value,)),[{'label':value}])
  self.assertEqual(len(seen),1);self.assertEqual(list(self.root.glob('*.sql')),[])
 def test_batch_count_matches_each_requested_statement(self):
  with patch('weak_early_beta.new_a.publisher.subprocess.run',return_value=self.fake(response([{'a':1}],[{'b':2}]))):
   self.assertEqual(self.db.batch([('SELECT 1',()),('SELECT 2',())]),[[{'a':1}],[{'b':2}]])
 def test_no_partial_result_return_or_retry(self):
  with patch('weak_early_beta.new_a.publisher.subprocess.run',return_value=self.fake(response([]))) as run:
   with self.assertRaises(RemoteD1Error):self.db.batch([('SELECT 1',()),('SELECT 2',())])
   run.assert_called_once();self.assertEqual(list(self.root.glob('*.sql')),[])
 def test_select_retries_two_transient_outcomes_with_identical_private_file(self):
  seen=[]
  value='SYNTHETIC_PRIVATE_PARAMETER'
  statuses=iter([self.fake('',1),self.fake(''),self.fake(response([{'returned':1}],[{'returned':2}]))])
  def transport(args,**options):
   seen.append((args,options,Path(args[-1]).read_bytes()))
   return next(statuses)
  with patch('weak_early_beta.new_a.publisher.subprocess.run',side_effect=transport), \
       patch('weak_early_beta.new_a.publisher.time.sleep') as sleep, \
       self.assertLogs('weak_early_beta.new_a.publisher',level='WARNING') as log:
   rows=self.db.batch([('SELECT ? AS label',(value,)),('SELECT 2 AS label',())])
  self.assertEqual(rows,[[{'returned':1}],[{'returned':2}]])
  self.assertEqual(len(seen),3)
  self.assertTrue(all(item==seen[0] for item in seen))
  self.assertEqual(seen[0][2],f"SELECT '{value}' AS label;\nSELECT 2 AS label;".encode())
  self.assertNotIn(value,' '.join(seen[0][0]))
  self.assertEqual([call.args for call in sleep.call_args_list],[(1,),(2,)])
  self.assertEqual(len(log.output),2)
  self.assertNotIn(value,' '.join(log.output))
  self.assertNotIn('SELECT 2',' '.join(log.output))
  self.assertEqual(list(self.root.glob('*.sql')),[])

 def test_select_exhaustion_keeps_three_attempts_and_sanitizes_timeout(self):
  for outcome in [self.fake('',1),subprocess.TimeoutExpired(['SYNTHETIC_PRIVATE'],120,output='PRIVATE')]:
   with self.subTest(outcome=type(outcome).__name__):
    kwargs={'side_effect':outcome} if isinstance(outcome,Exception) else {'return_value':outcome}
    with patch('weak_early_beta.new_a.publisher.subprocess.run',**kwargs) as run, \
         patch('weak_early_beta.new_a.publisher.time.sleep') as sleep, \
         self.assertLogs('weak_early_beta.new_a.publisher',level='WARNING') as log:
     with self.assertRaises((RemoteD1Error,subprocess.TimeoutExpired)) as caught:self.db.query('SELECT 1')
    self.assertEqual(run.call_count,3)
    self.assertEqual([call.args for call in sleep.call_args_list],[(1,),(2,)])
    self.assertNotIn('PRIVATE',str(caught.exception)+' '.join(log.output))
    self.assertIsNone(getattr(caught.exception,'output',None))
    self.assertEqual(list(self.root.glob('*.sql')),[])

 def test_known_codes_authorization_and_semantic_failures_do_not_retry(self):
  for stdout,stderr,code,category in [
      ('','[code: 7403] SYNTHETIC_PRIVATE',1,'authorization_failed'),
      ('','[code: 9001] SYNTHETIC_PRIVATE',1,'operation_failed'),
      ('{"error":{"text":"SYNTHETIC_PRIVATE"}}','',0,'operation_unconfirmed'),
      ('arbitrary SYNTHETIC_PRIVATE diagnostic','',0,'response_unrecognized')]:
   with self.subTest(category=category):
    with patch('weak_early_beta.new_a.publisher.subprocess.run',return_value=SimpleNamespace(
         stdout=stdout,stderr=stderr,returncode=code)) as run, \
         patch('weak_early_beta.new_a.publisher.time.sleep') as sleep:
     with self.assertRaisesRegex(RemoteD1Error,category) as caught:self.db.query('SELECT 1')
    run.assert_called_once()
    sleep.assert_not_called()
    self.assertNotIn('SYNTHETIC_PRIVATE',str(caught.exception))
  self.assertEqual(list(self.root.glob('*.sql')),[])

 def test_mutation_transport_is_never_retried_by_select_policy(self):
  for outcome in [self.fake('',1),self.fake(''),subprocess.TimeoutExpired(['SYNTHETIC'],120)]:
   with self.subTest(outcome=type(outcome).__name__):
    kwargs={'side_effect':outcome} if isinstance(outcome,Exception) else {'return_value':outcome}
    with patch('weak_early_beta.new_a.publisher.subprocess.run',**kwargs) as run, \
         patch('weak_early_beta.new_a.publisher.time.sleep') as sleep:
     with self.assertRaises((RemoteD1Error,subprocess.TimeoutExpired)):self.db.query('UPDATE t SET v=?',(1,))
    run.assert_called_once()
    self.assertIn('--file',run.call_args.args[0])
    sleep.assert_not_called()
  self.assertEqual(list(self.root.glob('*.sql')),[])

 def test_select_retry_budget_is_shared_by_the_adapter(self):
  with patch('weak_early_beta.new_a.publisher.subprocess.run',return_value=self.fake('',1)) as run, \
       patch('weak_early_beta.new_a.publisher.time.sleep') as sleep, \
       self.assertLogs('weak_early_beta.new_a.publisher',level='WARNING') as log:
   for index in range(7):
    previous=run.call_count
    with self.assertRaisesRegex(RemoteD1Error,'operation_failed'):self.db.query('SELECT ?',(index,))
    self.assertEqual(run.call_count-previous,3 if index<6 else 1)
  self.assertEqual(len(log.output),12)
  self.assertEqual([call.args for call in sleep.call_args_list],[(1,),(2,)]*6)
  self.assertEqual(list(self.root.glob('*.sql')),[])

 def test_readable_but_out_of_scope_statement_is_not_retried(self):
  with patch('weak_early_beta.new_a.publisher.subprocess.run',return_value=self.fake('',1)) as run, \
       patch('weak_early_beta.new_a.publisher.time.sleep') as sleep:
   with self.assertRaisesRegex(RemoteD1Error,'operation_failed'):self.db.query('SELECT 1;')
  run.assert_called_once()
  sleep.assert_not_called()

 def test_empty_batch_has_no_provider_request(self):
  with patch('weak_early_beta.new_a.publisher.subprocess.run',return_value=self.fake('[]')) as run:
   self.assertEqual(self.db.batch([]),[]);run.assert_not_called()
 def test_owner_primary_opt_in_does_not_change_transport(self):
  db=WranglerD1(self.repo,self.root,execute=True,require_primary=True)
  with patch('weak_early_beta.new_a.publisher.subprocess.run',return_value=self.fake(response([]))) as run:
   with self.assertRaisesRegex(RemoteD1Error,'primary_read_unconfirmed'):db.query('SELECT 1')
   self.assertEqual(len(run.call_args.args[0]),4)
   self.assertNotIn('env',run.call_args.kwargs)
 def test_existing_sql_parameter_and_size_guards_remain(self):
  with patch('weak_early_beta.new_a.publisher.subprocess.run') as run:
   with self.assertRaisesRegex(ValueError,'parameters mismatch'):self.db.query('SELECT ?')
   with self.assertRaisesRegex(ValueError,'budget'):self.db.query('SELECT '+('x'*90001))
   run.assert_not_called()


class MemberTransport(PrivateTransportFixture):
 def write_config(self,alter=None):
  source=Path(__file__).resolve().parents[1]/'weak-early-beta-gate/wrangler.jsonc'
  config=json.loads(source.read_text('utf8'))
  if alter:alter(config)
  target=self.repo/'weak-early-beta-gate/wrangler.jsonc'
  target.write_text(json.dumps(config),'utf8')
  return target
 def member(self):return WranglerD1(self.repo,self.root,execute=True,binding='CLOUD_MEMBER_DB')
 def test_member_reads_select_fixed_bridge_mode_and_assert_primary(self):
  self.write_config()
  db=self.member()
  identity='合成\nNEW_A_MEMBER_REFERENCE_V1'
  primary=[{'success':True,'results':[{'member':identity}],'meta':{'served_by_primary':True}}]
  def fake(args,**options):
   self.assertEqual(args[-1],'CLOUD_MEMBER_DB')
   self.assertEqual(Path(args[-2]).read_bytes(),f"SELECT '{identity}' AS member;".encode('utf8'))
   self.assertEqual(options['env']['CLOUDFLARE_API_BASE_URL'],'https://api.cloudflare.com/client/v4')
   return self.fake(json.dumps(primary))
  with patch('weak_early_beta.new_a.publisher.subprocess.run',side_effect=fake):
   self.assertEqual(db.query('SELECT ? AS member',(identity,)),[{'member':identity}])
  with patch('weak_early_beta.new_a.publisher.subprocess.run',return_value=self.fake(response([]))) as run:
   with self.assertRaisesRegex(RemoteD1Error,'primary_read_unconfirmed'):db.query('SELECT 1')
   run.assert_called_once()
  self.assertEqual(list(self.root.glob('*.sql')),[])
 def test_member_import_passes_exact_top_level_config_and_private_file(self):
  config=self.write_config()
  db=self.member()
  identity='合成\nNEW_A_MEMBER_REFERENCE_V1'
  def fake(args,**options):
   self.assertEqual(args[2:7],['d1','execute','CLOUD_MEMBER_DB','--remote','--file'])
   self.assertEqual(args[8:],['--yes','--json','--config',str(config),'--env='])
   self.assertEqual(Path(args[7]).read_bytes(),f"UPDATE t SET v='{identity}';".encode('utf8'))
   self.assertEqual(options['env']['CLOUDFLARE_API_BASE_URL'],'https://api.cloudflare.com/client/v4')
   return self.fake(json.dumps([{'success':True,'results':[{'Total queries executed':1,'Rows read':1,'Rows written':1}],
      'meta':{'rows_read':1,'rows_written':1},'finalBookmark':'SYNTHETIC'}]))
  with patch('weak_early_beta.new_a.publisher.subprocess.run',side_effect=fake):
   self.assertEqual(db.query('UPDATE t SET v=?',(identity,)),[])
  self.assertEqual(list(self.root.glob('*.sql')),[])
 def test_member_state_queries_and_imports_stay_on_the_verified_primary(self):
  config=self.write_config()
  db=WranglerD1(self.repo,self.root,execute=True,binding='CLOUD_MEMBER_STATE_DB')
  self.assertTrue(db.require_primary)
  def fake(args,**options):
   self.assertEqual(options['env']['CLOUDFLARE_API_BASE_URL'],'https://api.cloudflare.com/client/v4')
   if args[1].endswith('wrangler-query.cjs'):
    self.assertEqual(args[-1],'CLOUD_MEMBER_STATE_DB')
    self.assertEqual(Path(args[-2]).read_bytes(),b'SELECT phase FROM new_a_push_gate;')
    return self.fake(json.dumps([{'success':True,'results':[{'phase':'off'}],'meta':{'served_by_primary':True}}]))
   self.assertEqual(args[2:7],['d1','execute','CLOUD_MEMBER_STATE_DB','--remote','--file'])
   self.assertEqual(args[8:],['--yes','--json','--config',str(config),'--env='])
   self.assertEqual(Path(args[7]).read_bytes(),b'INSERT INTO synthetic VALUES (1);')
   return self.fake(json.dumps([{'success':True,'results':[{'Total queries executed':1,'Rows read':1,'Rows written':1}],
      'meta':{'rows_read':1,'rows_written':1},'finalBookmark':'SYNTHETIC'}]))
  with patch('weak_early_beta.new_a.publisher.subprocess.run',side_effect=fake):
   self.assertEqual(db.query('SELECT phase FROM new_a_push_gate'),[{'phase':'off'}])
   self.assertEqual(db.query('INSERT INTO synthetic VALUES (1)'),[])
  with patch('weak_early_beta.new_a.publisher.subprocess.run',return_value=self.fake(response([]))) as run:
   with self.assertRaisesRegex(RemoteD1Error,'primary_read_unconfirmed'):db.query('SELECT 1')
   run.assert_called_once()
  self.assertEqual(list(self.root.glob('*.sql')),[])
 def test_state_binding_never_falls_back_to_owner_or_member_database(self):
  self.write_config()
  def state():return WranglerD1(self.repo,self.root,execute=True,binding='CLOUD_MEMBER_STATE_DB')
  def target(c):return next(d for d in c['d1_databases'] if d['binding']=='CLOUD_MEMBER_STATE_DB')
  db=state()
  with patch('weak_early_beta.new_a.publisher.subprocess.run') as run:
   for change in [lambda c:c['d1_databases'].remove(target(c)),
       lambda c:target(c).update(database_id=c['d1_databases'][0]['database_id']),
       lambda c:target(c).update(database_id=c['d1_databases'][1]['database_id']),
       lambda c:target(c).update(database_name=c['d1_databases'][1]['database_name']),
       lambda c:target(c).update(database_id='unexpected-d1-id'),
       lambda c:target(c).update(migrations_dir='member-migrations'),
       lambda c:target(c).update(remote=True),
       lambda c:target(c).update(database_internal_env='other'),
       lambda c:c['d1_databases'].append({'database_name':'CLOUD_MEMBER_STATE_DB'}),
       lambda c:c['d1_databases'][0].update(preview_database_id=target(c)['database_id']),
       lambda c:c['env']['preview']['d1_databases'].append(target(c))]:
    self.write_config(change)
    with self.assertRaises(ValueError):state()
    for sql in ['SELECT 1','INSERT INTO synthetic VALUES (1)']:
     with self.assertRaises(ValueError):db.query(sql)
   run.assert_not_called()
  self.assertEqual(list(self.root.glob('*.sql')),[])
 def test_member_target_drift_and_unrecognized_binding_stop_before_subprocess(self):
  self.write_config()
  db=self.member()
  with patch('weak_early_beta.new_a.publisher.subprocess.run') as run:
   with self.assertRaisesRegex(ValueError,'unsupported D1 binding'):
    WranglerD1(self.repo,self.root,execute=True,binding='arbitrary-database')
   for change in [lambda c:c.update(name='tentei-kyokuchi-cloud-member-stage'),
       lambda c:c['d1_databases'][1].update(database_id=c['d1_databases'][0]['database_id']),
       lambda c:c['d1_databases'][1].update(database_id='72edf9bf-b033-463b-a053-ff259db17cb5'),
       lambda c:c['d1_databases'][1].update(database_id='00000000-0000-4000-8000-000000000000'),
       lambda c:c['d1_databases'][1].update(database_id=c['d1_databases'][2]['database_id']),
       lambda c:c['d1_databases'][1].update(database_name='tentei-cloud-member-view'),
       lambda c:c['d1_databases'][1].update(preview_database_id=c['d1_databases'][1]['database_id']),
       lambda c:c['d1_databases'][1].update(database_name='other-member-view'),
       lambda c:c['d1_databases'][1].update(database_internal_env='other'),
       lambda c:c['d1_databases'].insert(0,{'database_name':'CLOUD_MEMBER_DB'}),
       lambda c:c['env']['preview']['d1_databases'].append(c['d1_databases'][1])]:
    self.write_config(change)
    with self.assertRaisesRegex(ValueError,'canonical member D1'):self.member()
    for sql in ['SELECT 1','UPDATE t SET v=1']:
     with self.assertRaisesRegex(ValueError,'canonical member D1'):db.query(sql)
   run.assert_not_called()
  self.assertEqual(list(self.root.glob('*.sql')),[])

class ReadOnlyRouting(unittest.TestCase):
 def test_only_single_comment_free_select_is_eligible(self):
  for sql in ['SELECT 1'," SELECT 'semi; quote'' value -- /*' AS note",'select "quoted;name" FROM table_name','SELECT [odd;name] FROM t']:
   with self.subTest(sql=sql):self.assertTrue(is_read_only_select(sql))
 def test_mutation_mixed_comments_and_unterminated_quotes_use_legacy(self):
  for sql in ['INSERT INTO t VALUES (1)','UPDATE t SET v=1','DELETE FROM t','SELECT 1; UPDATE t SET v=1','WITH x AS (SELECT 1) SELECT * FROM x','SELECT 1 -- comment','SELECT 1 /* comment */',"SELECT 'broken",'PRAGMA user_version=2','SELECT 1\0']:
   with self.subTest(sql=sql):self.assertFalse(is_read_only_select(sql))

if __name__=='__main__':unittest.main()
