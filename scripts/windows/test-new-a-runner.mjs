// Exact staged function bodies, local filesystem, injected subprocess/network boundaries only.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import vm from 'node:vm';
import { isDeepStrictEqual } from 'node:util';
import crypto from 'node:crypto';
import { fileURLToPath } from 'node:url';
import { verifyAcceptedWorker } from './weak-early-beta-daily-runner.mjs';
import { dispatchPreparedNotifications } from './new-a-delivery-notifications.mjs';
import { capturePreProviderCacheFailure, repeatedPreProviderCacheFailure, verifyPreProviderCacheRecovery } from './new-a-pre-provider-cache-recovery.mjs';
import { jstDay } from './weak-early-beta-run-journal.mjs';
import { acquireTaskEntryArbitration, assertNoFundamentalOwner } from './task-entry-arbitration.mjs';
import taskRoute from './new-a-task-route.cjs';
const HERE=path.dirname(fileURLToPath(import.meta.url)),ROOT=path.resolve(HERE,'../..');
const source=fs.readFileSync(path.join(HERE,'weak-early-beta-daily-runner.mjs'),'utf8');
const preflight=fs.readFileSync(path.join(HERE,'weak-early-beta-launch-preflight.mjs'),'utf8');
const journalPath=fs.existsSync(path.join(HERE,'weak-early-beta-run-journal.mjs'))?path.join(HERE,'weak-early-beta-run-journal.mjs'):path.join(process.env.NEW_A_READONLY_BASELINE_ROOT||ROOT,'scripts/windows/weak-early-beta-run-journal.mjs');
const journal=fs.readFileSync(journalPath,'utf8');
const hash=s=>crypto.createHash('sha256').update(s).digest('hex');
const privateBase=path.join(ROOT,'.cache/new-a-runner-tests');fs.mkdirSync(privateBase,{recursive:true});
const receipts=[];
const write=(p,v)=>{fs.mkdirSync(path.dirname(p),{recursive:true});fs.writeFileSync(p,JSON.stringify(v));};
function fixture(){const repo=fs.mkdtempSync(path.join(privateBase,'case-')),runtime=path.join(repo,'.cache/runtime');fs.mkdirSync(runtime,{recursive:true});fs.mkdirSync(path.join(repo,'weak-early-beta-gate'));write(path.join(repo,'weak-early-beta-gate/wrangler.jsonc'),{name:'tentei-kyokuchi-cloud'});return{repo,runtime};}
const ordinaryFixture = (head = 'f'.repeat(40)) => ({
 schema: 'NEW_A_ORDINARY_RUNTIME_RELEASE_V1', source_commit: head,
 worker: 'tentei-kyokuchi-cloud', database: 'tentei-cloud-settings',
 version_id: '00000000-0000-4000-8000-000000000019',
 activation_sha256: '1'.repeat(64), build_input_sha256: '2'.repeat(64), policy_sha256: '3'.repeat(64),
 tag: 'cloud-deploy-transition-fixture', ci_run_id: 1234,
});
export function runnerFixture({pending=0,gateAccepted=true,nativeProof=null,nativeInspector=null,dateOverride=null,detected=0,fundamentalOK=true,modelOK=true,fundamentalInvariant=false,approvedWorker=null,failApprovedAt=null,noticeConfigured=false,noticeHost=null,memberPushHost=null,memberPushBoundary=null,discordPreviewFailure=false,discordSendFailure=false,memberEnabled=false,memberDrift=false,memberFailure=false,memberReceiptChange=null,detectFailure=null,fundamentalWaiting=false}={}){
 const {repo,runtime}=fixture(),today=dateOverride||'2026-11-13',head='f'.repeat(40),calls=[];let sent=false;
 const config={repoPath:repo,runtimeDir:runtime,nodePath:'FAKE_NODE_NO_EXEC',pythonPath:'FAKE_PYTHON_NO_EXEC',npmPath:'FAKE_NPM_NO_EXEC',ghPath:'FAKE_GH_NO_EXEC',date:today};
 if(memberEnabled)write(path.join(repo,'weak-early-beta-gate/wrangler.jsonc'),{
  name:'tentei-kyokuchi-cloud',vars:{CLOUD_MEMBER_VIEW_ENABLED:'true'},
 });
 const local=path.join(repo,'.cache/weak_early_beta/new-a-private');fs.mkdirSync(local,{recursive:true});
 if(approvedWorker)write(path.join(local,'activation.json'),{owner_acceptance:{application_id:'4'.repeat(64)}});
 if(noticeConfigured)write(path.join(local,'owner-notice-host.json'),{synthetic:true});
 let metadata={identity:'NEW_A_CLOUD_DAILY_V1',strategy:'A_BASE',entry:'new-a-verified-daily-v1',latest_session:today,selector_rows_latest:detected,detection_executed:true,source_version:'a'.repeat(64),snapshot_sha256:'b'.repeat(64),source_sha256:'c'.repeat(64),dry_run:false};
 if(process.env.NEW_A_REAL_E2E_RECEIPT){const proof=JSON.parse(fs.readFileSync(process.env.NEW_A_REAL_E2E_RECEIPT,'utf8'));assert.equal(proof.passed,true);const bundle=JSON.parse(fs.readFileSync(path.join(proof.private_bundle_directory,'receipt.json'),'utf8'));metadata={...metadata,source_version:bundle.source_version,snapshot_sha256:proof.snapshot_sha256,source_sha256:proof.source_sha256};}
 // No external process is ever created. Optional real receipt is injected by tests below as metadata only.
 const context={fs,path,isDeepStrictEqual,assertNoFundamentalOwner,dispatchPreparedNotifications,structuredClone,console:{log(){},error(){}},process:{pid:1234,platform:'linux',env:{},exitCode:0},Date,JSON,randomUUID:crypto.randomUUID,createHash:crypto.createHash,
  loadDailyConfig:()=>config,readJson:p=>JSON.parse(fs.readFileSync(p,'utf8')),writeJson:write,atomicJson:write,appendEvent:(p,v)=>{fs.mkdirSync(path.dirname(p),{recursive:true});fs.appendFileSync(p,JSON.stringify(v)+'\n');},
  loadDotEnv:()=>{},jstDate:()=>today,jstDay,newATaskPlan:taskRoute.newATaskPlan,parseGitStatus:s=>s.trim()?['dirty']:[],
  probeFundamentalModel:async()=>{assert(detected>0);calls.push({args:['fundamental-model-preflight']});if(!modelOK)throw Error('model unavailable');},
  runNewAFundamentalStage:async({expectedCount})=>{
   assert.equal(expectedCount,detected);calls.push({args:['new-a-fundamental']});
   if(!fundamentalOK||detected>0&&!config.fundamentalConfigPath)throw Object.assign(Error('synthetic analysis failed'),fundamentalInvariant?{}:{cloudFundamentalHeld:true});
   if(detected>0){metadata={...metadata,source_version:'e'.repeat(64)};write(path.join(local,'latest-run.json'),metadata);}
   return {ok:true,status:detected?'COMPLETE':'NO_NEW_SIGNALS',imported:detected,posted:0};
  },drainFundamentalQueue:()=>{throw Error('FUNDAMENTAL_QUEUE_MUST_NOT_RUN');},assertHtmlImports:()=>{throw Error('FUNDAMENTAL_STATE_MUST_NOT_READ');},
  commitGeneratedChanges:()=>{throw Error('GENERATED_GIT_COMMIT_FORBIDDEN');},checkpointJpxRefresh:()=>{throw Error('OLD_TRACKED_JPX_COMMIT_FORBIDDEN');},
  networkFailureDetail:()=>null,waitForNetworkCapacity:async()=>({ok:true,synthetic:true}),waitInShortChunks:async()=>{},verifiedDetectionCache:async()=>({date:today,sha256:metadata.source_sha256}),
  capturePreProviderCacheFailure:(runtime,result,sha)=>capturePreProviderCacheFailure(runtime,JSON.parse(JSON.stringify(result)),sha),
  repeatedPreProviderCacheFailure, verifyPreProviderCacheRecovery,
  npmInvocation:()=>({exe:'FAKE_NPM_NO_EXEC',args:['run','check']}),requireRemoteHead:async()=>head,
  waitForTagWorkflow:async({headSha,tag,listRuns})=>{const runs=await listRuns();assert.equal(runs[0].headSha,headSha);assert.equal(runs[0].headBranch,tag);return runs[0];},verifyLiveWorker:async()=>({synthetic:true,healthOnly:true}),
  verifyAcceptedWorker:async(release,source)=>{
   assert.deepEqual(JSON.parse(JSON.stringify(release)),approvedWorker);assert.equal(source,head);
   calls.push({args:['verify-approved-worker']});
   if(failApprovedAt===calls.filter(call=>call.args[0]==='verify-approved-worker').length)throw Error('synthetic worker drift');
   return {sourceCommit:source,versionId:release.version_id};
  },
  RESEARCH_BRANCH:'research/weak-early-beta',GITHUB_REPOSITORY:'Ken5InvestmentLab/screening-bot',DEPLOY_WORKFLOW:'weak-early-beta-report-deploy.yml',
  run:async(...args)=>context.requireOk(...args),
  requireOk:async(exe,args,options)=>{
   calls.push({exe,args:[...args],pythonFaulthandler:options?.env?.PYTHONFAULTHANDLER,timeoutMs:options?.timeoutMs});
   if(exe==='git'){
    assert(!['add','commit'].includes(args[0]),'No generated files may be committed');
    if(args[0]==='push')assert(/^refs\/tags\/cloud-deploy-daily-/.test(args[2]),'Only the existing code deploy tag is planned');
    if(args[0]==='tag')context.lastTag=args[1];
    return{code:0,stdout:args[0]==='branch'?'research/weak-early-beta':args[0]==='remote'?'https://github.com/Ken5InvestmentLab/screening-bot.git':'',stderr:''};
   }
   if(exe==='FAKE_GH_NO_EXEC')return{code:0,stdout:args[0]==='run'?JSON.stringify(args.includes('--status')?[]:[{headSha:head,headBranch:context.lastTag,status:'completed',conclusion:'success'}]):'',stderr:''};
   if(exe==='FAKE_NPM_NO_EXEC')return{code:0,stdout:'local checks mocked',stderr:''};
   assert.equal(exe,'FAKE_PYTHON_NO_EXEC');
   if(args[2]==='weak_early_beta.new_a.owner_notice_host'){
    assert(noticeHost,'Unconfigured notice host subprocess');
    return noticeHost(args,options);
   }
   if(args[2]==='weak_early_beta.new_a.member_push_host'){
    assert(memberPushHost,'Unconfigured member push subprocess');
    return memberPushHost(args,options);
   }
   if(args[2]==='weak_early_beta.new_a.member_push_boundary'){
    const boundary=JSON.parse(fs.readFileSync(args[4],'utf8'));
    assert.equal(boundary.schema,'NEW_A_DAILY_NOTICE_BOUNDARY_V1');assert.equal(boundary.result.ok,false);
    assert.equal(boundary.progress_sha256,hash(fs.readFileSync(path.join(runtime,'daily-latest.json'))));
    if(memberPushBoundary)return memberPushBoundary(args,options,boundary);
    if(args.includes('--inspect'))return {code:0,stdout:JSON.stringify({status:'pending',common_ready:true,receipt:{eligible:2}})};
    assert(memberPushHost,'Unconfigured member push subprocess');
    const journal={identity:'CLOUD_MEMBER_PUSH_BOUNDARY_DISPATCH_V1',date:boundary.date,
     boundary_sha256:hash(fs.readFileSync(args[4])),plan_sha256:'7'.repeat(64),status:'pending'};
    const directory=path.dirname(args[4]);
    for(const name of ['member-push-dispatch.json','member-push-claimed.json'])fs.writeFileSync(path.join(directory,name),JSON.stringify(journal),{flag:'wx'});
    const response=await memberPushHost(args,options),legacy=JSON.parse(response.stdout);
    const keys=['accepted','suppressed','rejected','expired','unknown'];
    const valid=legacy.status==='verified'&&legacy.counts&&keys.every(key=>Number.isSafeInteger(legacy.counts[key])&&legacy.counts[key]>=0)&&legacy.counts.unknown===0;
    fs.writeFileSync(path.join(directory,'member-push-result.json'),JSON.stringify({...journal,status:legacy.status==='disabled'?'disabled':valid?'complete':'unknown',...(valid?{counts:legacy.counts}:{})}),{flag:'wx'});
    return {code:0,stdout:JSON.stringify({status:legacy.status==='disabled'?'disabled':valid?'complete':'unknown',common_ready:true,receipt:valid?{counts:legacy.counts}:{}})};
   }
   if(args.includes('inspect-worker'))return{code:0,stdout:JSON.stringify(approvedWorker),stderr:''};
   if(args[1]==='weak_early_beta.new_a.native_recovery'){
    const active=JSON.parse(fs.readFileSync(path.join(runtime,'daily-latest.json'),'utf8'));
    assert.equal(args[7],active.startedAt,'bind inspector to the newly written live progress, not the old terminal latest');
    assert.equal(args[8],String(active.pid));assert.equal(active.stage,'detection');assert.equal(active.completedAt,undefined);
    assert.equal(fs.readFileSync(path.join(runtime,'daily.lock'),'utf8'),active.startedAt);
    const preserved=JSON.parse(fs.readFileSync(args[4],'utf8'));assert.equal(active.originalRunId,preserved.originalRunId||preserved.startedAt);
    return nativeInspector?nativeInspector(args):{code:0,stdout:JSON.stringify(nativeProof),stderr:''};
   }
   if(args.includes('is-business-day'))return{code:0,stdout:'{"business_day":true}',stderr:''};
   if(args.includes('system-log'))return{code:0,stdout:'{"synthetic":true}',stderr:''};
   if(args.includes('weak_early_beta.new_a.fundamentals')&&args.includes('prepare'))return{code:0,
    stdout:JSON.stringify({claimed:detected,claimPath:path.join(local,'synthetic-claim.json'),reportsPath:path.join(local,'synthetic-reports.json')}),stderr:''};
   if(args.includes('publication-readiness')){
    const ready=detected===0||fundamentalOK&&modelOK&&Boolean(config.fundamentalConfigPath);
    return{code:0,stdout:JSON.stringify({schema:'NEW_A_LOCAL_PUBLICATION_FUNDAMENTALS_V1',date:today,
     snapshot_sha256:metadata.snapshot_sha256,required:detected,verified:ready?detected:0,ready,
     status:ready?(detected?'COMPLETE':'NO_NEW_SIGNALS'):'WAITING_FOR_FUNDAMENTALS',published:false,notifications_sent:0}),stderr:''};
   }
   if(args[1]==='weak_early_beta.cli'&&args[2]==='daily'){
    const error=detectFailure?.(args,options);
    if(error)throw error;
    assert(args.includes('--strategy')&&args[args.indexOf('--strategy')+1]==='new-a');write(path.join(local,'latest-run.json'),metadata);return{code:0,stdout:JSON.stringify(metadata),stderr:''};
   }
   if(args[1]==='weak_early_beta.cli'&&args[2]==='report'){assert(args.includes('new-a'));return{code:0,stdout:'{"data_free_frame":true}',stderr:''};}
   if(args.some(a=>a.endsWith('build-canonical-input.py')))return{code:0,stdout:'{"privateInputsRead":0}',stderr:''};
   if(args[1]==='weak_early_beta.new_a.cli'&&args[2]==='publish'){
    // This is a synthetic production-shape projection, never a remote D1 publication.
    const publication={schema:'SYNTHETIC_OWNER_PUBLICATION_FOR_RUNNER_TEST',published:true,active_readback_verified:true,existing_owner_gate_verified:gateAccepted,dataset_id:'a-'+'d'.repeat(24),revision:7,as_of:today,source_version:metadata.source_version,snapshot_sha256:metadata.snapshot_sha256};write(path.join(local,'latest-publication.json'),publication);return{code:0,stdout:JSON.stringify(publication),stderr:''};
   }
   if(args[2]==='weak_early_beta.new_a.cli'&&args[3]==='publish-member'){
    assert(memberEnabled&&args.includes('--remote'));
    if(memberFailure)throw Error('synthetic member publication process failed');
    const owner=JSON.parse(fs.readFileSync(path.join(local,'latest-publication.json'),'utf8'));
    const source={
     status:'READY',dataset_id:owner.dataset_id,revision:memberDrift?owner.revision+1:owner.revision,
     as_of:owner.as_of,source_version:owner.source_version,
    };
    const receipt={schema:'NEW_A_MEMBER_PUBLICATION_V1',published:true,projection_sha256:'7'.repeat(64),parts:4,
     active_readback_verified:true,worker_version_id:approvedWorker.version_id,source};
    memberReceiptChange?.(receipt);
    return{code:0,stdout:JSON.stringify(receipt),stderr:''};
   }
   if(args[1]==='weak_early_beta.new_a.cli'&&args[2]==='notify'){
    if(args.includes('--dry-run')&&!sent&&discordPreviewFailure)throw Error('isolated Discord preview unavailable');
    if(!args.includes('--dry-run')&&discordSendFailure)throw Error('isolated Discord send unknown');
    if(fundamentalWaiting)return{code:0,stdout:JSON.stringify({date:today,dry_run:args.includes('--dry-run'),status:'WAITING_FOR_FUNDAMENTALS',
     signal_notifications:0,completion_notifications:0,pending_discord_messages:null,external_sends:0,
     notification_staged:false,new_discord_messages:0,existing_outbox_checked:false,
     fundamental_readiness:{schema:'NEW_A_NOTIFICATION_FUNDAMENTALS_V1',date:today,ready:false,status:'WAITING_FOR_FUNDAMENTALS',required:detected,verified:0}}),stderr:''};
    const dry=args.includes('--dry-run'),n=sent?0:pending;if(!dry)sent=true;return{code:0,stdout:JSON.stringify({date:today,dry_run:dry,signal_notifications:n,completion_notifications:n?1:0,pending_discord_messages:dry&&n?1:0,external_sends:!dry&&n?1:0,synthetic:true}),stderr:''};
   }
   throw Error('Unexpected subprocess boundary: '+exe+' '+args.slice(0,3).join(' '));
  }};
 vm.createContext(context);
 vm.runInContext(journal.slice(journal.indexOf('export function recoveryPlan')).replace('export function','function'),context);
 const reconcile=source.slice(source.indexOf('function assertNotificationReceipt'),source.indexOf('function assertValidatedFundamentalOutput'));
 vm.runInContext(reconcile,context);const body=source.slice(source.indexOf('async function main('),source.indexOf('if (process.argv[1]',source.indexOf('async function main(')));vm.runInContext(body+'\nglobalThis.runnerMain=main;',context);
 return{context,calls,config,repo,runtime,today,async run(){await context.runnerMain(path.join(repo,'synthetic-daily-config.json'));return JSON.parse(fs.readFileSync(path.join(runtime,'daily-latest.json'),'utf8'));}};
}
test('New A main finishes without fundamental config, model, queue or generated commit',async()=>{
 const f=runnerFixture();assert.equal(f.config.fundamentalConfigPath,undefined);const result=await f.run();assert.equal(result.ok,true);assert.equal(result.fundamental.status,'NO_NEW_SIGNALS');assert.equal(result.generatedFilesSent,0);assert.equal(result.new_a.owner_publication_verified,true);assert(f.calls.some(c=>c.args.includes('weak_early_beta.new_a.cli')&&c.args.includes('publish')));assert(!f.calls.some(c=>c.args.includes('notify-day')));assert(!f.calls.some(c=>c.args.includes('add')||c.args.includes('commit')));receipts.push({case:'main_fundamental_unconfigured',passed:true,subprocesses:f.calls.length});
 const before=fs.readFileSync(path.join(f.runtime,'daily-latest.json'),'utf8'),calls=f.calls.length;await f.context.runnerMain(path.join(f.repo,'synthetic-daily-config.json'));assert.equal(f.calls.length,calls);assert.equal(fs.readFileSync(path.join(f.runtime,'daily-latest.json'),'utf8'),before);receipts.push({case:'direct_main_same_day_completion_no_repeat',passed:true});
});
test('Fundamental analysis covers the current batch before report and publication',async()=>{
 const f=runnerFixture({detected:2});f.config.fundamentalConfigPath='SYNTHETIC';
 const result=await f.run();
 assert.equal(result.ok,true);assert.equal(result.fundamental.imported,2);assert.equal(result.fundamental.posted,0);
 const before=f.calls.findIndex(c=>c.args.includes('fundamental-model-preflight'));
 const detection=f.calls.findIndex(c=>c.args.includes('daily')&&c.args.includes('--strategy'));
 const analysis=f.calls.findIndex(c=>c.args.includes('new-a-fundamental'));
 const publish=f.calls.findIndex(c=>c.args.includes('publish'));
 assert(before>=0&&before<detection&&detection<analysis&&analysis<publish);
 assert.equal(result.new_a.source_version,'e'.repeat(64));
});
test('Fundamental research failure preserves detection and stops before all publication',async()=>{
 const f=runnerFixture({detected:2,fundamentalOK:false});f.config.fundamentalConfigPath='SYNTHETIC';
 const result=await f.run();
 assert.equal(result.ok,false);assert.equal(result.fundamental.status,'HELD');
 assert.equal(result.status,'WAITING_FOR_FUNDAMENTALS');assert.equal(result.dataPublicationComplete,false);
 assert.equal(result.fundamental.claimRetained,true);
 assert.equal(f.calls.filter(c=>c.args.includes('daily')&&c.args.includes('--strategy')).length,1);
 assert(!f.calls.some(c=>c.args.includes('publish')||c.args.includes('publish-member')||c.args.includes('notify')));
});

