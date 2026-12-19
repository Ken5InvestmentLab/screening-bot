"""新A専用publish/notify入口。既存タスク・通知先・認証を変更しない。"""
import argparse,datetime,json,os
from pathlib import Path
from .files import private_root,read,atomic_write
from .run import require_activation
from .publisher import WranglerD1,LocalD1,publish_bundle,pointer
from .notifications import notify_day
ROOT=Path(__file__).resolve().parents[2]
def remote_database(root):
 activation=read(Path(root)/'activation.json')
 node=read(ROOT/'.cache/weak_early_beta/daily-runner.config.json')['nodePath'] if activation.get('operational_admission') else 'node'
 return WranglerD1(ROOT,Path(root)/'sql',execute=True,node=node)
def publish(root,db,*,owner_verified=False,operational_verified=False,expected_revision=None):
 run=read(Path(root)/'latest-run.json')
 from .operational_admission import action_context
 admission=action_context(Path(root).resolve().parents[2],date=run.get('latest_session'),run=run,snapshot=read(run['snapshot_file']),required=True) if operational_verified else None
 if run.get('strategy')!='A_BASE' or not run.get('detection_executed'):raise ValueError('completed New A detection required')
 if not operational_verified and not run.get('delayed_recovery'):
  from .fundamentals import publication_readiness,retain_verified_for_publication
  readiness=publication_readiness(root,run,require_attached=False)
  if not readiness['ready']:return readiness
  run=retain_verified_for_publication(Path(root),run)
  readiness=publication_readiness(root,run)
  if not readiness['ready']:return readiness
 context=None
 if run.get('delayed_recovery'):
  from . import delayed_recovery as delayed
  repo=Path(root).resolve().parents[2];snapshot=read(run['snapshot_file'])
  context=delayed.delivery_context(repo,snapshot)
  if run['delayed_recovery']!=snapshot['delayed_recovery'] or not (owner_verified or admission):raise ValueError('approved delayed remote publication required')
  active=pointer(db)
  finite_duplicate=bool(admission and active and active['revision']==context['expected_revision']+1)
  if not finite_duplicate:delayed.assert_publication_pointer(context,active)
 else:finite_duplicate=False
 if finite_duplicate:
  from .publisher import verify_dataset,logical_manifest,publication_receipt
  from .operational_admission import expected_finite_manifest
  stored,manifest=verify_dataset(db,active['dataset_id'])
  if logical_manifest(manifest)!=expected_finite_manifest(Path(root).resolve().parents[2]):raise ValueError('finite partial publication differs')
  receipt=publication_receipt(active,manifest,active['revision'],True,db.external)
 else:receipt=publish_bundle(db,run['bundle_directory'],**({'expected_revision':context['expected_revision']} if context else {'expected_revision':expected_revision} if expected_revision is not None else {}))
 receipt['existing_owner_gate_verified']=owner_verified
 if admission:
  receipt.update(operational_gate_continuity_verified=True,owner_http_observed=False,operational_admission=read(Path(root)/'activation.json')['operational_admission'])
 if context:receipt['delayed_recovery']=run['delayed_recovery']
 if receipt['snapshot_sha256']!=run['snapshot_sha256'] or receipt['source_version']!=run['source_version']:raise ValueError('publication source mismatch')
 atomic_write(Path(root)/'latest-publication.json',receipt);return receipt
