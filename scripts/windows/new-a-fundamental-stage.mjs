import fs from 'node:fs';
import path from 'node:path';
import { createHash, randomUUID } from 'node:crypto';
import { isDeepStrictEqual } from 'node:util';
import { pathToFileURL } from 'node:url';
import { PREMIUM_FORMAT_GUIDE, premiumFormatIssues } from './new-a-premium-format.mjs';
import { DISCLOSURE_REVIEW_GUIDE, trackRepairProgress } from './new-a-repair-progress.mjs';
import { filingRepairEvidence } from './new-a-filing-evidence.mjs';
import {
  CLOUD_LEGACY_REPORT_CONTRACT, cleanEnvironment, codexInvocation, command,
  FUNDAMENTAL_MODEL, FUNDAMENTAL_REASONING_EFFORT,
} from './weak-early-beta-fundamental-runner.mjs';
const REFERENCE_FILES = {
  'issuer-html-evidence.mjs': 'ef56a0617ac075f19fa07e002a5ca1a5a1103b06b98536dc9b9b9301e64d4146',
  'FUNDAMENTAL_RESEARCH_PROCEDURE.md': '9bdbb411eba1e3e0e7f192c6caa873c9facc177f3f662cf68663b5048cfbccc4',
  'COPY_MANIFEST.json': '35084f6d3fddb0f76a7ffd9e9fdcefc23b0c2b75cc725122239e0344bfac096f',
  'verified-untimed-disclosures.json': '0be9a0a6195fc8febaa0ce021fb8aeff701a357c64d8fb575c08f2201662348e',
  'PREMIUM_PM_SAVED_PROMPT.txt': 'af31b0175e968a8fe17354339a899e2f988ecf6c37dbc30958037b25f493c317',
  'AUTOMATION_PROMPT.md': '5bc5dd252e5d48e55d543360838f658e1586ff055b025d0f667b4f9704fffc35',
  'FUNDAMENTAL_EXAMPLES.md': 'c49243cc7ee6685d3dedf2789fc452ce4d610f463edcc54b48001487a39d77fb',
  'PREMIUM_LEGACY_WORKER.mjs': '98edbc6921dfcad6b853660a1d1bc6e508ef684f71d29732960330a53cb80dc3',
  'PREMIUM_CLOUD_WORKER.mjs': 'aaf68d25e60ec35b4670c23272d00182e4045ce2c033f1949125987dfdabdd34',
  'issuer-date-evidence.mjs': '60c787d60c279dea0fd83a74a76254a405bfd438fed5b434b690005d40b41773',
  'browser-source-readback.mjs': 'c1f54be21e0843be605c49751c6cd9bed5f0f6c7409955b519aad328d1dc3393',
  'SOURCE_COMPANION_REVIEW.md': '11822fe92402be378e93b23079192799db59aaca6c0a91ad48dc246429b7c834',
  'PREMIUM_NO_SEND_PRELOAD.mjs': '2121ad3d3301524762efe3e10970006ce1e2fa792c7caa47ba0f61aa1b2ee5e0',
  'report_quality.md': '6df031fabe3d309b0f2c7c317734920ba1450926c344987491e0fc14b5c7a6fb',
};
const MODEL_FILE_BYTES = 8 * 1024 * 1024;
const SECRET_KEY = /(?:TOKEN|SECRET|PASSWORD|API_KEY|PRIVATE_KEY|CREDENTIAL|WEBHOOK|COOKIE|SESSION_KEY)/i;
const PYTHON_DRAFT_CHECK = `
import json, pathlib, sys
from weak_early_beta.historical_fundamentals import validate_forward_report
claim, draft, *review = [json.loads(pathlib.Path(p).read_text(encoding="utf-8-sig")) for p in sys.argv[1:]]
reports = {report["alertId"]: report for report in draft["reports"]}
failures = {}
for alert in claim["alerts"]:
    try:
        validate_forward_report(reports[alert["alertId"]], alert, html_only=True,
                                issuer_review=review[0] if review else None)
    except (KeyError, TypeError, ValueError) as error:
        failures[alert["alertId"]] = str(error)[:400]
print(json.dumps(failures))
`;

export class FundamentalResearchHeldError extends Error {
  constructor(cause) {
    super('Premium legacy research is held; retain claim and verified output', { cause });
    this.cloudFundamentalHeld = true;
  }
}

function sha256(bytes) {
  return createHash('sha256').update(bytes).digest('hex');
}

function readJson(file) {
  return JSON.parse(fs.readFileSync(file, 'utf8').replace(/^\uFEFF/, ''));
}

function readOwnedBytes(file) {
  if (fs.realpathSync(file) !== file || !fs.statSync(file).isFile() || fs.statSync(file).size > MODEL_FILE_BYTES) {
    throw new Error('New A fundamental output is not a bounded claim-local file');
  }
  return fs.readFileSync(file);
}

function readModelFile(file, env) {
  const text = readOwnedBytes(file).toString('utf8').replace(/^\uFEFF/, '');
  for (const [key, value] of Object.entries(env)) {
    if (SECRET_KEY.test(key) && typeof value === 'string' && value.length >= 8 &&
        (text.includes(value) || text.includes(JSON.stringify(value).slice(1, -1)))) {
      throw new Error('New A fundamental output contains a configured credential');
    }
  }
  return JSON.parse(text);
}

function writeJson(file, value) {
  const temporary = `${file}.tmp-${randomUUID()}`;
  try {
    fs.writeFileSync(temporary, `${JSON.stringify(value, null, 2)}\n`, { flag: 'wx', mode: 0o600 });
    fs.renameSync(temporary, file);
  } finally {
    if (fs.existsSync(temporary)) fs.unlinkSync(temporary);
  }
}

