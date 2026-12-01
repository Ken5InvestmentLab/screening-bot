import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { buildEmbed as capitalBuildEmbed } from './cloud-premium-references/PREMIUM_CLOUD_WORKER.mjs';
import { runNewAFundamentalStage, verifyPremiumDirectUrls, premiumBatchRepairTargets } from './new-a-fundamental-stage.mjs';

test('selected Premium copy manifest matches every executed reference without companion code changes', () => {
  const base = path.join(import.meta.dirname, 'cloud-premium-references');
  const manifest = JSON.parse(fs.readFileSync(path.join(base, 'COPY_MANIFEST.json'), 'utf8'));
  assert.equal(manifest.schema, 'CLOUD_PREMIUM_EXACT_RESEARCH_COPY_V1');
  assert.equal(manifest.source_commit, '3571dd2681cdbd5a74806860d2918a8221c2d69b');
  for (const [name, entry] of Object.entries(manifest.files)) {
    assert.equal(createHash('sha256').update(fs.readFileSync(path.join(base, name))).digest('hex'), entry.sha256);
  }
  assert.equal(createHash('sha256').update(fs.readFileSync(path.join(base, 'PREMIUM_PM_SAVED_PROMPT.txt')))
    .digest('hex'), manifest.saved_task_sha256);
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
        const input = JSON.parse(fs.readFileSync(args[args.indexOf('--input') + 1]));
        calls.push('legacy:' + input.reports.map(r => r.symbolCode).join(','));
        if (input.reports.some(r => r.alertId === secondAlert.alertId && !repaired)) {
          fs.writeFileSync(options.log + '.stderr', JSON.stringify({ ok: false, repairTargets: [{
            alertId: secondAlert.alertId, issues: [{ rule: 'fundamentals', message: 'company-specific KPI is missing' }],
          }] }));
          throw Error('batch validation failed');
        }
        return { stdout: JSON.stringify({ ok: true, posted: 0,
          results: input.reports.map(report => ({ alertId: report.alertId, dryRun: true })) }) };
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
      assert.match(options.input, /現行Premiumと完全照合/);
      assert.match(options.input, /COPY_MANIFEST.json/);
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
        assert.match(options.input, /company-specific KPI is missing/);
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
  options.runStep = async (exe, args, childOptions) => {
    const result = await ordinaryStep(exe, args, childOptions);
    if (!args.includes('post')) return result;
    assert.equal(args[args.indexOf('--issuer-date-evidence') + 1], issuerProof);
    assert.equal(args[args.indexOf('--issuer-date-evidence-sha256') + 1], issuerSha);
    return { stdout: JSON.stringify({ ...JSON.parse(result.stdout), issuerDateEvidence: {
      schema: 'PREMIUM_INDIVIDUAL_ISSUER_DATE_EVIDENCE_V1', sha256: issuerSha, claimId,
      documents: [{ alertId: alert.alertId, url: 'https://example.com/isolated.pdf', documentSha256: '0'.repeat(64) }],
    }, issuerDateObservations: [{ alertId: alert.alertId, url: 'https://example.com/isolated.pdf', documentSha256: '0'.repeat(64),
      verificationMethod: 'FRESH_ISSUER_ROW_ANCHOR_AND_ORIGINAL_HASH' }] }) };
  };
  assert.equal((await runNewAFundamentalStage(options)).imported, 2);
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
