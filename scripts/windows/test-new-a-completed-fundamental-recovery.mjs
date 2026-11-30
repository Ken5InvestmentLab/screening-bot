import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { createHash } from 'node:crypto';
import { spawnSync } from 'node:child_process';
import { recoverCompletedFundamentals, recoverAppendFundamentals, seedAppendResearch } from './new-a-completed-fundamental-recovery.mjs';
const hash=data=>createHash('sha256').update(data).digest('hex');
function fixture(t) {
 const repo=fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(),'cloud-fundamental-recovery-')));
 t.after(()=>{assert(path.basename(repo).startsWith('cloud-fundamental-recovery-'));fs.rmSync(repo,{recursive:true,force:true});});
 const write=(file,data)=>{fs.mkdirSync(path.dirname(file),{recursive:true});fs.writeFileSync(file,JSON.stringify(data)+'\n');};
 const runtime=path.join(repo,'.cache/weak_early_beta/daily_runtime');
 const root=path.join(repo,'.cache/weak_early_beta/new-a-private');
 const claim=path.join(root,'runs/2026-11-24/source/live/fundamental-analysis/claim.json');
 const daily=path.join(runtime,'daily-latest.json'),producer=path.join(root,'latest-run.json');
 const fconfig=path.join(repo,'.cache/weak_early_beta/fundamental-runner.config.json');
 write(fconfig,{});
 write(path.join(repo,'.cache/weak_early_beta/daily-runner.config.json'),{repoPath:repo,runtimeDir:runtime,
  fundamentalConfigPath:fconfig,pythonPath:'synthetic-python',nodePath:'synthetic-node'});
 write(daily,{ok:true,completedAt:'2026-11-24T14:46:31Z',date:'2026-11-24',startedAt:'2026-11-24T13:27:14Z',selectorRows:3});
 write(producer,{latest_session:'2026-11-24',source_sha256:'source',identity:'NEW_A_CLOUD_DAILY_V1',
  detection_executed:true,dry_run:false});
 write(claim,{claimedCount:3,analysisStartedAt:'2026-11-24T14:18:20Z'});
 const outbox=path.join(root,'notification-outbox.sqlite');fs.writeFileSync(outbox,'SENT:immutable-fixture');
 return {repo,runtime,claim,daily,producer,outbox,write};
}
test('completed analysis recovery uses its own lease and preserves the original daily, claim and SENT outbox',async t=>{
 const f=fixture(t),original=[f.claim,f.daily,f.outbox].map(p=>hash(fs.readFileSync(p)));
 let calls=0;
 const result=await recoverCompletedFundamentals({repo:f.repo,date:'2026-11-24',loadEnvironment:()=>({}),
  runStep:async()=>({stdout:'a'.repeat(40)}),runAnalysis:async options=>{
   calls++;assert.equal(options.expectedCount,3);
   assert.equal(options.startedAt,'2026-11-24T13:27:14Z');
   const lease=path.join(f.runtime,'fundamental-recovery.lock');
   assert.equal(hash(fs.readFileSync(lease)),options.completedRecoverySha256);
   assert.equal(fs.existsSync(path.join(f.runtime,'daily.lock')),false);
   return {ok:true,imported:3,posted:0};
  }});
 assert.equal(calls,1);assert.equal(result.ok,true);assert.equal(result.notificationsSent,0);
 assert.deepEqual([f.claim,f.daily,f.outbox].map(p=>hash(fs.readFileSync(p))),original);
 assert.equal(fs.existsSync(path.join(f.runtime,'fundamental-recovery.lock')),false);
});
test('failed research remains held with the same claim and can never restart detection or send',async t=>{
 const f=fixture(t),original=fs.readFileSync(f.claim,'utf8');
 await assert.rejects(recoverCompletedFundamentals({repo:f.repo,date:'2026-11-24',loadEnvironment:()=>({}),
  runStep:async()=>({stdout:'a'.repeat(40)}),runAnalysis:async()=>{throw Error('runtime probe denied');}}),/runtime probe denied/);
 assert.equal(fs.readFileSync(f.claim,'utf8'),original);
 assert.equal(fs.existsSync(path.join(f.runtime,'daily.lock')),false);
 const folder=path.join(f.runtime,'fundamental-recovery');
 const result=JSON.parse(fs.readFileSync(path.join(folder,fs.readdirSync(folder)[0],'result.json')));
 assert.equal(result.status,'HELD');assert.equal(result.detectionExecuted,false);assert.equal(result.notificationsSent,0);
});