test('Missing fundamental configuration retains a claim and never publishes nonzero detections',async()=>{
 const f=runnerFixture({detected:2});
 const result=await f.run();
 assert.equal(result.status,'WAITING_FOR_FUNDAMENTALS');
 assert.equal(result.fundamental.claimRetained,true);assert.equal(result.fundamentalClaim.claimed,2);
 assert(f.calls.some(c=>c.args.includes('weak_early_beta.new_a.fundamentals')&&c.args.includes('prepare')));
 assert(!f.calls.some(c=>c.args.includes('publish')||c.args.includes('publish-member')||c.args.includes('notify')));
});

test('Unpublished held research waits without member publication, send or repeated detection',async()=>{
 const f=runnerFixture({detected:2,pending:2,fundamentalOK:false,fundamentalWaiting:true,
  approvedWorker:ordinaryFixture(),memberEnabled:true,noticeConfigured:true});
 f.config.fundamentalConfigPath='SYNTHETIC';
 const result=await f.run();
 assert.equal(result.ok,false);assert.equal(result.status,'WAITING_FOR_FUNDAMENTALS');
 assert.equal(result.dataPublicationComplete,false);assert.equal(result.fundamental.status,'HELD');
 assert.equal(result.memberPublication,undefined);assert.equal(result.notifications.external_sends,0);
 assert.equal(result.publicationReadiness.ready,false);assert.equal(result.error,undefined);
 assert.equal(f.context.process.exitCode,0);
 const notifications=f.calls.filter(c=>c.args.includes('notify'));
 assert.equal(notifications.length,0);
 assert(!f.calls.some(c=>c.args.includes('publish')||c.args.includes('publish-member')));
 assert(!f.calls.some(c=>c.args.includes('weak_early_beta.new_a.owner_notice_host')));
 assert(!f.calls.some(c=>c.args.includes('system-log')&&c.args.includes('error')));
 assert.equal(fs.existsSync(stagingPath(f.runtime,result)),false);
 assert.equal(f.calls.filter(c=>c.args.includes('daily')&&c.args.includes('--strategy')).length,1);
 const frozen=fs.readFileSync(path.join(f.runtime,'daily-latest.json'),'utf8'),count=f.calls.length;
 assert.deepEqual(await f.run(),result);
 assert.equal(fs.readFileSync(path.join(f.runtime,'daily-latest.json'),'utf8'),frozen);
 assert.equal(f.calls.length,count,'directmain keeps the unpublished WAITING snapshot without replay');
});
test('Health success alone cannot complete owner publication or trigger notify',async()=>{
 const f=runnerFixture({gateAccepted:false});const result=await f.run();assert.equal(result.ok,false);assert(!f.calls.some(c=>c.args.includes('weak_early_beta.new_a.cli')&&c.args.includes('notify')));receipts.push({case:'owner_proof_required_beyond_health',passed:true});
});
test('Existing notification preview-send-reconcile ordering is kept with synthetic callbacks',async()=>{
 const f=runnerFixture({pending:1});assert.equal((await f.run()).ok,true);const notify=f.calls.filter(c=>c.args.includes('weak_early_beta.new_a.cli')&&c.args.includes('notify'));assert.equal(notify.length,3);assert(notify[0].args.includes('--dry-run'));assert(!notify[1].args.includes('--dry-run'));assert(notify[2].args.includes('--dry-run'));receipts.push({case:'new_a_notify_order',passed:true,realExternalCalls:0});
});

