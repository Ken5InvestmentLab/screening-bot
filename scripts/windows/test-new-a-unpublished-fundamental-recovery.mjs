import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { createHash } from 'node:crypto';
import { recoverUnpublishedDay } from './new-a-unpublished-fundamental-recovery.mjs';
import { taskEntry } from './weak-early-beta-task-entry.mjs';
import { command } from './weak-early-beta-fundamental-runner.mjs';
import { jstDay, recoveryPlan } from './weak-early-beta-run-journal.mjs';
import route from './new-a-task-route.cjs';

const hash = bytes => createHash('sha256').update(bytes).digest('hex');
const write = (file,value) => {fs.mkdirSync(path.dirname(file),{recursive:true});fs.writeFileSync(file,JSON.stringify(value));};
const read = file => JSON.parse(fs.readFileSync(file,'utf8'));

function fixture(t) {
 const repo=fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(),'cloud-unpublished-host-')));
 t.after(()=>fs.rmSync(repo,{recursive:true,force:true}));
 const runtime=path.join(repo,'.cache/weak_early_beta/runtime'),root=path.join(repo,'.cache/weak_early_beta/new-a-private');
 const config={repoPath:repo,runtimeDir:runtime,nodePath:'synthetic-node',pythonPath:'synthetic-python',fundamentalConfigPath:path.join(repo,'fundamental.json')};
 const date=jstDay(),snapshot='b'.repeat(64),source='c'.repeat(64),start=date+'T08:00:00.000Z';
 const daily={identity:'WEAK_EARLY_CLOUD_DAILY_V1',date,startedAt:start,completedAt:date+'T09:00:00Z',
  ok:false,status:'WAITING_FOR_FUNDAMENTALS',dataPublicationComplete:false,publicationBlocked:true,
  new_a:{entry:'new-a-verified-daily-v1',strategy:'A_BASE',owner_publication_verified:false,snapshot_sha256:snapshot},
  publicationReadiness:{status:'WAITING_FOR_FUNDAMENTALS',ready:false,snapshot_sha256:snapshot},
  notifications:{external_sends:0,notification_staged:false}};
 const origin=path.join(runtime,'daily-'+start.replace(/[:.]/g,'-'),'result.json');
 write(origin,daily);write(path.join(runtime,'daily-latest.json'),daily);
 write(path.join(repo,'.cache/weak_early_beta/daily-runner.config.json'),config);write(config.fundamentalConfigPath,{});
 write(path.join(root,'latest-run.json'),{latest_session:date,source_sha256:source,snapshot_sha256:snapshot});
 const claimPath=path.join(root,'runs',date,source,'live/fundamental-analysis/claim.json');
 write(claimPath,{claimedCount:1,analysisStartedAt:date+'T08:20:00Z'});
 const original=fs.readFileSync(claimPath),calls=[],positive=path.join(root,'fundamentals/verified',date+'.json');
 const admission=path.join(runtime,'fundamental-backlog/admitted/admitted-unpublished-lease.json');
 function saveAdmission(){
  write(admission,{unpublished:true,claim_sha256:hash(original),origin_sha256:hash(fs.readFileSync(origin))});
  write(path.join(path.dirname(admission),'verified-result.json'),{ok:true,status:'VERIFIED_NOT_PUBLISHED',receiptSha256:'d'.repeat(64)});
  write(positive,{sha256:'d'.repeat(64)});
  return {path:admission,sha256:hash(fs.readFileSync(admission))};
 }
 const options={repo,loadEnvironment:()=>({}),recover:async(options,arb)=>{
  calls.push('research');assert.equal(options.origin,origin);assert.equal(options.claimPath,claimPath);arb.assertOwner();
  assert.equal(fs.existsSync(path.join(runtime,'daily.lock')),false);
  return {ok:true,productionPublished:false,notificationsSent:0,unpublishedAdmission:saveAdmission()};
 },runStep:async(exe,args,options)=>{
  calls.push('delivery');assert.equal(exe,config.pythonPath);
  assert.equal(options.timeoutMs,3_600_000);
  assert.equal(options.waitForOwnedExit,true);
  assert(args.includes('weak_early_beta.new_a.fundamental_unpublished_delivery'));
  assert.equal(args[args.indexOf('--lease-file')+1],admission);
  assert.equal(args[args.indexOf('--arbitration-sha256')+1],hash(fs.readFileSync(path.join(runtime,'task-entry.lock'))));
  return{stdout:JSON.stringify({identity:'NEW_A_UNPUBLISHED_FUNDAMENTAL_DELIVERY_V1',ok:true,date,
   detectionExecuted:false,productionPublished:true,notificationReconciliation:{pending_discord_messages:0}})};
 }};
 return{repo,runtime,root,config,date,daily,claimPath,original,calls,options,saveAdmission};
}

