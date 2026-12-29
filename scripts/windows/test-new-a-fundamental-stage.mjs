import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import './test-issuer-date-evidence.mjs';
import './test-issuer-html-evidence.mjs';
import './test-issuer-visible-by.mjs';
import './test-issuer-evidence-data.mjs';
import './test-issuer-date-park24.mjs';
import './test-new-a-repair-progress.mjs';
import './test-new-a-filing-evidence.mjs';
import { buildEmbed as capitalBuildEmbed, verifyDisclosureUrls } from './cloud-premium-references/PREMIUM_CLOUD_WORKER.mjs';
import { runNewAFundamentalStage, runPremiumResearch, verifyPremiumDirectUrls, premiumBatchRepairTargets } from './new-a-fundamental-stage.mjs';
import { premiumFormatIssues } from './new-a-premium-format.mjs';

function formattedPayload(values = {}) {
  const names = ['材料インパクト', '事業概要', '足元材料', 'ファンダ要点', '注意点', '開示リンク', 'Sources'];
  return { embeds: [{ title: '分析', fields: names.map(name => ({ name, value: values[name] ?? '例', inline: false })) }] };
}

test('Premium checks the formatted UTF-16 fields, rejects damaged dry-runs and never cuts links', () => {
  const exact = '株'.repeat(1022) + '📈';
  assert.deepEqual(premiumFormatIssues(formattedPayload({ 事業概要: exact })), []);
  for (const name of ['事業概要', '注意点', 'Sources', '開示リンク']) {
    const errors = premiumFormatIssues(formattedPayload({ [name]: exact + '円' }));
    assert.equal(errors.length, 1);
    assert(errors[0].includes(name) && errors[0].includes('1025'));
  }
  const links = Array.from({ length: 16 }, (_, i) => '・[資料' + i + '](https://issuer.example/' + 'a'.repeat(50) + i + '.pdf)').join('\r\n');
  const payload = formattedPayload({ 開示リンク: links });
  assert(links.length > 1024);
  assert.deepEqual(premiumFormatIssues(payload), []);
  assert.deepEqual(payload, formattedPayload({ 開示リンク: links }));
  assert.match(premiumFormatIssues(formattedPayload({ 開示リンク: links + '\n' + exact + '円' }))[0], /開示リンク（続き3）/);
  assert.throws(() => premiumFormatIssues(undefined), /formatted Premium/);
  payload.embeds[0].fields.pop();
  assert.throws(() => premiumFormatIssues(payload), /formatted Premium/);
});

test('Premium total includes title, reserved budget and disclosure continuation labels exactly once', () => {
  const line = '株'.repeat(1024);
  const payload = formattedPayload({ 事業概要: line, 足元材料: line, ファンダ要点: line, 開示リンク: line + '\n' + line });
  const { title, fields } = payload.embeds[0];
  const fixed = 64 + title.length + fields.reduce((n, f) => n + f.name.length, 0)
    + '開示リンク（続き2）'.length + 5 * 1024 + 2; // one each for impact and Sources
  fields[4].value = '例'.repeat(6000 - fixed);
  assert.deepEqual(premiumFormatIssues(payload), []);
  fields[4].value += '株';
  assert.match(premiumFormatIssues(payload)[0], /6001.*6,000/);
});

test('Cloud field-count budget includes every disclosure continuation and returns all limits', () => {
  const value = '株'.repeat(1024);
  const disclosureChunks = count => Array.from({ length: count }, () => value).join('\n');
  const boundary = formattedPayload({ 開示リンク: disclosureChunks(19) });
  assert(premiumFormatIssues(boundary).every(issue => !issue.includes('25項目')));
  const payload = formattedPayload({ 開示リンク: disclosureChunks(20) });
  const before = structuredClone(payload);
  const issues = premiumFormatIssues(payload);
  assert(issues.some(issue => /26項目.*25項目/.test(issue)));
  assert(issues.some(issue => issue.includes('6,000')));
  assert.deepEqual(payload, before, 'the repair diagnostic must not truncate the retained payload');
});

test('selected Premium copy manifest matches every executed reference without companion code changes', () => {
  const base = path.join(import.meta.dirname, 'cloud-premium-references');
  const manifest = JSON.parse(fs.readFileSync(path.join(base, 'COPY_MANIFEST.json'), 'utf8'));
  assert.equal(manifest.schema, 'CLOUD_PREMIUM_EXACT_RESEARCH_COPY_V1');
  assert.equal(manifest.source_commit, '2a38d16d9e9aafc53c4f3106f7c74f1e993ecc94');
  const peer = manifest.reviewed_premium;
  assert.match(peer.commit, /^[a-f0-9]{40}$/);
  assert.equal(peer.branch, 'experiment/fundamental-scoring-test');
  const index = 'verified-untimed-disclosures.json';
  const rows = JSON.parse(fs.readFileSync(path.join(base, index), 'utf8'));
  assert.equal(manifest.files[index].sha256, peer.reviewed_selection_sha256);
  assert.deepEqual(Object.keys(peer.reviewed_worktree).sort(), Object.keys(peer.files).sort());
  assert(Object.values(peer.reviewed_worktree).every(value => /^[a-f0-9]{64}$/.test(value)));
  // The release may include independently checked originals. Reconstruct
  // the entire committed baseline and verify both inventories separately.
  const digestRows = items => createHash('sha256')
    .update(JSON.stringify(items, null, 2) + '\n').digest('hex');
  assert.equal(peer.inventory_rows, 91);
  const baseline = peer.selected_baseline;
  assert.equal(baseline.rows, 89);
  assert.equal(baseline.commit, '0b91d07a183459ea48070f3feb8fb3367b9763ea');
  assert.equal(baseline.inventory_sha256, '67cb0c980ab1f69347044b50c9778b21832f364f3e7939475127bbcbe375dbca');
  assert.equal(digestRows(rows.slice(0, baseline.rows)), baseline.inventory_sha256);
  const extra = rows.slice(baseline.rows);
  assert.equal(extra.length, manifest.reviewed_supplement.independent_rows);
  assert.equal(digestRows(extra), manifest.reviewed_supplement.sha256);
  assert(extra.length > 0);
  for (const row of extra) {
    assert.equal(rows.filter(other => other.symbolCode === row.symbolCode
      && other.label === row.label && other.url === row.url).length, 1);
    assert.match(row.sourceUrl, /^https:\/\//);
    assert.match(row.label, /^\d{4}-\d\d-\d\d .+\(時刻記載なし\)$/);
    assert(row.verificationNote?.trim().length > 12);
  }
  assert(rows.every(row => row.publicationDateVerified === true
    && /^[a-f0-9]{64}$/.test(row.contentSha256)));
  // Check both the committed baseline and what the local Premium task
  // reads. Neither comparison executes code from the Premium checkout.
  if (process.env.CLOUD_PREMIUM_REVIEW_REPO) {
    const git = (...args) => execFileSync('git', ['--no-optional-locks', '--no-lazy-fetch', ...args], {
      cwd: process.env.CLOUD_PREMIUM_REVIEW_REPO, windowsHide: true, maxBuffer: 8 * 1024 * 1024 });
    const head = peer.commit;
    assert.equal(git('rev-parse', '--verify', head + '^{commit}').toString().trim(), head);
    const committed = JSON.parse(git('show', head + ':premium_worker/' + index));
    assert.equal(committed.length, peer.inventory_rows);
    assert.deepEqual(committed.slice(0, baseline.rows), rows.slice(0, baseline.rows));
    assert.deepEqual(committed.slice(baseline.rows).map(row => row.symbolCode).sort(), ['4664', '7908']);
    for (const name of ['worker.mjs', index, 'AUTOMATION_PROMPT.md']) {
      const digest = createHash('sha256').update(git('show', head + ':premium_worker/' + name)).digest('hex');
      assert.equal(digest, peer.files[name], 'Review changed Premium source before release: ' + name);
    }
    const current = manifest.current_premium_observation;
    assert.equal(current.adopted_inventory_rows, 0);
    assert.equal(current.historical_reviewed_premium_retained, true);
    assert.equal(git('rev-parse', '--verify', 'refs/heads/' + current.branch).toString().trim(), current.commit);
    for (const name of ['worker.mjs', index, 'AUTOMATION_PROMPT.md']) {
      assert.equal(createHash('sha256').update(git('show', current.commit + ':premium_worker/' + name)).digest('hex'), current.files[name]);
      const live = fs.readFileSync(path.join(process.env.CLOUD_PREMIUM_REVIEW_REPO, 'premium_worker', name));
      assert.equal(createHash('sha256').update(live).digest('hex'), current.working_files[name],
        'Review changed working Premium source before release: ' + name);
    }
  }
  for (const [name, entry] of Object.entries(manifest.files)) {
    assert.equal(createHash('sha256').update(fs.readFileSync(path.join(base, name))).digest('hex'), entry.sha256);
  }
  assert.equal(createHash('sha256').update(fs.readFileSync(path.join(base, 'PREMIUM_PM_SAVED_PROMPT.txt')))
    .digest('hex'), manifest.saved_task_sha256);
});

test('the selected Cloud worker retries one transient GET but keeps permanent failures visible', async () => {
  const report = { fields: [{ name: '開示リンク', value: '[資料](https://issuer.example/doc.pdf)' }] };
  for (const status of [503, 403, 404]) {
    let calls = 0;
    const check = verifyDisclosureUrls(report, { fetchImpl: async () =>
      new Response('', { status: ++calls === 1 ? status : 200 }) });
    if (status === 503) await check;
    else await assert.rejects(check, error => error.issues[0].message.includes('HTTP ' + status));
    assert.equal(calls, status === 503 ? 2 : 1);
  }
});

test('batch diagnostics preserve every company and rule without per-company fallback', t => {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), 'premium-batch-diagnostic-'));
  t.after(() => fs.rmSync(directory, { recursive: true, force: true }));
  const alerts = [{ alertId: 'a', symbolCode: '1234' }, { alertId: 'b', symbolCode: '2345' }];
  const error = Error('failed shared full dry-run');
  assert.throws(() => premiumBatchRepairTargets(error, directory, 0, alerts), /failed shared/);
  const rows = alerts.map(alert => ({ alertId: alert.alertId, issues: [
    { rule: 'freshness', message: 'missing new disclosure' }, { rule: 'directUrls', message: 'HTTP 403', url: 'https://example.com/file.pdf' },
  ] }));
  const file = path.join(directory, 'legacy-0-full.stderr');
  fs.writeFileSync(file, JSON.stringify({ ok: false, repairTargets: rows }));
  const targets = premiumBatchRepairTargets(error, directory, 0, alerts);
  assert.deepEqual(targets.map(t => t.alertId), ['a', 'b']);
  assert(targets.every(t => t.issues.length === 2));
  rows[0].alertId = 'unowned'; fs.writeFileSync(file, JSON.stringify({ ok: false, repairTargets: rows }));
  assert.throws(() => premiumBatchRepairTargets(error, directory, 0, alerts), /owned Cloud reports/);
});