test('host browser evidence is fixed, transient and passed through the completed recovery without editing config',async t=>{
 const f=fixture(t),file=path.join(f.repo,'host-proof.json');fs.writeFileSync(file,'isolated host fixture');
 const evidence={path:file,sha256:hash(fs.readFileSync(file))};
 const config=path.join(f.repo,'.cache/weak_early_beta/daily-runner.config.json'),before=fs.readFileSync(config);
 const result=await recoverCompletedFundamentals({repo:f.repo,date:'2026-11-24',loadEnvironment:()=>({}),
  browserSourceReadback:evidence,runStep:async()=>({stdout:'a'.repeat(40)}),runAnalysis:async options=>{
   assert.deepEqual(options.browserSourceReadback,evidence);
   assert.deepEqual(options.config.browserSourceReadback,evidence);
   assert(Object.isFrozen(options.config)&&Object.isFrozen(options.config.browserSourceReadback));
   return {ok:true,imported:3,posted:0};
  }});
 assert.equal(result.ok,true);assert.deepEqual(fs.readFileSync(config),before);
});
test('another recovery owner or active daily runner blocks before analysis',async t=>{
 const f=fixture(t);let calls=0;
 const options={repo:f.repo,date:'2026-11-24',loadEnvironment:()=>({}),runStep:async()=>({stdout:'a'.repeat(40)}),
  runAnalysis:async()=>{calls++;}};
 const lock=path.join(f.runtime,'fundamental-recovery.lock');fs.writeFileSync(lock,'another owner');
 await assert.rejects(recoverCompletedFundamentals(options),/EEXIST/);
 assert.equal(fs.readFileSync(lock,'utf8'),'another owner');assert.equal(calls,0);
 fs.writeFileSync(path.join(f.runtime,'daily.lock'),'daily owner');
 await assert.rejects(recoverCompletedFundamentals(options),/still-current completed daily/);
 assert.equal(calls,0);
});

function appendFixture(t) {
 const f=fixture(t),root=path.dirname(f.producer),completion=path.join(f.repo,'independent-append-completion.json');
 f.write(f.daily,{ok:false,completedAt:null,stage:'detection',date:'2026-11-24',startedAt:'2026-11-24T13:27:14Z'});
 f.write(completion,{schema:'SYNTHETIC_COMPLETION'});
 const snapshot=path.join(root,'runs/2026-11-24/source/live/snapshot.json');
 f.write(snapshot,{exact:'immutable detection'});
 const run=JSON.parse(fs.readFileSync(f.producer));run.snapshot_file=snapshot;f.write(f.producer,run);
 const owner=path.join(root,'latest-publication.json'),member=path.join(root,'latest-member-publication.json');
 f.write(owner,{ready:'owner'});f.write(member,{ready:'member'});
 fs.unlinkSync(f.claim);
 const claim={claimId:'c'.repeat(64),claimedCount:3,analysisStartedAt:'2026-11-24T14:18:20Z',
  alerts:['1111','2222','3333'].map(symbol=>({alertId:'alert:'+symbol,symbolCode:symbol,signalDate:'2026-11-24',
   analysisCutoff:'2026-11-24T14:18:20Z',symbolName:'Synthetic '+symbol}))};
 const researchClaim=path.join(f.repo,'research/claim.json'),researchReport=path.join(f.repo,'research/reports.json');
 const researchResult=path.join(f.repo,'research/result.json');
 f.write(researchClaim,claim);f.write(researchReport,{claimId:claim.claimId,reports:claim.alerts});
 f.write(researchResult,{schema:'CLOUD_APPEND_RESEARCH_ONLY_RESULT_V1',ok:true,claimId:claim.claimId,
  reportsSha256:hash(fs.readFileSync(researchReport)),imported:0,posted:0,productionPublished:false});
 return {...f,completion,snapshot,owner,member,researchClaim,researchReport,researchResult,admit:async(exe,args)=>{
  assert.equal(exe,'synthetic-python');
  assert(args.includes('weak_early_beta.new_a.fundamental_append_recovery'));
  assert.equal(args[args.indexOf('--append-completion')+1],completion);
  f.write(f.claim,claim);
  const pins={stopped_daily_sha256:hash(fs.readFileSync(f.daily)),producer_sha256:hash(fs.readFileSync(f.producer)),
   snapshot_file_sha256:hash(fs.readFileSync(snapshot)),outbox_sha256:hash(fs.readFileSync(f.outbox)),
   owner_publication_sha256:hash(fs.readFileSync(owner)),member_publication_sha256:hash(fs.readFileSync(member))};
  const lease={schema:'NEW_A_APPEND_FUNDAMENTAL_RECOVERY_V1',claim_sha256:hash(fs.readFileSync(f.claim)),pins};
  const lock=path.join(f.runtime,'fundamental-recovery.lock');f.write(lock,lease);
  return {stdout:JSON.stringify({schema:lease.schema,source_commit:'a'.repeat(40),leaseSha256:hash(fs.readFileSync(lock)),
   claimPath:f.claim,claimedCount:3,startedAt:'2026-11-24T13:27:14Z',pins,
   evidencePins:{[completion]:hash(fs.readFileSync(completion))}})};
 }};
}

