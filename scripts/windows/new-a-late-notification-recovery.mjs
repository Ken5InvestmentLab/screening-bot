// Notification-only continuation of an actually published, verified retained day.
import fs from 'node:fs';
import path from 'node:path';
import { createHash, randomUUID } from 'node:crypto';
import { fileURLToPath } from 'node:url';
import { parseArgs } from 'node:util';
import { acquireTaskEntryArbitration } from './task-entry-arbitration.mjs';
import { command } from './weak-early-beta-fundamental-runner.mjs';
import { loadDotEnv } from './weak-early-beta-daily-runner.mjs';
import { jstDay } from './weak-early-beta-run-journal.mjs';

const read=file=>JSON.parse(fs.readFileSync(file,'utf8').replace(/^\uFEFF/,''));
const hash=raw=>createHash('sha256').update(raw).digest('hex');
const check=(ok,why)=>{if(!ok)throw Error(why);};
const write=(file,value)=>{const temp=file+'.'+randomUUID()+'.pending';fs.writeFileSync(temp,JSON.stringify(value,null,2)+'\n',{flag:'wx'});fs.renameSync(temp,file);};

export async function recoverLateNotifications({repo,entryInvocation=null,runStep}) {
 repo=fs.realpathSync(repo);
 const config=read(path.join(repo,'.cache/weak_early_beta/daily-runner.config.json'));
 const runtime=fs.realpathSync(config.runtimeDir),root=path.join(repo,'.cache/weak_early_beta/new-a-private');
 check(fs.realpathSync(config.repoPath)===repo&&runtime.startsWith(repo+path.sep),'Late notification checkout differs');
 const arbFile=path.join(runtime,'task-entry.lock');
 if(entryInvocation!==null){
  const until=Date.now()+10000;
  while(fs.existsSync(arbFile)){
   check(fs.readFileSync(arbFile,'utf8')===entryInvocation&&Date.now()<until,'Another task entry owns arbitration');
   await new Promise(resolve=>setTimeout(resolve,50));
  }
 }
 check(!['daily.lock','fundamental-recovery.lock','fundamental-correction.lock'].some(n=>fs.existsSync(path.join(runtime,n))),'Another daily owner prevents late notification');
 const arbitration=acquireTaskEntryArbitration(runtime,{kind:'RETAINED_LATE_NOTIFICATION'});
 try{
  const latest=path.join(runtime,'daily-latest.json'),prior=read(latest),priorRaw=fs.readFileSync(latest),pin=hash(priorRaw);
  check(prior.date<jstDay()&&['NEW_A_UNPUBLISHED_FUNDAMENTAL_DELIVERY_V1','NEW_A_LATE_NOTIFICATION_DELIVERY_V1'].includes(prior.identity)
   &&['PUBLICATION_COMPLETE_NOTIFICATION_DATE_HELD','COMPLETE'].includes(prior.status)
   &&prior.productionPublished===true&&prior.analysisComplete===true&&prior.new_a?.owner_publication_verified===true,'Only the retained published notification can continue');
  const run=read(path.join(root,'latest-run.json'));
  check(run.latest_session===prior.date&&run.snapshot_sha256===prior.new_a.snapshot_sha256,'A newer detection superseded the retained notice');
  const directory=path.join(runtime,'late-notifications',randomUUID());fs.mkdirSync(directory,{recursive:true});
  fs.writeFileSync(path.join(directory,'prior-result.json'),priorRaw,{flag:'wx'});
  const env={...process.env};loadDotEnv(env,path.join(repo,'.env'));loadDotEnv(env,path.join(repo,'weak-early-beta-gate/.env'));
  const step=runStep??(async(exe,args,options)=>{const code=await command(exe,args,options);check(code===0,'Late notification stopped; reconcile retained logs before retry');return{stdout:fs.readFileSync(options.log+'.stdout','utf8')};});
  const owned=()=>{arbitration.assertOwner();check(hash(fs.readFileSync(latest))===pin,'Another daily result superseded the retained notice');};
  const invoke=async(name,flags)=>{
   owned();
   const value=JSON.parse((await step(config.pythonPath,['-B','-m','weak_early_beta.new_a.cli','notify','--date',prior.date,'--late',...flags],
    {cwd:repo,env,capture:true,waitForOwnedExit:true,timeoutMs:15*60_000,log:path.join(directory,name)})).stdout);
   check(value.date===prior.date&&value.snapshot_sha256===run.snapshot_sha256&&value.status!=='WAITING_FOR_FUNDAMENTALS','Late notification is not fully verified');
   return value;
  };
  const reconcile=await invoke('reconcile',['--reconcile-only']);
  const preview=await invoke('preview',['--dry-run']);
  check(Number.isInteger(preview.pending_discord_messages)&&preview.pending_discord_messages>=0&&preview.pending_discord_messages<=1,'Late notification preview is unresolved');
  const sent=preview.pending_discord_messages?await invoke('send',[]):{external_sends:0};
  check(Number.isInteger(sent.external_sends)&&sent.external_sends>=0&&sent.external_sends<=1,'Late notification physical count differs');
  const final=await invoke('final',['--dry-run']);
  check(final.pending_discord_messages===0,'Late notification remains unresolved');owned();
  const result={identity:'NEW_A_LATE_NOTIFICATION_DELIVERY_V1',date:prior.date,ok:true,status:'COMPLETE',
   originalDailyStartedAt:prior.originalDailyStartedAt,origin_file:prior.origin_file,origin_sha256:prior.origin_sha256,
   claim_sha256:prior.claim_sha256,new_a:prior.new_a,detectionExecuted:false,productionPublished:true,analysisComplete:true,
   prior_result_sha256:pin,prior_result_file:path.join(directory,'prior-result.json'),
   notificationsSent:sent.external_sends,notificationReconciliation:final,priorNotificationReconciliation:reconcile,
   completedAt:new Date().toISOString()};
  write(path.join(directory,'result.json'),result);write(latest,result);return result;
 }finally{arbitration.release();}
}

if(process.argv[1]&&path.resolve(process.argv[1])===fileURLToPath(import.meta.url)){
 const {values}=parseArgs({options:{'entry-invocation':{type:'string'}}});
 recoverLateNotifications({repo:path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..'),entryInvocation:values['entry-invocation']??null})
  .then(value=>console.log(JSON.stringify(value))).catch(error=>{console.error(error.message);process.exitCode=1;});
}