test('repeated source-rule conflict holds changed drafts and every good report without finish or send', async t => {
  const tempRoot = fs.realpathSync(os.tmpdir());
  const repo = fs.realpathSync(fs.mkdtempSync(path.join(tempRoot, 'cloud-source-rule-fixture-')));
  t.after(() => {
    assert(!path.relative(tempRoot, repo).startsWith('..') && path.basename(repo).startsWith('cloud-source-rule-fixture-'));
    fs.rmSync(repo, { recursive: true, force: true });
  });
  const today = '2026-12-03', cutoff = '2026-12-03T08:47:59.619Z';
  const claimDir = path.join(repo, '.cache', 'weak_early_beta', 'new-a-private', 'runs', today, 'source', 'live', 'fundamental-analysis');
  fs.mkdirSync(claimDir, { recursive: true });
  const claimPath = path.join(claimDir, 'claim.json'), reportsPath = path.join(claimDir, 'reports.json');
  const runDir = path.join(repo, '.cache', 'runtime', 'fixture');
  const modelPath = path.join(repo, 'synthetic-codex.exe'), configPath = path.join(repo, 'synthetic-fundamental.json');
  fs.writeFileSync(modelPath, 'isolated fixture, never executed');
  fs.writeFileSync(configPath, JSON.stringify({ repoPath: repo, premiumWorkerRepoPath: repo, codexHome: repo,
    nodePath: process.execPath, codexExecutable: modelPath }));
  const owned = { alertId: 'owned-source-conflict', symbolCode: '1234', symbolName: '試験企業', signalDate: today,
    receivedAt: cutoff, analysisCutoff: cutoff, signalType: 'WEAK_EARLY_BETA' };
  const good = { ...owned, alertId: 'owned-good', symbolCode: '2345' }, claimId = 'c'.repeat(64);
  const claim = { claimId, alerts: [owned, good], claimedCount: 2,
    rules: { model: 'gpt-6.1-sol', reasoningEffort: 'xhigh', destination: 'html', workflow: 'premium-legacy-1fa6d89' } };
  fs.writeFileSync(claimPath, JSON.stringify(claim));
  const claimBytes = fs.readFileSync(claimPath);
  const title = '統合報告書 Fixture Report 2026', url = 'https://issuer.example/report.pdf';
  const label = `2026-11-27 ${title}(10:15)`;
  const report = { ...owned, auditStatus: 'fail', fields: [{ name: '開示リンク', value: `[${label}](${url})` }],
    disclosures: [{ title, url, publishedAt: '2026-11-27T10:15:00+09:00', contentReviewed: true,
      contentSha256: 'd'.repeat(64), publicationSourceUrl: 'https://issuer.example/ir/',
      publicationRecord: { id: 'original-report', value: '2026-11-27 10:15:00' } }] };
  const goodReport = { ...good, auditStatus: 'pass', fields: [{ name: '事業概要', value: '保持する会社固有の原稿' }] };
  const issue = { rule: 'assertNoStaleDisclosureProxyLabels',
    message: `report ${owned.alertId} disclosure link uses a stale/proxy document instead of a current direct disclosure: ${label}` };
  let drafts = 0, repairs = 0, fullChecks = 0, htmlChecks = 0, finish = 0;
  await assert.rejects(runNewAFundamentalStage({
    config: { pythonPath: 'synthetic-python', nodePath: 'synthetic-node', fundamentalConfigPath: configPath },
    repo, runtime: path.dirname(runDir), today, startedAt: cutoff, runDir, env: {}, expectedCount: 2,
    async invokeAnalysis(_exe, _args, options) {
      if (options.input.includes('実行環境の読み書き確認だけ')) {
        const input = options.input.match(/。([^。]+runtime-probe-input-[^ ]+\.txt) を読み/)[1];
        const output = options.input.match(/を (.+runtime-probe-output-[^ ]+\.json) に保存/)[1];
        fs.writeFileSync(output, JSON.stringify({ probe: fs.readFileSync(input, 'utf8') }));
        return 0;
      }
      const output = options.input.match(/今回の書き込み先は (.+) のみです。$/u)[1];
      if (path.basename(output).startsWith('initial-drafts-')) {
        drafts++;
        fs.writeFileSync(output, JSON.stringify({ claimId, reports: [report, goodReport] }));
      } else {
        repairs++;
        assert.equal(repairs, 1, 'a confirmed source conflict must not start another identical research repair');
        fs.writeFileSync(output, JSON.stringify({ claimId, reports: [{ ...report,
          internalReview: { additionalResearchNotes: 'new metadata changes the whole JSON but not the rejected original' } }] }));
      }
      return 0;
    },
    async runStep(_exe, args, options) {
      if (args.includes('prepare')) return { stdout: JSON.stringify({ claimed: 2, claimPath, reportsPath }) };
      if (args.includes('finish')) { finish++; assert.fail('a rejected batch must never reach import/finish'); }
      if (args.includes('-c')) return { stdout: JSON.stringify({ [owned.alertId]: "forward report requires auditStatus='pass'" }) };
      assert(args.includes('--dry-run'), 'isolated fixture permits no live post');
      if (args.includes('post')) {
        assert(args.includes('--html-only') && args[0] === '--import');
        fullChecks++;
        fs.writeFileSync(options.log + '.stderr', JSON.stringify({ ok: false,
          repairTargets: [{ alertId: owned.alertId, symbolCode: owned.symbolCode, issues: [issue] }] }));
        throw Error('synthetic shared full validation rejected the exact document title');
      }
      assert(args.includes('--save-only'));
      htmlChecks++;
      return { stdout: JSON.stringify({ ok: true, dryRun: true, alertId: good.alertId, analysisCutoff: cutoff }) };
    },
  }), error => error.cloudFundamentalHeld === true && error.cause?.code === 'CLOUD_FUNDAMENTAL_SOURCE_RULE_CONFLICT');
  assert.deepEqual({ drafts, repairs, fullChecks, htmlChecks, finish }, { drafts: 1, repairs: 1, fullChecks: 2, htmlChecks: 1, finish: 0 });
  assert.deepEqual(fs.readFileSync(claimPath), claimBytes);
  const pending = JSON.parse(fs.readFileSync(path.join(claimDir, 'pending-reports.json')));
  assert.deepEqual(pending.reports.find(row => row.alertId === good.alertId), goodReport);
  assert.deepEqual(pending.reports.find(row => row.alertId === owned.alertId).disclosures, report.disclosures);
  assert.equal(pending.reports.find(row => row.alertId === owned.alertId).auditStatus, 'fail');
  assert(!fs.existsSync(reportsPath));
  const checkpoints = fs.readdirSync(claimDir).filter(name => name.startsWith('source-rule-conflict-'));
  assert.equal(checkpoints.length, 1);
  const checkpoint = JSON.parse(fs.readFileSync(path.join(claimDir, checkpoints[0])));
  assert.equal(checkpoint.schema, 'CLOUD_FUNDAMENTAL_SOURCE_RULE_CHECKPOINT_V1');
  assert.equal(checkpoint.claimId, claimId);
  assert.equal(checkpoint.conflicts[0].source.contentSha256, report.disclosures[0].contentSha256);
  assert.notEqual(checkpoint.previousReportsSha256, checkpoint.retainedReportsSha256);
  assert.equal(checkpoint.imported, 0); assert.equal(checkpoint.posted, 0);
  assert.equal(checkpoint.retainedReportsSha256, createHash('sha256').update(fs.readFileSync(path.join(claimDir, 'pending-reports.json'))).digest('hex'));
});