test('independent append recovery uses explicit Python admission, retained claim and an analysis-only lease',async t=>{
 const f=appendFixture(t),original=[f.daily,f.outbox,f.snapshot,f.owner,f.member].map(p=>hash(fs.readFileSync(p)));
 const hostFile=path.join(f.repo,'host-browser-proof.json');fs.writeFileSync(hostFile,'isolated host proof');
 const evidence={path:hostFile,sha256:hash(fs.readFileSync(hostFile))};
 const configPath=path.join(f.repo,'.cache/weak_early_beta/daily-runner.config.json'),oldConfig=fs.readFileSync(configPath);
 let calls=0;
 const result=await recoverAppendFundamentals({repo:f.repo,date:'2026-11-24',appendCompletion:f.completion,
  browserSourceReadback:evidence,
  researchClaim:f.researchClaim,loadEnvironment:()=>({}),runStep:async(exe,args,options)=>{
   assert(args.includes('--research-claim'));return f.admit(exe,args,options);
  },runAnalysis:async options=>{
   calls++;assert.equal(options.expectedCount,3);assert.equal(fs.existsSync(path.join(f.runtime,'daily.lock')),false);
   assert.deepEqual(options.browserSourceReadback,evidence);assert.deepEqual(options.config.browserSourceReadback,evidence);
   assert(Object.isFrozen(options.config.browserSourceReadback));
   assert.equal(hash(fs.readFileSync(path.join(f.runtime,'fundamental-recovery.lock'))),options.completedRecoverySha256);
   assert(fs.readFileSync(path.join(path.dirname(f.claim),'pending-reports.json')).equals(fs.readFileSync(f.researchReport)));
   return {ok:true,status:'COMPLETE',imported:3,posted:0};
  }});
 assert.equal(result.ok,true);assert.equal(calls,1);assert.equal(result.productionPublished,false);
 assert.equal(result.notificationsSent,0);assert.equal(result.detectionExecuted,false);
 assert.deepEqual([f.daily,f.outbox,f.snapshot,f.owner,f.member].map(p=>hash(fs.readFileSync(p))),original);
 assert.equal(fs.existsSync(path.join(f.runtime,'fundamental-recovery.lock')),false);
 assert.equal(JSON.parse(fs.readFileSync(f.daily)).ok,false);
 assert.deepEqual(fs.readFileSync(configPath),oldConfig);
});

test('malformed, changed or in-claim browser proof is refused before append admission or analysis',async t=>{
 const f=appendFixture(t),file=path.join(f.repo,'host-proof.json');fs.writeFileSync(file,'fixed owner input');
 const inside=path.join(path.dirname(f.claim),'model-proof.json');fs.writeFileSync(inside,'model input');
 const big=path.join(f.repo,'oversized-proof.json');fs.writeFileSync(big,'x'.repeat(256*1024+1));
 let admissions=0,analyses=0;
 const options={repo:f.repo,date:'2026-11-24',appendCompletion:f.completion,loadEnvironment:()=>({}),
  runStep:async()=>{admissions++;throw Error('must not admit');},runAnalysis:async()=>{analyses++;}};
 for(const browserSourceReadback of [{},{path:file},{path:'relative.json',sha256:'0'.repeat(64)},
  {path:file,sha256:'0'.repeat(64)},{path:inside,sha256:hash(fs.readFileSync(inside))},
  {path:big,sha256:hash(fs.readFileSync(big))}]) {
  await assert.rejects(recoverAppendFundamentals({...options,browserSourceReadback}),/Host browser source evidence/);
 }
 assert.equal(admissions,0);assert.equal(analyses,0);assert(!fs.existsSync(f.claim));
 assert(!fs.existsSync(path.join(f.runtime,'fundamental-recovery.lock')));
});

test('CLI requires the explicit browser path and SHA pair before accessing a real recovery',()=>{
 const script=path.join(import.meta.dirname,'new-a-completed-fundamental-recovery.mjs');
 for(const flags of [['--browser-source-readback',path.resolve('fixture-proof.json')],
  ['--browser-source-readback-sha256','0'.repeat(64)],
  ['--browser-source-readback',path.resolve('fixture-proof.json'),'--browser-source-readback-sha256','invalid']]) {
  const child=spawnSync(process.execPath,[script,'--date','2026-11-24',...flags],{encoding:'utf8',timeout:30000});
  assert.notEqual(child.status,0);assert.match(child.stderr,/both its absolute path and fixed SHA256/);
 }
});

