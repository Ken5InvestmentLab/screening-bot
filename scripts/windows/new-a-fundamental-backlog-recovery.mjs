// Recover one admitted historical claim. No daily replay, publication or Discord sender.
import fs from 'node:fs';
import path from 'node:path';
import { createHash, randomUUID } from 'node:crypto';
import { fileURLToPath } from 'node:url';
import { parseArgs, isDeepStrictEqual } from 'node:util';
import { command, loadFundamentalEnvironment } from './weak-early-beta-fundamental-runner.mjs';
import { runPremiumResearch } from './new-a-fundamental-stage.mjs';
import { acquireTaskEntryArbitration } from './task-entry-arbitration.mjs';

const hash = bytes => createHash('sha256').update(bytes).digest('hex');
const read = file => JSON.parse(fs.readFileSync(file, 'utf8').replace(/^\uFEFF/, ''));
const check = (ok, reason) => { if (!ok) throw Error(reason); };
const SCHEMA = 'NEW_A_RETAINED_FUNDAMENTAL_RECOVERY_V1';

function pinHostEvidence(value, claimDir) {
  if (value === null) return null;
  check(value && typeof value.path === 'string' && path.isAbsolute(value.path)
    && /^[a-f0-9]{64}$/.test(value.sha256 || ''), 'Host evidence requires an absolute path and fixed SHA256');
  const file = path.resolve(value.path), stat = fs.lstatSync(file);
  check(fs.realpathSync(file) === file && stat.isFile() && !stat.isSymbolicLink()
    && stat.size > 0 && stat.size <= 1024 * 1024
    && file !== claimDir && !file.startsWith(claimDir + path.sep)
    && hash(fs.readFileSync(file)) === value.sha256, 'Host evidence changed or escaped its trusted parent');
  return Object.freeze({path:file, sha256:value.sha256});
}

export function seedRetainedResearch({input, sha256, claim, destination}) {
  check(typeof input === 'string' && path.isAbsolute(input) && /^[a-f0-9]{64}$/.test(sha256 || ''),
    'Research seed requires its absolute path and fixed SHA256');
  const file = fs.realpathSync(input), stat = fs.lstatSync(file), raw = fs.readFileSync(file);
  check(file === path.resolve(input) && stat.isFile() && !stat.isSymbolicLink()
    && stat.size > 0 && stat.size <= 8 * 1024 * 1024 && hash(raw) === sha256,
    'Research seed changed or is not a bounded regular file');
  const value = JSON.parse(raw.toString('utf8').replace(/^\uFEFF/, ''));
  check(value.claimId === claim.claimId && Array.isArray(value.reports)
    && value.reports.length === claim.claimedCount
    && new Set(value.reports.map(row => row.alertId)).size === claim.claimedCount
    && claim.alerts.every(alert => value.reports.some(row => row.alertId === alert.alertId
      && row.symbolCode === alert.symbolCode && row.signalDate === alert.signalDate
      && row.analysisCutoff === alert.analysisCutoff && (!alert.symbolName || row.symbolName === alert.symbolName)
      && (row.receivedAt === undefined || row.receivedAt === alert.receivedAt))),
    'Research seed changes the exact claim, alerts, symbols, days or cutoff');
  check(fs.realpathSync(path.dirname(destination)) === path.dirname(destination), 'Research seed destination escaped its owner');
  if (fs.existsSync(destination)) check(fs.readFileSync(destination).equals(raw), 'A different pending draft already exists');
  else fs.writeFileSync(destination, raw, {flag:'wx', mode:0o600});
  return {path:file, sha256};
}

