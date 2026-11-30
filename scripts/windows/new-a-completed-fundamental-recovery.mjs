// Resume only the retained analysis claim of one successfully published daily.
import fs from 'node:fs';
import path from 'node:path';
import { createHash, randomUUID } from 'node:crypto';
import { fileURLToPath } from 'node:url';
import { parseArgs, isDeepStrictEqual } from 'node:util';
import { command, loadFundamentalEnvironment } from './weak-early-beta-fundamental-runner.mjs';
import { runNewAFundamentalStage } from './new-a-fundamental-stage.mjs';

const hash=bytes=>createHash('sha256').update(bytes).digest('hex');
const read=file=>JSON.parse(fs.readFileSync(file,'utf8').replace(/^\uFEFF/,''));
const check=(ok,reason)=>{if(!ok)throw new Error(reason);};

function hostBrowserConfig(config, value, claimDir) {
  if(value===null)return config;
  check(value&&typeof value==='object'&&typeof value.path==='string'&&path.isAbsolute(value.path)
    &&typeof value.sha256==='string'&&/^[a-f0-9]{64}$/.test(value.sha256),
    'Host browser source evidence requires an explicit absolute path and fixed SHA256');
  const file=path.resolve(value.path);
  check(fs.realpathSync(file)===file&&file!==claimDir&&!file.startsWith(claimDir+path.sep),
    'Host browser source evidence must be outside the private claim workspace');
  const stat=fs.lstatSync(file);
  check(stat.isFile()&&!stat.isSymbolicLink()&&stat.size>0&&stat.size<=256*1024
    &&hash(fs.readFileSync(file))===value.sha256,'Host browser source evidence differs from its fixed SHA256');
  return Object.freeze({...config,browserSourceReadback:Object.freeze({path:file,sha256:value.sha256})});
}

function boundedResearchBytes(file) {
  check(path.isAbsolute(file)&&fs.realpathSync(file)===file,'Research input must be an exact local file');
  const stat=fs.lstatSync(file);
  check(stat.isFile()&&!stat.isSymbolicLink()&&stat.size>0&&stat.size<=8*1024*1024,
    'Research input must be a bounded regular file');
  const raw=fs.readFileSync(file);
  check(raw.length===stat.size,'Research input changed while being read');
  return raw;
}

export function seedAppendResearch({researchClaim,claimPath}) {
  const source=JSON.parse(boundedResearchBytes(researchClaim).toString('utf8').replace(/^\uFEFF/,''));
  const claim=JSON.parse(boundedResearchBytes(claimPath).toString('utf8').replace(/^\uFEFF/,''));
  check(isDeepStrictEqual(source,claim),'Research claim differs from the admitted exact claim');
  const folder=path.dirname(researchClaim),resultPath=path.join(folder,'result.json'),reportPath=path.join(folder,'reports.json');
  check(fs.existsSync(resultPath)&&fs.existsSync(reportPath),
    'Explicit research is incomplete; retain the admitted claim and do not start another draft');
  const result=JSON.parse(boundedResearchBytes(resultPath).toString('utf8').replace(/^\uFEFF/,''));
  const raw=boundedResearchBytes(reportPath),reports=JSON.parse(raw.toString('utf8').replace(/^\uFEFF/,''));
  check(result.schema==='CLOUD_APPEND_RESEARCH_ONLY_RESULT_V1'&&result.ok===true
    &&result.claimId===claim.claimId&&result.reportsSha256===hash(raw)
    &&result.imported===0&&result.posted===0&&result.productionPublished===false,
    'Out-only research result, exact bytes or no-send provenance differs');
  check(reports.claimId===claim.claimId&&Array.isArray(reports.reports)
    &&reports.reports.length===claim.claimedCount&&new Set(reports.reports.map(row=>row.alertId)).size===claim.claimedCount
    &&claim.alerts.every(alert=>reports.reports.some(row=>row.alertId===alert.alertId
      &&row.symbolCode===alert.symbolCode&&row.signalDate===alert.signalDate
      &&row.analysisCutoff===alert.analysisCutoff&&(!alert.symbolName||row.symbolName===alert.symbolName))),
    'Out-only report scope or cutoff differs from the admitted claim');
  const destination=path.join(path.dirname(claimPath),'pending-reports.json');
  check(fs.realpathSync(path.dirname(destination))===path.dirname(destination),
    'Research seed destination escaped the admitted claim directory');
  if(fs.existsSync(destination)) {
    check(boundedResearchBytes(destination).equals(raw),'Retained pending report conflicts with exact research bytes');
  } else fs.writeFileSync(destination,raw,{flag:'wx',mode:0o600});
  return {reportsSha256:hash(raw),path:destination};
}