test('Transition-approved daily work reuses the exact checked Worker before publication and send',async()=>{
 const approvedWorker=ordinaryFixture(),f=runnerFixture({approvedWorker,pending:1});
 const result=await f.run();
 assert.equal(result.ok,true);
 assert.equal(result.deployment.reusedApprovedCodeOnly,true);
 assert.equal(result.deployment.versionId,approvedWorker.version_id);
 assert.equal(result.deployment.run.databaseId,approvedWorker.ci_run_id);
 assert(!f.calls.some(({args})=>args[0]==='tag'||args[0]==='push'));
 const probes=f.calls.flatMap(({args},i)=>args[0]==='verify-approved-worker'?[i]:[]);
 const firstStarted=f.calls.findIndex(({args})=>args.includes('system-log')&&args.includes('started'));
 const publish=f.calls.findIndex(({args})=>args.includes('publish'));
 const sent=f.calls.findIndex(({args})=>args.includes('notify')&&!args.includes('--dry-run'));
 const inspections=f.calls.filter(({args})=>args.includes('inspect-worker'));
 assert.equal(inspections.length,4);
 assert(inspections.every(({timeoutMs})=>timeoutMs===300_000));
 assert.equal(probes.length,4);
 assert(probes[0]<firstStarted&&probes[2]<publish&&publish<probes[3]&&probes[3]<sent);
});

