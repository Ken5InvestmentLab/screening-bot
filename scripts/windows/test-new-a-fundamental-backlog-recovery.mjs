import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import { createHash } from 'node:crypto';
import { recoverRetainedFundamentals, seedRetainedResearch } from './new-a-fundamental-backlog-recovery.mjs';
import { acquireTaskEntryArbitration, assertNoFundamentalOwner } from './task-entry-arbitration.mjs';
import { taskEntry } from './weak-early-beta-task-entry.mjs';

const hash = raw => createHash('sha256').update(raw).digest('hex');
const read = file => JSON.parse(fs.readFileSync(file, 'utf8'));
const write = (file, value) => { fs.mkdirSync(path.dirname(file), {recursive:true}); fs.writeFileSync(file, JSON.stringify(value)); };

function fixture(t) {
  const repo = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'cloud-retained-test-')));
  t.after(() => fs.rmSync(repo, {recursive:true, force:true}));
  const runtime = path.join(repo, '.cache/weak_early_beta/runtime'); fs.mkdirSync(runtime, {recursive:true});
  const config = {repoPath:repo, runtimeDir:runtime, pythonPath:'synthetic-python', nodePath:'synthetic-node',
    fundamentalConfigPath:path.join(repo, 'synthetic-fundamental-config.json')};
  write(path.join(repo, '.cache/weak_early_beta/daily-runner.config.json'), config);
  write(config.fundamentalConfigPath, {repoPath:repo});
  const claim = {claimId:'a'.repeat(64), claimedCount:1, analysisStartedAt:'2026-11-25T08:02:35.307Z', alerts:[{
    alertId:'new-a:'+'b'.repeat(64), symbolCode:'4113', symbolName:'Synthetic issuer', signalDate:'2026-11-25',
    receivedAt:'2026-11-25T07:59:38Z', analysisCutoff:'2026-11-25T08:02:35.307Z'}]};
  const claimPath = path.join(repo, 'retained-original/fundamental-analysis/claim.json'); write(claimPath, claim);
  const originalPending = path.join(path.dirname(claimPath), 'pending-reports.json');
  write(originalPending, {claimId:claim.claimId, reports:[{...claim.alerts[0], auditStatus:'pending'}]});
  const stage = path.join(repo, 'scripts/windows/new-a-fundamental-stage.mjs');
  fs.mkdirSync(path.dirname(stage), {recursive:true}); fs.writeFileSync(stage, '// isolated selected stage');
  const state = {researchCalls:0, beginCalls:0, finishCalls:0, closeCalls:0};
  const lock = path.join(runtime, 'fundamental-recovery.lock');
  const step = async (exe, args, options) => {
    assert.equal(options.waitForOwnedExit, true);
    const action = args[args.indexOf('weak_early_beta.new_a.fundamental_backlog') + 1];
    if (action === 'begin') {
      state.beginCalls++;
      const arb = path.join(runtime, 'task-entry.lock'), owner = read(arb);
      assert.equal(owner.owner_kind, 'RETAINED_FUNDAMENTAL_RECOVERY'); assert.equal(owner.pid, process.pid);
      assert.equal(args[args.indexOf('--arbitration-sha256') + 1], hash(fs.readFileSync(arb)));
      if (state.failAdmission) throw Error('isolated admission refused');
      const work = path.join(runtime, 'fundamental-backlog', 'owned-attempt');
      const copy = path.join(work, 'fundamental-analysis/claim.json');
      fs.mkdirSync(path.dirname(copy), {recursive:true}); fs.copyFileSync(claimPath, copy);
      const seedIndex = args.indexOf('--research-input-sha256');
      const lease = {claim_path:claimPath, claim_sha256:hash(fs.readFileSync(claimPath)),
        research_input_sha256:seedIndex < 0 ? null : args[seedIndex + 1]};
      write(lock, lease); state.work = work; state.copy = copy;
      return {stdout:JSON.stringify({schema:'NEW_A_RETAINED_FUNDAMENTAL_RECOVERY_V1',
        source_commit:'e'.repeat(40), leaseSha256:hash(fs.readFileSync(lock)), claimPath:copy,
        reportPath:path.join(path.dirname(copy), 'reports.json'), claimedCount:1, date:'2026-11-25', work})};
    }
    if (action === 'finish') {
      state.finishCalls++;
      if (state.unknownFinish) throw Error('isolated interrupted finish response');
      return {stdout:JSON.stringify({schema:'NEW_A_RETAINED_FUNDAMENTAL_RECOVERY_V1', ok:true,
        status:'VERIFIED_NOT_PUBLISHED', imported:1, posted:0, productionPublished:false, detectionExecuted:false})};
    }
    assert.equal(action, 'close'); state.closeCalls++; fs.unlinkSync(lock); return {stdout:'{"ok":true}'};
  };
  const research = async options => {
    state.researchCalls++;
    assert.deepEqual(options.claim, claim);
    assert.equal(options.claim.analysisStartedAt, '2026-11-25T08:02:35.307Z');
    assert.equal(options.repo, repo);
    if (state.onResearch) await state.onResearch(options);
    const reports = {claimId:claim.claimId, reports:[{...claim.alerts[0], auditStatus:'pass'}]};
    write(options.reportPath, reports);
    write(path.join(options.runDir, 'fundamental-validation/legacy-0-full.stdout'), {
      ok:true, posted:0, results:[{alertId:claim.alerts[0].alertId, dryRun:true}]});
    write(path.join(path.dirname(options.claimPath), 'validation-targets.json'), {claimId:claim.claimId, pass:0, repairTargets:[]});
    return hash(fs.readFileSync(options.reportPath));
  };
  return {repo, runtime, config, claim, claimPath, originalPending, lock, state,
    options:{repo, claimPath, runStep:step, runResearch:research, loadEnvironment:()=>({})}};
}