export async function recoverCompletedFundamentals({repo,date,runStep,runAnalysis=runNewAFundamentalStage,
  loadEnvironment=loadFundamentalEnvironment,browserSourceReadback=null}) {
  repo=fs.realpathSync(repo);
  check(/^\d{4}-\d{2}-\d{2}$/.test(date),'An exact completed session is required');
  const config=read(path.join(repo,'.cache/weak_early_beta/daily-runner.config.json'));
  check(fs.realpathSync(config.repoPath)===repo,'Completed recovery checkout differs from its runner config');
  const runtime=fs.realpathSync(config.runtimeDir),dailyFile=path.join(runtime,'daily-latest.json');
  const root=path.join(repo,'.cache/weak_early_beta/new-a-private');
  const producer=path.join(root,'latest-run.json'),daily=read(dailyFile),run=read(producer);
  check(runtime.startsWith(repo+path.sep)&&!fs.existsSync(path.join(runtime,'daily.lock'))
    &&daily.ok===true&&daily.completedAt&&daily.date===date&&run.latest_session===date
    &&run.identity==='NEW_A_CLOUD_DAILY_V1'&&run.detection_executed===true&&run.dry_run===false,
    'Only the still-current completed daily can recover its retained analysis');
  const claimFile=path.join(root,'runs',date,run.source_sha256,'live','fundamental-analysis','claim.json');
  check(fs.realpathSync(claimFile)===claimFile,'An exact retained claim is required');
  const claim=read(claimFile);
  check(Number.isSafeInteger(claim.claimedCount)&&claim.claimedCount>0
    &&claim.claimedCount===daily.selectorRows,'The retained analysis claim does not match completed detections');
  const analysisConfig=hostBrowserConfig(config,browserSourceReadback,path.dirname(claimFile));
  const fconfig=read(config.fundamentalConfigPath),env=loadEnvironment(fconfig);
  const work=path.join(runtime,'fundamental-recovery',new Date().toISOString().replace(/[:.]/g,'-')+'-'+randomUUID());
  fs.mkdirSync(work,{recursive:true});
  const step=runStep??(async(exe,args,options)=>{
    const code=await command(exe,args,options);
    check(code===0,'Completed fundamental recovery child failed; inspect its retained log');
    return {stdout:fs.readFileSync(options.log+'.stdout','utf8')};
  });
  const accepted=await step(config.pythonPath,['-B','-c',
    'from pathlib import Path; from weak_early_beta.new_a.fundamentals import approved_recovery_source; print(approved_recovery_source(Path.cwd()))'],
    {cwd:repo,env,log:path.join(work,'approved-source'),timeoutMs:300000});
  const source=accepted.stdout.trim();check(/^[a-f0-9]{40}$/.test(source),'The current approved source was not verified');
  const lease={schema:'NEW_A_COMPLETED_FUNDAMENTAL_RECOVERY_V1',source_commit:source,day:date,
    original_daily_started_at:daily.startedAt,completed_daily_sha256:hash(fs.readFileSync(dailyFile)),
    producer_sha256:hash(fs.readFileSync(producer)),claim_sha256:hash(fs.readFileSync(claimFile)),token:randomUUID()};
  const lock=path.join(runtime,'fundamental-recovery.lock'),bytes=JSON.stringify(lease)+'\n';
  fs.writeFileSync(lock,bytes,{flag:'wx',mode:0o600});
  const leaseSha=hash(bytes);
  let result={identity:'NEW_A_COMPLETED_FUNDAMENTAL_RECOVERY_V1',date,source_commit:source,
    claimSha256:lease.claim_sha256,startedAt:new Date().toISOString(),work,ok:false,
    detectionExecuted:false,notificationsSent:0,productionPublished:false};
  try {
    const receipt=await runAnalysis({config:analysisConfig,repo,runtime,today:date,startedAt:daily.startedAt,runDir:work,env,
      runStep:step,expectedCount:claim.claimedCount,completedRecoverySha256:leaseSha,
      browserSourceReadback:analysisConfig.browserSourceReadback??null});
    check(hash(fs.readFileSync(claimFile))===lease.claim_sha256&&hash(fs.readFileSync(dailyFile))===lease.completed_daily_sha256,
      'The retained claim or original daily result changed during recovery');
    result={...result,ok:true,receipt,completedAt:new Date().toISOString()};
    return result;
  } catch(error) {
    result={...result,status:'HELD',error:String(error.message),completedAt:new Date().toISOString()};
    throw error;
  } finally {
    fs.writeFileSync(path.join(work,'result.json'),JSON.stringify(result,null,2)+'\n');
    check(hash(fs.readFileSync(lock))===leaseSha,'Recovery ownership changed; preserve the current lock');
    fs.unlinkSync(lock);
  }
}