test('mixed issuer failure preserves a verified peer and stops repeated document errors despite changing notes', async t => {
  const repo = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'mixed-date-test-')));
  t.after(() => {
    assert.equal(path.dirname(repo), fs.realpathSync(os.tmpdir()));
    assert(path.basename(repo).startsWith('mixed-date-test-'));
    fs.rmSync(repo, { recursive: true, force: true });
  });
  const work = path.join(repo, 'drafts'), runDir = path.join(repo, 'host');
  fs.mkdirSync(work);
  const cfg = path.join(repo, 'config.json'), model = path.join(repo, 'fixture.exe');
  fs.writeFileSync(model, 'inert');
  fs.writeFileSync(cfg, JSON.stringify({ repoPath: repo, codexHome: repo, nodePath: process.execPath, codexExecutable: model }));
  const claimPath = path.join(work, 'claim.json'), reportPath = path.join(work, 'reports.json');
  const alerts = ['1234', '2345'].map(symbolCode => ({
    alertId: 'owned-' + symbolCode, symbolCode, symbolName: '架空企業' + symbolCode,
    signalDate: '2026-12-11', analysisCutoff: '2026-12-11T08:30:00Z',
  }));
  const claim = { claimId: 'c'.repeat(64), alerts };
  const source = 'https://issuer.example/ir/', url = source + 'report.pdf', pdf = Buffer.from('%PDF-fixture');
  const title = '半期報告書', label = '2026-12-10 ' + title + '(時刻記載なし)';
  const reports = alerts.map((alert, i) => ({ ...alert, fields: [{ name: '開示リンク', value: '[' + label + '](' + url + ')' }],
    disclosures: [{ title, url, publishedAt: '2026-12-10', publishedAtPrecision: 'date_only',
      contentReviewed: true, reviewedPageCount: 1, contentSha256: createHash('sha256').update(pdf).digest('hex'),
      publicationSourceUrl: source,
      publicationRecord: i ? null : { tag: 'li', publicationField: { tag: 'span' }, listedUrl: url, title } }] }));
  const pending = path.join(work, 'pending-reports.json');
  fs.writeFileSync(claimPath, JSON.stringify(claim));
  fs.writeFileSync(pending, JSON.stringify({ claimId: claim.claimId, reports }));
  t.mock.method(globalThis, 'fetch', async target => {
    assert([source, url].includes(target));
    const bytes = target === url ? pdf : Buffer.from('架空企業1234<li><span>2026年12月10日</span><a href="' + url + '">' + title + '</a></li>');
    return { url: target, status: 200, body: (async function* () { yield bytes; })() };
  });
  let repairs = 0, checks = 0;
  await assert.rejects(runPremiumResearch({
    claim, claimPath, reportPath, repo, runDir, env: {},
    config: { fundamentalConfigPath: cfg, pythonPath: 'not-executed', nodePath: 'not-executed' },
    async invokeAnalysis(exe, args, { input }) {
      if (input.includes('読み書き確認だけ')) {
        const raw = fs.readFileSync(input.match(/。([^。]+runtime-probe-input-[^ ]+\.txt) を読み/)[1], 'utf8');
        fs.writeFileSync(input.match(/を (.+runtime-probe-output-[^ ]+\.json) に保存/)[1], JSON.stringify({ probe: raw }));
        return 0;
      }
      assert.match(input, /執筆対象のalertId: \["owned-2345"\]/);
      assert.match(input, /eir-annual-v1/);
      assert(++repairs <= 2);
      fs.writeFileSync(input.match(/今回の書き込み先は (.+) のみです。$/u)[1],
        JSON.stringify({ claimId: claim.claimId, reports: [{ ...reports[1], validationNotes: [repairs] }] }));
      return 0;
    },
    async runStep(exe, args, { log }) {
      if (args.includes('-c')) return { stdout: '{}' };
      assert(args.includes('--dry-run'));
      if (args.includes('--save-only')) {
        const [report] = JSON.parse(fs.readFileSync(args[args.indexOf('--input') + 1])).reports;
        return { stdout: JSON.stringify({ ...report, ok: true, dryRun: true }) };
      }
      assert(args.includes('--html-only') && args.includes('--issuer-date-evidence'));
      const proof = JSON.parse(fs.readFileSync(args[args.indexOf('--issuer-date-evidence') + 1]));
      assert.deepEqual(proof.alerts.map(alert => alert.alertId), ['owned-1234']);
      assert.equal(JSON.parse(fs.readFileSync(args[args.indexOf('--input') + 1])).reports.length, 2);
      checks++;
      fs.writeFileSync(log + '.stderr', JSON.stringify({ ok: false, repairTargets: [{
        alertId: 'owned-2345', issues: [{ rule: 'assertDisclosureLinksAreDirectDisclosures', message: 'unverified: ' + label }],
      }] }));
      throw Error('unresolved date');
    },
  }), error => error.code === 'CLOUD_FUNDAMENTAL_SOURCE_RULE_CONFLICT');
  assert.equal(repairs, 2);
  assert.equal(checks, 3);
  assert.deepEqual(JSON.parse(fs.readFileSync(pending)).reports[0], reports[0]);
  assert(!fs.existsSync(reportPath));
  const checkpoint = fs.readdirSync(work).find(file => file.startsWith('source-rule-conflict-'));
  const held = JSON.parse(fs.readFileSync(path.join(work, checkpoint)));
  assert.equal(held.imported, 0);
  assert.equal(held.posted, 0);
  assert(held.conflicts.some(item => item.rule === 'individualIssuerPublicationDate' && item.observations.length === 3));
});