test('Role-limited daily publishes only the matching owner generation to the member view',async()=>{
 const f=runnerFixture({approvedWorker:ordinaryFixture(),memberEnabled:true,pending:1});
 const result=await f.run();
 assert.equal(result.ok,true);
 assert.equal(result.memberPublication.published,true);
 assert.equal(result.memberPublication.source.dataset_id,result.new_a.dataset_id);
 const notify=f.calls.findIndex(({args})=>args.includes('notify')&&!args.includes('--dry-run'));
 const member=f.calls.findIndex(({args})=>args.includes('publish-member'));
 const previews=f.calls.flatMap(({args},i)=>args.includes('notify')?[i]:[]);
 assert(member>=0&&member<notify&&previews.every(i=>i>member));
 assert.equal(f.calls[member].timeoutMs,30*60_000);
 assert.equal(f.calls.filter(({args})=>args.includes('publish-member')).length,1);
});

test('Role-limited daily cannot enter detection without an exact approved Worker',async()=>{
 const f=runnerFixture({memberEnabled:true});
 const result=await f.run();
 assert.equal(result.ok,false);
 assert.match(result.error,/requires an exact approved Worker/);
 assert(!f.calls.some(({args})=>args.includes('daily')||args.includes('publish')||args.includes('publish-member')));
});

test('Member generation mismatch prevents preview and send and never replays owner work',async()=>{
 const f=runnerFixture({approvedWorker:ordinaryFixture(),memberEnabled:true,memberDrift:true,pending:1});
 const result=await f.run();
 assert.equal(result.ok,false);
 assert.equal(result.stage,'member-data-publication');
 assert.equal(result.new_a.owner_publication_verified,true);
 assert.equal(result.memberPublication.status,'reconcile-required');
 assert.match(result.error,/member publication readback mismatch/);
 assert(!f.calls.some(({args})=>args.includes('notify')));
 assert.equal(f.calls.filter(({args})=>args.includes('system-log')&&args.includes('error')).length,1);
 const count=f.calls.length,terminal=fs.readFileSync(path.join(f.runtime,'daily-latest.json'),'utf8');
 await f.run();
 assert(f.calls.slice(count).every(({args})=>args.includes('system-log')&&args.includes('error')));
 assert.equal(fs.readFileSync(path.join(f.runtime,'daily-latest.json'),'utf8'),terminal);
});

test('Member publication process failure announces neither success nor a stale dashboard',async()=>{
 const f=runnerFixture({approvedWorker:ordinaryFixture(),memberEnabled:true,memberFailure:true,pending:1});
 const result=await f.run();
 assert.equal(result.ok,false);assert.equal(result.stage,'member-data-publication');
 assert.equal(result.memberPublication.status,'reconcile-required');
 assert(!f.calls.some(({args})=>args.includes('notify')));
 assert.equal(f.calls.filter(({args})=>args.includes('daily')&&args.includes('--strategy')).length,1);
});

test('Member publication must be current, confirmed, READY and bound to the accepted Worker',async()=>{
 const changes=[r=>r.published=false,r=>r.active_readback_verified=false,r=>r.source.status='STAGING',
  r=>r.source.as_of='2026-11-12',r=>r.source.source_version='9'.repeat(64),r=>r.source.dataset_id='another',
  r=>r.worker_version_id='00000000-0000-4000-8000-000000000020',r=>r.projection_sha256='invalid',r=>r.parts=0];
 for(const memberReceiptChange of changes){
  const f=runnerFixture({approvedWorker:ordinaryFixture(),memberEnabled:true,memberReceiptChange,pending:1});
  const result=await f.run();
  assert.equal(result.ok,false);assert.equal(result.memberPublication.status,'reconcile-required');
  assert(!f.calls.some(({args})=>args.includes('notify')));
 }
});


function previousCacheOom(options, completedAt) {
  write(options.log + '.process.json', {
    identity: 'CLOUD_CHILD_PROCESS_V1', pid: 2468, completedAt, status: 'exited', code: 1,
  });
  fs.writeFileSync(options.log + '.stderr', JSON.stringify({
    identity: 'NEW_A_PRE_PROVIDER_CACHE_FAILURE_V1', phase: 'previous-cache-read', reason: 'memory',
  }) + '\n');
  return new Error('detect-1 failed; inspect bounded local logs');
}

async function preparePreProviderRecovery(options = {}) {
  let attempt = 0;
  // The importing admission suite freezes global Date. Keep this fixture's
  // original run, child exit, task-entry claim and resume chronologically distinct.
  // This is test-only; production continues to require genuine ordered receipts.
  let now = '2026-12-30T08:00:00.000Z';
  const advance = () => { now = new Date(Date.parse(now) + 1000).toISOString(); return now; };
  const { repeatOom = false, ...fixtureOptions } = options;
  const f = runnerFixture({ dateOverride: jstDay(new Date(now)), approvedWorker: ordinaryFixture(), ...fixtureOptions,
    detectFailure(args, childOptions) {
      assert(args.includes('--refresh-live'));
      return ++attempt === 1 || repeatOom ? previousCacheOom(childOptions, advance()) : null;
    },
  });
  f.context.Date = class extends Date {
    constructor(...args) { super(...(args.length ? args : [now])); }
    static now() { return Date.parse(now); }
  };
  const prior = await f.run();
  assert.equal(prior.stage, 'detection');
  const key = prior.startedAt.replace(/[^0-9TZ-]/g, '');
  const receipt = path.join(f.runtime, `recovery-input-${key}.json`);
  write(receipt, prior);
  const claim = path.join(f.runtime, `recovery-${key}.json`);
  write(claim, { invocation: advance().replace(/[:.]/g, '-') + '-' + crypto.randomUUID(),
    priorStartedAt: prior.startedAt, preProviderSourceSha256: 'c'.repeat(64) });
  return { f, prior, async resume() {
    const before = f.calls.length;
    advance();
    await f.context.runnerMain(path.join(f.repo, 'synthetic-daily-config.json'), { resumeReceipt: receipt });
    const resumed = JSON.parse(fs.readFileSync(path.join(f.runtime, 'daily-latest.json'), 'utf8'));
    return { resumed, calls: f.calls.slice(before) };
  } };
}

test('verified pre-provider OOM continues the original run with one first live acquisition', async () => {
  const { f, prior, resume } = await preparePreProviderRecovery({ noticeConfigured: true });
  assert.equal(prior.preProviderCacheFailure.schema, 'CLOUD_ORDINARY_PRE_PROVIDER_FAILURE_V1');
  assert.equal(prior.preProviderCacheFailure.sourceSha256, 'c'.repeat(64));
  assert.deepEqual(prior.systemLogEvents, ['started', 'error']);
  assert(!f.calls.some(({ args }) => args.includes('publish') || args.includes('notify')));
  const { resumed, calls } = await resume();
  assert.equal(resumed.ok, true);
  assert.equal(resumed.originalRunId, prior.startedAt);
  assert.deepEqual(resumed.preProviderRecovery, prior.preProviderCacheFailure);
  assert.equal(calls.filter(({ args }) => args.includes('--refresh-live')).length, 1);
  assert(!calls.some(({ args }) => args.includes('weak_early_beta.new_a.native_recovery') || args.includes('started')));
  assert(!calls.some(({ args }) => args.includes('weak_early_beta.new_a.owner_notice_host')));
});

