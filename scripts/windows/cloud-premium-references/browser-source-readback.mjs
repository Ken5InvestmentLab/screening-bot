// Explicit host evidence for an alternate read-only transport. Never an HTTP success.
import fs from 'node:fs';
import path from 'node:path';
import { createHash } from 'node:crypto';

const MAX_AGE_MS = 15 * 60 * 1000;
const MAX_PROOF_BYTES = 256 * 1024;
const MAX_PDF_BYTES = 16 * 1024 * 1024;
const hash = bytes => createHash('sha256').update(bytes).digest('hex');
const require = (ok, reason) => { if (!ok) throw new Error('browser source readback: ' + reason); };
const hex = value => typeof value === 'string' && /^[a-f0-9]{64}$/.test(value);
const outside = (file, workspace) => file !== workspace && !file.startsWith(workspace + path.sep);

function boundedFile(file, maximum, workspace) {
  require(typeof file === 'string' && path.isAbsolute(file), 'an absolute host file is required');
  require(!/^(?:\\\\|\/\/)/.test(file)
    && (process.platform !== 'win32' || /^[A-Za-z]:[\\/]/.test(file)), 'host artifacts must be local filesystem files');
  const resolved = path.resolve(file);
  require(fs.realpathSync(resolved) === resolved && outside(resolved, workspace),
    'host evidence must be a real file outside the private claim workspace');
  const stat = fs.lstatSync(resolved);
  require(stat.isFile() && !stat.isSymbolicLink() && stat.size > 0 && stat.size <= maximum,
    'host file is not a bounded regular file');
  const bytes = fs.readFileSync(resolved);
  const after = fs.lstatSync(resolved);
  require(bytes.length === stat.size && after.size === stat.size && after.mtimeMs === stat.mtimeMs
    && after.ino === stat.ino && fs.realpathSync(resolved) === resolved, 'host file changed during its read');
  return bytes;
}

function instant(value) {
  require(typeof value === 'string', 'timestamp must be a string');
  const match = value.match(/^(20\d{2})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.\d{1,6})?(Z|[+-]\d{2}:\d{2})$/);
  require(match, 'a timezone-bearing ISO timestamp is required');
  const [, y, m, d, hh, mm, ss, zone] = match;
  const date = new Date(Date.UTC(Number(y), Number(m) - 1, Number(d)));
  require(date.getUTCFullYear() === Number(y) && date.getUTCMonth() + 1 === Number(m)
    && date.getUTCDate() === Number(d) && Number(hh) < 24 && Number(mm) < 60 && Number(ss) < 60
    && (zone === 'Z' || (Number(zone.slice(1, 3)) < 24 && Number(zone.slice(4)) < 60)), 'invalid calendar timestamp');
  const result = Date.parse(value);
  require(Number.isFinite(result), 'invalid timestamp');
  return result;
}

function publicHttps(value) {
  require(typeof value === 'string', 'source URL must be a string');
  const url = new URL(value);
  require(url.href === value && url.protocol === 'https:' && !url.username && !url.password
    && !url.hash && !url.port && url.hostname.includes('.') && !/^(?:localhost|127\.|0\.|10\.|169\.254\.|192\.168\.)/i.test(url.hostname),
    'source URL must be an exact public HTTPS URL');
  return url;
}

function disclosureUrls(report) {
  const text = report.fields?.find(item => item.name === '開示リンク')?.value || '';
  const result = new Map();
  for (const match of String(text).matchAll(/\[([^\]\n]+)\]\((https:\/\/[^)]+)\)/g)) {
    const labels = result.get(match[2]) || new Set();
    labels.add(match[1].normalize('NFKC').replace(/\s+/g, ' ').trim());
    result.set(match[2], labels);
  }
  return result;
}