export async function recoverUnderArbitration({repo, claimPath, origin=null, originSha256=null,
  issuerDateEvidence=null, browserSourceReadback=null, runStep, runResearch=runPremiumResearch,
  invokeAnalysis=command, loadEnvironment=loadFundamentalEnvironment, researchInput=null,
  researchInputSha256=null, verifyRetainedOnly=false}, arbitration) {
  repo = fs.realpathSync(repo);
  const config = read(path.join(repo, '.cache/weak_early_beta/daily-runner.config.json'));
  check(fs.realpathSync(config.repoPath) === repo && typeof claimPath === 'string' && path.isAbsolute(claimPath),
    'Retained recovery requires its configured checkout and original absolute claim');
  claimPath = fs.realpathSync(claimPath);
  const runtime = fs.realpathSync(config.runtimeDir);
  check(runtime.startsWith(repo + path.sep), 'Recovery runtime escaped its selected checkout');
  check(!verifyRetainedOnly || (researchInput !== null && researchInputSha256 !== null),
    "Verify-retained-only requires an explicit reviewed research seed and SHA256");
  const originalClaimRaw = fs.readFileSync(claimPath), originalClaim = JSON.parse(originalClaimRaw);
  const fundamentalConfig = read(config.fundamentalConfigPath), env = loadEnvironment(fundamentalConfig);
  const step = runStep ?? (async (exe, args, options) => {
    const code = await command(exe, args, options);
    check(code === 0, 'Retained analysis child failed; inspect its owned log without replaying the daily');
    return {stdout:fs.readFileSync(options.log + '.stdout', 'utf8')};
  });
  const admissionLog = path.join(runtime, 'retained-admission-' + hash(originalClaimRaw) + '-' + randomUUID());
  const baseArgs = ['-B', '-m', 'weak_early_beta.new_a.fundamental_backlog'];
  const args = [...baseArgs, 'begin', '--runtime', runtime, '--claim', claimPath,
    '--arbitration-sha256', arbitration.sha256];
  if (researchInput !== null || researchInputSha256 !== null) {
    check(typeof researchInput === 'string' && path.isAbsolute(researchInput)
      && /^[a-f0-9]{64}$/.test(researchInputSha256 || '') && hash(fs.readFileSync(researchInput)) === researchInputSha256,
      'Research input requires its exact absolute path and fixed SHA256');
    args.push('--research-input-sha256', researchInputSha256);
  }
  if (origin !== null || originSha256 !== null) {
    check(typeof origin === 'string' && path.isAbsolute(origin) && /^[a-f0-9]{64}$/.test(originSha256 || ''),
      'Manual origin requires both its exact absolute path and fixed SHA256');
    args.push('--origin', origin, '--origin-sha256', originSha256);
  }
  const prepared = JSON.parse((await step(config.pythonPath, args,
    {cwd:repo, env, capture:true, waitForOwnedExit:true, timeoutMs:300000, log:admissionLog})).stdout);
  const lock = path.join(runtime, 'fundamental-recovery.lock');
  check(prepared.schema === SCHEMA && /^[a-f0-9]{64}$/.test(prepared.leaseSha256 || '')
    && hash(fs.readFileSync(lock)) === prepared.leaseSha256, 'Admission did not create the exact retained lease');
  const lease = read(lock), work = fs.realpathSync(prepared.work), claimDir = path.join(work, 'fundamental-analysis');
  const leaseHash = prepared.leaseSha256;
  let result = {identity:SCHEMA, date:prepared.date, source_commit:prepared.source_commit, work,
    ok:false, originalClaimSha256:hash(originalClaimRaw), detectionExecuted:false,
    notificationsSent:0, productionPublished:false, startedAt:new Date().toISOString()};
  if (prepared.unpublished === true) result.unpublishedAdmission = {
    path:prepared.admittedLeaseFile, sha256:prepared.admittedLeaseSha256,
  };
  let finishAttempted = false, finishConfirmed = false;
  const verifyOwner = () => {
    arbitration.assertOwner();
    check(!['daily.lock', 'fundamental-correction.lock'].some(name => fs.existsSync(path.join(runtime, name))),
      'A concurrent daily or correction owner appeared; retain research without registering it');
    check(hash(fs.readFileSync(lock)) === leaseHash
      && hash(fs.readFileSync(claimPath)) === hash(originalClaimRaw)
      && prepared.claimPath === path.join(claimDir, 'claim.json')
      && prepared.reportPath === path.join(claimDir, 'reports.json')
      && hash(fs.readFileSync(prepared.claimPath)) === lease.claim_sha256
      && isDeepStrictEqual(read(prepared.claimPath), originalClaim), 'Retained owner or original claim changed');
    for (const evidence of [issuerDateEvidence, browserSourceReadback,
      researchInput ? {path:researchInput, sha256:researchInputSha256} : null]) {
      if (evidence) check(hash(fs.readFileSync(evidence.path)) === evidence.sha256, 'Fixed host source evidence changed');
    }
  };
  try {
    check(work.startsWith(path.join(runtime, 'fundamental-backlog') + path.sep)
      && lease.claim_path === claimPath && lease.claim_sha256 === hash(originalClaimRaw)
      && Number.isSafeInteger(prepared.claimedCount) && prepared.claimedCount === originalClaim.claimedCount
      && prepared.claimedCount > 0, 'Admission changed the retained claim scope');
    issuerDateEvidence = pinHostEvidence(issuerDateEvidence, claimDir);
    browserSourceReadback = pinHostEvidence(browserSourceReadback, claimDir);
    if (researchInput !== null) {
      check(lease.research_input_sha256 === researchInputSha256, 'Admission did not bind this fixed research seed');
      result.researchSeed = seedRetainedResearch({input:researchInput, sha256:researchInputSha256,
        claim:originalClaim, destination:path.join(claimDir, 'pending-reports.json')});
    }
    verifyOwner();
    const transient = {...config, ...(issuerDateEvidence ? {issuerDateEvidence} : {}),
      ...(browserSourceReadback ? {browserSourceReadback} : {})};
    const guardedStep = async (...values) => { verifyOwner(); return step(...values); };
    const guardedAnalysis = async (...values) => { verifyOwner(); return invokeAnalysis(...values); };
    const reportHash = await runResearch({claim:originalClaim, claimPath:prepared.claimPath,
      reportPath:prepared.reportPath, config:transient, repo, runDir:work, env,
      runStep:guardedStep, invokeAnalysis:guardedAnalysis, issuerDateEvidence, browserSourceReadback,
      retainedOnlySha256:verifyRetainedOnly ? researchInputSha256 : null});
    verifyOwner();
    check(/^[a-f0-9]{64}$/.test(reportHash || '') && hash(fs.readFileSync(prepared.reportPath)) === reportHash,
      'Full research did not retain its exact final report bytes');
    const targets = read(path.join(claimDir, 'validation-targets.json'));
    check(targets.claimId === originalClaim.claimId && Number.isSafeInteger(targets.pass) && targets.pass >= 0
      && Array.isArray(targets.repairTargets) && targets.repairTargets.length === 0,
      'The final full research batch still has repair targets');
    // Failed passes can leave stderr only. Preserve them and pin exactly the final validated bytes.
    const full = path.join(work, 'fundamental-validation', `legacy-${targets.pass}-full.stdout`);
    check(fs.realpathSync(full) === full && fs.lstatSync(full).isFile(), 'Final full validation log escaped its owner');
    const raw = fs.readFileSync(full);
    const value = JSON.parse(raw.toString('utf8').replace(/^\uFEFF/, ''));
    check(value.ok === true && value.posted === 0 && Array.isArray(value.results)
      && value.results.length === originalClaim.claimedCount
      && originalClaim.alerts.every(alert => value.results.some(row =>
        row.alertId === alert.alertId && row.dryRun === true && !row.skipped)),
      'The full shared HTML-only dry-run did not pass the retained claim');
    const researchResult = {schema:'NEW_A_BACKLOG_FULL_RESEARCH_RESULT_V1', ok:true,
      claim_sha256:lease.claim_sha256, reports_sha256:reportHash, lease_sha256:leaseHash,
      stage_sha256:hash(fs.readFileSync(path.join(repo, 'scripts/windows/new-a-fundamental-stage.mjs'))),
      full_validation_stdout_sha256:hash(raw), posted:0};
    fs.writeFileSync(path.join(work, 'research-result.json'), JSON.stringify(researchResult) + '\n', {flag:'wx'});
    finishAttempted = true;
    const finished = JSON.parse((await guardedStep(config.pythonPath, [...baseArgs, 'finish', '--runtime', runtime,
      '--lease-sha256', leaseHash, '--reports-sha256', reportHash],
    {cwd:repo, env, capture:true, waitForOwnedExit:true, timeoutMs:300000, log:path.join(work, 'finish')})).stdout);
    check(finished.schema === SCHEMA && finished.ok === true && finished.status === 'VERIFIED_NOT_PUBLISHED'
      && finished.imported === prepared.claimedCount && finished.posted === 0
      && finished.productionPublished === false && finished.detectionExecuted === false,
      'Retained finish did not confirm the exact immutable HTML-only registration');
    finishConfirmed = true;
    result = {...result, ok:true, receipt:finished, completedAt:new Date().toISOString()};
    return result;
  } catch (error) {
    result = {...result, status:'HELD', error:String(error.message), completedAt:new Date().toISOString()};
    throw error;
  } finally {
    fs.writeFileSync(path.join(work, 'result.json'), JSON.stringify(result, null, 2) + '\n', {flag:'wx'});
    check(hash(fs.readFileSync(lock)) === leaseHash, 'Recovery ownership changed; preserve its current lock');
    check(!finishAttempted || finishConfirmed,
      'The local finish outcome is unknown; preserve both leases and reconcile the same validated bytes without reanalysis');
    await step(config.pythonPath, [...baseArgs, 'close', '--runtime', runtime, '--lease-sha256', leaseHash],
      {cwd:repo, env, capture:true, waitForOwnedExit:true, timeoutMs:60000, log:path.join(work, 'close')});
  }
}