test('retained claim uses full research validation then exact finish without replay or original writes', async t => {
  const f = fixture(t), before = fs.readFileSync(f.originalPending), original = fs.readFileSync(f.claimPath);
  const result = await recoverRetainedFundamentals(f.options);
  assert.equal(result.ok, true); assert.equal(result.date, '2026-11-25');
  assert.equal(result.productionPublished, false); assert.equal(result.notificationsSent, 0);
  assert.equal(f.state.researchCalls, 1); assert.equal(f.state.finishCalls, 1); assert.equal(f.state.closeCalls, 1);
  assert(fs.readFileSync(f.originalPending).equals(before)); assert(fs.readFileSync(f.claimPath).equals(original));
  assert(!fs.existsSync(f.lock)); assert(!fs.existsSync(path.join(f.runtime, 'task-entry.lock')));
  assert(!fs.existsSync(path.join(f.runtime, 'daily.lock')));
});

test('retained finish uses only the exact final pass and preserves failed repair output', async t => {
  for (const mode of ['repaired', 'missing', 'empty', 'wrong-alert']) {
    const f = fixture(t), runResearch = f.options.runResearch;
    let prior, final;
    f.options.runResearch = async options => {
      const sha = await runResearch(options);
      prior = path.join(options.runDir, 'fundamental-validation/legacy-0-full.stdout');
      final = path.join(options.runDir, 'fundamental-validation/legacy-1-full.stdout');
      const receipt = read(prior);
      if (mode === 'repaired') fs.writeFileSync(prior, '');
      if (mode === 'wrong-alert') receipt.results[0].alertId = 'different';
      if (mode === 'empty') fs.writeFileSync(final, '');
      else if (mode !== 'missing') write(final, receipt);
      write(path.join(path.dirname(options.claimPath), 'validation-targets.json'),
        {claimId:f.claim.claimId, pass:1, repairTargets:[]});
      return sha;
    };
    if (mode === 'repaired') {
      const result = await recoverRetainedFundamentals(f.options);
      assert.equal(result.ok, true);
      assert.equal(f.state.finishCalls, 1);
      assert.equal(fs.statSync(prior).size, 0);
      assert.equal(read(path.join(f.state.work, 'research-result.json')).full_validation_stdout_sha256,
        hash(fs.readFileSync(final)));
    } else {
      await assert.rejects(recoverRetainedFundamentals(f.options));
      assert.equal(f.state.finishCalls, 0);
      assert.equal(read(prior).ok, true);
    }
  }
});

test('existing daily/research/arbitration owners prevent a second recovery and are preserved', async t => {
  for (const name of ['daily.lock', 'fundamental-recovery.lock', 'fundamental-correction.lock', 'task-entry.lock']) {
    const f = fixture(t), file = path.join(f.runtime, name); fs.writeFileSync(file, 'OTHER-UNKNOWN');
    await assert.rejects(recoverRetainedFundamentals(f.options));
    assert.equal(fs.readFileSync(file, 'utf8'), 'OTHER-UNKNOWN'); assert.equal(f.state.beginCalls, 0);
  }
});

test('failed admission or failed research cleans only its actual leases', async t => {
  const f = fixture(t); f.state.failAdmission = true;
  await assert.rejects(recoverRetainedFundamentals(f.options), /admission refused/);
  assert(!fs.existsSync(path.join(f.runtime, 'task-entry.lock')));
  const g = fixture(t); g.state.onResearch = () => { throw Error('isolated research held'); };
  await assert.rejects(recoverRetainedFundamentals(g.options), /research held/);
  assert(!fs.existsSync(g.lock)); assert(!fs.existsSync(path.join(g.runtime, 'task-entry.lock')));
});