test('Cloud retains good reports, continues beyond two repairs and holds unchanged failed drafts without posting', async t => {
  const repo = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'new-a-fundamental-stage-')));
  t.after(() => fs.rmSync(repo, { recursive: true, force: true }));
  const today = '2026-11-18';
  const cutoff = today + 'T08:10:00.000Z';
  const claimDir = path.join(repo, '.cache', 'weak_early_beta', 'new-a-private', 'runs', today, 'source', 'live', 'fundamental-analysis');
  fs.mkdirSync(claimDir, { recursive: true });
  const claimPath = path.join(claimDir, 'claim.json');
  const reportsPath = path.join(claimDir, 'reports.json');
  const runtime = path.join(repo, '.cache', 'runtime');
  const runDir = path.join(runtime, 'run-1');
  const modelPath = path.join(repo, 'synthetic-codex.exe');
  const configPath = path.join(repo, 'synthetic-fundamental.json');
  fs.writeFileSync(modelPath, '');
  fs.writeFileSync(configPath, JSON.stringify({ repoPath: repo, premiumWorkerRepoPath: repo, codexHome: repo,
    nodePath: process.execPath, codexExecutable: modelPath }));
  const alert = {
    alertId: 'test-owned-event', symbolCode: '1234', symbolName: '試験企業', signalDate: today,
    receivedAt: today + 'T08:09:00.000Z', analysisCutoff: cutoff, signalType: 'WEAK_EARLY_BETA',
    capitalRiskReviewVersion: 1, longTermMaterialReviewVersion: 1,
  };
  const secondAlert = { ...alert, alertId: 'second-owned-event', symbolCode: '2345' };
  const claimId = 'a'.repeat(64);
  const claim = {
    claimId, alerts: [alert, secondAlert], claimedCount: 2, capitalRiskReviewVersion: 1, longTermMaterialReviewVersion: 1,
    rules: { model: 'gpt-6.1-sol', reasoningEffort: 'xhigh', destination: 'html', workflow: 'premium-legacy-1fa6d89' },
  };
  fs.writeFileSync(claimPath, JSON.stringify(claim));
  fs.writeFileSync(path.join(repo, '.env'), 'DISCORD_TEST_TOKEN=FIXTURE_SECRET_VALUE\n');
  const report = {
    ...alert,
    fields: [{ name: '注意点', value: '未確認の資本政策と長期材料。' }],
    capitalRiskReview: { version: 1, analysisCutoff: cutoff, status: 'unresolved', historyCheckedThrough: null,
      instruments: [], documents: [], riskNote: '未確認の資本政策', unresolvedReason: '情報不足' },
    longTermMaterialReview: { version: 1, analysisCutoff: cutoff, conclusion: 'unresolved', historyCheckedThrough: null,
      items: [], reviewedCategories: [], documents: [], reviewScopeNote: '部分照合', riskNote: '長期材料',
      unresolvedReason: '情報不足' },
  };
  const secondReport = { ...report, ...secondAlert };
  const calls = [];
  let repaired = false;
  let repairs = 0;
  const options = {
    config: { pythonPath: 'synthetic-python', nodePath: 'synthetic-node', fundamentalConfigPath: configPath },
    repo, runtime, today, startedAt: today + 'T08:00:00Z', runDir, env: { TEST_API_TOKEN: 'PARENT_SECRET_FIXTURE' }, expectedCount: 2,
    async runStep(_exe, args, options) {
      if (args.includes('prepare')) {
        calls.push('prepare');
        return { stdout: JSON.stringify({ claimed: 2, claimPath, reportsPath }) };
      }
      if (args.includes('finish')) {
        calls.push('finish');
        assert.equal(args[args.indexOf('--reports-sha256') + 1],
          createHash('sha256').update(fs.readFileSync(reportsPath)).digest('hex'));
        assert.deepEqual(JSON.parse(fs.readFileSync(reportsPath, 'utf8')),
          { claimId, reports: [report, { ...secondReport, repaired: true, repairPass: 3 }] });
        return { stdout: JSON.stringify({ ok: true, imported: 2, posted: 0, status: 'COMPLETE' }) };
      }
      if (args.includes('-c')) {
        assert.equal(args.at(-2), claimPath);
        assert.equal(path.basename(args.at(-1)), 'pending-reports.json');
        calls.push('python-check-all');
        return { stdout: '{}' };
      }
      if (args.includes('post')) {
        assert(args.includes('--dry-run') && args.includes('--html-only') && !args.includes('--save-only') && args[0] === '--import');
        assert(options.env.DISCORD_PREMIUM_WEBHOOK_URL === undefined);
        assert.equal(createHash('sha256').update(fs.readFileSync(args[2])).digest('hex'),
          JSON.parse(fs.readFileSync(path.join(import.meta.dirname, 'cloud-premium-references', 'COPY_MANIFEST.json'))).files['PREMIUM_CLOUD_WORKER.mjs'].sha256);
        assert(fs.existsSync(path.join(path.dirname(args[2]), 'verified-untimed-disclosures.json')));
        assert.equal(createHash('sha256').update(fs.readFileSync(path.join(path.dirname(args[2]), 'browser-source-readback.mjs'))).digest('hex'),
          JSON.parse(fs.readFileSync(path.join(import.meta.dirname, 'cloud-premium-references', 'COPY_MANIFEST.json'))).files['browser-source-readback.mjs'].sha256);
        assert.equal(createHash('sha256').update(fs.readFileSync(path.join(path.dirname(args[2]), 'issuer-html-evidence.mjs'))).digest('hex'),
          JSON.parse(fs.readFileSync(path.join(import.meta.dirname, 'cloud-premium-references', 'COPY_MANIFEST.json'))).files['issuer-html-evidence.mjs'].sha256);
        const input = JSON.parse(fs.readFileSync(args[args.indexOf('--input') + 1]));
        calls.push('legacy:' + input.reports.map(r => r.symbolCode).join(','));
        if (input.reports.some(r => r.alertId === secondAlert.alertId && !repaired && repairs !== 2)) {
          fs.writeFileSync(options.log + '.stderr', JSON.stringify({ ok: false, repairTargets: [{
            alertId: secondAlert.alertId, issues: [{ rule: 'fundamentals', message: 'company-specific KPI is missing' }],
          }] }));
          throw Error('batch validation failed');
        }
        return { stdout: JSON.stringify({ ok: true, posted: 0, htmlOnly: true, localOnly: false,
          results: input.reports.map(report => ({ alertId: report.alertId, dryRun: true,
            payload: formattedPayload(report.alertId === secondAlert.alertId && repairs === 2
              ? { 注意点: '株'.repeat(1025) } : {}) })) }) };
      }
      assert(args.includes('--dry-run') && args.includes('--save-only'));
      const state = JSON.parse(fs.readFileSync(args[args.indexOf('--state') + 1], 'utf8'));
      const [alertId] = Object.keys(state.claims);
      assert.deepEqual(state.claims[alertId], alertId === alert.alertId ? alert : secondAlert);
      calls.push('audited-html-only:' + state.claims[alertId].symbolCode);
      return { stdout: JSON.stringify({ ok: true, dryRun: true, alertId, analysisCutoff: cutoff }) };
    },
    async invokeAnalysis(exe, args, options) {
      assert.equal(exe, modelPath);
      assert(args.includes('gpt-6.1-sol') && args.includes('model_reasoning_effort="xhigh"'));
      assert(args.includes('forced_login_method="chatgpt"'));
      assert(!args.includes('--ignore-user-config') && !args.includes('--sandbox'));
      assert.equal(options.env.DISCORD_TEST_TOKEN, undefined);
      assert.equal(options.env.TEST_API_TOKEN, undefined);
      assert.equal(options.cwd, claimDir);
      if (options.input.includes('実行環境の読み書き確認だけ')) {
        assert(!options.input.includes('claim.json') && !options.input.includes('PREMIUM_PM_SAVED_PROMPT'));
        const input=options.input.match(/。([^。]+runtime-probe-input-[^ ]+\.txt) を読み/)[1];
        const output=options.input.match(/を (.+runtime-probe-output-[^ ]+\.json) に保存/)[1];
        fs.writeFileSync(output,JSON.stringify({probe:fs.readFileSync(input,'utf8')}));
        return 0;
      }
      assert.match(options.input, /PREMIUM_PM_SAVED_PROMPT.txt/);
      assert.match(options.input, /臨時報告書.*発表日時/);
      assert.match(options.input, /wordpress_rest.*rssPubDate/);
      assert.match(options.input, /eir-annual-v1/);
      assert.match(options.input, /合計は○年○月○日時点で○株分/);
      assert.match(options.input, /短い2文程度/);
      assert.match(options.input, /1文24〜90字/);
      assert.match(options.input, /Sources.*2〜4本/);
      assert.match(options.input, /開示リンク.*1,000字未満/);
      assert.match(options.input, /COPY_MANIFEST.json/);
      assert.equal(options.input.split('issuerIdentityProfile').length - 1, 1);
      assert.match(options.input, /"url":"https:\/\/issuer\.example\/company\/summary\/","formalName":"株式会社検証会社"/);
      assert.match(options.input, /同一origin.*claimの正式社名/);
      assert.match(options.input, /hostが掲載ページ・会社概要・原本を取得して照合/);
      assert.match(options.input, /調査不足と会社固有の希薄化リスクを混同しません/);
      assert.match(options.input, /未確認だけを理由に混在\/要確認へ分類しません/);
      assert.match(options.input, /発行額、簿価、未転換元本、潜在株式数を区別/);
      assert(!options.input.includes('DISCLOSURE_AUDIT.md'));
      assert(!options.input.includes('capitalRiskReview') && !options.input.includes('longTermMaterialReview'));
      const output = options.input.match(/今回の書き込み先は (.+) のみです。$/u)[1];
      assert.equal(path.dirname(output), claimDir);
      const stage = path.basename(output);
      if (stage.startsWith('initial-drafts-')) {
        calls.push('model-draft-all');
        fs.writeFileSync(output, JSON.stringify({ claimId, reports: [report, secondReport] }));
      } else {
        assert(/^repair-[1-3]-/.test(stage), options.input.match(/修正指名[^\n]*/)?.[0]);
        calls.push('model-repair-one');
        assert.match(options.input, /執筆対象のalertId: \["second-owned-event"\]/);
        assert.match(options.input, repairs === 2 ? /注意点は整形後1025字/ : /company-specific KPI is missing/);
        repairs++;
        repaired = repairs === 3;
        fs.writeFileSync(output, JSON.stringify({ claimId, reports: [{ ...secondReport, repaired, repairPass: repairs }] }));
      }
      return 0;
    },
    async checkDirectUrls(reports) {
      calls.push('direct-urls-all');
      assert(reports.length === 1 || reports.length === 2);
    },
  };
  const initialInvoke = options.invokeAnalysis;
  const received = await runNewAFundamentalStage(options);
  assert.deepEqual(calls, [
    'prepare', 'model-draft-all', 'python-check-all', 'audited-html-only:1234', 'audited-html-only:2345',
    'legacy:1234,2345',
    'model-repair-one', 'python-check-all', 'audited-html-only:2345',
    'legacy:1234,2345',
    'model-repair-one', 'python-check-all', 'audited-html-only:2345', 'legacy:1234,2345',
    'model-repair-one', 'python-check-all', 'audited-html-only:2345', 'legacy:1234,2345', 'finish',
  ]);
  assert.equal(received.imported, 2);

  // This fixture checks host-option custody; the shared module separately
  // validates the original PDFs and rejects forged or expired source records.
  const hostProof = path.join(repo, 'host-owned-readback.json');
  const hostBytes = JSON.stringify({ isolatedFixture: 'fixed host input' });
  fs.writeFileSync(hostProof, hostBytes);
  const hostSha = createHash('sha256').update(hostBytes).digest('hex');
  options.browserSourceReadback = { path: hostProof, sha256: hostSha };
  const ordinaryStep = options.runStep;
  options.runStep = async (exe, args, childOptions) => {
    const result = await ordinaryStep(exe, args, childOptions);
    if (!args.includes('post')) return result;
    assert.equal(args[args.indexOf('--browser-source-readback') + 1], hostProof);
    assert.equal(args[args.indexOf('--browser-source-readback-sha256') + 1], hostSha);
    const manifest = JSON.parse(fs.readFileSync(path.join(import.meta.dirname, 'cloud-premium-references', 'COPY_MANIFEST.json')));
    return { stdout: JSON.stringify({ ...JSON.parse(result.stdout), browserSourceReadback: {
      claimId, sha256: hostSha, inventorySha256: manifest.files['verified-untimed-disclosures.json'].sha256,
      runtime: { host_browser_source_readback_sha256: hostSha,
        'worker.mjs': manifest.files['PREMIUM_CLOUD_WORKER.mjs'].sha256,
        'browser-source-readback.mjs': manifest.files['browser-source-readback.mjs'].sha256,
        'verified-untimed-disclosures.json': manifest.files['verified-untimed-disclosures.json'].sha256 },
      transports: [], httpResults: [],
    } }) };
  };
  calls.length = 0;
  assert.equal((await runNewAFundamentalStage(options)).imported, 2);
  assert(calls.includes('finish'));
  options.invokeAnalysis = async (exe, args, childOptions) => {
    const exit = await initialInvoke(exe, args, childOptions);
    if (childOptions.input.includes('実行環境の読み書き確認だけ')) fs.writeFileSync(hostProof, 'changed after the host pinned it');
    return exit;
  };
  calls.length = 0;
  await assert.rejects(runNewAFundamentalStage(options), error => error.cloudFundamentalHeld === true
    && /Host browser evidence changed/.test(error.cause?.message));
  assert(!calls.includes('finish'));
  options.invokeAnalysis = initialInvoke;
  options.runStep = ordinaryStep;
  delete options.browserSourceReadback;
  calls.length = 0;

  // Host pin plumbing only: the shared module's separate isolated tests validate
  // actual row/PDF/claim proof bytes. This mocked receipt never reaches a send.
  const issuerProof = path.join(repo, 'host-owned-issuer-date.json');
  fs.writeFileSync(issuerProof, JSON.stringify({ isolatedFixture: 'fixed individual source' }));
  const issuerSha = createHash('sha256').update(fs.readFileSync(issuerProof)).digest('hex');
  options.config.issuerDateEvidence = { path: issuerProof, sha256: issuerSha };
  let htmlProofMode = null;
  options.runStep = async (exe, args, childOptions) => {
    const result = await ordinaryStep(exe, args, childOptions);
    if (!args.includes('post')) return result;
    assert.equal(args[args.indexOf('--issuer-date-evidence') + 1], issuerProof);
    assert.equal(args[args.indexOf('--issuer-date-evidence-sha256') + 1], issuerSha);
    return { stdout: JSON.stringify({ ...JSON.parse(result.stdout), issuerDateEvidence: {
      schema: 'PREMIUM_INDIVIDUAL_ISSUER_DATE_EVIDENCE_V1', sha256: issuerSha, claimId,
      documents: [{ alertId: alert.alertId, url: 'https://example.com/isolated.pdf', documentSha256: '0'.repeat(64),
        ...(htmlProofMode ? { verificationMethod: 'HOST_INDEPENDENT_REVIEWED_ISSUER_HTML',
          publication: { materialSha256: '1'.repeat(64), contentSha256: '2'.repeat(64) } } : {}) }],
    }, issuerDateObservations: [{ alertId: alert.alertId, url: 'https://example.com/isolated.pdf',
      documentSha256: htmlProofMode ? '3'.repeat(64) : '0'.repeat(64),
      ...(htmlProofMode ? { reviewedDocumentSha256: '0'.repeat(64), contentSha256: '2'.repeat(64),
        materialSha256: (htmlProofMode === 'valid' ? '1' : '4').repeat(64),
        verificationMethod: 'FRESH_REVIEWED_ISSUER_HTML_AND_EXACT_ARTICLE_MATERIAL' }
        : { verificationMethod: 'FRESH_ISSUER_ROW_ANCHOR_AND_ORIGINAL_HASH' }) }] }) };
  };
  assert.equal((await runNewAFundamentalStage(options)).imported, 2);
  htmlProofMode = 'valid';
  assert.equal((await runNewAFundamentalStage(options)).imported, 2);
  htmlProofMode = 'changed';
  calls.length = 0;
  await assert.rejects(runNewAFundamentalStage(options), error => error.cloudFundamentalHeld === true);
  assert(!calls.includes('finish'));
  htmlProofMode = null;
  options.invokeAnalysis = async (exe, args, childOptions) => {
    const exit = await initialInvoke(exe, args, childOptions);
    if (childOptions.input.includes('実行環境の読み書き確認だけ')) fs.writeFileSync(issuerProof, 'changed after host pin');
    return exit;
  };
  await assert.rejects(runNewAFundamentalStage(options), error => error.cloudFundamentalHeld === true
    && /Host issuer publication evidence changed/.test(error.cause?.message));
  options.invokeAnalysis = initialInvoke;
  options.runStep = ordinaryStep;
  delete options.config.issuerDateEvidence;
  calls.length = 0;

  const retained = path.join(repo, '.cache', 'weak_early_beta', 'new-a-private', 'fundamentals', 'verified', `${today}.json`);
  fs.mkdirSync(path.dirname(retained), { recursive: true });
  fs.writeFileSync(retained, JSON.stringify({ claim, reports: JSON.parse(fs.readFileSync(reportsPath)).reports }));
  calls.length = 0;
  assert.equal((await runNewAFundamentalStage(options)).imported, 2);
  assert.deepEqual(calls, ['prepare', 'finish']);
  fs.unlinkSync(retained);
  fs.unlinkSync(path.join(claimDir, 'pending-reports.json'));
  fs.unlinkSync(reportsPath);
  calls.length = 0;
  repaired = false;
  const unchangedDraft = { claimId, reports: [report, secondReport] };
  fs.writeFileSync(path.join(claimDir, 'pending-reports.json'), JSON.stringify(unchangedDraft, null, 2) + '\n');
  options.invokeAnalysis = async (exe, args, options) => {
    if (options.input.includes('実行環境の読み書き確認だけ')) return initialInvoke(exe, args, options);
    const output = options.input.match(/今回の書き込み先は (.+) のみです。$/u)[1];
    fs.writeFileSync(output, JSON.stringify({ claimId, reports: [secondReport] }));
    return 0;
  };
  await assert.rejects(runNewAFundamentalStage(options), error =>
    error.cloudFundamentalHeld === true && /made no change/.test(error.cause?.message));
  assert.deepEqual(JSON.parse(fs.readFileSync(path.join(claimDir, 'pending-reports.json'))), unchangedDraft);
  assert(!calls.includes('finish'));
  calls.length = 0;
  options.invokeAnalysis = async () => 1;
  await assert.rejects(runNewAFundamentalStage(options), error => error.cloudFundamentalHeld === true);
  assert.deepEqual(calls, ['prepare']);
  assert(fs.existsSync(claimPath));

});