test('a slow retained child keeps its original PID and actual exit, including failure',async t=>{
 const {repo}=fixture(t);
 for(const status of [0,7]){
  const log=path.join(repo,'child-'+status);
  const code=await command(process.execPath,['-e',
    'console.log(process.pid);setTimeout(()=>{console.log(process.pid);process.exitCode='+status+'},70)'],
    {cwd:repo,env:process.env,log,timeoutMs:10,waitForOwnedExit:true});
  const pids=fs.readFileSync(log+'.stdout','utf8').trim().split(/\s+/);
  assert.equal(code,status);assert.equal(pids.length,2);assert.match(pids[0],/^\d+$/);assert.equal(pids[0],pids[1]);
 }
});

test('unpublished host resumes the original claim then normal delivery under one arbitration',async t=>{
 const f=fixture(t),result=await recoverUnpublishedDay(f.options);
 assert.equal(result.ok,true);assert.deepEqual(f.calls,['research','delivery']);
 assert(fs.readFileSync(f.claimPath).equals(f.original));assert(!fs.existsSync(path.join(f.runtime,'task-entry.lock')));
});

test('a genuinely saved completed receipt skips research on a publication retry',async t=>{
 const f=fixture(t);f.saveAdmission();
 assert.equal((await recoverUnpublishedDay(f.options)).ok,true);assert.deepEqual(f.calls,['delivery']);
});

test('publication uses ordinary Cloud root and gate dotenv without Premium fallback',async t=>{
 const f=fixture(t);f.saveAdmission();
 fs.writeFileSync(path.join(f.repo,'.env'),'SYNTHETIC_CLOUD_ROOT=local-root\n');
 fs.mkdirSync(path.join(f.repo,'weak-early-beta-gate'));
 fs.writeFileSync(path.join(f.repo,'weak-early-beta-gate','.env'),'SYNTHETIC_CLOUD_GATE=local-gate\n');
 const originalStep=f.options.runStep;
 await recoverUnpublishedDay({...f.options,loadEnvironment:()=>{throw Error('Premium env must not load for saved publication');},
  runStep:async(exe,args,options)=>{
   assert.equal(options.env.SYNTHETIC_CLOUD_ROOT,'local-root');assert.equal(options.env.SYNTHETIC_CLOUD_GATE,'local-gate');
   return originalStep(exe,args,options);
  }});
});

test('past-date notice hold is truthful and does not permanently block the next daily',async t=>{
 const f=fixture(t);f.saveAdmission();
 const result=await recoverUnpublishedDay({...f.options,runStep:async()=>({stdout:JSON.stringify({
  identity:'NEW_A_UNPUBLISHED_FUNDAMENTAL_DELIVERY_V1',ok:false,date:f.date,
  status:'PUBLICATION_COMPLETE_NOTIFICATION_DATE_HELD',analysisComplete:true,notificationDeferred:true,
  notificationsSent:0,detectionExecuted:false,productionPublished:true})})});
 assert.equal(result.ok,false);assert.equal(result.notificationDeferred,true);
 const tomorrow=new Date(f.date+'T00:00:00Z');tomorrow.setUTCDate(tomorrow.getUTCDate()+1);
 assert.equal(route.newATaskPlan('cloud-2',tomorrow.toISOString().slice(0,10),result,recoveryPlan).action,'none');
});