// This never authenticates a disclosure or makes a failed report publishable.
// It recognizes one deterministic source-rule conflict after an actual repair,
// so additional research notes cannot keep the same rejected original looping.
export function repeatedOfficialTitleConflicts({ claim, before, after, previousFailures, failures }) {
  if (typeof claim?.claimId !== 'string' || !claim.claimId
      || before?.claimId !== claim.claimId || after?.claimId !== claim.claimId
      || !Array.isArray(claim?.alerts) || !Array.isArray(before?.reports) || !Array.isArray(after?.reports)
      || !Array.isArray(previousFailures) || !Array.isArray(failures)) return [];
  const instant = value => {
    const match = typeof value === 'string' && value.match(/^(20\d{2})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.\d+)?(Z|[+-](\d{2}):(\d{2}))$/);
    if (!match || Number(match[4]) > 23 || Number(match[5]) > 59 || Number(match[6]) > 59
        || (match[7] !== 'Z' && (Number(match[8]) > 23 || Number(match[9]) > 59))) return NaN;
    const day = new Date(Date.UTC(Number(match[1]), Number(match[2]) - 1, Number(match[3])));
    return day.toISOString().slice(0, 10) === value.slice(0, 10) ? Date.parse(value) : NaN;
  };
  const publicHttps = value => {
    try {
      const url = new URL(value);
      return url.href === value && url.protocol === 'https:' && !url.username && !url.password && !url.hash && !url.port
        && url.hostname.includes('.') && !/^(?:localhost|127\.|0\.|169\.254\.|10\.|192\.168\.)/i.test(url.hostname);
    } catch { return false; }
  };
  const original = (batch, alert, label) => {
    const rows = batch.reports.filter(report => report.alertId === alert.alertId);
    if (rows.length !== 1) return null;
    const report = rows[0], cutoff = alert.analysisCutoff || alert.receivedAt;
    if (report.symbolCode !== alert.symbolCode || report.analysisCutoff !== cutoff) return null;
    const cutoffTime = instant(cutoff);
    if (!Number.isFinite(cutoffTime)) return null;
    const rendered = report.fields?.find(field => field.name === '開示リンク')?.value || '';
    const links = [...String(rendered).matchAll(/\[([^\]\n]+)\]\((https:\/\/[^)]+)\)/g)].filter(match => match[1] === label);
    if (links.length !== 1 || !publicHttps(links[0][2])) return null;
    const documents = report.disclosures?.filter(document => document.url === links[0][2]) || [];
    if (documents.length !== 1) return null;
    const document = documents[0], published = instant(document.publishedAt);
    if (typeof document.title !== 'string' || !document.title.includes('統合報告書')
        || /有価証券報告書|IRプレゼンテーション補足資料|COMPANY RESEARCH|新規上場会社紹介レポート|フォローアップレポート|スポンサードリサーチレポート|調査レポート|社長名鑑/i.test(document.title)
        || document.contentReviewed !== true || !/^[a-f0-9]{64}$/.test(document.contentSha256 || '')
        || !publicHttps(document.publicationSourceUrl) || !document.publicationRecord
        || typeof document.publicationRecord !== 'object' || Array.isArray(document.publicationRecord)
        || !Object.keys(document.publicationRecord).length || !Number.isFinite(published)
        || published > cutoffTime || cutoffTime - published > 45 * 24 * 60 * 60 * 1000) return null;
    const jst = new Date(published + 9 * 60 * 60 * 1000).toISOString();
    const stem = `${jst.slice(0, 10)} ${document.title}(${jst.slice(11, 16)}`;
    if (label !== stem + ')' && label !== stem + ' JST)') return null;
    return { label, url: document.url, title: document.title, publishedAt: document.publishedAt,
      contentSha256: document.contentSha256, publicationSourceUrl: document.publicationSourceUrl,
      publicationRecord: structuredClone(document.publicationRecord) };
  };
  const conflicts = [];
  for (const alert of claim.alerts) {
    if (typeof alert.alertId !== 'string' || !alert.alertId || !/^[0-9A-Z]{4}$/.test(alert.symbolCode || '')) continue;
    const prefix = `report ${alert.alertId} disclosure link uses a stale/proxy document instead of a current direct disclosure: `;
    const issues = list => list.filter(target => target.alertId === alert.alertId
      && (!target.symbolCode || target.symbolCode === alert.symbolCode)).flatMap(target => target.issues || [])
      .filter(issue => issue.rule === 'assertNoStaleDisclosureProxyLabels' && typeof issue.message === 'string' && issue.message.startsWith(prefix));
    for (const issue of issues(failures)) {
      if (!issues(previousFailures).some(previous => previous.message === issue.message)) continue;
      const label = issue.message.slice(prefix.length), prior = original(before, alert, label), retained = original(after, alert, label);
      if (prior && isDeepStrictEqual(prior, retained)) conflicts.push({ alertId: alert.alertId, symbolCode: alert.symbolCode,
        analysisCutoff: alert.analysisCutoff || alert.receivedAt, rule: issue.rule, message: issue.message, source: retained });
    }
  }
  return conflicts;
}

function pinHostBrowserReadback(value, claimDir) {
  if (value === null || value === undefined) return null;
  if (typeof value !== 'object' || typeof value.path !== 'string' || !path.isAbsolute(value.path)
      || typeof value.sha256 !== 'string' || !/^[a-f0-9]{64}$/.test(value.sha256)) {
    throw new Error('Host browser evidence requires its explicit absolute path and fixed SHA256');
  }
  const file = path.resolve(value.path);
  if (fs.realpathSync(file) !== file || file === claimDir || file.startsWith(claimDir + path.sep)) {
    throw new Error('Host browser evidence must stay outside the private claim workspace');
  }
  const pinned = Object.freeze({ path: file, sha256: value.sha256 });
  const assertUnchanged = () => {
    const stat = fs.lstatSync(file);
    if (!stat.isFile() || stat.isSymbolicLink() || stat.size <= 0 || stat.size > 256 * 1024
        || sha256(fs.readFileSync(file)) !== pinned.sha256 || fs.realpathSync(file) !== file) {
      throw new Error('Host browser evidence changed; retain the fixed expected SHA256 and claim');
    }
  };
  assertUnchanged();
  return { ...pinned, assertUnchanged };
}

function pinHostIssuerDates(value, claimDir) {
  if (value === null || value === undefined) return null;
  if (typeof value?.path !== 'string' || !path.isAbsolute(value.path) || !/^[a-f0-9]{64}$/.test(value.sha256 || '')) {
    throw new Error('Host issuer publication evidence requires an explicit absolute path and fixed SHA256');
  }
  const file = path.resolve(value.path), expected = value.sha256;
  const assertUnchanged = () => {
    const stat = fs.lstatSync(file);
    if (fs.realpathSync(file) !== file || file === claimDir || file.startsWith(claimDir + path.sep)
      || !stat.isFile() || stat.isSymbolicLink() || stat.size <= 0 || stat.size > 1024 * 1024
      || sha256(fs.readFileSync(file)) !== expected) {
      throw new Error('Host issuer publication evidence changed; retain the fixed SHA256 and claim');
    }
  };
  assertUnchanged();
  return { path: file, sha256: expected, assertUnchanged };
}