export function loadBrowserSourceReadback({ file, sha256, privateWorkspace, reports, state, inventoryPath, now = () => Date.now() }) {
  require(hex(sha256), 'the host command must pin the exact proof SHA256');
  require(typeof privateWorkspace === 'string' && path.isAbsolute(privateWorkspace), 'private claim workspace is required');
  const workspace = fs.realpathSync(privateWorkspace);
  const proofBytes = boundedFile(file, MAX_PROOF_BYTES, workspace);
  require(hash(proofBytes) === sha256, 'proof bytes differ from the host command SHA256');
  const proof = JSON.parse(proofBytes.toString('utf8').replace(/^\uFEFF/, ''));
  require(proof.schema === 'PREMIUM_BROWSER_SOURCE_READBACK_V1' && proof.synthetic === false
    && proof.platform_signature_claimed === false && hex(proof.claimId), 'unsupported host proof or provenance');
  require(Array.isArray(reports) && reports.length > 0 && Array.isArray(proof.alerts)
    && proof.alerts.length === reports.length, 'proof must cover the exact report batch');
  const owned = new Map(reports.map(report => [report.alertId, report]));
  require(owned.size === reports.length, 'duplicate report identity');
  require(fs.lstatSync(inventoryPath).isFile() && fs.lstatSync(inventoryPath).size <= 1024 * 1024,
    'reviewed inventory is not a bounded regular file');
  const inventoryBytes = fs.readFileSync(inventoryPath);
  const inventorySha256 = hash(inventoryBytes);
  require(hex(proof.inventorySha256) && proof.inventorySha256 === inventorySha256,
    'reviewed inventory differs from the host-pinned source inventory');
  const inventory = JSON.parse(inventoryBytes.toString('utf8').replace(/^\uFEFF/, ''));
  require(Array.isArray(inventory), 'reviewed inventory must be an array');
  const documents = new Map();
  const scopes = new Set();
  const recordedAt = instant(proof.recordedAt);
  const assertFresh = observedAt => {
    const current = now();
    require(Number.isFinite(current) && current >= recordedAt && current - recordedAt <= MAX_AGE_MS,
      'host proof is future-dated or older than fifteen minutes');
    const observed = instant(observedAt);
    require(observed <= recordedAt && current >= observed && current - observed <= MAX_AGE_MS,
      'browser observation is future-dated or older than fifteen minutes');
  };
  for (const alert of proof.alerts) {
    const report = owned.get(alert?.alertId), claim = state?.claims?.[alert?.alertId];
    require(report && !scopes.has(alert.alertId) && !state.posted?.[alert.alertId]
      && claim?.claimId === proof.claimId && claim.symbolCode === alert.symbolCode
      && report.symbolCode === alert.symbolCode && report.analysisCutoff === alert.analysisCutoff
      && claim.analysisCutoff === alert.analysisCutoff && /^[0-9A-Z]{4}$/.test(alert.symbolCode),
      'claim, alert, issuer or analysis cutoff differs');
    instant(alert.analysisCutoff);
    scopes.add(alert.alertId);
    const cutoffDay = new Date(instant(alert.analysisCutoff) + 9 * 60 * 60 * 1000).toISOString().slice(0, 10);
    const urls = disclosureUrls(report);
    require(Array.isArray(alert.sources) && alert.sources.length > 0 && alert.sources.length <= 4,
      'one to four reviewed browser originals are required');
    for (const source of alert.sources) {
      require(source.transport === 'CUA_BROWSER_UI_DOWNLOAD' && source.status === 'BROWSER_UI_DOWNLOAD_VERIFIED'
        && source.cacheDisabled === true && source.readComplete === true && Number.isSafeInteger(source.pagesRead) && source.pagesRead > 0
        && source.pagesRead === source.totalPages && hex(source.artifactSha256)
        && !Object.hasOwn(source, 'httpStatus'), 'browser original was not fully read or claimed an HTTP result');
      const url = publicHttps(source.url);
      require(source.observedUrl === source.url && urls.has(source.url), 'browser URL was not the exact report disclosure');
      const matches = inventory.filter(item => item.symbolCode === alert.symbolCode && item.url === source.url
        && item.kind === 'issuer-file' && item.publicationDateVerified === true
        && item.browserUiReadbackEligible === true && item.contentSha256 === source.artifactSha256);
      require(matches.length === 1, 'source is not an individually reviewed eligible issuer original');
      const reviewed = matches[0];
      require(publicHttps(reviewed.sourceUrl).hostname === url.hostname
        && /^20\d{2}-\d{2}-\d{2} .+\(時刻記載なし\)$/.test(reviewed.label)
        && reviewed.label.slice(0, 10) < cutoffDay
        && Number.isSafeInteger(reviewed.reviewedPageCount) && reviewed.reviewedPageCount > 0
        && source.pagesRead === reviewed.reviewedPageCount
        && urls.get(source.url).size === 1
        && urls.get(source.url).has(reviewed.label.normalize('NFKC').replace(/\s+/g, ' ').trim()),
        'source publication identity, reviewed pages or cutoff is unverified');
      assertFresh(source.observedAt);
      const bytes = boundedFile(source.artifactPath, MAX_PDF_BYTES, workspace);
      require(bytes.subarray(0, 5).toString('ascii') === '%PDF-' && hash(bytes) === source.artifactSha256,
        'browser original PDF bytes differ from the reviewed source');
      const key = alert.alertId + '\n' + source.url;
      require(!documents.has(key), 'duplicate browser source');
      documents.set(key, { alert, source });
    }
  }
  require(documents.size > 0 && documents.size <= 4, 'browser proof exceeds the four reviewed originals');
  const transports = [];
  const httpResults = [];
  const assertUnchanged = () => {
    require(hash(boundedFile(file, MAX_PROOF_BYTES, workspace)) === sha256,
      'proof changed after the host pinned it; never substitute a new expected hash');
    require(hash(fs.readFileSync(inventoryPath)) === inventorySha256, 'reviewed inventory changed');
    for (const { source } of documents.values()) {
      assertFresh(source.observedAt);
      const bytes = boundedFile(source.artifactPath, MAX_PDF_BYTES, workspace);
      require(bytes.subarray(0, 5).toString('ascii') === '%PDF-' && hash(bytes) === source.artifactSha256,
        'reviewed PDF changed during validation');
    }
  };
  assertUnchanged();
  return {
    fingerprint: Object.freeze({ schema: proof.schema, sha256, claimId: proof.claimId, inventorySha256 }),
    transports,
    httpResults,
    assertUnchanged,
    recordHttp(report, url, httpStatus, error) {
      if (!httpResults.some(item => item.alertId === report.alertId && item.url === url))
        httpResults.push({ alertId: report.alertId, url, httpStatus, error });
    },
    verify403(report, url, httpStatus) {
      require(httpStatus === 403, 'alternate transport is limited to an actual HTTP403');
      assertUnchanged();
      const document = documents.get(report.alertId + '\n' + url);
      require(document && document.alert.symbolCode === report.symbolCode
        && document.alert.analysisCutoff === report.analysisCutoff, 'source is outside the pinned alert scope');
      const source = document.source;
      const result = { alertId: report.alertId, symbolCode: report.symbolCode, analysisCutoff: report.analysisCutoff,
        url, httpStatus: 403, transport: 'CUA_BROWSER_UI_DOWNLOAD', status: 'BROWSER_UI_DOWNLOAD_VERIFIED',
        artifactSha256: source.artifactSha256, evidenceSha256: sha256, observedAt: source.observedAt,
        platform_signature_claimed: false };
      if (!transports.some(item => item.alertId === result.alertId && item.url === url)) transports.push(result);
      return result;
    },
  };
}