test('pre-provider recovery deduplicates a repeated OOM but still reports a new publication failure', async () => {
  const repeated = await preparePreProviderRecovery({ repeatOom: true });
  const duplicate = await repeated.resume();
  assert.equal(duplicate.resumed.ok, false);
  assert.equal(duplicate.resumed.stage, 'detection');
  assert.equal(duplicate.resumed.preProviderCacheFailure, undefined);
  assert(!duplicate.calls.some(({ args }) => args.includes('system-log') && args.includes('error')));

  const downstream = await preparePreProviderRecovery({ gateAccepted: false });
  const different = await downstream.resume();
  assert.equal(different.resumed.ok, false);
  assert.equal(different.resumed.stage, 'private-data-publication');
  assert(different.calls.some(({ args }) => args.includes('system-log') && args.includes('error')));
});

test('a stale pre-provider handoff cannot reacquire after another run updates the latest receipt', async () => {
  const { f, prior, resume } = await preparePreProviderRecovery();
  const observed = { ...prior, startedAt: 'other-run', originalRunId: prior.startedAt };
  const filesystem = Object.create(fs);
  filesystem.writeFileSync = (file, ...args) => {
    fs.writeFileSync(file, ...args);
    if (file === path.join(f.runtime, 'daily.lock')) write(path.join(f.runtime, 'daily-latest.json'), observed);
  };
  f.context.fs = filesystem;
  const { resumed, calls } = await resume();
  assert.deepEqual(resumed, observed);
  assert.equal(calls.length, 0);
});

test('a missing optional memory-failure fingerprint does not block direct ordinary acquisition', async () => {
  const f = runnerFixture({ approvedWorker: ordinaryFixture() });
  f.context.verifiedDetectionCache = async () => { throw new Error('unavailable optional source fingerprint'); };
  const result = await f.run();
  assert.equal(result.ok, true);
  assert.equal(result.preProviderCacheFailure, undefined);
  assert.equal(f.calls.filter(({ args }) => args.includes('--refresh-live')).length, 1);
});

const stagingPath = (runtime, result) => path.join(runtime,`daily-${result.startedAt.replace(/[:.]/g,'-')}`,'owner-notices-staging.json');
const dispatchPath = (runtime, result) => path.join(path.dirname(stagingPath(runtime,result)), result.notificationDispatch?'member-push-dispatch-compat.json':'member-push-dispatch.json');
const pushReady = receipt => Object.assign(receipt, {same_generation_replay:false, notice_plan_sha256:'a'.repeat(64)});
const pushCalls = calls => calls.filter(({args})=>args.includes('weak_early_beta.new_a.member_push_host')||args.includes('weak_early_beta.new_a.member_push_boundary')&&!args.includes('--inspect'));

test('Member push starts before terminal completion and owner staging, alongside Discord without replay',async()=>{
 const counts={accepted:2,suppressed:1,rejected:0,expired:0,unknown:0};
 const f=runnerFixture({approvedWorker:ordinaryFixture(),memberEnabled:true,pending:1,memberReceiptChange:pushReady,
  noticeConfigured:true,noticeHost:async()=>{throw Error('isolated owner staging failure');},
  memberPushHost:async(args,options)=>{
   const boundary=JSON.parse(fs.readFileSync(args[4],'utf8')),terminal=boundary.result;
   assert.equal(options.cwd,f.repo);
   assert.equal(terminal.ok,false);
   assert.equal(terminal.notificationPreview.dry_run,true);
   assert.equal(fs.readFileSync(path.join(f.runtime,'daily.lock'),'utf8'),terminal.startedAt);
   assert(!fs.existsSync(stagingPath(f.runtime,terminal)));
   assert.equal(JSON.parse(fs.readFileSync(path.join(path.dirname(args[4]),'member-push-dispatch.json'),'utf8')).identity,'CLOUD_MEMBER_PUSH_BOUNDARY_DISPATCH_V1');
   assert.equal(boundary.progress_sha256,hash(fs.readFileSync(path.join(f.runtime,'daily-latest.json'))));
   return{code:0,stdout:JSON.stringify({status:'verified',counts})};
  }});
 const result=await f.run();
 const receipt=JSON.parse(fs.readFileSync(dispatchPath(f.runtime,result),'utf8'));
 assert.equal(result.ok,true);
 assert.equal(receipt.status,'verified');
 const directory=path.dirname(dispatchPath(f.runtime,result));
 const actual=JSON.parse(fs.readFileSync(path.join(directory,'member-push-dispatch.json'),'utf8'));
 assert.equal(actual.identity,'CLOUD_MEMBER_PUSH_BOUNDARY_DISPATCH_V1');assert.equal(actual.status,'pending');
 assert.equal(JSON.parse(fs.readFileSync(path.join(directory,'member-push-result.json'),'utf8')).status,'complete');
 assert.deepEqual(receipt.counts,counts);
 assert.deepEqual(await f.run(),result);
 assert.equal(pushCalls(f.calls).length,1);
 assert(!fs.existsSync(path.join(f.runtime,'daily.lock')));
});

test('Member push failure or missing counts cannot fail or replay the successful daily',async()=>{
 for(const failure of ['timeout','unknown','missing','disabled','held']){
  const f=runnerFixture({approvedWorker:ordinaryFixture(),memberEnabled:true,pending:1,
   memberReceiptChange:receipt=>{pushReady(receipt);if(failure==='held')delete receipt.notice_plan_sha256;},
   memberPushHost:async()=>{
    if(failure==='timeout')throw Error('private fixture must not appear in receipt');
    const summary=failure==='disabled'?{status:'disabled'}:{status:'verified'};
    if(failure==='unknown')summary.counts={accepted:1,suppressed:0,expired:0,rejected:0,unknown:1};
    return{code:0,stdout:JSON.stringify(summary)};
   }});
  const result=await f.run();
  const raw=fs.readFileSync(dispatchPath(f.runtime,result),'utf8');
  assert.equal(result.ok,true);
  assert.equal(result.notifications.external_sends,1);
  assert.equal(JSON.parse(raw).status,['disabled','held'].includes(failure)?failure:'reconcile-required');
  assert.equal(JSON.parse(raw).counts,undefined);
  assert(!raw.includes('private fixture'));
  assert.deepEqual(await f.run(),result);
  assert.equal(pushCalls(f.calls).length,failure==='held'?0:1);
 }
});

test('Publication replay, failed publication and incomplete analysis cannot issue member push',async()=>{
 for(const options of [{memberReceiptChange:receipt=>{pushReady(receipt);receipt.same_generation_replay=true;}},
                       {memberFailure:true},{memberDrift:true},{fundamentalWaiting:true}]){
  const f=runnerFixture({approvedWorker:ordinaryFixture(),memberEnabled:true,memberReceiptChange:pushReady,...options});
  const result=await f.run();
  assert.equal(pushCalls(f.calls).length,0);
  assert(!fs.existsSync(dispatchPath(f.runtime,result)));
 }
});

const verifiedPush = async () => ({code:0,stdout:JSON.stringify({
 status:'verified',counts:{accepted:1,suppressed:0,rejected:0,expired:0,unknown:0},
})});

test('a Discord-only preview or send failure cannot suppress verified Web delivery',async()=>{
 for(const phase of ['preview','send']){
  const f=runnerFixture({approvedWorker:ordinaryFixture(),memberEnabled:true,pending:1,memberReceiptChange:pushReady,
   memberPushHost:verifiedPush,discordPreviewFailure:phase==='preview',discordSendFailure:phase==='send'});
  const result=await f.run();
  assert.equal(result.ok,false);assert.equal(result.notificationsComplete,false);
  assert.equal(result.notificationDispatch.channels.web_push.status,'complete');
  assert.equal(pushCalls(f.calls).length,1);
  assert.equal(JSON.parse(fs.readFileSync(dispatchPath(f.runtime,result),'utf8')).status,'verified');
 }
});

test('a shared boundary failure blocks both sends, while Web-only failure leaves Discord intact',async()=>{
 for(const common_ready of [false,true]){
  const f=runnerFixture({approvedWorker:ordinaryFixture(),memberEnabled:true,pending:1,memberReceiptChange:pushReady,
   memberPushBoundary:async()=>({code:0,stdout:JSON.stringify({status:'unknown',common_ready,receipt:{code:'fixture'}})})});
  const result=await f.run();
  assert.equal(result.ok,common_ready);assert.equal(result.notificationsComplete,false);
  assert.equal(f.calls.filter(c=>c.args.includes('notify')&&!c.args.includes('--dry-run')).length,common_ready?1:0);
  assert.equal(pushCalls(f.calls).length,0);
 }
});