test('all direct disclosure URLs are requested, deduplicated and failures remain failures', async () => {
  const report = { fields: [{ name: '開示リンク', value:
    '[資料](https://example.com/a.pdf)\n[同じ資料](https://example.com/a.pdf)\n[別資料](https://example.com/b.pdf)' }] };
  const requested = [];
  await verifyPremiumDirectUrls([report], async (url, options) => {
    requested.push(url);
    assert.equal(options.method, 'GET');
    return { ok: true, status: 200, body: { async cancel() {} } };
  });
  assert.deepEqual(requested.sort(), ['https://example.com/a.pdf', 'https://example.com/b.pdf']);
  await assert.rejects(verifyPremiumDirectUrls([report], async () => ({ok:false,status:404})), /HTTP 404/);
  await assert.rejects(verifyPremiumDirectUrls([{ fields: [{name:'開示リンク',value:'[bad](https://127.0.0.1/a)'}] }],
    async () => { throw Error('must not request private address'); }), /public HTTPS/);
});

// Exercise the same shared worker bytes in the credential-free Cloud path.

function capitalReport({ cutoff = '2026-11-30T14:52:06.683Z', receivedAt = '2026/11/30 15:36:00',
  assessment = '2026/11/30', balance = '2026/3/31', instrument = '第1回新株予約権',
  quantity = '21,000株', title = '2026-06-25 第52期有価証券報告書(15:30 JST)' } = {}) {
  return { alertId: 'synthetic-capital-cutoff', symbolCode: '1234', symbolName: '試験企業',
    analysisCutoff: cutoff, receivedAt, fields: [
      { name: '材料インパクト', value: 'ポジティブ材料：直近の中間決算は主力精密部品の受注拡大で増収増益となり、営業利益率も改善した。' },
      { name: '事業概要', value: '精密部品を扱う製造業で、国内外の顧客向けに加工品と関連サービスを提供する会社。受注環境と工場稼働率が収益に効きやすい。' },
      { name: '足元材料', value: '10月30日の中間決算は売上高100億円、前年同期比10％増、営業利益10億円、20％増となった。主力工場の稼働率上昇と製品単価の改善が利益を押し上げ、通期予想を維持している。' },
      { name: 'ファンダ要点', value: '受注残高は前年同期比15％増で、主力工場の稼働率は85％に上昇した。設備投資による減価償却負担が増える中でも営業利益率は8％を確保し、数量増が固定費を吸収している。' },
      { name: '注意点', value: `${instrument}は${balance}時点${quantity}、行使価額100円。${assessment}時点の残存株数は未確認で、確認済みの期末数量を現在残高と同一視しない。主要顧客向け売上は全体の60％を占め、減産が工場稼働率に影響する。` },
      { name: '開示リンク', value: `[2026-10-30 中間決算短信(15:30 JST)](https://example.com/results.pdf)\n[${title}](https://example.com/annual.pdf)` },
      { name: 'Sources', value: '[公式IRニュース](https://example.com/ir)' },
    ] };
}
const capitalStale = error => error.issues?.some(issue => issue.rule === 'assertNoStaleDisclosureProxyLabels');
const capitalField = (r, name) => r.fields.find(value => value.name === name);

