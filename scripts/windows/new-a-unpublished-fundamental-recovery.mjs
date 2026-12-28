// Continue only a genuine unpublished retained day; never replay OHLCV detection.
import fs from 'node:fs';
import path from 'node:path';
import { createHash, randomUUID } from 'node:crypto';
import { fileURLToPath } from 'node:url';
import { parseArgs } from 'node:util';
import { acquireTaskEntryArbitration } from './task-entry-arbitration.mjs';
import { recoverUnderArbitration } from './new-a-fundamental-backlog-recovery.mjs';
import { command, loadFundamentalEnvironment } from './weak-early-beta-fundamental-runner.mjs';
import { loadDotEnv } from './weak-early-beta-daily-runner.mjs';

const read = file => JSON.parse(fs.readFileSync(file, 'utf8').replace(/^\uFEFF/, ''));
const hash = raw => createHash('sha256').update(raw).digest('hex');
const check = (ok, why) => { if (!ok) throw Error(why); };

export async function recoverUnpublishedDay({repo, entryInvocation=null, runStep,
  recover= recoverUnderArbitration, loadEnvironment=loadFundamentalEnvironment,
  researchInput=null, researchInputSha256=null, issuerDateEvidence=null}) {
  repo = fs.realpathSync(repo);
  const config = read(path.join(repo, '.cache/weak_early_beta/daily-runner.config.json'));
  const runtime = fs.realpathSync(config.runtimeDir), root = path.join(repo, '.cache/weak_early_beta/new-a-private');
  check(fs.realpathSync(config.repoPath) === repo && runtime.startsWith(repo + path.sep), 'Unpublished checkout differs');
  const arbFile = path.join(runtime, 'task-entry.lock');
  if (entryInvocation !== null) {
    const until = Date.now() + 10000;
    while (fs.existsSync(arbFile)) {
      check(fs.readFileSync(arbFile, 'utf8') === entryInvocation && Date.now() < until,
        'Another launch owner prevents unpublished recovery');
      await new Promise(resolve => setTimeout(resolve, 50));
    }
  }
  check(!['daily.lock','fundamental-recovery.lock','fundamental-correction.lock'].some(name => fs.existsSync(path.join(runtime,name))),
    'An existing owner prevents unpublished recovery');
  const arbitration = acquireTaskEntryArbitration(runtime, {kind:'RETAINED_FUNDAMENTAL_RECOVERY'});
  try {
    const daily = read(path.join(runtime, 'daily-latest.json')), run = read(path.join(root, 'latest-run.json'));
    check(daily.identity === 'WEAK_EARLY_CLOUD_DAILY_V1' && daily.status === 'WAITING_FOR_FUNDAMENTALS'
      && daily.ok === false && daily.publicationBlocked === true && daily.dataPublicationComplete === false
      && run.latest_session === daily.date && run.snapshot_sha256 === daily.new_a?.snapshot_sha256,
      'Only the still-current unpublished WAITING day can recover');
    const origin = path.join(runtime, 'daily-' + daily.startedAt.replace(/[:.]/g, '-') , 'result.json');
    const originSha256 = hash(fs.readFileSync(origin));
    check(hash(fs.readFileSync(path.join(runtime, 'daily-latest.json'))) === originSha256,
      'The original unpublished archive differs from its current terminal');
    const claimPath = path.join(root, 'runs', daily.date, run.source_sha256, 'live/fundamental-analysis/claim.json');
    const claimSha = hash(fs.readFileSync(claimPath));
    // Publication uses the ordinary Cloud environment, never Premium's dotenv.
    // The unchanged retained research host loads its own sanitized model env.
    const env = {...process.env};
    loadDotEnv(env,path.join(repo,'.env'));
    loadDotEnv(env,path.join(repo,'weak-early-beta-gate','.env'));
    const step = runStep ?? (async (exe, args, options) => {
      const exit = await command(exe, args, options);
      check(exit === 0, 'Unpublished continuation stopped; reconcile its retained stage logs');
      return {stdout:fs.readFileSync(options.log + '.stdout', 'utf8')};
    });
    let admission;
    const positive = path.join(root, 'fundamentals/verified', daily.date + '.json');
    if (!fs.existsSync(positive)) {
      // Retained-only continuation accepts an optional external evidence file.
      // Check both pins before admission. The normal host rechecks the file and
      // its individual originals throughout validation and registration.
      if (issuerDateEvidence !== null) {
        const {path:file,sha256} = issuerDateEvidence;
        check(typeof researchInput === 'string' && path.isAbsolute(researchInput)
          && /^[a-f0-9]{64}$/.test(researchInputSha256 || '')
          && hash(fs.readFileSync(researchInput)) === researchInputSha256,
          'Issuer evidence requires the exact retained research seed');
        check(typeof file === 'string' && path.isAbsolute(file) && /^[a-f0-9]{64}$/.test(sha256 || ''),
          'Issuer evidence requires both absolute path and fixed SHA256');
        const resolved = path.resolve(file), stat = fs.lstatSync(resolved);
        check(fs.realpathSync(resolved) === resolved && stat.isFile() && !stat.isSymbolicLink()
          && stat.size > 0 && stat.size <= 1024 * 1024
          && !resolved.startsWith(path.dirname(claimPath) + path.sep)
          && hash(fs.readFileSync(resolved)) === sha256, 'Issuer evidence changed or is not an external regular file');
        issuerDateEvidence = Object.freeze({path:resolved,sha256});
      }
      const researched = await recover({repo, claimPath, origin, originSha256, runStep:step, loadEnvironment,
        ...(issuerDateEvidence === null ? {} : {issuerDateEvidence}),
        ...(researchInput === null && researchInputSha256 === null ? {} : {
          researchInput, researchInputSha256, verifyRetainedOnly:true,
        })}, arbitration);
      check(researched.ok === true && researched.productionPublished === false && researched.notificationsSent === 0
        && researched.unpublishedAdmission, 'Retained research did not confirm unpublished admission');
      admission = researched.unpublishedAdmission;
    } else {
      const directory = path.join(runtime, 'fundamental-backlog');
      const matches = fs.existsSync(directory) ? fs.readdirSync(directory).flatMap(name => {
        const file = path.join(directory, name, 'admitted-unpublished-lease.json'), result = path.join(directory, name, 'verified-result.json');
        if (!fs.existsSync(file) || !fs.existsSync(result)) return [];
        const lease = read(file), saved = read(result), receipt = read(positive);
        return lease.unpublished === true && lease.claim_sha256 === claimSha && lease.origin_sha256 === originSha256
          && saved.ok === true && saved.status === 'VERIFIED_NOT_PUBLISHED' && saved.receiptSha256 === receipt.sha256
          ? [{path:file,sha256:hash(fs.readFileSync(file))}] : [];
      }) : [];
      check(matches.length === 1, 'Verified research requires one genuine saved unpublished admission; do not reanalyse');
      [admission] = matches;
    }
    arbitration.assertOwner();
    check(!fs.existsSync(path.join(runtime,'fundamental-recovery.lock')), 'Research lease remains unresolved');
    check(path.isAbsolute(admission.path) && /^[a-f0-9]{64}$/.test(admission.sha256 || '')
      && hash(fs.readFileSync(admission.path)) === admission.sha256, 'Unpublished saved lease changed');
    const receipt = JSON.parse((await step(config.pythonPath,
      ['-B','-m','weak_early_beta.new_a.fundamental_unpublished_delivery','--runtime',runtime,
        '--lease-file',admission.path,'--lease-sha256',admission.sha256,'--arbitration-sha256',arbitration.sha256],
      // This single child performs both publications, all primary readbacks
      // and the final outbox reconciliation. Allow a 30-minute window per
      // publication. Individual network deadlines and the JST gate still apply.
      {cwd:repo,env,capture:true,timeoutMs:2 * 30 * 60_000,
        log:path.join(path.dirname(admission.path),'unpublished-delivery-'+randomUUID())})).stdout);
    const deferred=receipt.status==='PUBLICATION_COMPLETE_NOTIFICATION_DATE_HELD'&&receipt.ok===false
      &&receipt.analysisComplete===true&&receipt.notificationDeferred===true&&receipt.notificationsSent===0;
    check(receipt.identity === 'NEW_A_UNPUBLISHED_FUNDAMENTAL_DELIVERY_V1' && (receipt.ok === true||deferred)
      && receipt.date === daily.date && receipt.detectionExecuted === false && receipt.productionPublished === true
      &&(deferred||receipt.notificationReconciliation?.pending_discord_messages === 0),
      'Unpublished continuation did not confirm normal publication and notification');
    return receipt;
  } finally {
    check(!fs.existsSync(path.join(runtime, 'fundamental-recovery.lock')),
      'Unknown research outcome retains arbitration for same-owner reconciliation');
    arbitration.release();
  }
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const {values} = parseArgs({options:{'entry-invocation':{type:'string'},
    'issuer-date-evidence':{type:'string'}, 'issuer-date-evidence-sha256':{type:'string'},
    'research-input':{type:'string'}, 'research-input-sha256':{type:'string'}}});
  const issuerDateEvidence = values['issuer-date-evidence'] === undefined
    && values['issuer-date-evidence-sha256'] === undefined ? null
    : {path:values['issuer-date-evidence'],sha256:values['issuer-date-evidence-sha256']};
  recoverUnpublishedDay({repo:path.resolve(import.meta.dirname,'../..'),entryInvocation:values['entry-invocation'] ?? null, issuerDateEvidence,
    researchInput:values['research-input'] ?? null, researchInputSha256:values['research-input-sha256'] ?? null})
    .then(value => console.log(JSON.stringify(value)))
    .catch(error => {console.error(error.message);process.exitCode=1;});
}