// The independently completed append is distinct from the original stopped runner.
// Python verifies its complete evidence and both D1 primaries before creating a claim.
export async function recoverAppendFundamentals({repo,date,appendCompletion,researchClaim=null,runStep,
  runAnalysis=runNewAFundamentalStage,loadEnvironment=loadFundamentalEnvironment,browserSourceReadback=null}) {
  repo=fs.realpathSync(repo);
  check(/^\d{4}-\d{2}-\d{2}$/.test(date)&&path.isAbsolute(appendCompletion),
    'An exact append session and absolute completion evidence are required');
  const config=read(path.join(repo,'.cache/weak_early_beta/daily-runner.config.json'));
  check(fs.realpathSync(config.repoPath)===repo,'Append recovery checkout differs from its runner config');
  const runtime=fs.realpathSync(config.runtimeDir),root=path.join(repo,'.cache/weak_early_beta/new-a-private');
  check(runtime.startsWith(repo+path.sep)&&!fs.existsSync(path.join(runtime,'daily.lock')),
    'An active daily runner prevents append analysis recovery');
  const currentRun=read(path.join(root,'latest-run.json'));
  const claimDir=path.join(root,'runs',date,currentRun.source_sha256,'live','fundamental-analysis');
  const analysisConfig=hostBrowserConfig(config,browserSourceReadback,claimDir);
  const fconfig=read(config.fundamentalConfigPath),env=loadEnvironment(fconfig);
  const work=path.join(runtime,'fundamental-recovery',new Date().toISOString().replace(/[:.]/g,'-')+'-'+randomUUID());
  fs.mkdirSync(work,{recursive:true});
  const step=runStep??(async(exe,args,options)=>{
    const code=await command(exe,args,options);
    check(code===0,'Append fundamental recovery child failed; inspect its retained log');
    return {stdout:fs.readFileSync(options.log+'.stdout','utf8')};
  });
  const args=['-B','-m','weak_early_beta.new_a.fundamental_append_recovery','--runtime',runtime,
    '--date',date,'--append-completion',appendCompletion];
  if(researchClaim!==null) {
    check(path.isAbsolute(researchClaim),'The research claim must be an exact absolute file');
    args.push('--research-claim',researchClaim);
  }
  const prepared=JSON.parse((await step(config.pythonPath,args,
    {cwd:repo,env,log:path.join(work,'append-admission'),timeoutMs:300000})).stdout.trim());
  const lock=path.join(runtime,'fundamental-recovery.lock'),leaseSha=prepared.leaseSha256;
  check(prepared.schema==='NEW_A_APPEND_FUNDAMENTAL_RECOVERY_V1'&&/^[a-f0-9]{64}$/.test(leaseSha)
    &&hash(fs.readFileSync(lock))===leaseSha,'Append admission did not establish the exact analysis lease');
  const lease=read(lock),claimPath=prepared.claimPath;
  const dailyFile=path.join(runtime,'daily-latest.json'),run=read(path.join(root,'latest-run.json'));
  let result={identity:'NEW_A_APPEND_FUNDAMENTAL_RECOVERY_V1',date,source_commit:prepared.source_commit,
    claimSha256:lease.claim_sha256,startedAt:new Date().toISOString(),work,ok:false,
    detectionExecuted:false,notificationsSent:0,productionPublished:false};
  try {
    check(path.resolve(claimPath)===path.join(root,'runs',date,run.source_sha256,'live','fundamental-analysis','claim.json')
      &&hash(fs.readFileSync(claimPath))===lease.claim_sha256
      &&hash(fs.readFileSync(dailyFile))===prepared.pins.stopped_daily_sha256
      &&Number.isSafeInteger(prepared.claimedCount)&&prepared.claimedCount>0,
      'Append admission claim or stopped runner differs');
    if(researchClaim!==null)result.researchSeed=seedAppendResearch({researchClaim,claimPath});
    const receipt=await runAnalysis({config:analysisConfig,repo,runtime,today:date,startedAt:prepared.startedAt,runDir:work,env,
      runStep:step,expectedCount:prepared.claimedCount,completedRecoverySha256:leaseSha,
      browserSourceReadback:analysisConfig.browserSourceReadback??null});
    check(receipt.ok===true&&receipt.status==='COMPLETE'&&receipt.imported===prepared.claimedCount&&receipt.posted===0,
      'Append analysis did not confirm exact HTML-only import');
    for(const [file,pin] of [[claimPath,lease.claim_sha256],[dailyFile,prepared.pins.stopped_daily_sha256],
      [run.snapshot_file,prepared.pins.snapshot_file_sha256],
      [path.join(root,'notification-outbox.sqlite'),prepared.pins.outbox_sha256],
      [path.join(root,'latest-publication.json'),prepared.pins.owner_publication_sha256],
      [path.join(root,'latest-member-publication.json'),prepared.pins.member_publication_sha256],
      ...Object.entries(prepared.evidencePins)]) {
      check(hash(fs.readFileSync(file))===pin,'Append analysis changed preserved detection, publication or SENT evidence');
    }
    result={...result,ok:true,receipt,completedAt:new Date().toISOString()};
    return result;
  } catch(error) {
    result={...result,status:'HELD',error:String(error.message),completedAt:new Date().toISOString()};
    throw error;
  } finally {
    fs.writeFileSync(path.join(work,'result.json'),JSON.stringify(result,null,2)+'\n');
    check(hash(fs.readFileSync(lock))===leaseSha,'Append recovery ownership changed; preserve the current lock');
    fs.unlinkSync(lock);
  }
}