test('Cloud rejects bare, damaged and mixed disclosure lines before HTML validation', () => {
  const valid = '[2026-10-30 中間決算短信(15:30 JST)](https://example.com/results.pdf)';
  for (const value of [
    '2026-10-30 中間決算短信(15:30 JST) https://example.com/results.pdf',
    valid.slice(0, -1), valid + '\nhttps://example.com/other.pdf',
    valid + ' https://example.com/other.pdf', valid + '\n[破損](https://example.com/broken.pdf',
    valid + '\\n' + valid, '[](https://example.com/results.pdf)',
    valid.replace('中間決算短信', '中間[決算]短信'),
  ]) {
    const report = capitalReport(); capitalField(report, '開示リンク').value = value;
    assert.throws(() => capitalBuildEmbed(report, { htmlOnly: true }),
      error => error.issues?.some(issue => issue.rule === 'assertDisclosureLinksAreDirectDisclosures'
        && /one complete Markdown link per line/.test(issue.message)));
  }
  for (const value of [valid, '・' + valid, '- ' + valid, '* ' + valid, valid + '\r\n・' + valid.replace('results.pdf', 'other.pdf')]) {
    const report = capitalReport(); capitalField(report, '開示リンク').value = value;
    assert.doesNotThrow(() => capitalBuildEmbed(report, { htmlOnly: true }));
  }
});

test('HTML capital companion uses the exact claim cutoff date, including the original October case', () => {
  for (const assessment of ['11/30', '2026/11/30', '2026年11月30日', '2026-11-30'])
    assert.doesNotThrow(() => capitalBuildEmbed(capitalReport({ assessment }), { htmlOnly: true }));
  assert.doesNotThrow(() => capitalBuildEmbed(capitalReport({ cutoff: '2026-10-20T04:05:00Z', assessment: '10/20' }), { htmlOnly: true }));
  assert.throws(() => capitalBuildEmbed(capitalReport({ assessment: '10/20' }), { htmlOnly: true }), capitalStale);
  assert.throws(() => capitalBuildEmbed(capitalReport({ assessment: '12/1' }), { htmlOnly: true }), capitalStale);
  assert.throws(() => capitalBuildEmbed(capitalReport({ assessment: '1999/11/30' }), { htmlOnly: true }), capitalStale);
  const conflicting = capitalReport();
  capitalField(conflicting, '注意点').value += '12/1時点の残存株数は未確認で、11/30現在の残高も未確認。';
  assert.throws(() => capitalBuildEmbed(conflicting, { htmlOnly: true }), capitalStale);
  const sameSentence = capitalReport();
  capitalField(sameSentence, '注意点').value = '第1回新株予約権は2026/3/31時点21,000株、11/30現在の残存株数は未確認。主要顧客向け売上は全体の60％を占め、減産が工場稼働率に影響する。';
  assert.doesNotThrow(() => capitalBuildEmbed(sameSentence, { htmlOnly: true }));
});

test('Premium uses receivedAt and HTML uses analysisCutoff, with JST rollover kept exact', () => {
  const premium = capitalReport({ receivedAt: '2026/10/20 13:05:00', assessment: '10/20' });
  assert.doesNotThrow(() => capitalBuildEmbed(premium));
  assert.throws(() => capitalBuildEmbed(premium, { htmlOnly: true }), capitalStale);
  const afterMidnight = capitalReport({ cutoff: '2026-11-30T15:00:00.000Z', assessment: '12/1' });
  assert.doesNotThrow(() => capitalBuildEmbed(afterMidnight, { htmlOnly: true }));
  assert.throws(() => capitalBuildEmbed(capitalReport({ cutoff: afterMidnight.analysisCutoff, assessment: '11/30' }), { htmlOnly: true }), capitalStale);
  assert.doesNotThrow(() => capitalBuildEmbed(capitalReport({ cutoff: '2026-12-01T00:00:00+09:00', assessment: '12/1' }), { htmlOnly: true }));
});

test('unknown, malformed and impossible assessment instants fail closed instead of using the clock', () => {
  for (const cutoff of [undefined, null, 1796040000000, '', 'not-a-time', '2026-11-30',
    '2026-11-30T14:52:06', '2026-02-30T14:52:06Z', '2026-11-30T25:00:00Z', '2026-11-30T00:60:00Z']) {
    const invalid = capitalReport(); invalid.analysisCutoff = cutoff;
    assert.throws(() => capitalBuildEmbed(invalid, { htmlOnly: true }), capitalStale);
  }
  for (const receivedAt of [undefined, null, 1796040000000, '', '2026/11/30', '2026/2/30 13:05:00', '2026/11/30 25:00:00']) {
    const invalid = capitalReport(); invalid.receivedAt = receivedAt;
    assert.throws(() => capitalBuildEmbed(invalid), capitalStale);
  }
});

test('dated issuer quantities stay historical and cannot become future or generic capital evidence', () => {
  for (const changes of [{ balance: '2026/12/1' }, { balance: '2026/2/30' },
    { instrument: '株式に関する記載' }, { quantity: '未確認' }, { quantity: '21,,000株' }])
    assert.throws(() => capitalBuildEmbed(capitalReport(changes), { htmlOnly: true }), capitalStale);
  const generic = capitalReport();
  capitalField(generic, '注意点').value = '希薄化や潜在株式の現在残高は未確認。今後の開示を確認する。';
  assert.throws(() => capitalBuildEmbed(generic, { htmlOnly: true }), capitalStale);
  const staleAnnualOnly = capitalReport();
  capitalField(staleAnnualOnly, '注意点').value = '主要顧客向け売上は全体の60％を占め、減産が工場稼働率に影響する。';
  assert.throws(() => capitalBuildEmbed(staleAnnualOnly, { htmlOnly: true }), capitalStale);
});