function checkedReferences() {
  return Object.entries(REFERENCE_FILES).map(([name, expected]) => {
    const file = path.join(import.meta.dirname, 'cloud-premium-references', name);
    if (sha256(fs.readFileSync(file)) !== expected) throw new Error(`Pinned Premium reference changed: ${name}`);
    return file;
  });
}

function safeChildEnvironment(fundamentalConfig) {
  const env = cleanEnvironment(process.env);
  for (const key of Object.keys(env)) {
    if (/^(?:DISCORD|CLOUDFLARE|GH_|GITHUB_|GOOGLE_APPLICATION_CREDENTIALS|WHOP|SSH_|AZURE_|AWS_)/i.test(key) ||
        SECRET_KEY.test(key)) {
      delete env[key];
    }
  }
  env.CODEX_HOME = fundamentalConfig.codexHome;
  const pathKey = Object.keys(env).find(key => /^path$/i.test(key));
  const inheritedPath = pathKey ? env[pathKey] : '';
  if (pathKey) delete env[pathKey];
  env.PATH = `${path.dirname(fundamentalConfig.nodePath)}${path.delimiter}${inheritedPath}`;
  return env;
}

function indexedRows(payload, field, alerts, key) {
  const rows = new Map();
  const allowed = new Set(alerts.map(alert => alert[key]));
  if (Array.isArray(payload?.[field])) {
    for (const row of payload[field]) {
      if (!allowed.has(row?.[key]) || rows.has(row[key])) {
        throw new Error(`Cloud fundamental ${field} contains unknown or duplicate ${key}`);
      }
      rows.set(row[key], row);
    }
  }
  return rows;
}

function repairTarget(alert, message) {
  return { alertId: alert.alertId, symbolCode: alert.symbolCode, reason: String(message).slice(0, 400) };
}

function dryRunFailure(log, fallback) {
  const file = `${log}.stderr`;
  if (!fs.existsSync(file)) return fallback;
  const handle = fs.openSync(file, 'r');
  try {
    const buffer = Buffer.alloc(4096);
    const length = fs.readSync(handle, buffer);
    return buffer.toString('utf8', 0, length).match(/^Error: ([^\r\n]+)/m)?.[1] || fallback;
  } finally {
    fs.closeSync(handle);
  }
}

// Only the host can attach a public-by review. The draft and the model do
// not supply this envelope. Old receipts remain byte-for-byte compatible.
function publicByReview(fingerprint) {
  const documents = fingerprint?.documents.filter(d => d.verificationMethod === 'HOST_REVIEWED_ISSUER_DATA'
    && d.publication.verifiedVisibleBy?.format === 'issuer-reviewed-public-by-v2');
  return documents?.length ? { claimId: fingerprint.claimId, proofSha256: fingerprint.sha256, documents } : null;
}

function saveBatch(claim, reports, file, issuerReview = null) {
  writeJson(file, { claimId: claim.claimId, ...(issuerReview ? { issuerReview } : {}), reports: claim.alerts.map(alert => reports.get(alert.alertId)).filter(Boolean) });
}


export function premiumBatchRepairTargets(error, directory, pass, alerts) {
  let value;
  try { value = readJson(path.join(directory, `legacy-${pass}-full.stderr`)); }
  catch { throw error; } // Operational failures must not start N per-company retries.
  if (value.ok !== false || !Array.isArray(value.repairTargets) || !value.repairTargets.length) throw error;
  const owned = new Map(alerts.map(alert => [alert.alertId, alert]));
  const seen = new Set();
  return value.repairTargets.map(row => {
    const alert = owned.get(row.alertId);
    if (!alert || seen.has(row.alertId) || !Array.isArray(row.issues) || !row.issues.length ||
        row.issues.some(issue => typeof issue.rule !== 'string' || typeof issue.message !== 'string')) {
      throw new Error('Premium batch diagnostic does not match the owned Cloud reports');
    }
    seen.add(row.alertId);
    return { ...repairTarget(alert, row.issues.map(issue => issue.message).join('\n')), issues: row.issues };
  });
}

export async function verifyPremiumDirectUrls(reports, fetchImpl = fetch) {
  const urls = new Set();
  for (const report of reports) {
    const links = report.fields?.find(field => field.name === '開示リンク')?.value || '';
    for (const match of links.matchAll(/\]\((https:\/\/[^)]+)\)/g)) urls.add(match[1]);
  }
  const pending = [...urls];
  await Promise.all(Array.from({ length: Math.min(4, pending.length) }, async () => {
    while (pending.length) {
      const url = pending.shift();
      const parsed = new URL(url);
      if (parsed.protocol !== 'https:' || parsed.username || parsed.password ||
          !parsed.hostname.includes('.') || /^(?:localhost|127\.|0\.|169\.254\.|10\.|192\.168\.)/i.test(parsed.hostname)) {
        throw new Error('Disclosure URL is not a public HTTPS address');
      }
      const response = await fetchImpl(url, { method: 'GET', signal: AbortSignal.timeout(20_000),
        headers: { 'User-Agent': 'Mozilla/5.0' } });
      try {
        if (!response.ok) throw new Error(`Disclosure direct URL returned HTTP ${response.status}: ${url}`);
      } finally { await response.body?.cancel(); }
    }
  }));
}

// Look up missing release clocks only for the rejected drafts. The host
// supplies leads to the researcher, never a replacement disclosure or pass.
// Keep one time budget for the batch even if many companies need review.
export async function filingRepairLeads(targets, reports, fetchImpl = globalThis.fetch) {
  const deadline = AbortSignal.timeout(30_000);
  const queue = targets.values(), leads = new Map();
  const bounded = (url, options) => fetchImpl(url, { ...options,
    signal: AbortSignal.any([deadline, options.signal]) });
  const check = async () => {
    for (const alert of queue) {
      if (deadline.aborted) break;
      const matches = await filingRepairEvidence({ alert, report: reports.get(alert.alertId), fetchImpl: bounded });
      if (matches.length) leads.set(alert.alertId, matches);
    }
  };
  await Promise.all([check(), check()]);
  return targets.filter(a => leads.has(a.alertId)).map(({ alertId }) => ({ alertId, matches: leads.get(alertId) }));
}