if(process.argv[1]&&path.resolve(process.argv[1])===fileURLToPath(import.meta.url)) {
  const {values}=parseArgs({options:{date:{type:'string'},'append-completion':{type:'string'},'research-claim':{type:'string'},
    'browser-source-readback':{type:'string'},'browser-source-readback-sha256':{type:'string'}}});
  if(values['research-claim']&&!values['append-completion'])throw new Error('A research claim requires explicit append completion evidence');
  const options={repo:path.resolve(import.meta.dirname,'../..'),date:values.date};
  if(values['browser-source-readback']!==undefined||values['browser-source-readback-sha256']!==undefined) {
    check(typeof values['browser-source-readback']==='string'&&path.isAbsolute(values['browser-source-readback'])
      &&/^[a-f0-9]{64}$/.test(values['browser-source-readback-sha256']||''),
      'Host browser evidence requires both its absolute path and fixed SHA256');
    options.browserSourceReadback={path:values['browser-source-readback'],sha256:values['browser-source-readback-sha256']};
  }
  (values['append-completion']
    ?recoverAppendFundamentals({...options,appendCompletion:values['append-completion'],researchClaim:values['research-claim']??null})
    :recoverCompletedFundamentals(options))
    .then(value=>console.log(JSON.stringify(value)))
    .catch(error=>{console.error(error.message);process.exitCode=1;});
}