test('changed unknown lease and ambiguous finish are retained for explicit same-owner reconciliation', async t => {
  const f = fixture(t); f.state.onResearch = () => fs.writeFileSync(f.lock, 'UNKNOWN-REPLACEMENT');
  await assert.rejects(recoverRetainedFundamentals(f.options), /unresolved/);
  assert.equal(fs.readFileSync(f.lock, 'utf8'), 'UNKNOWN-REPLACEMENT');
  assert(fs.existsSync(path.join(f.runtime, 'task-entry.lock')));
  const g = fixture(t); g.state.unknownFinish = true;
  await assert.rejects(recoverRetainedFundamentals(g.options), /unresolved/);
  assert(fs.existsSync(g.lock)); assert(fs.existsSync(path.join(g.runtime, 'task-entry.lock')));
  assert.equal(g.state.closeCalls, 0);
});

test('fixed issuer evidence is passed to the ordinary full research path and changes are rejected', async t => {
  const f = fixture(t), evidence = path.join(f.repo, 'host-date-evidence.json'); write(evidence, {test:'host source proof'});
  const supplied = {path:evidence, sha256:hash(fs.readFileSync(evidence))};
  f.state.onResearch = options => assert.deepEqual(options.issuerDateEvidence, supplied);
  assert.equal((await recoverRetainedFundamentals({...f.options, issuerDateEvidence:supplied})).ok, true);
  const g = fixture(t), other = path.join(g.repo, 'host.json'); write(other, {test:true});
  await assert.rejects(recoverRetainedFundamentals({...g.options,
    issuerDateEvidence:{path:other, sha256:'0'.repeat(64)}}), /Host evidence changed/);
  assert.equal(g.state.researchCalls, 0);
});

test('explicit out-only seed preserves the original pending draft and still invokes full validation', async t => {
  const f = fixture(t), input = path.join(f.repo, 'out-only/reports.json');
  write(input, {claimId:f.claim.claimId, reports:[{...f.claim.alerts[0], auditStatus:'pass'}]});
  const before = fs.readFileSync(f.originalPending);
  f.state.onResearch = options => assert.deepEqual(read(path.join(path.dirname(options.claimPath), 'pending-reports.json')), read(input));
  const result = await recoverRetainedFundamentals({...f.options, researchInput:input, researchInputSha256:hash(fs.readFileSync(input))});
  assert.equal(result.ok, true); assert.equal(f.state.researchCalls, 1); assert.equal(f.state.finishCalls, 1);
  assert(fs.readFileSync(f.originalPending).equals(before));
});

test('unknown alert, foreign cutoff and changed seed bytes fail without importing', t => {
  const f = fixture(t), destination = path.join(f.repo, 'owned/pending-reports.json'); fs.mkdirSync(path.dirname(destination));
  for (const change of [{alertId:'OTHER'}, {analysisCutoff:'2026-11-26T00:00:00Z'}, {symbolCode:'9999'}]) {
    const input = path.join(f.repo, 'seed.json'); write(input, {claimId:f.claim.claimId, reports:[{...f.claim.alerts[0], ...change}]});
    assert.throws(() => seedRetainedResearch({input, sha256:hash(fs.readFileSync(input)), claim:f.claim, destination}), /exact claim/);
  }
  const input = path.join(f.repo, 'seed.json'); write(input, {claimId:f.claim.claimId, reports:[f.claim.alerts[0]]});
  assert.throws(() => seedRetainedResearch({input, sha256:'0'.repeat(64), claim:f.claim, destination}), /seed changed/);
  assert(!fs.existsSync(destination));
});

test('real launch arbitration rejects normal task entry and preserves an altered unknown lock', async t => {
  const f = fixture(t), arbitration = acquireTaskEntryArbitration(f.runtime, {kind:'RETAINED_FUNDAMENTAL_RECOVERY'});
  assert.throws(() => assertNoFundamentalOwner(f.runtime), /research owner/);
  const result = await taskEntry('FIXTURE', {task:'cloud-2', auditDirectory:path.join(f.repo, 'audit'),
    load:() => f.config, check:() => { throw Error('not reached'); }, launch:() => { throw Error('not reached'); }});
  assert.equal(result.status, 'observe');
  fs.writeFileSync(arbitration.file, 'UNKNOWN-CHANGED');
  assert.throws(() => arbitration.release(), /ownership changed/);
  assert.equal(fs.readFileSync(arbitration.file, 'utf8'), 'UNKNOWN-CHANGED');
});