export async function runPremiumResearch({ claim, claimPath, reportPath, config, repo, runDir, env, runStep,
  invokeAnalysis, checkDirectUrls, browserSourceReadback = null, issuerDateEvidence = null, retainedOnlySha256 = null }) {
  if (!config.fundamentalConfigPath) throw new Error('Configured Cloud fundamental runtime is required');
  const fundamentalConfigPath = fs.realpathSync(path.resolve(config.fundamentalConfigPath));
  if (!fundamentalConfigPath.startsWith(fs.realpathSync(repo) + path.sep)) {
    throw new Error('Cloud fundamental configuration escapes the daily checkout');
  }
  const fundamentalConfig = readJson(fundamentalConfigPath);
  if (fs.realpathSync(fundamentalConfig.repoPath) !== fs.realpathSync(repo)) {
    throw new Error('Cloud fundamental configuration targets another daily checkout');
  }
  const claimDir = path.dirname(claimPath);
  const browserEvidence = pinHostBrowserReadback(browserSourceReadback ?? config.browserSourceReadback, claimDir);
  const issuerDates = pinHostIssuerDates(issuerDateEvidence ?? config.issuerDateEvidence, claimDir);
  const attempt = randomUUID();
  const claimHash = sha256(readOwnedBytes(claimPath));
  const assertClaim = () => {
    if (sha256(readOwnedBytes(claimPath)) !== claimHash) throw new Error('Owned Cloud fundamental claim changed');
    browserEvidence?.assertUnchanged();
    issuerDates?.assertUnchanged();
  };
  const references = checkedReferences();
  const companion = fs.readFileSync(references.find(file => file.endsWith('SOURCE_COMPANION_REVIEW.md')), 'utf8');
  const profileInstructions = [...companion.matchAll(/<!-- issuer-profile-locator -->\s*([\s\S]*?)\s*<!-- \/issuer-profile-locator -->/g)];
  if (profileInstructions.length !== 1) throw new Error('Reviewed issuer profile instructions are missing or ambiguous');
  const { resolveIssuerDateEvidence, loadIssuerDateEvidence } = await import(pathToFileURL(references.find(file => file.endsWith('issuer-date-evidence.mjs'))).href);
  const reviewedUntimed = readJson(references.find(file => file.endsWith('verified-untimed-disclosures.json')));
  const normalizeLabel = value => String(value || '').normalize('NFKC').replace(/\s+/g, ' ').trim();
  const childEnv = safeChildEnvironment(fundamentalConfig);
  let invocation = null;
  if (retainedOnlySha256 === null) {
    invocation = codexInvocation(fundamentalConfig, [
      '--search', '-a', 'never', 'exec',
      '--cd', claimDir, '--skip-git-repo-check',
      '-m', FUNDAMENTAL_MODEL, '-c', `model_reasoning_effort="${FUNDAMENTAL_REASONING_EFFORT}"`,
      '-c', 'forced_login_method="chatgpt"', '--json', '-',
    ]);
    // Keep the installed user's normal permission policy, including Windows
    // sandbox initialization. Never silently substitute a different runtime.
    // Confirm actual file I/O before passing any claim or research instructions.
    const probeInput = path.join(claimDir, 'runtime-probe-input-' + attempt + '.txt');
    const probeOutput = path.join(claimDir, 'runtime-probe-output-' + attempt + '.json');
    const probeValue = randomUUID();
    fs.writeFileSync(probeInput, probeValue, { flag: 'wx', mode: 0o600 });
    const probeExit = await invokeAnalysis(invocation.exe, invocation.args, {
      cwd: claimDir, env: childEnv,
      input: `実行環境の読み書き確認だけを行います。分析・Web検索・外部送信はしません。${probeInput} を読み、その全文を値とする {"probe":"読んだ文字列"} を ${probeOutput} に保存してください。他のファイルは読み書きしないでください。`,
      log: path.join(runDir, 'new-a-fundamental-runtime-probe'), timeoutMs: 120_000,
    });
    assertClaim();
    if (probeExit !== 0 || !fs.existsSync(probeOutput)
        || readModelFile(probeOutput, env).probe !== probeValue) {
      throw new Error('Configured Premium runtime cannot read/write its workspace; retain the claim without research');
    }
  }
  const prompt = [
    profileInstructions[0][1],
    'Cloud 2.0が既に取得した不変claimだけを使用します。claimの読み取り元: ' + claimPath,
    'Premiumと同期したFUNDAMENTAL_RESEARCH_PROCEDURE.mdを共通の調査・原稿・修復手順として最初に読み、次の固定資料と見本も参照してください。Cloudの所有権・analysisCutoff・HTML保存・正式HELD契約は引き続き適用します:\n' + references.join('\n'),
    '照合、調査、初稿、指名された修正、全件再検証の手順と品質を適用してください。Cloudが所有権、時刻、HTML保存を管理します。Premium資料で言及される収集、スケジュール、GAS、Discord、実送信、状態変更、fail処理、Git操作は実行しないでください。例示用の銘柄、リンク、JSON識別子は実データとして使わないでください。',
    '元のPREMIUM_LEGACY_WORKER.mjsは不変のコピー元です。全件検証には、固定したPREMIUM_CLOUD_WORKER.mjsを使います。SOURCE_COMPANION_REVIEW.mdを読み、COPY_MANIFEST.jsonでコピー元を照合し、資料の掲載日精度と資本状況の観測日を保持してください。時刻や残高を推測して埋めず、根拠資料や引用を検証回避のために削除しないでください。',
    '実際の公式IR/ニュース、IRBANKとTDnet/JPX相当一覧を会社ごとに照合します。最新の開示は定型の題名でも原本を見て重要性を確認し、最も新しい重要開示と同時公表の関連資料をまとめます。資料本文を読み、一次資料に基づく具体的なKPI、材料、リスクを日本語で記載します。',
    'analysisCutoffはCloudの実着手時刻で固定します。これを過ぎた公表と、公表時刻未確認の当日資料は採用しません。増資、ワラント、CB、MSワラント、行使・失効・潜在株式数と確定できない残高も追跡します。',
    '調査不足と会社固有の希薄化リスクを混同しません。発行・残存する商品があるという一次資料の根拠がない銘柄へ、「潜在株式残高・希薄化リスクは未確認」等の定型文を注意点や材料インパクトへ追加しないでください。調査未了の事実は内部記録へ残して必要な調査を続け、未確認だけを理由に混在/要確認へ分類しません。根拠なく希薄化なしとも断定しません。',
    '実在するCB・新株予約権等を確認した銘柄は、商品名と直近に確認できた基準日・残高・行使条件を具体的に記載します。発行額、簿価、未転換元本、潜在株式数を区別し、期末残高を検出日現在の確定値へ読み替えません。未公表の更新だけが残る場合は確認済みの時点と数値を先に示し、一般的な未確認文で置き換えません。',
    '調査不足や原稿未作成は作業を継続する理由です。原本調査・初稿・指名修復を完了するまで、途中メモだけで終了しないでください。独立調査を分担できる場合はサブエージェントを利用し、親が統合を担当します。具体的な継続不能が残る場合は対象IDと根拠を保存し、Cloudの正式なHELD処理へ返してください。検証ルールや不変cutoffを変更して完了を作らないでください。',
  ];
  const model = async (name, file, instructions) => {
    const exitCode = await invokeAnalysis(invocation.exe, invocation.args, {
      cwd: claimDir, env: childEnv, input: [...prompt, ...instructions, `今回の書き込み先は ${file} のみです。`].join('\n\n'),
      log: path.join(runDir, 'new-a-fundamental-' + name), timeoutMs: 12_000_000,
    });
    assertClaim();
    if (exitCode !== 0 || !fs.existsSync(file)) {
      throw new Error(`New A fundamental ${name} did not complete; retain the exact claim and output for review`);
    }
    return readModelFile(file, env);
  };

  const validator = path.join(repo, 'weak_early_beta', 'scripts', 'post_historical_snapshot.mjs');
  const validationDir = path.join(runDir, 'fundamental-validation');
  fs.mkdirSync(validationDir, { recursive: true });
  const pendingFile = path.join(claimDir, 'pending-reports.json');
  if (retainedOnlySha256 !== null && (!/^[a-f0-9]{64}$/.test(retainedOnlySha256) ||
      !fs.existsSync(pendingFile) || sha256(readOwnedBytes(pendingFile)) !== retainedOnlySha256)) {
    throw new Error("Retained-only validation requires the immutable reviewed input");
  }
  const prior = fs.existsSync(pendingFile) ? pendingFile : reportPath;
  const reports = fs.existsSync(prior) ? indexedRows(readModelFile(prior, env), 'reports', claim.alerts, 'alertId') : new Map();
  const draftContract = [
    'コピーしたAUTOMATION_PROMPT.mdとFUNDAMENTAL_EXAMPLES.mdの分析手順・7項目の書式をそのまま適用します。各社の公式IR一覧、IRBANK・TDnet相当の一覧、採用原本を実際に開いてから全件を執筆してください。',
    '11/2版の手順を使い、disclosureAuditPath、disclosureEvidence、audit-disclosures、research-*、公式一覧全件の機械的監査は要求しません。個別の公表日だけの原本と正式な統合報告書は、コピーしたshared guide通り実際に読んだ全頁数・原本hashとpublicationRecord等のlocatorを残し、hostが掲載原本を個別に照合します。既知の公表時計を時刻なしへ変更しません。採用資料の事実確認、最新重要資料、希薄化確認と直接リンク到達確認は維持します。',
    'Cloud保存に必要なalertId、symbolCode、signalDate、analysisCutoffは不変claimに一致させ、sourceChecksとdisclosuresは実際に確認した情報から作ります。公表時刻不明の当日開示は確定できるまで保留し、時刻を推測しません。',
    CLOUD_LEGACY_REPORT_CONTRACT,
    PREMIUM_FORMAT_GUIDE,
    DISCLOSURE_REVIEW_GUIDE,
    `トップレベルは {"claimId":"${claim.claimId}","reports":[…]} です。各分析に既存の日本語項目をすべて入れてください。`,
  ];
  const draft = async (name, targets, failures = []) => {
    const file = path.join(claimDir, `${name}-${attempt}.json`);
    const leads = failures.length ? await filingRepairLeads(targets, reports) : [];
    if (leads.length) {
      assertClaim();
      writeJson(path.join(validationDir, 'filing-leads-' + name + '-' + attempt + '.json'),
        { claimSha256: claimHash, draftSha256: sha256(readOwnedBytes(pendingFile)), leads });
    }
    const result = await model(name, file, [
      ...draftContract, '執筆対象のalertId: ' + JSON.stringify(targets.map(alert => alert.alertId)),
      ...(leads.length ? ['独立に照合した発表日時の候補です。原報と訂正を区別し、該当する各URLと原本を再確認して一致した場合だけ根拠として使います。候補自体は合格判定になりません。' + JSON.stringify(leads)] : []),
      `既存の原稿 ${pendingFile} は参照できます。修正指名（引用した検証データ）: ${JSON.stringify(failures)}。指名外の原稿は出力に含めません。`,
    ]);
    if (result.claimId !== claim.claimId) throw new Error('Cloud fundamental draft claim ID differs');
    for (const [id, report] of indexedRows(result, 'reports', targets, 'alertId')) reports.set(id, report);
    saveBatch(claim, reports, pendingFile);
  };
  const missing = claim.alerts.filter(alert => !reports.has(alert.alertId));
  if (missing.length && retainedOnlySha256 !== null) {
    throw new Error('Reviewed retained input must cover every owned alert');
  }
  if (missing.length) await draft('initial-drafts', missing);

  const validHtmlReports = new Set();
  let acceptedReview = null;
  const validateBatch = async pass => {
    const failures = [];
    saveBatch(claim, reports, pendingFile);
    let validationIssuerDates = issuerDates;
    if (!validationIssuerDates && claim.alerts.every(alert => reports.has(alert.alertId))) {
      try {
        validationIssuerDates = await resolveIssuerDateEvidence({ reports: [...reports.values()],
          state: { posted: {}, claims: Object.fromEntries(claim.alerts.map(alert => [alert.alertId, { ...alert, claimId: claim.claimId }])) },
          privateWorkspace: claimDir, outputDirectory: path.join(runDir, 'issuer-publication-evidence'),
          skipVerified: (report, label, url) => reviewedUntimed.some(item => item.publicationDateVerified === true
            && item.symbolCode === report.symbolCode && item.url === url && normalizeLabel(item.label) === normalizeLabel(label)) });
      } catch (error) {
        if (!Array.isArray(error.repairTargets) || !error.repairTargets.length) throw error;
        // One unsupported issuer must not make the full worker reject every
        // other company's correctly verified date-only links. This pass still
        // fails, even if the worker accepts every document in the subset.
        validationIssuerDates = error.verifiedSubset ?? null;
        failures.push(...error.repairTargets);
      }
    }
    const reviewArgs = [];
    let preview = null;
    if (validationIssuerDates && [...reports.values()].some(r => r.disclosures?.some(d =>
      d.verifiedVisibleBy?.format === 'issuer-reviewed-public-by-v2'))) {
      validationIssuerDates.assertUnchanged();
      const checked = loadIssuerDateEvidence({ file: validationIssuerDates.path, sha256: validationIssuerDates.sha256,
        allowCloudReview: true, privateWorkspace: claimDir, reports: [...reports.values()],
        state: { posted: {}, claims: Object.fromEntries(claim.alerts.map(a => [a.alertId, { ...a, claimId: claim.claimId }])) } });
      preview = publicByReview(checked.fingerprint);
      if (preview) {
        const file = path.join(validationDir, 'issuer-preview-' + pass + '.json');
        writeJson(file, preview);
        reviewArgs.push(file);
      }
    }
    const pyCheck = await runStep(config.pythonPath, ['-B', '-c', PYTHON_DRAFT_CHECK, claimPath, pendingFile, ...reviewArgs], {
      cwd: repo, env: childEnv, capture: true, timeoutMs: 60_000, log: path.join(validationDir, `python-validated-${pass}`),
    });
    const pythonFailures = JSON.parse(pyCheck.stdout);
    for (const [index, alert] of claim.alerts.entries()) {
      const report = reports.get(alert.alertId);
      try {
        if (!report || report.symbolCode !== alert.symbolCode || report.signalDate !== alert.signalDate ||
            report.analysisCutoff !== alert.analysisCutoff || (alert.symbolName && report.symbolName !== alert.symbolName)) {
          throw new Error('report must match the exact owned alert identity, company, date and cutoff');
        }
        if (Object.hasOwn(pythonFailures, alert.alertId)) throw new Error(pythonFailures[alert.alertId]);
        const reportKey = sha256(Buffer.from(JSON.stringify({ claimHash, report, review: preview?.proofSha256 })));
        if (validHtmlReports.has(reportKey)) continue;
        const state = path.join(validationDir, `claim-${pass}-${index}.json`);
        const input = path.join(validationDir, `report-${pass}-${index}.json`);
        fs.writeFileSync(state, JSON.stringify({ claims: { [alert.alertId]: alert }, ...(preview ? { issuerReview: preview } : {}) }));
        fs.writeFileSync(input, JSON.stringify({ reports: [report] }));
        const log = path.join(validationDir, `validated-${pass}-${index}`);
        let dryRun;
        try {
          dryRun = await runStep(config.nodePath, [validator, '--dry-run', '--save-only', '--input', input, '--state', state], {
            cwd: repo, env: childEnv, capture: true, timeoutMs: 60_000, log,
          });
        } catch (error) {
          throw new Error(dryRunFailure(log, error.message), { cause: error });
        }
        const result = JSON.parse(dryRun.stdout);
        if (result.ok !== true || result.dryRun !== true || result.alertId !== alert.alertId ||
            result.analysisCutoff !== alert.analysisCutoff) throw new Error('Cloud HTML-only validation receipt differs');
        validHtmlReports.add(reportKey);
      } catch (error) {
        failures.push(repairTarget(alert, error.message));
      }
    }
    // Run the shared batch validator even when a Cloud-specific check found a
    // report error, so one repair prompt receives every layer's diagnostics.
    if (claim.alerts.every(alert => reports.has(alert.alertId))) {
      const state = path.join(claimDir, 'legacy-dry-run-state.json');
      writeJson(state, { posted: {}, failed: {}, claims: Object.fromEntries(claim.alerts.map(alert =>
        [alert.alertId, { ...alert, claimId: claim.claimId }])) });
      const legacyDirectory = path.join(claimDir, 'legacy-dry-run');
      fs.mkdirSync(legacyDirectory, { recursive: true });
      const legacyWorker = path.join(legacyDirectory, 'worker.mjs');
      if (fs.realpathSync(legacyDirectory) !== legacyDirectory ||
          (fs.existsSync(legacyWorker) && fs.realpathSync(legacyWorker) !== legacyWorker) ||
          [path.join(claimDir, '.env'), path.join(legacyDirectory, '.env')].some(file => fs.existsSync(file))) {
        throw new Error('Legacy dry-run directory must be isolated from environment files');
      }
      fs.copyFileSync(references.find(file => file.endsWith('PREMIUM_CLOUD_WORKER.mjs')), legacyWorker);
      fs.copyFileSync(references.find(file => file.endsWith('verified-untimed-disclosures.json')),
        path.join(legacyDirectory, 'verified-untimed-disclosures.json'));
      fs.copyFileSync(references.find(file => file.endsWith('browser-source-readback.mjs')),
        path.join(legacyDirectory, 'browser-source-readback.mjs'));
      fs.copyFileSync(references.find(file => file.endsWith('issuer-date-evidence.mjs')),
        path.join(legacyDirectory, 'issuer-date-evidence.mjs'));
      fs.copyFileSync(references.find(file => file.endsWith('issuer-html-evidence.mjs')),
        path.join(legacyDirectory, 'issuer-html-evidence.mjs'));
      const legacyStateHash = sha256(readOwnedBytes(state));
      const legacyEnv = { ...childEnv, PREMIUM_STATE_PATH: state };
      const checkLegacy = async (input, alerts, suffix) => {
        const log = path.join(validationDir, `legacy-${pass}-${suffix}`);
        browserEvidence?.assertUnchanged();
        validationIssuerDates?.assertUnchanged();
        const browserArgs = browserEvidence ? ['--browser-source-readback', browserEvidence.path,
          '--browser-source-readback-sha256', browserEvidence.sha256] : [];
        const issuerArgs = validationIssuerDates ? ['--issuer-date-evidence', validationIssuerDates.path,
          '--issuer-date-evidence-sha256', validationIssuerDates.sha256] : [];
        const result = await runStep(config.nodePath, ['--import', pathToFileURL(references.find(file => file.endsWith('PREMIUM_NO_SEND_PRELOAD.mjs'))).href, legacyWorker, 'post', '--input', input, '--dry-run', '--html-only', ...browserArgs, ...issuerArgs], {
          cwd: legacyDirectory, env: legacyEnv, capture: true, timeoutMs: 300_000, log,
        });
        const receipt = JSON.parse(result.stdout);
        assertClaim();
        browserEvidence?.assertUnchanged();
        validationIssuerDates?.assertUnchanged();
        if (validationIssuerDates) {
          if (receipt.issuerDateEvidence?.sha256 !== validationIssuerDates.sha256 || receipt.issuerDateEvidence?.claimId !== claim.claimId
            || receipt.issuerDateEvidence?.schema !== 'PREMIUM_INDIVIDUAL_ISSUER_DATE_EVIDENCE_V1'
            || !Array.isArray(receipt.issuerDateEvidence.documents) || !receipt.issuerDateEvidence.documents.length
            || !Array.isArray(receipt.issuerDateObservations)
            || receipt.issuerDateEvidence.documents.some(document => !receipt.issuerDateObservations.some(observation =>
              observation.alertId === document.alertId && observation.url === document.url
              && (document.verificationMethod === 'HOST_REVIEWED_ISSUER_DATA'
                ? observation.verificationMethod === 'FRESH_REVIEWED_ISSUER_DATA'
                  && observation.documentSha256 === document.documentSha256
                  && observation.sourceHtmlSha256 === document.publication.listingSha256
                  && observation.issuerProfileSha256 === document.publication.profileSha256
                  && /^[a-f0-9]{64}$/.test(document.publication.reviewSha256)
                  && isDeepStrictEqual(observation.publication, document.publication)
                : document.verificationMethod === 'HOST_INDEPENDENT_REVIEWED_ISSUER_HTML'
                ? /^[a-f0-9]{64}$/.test(document.publication?.materialSha256 || '')
                  && observation.materialSha256 === document.publication.materialSha256
                  && observation.contentSha256 === document.publication.contentSha256
                  && observation.reviewedDocumentSha256 === document.documentSha256
                  && /^[a-f0-9]{64}$/.test(observation.documentSha256 || '')
                  && observation.verificationMethod === 'FRESH_REVIEWED_ISSUER_HTML_AND_EXACT_ARTICLE_MATERIAL'
                : document.verificationMethod === 'HOST_REVIEWED_COMPLETE_PRIOR_PUBLIC_CAPTURE'
                  ? observation.documentSha256 === document.documentSha256
                    && observation.verificationMethod === 'FRESH_CURRENT_PDF_AND_REVIEWED_PRIOR_PUBLIC_CAPTURE'
                    && document.publication?.publicationDateKnown === false && observation.publicationDateKnown === false
                    && document.publication.publicationTimeKnown === false && observation.publicationTimeKnown === false
                    && document.publication.historicalPdfSha256 === null && observation.historicalPdfSha256 === null
                    && observation.documentDate === document.publication.documentDate
                    && observation.extractionSha256 === document.publication.extractionSha256
                    && /^[a-f0-9]{64}$/.test(document.publication.verifiedVisibleBy?.materialSha256 || '')
                    && isDeepStrictEqual(observation.verifiedVisibleBy, document.publication.verifiedVisibleBy)
                  : observation.documentSha256 === document.documentSha256
                    && observation.verificationMethod === 'FRESH_ISSUER_ROW_ANCHOR_AND_ORIGINAL_HASH')))) {
            throw new Error('Full shared HTML validation did not retain the exact host issuer publication fingerprint');
          }
          if (!isDeepStrictEqual(publicByReview(receipt.issuerDateEvidence), preview)) {
            throw new Error('The fresh host review differs from the original Cloud draft check');
          }
          writeJson(path.join(validationDir, `issuer-date-${pass}-${suffix}.json`), {
            ...receipt.issuerDateEvidence, freshObservations: receipt.issuerDateObservations });
        }
        if (browserEvidence) {
          if (receipt.browserSourceReadback?.sha256 !== browserEvidence.sha256
              || receipt.browserSourceReadback?.claimId !== claim.claimId
              || receipt.browserSourceReadback?.runtime?.host_browser_source_readback_sha256 !== browserEvidence.sha256
              || receipt.browserSourceReadback?.runtime?.['worker.mjs'] !== REFERENCE_FILES['PREMIUM_CLOUD_WORKER.mjs']
              || receipt.browserSourceReadback?.runtime?.['browser-source-readback.mjs'] !== REFERENCE_FILES['browser-source-readback.mjs']
              || receipt.browserSourceReadback?.runtime?.['verified-untimed-disclosures.json'] !== REFERENCE_FILES['verified-untimed-disclosures.json']
              || receipt.browserSourceReadback?.inventorySha256 !== REFERENCE_FILES['verified-untimed-disclosures.json']
              || !Array.isArray(receipt.browserSourceReadback?.transports)
              || !Array.isArray(receipt.browserSourceReadback?.httpResults)
              || receipt.browserSourceReadback.transports.some(item => item.httpStatus !== 403
                || item.status !== 'BROWSER_UI_DOWNLOAD_VERIFIED' || item.evidenceSha256 !== browserEvidence.sha256
                || item.platform_signature_claimed !== false)) {
            throw new Error('Full shared HTML validation did not retain the exact host browser-source fingerprint');
          }
          writeJson(path.join(validationDir, `browser-source-${pass}-${suffix}.json`), receipt.browserSourceReadback);
        }
        if (sha256(readOwnedBytes(state)) !== legacyStateHash) throw new Error('Legacy dry-run changed its isolated state');
        if (receipt.ok !== true || receipt.posted !== 0 || receipt.htmlOnly !== true || receipt.localOnly !== false ||
            !Array.isArray(receipt.results) || receipt.results.length !== alerts.length ||
            alerts.some(alert => !receipt.results.some(item => item.alertId === alert.alertId && item.dryRun === true && !item.skipped))) {
          throw new Error('Exact Premium legacy full dry-run did not validate every owned alert');
        }
        for (const alert of alerts) {
          const result = receipt.results.find(item => item.alertId === alert.alertId);
          const issues = premiumFormatIssues(result.payload);
          if (issues.length) failures.push(repairTarget(alert, issues.join('。')));
        }
      };
      try {
        // Shared Premium validation checks every direct URL and retains all
        // errors. Do not repeat those HTTP requests via a second URL checker.
        await checkLegacy(pendingFile, claim.alerts, 'full');
        acceptedReview = preview;
      } catch (error) {
        failures.push(...premiumBatchRepairTargets(error, validationDir, pass, claim.alerts));
      }
    }
    writeJson(path.join(claimDir, 'validation-targets.json'), { claimId: claim.claimId, pass, repairTargets: failures });
    return failures;
  };
  let failures = await validateBatch(0);
  if (retainedOnlySha256 !== null && failures.length) {
    const error = new Error("Retained-only full validation rejected the reviewed input; no model was invoked");
    error.code = "CLOUD_RETAINED_ONLY_VALIDATION_HELD";
    error.repairTargets = failures;
    throw error;
  }
  const observe = trackRepairProgress(claim);
  observe(0, failures, reports);
  // Follow the shared Premium guide until the full batch passes. A retry count
  // does not establish source insufficiency or authorize abandoning a report.
  for (let pass = 1; failures.length; pass++) {
    const previousDraft = sha256(readOwnedBytes(pendingFile));
    const previousReports = readModelFile(pendingFile, env);
    const previousFailures = failures;
    const targets = claim.alerts.filter(alert => failures.some(item => item.alertId === alert.alertId));
    await draft(`repair-${pass}`, targets, failures);
    failures = await validateBatch(pass);
    const conflicts = repeatedOfficialTitleConflicts({ claim, before: previousReports,
      after: readModelFile(pendingFile, env), previousFailures, failures });
    const stalled = observe(pass, failures, reports);
    if (stalled.length) conflicts.push(...stalled);
    if (conflicts.length) {
      const checkpoint = path.join(claimDir, `source-rule-conflict-${attempt}-${pass}.json`);
      fs.writeFileSync(checkpoint, JSON.stringify({ schema: 'CLOUD_FUNDAMENTAL_SOURCE_RULE_CHECKPOINT_V1',
        claimId: claim.claimId, claimSha256: claimHash, pass, previousReportsSha256: previousDraft,
        retainedReportsSha256: sha256(readOwnedBytes(pendingFile)), conflicts, previousFailures, failures,
        imported: 0, posted: 0, reportsRetained: true }, null, 2) + '\n', { flag: 'wx', mode: 0o600 });
      const error = new Error('Cloud fundamental validation remains blocked after targeted repair; retain the claim, all drafts and original evidence for review');
      error.code = 'CLOUD_FUNDAMENTAL_SOURCE_RULE_CONFLICT';
      error.checkpoint = checkpoint;
      throw error;
    }
    if (failures.length && previousDraft === sha256(readOwnedBytes(pendingFile)) &&
        isDeepStrictEqual(failures, previousFailures)) {
      throw new Error('Cloud fundamental repair made no change to the retained draft or validation errors; retain claim and evidence for source review');
    }
  }
  assertClaim();
  saveBatch(claim, reports, reportPath, acceptedReview);
  return sha256(readOwnedBytes(reportPath));
}