test('date-only or proxy publications are still refused without their individual source review', () => {
  assert.throws(() => capitalBuildEmbed(capitalReport({ title: '2026-06-25 第52期有価証券報告書(時刻記載なし)' }), { htmlOnly: true }),
    error => error.issues?.some(issue => issue.rule === 'assertDisclosureLinksAreDirectDisclosures'));
  assert.throws(() => capitalBuildEmbed(capitalReport({ title: '2026-06-25 COMPANY RESEARCH(15:30 JST)' }), { htmlOnly: true }), capitalStale);
  const otherIssuer = capitalReport({ title: '2026-06-25 第52期有価証券報告書(時刻記載なし)' });
  otherIssuer.symbolCode = '2345';
  assert.throws(() => capitalBuildEmbed(otherIssuer, { htmlOnly: true }),
    error => error.issues?.some(issue => issue.rule === 'assertDisclosureLinksAreDirectDisclosures'));
  const inventory = JSON.parse(fs.readFileSync(path.join(import.meta.dirname, 'cloud-premium-references', 'verified-untimed-disclosures.json'), 'utf8'));
  const reviewed = inventory.find(item => /有価証券報告書/.test(item.label));
  assert(reviewed, 'the selected reviewed annual companion must exist');
  const exactIssuer = capitalReport({ balance: '2025/12/31' });
  exactIssuer.symbolCode = reviewed.symbolCode;
  capitalField(exactIssuer, '開示リンク').value = `[2026-10-30 中間決算短信(15:30 JST)](https://example.com/results.pdf)\n[${reviewed.label}](${reviewed.url})`;
  assert.doesNotThrow(() => capitalBuildEmbed(exactIssuer, { htmlOnly: true }));
  exactIssuer.symbolCode = reviewed.symbolCode === '1234' ? '2345' : '1234';
  assert.throws(() => capitalBuildEmbed(exactIssuer, { htmlOnly: true }),
    error => error.issues?.some(issue => issue.rule === 'assertDisclosureLinksAreDirectDisclosures'));
});

test('the four reviewed 1878 originals accept only the exact issuer, date, title and URL', () => {
  const inventory = JSON.parse(fs.readFileSync(path.join(import.meta.dirname, 'cloud-premium-references', 'verified-untimed-disclosures.json'), 'utf8'));
  const reviewed = inventory.filter(item => item.symbolCode === '1878');
  assert.equal(reviewed.length, 4);
  assert.deepEqual(reviewed.map(item => item.label.slice(0, 10)).sort(), ['2026-10-30', '2026-11-04', '2026-11-05', '2026-11-09']);
  for (const item of reviewed) {
    assert.equal(item.publicationDateVerified, true);
    assert.equal(item.kind, 'issuer-file');
    assert.equal(item.sourceUrl, 'https://www.kentaku.co.jp/ir/news/2026/');
    assert.match(item.contentSha256, /^[a-f0-9]{64}$/);
    assert(item.label.endsWith('(時刻記載なし)'));
    const exact = capitalReport(); exact.symbolCode = '1878';
    capitalField(exact, '開示リンク').value = `[${item.label}](${item.url})`;
    assert.doesNotThrow(() => capitalBuildEmbed(exact, { htmlOnly: true }));
    for (const [label, url, symbol] of [
      [item.label, item.url, '1234'],
      [item.label.replace(/^\d{4}-\d{2}-\d{2}/, '2020-01-01'), item.url, '1878'],
      [item.label, item.url + '?unverified=1', '1878'],
      [item.label.replace('時刻記載なし', '時刻不明'), item.url, '1878'],
    ]) {
      const changed = capitalReport(); changed.symbolCode = symbol;
      capitalField(changed, '開示リンク').value = `[${label}](${url})`;
      assert.throws(() => capitalBuildEmbed(changed, { htmlOnly: true }),
        error => error.issues?.some(issue => issue.rule === 'assertDisclosureLinksAreDirectDisclosures'));
    }
  }
});


// Synthetic pure classification fixtures. A descriptor selects a fail-closed
// source-review checkpoint; it never verifies or permits a disclosure.
function officialTitleConflictFixture({ publishedAt = '2026-11-27T10:15:00+09:00',
  cutoff = '2026-12-03T08:47:59.619Z', title = '統合報告書 試験企業 Report 2026' } = {}) {
  const alertId = 'synthetic-official-title-conflict';
  const claimId = 'd'.repeat(64);
  const alert = { alertId, symbolCode: '1234', symbolName: '検証用企業',
    signalDate: '2026-12-03', analysisCutoff: cutoff };
  const report = { ...alert, fields: [{ name: '足元材料', value: '保持すべき検証用の本文。' }],
    disclosures: [{ title, publishedAt, url: 'https://example.com/ir/report-2026.pdf',
      contentReviewed: true, contentSha256: 'a'.repeat(64), totalPageCount: 2, reviewedPages: [1, 2],
      publicationSourceUrl: 'https://example.com/ir/releases.json',
      publicationRecord: { id: 'synthetic-20261127', field: 'published',
        value: '2026-11-27 10:15:00', title: title + '公開のお知らせ',
        documentField: 'content', anchorText: title } }] };
  const jst = new Date(Date.parse(publishedAt) + 9 * 3600_000).toISOString();
  const label = jst.slice(0, 10) + ' ' + title + '(' + jst.slice(11, 16) + ' JST)';
  report.fields.push({ name: '開示リンク', value: '[' + label + '](' + report.disclosures[0].url + ')' });
  const failure = { alertId, symbolCode: alert.symbolCode, issues: [
    { rule: 'assertNoStaleDisclosureProxyLabels', message: 'report ' + alertId
      + ' disclosure link uses a stale/proxy document instead of a current direct disclosure: ' + label },
  ] };
  return { claim: { claimId, claimedCount: 1, alerts: [alert] },
    before: { claimId, reports: [structuredClone(report)] },
    after: { claimId, reports: [structuredClone(report)] },
    previousFailures: [structuredClone(failure)], failures: [structuredClone(failure)] };
}

function freezeOfficialTitleConflictFixture(value) {
  if (value && typeof value === 'object' && !Object.isFrozen(value)) {
    for (const child of Object.values(value)) freezeOfficialTitleConflictFixture(child);
    Object.freeze(value);
  }
  return value;
}

function classifyOfficialTitleConflictUnchanged(classify, fixture) {
  const originalBytes = Buffer.from(JSON.stringify(fixture));
  freezeOfficialTitleConflictFixture(fixture);
  const result = classify(fixture);
  assert(Array.isArray(result), 'the classification is a synchronous pure descriptor array');
  assert.deepEqual(Buffer.from(JSON.stringify(fixture)), originalBytes,
    'claim, retained drafts and validator failures must retain their original bytes');
  return result;
}

test('repeated official-title conflict selects source-review HOLD without authorizing a disclosure or changing retained drafts', async () => {
  const { repeatedOfficialTitleConflicts } = await import('./new-a-fundamental-stage.mjs');
  const fixture = officialTitleConflictFixture();
  fixture.after.reports[0].fields[0].value += ' 改稿で増えた説明も保持する。';
  fixture.after.reports[0].internalReview = { attempt: 2, notes: ['原本を再読したという内部記録。'] };
  const [descriptor, ...extra] = classifyOfficialTitleConflictUnchanged(repeatedOfficialTitleConflicts, fixture);
  assert(descriptor, 'unchanged source identity and the same official-title rejection must select HOLD');
  assert.equal(extra.length, 0);
  assert.equal(descriptor.alertId, fixture.claim.alerts[0].alertId);
  assert.equal(descriptor.symbolCode, fixture.claim.alerts[0].symbolCode);
  assert.equal(descriptor.rule, 'assertNoStaleDisclosureProxyLabels');
  assert.equal(descriptor.message, fixture.failures[0].issues[0].message);
  assert.equal(descriptor.analysisCutoff, fixture.claim.alerts[0].analysisCutoff);
  assert.equal(descriptor.source.contentSha256, fixture.after.reports[0].disclosures[0].contentSha256);
});

test('official-title HOLD classification preserves timezone instants and includes only cutoff and 45-day boundaries', async t => {
  const { repeatedOfficialTitleConflicts } = await import('./new-a-fundamental-stage.mjs');
  const publication = '2026-11-27T10:15:00+09:00';
  const instant = Date.parse(publication);
  const cases = [
    { name: 'publication exactly at cutoff', cutoff: publication, expected: 1 },
    { name: 'publication exactly 45 days before cutoff', cutoff: new Date(instant + 45 * 86400_000).toISOString(), expected: 1 },
    { name: 'publication older than 45 days by one millisecond', cutoff: new Date(instant + 45 * 86400_000 + 1).toISOString(), expected: 0 },
    { name: 'publication later than cutoff by one millisecond', cutoff: new Date(instant - 1).toISOString(), expected: 0 },
  ];
  for (const scenario of cases) await t.test(scenario.name, () => {
    const fixture = officialTitleConflictFixture({ publishedAt: publication, cutoff: scenario.cutoff });
    assert.equal(classifyOfficialTitleConflictUnchanged(repeatedOfficialTitleConflicts, fixture).length, scenario.expected);
  });
  const utc = officialTitleConflictFixture({ publishedAt: '2026-11-27T01:15:00Z' });
  assert.equal(classifyOfficialTitleConflictUnchanged(repeatedOfficialTitleConflicts, utc).length, 1,
    'UTC publication metadata must agree with the exact JST disclosure label');
});