test('missing common-readiness proof cannot be treated as a successful Web preparation',async()=>{
 const f=runnerFixture({approvedWorker:ordinaryFixture(),memberEnabled:true,pending:1,memberReceiptChange:pushReady,
  memberPushBoundary:async()=>({code:0,stdout:JSON.stringify({status:'pending',receipt:{}})})});
 const result=await f.run();
 assert.equal(result.ok,false);assert.equal(result.notificationsComplete,false);
 assert.equal(result.notificationDispatch.status,'COMMON_BLOCKED');
 assert.equal(f.calls.filter(c=>c.args.includes('notify')&&!c.args.includes('--dry-run')).length,0);
 assert.equal(pushCalls(f.calls).length,0);
});

test('confirmed zero Web recipients or an already-sent Web history never invokes its sender',async()=>{
 for(const receipt of [{eligible:0,counts:{accepted:0,suppressed:0,rejected:0,expired:0,unknown:0}}, {already_sent:true}]){
  const f=runnerFixture({approvedWorker:ordinaryFixture(),memberEnabled:true,pending:1,memberReceiptChange:pushReady,
   memberPushBoundary:async(args)=>{
    assert(args.includes('--inspect'));
    return {code:0,stdout:JSON.stringify({status:'complete',common_ready:true,receipt})};
   }});
  const result=await f.run();assert.equal(result.ok,true);assert.equal(result.notificationsComplete,true);
  assert.equal(result.notifications.external_sends,1);assert.equal(pushCalls(f.calls).length,0);
 }
});

test('an existing Web reservation remains unchanged and cannot be resent or overwritten by compatibility output',async()=>{
 let journalPath,original;
 const f=runnerFixture({approvedWorker:ordinaryFixture(),memberEnabled:true,pending:1,
  memberReceiptChange:receipt=>{
   pushReady(receipt);
   const directory=fs.readdirSync(f.runtime).find(name=>name.startsWith('daily-')&&name!=='daily-latest.json');
   journalPath=path.join(f.runtime,directory,'member-push-dispatch.json');
   original=JSON.stringify({identity:'CLOUD_MEMBER_PUSH_DISPATCH_V1',status:'pending',date:f.today});
   fs.writeFileSync(journalPath,original,{flag:'wx'});
  },memberPushBoundary:async args=>{
   assert(args.includes('--inspect'));
   assert.equal(fs.readFileSync(journalPath,'utf8'),original);
   return {code:0,stdout:JSON.stringify({status:'unknown',common_ready:true,receipt:{code:'PRIOR_RESERVATION'}})};
  }});
 const result=await f.run();
 assert.equal(result.ok,true);assert.equal(result.notificationsComplete,false);assert.equal(pushCalls(f.calls).length,0);
 assert.equal(fs.readFileSync(journalPath,'utf8'),original);
 assert.equal(JSON.parse(fs.readFileSync(dispatchPath(f.runtime,result),'utf8')).status,'reconcile-required');
});

test('An uninterrupted ordinary publication can cross both JST and UTC midnight',async()=>{
 let now = '2026-12-30T08:00:00.000Z';
 const f = runnerFixture({dateOverride:'2026-12-30',approvedWorker:ordinaryFixture(),memberEnabled:true,
  memberPushHost:verifiedPush,
  memberReceiptChange:receipt => { pushReady(receipt); now = '2026-12-31T01:00:00.000Z'; },
 });
 f.context.Date = class extends Date {
  constructor(...args) { super(...(args.length ? args : [now])); }
 };
 f.context.jstDate = () => jstDay(new Date(now));
 const result = await f.run();
 assert.equal(result.ok,true);
 assert.equal(result.completedAt,now);
 assert.equal(result.date,'2026-12-30');
 assert.equal(pushCalls(f.calls).length,1);
 const dispatch=JSON.parse(fs.readFileSync(dispatchPath(f.runtime,result),'utf8'));
 assert.equal(dispatch.date,result.date);
 assert.equal(dispatch.status,'verified');
});

test('A verified pre-provider retry hands off its first publication once',async()=>{
 const {f,resume}=await preparePreProviderRecovery({memberEnabled:true,memberReceiptChange:pushReady,memberPushHost:verifiedPush});
 const {resumed,calls}=await resume();
 assert.equal(resumed.ok,true);
 assert.equal(resumed.memberPublication.published,true);
 assert.equal(pushCalls(calls).length,1);
 assert.equal(JSON.parse(fs.readFileSync(dispatchPath(f.runtime,resumed),'utf8')).status,'verified');
 assert.deepEqual(await f.run(),resumed);
 assert.equal(pushCalls(f.calls).length,1);
});

async function cachedDetectionResume(change = () => {}) {
 let now = '2026-12-30T08:00:00.000Z';
 const f = runnerFixture({dateOverride:'2026-12-30',approvedWorker:ordinaryFixture(),memberEnabled:true,
  noticeConfigured:true,pending:1,memberPushHost:verifiedPush,
  detectFailure:args => args.includes('--refresh-live') ? Error('synthetic detection failure') : null,
  memberReceiptChange:receipt => { pushReady(receipt); now = '2026-12-30T17:00:00.000Z'; },
 });
 f.context.Date = class extends Date {
  constructor(...args) { super(...(args.length ? args : [now])); }
 };
 f.context.jstDate = () => jstDay(new Date(now));
 const prior = await f.run();
 assert.equal(prior.stage,'detection');
 const key = prior.startedAt.replace(/[^0-9TZ-]/g,'');
 const receipt = path.join(f.runtime,'recovery-input-' + key + '.json');
 const claim = path.join(f.runtime,'recovery-' + key + '.json');
 const original = path.dirname(dispatchPath(f.runtime,prior));
 const reservation = {priorStartedAt:prior.startedAt,invocation:'2026-12-30T13-00-00-000Z-' + crypto.randomUUID()};
 write(claim,reservation);
 write(receipt,prior);
 change({f,prior,receipt,claim,original,reservation});
 now = '2026-12-30T14:59:00.000Z';
 await f.context.runnerMain(path.join(f.repo,'synthetic-daily-config.json'),{resumeReceipt:receipt});
 const result = JSON.parse(fs.readFileSync(path.join(f.runtime,'daily-latest.json'),'utf8'));
 assert.equal(result.ok,true);
 assert.equal(result.startedAt,'2026-12-30T14:59:00.000Z');
 assert.equal(result.completedAt,'2026-12-30T17:00:00.000Z');
 assert.equal(result.date,'2026-12-30');
 assert.equal(result.originalRunId,prior.startedAt);
 return {f,result};
}

test('A verified detection recovery finishing after midnight dispatches once for its original session',async()=>{
 const {f,result}=await cachedDetectionResume();
 assert.equal(pushCalls(f.calls).length,1);
 assert(!fs.existsSync(stagingPath(f.runtime,result)));
 const dispatch=JSON.parse(fs.readFileSync(dispatchPath(f.runtime,result),'utf8'));
 assert.equal(dispatch.status,'verified');
 assert.equal(dispatch.date,result.date);
 assert.equal(dispatch.resultSha256,hash(fs.readFileSync(path.join(f.runtime,'daily-latest.json'))));
 assert.equal(result.notificationReconciliation.pending_discord_messages,0);
 assert.equal(f.calls.filter(c=>c.args.includes('notify')&&!c.args.includes('--dry-run')).length,1);
});

test('Incomplete, mismatched or already attempted origins cannot start a member dispatch',async()=>{
 for (const change of [
  ({claim}) => fs.unlinkSync(claim),
  ({claim,reservation}) => write(claim,{...reservation,priorStartedAt:'2026-12-30T08:00:00.001Z'}),
  ({claim,reservation}) => write(claim,{...reservation,invocation:'2026-12-30T15-00-00-000Z-' + crypto.randomUUID()}),
  ({original,prior}) => write(path.join(original,'result.json'),{...prior,pid:33}),
  ({original}) => write(path.join(original,'invoked.json'),{}),
  ({original}) => write(path.join(original,'member-push-claimed.json'),{}),
  ({original}) => write(path.join(original,'notify-preview.process.json'),{}),
  ...[{notificationPreview:{}},{skippedAlreadyPublished:true},{memberPublication:{}},{systemLogEvents:['detected']},
      {privateSourceCacheRetained:false},{new_a:{strategy:'A_BASE',entry:'new-a-verified-daily-v1',owner_publication_verified:true}}]
   .map(extra => ({f,prior,receipt,original}) => {
    const changed = {...prior,...extra};
    for(const filename of [receipt,path.join(original,'result.json'),path.join(f.runtime,'daily-latest.json')]) write(filename,changed);
   }),
 ]) {
  const {f,result}=await cachedDetectionResume(change);
  assert.equal(pushCalls(f.calls).length,0);
  assert(!fs.existsSync(dispatchPath(f.runtime,result)));
 }
});