export async function recoverRetainedFundamentals(options) {
  const repo = fs.realpathSync(options.repo);
  const config = read(path.join(repo, '.cache/weak_early_beta/daily-runner.config.json'));
  check(fs.realpathSync(config.repoPath) === repo, 'Retained recovery checkout differs');
  const runtime = fs.realpathSync(config.runtimeDir);
  check(runtime.startsWith(repo + path.sep)
    && !['daily.lock', 'fundamental-recovery.lock', 'fundamental-correction.lock'].some(name => fs.existsSync(path.join(runtime, name))),
    'An existing daily or research owner prevents retained recovery');
  const arbitration = acquireTaskEntryArbitration(runtime, {kind:'RETAINED_FUNDAMENTAL_RECOVERY'});
  try { return await recoverUnderArbitration({...options, repo}, arbitration); }
  finally {
    check(!fs.existsSync(path.join(runtime, 'fundamental-recovery.lock')),
      'The recovery lease is unresolved; preserve task arbitration for reconciliation');
    arbitration.release();
  }
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const {values} = parseArgs({options:{claim:{type:'string'}, origin:{type:'string'}, 'origin-sha256':{type:'string'},
    'issuer-date-evidence':{type:'string'}, 'issuer-date-evidence-sha256':{type:'string'},
    'research-input':{type:'string'}, 'research-input-sha256':{type:'string'}, 'verify-retained-only':{type:'boolean'},
    'browser-source-readback':{type:'string'}, 'browser-source-readback-sha256':{type:'string'}}});
  const options = {repo:path.resolve(import.meta.dirname, '../..'), claimPath:values.claim,
    origin:values.origin ?? null, originSha256:values['origin-sha256'] ?? null,
    researchInput:values['research-input'] ?? null, researchInputSha256:values['research-input-sha256'] ?? null,
    verifyRetainedOnly:values['verify-retained-only'] === true};
  for (const [flag, key] of [['issuer-date-evidence', 'issuerDateEvidence'], ['browser-source-readback', 'browserSourceReadback']]) {
    if (values[flag] !== undefined || values[flag + '-sha256'] !== undefined) {
      check(typeof values[flag] === 'string' && typeof values[flag + '-sha256'] === 'string', 'Both host evidence arguments are required');
      options[key] = {path:values[flag], sha256:values[flag + '-sha256']};
    }
  }
  recoverRetainedFundamentals(options).then(value => console.log(JSON.stringify(value)))
    .catch(error => { console.error(error.message); process.exitCode = 1; });
}