test('append admission refusal never invokes analysis or changes the original stopped receipt',async t=>{
 const f=appendFixture(t),daily=fs.readFileSync(f.daily,'utf8');let calls=0;
 await assert.rejects(recoverAppendFundamentals({repo:f.repo,date:'2026-11-24',appendCompletion:f.completion,
  loadEnvironment:()=>({}),runStep:async()=>{throw Error('current primary changed');},runAnalysis:async()=>{calls++;}}),/current primary changed/);
 assert.equal(calls,0);assert.equal(fs.readFileSync(f.daily,'utf8'),daily);
 assert.equal(fs.existsSync(f.claim),false);assert.equal(fs.existsSync(path.join(f.runtime,'daily.lock')),false);
});

test('append analysis failure releases only its own lease and retains the admitted cutoff',async t=>{
 const f=appendFixture(t);
 await assert.rejects(recoverAppendFundamentals({repo:f.repo,date:'2026-11-24',appendCompletion:f.completion,
  loadEnvironment:()=>({}),runStep:f.admit,runAnalysis:async()=>{throw Error('source review held');}}),/source review held/);
 assert.equal(JSON.parse(fs.readFileSync(f.claim)).analysisStartedAt,'2026-11-24T14:18:20Z');
 assert.equal(fs.existsSync(path.join(f.runtime,'fundamental-recovery.lock')),false);
 assert.equal(JSON.parse(fs.readFileSync(f.daily)).completedAt,null);
});

test('append recovery rejects a changed SENT file or an import that posted externally',async t=>{
 const f=appendFixture(t);
 const options={repo:f.repo,date:'2026-11-24',appendCompletion:f.completion,loadEnvironment:()=>({}),runStep:f.admit};
 await assert.rejects(recoverAppendFundamentals({...options,runAnalysis:async()=>({ok:true,status:'COMPLETE',imported:3,posted:1})}),/HTML-only import/);
 await assert.rejects(recoverAppendFundamentals({...options,runAnalysis:async()=>{
  fs.appendFileSync(f.outbox,'changed');return {ok:true,status:'COMPLETE',imported:3,posted:0};
 }}),/preserved detection, publication or SENT/);
});

test('explicit incomplete research is held with the same admitted claim and never starts a second draft',async t=>{
 const f=appendFixture(t);fs.unlinkSync(f.researchResult);let calls=0;
 await assert.rejects(recoverAppendFundamentals({repo:f.repo,date:'2026-11-24',appendCompletion:f.completion,
  researchClaim:f.researchClaim,loadEnvironment:()=>({}),runStep:f.admit,runAnalysis:async()=>{calls++;}}),/research is incomplete/);
 assert.equal(calls,0);assert.equal(JSON.parse(fs.readFileSync(f.claim)).analysisStartedAt,'2026-11-24T14:18:20Z');
 assert.equal(fs.existsSync(path.join(path.dirname(f.claim),'pending-reports.json')),false);
 assert.equal(fs.existsSync(path.join(f.runtime,'fundamental-recovery.lock')),false);
});

test('research seed checks exact bytes, full claim scope, no-send receipt and exclusive retained destination',async t=>{
 const f=appendFixture(t);await f.admit('synthetic-python',['weak_early_beta.new_a.fundamental_append_recovery','--append-completion',f.completion]);
 const options={researchClaim:f.researchClaim,claimPath:f.claim};
 const original=fs.readFileSync(f.researchResult),report=fs.readFileSync(f.researchReport);
 for(const change of [{reportsSha256:'0'.repeat(64)},{imported:1},{posted:1},{productionPublished:true}]) {
  f.write(f.researchResult,{...JSON.parse(original),...change});
  assert.throws(()=>seedAppendResearch(options),/no-send provenance differs/);
 }
 f.write(f.researchReport,{claimId:'c'.repeat(64),reports:[]});
 f.write(f.researchResult,{...JSON.parse(original),reportsSha256:hash(fs.readFileSync(f.researchReport))});
 assert.throws(()=>seedAppendResearch(options),/report scope or cutoff/);
 fs.writeFileSync(f.researchResult,original);fs.writeFileSync(f.researchReport,report);
 const seeded=seedAppendResearch(options);assert.equal(seeded.reportsSha256,hash(report));
 assert.deepEqual(seedAppendResearch(options),seeded);
 fs.writeFileSync(seeded.path,'unrelated retained draft');
 assert.throws(()=>seedAppendResearch(options),/pending report conflicts/);
 assert.equal(fs.readFileSync(seeded.path,'utf8'),'unrelated retained draft');
});