test('changed source identities never become a repeated official-title HOLD checkpoint', async t => {
  const { repeatedOfficialTitleConflicts } = await import('./new-a-fundamental-stage.mjs');
  const mutations = [
    ['PDF URL', f => { const report = f.after.reports[0]; report.disclosures[0].url += '?changed=1'; report.fields[1].value = report.fields[1].value.replace('report-2026.pdf)', 'report-2026.pdf?changed=1)'); }],
    ['PDF title', f => { f.after.reports[0].disclosures[0].title += ' 改訂'; }],
    ['publication instant', f => { f.after.reports[0].disclosures[0].publishedAt = '2026-11-27T10:16:00+09:00'; }],
    ['original PDF hash', f => { f.after.reports[0].disclosures[0].contentSha256 = 'b'.repeat(64); }],
    ['publication source URL', f => { f.after.reports[0].disclosures[0].publicationSourceUrl += '?changed=1'; }],
    ['publication record', f => { f.after.reports[0].disclosures[0].publicationRecord.id += '-changed'; }],
    ['report cutoff', f => { f.after.reports[0].analysisCutoff = '2026-12-03T08:48:00Z'; }],
    ['batch owner', f => { f.after.claimId = 'e'.repeat(64); }],
    ['owned issuer', f => { f.after.reports[0].symbolCode = '2345'; }],
    ['unowned alert', f => { f.claim.alerts = []; }],
  ];
  for (const [name, mutate] of mutations) await t.test(name, () => {
    const fixture = officialTitleConflictFixture(); mutate(fixture);
    assert.deepEqual(classifyOfficialTitleConflictUnchanged(repeatedOfficialTitleConflicts, fixture), []);
  });
});

test('incomplete publication evidence and nonmatching validator failures stay outside the narrow source-review HOLD classification', async t => {
  const { repeatedOfficialTitleConflicts } = await import('./new-a-fundamental-stage.mjs');
  const mutations = [
    ['missing PDF hash', f => { for (const batch of [f.before, f.after]) delete batch.reports[0].disclosures[0].contentSha256; }],
    ['malformed PDF hash', f => { for (const batch of [f.before, f.after]) batch.reports[0].disclosures[0].contentSha256 = 'not-a-sha256'; }],
    ['unreviewed original', f => { for (const batch of [f.before, f.after]) batch.reports[0].disclosures[0].contentReviewed = false; }],
    ['missing publication record', f => { for (const batch of [f.before, f.after]) delete batch.reports[0].disclosures[0].publicationRecord; }],
    ['empty publication record', f => { for (const batch of [f.before, f.after]) batch.reports[0].disclosures[0].publicationRecord = {}; }],
    ['non-HTTPS publication source', f => { for (const batch of [f.before, f.after]) batch.reports[0].disclosures[0].publicationSourceUrl = 'http://example.com/ir/releases.json'; }],
    ['publication clock lacks timezone', f => { for (const batch of [f.before, f.after]) batch.reports[0].disclosures[0].publishedAt = '2026-11-27T10:15:00'; }],
    ['date-only publication', f => { for (const batch of [f.before, f.after]) batch.reports[0].disclosures[0].publishedAt = '2026-11-27'; }],
    ['rendered time differs', f => { for (const batch of [f.before, f.after]) batch.reports[0].fields[1].value = batch.reports[0].fields[1].value.replace('10:15', '10:16'); }],
    ['different current rule', f => { f.failures[0].issues[0].rule = 'directUrls'; }],
    ['different previous rule', f => { f.previousFailures[0].issues[0].rule = 'freshness'; }],
    ['different validator message', f => { f.failures[0].issues[0].message += ' changed'; }],
    ['failure belongs to another alert', f => { f.failures[0].alertId = 'unowned-alert'; }],
    ['failure was resolved', f => { f.failures = []; }],
    ['no prior failure', f => { f.previousFailures = []; }],
  ];
  for (const [name, mutate] of mutations) await t.test(name, () => {
    const fixture = officialTitleConflictFixture(); mutate(fixture);
    assert.deepEqual(classifyOfficialTitleConflictUnchanged(repeatedOfficialTitleConflicts, fixture), []);
  });
});

test('proxy and other stale-document titles never enter the integrated-report HOLD checkpoint', async t => {
  const { repeatedOfficialTitleConflicts } = await import('./new-a-fundamental-stage.mjs');
  for (const title of ['第1期有価証券報告書', 'IRプレゼンテーション補足資料',
    '統合報告書 新規上場会社紹介レポート', '統合報告書 COMPANY RESEARCH', '統合報告書 フォローアップレポート',
    '統合報告書 スポンサードリサーチレポート', '統合報告書 調査レポート', '統合報告書 社長名鑑']) {
    await t.test(title, () => {
      const fixture = officialTitleConflictFixture({ title });
      assert.deepEqual(classifyOfficialTitleConflictUnchanged(repeatedOfficialTitleConflicts, fixture), []);
    });
  }
});

test('exact retained-only input runs every validation without any model, never imports rejected or changed bytes', async t => {
  const repo = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'new-a-retained-only-')));
  t.after(() => fs.rmSync(repo, { recursive:true, force:true }));
  const claimPath = path.join(repo, 'claim.json'), reportPath = path.join(repo, 'reports.json');
  const pending = path.join(repo, 'pending-reports.json'), cfg = path.join(repo, 'fundamental.json');
  const alert = {alertId:'exact-alert', symbolCode:'2371', symbolName:'issuer', signalDate:'2026-12-18', analysisCutoff:'2026-12-18T08:51:11Z'};
  const claim = {claimId:'a'.repeat(64), alerts:[alert], claimedCount:1};
  const report = {...alert, fields:[], auditStatus:'pass'};
  const bytes = JSON.stringify({claimId:claim.claimId,reports:[report]});
  fs.writeFileSync(claimPath, JSON.stringify(claim));
  fs.writeFileSync(pending, bytes);
  fs.writeFileSync(cfg, JSON.stringify({repoPath:repo, nodePath:process.execPath, codexHome:repo}));
  const pin = createHash('sha256').update(bytes).digest('hex');
  let checks = [], reject = false;
  const runDir = path.join(repo,'owned');
  const args = {repo, claim, claimPath, reportPath, runDir, env:{},
    config:{fundamentalConfigPath:cfg, nodePath:process.execPath, pythonPath:'synthetic-python'},
    retainedOnlySha256:pin,
    async invokeAnalysis() { assert.fail('retained-only must not invoke a model'); },
    async runStep(_exe, cmd, {log}) {
      if (cmd.includes('-c')) { checks.push('python'); return {stdout:'{}'}; }
      if (cmd.includes('--save-only')) {
        checks.push('html');
        return {stdout:JSON.stringify({ok:true,dryRun:true,alertId:alert.alertId,analysisCutoff:alert.analysisCutoff})};
      }
      assert(cmd.includes('--dry-run') && cmd.includes('--html-only')); checks.push('full');
      if (reject) {
        fs.writeFileSync(log + '.stderr', JSON.stringify({ok:false,repairTargets:[{alertId:alert.alertId,issues:[{rule:'directUrls',message:'changed original'}]}]}));
        throw Error('synthetic expected rejection');
      }
      return {stdout:JSON.stringify({ok:true,posted:0,htmlOnly:true,localOnly:false,results:[{alertId:alert.alertId,dryRun:true,payload:formattedPayload({})}]})};
    }
  };
  assert.match(await runPremiumResearch(args), /^[0-9a-f]{64}$/);
  assert.deepEqual(checks, ['python','html','full']);
  assert.deepEqual(JSON.parse(fs.readFileSync(reportPath)).reports, [report]);
  fs.writeFileSync(pending, bytes);
  reject = true; checks = [];
  const rejectedPath=path.join(repo,'must-not-save.json');
  await assert.rejects(runPremiumResearch({...args, reportPath:rejectedPath}), {code:'CLOUD_RETAINED_ONLY_VALIDATION_HELD'});
  assert.deepEqual(checks, ['python','html','full']);
  assert.equal(fs.existsSync(rejectedPath),false);
  fs.writeFileSync(pending, bytes+' ');
  checks = [];
  await assert.rejects(runPremiumResearch(args), /immutable reviewed input/);
  assert.deepEqual(checks, []);
});