def main(argv=None):
 p=argparse.ArgumentParser();sub=p.add_subparsers(dest='command',required=True);pub=sub.add_parser('publish');pub.add_argument('--remote',action='store_true');pub.add_argument('--local',action='store_true');n=sub.add_parser('notify');n.add_argument('--date',required=True);mode=n.add_mutually_exclusive_group();mode.add_argument('--dry-run',action='store_true');mode.add_argument('--reconcile-only',action='store_true');n.add_argument('--report-url',default='');delivery=n.add_mutually_exclusive_group();delivery.add_argument('--late',action='store_true');delivery.add_argument('--allow-late',action='store_true')
 member=sub.add_parser('publish-member')
 member.add_argument('--remote',action='store_true',required=True)
 sub.add_parser('publication-readiness')
 baseline=sub.add_parser('accept-source-baseline')
 baseline.add_argument('--review-file',required=True)
 baseline.add_argument('--review-sha256',required=True)
 editorial=sub.add_parser('correct-fundamentals')
 editorial.add_argument('--review-file',required=True)
 editorial.add_argument('--review-sha256',required=True)
 for command in ['prepare-release','prearm-release']:
  initial=sub.add_parser(command);initial.add_argument('--remote',action='store_true');initial.add_argument('--local',action='store_true');initial.add_argument('--approval-file');initial.add_argument('--code-manifest')
  if command=='prepare-release':initial.add_argument('--bundle',required=True);initial.add_argument('--expected-revision',type=int,default=0)
  else:initial.add_argument('--version-receipt',required=True);initial.add_argument('--expected-revision',type=int,required=True)
 args=p.parse_args(argv);root=private_root(ROOT)
 if args.command=='publication-readiness':
  from .fundamentals import publication_readiness
  require_activation(root,ROOT)
  receipt=publication_readiness(root,read(root/'latest-run.json'),require_attached=False)
  print(json.dumps(receipt,ensure_ascii=False));return receipt
 if args.command=='accept-source-baseline':
  from .files import verify_bootstrap,file_sha
  from .pipeline import Pipeline
  from .source_baseline import register
  require_activation(root,ROOT)
  manifest,files=verify_bootstrap(root)
  pipeline=Pipeline(root/'daily-live.sqlite',read(files['seed']),allow_live=True)
  try:receipt=register(pipeline,args.review_file,args.review_sha256,file_sha(ROOT/'.cache/weak_early_beta/tse_daily.csv'))
  finally:pipeline.close()
  print(json.dumps(receipt,ensure_ascii=False));return receipt
 if args.command=='correct-fundamentals':
  from .fundamental_corrections import register
  require_activation(root,ROOT)
  receipt=register(ROOT,args.review_file,args.review_sha256)
  print(json.dumps(receipt,ensure_ascii=False));return receipt
 if args.command in ['prepare-release','prearm-release']:
  from . import release
  if args.remote==args.local:raise ValueError('choose one preparation target')
  if args.remote:
   if not args.approval_file or not args.code_manifest:raise ValueError('explicit preparation approval and code manifest required')
   approved=release.authorization(root,ROOT,args.approval_file,args.code_manifest);db=WranglerD1(ROOT,root/'sql',execute=True)
  else:approved={'kind':'LOCAL_SYNTHETIC_UNAPPROVED'};db=LocalD1(root/'isolated-owner-d1.sqlite',ROOT/'weak-early-beta-gate/schema/new-a-private.sql')
  try:receipt=release.prepare(root,db,args.bundle,approved,expected_revision=args.expected_revision) if args.command=='prepare-release' else release.prearm(root,db,args.version_receipt,approved,expected_revision=args.expected_revision)
  finally:db.close()
  print(json.dumps(receipt,ensure_ascii=False));return receipt
 if args.command=='publish-member':
  from .member_publication import publish_current_member_view
  config=read(ROOT/'weak-early-beta-gate/wrangler.jsonc')
  if config.get('vars',{}).get('CLOUD_MEMBER_VIEW_ENABLED')!='true':
   raise ValueError('Member publication requires the enabled canonical member view')
  node=read(ROOT/'.cache/weak_early_beta/daily-runner.config.json')['nodePath']
  owner_db=WranglerD1(ROOT,root/'sql',execute=True,node=node,require_primary=True)
  member_db=WranglerD1(ROOT,root/'sql',execute=True,node=node,binding='CLOUD_MEMBER_DB')
  try:receipt=publish_current_member_view(ROOT,owner_db,member_db,node=node)
  finally:
   member_db.close()
   owner_db.close()
  print(json.dumps(receipt,ensure_ascii=False));return receipt
 if args.command=='publish':
  if args.remote==args.local:raise ValueError('choose one publication target')
  if args.remote:
   activated=require_activation(root,ROOT);db=remote_database(root)
  else:db=LocalD1(root/'isolated-owner-d1.sqlite',ROOT/'weak-early-beta-gate/schema/new-a-private.sql')
  try:receipt=publish(root,db,owner_verified=args.remote and not activated.get('operational_admission') if args.remote else False,operational_verified=args.remote and bool(activated.get('operational_admission')) if args.remote else False)
  finally:db.close()
 else:
  require_activation(root,ROOT)
  run=read(root/'latest-run.json')
  from .operational_admission import action_context
  action_context(ROOT,date=args.date,run=run,snapshot=read(run['snapshot_file']),publication=read(root/'latest-publication.json'))
  if run.get('delayed_recovery'):
   from . import delayed_recovery as delayed
   snapshot=read(run['snapshot_file']);publication=read(root/'latest-publication.json');context=delayed.delivery_context(ROOT,snapshot,publication)
   if args.date!=context['target_date']:raise ValueError('delayed notification target mismatch')
   db=remote_database(root)
   try:delayed.assert_published_pointer(context,pointer(db),publication)
   finally:db.close()
  elif not args.dry_run and not args.reconcile_only:
   actual=datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).date().isoformat()
   if args.date!=actual and not (args.late or args.allow_late and args.date<actual):raise ValueError('same actual JST day required')
  receipt=notify_day(root,date=args.date,dry_run=args.dry_run,reconcile_only=args.reconcile_only,report_url=args.report_url or os.environ.get('WEAK_EARLY_BETA_REPORT_URL',''),**({'late':True} if args.late else {'allow_late':True} if args.allow_late else {}))
 print(json.dumps(receipt,ensure_ascii=False));return receipt
if __name__=='__main__':main()