test('Ordinary terminal publication stages owner notices once, even with zero new detections',async()=>{
 const f=runnerFixture({approvedWorker:ordinaryFixture(),noticeConfigured:true,noticeHost:async(args,options)=>{
  const resultPath=args[4];
  assert.deepEqual([...args],['-B','-m','weak_early_beta.new_a.owner_notice_host','--after-publication',resultPath]);
  assert.equal(options.cwd,f.repo);
  const terminal=JSON.parse(fs.readFileSync(resultPath,'utf8'));
  assert.equal(path.basename(resultPath),'result.json');
  assert.equal(terminal.selectorRows,0);
  assert.equal(terminal.ok,true);
  assert(terminal.completedAt);
  assert.deepEqual(terminal,JSON.parse(fs.readFileSync(path.join(f.runtime,'daily-latest.json'),'utf8')));
  assert.equal(terminal.startedAt,fs.readFileSync(path.join(f.runtime,'daily.lock'),'utf8'));
  const preparing=JSON.parse(fs.readFileSync(stagingPath(f.runtime,terminal),'utf8'));
  assert.equal(preparing.status,'staging');
  assert.equal(preparing.resultSha256,hash(fs.readFileSync(resultPath)));
  return{stdout:JSON.stringify({source_date:f.today,
   holding:{status:'no-notices',kind:'WATCH_TO_SIMULATED_HOLDING',target_date:f.today,staged:0},
   morning:{status:'staged',kind:'EVALUATION_DAY_MORNING',target_date:'2026-11-16',staged:1,payload_sha256:'7'.repeat(64)},
  })};
 }});
 const result=await f.run();
 const notice=JSON.parse(fs.readFileSync(stagingPath(f.runtime,result),'utf8'));
 assert.equal(notice.status,'verified');
 assert.equal(notice.deliveryConfirmed,false);
 assert.equal(notice.morning.count,1);
 assert.equal(notice.morning.payloadSha256,'7'.repeat(64));
 assert.equal(fs.existsSync(path.join(f.runtime,'daily.lock')),false);
 assert.deepEqual(await f.run(),result);
 assert.equal(f.calls.filter(({args})=>args.includes('weak_early_beta.new_a.owner_notice_host')).length,1);
});

test('Stage failure keeps terminal daily success and records independent reconciliation',async()=>{
 const f=runnerFixture({approvedWorker:ordinaryFixture(),noticeConfigured:true,noticeHost:async()=>{
  throw Error('synthetic private subprocess detail');
 }});
 const result=await f.run();
 assert.equal(result.ok,true);
 assert.equal(result.error,undefined);
 assert.equal(f.context.process.exitCode,0);
 const raw=fs.readFileSync(stagingPath(f.runtime,result),'utf8');
 assert.equal(JSON.parse(raw).status,'reconcile-required');
 assert(!raw.includes('synthetic private subprocess detail'));
 assert.equal(fs.existsSync(path.join(f.runtime,'daily.lock')),false);
});

test('A malformed staged slot cannot be recorded as verified or retried',async()=>{
 const f=runnerFixture({approvedWorker:ordinaryFixture(),noticeConfigured:true,noticeHost:async()=>({
  stdout:JSON.stringify({source_date:f.today,
   holding:{status:'no-notices',kind:'WATCH_TO_SIMULATED_HOLDING',target_date:f.today,staged:0},
   morning:{status:'staged',kind:'EVALUATION_DAY_MORNING',target_date:'2026-11-31',staged:1,payload_sha256:'7'.repeat(64)},
  }),
 })});
 const result=await f.run();
 assert.equal(result.ok,true);
 assert.equal(JSON.parse(fs.readFileSync(stagingPath(f.runtime,result),'utf8')).status,'reconcile-required');
 assert.deepEqual(await f.run(),result);
 assert.equal(f.calls.filter(({args})=>args.includes('weak_early_beta.new_a.owner_notice_host')).length,1);
});

test('Missing opt-in, unapproved Worker and failed publication never stage owner notices',async()=>{
 for(const options of [{approvedWorker:ordinaryFixture()},{noticeConfigured:true},
  {noticeConfigured:true,approvedWorker:ordinaryFixture(),gateAccepted:false}]){
  const f=runnerFixture(options),result=await f.run();
  assert.equal(fs.existsSync(stagingPath(f.runtime,result)),false);
  assert(!f.calls.some(({args})=>args.includes('weak_early_beta.new_a.owner_notice_host')));
 }
});

test('A changed approved Worker stops before detection or D1 and results delivery',async()=>{
 for(const [failApprovedAt,stage] of [[1,'approved-worker-preflight'],[3,'live-verification'],[4,'notification']]){
  const f=runnerFixture({approvedWorker:ordinaryFixture(),pending:1,failApprovedAt});
  const result=await f.run();
  assert.equal(result.ok,false);assert.equal(result.stage,stage);assert.match(result.error,/synthetic worker drift/);
  assert(!f.calls.some(({args})=>args[0]==='tag'||args[0]==='push'||args.includes('notify')&&!args.includes('--dry-run')));
  if(failApprovedAt<4)assert(!f.calls.some(({args})=>args.includes('publish')));
  if(failApprovedAt===1)assert(!f.calls.some(({args})=>args.includes('system-log')||args.includes('daily')));
 }
});

test('Approved Worker probe verifies exact origin, source, version, build, policy and fresh challenge',async()=>{
 const release=ordinaryFixture();
 const makeFetch=overrides=>async(url,options)=>{
  assert.equal(options.redirect,'error');
  const address=new URL(url),nonce=address.searchParams.get('new_a_probe');
  assert.equal(address.origin,'https://tentei-kyokuchi-cloud.ipo-ken5-5489.workers.dev');
  assert.equal(address.pathname,'/healthz');assert.match(nonce,/^[a-f0-9]{64}$/);
  const version={id:release.version_id,tag:release.source_commit,timestamp:'2026-11-18T11:10:00Z'};
  const active='4'.repeat(64);
  const target={worker:release.worker,database:release.database};
  const identity=['NEW_A_OPERATIONAL_CHALLENGE_V1',nonce,target.worker,target.database,
   version.id,version.tag,version.timestamp,release.source_commit,release.build_input_sha256];
  const body={schema:'NEW_A_OPERATIONAL_READBACK_V1',nonce,target,version,source_commit:release.source_commit,
   build_input_sha256:release.build_input_sha256,policy_sha256:release.policy_sha256,d1_active_sha256:active,
   policy_challenge_sha256:hash(JSON.stringify([...identity,'policy',release.policy_sha256])),
   d1_challenge_sha256:hash(JSON.stringify([...identity,'d1-active',active])),
   owner_http_observed:false,authentication_probe:false,d1_writes:0,...overrides};
  return {status:200,url,headers:new Headers({'cache-control':'no-store'}),json:async()=>body};
 };
 assert.equal((await verifyAcceptedWorker(release,release.source_commit,makeFetch())).versionId,release.version_id);
 for(const mismatch of [{nonce:'0'.repeat(64)},{version:{id:'different'}},{build_input_sha256:'9'.repeat(64)},
   {policy_sha256:'9'.repeat(64)},{policy_challenge_sha256:'9'.repeat(64)},{d1_writes:1}]){
  await assert.rejects(verifyAcceptedWorker(release,release.source_commit,makeFetch(mismatch)),/drifted|challenge mismatch/);
 }
 await assert.rejects(verifyAcceptedWorker(release,'9'.repeat(40),makeFetch()),/no exact Worker and build identity/);
});