/** Complete the exact New A detection batch in its private workspace. */
export async function runNewAFundamentalStage({
  config, repo, runtime, today, startedAt, runDir, env, runStep, expectedCount,
  invokeAnalysis = command,
  checkDirectUrls = verifyPremiumDirectUrls,
  completedRecoverySha256 = null,
  browserSourceReadback = null,
  issuerDateEvidence = null,
}) {
  const payload = ['--runtime', runtime, '--date', today, '--owner-start', startedAt];
  if (completedRecoverySha256 !== null) {
    if (!/^[a-f0-9]{64}$/.test(completedRecoverySha256)) throw new Error('Invalid completed fundamental recovery owner');
    payload.push('--completed-recovery-sha256',completedRecoverySha256);
  }
  const python = ['-B', '-m', 'weak_early_beta.new_a.fundamentals'];
  const step = async (phase, rest = []) => {
    const result = await runStep(config.pythonPath, [...python, phase, ...payload, ...rest], {
      cwd: repo, env, capture: true, timeoutMs: 300_000, log: path.join(runDir, 'fundamental-' + phase),
    });
    return JSON.parse(result.stdout.trim());
  };
  const prepared = await step('prepare', ['--analysis-start', new Date().toISOString()]);
  if (prepared.claimed !== expectedCount || !Number.isSafeInteger(expectedCount) || expectedCount < 0) {
    throw new Error('New A fundamental claim does not cover the current detection batch');
  }
  const claimPath = path.resolve(prepared.claimPath);
  const reportPath = path.resolve(prepared.reportsPath);
  const claimDir = path.dirname(claimPath);
  const privateRuns = path.resolve(repo, '.cache', 'weak_early_beta', 'new-a-private', 'runs', today);
  if (!claimDir.startsWith(privateRuns + path.sep) || fs.realpathSync(claimDir) !== claimDir ||
      path.basename(claimDir) !== 'fundamental-analysis' || path.basename(claimPath) !== 'claim.json' ||
      path.join(claimDir, 'reports.json') !== reportPath) {
    throw new Error('New A fundamental outputs must stay inside the owned snapshot workspace');
  }
  let reportHash;
  if (expectedCount > 0) {
    const claim = JSON.parse(readOwnedBytes(claimPath).toString('utf8').replace(/^\uFEFF/, ''));
    if (claim.claimedCount !== expectedCount || claim.alerts.length !== expectedCount ||
        !/^[a-f0-9]{64}$/.test(claim.claimId) ||
        new Set(claim.alerts.map(alert => alert.alertId)).size !== expectedCount ||
        new Set(claim.alerts.map(alert => alert.symbolCode)).size !== expectedCount ||
        claim.alerts.some(alert => !alert.alertId || !/^[0-9A-Z]{4}$/.test(alert.symbolCode)) ||
        claim.rules.model !== FUNDAMENTAL_MODEL || claim.rules.reasoningEffort !== FUNDAMENTAL_REASONING_EFFORT ||
        claim.rules.destination !== 'html' || claim.rules.workflow !== 'premium-legacy-1fa6d89') {
      throw new Error('New A fundamental model, identity or audit contract differs');
    }
    const priorReceipt = path.resolve(privateRuns, '..', '..', 'fundamentals', 'verified', `${today}.json`);
    if (fs.existsSync(priorReceipt)) {
      // Python finish re-verifies the immutable receipt and the exact owned bytes.
      const saved = readJson(priorReceipt);
      const reports = readModelFile(reportPath, env).reports;
      if (!isDeepStrictEqual(saved.claim, claim) || !isDeepStrictEqual(saved.reports, reports)) {
        throw new Error('Retry does not match the retained Cloud fundamental receipt');
      }
      reportHash = sha256(readOwnedBytes(reportPath));
    } else {
      try {
        reportHash = await runPremiumResearch({
          claim, claimPath, reportPath, config, repo, runDir, env, runStep, invokeAnalysis, checkDirectUrls,
          browserSourceReadback, issuerDateEvidence,
        });
      } catch (error) {
        throw new FundamentalResearchHeldError(error);
      }
    }
  }
  const receipt = await step('finish', reportHash ? ['--reports-sha256', reportHash] : []);
  if (!receipt.ok || receipt.imported !== expectedCount || receipt.posted !== 0 ||
      receipt.status !== (expectedCount ? 'COMPLETE' : 'NO_NEW_SIGNALS')) {
    throw new Error('New A fundamental stage did not prove exact HTML-only import');
  }
  return receipt;
}