test('missing genuine saved admission and an unknown owner never launch analysis or delivery',async t=>{
 const f=fixture(t);write(path.join(f.root,'fundamentals/verified',f.date+'.json'),{sha256:'d'.repeat(64)});
 await assert.rejects(recoverUnpublishedDay(f.options),/one genuine saved/);assert.deepEqual(f.calls,[]);
 fs.writeFileSync(path.join(f.runtime,'task-entry.lock'),'OTHER');
 await assert.rejects(recoverUnpublishedDay(f.options));assert.equal(fs.readFileSync(path.join(f.runtime,'task-entry.lock'),'utf8'),'OTHER');
});

test('task entry automatically selects the retained recovery host without daily replay',async t=>{
 const f=fixture(t),launched=[];
 const result=await taskEntry('synthetic-config',{task:'cloud-3',start:true,load:()=>f.config,
  auditDirectory:path.join(f.repo,'audit'),check:async()=>({ok:true,head:'e'.repeat(40),sourceSha256:'c'.repeat(64)}),
  launch:(exe,args)=>{launched.push({exe,args});return{pid:12345,once:(event,cb)=>{if(event==='spawn')queueMicrotask(cb);},unref(){}};}});
 assert.equal(result.status,'launched-unpublished-fundamental-recovery');assert.equal(launched.length,1);
 assert(launched[0].args[0].endsWith('new-a-unpublished-fundamental-recovery.mjs'));
 assert(!launched[0].args.some(arg=>arg.includes('daily-runner')));
 assert(!fs.existsSync(path.join(f.runtime,'task-entry.lock')));
 const older={...f.daily,date:'2026-11-18'};
 assert.equal(route.newATaskPlan('cloud-3',f.date,older,recoveryPlan).action,'recover-unpublished-fundamentals');
});

test('the unpublished host forwards a reviewed issuer packet only with a pinned retained draft', async t => {
  const f = fixture(t), packet = path.join(f.repo, 'packet.json'), seed = path.join(f.repo, 'seed.json');
  write(packet, {issuer:'synthetic'}); write(seed, {claims:1});
  const evidence = {path:packet, sha256:hash(fs.readFileSync(packet))};
  const result = await recoverUnpublishedDay({...f.options, issuerDateEvidence:evidence,
    researchInput:seed, researchInputSha256:hash(fs.readFileSync(seed)),
    recover:async (options, arbitration) => {
      assert.deepEqual(options.issuerDateEvidence, evidence);
      assert(Object.isFrozen(options.issuerDateEvidence));
      assert.equal(options.verifyRetainedOnly, true);
      assert.equal(options.researchInput, seed);
      return f.options.recover(options, arbitration);
    }});
  assert.equal(result.ok,true);
  assert.deepEqual(f.calls, ['research','delivery']);
});

test('incomplete, stale or claim-owned issuer files cannot start a retained lease', async t => {
  const f=fixture(t), packet=path.join(f.repo,'packet.json'), seed=path.join(f.repo,'seed.json');
  write(packet, {issuer:'synthetic'}); write(seed, {claims:1});
  const evidence={path:packet,sha256:hash(fs.readFileSync(packet))};
  const opts={...f.options,researchInput:seed,researchInputSha256:hash(fs.readFileSync(seed))};
  for (const invalid of [{path:packet}, {sha256:evidence.sha256}, {path:'relative',sha256:evidence.sha256},
    {path:packet,sha256:'0'.repeat(64)}, {path:f.claimPath,sha256:hash(f.original)}]) {
    await assert.rejects(recoverUnpublishedDay({...opts,issuerDateEvidence:invalid}), /Issuer evidence/);
  }
  await assert.rejects(recoverUnpublishedDay({...f.options,issuerDateEvidence:evidence}), /retained research seed/);
  await assert.rejects(recoverUnpublishedDay({...opts,researchInputSha256:'0'.repeat(64),issuerDateEvidence:evidence}),
    /retained research seed/);
  assert(!fs.existsSync(path.join(f.runtime,'task-entry.lock')));
  assert.deepEqual(f.calls,[]);
  assert(fs.readFileSync(f.claimPath).equals(f.original));
});