test('cache-only recovery refreshes JPX names once without redownloading prices or replaying history',async()=>{
 const f=runnerFixture({approvedWorker:ordinaryFixture()}),prior={identity:'WEAK_EARLY_CLOUD_DAILY_V1',date:f.today,startedAt:'2026-11-13T08:00:00.000Z',completedAt:'2026-11-13T09:00:00.000Z',stage:'detection',ok:false,new_a:{strategy:'A_BASE',entry:'new-a-verified-daily-v1'}};
 const receipt=path.join(f.runtime,'recovery-input-cache-only-synthetic.json');write(receipt,prior);write(path.join(f.runtime,'daily-latest.json'),prior);const preserved=fs.readFileSync(receipt);
 await f.context.runnerMain(path.join(f.repo,'synthetic-daily-config.json'),{resumeReceipt:receipt});
 const result=JSON.parse(fs.readFileSync(path.join(f.runtime,'daily-latest.json'),'utf8'));
 assert.equal(result.ok,true);assert.equal(result.originalRunId,prior.startedAt);
 const daily=f.calls.filter(c=>c.args[1]==='weak_early_beta.cli'&&c.args[2]==='daily');
 assert.equal(daily.length,1);
 assert.deepEqual(daily[0].args,['-m','weak_early_beta.cli','daily','--strategy','new-a','--refresh-universe']);
 assert(!daily[0].args.some(value=>['--refresh-live','--retained-acquisition','--from-date','--as-of'].includes(value)));
 assert.equal(daily[0].pythonFaulthandler,'1');assert(fs.readFileSync(receipt).equals(preserved));
 assert.equal(f.calls.filter(c=>c.args[1]==='weak_early_beta.new_a.cli'&&c.args[2]==='publish').length,1);
 const count=f.calls.length;await f.run();assert.equal(f.calls.length,count,'completed resume is never repeated');
 receipts.push({case:'cache_only_resume_refreshes_official_names_without_price_redownload',passed:true,actualExternalCalls:0});
});

test('Native source recovery uses retained packets, one normal publication and no repeated completed run',async()=>{
 const proof={schema:'CLOUD_NATIVE_SOURCE_REPLAY_V1',directory:'SYNTHETIC_RETAINED_PRIVATE_PARTS',requests:1,network_fallback:false};
 const f=runnerFixture({nativeProof:proof,approvedWorker:ordinaryFixture(),noticeConfigured:true}),prior={identity:'WEAK_EARLY_CLOUD_DAILY_V1',date:f.today,startedAt:'2026-11-13T08:00:00.000Z',completedAt:'2026-11-13T09:00:00.000Z',stage:'detection',ok:false,new_a:{strategy:'A_BASE',entry:'new-a-verified-daily-v1'}};
 const receipt=path.join(f.runtime,'recovery-input-synthetic.json');write(receipt,prior);write(path.join(f.runtime,'daily-latest.json'),prior);const preserved=fs.readFileSync(receipt,'utf8');
 await f.context.runnerMain(path.join(f.repo,'synthetic-daily-config.json'),{resumeReceipt:receipt});
 const result=JSON.parse(fs.readFileSync(path.join(f.runtime,'daily-latest.json'),'utf8'));assert.equal(result.ok,true);
 assert(!fs.existsSync(stagingPath(f.runtime,result)));
 const daily=f.calls.filter(c=>c.args[1]==='weak_early_beta.cli'&&c.args[2]==='daily');assert.equal(daily.length,1);assert(!daily[0].args.includes('--refresh-live'));assert.equal(daily[0].args[daily[0].args.indexOf('--as-of')+1],f.today);assert.equal(daily[0].args[daily[0].args.indexOf('--retained-acquisition')+1],proof.directory);assert.equal(daily[0].pythonFaulthandler,'1');
 assert.equal(f.calls.filter(c=>c.args[1]==='weak_early_beta.new_a.cli'&&c.args[2]==='publish').length,1);assert.equal(fs.readFileSync(receipt,'utf8'),preserved);
 const count=f.calls.length;await f.context.runnerMain(path.join(f.repo,'synthetic-daily-config.json'));assert.equal(f.calls.length,count);
 receipts.push({case:'native_recovery_exact_retained_args_one_publication',passed:true,actualExternalCalls:0});
});
test('A-only launch preflight passes with absent fundamental config; legacy still requires it',async()=>{
 const {repo,runtime}=fixture(),configPath=path.join(repo,'daily.json');write(configPath,{});const python=path.join(repo,'python.fixture'),node=path.join(repo,'node.fixture');for(const p of [python,node,path.join(repo,'.env'),path.join(repo,'weak-early-beta-gate/.env')])fs.writeFileSync(p,'');const corpus=path.join(repo,'.cache/weak_early_beta/tse_daily.csv');fs.mkdirSync(path.dirname(corpus),{recursive:true});fs.writeFileSync(corpus,'SYNTHETIC_NOT_A_PRICE_CORPUS');write(corpus.replace('.csv','.source-quality.json'),{identity:'CLOUD_SOURCE_QUALITY_V1',daily_sha256:hash(fs.readFileSync(corpus)),sourceRows:0});const config={repoPath:repo,runtimeDir:runtime,pythonPath:python,nodePath:node};
 const context={fs,path,assertNoFundamentalOwner,process:{platform:'linux'},runnerRepo:repo,createHash:crypto.createHash,loadDailyConfig:()=>config,readJson:p=>JSON.parse(fs.readFileSync(p,'utf8')),real:p=>fs.realpathSync.native(p),npmInvocation:()=>({exe:node,args:['NO_EXEC']}),execFileSync:()=>{throw Error('REAL_EXEC_FORBIDDEN');}};vm.createContext(context);vm.runInContext(preflight.slice(preflight.indexOf('function inside('),preflight.indexOf('// Read-only:')),context);vm.runInContext(preflight.slice(preflight.indexOf('export async function launchPreflight'),preflight.indexOf('if (process.argv[1]')).replace('export async function','async function')+'\nglobalThis.check=launchPreflight;',context);
 const command=(_,args)=>args.includes('branch')?'research/weak-early-beta':args.includes('remote')?'https://github.com/Ken5InvestmentLab/screening-bot.git':args.includes('rev-parse')?'f'.repeat(40):'';
 assert.equal((await context.check(configPath,{strategy:'A_BASE',platform:'linux',command})).ok,true);await assert.rejects(context.check(configPath,{strategy:'legacy',platform:'linux',command}));receipts.push({case:'launch_preflight_no_fundamental_A_only',passed:true,credentialsRead:false});
});
test.after(()=>{write(path.join(ROOT,'.cache/new-a-runner-tests/verification.json'),{passed:true,groups:receipts.length,checks:receipts,scope:'EXACT_STAGED_MAIN_AND_PREFLIGHT_WITH_SYNTHETIC_CONFIG_EMPTY_ENV_FAKE_SUBPROCESS_NETWORK_BOUNDARIES',actualSubprocessesExecuted:0,actualNotifications:0,actualGitWrites:0,actualDeployments:0,sourceHashes:{runner:hash(source),preflight:hash(preflight),journal:hash(journal)}});});

test('a research arbitrator interleaved before daily wx is rejected after wx without changing the old result',async()=>{
 const f=runnerFixture(),file=path.join(f.runtime,'daily-latest.json');
 const old={identity:'WEAK_EARLY_CLOUD_DAILY_V1',date:'2026-11-12',startedAt:'2026-11-12T08:00:00Z',ok:false,stage:'detection'};
 write(file,old);const before=fs.readFileSync(file);let calls=0,arbitration;
 f.context.assertNoFundamentalOwner=runtime=>{assertNoFundamentalOwner(runtime);if(++calls===1)arbitration=acquireTaskEntryArbitration(runtime,{kind:'RETAINED_FUNDAMENTAL_RECOVERY'});};
 try {await f.run();assert.equal(calls,1);assert(fs.readFileSync(file).equals(before));assert(!fs.existsSync(path.join(f.runtime,'daily.lock')));assert(fs.existsSync(arbitration.file));assert(!f.calls.some(c=>c.args.includes('daily')||c.args.includes('is-business-day')));}
 finally {arbitration?.release();}
});


test('Unavailable fundamental model retains detection without publishing it',async()=>{
 const f=runnerFixture({detected:2,modelOK:false});f.config.fundamentalConfigPath='SYNTHETIC';
 const result=await f.run();
 assert.equal(result.ok,false);assert.equal(result.fundamental.reason,'model_preflight_failed');
 assert.equal(result.status,'WAITING_FOR_FUNDAMENTALS');assert.equal(result.dataPublicationComplete,false);
 assert(!f.calls.some(c=>c.args.includes('new-a-fundamental')));
 assert.equal(f.calls.filter(c=>c.args.includes('daily')&&c.args.includes('--strategy')).length,1);
 assert(!f.calls.some(c=>c.args.includes('publish')||c.args.includes('publish-member')||c.args.includes('notify')));
});
test('Fundamental ownership or import invariant failure still stops publication',async()=>{
 const f=runnerFixture({detected:2,fundamentalOK:false,fundamentalInvariant:true});
 f.config.fundamentalConfigPath='SYNTHETIC';
 const result=await f.run();
 assert.equal(result.ok,false);assert.equal(result.stage,'fundamental');
 assert(!f.calls.some(c=>c.args.includes('publish')||c.args.includes('notify')));
});
