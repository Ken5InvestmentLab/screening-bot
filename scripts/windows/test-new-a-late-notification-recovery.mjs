import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { EventEmitter } from 'node:events';
import { recoverLateNotifications } from './new-a-late-notification-recovery.mjs';
import { taskEntry } from './weak-early-beta-task-entry.mjs';
import { jstDay,recoveryPlan } from './weak-early-beta-run-journal.mjs';
import route from './new-a-task-route.cjs';
const write=(p,v)=>{fs.mkdirSync(path.dirname(p),{recursive:true});fs.writeFileSync(p,JSON.stringify(v));};
function fixture(t){
 const repo=fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(),'cloud-late-notice-')));t.after(()=>fs.rmSync(repo,{recursive:true,force:true}));
 const runtime=path.join(repo,'.cache/weak_early_beta/runtime'),root=path.join(repo,'.cache/weak_early_beta/new-a-private');
 const config={repoPath:repo,runtimeDir:runtime,nodePath:'synthetic-node',pythonPath:'synthetic-python'};
 const yesterday=new Date(jstDay()+'T00:00:00Z');yesterday.setUTCDate(yesterday.getUTCDate()-1);const date=yesterday.toISOString().slice(0,10);
 const prior={identity:'NEW_A_UNPUBLISHED_FUNDAMENTAL_DELIVERY_V1',date,ok:false,status:'PUBLICATION_COMPLETE_NOTIFICATION_DATE_HELD',analysisComplete:true,productionPublished:true,notificationsSent:0,origin_file:path.join(runtime,'original/result.json'),origin_sha256:'c'.repeat(64),new_a:{entry:'new-a-verified-daily-v1',strategy:'A_BASE',owner_publication_verified:true,snapshot_sha256:'b'.repeat(64)}};
 write(path.join(repo,'.cache/weak_early_beta/daily-runner.config.json'),config);write(path.join(runtime,'daily-latest.json'),prior);write(path.join(root,'latest-run.json'),{latest_session:date,snapshot_sha256:'b'.repeat(64)});
 const calls=[];let sent=false;
 const runStep=async(exe,args,opts)=>{assert.equal(opts.waitForOwnedExit,true);assert.equal(exe,config.pythonPath);assert(args.includes('weak_early_beta.new_a.cli'));assert(args.includes('--late'));assert(args.includes('notify'));
  const action=args.includes('--reconcile-only')?'GET':args.includes('--dry-run')?'preview':'POST';calls.push(action);if(action==='POST'){assert(!sent);sent=true;}
  return{stdout:JSON.stringify({date,snapshot_sha256:'b'.repeat(64),external_sends:action==='POST'?1:0,pending_discord_messages:sent?0:1})};};
 return{repo,runtime,config,prior,date,calls,runStep};
}
test('notification-only entry sends once and repeat is a no-op',async t=>{
 const f=fixture(t),options={repo:f.repo,runStep:f.runStep};
 assert.equal((await recoverLateNotifications(options)).notificationsSent,1);assert.deepEqual(f.calls,['GET','preview','POST','preview']);
 assert.equal((await recoverLateNotifications(options)).notificationsSent,0);assert.equal(f.calls.filter(x=>x==='POST').length,1);assert(!fs.existsSync(path.join(f.runtime,'task-entry.lock')));
});
test('unknown outcome remains unchanged and cannot blindly retry',async t=>{
 const f=fixture(t),original=fs.readFileSync(path.join(f.runtime,'daily-latest.json'));let attempted=false;
 const step=async(exe,args,opts)=>{if(args.includes('--reconcile-only')&&attempted)throw Error('unknown history');if(!args.includes('--reconcile-only')&&!args.includes('--dry-run')){attempted=true;throw Error('lost response');}return f.runStep(exe,args,opts);};
 await assert.rejects(recoverLateNotifications({repo:f.repo,runStep:step}),/lost response/);await assert.rejects(recoverLateNotifications({repo:f.repo,runStep:step}),/unknown history/);
 assert(fs.readFileSync(path.join(f.runtime,'daily-latest.json')).equals(original));assert.equal(f.calls.filter(x=>x==='POST').length,0);
});
test('other owner and newer detection prevent all notification calls',async t=>{
 const f=fixture(t);fs.writeFileSync(path.join(f.runtime,'daily.lock'),'other');await assert.rejects(recoverLateNotifications({repo:f.repo,runStep:f.runStep}),/Another daily owner/);assert.deepEqual(f.calls,[]);fs.unlinkSync(path.join(f.runtime,'daily.lock'));
 write(path.join(f.repo,'.cache/weak_early_beta/new-a-private/latest-run.json'),{latest_session:jstDay(),snapshot_sha256:'b'.repeat(64)});await assert.rejects(recoverLateNotifications({repo:f.repo,runStep:f.runStep}),/superseded/);assert.deepEqual(f.calls,[]);
});
test('actual task-entry starts the late host before a new daily',async t=>{
 const f=fixture(t),launched=[];assert.equal(route.newATaskPlan('cloud-3',jstDay(),f.prior,recoveryPlan).action,'recover-late-notifications');
 const result=await taskEntry('synthetic-config',{task:'cloud-3',start:true,load:()=>f.config,auditDirectory:path.join(f.repo,'audit'),check:async()=>({ok:true,head:'e'.repeat(40),sourceSha256:'a'.repeat(64)}),launch:(exe,args)=>{launched.push(args);const c=new EventEmitter();c.pid=12345;c.unref=()=>{};queueMicrotask(()=>c.emit('spawn'));return c;}});
 assert.equal(result.status,'launched-late-notification-recovery');assert.equal(launched.length,1);assert(launched[0][0].endsWith('new-a-late-notification-recovery.mjs'));assert(!launched[0].some(x=>x.includes('daily-runner')));assert(!fs.existsSync(path.join(f.runtime,'task-entry.lock')));
});
