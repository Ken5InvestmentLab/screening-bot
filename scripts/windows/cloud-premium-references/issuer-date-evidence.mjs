// Host-reviewed individual publication facts, not a report's self-attestation.
// The dated-row adapter is the small record/field/anchor portion of the existing
// disclosure-audit htmlRows / issuer-ir-record-v1 parser. No corpus audit, TDnet
// absence claim, HTTP exception or invented publication clock is introduced.
import fs from 'node:fs';
import path from 'node:path';
import { createHash, randomUUID } from 'node:crypto';

const hash = bytes => createHash('sha256').update(bytes).digest('hex');
const hex = value => typeof value === 'string' && /^[a-f0-9]{64}$/.test(value);
const check = (ok, reason) => { if (!ok) throw new Error('individual issuer date evidence: ' + reason); };
const norm = text => String(text || '').normalize('NFKC').replace(/\s+/g, ' ').trim();
const plain = text => norm(String(text).replace(/<!--[\s\S]*?-->/g, '')
  .replace(/<br\b[^>]*>|<\/(?:p|div|dt|dd|li|tr|article|section|h[1-6])>/gi, ' ')
  .replace(/<[^>]*>/g, '').replace(/&(?:nbsp|#160);/g, ' ')
  .replace(/&(amp|lt|gt|quot|apos|reg|copy|trade);/g,
    (_, name) => ({ amp: '&', lt: '<', gt: '>', quot: '"', apos: "'", reg: '®', copy: '©', trade: '™' })[name])
  .replace(/&#(?:x([0-9a-f]+)|(\d+));/gi, (_, hexadecimal, decimal) => String.fromCodePoint(parseInt(hexadecimal || decimal, hexadecimal ? 16 : 10))));
const MAX_AGE = 24 * 60 * 60 * 1000;

function https(value) {
  const u = new URL(value);
  check(u.href === value && u.protocol === 'https:' && !u.username && !u.password && !u.hash && !u.port
    && u.hostname.includes('.') && !u.hostname.includes(':') && !/^(?:\d{1,3}\.){3}\d{1,3}$/.test(u.hostname)
    && !/(?:^|\.)(?:localhost|local|internal)$/.test(u.hostname),
  'an exact public HTTPS original URL is required');
  return u;
}
function instant(value) {
  const match = typeof value === 'string' && value.match(/^(20\d{2}-\d{2}-\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.\d+)?(Z|[+-](\d{2}):(\d{2}))$/);
  check(match && Number(match[2]) < 24 && Number(match[3]) < 60 && Number(match[4]) < 60
    && (match[5] === 'Z' || Number(match[6]) < 24 && Number(match[7]) < 60)
    && Number.isFinite(Date.parse(value)), 'a timezone-bearing analysis or observation timestamp is required');
  date(match[1]);
  return Date.parse(value);
}
function date(value) {
  check(/^20\d{2}-\d{2}-\d{2}$/.test(value) && new Date(value + 'T00:00:00Z').toISOString().slice(0, 10) === value,
    'invalid publication calendar date');
  return value;
}
function bytes(file, limit, workspace) {
  check(typeof file === 'string' && path.isAbsolute(file) && !/^(?:\\\\|\/\/)/.test(file), 'an absolute local host artifact is required');
  const resolved = path.resolve(file);
  check(fs.realpathSync(resolved) === resolved && resolved !== workspace && !resolved.startsWith(workspace + path.sep),
    'host evidence must be outside the private report workspace');
  const before = fs.lstatSync(resolved);
  check(before.isFile() && !before.isSymbolicLink() && before.size > 0 && before.size <= limit, 'artifact is not a bounded regular file');
  const raw = fs.readFileSync(resolved), after = fs.lstatSync(resolved);
  check(raw.length === before.size && after.size === before.size && after.mtimeMs === before.mtimeMs
    && after.ino === before.ino && fs.realpathSync(resolved) === resolved, 'artifact changed while being read');
  return raw;
}
function field(raw, selector) {
  check(selector && ['td', 'th', 'dt', 'dd', 'span', 'em', 'time', 'div', 'p'].includes(selector.tag)
    && (!selector.className || /^[\w-]+$/.test(selector.className)), 'unsupported reviewed publication/link field');
  const attr = selector.className ? `(?=[^>]*\\bclass=["'][^"']*\\b${selector.className}\\b[^"']*["'])` : '';
  const parts = [...raw.matchAll(new RegExp(`<${selector.tag}\\b${attr}[^>]*>[\\s\\S]*?<\\/${selector.tag}>`, 'gi'))];
  check(parts.length === 1, 'reviewed field is missing or ambiguous');
  return parts[0][0];
}
function links(raw, base) {
  return [...raw.matchAll(/<a\b[^>]*href=["']([^"']+)["'][^>]*>([\s\S]*?)<\/a>/gi)]
    .map(m => ({ url: https(new URL(m[1].replace(/&amp;/g, '&'), base).href).href, title: plain(m[2]) }));
}
// Select the exact intended anchor before validating a reviewed row. A page's
// unrelated navigation is not publication evidence; selected rows remain strict.
const publicationHtml = value => String(value).replace(/<!--[\s\S]*?-->/g, '')
  .replace(/<(script|style|template)\b[^>]*>[\s\S]*?<\/\1\s*>/gi, '');
function intendedAnchors(raw, base, expectedUrl, expectedTitle) {
  return [...raw.matchAll(/<a\b[^>]*href=["']([^"']+)["'][^>]*>([\s\S]*?)<\/a>/gi)]
    .filter(match => {
      if (expectedTitle !== undefined && plain(match[2]) !== norm(expectedTitle)) return false;
      try { return new URL(match[1].replace(/&amp;/g, '&'), base).href === expectedUrl; }
      catch { return false; }
    });
}
// A linked company-profile table may establish the unchanged formal claim name.
// No alias list, parent-company substitution or cross-origin identity is accepted.
export function verifyIssuerProfileIdentity({ sourceBody, sourceUrl, documentUrl,
  profileBody, profileUrl, formalName, symbolName }) {
  const source = https(sourceUrl), profile = https(profileUrl), document = https(documentUrl);
  check(source.origin === profile.origin && source.origin === document.origin && profileUrl !== sourceUrl,
    'issuer profile and original must remain on the exact official source origin');
  check(norm(symbolName) && typeof formalName === 'string'
    && [norm(symbolName), '株式会社' + norm(symbolName), norm(symbolName) + '株式会社'].includes(norm(formalName)),
    'issuer profile must retain the exact owned formal name without aliases');
  check(intendedAnchors(publicationHtml(sourceBody), sourceUrl, profileUrl).length > 0,
    'official publication page must link the exact issuer profile');
  const rows = [...publicationHtml(profileBody).matchAll(/<tr\b[^>]*>[\s\S]*?<\/tr>/gi)]
    .map(match => match[0]).filter(raw => [...raw.matchAll(/<th\b[^>]*>[\s\S]*?<\/th>/gi)]
      .some(match => plain(match[0]) === '社名'));
  check(rows.length === 1 && plain(field(rows[0], { tag: 'th' })) === '社名'
    && plain(field(rows[0], { tag: 'td' })) === norm(formalName),
    'exact unique official company-name table row is missing or differs');
  return { profileUrl, formalName: norm(formalName), symbolName: norm(symbolName) };
}
async function freshOriginal(url, maximum, fetchImpl, cache) {
  https(url);
  if (cache.has(url)) {
    const raw = cache.get(url); check(raw.length <= maximum, 'cached original exceeds its bounded size'); return raw;
  }
  const response = await fetchImpl(url, { method: 'GET', redirect: 'error', signal: AbortSignal.timeout(30000),
    headers: { 'Cache-Control': 'no-cache' } });
  check(response.status === 200 && (!response.url || response.url === url), 'original GET failed or redirected: ' + url);
  const pieces = []; let length = 0;
  for await (const piece of response.body) {
    length += piece.length; check(length <= maximum, 'original GET exceeds its bounded size'); pieces.push(Buffer.from(piece));
  }
  const raw = Buffer.concat(pieces); check(raw.length > 0, 'original GET is empty'); cache.set(url, raw); return raw;
}
function libraryAnchor(body, listing, url) {
  check(typeof listing.identityMarker === 'string' && listing.identityMarker.trim() && body.includes(listing.identityMarker)
    && typeof listing.scopeStart === 'string' && listing.scopeStart && typeof listing.scopeEnd === 'string' && listing.scopeEnd
    && body.split(listing.scopeStart).length === 2 && body.split(listing.scopeEnd).length === 2,
    'individual library scope or issuer identity is missing/ambiguous');
  const start = body.indexOf(listing.scopeStart) + listing.scopeStart.length, end = body.indexOf(listing.scopeEnd);
  check(end > start, 'invalid individual document scope');
  check(links(body.slice(start, end), listing.sourceUrl).filter(link => link.url === url && link.title === norm(listing.title)).length === 1,
    'exact individual PDF anchor is missing or ambiguous in its reviewed scope');
}

export function individualIssuerPublication(body, sourceUrl, record) {
  https(sourceUrl);
  check(record && ['tr', 'li', 'article', 'a', 'dt-dd'].includes(record.tag) && record.publicationField,
    'a reviewed individual record and publication field are required');
  https(record.listedUrl);
  check(typeof record.title === 'string' && norm(record.title), 'an exact individual publication title is required');
  const re = record.tag === 'dt-dd' ? /<dt\b[^>]*>[\s\S]*?<\/dt>\s*<dd\b[^>]*>[\s\S]*?<\/dd>/gi
    : new RegExp(`<${record.tag}\\b[^>]*>[\\s\\S]*?<\\/${record.tag}>`, 'gi');
  const matches = [...publicationHtml(body).matchAll(re)].map(m => m[0]).filter(raw =>
    intendedAnchors(raw, sourceUrl, record.listedUrl, record.title).length > 0);
  check(matches.length === 1, 'exact dated issuer row is missing or ambiguous');
  const selected = record.linkField ? field(matches[0], record.linkField) : matches[0];
  check(links(selected, sourceUrl).filter(link => link.url === record.listedUrl
    && link.title === norm(record.title)).length === 1, 'exact individual publication anchor is missing or duplicated');
  const metadata = field(matches[0], record.publicationField), text = plain(metadata);
  const values = [...text.matchAll(/(20\d{2})[年/.-]\s*(\d{1,2})[月/.-]\s*(\d{1,2})日?/g)]
    .map(m => date(`${m[1]}-${m[2].padStart(2, '0')}-${m[3].padStart(2, '0')}`));
  const datetimes = [...metadata.matchAll(/<time\b[^>]*datetime=["']([^"']+)["']/gi)].map(m => m[1]);
  check(!/(?:\b(?:[01]?\d|2[0-3]):[0-5]\d\b|(?:[01]?\d|2[0-3])時(?:[0-5]?\d分)?)/.test(text)
    && datetimes.every(value => /^20\d{2}-\d{2}-\d{2}$/.test(value)),
    'a known publication clock must be preserved, never downgraded to date-only');
  const dates = [...new Set([...values, ...datetimes.map(date)])];
  check(dates.length === 1, 'individual publication date is missing or ambiguous');
  return { publicationDate: dates[0], title: norm(record.title), listedUrl: record.listedUrl, publicationFieldEvidence: text };
}

const integratedTitle = value => /統合報告書/.test(norm(value));
const activeHtml = body => String(body).replace(/<!--[\s\S]*?-->/g, '');
const scriptUrls = (body, base) => [...activeHtml(body).matchAll(/<script\b[^>]*\bsrc=["']([^"']+)["']/gi)]
  .map(match => https(new URL(match[1].replace(/&amp;/g, '&'), base).href).href);
const noComments = value => String(value).replace(/("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')|\/\*[\s\S]*?\*\/|\/\/[^\r\n]*/g,
  (whole, quoted) => quoted || '');

// Interpret only the provider's literal configuration and JSONP data. Never
// evaluate downloaded scripts or accept a model's asserted issuer/clock flag.
export function verifyIrpocketIssuerChain({ issuerHtml, issuerUrl, loaderBody, loaderUrl,
  configBody, configUrl, feedUrl, symbolCode, symbolName }) {
  check(/^[0-9A-Z]{4}$/.test(symbolCode) && norm(symbolName)
    && plain(issuerHtml).includes(norm(symbolName)), 'official page does not identify the owned issuer');
  const feed = https(feedUrl), loader = https(loaderUrl), config = https(configUrl);
  check(feed.hostname === 'xml.irpocket.com' && !feed.search
    && loader.hostname === 'irpocket.com' && !loader.search && config.hostname === 'irpocket.com' && !config.search,
    'unsupported issuer publication provider');
  const prefix = '/' + symbolCode + '/irpocket/';
  const loaders = scriptUrls(issuerHtml, issuerUrl).filter(url => {
    const parsed = new URL(url); return parsed.hostname === 'irpocket.com'
      && parsed.pathname.startsWith(prefix) && /^loader[\w.-]*\.js$/.test(parsed.pathname.slice(prefix.length));
  });
  check(loaders.length === 1 && loaders[0] === loaderUrl, 'official issuer page must reference the exact unique loader');
  const configs = scriptUrls(noComments(loaderBody), loaderUrl).filter(url => {
    const parsed = new URL(url); return parsed.hostname === 'irpocket.com'
      && parsed.pathname.startsWith(prefix) && /^config[\w.-]*\.js$/.test(parsed.pathname.slice(prefix.length));
  });
  check(configs.length === 1 && configs[0] === configUrl, 'issuer loader must reference the exact unique configuration');
  const literal = noComments(configBody);
  check(/\bvar\s+irpocket\s*=\s*\{/.test(literal), 'unsupported provider configuration syntax');
  const codes = [...literal.matchAll(/(?:^|\n)\s*code\s*:\s*['"]([^'"]+)['"]\s*,?/g)].map(match => match[1]);
  const bases = [...literal.matchAll(/(?:^|\n)\s*base\s*:\s*['"]([^'"]+)['"]\s*,?/g)].map(match => match[1]);
  check(codes.length === 1 && codes[0] === symbolCode && bases.length === 1
    && https(new URL(bases[0], issuerUrl).href).href === 'https://xml.irpocket.com/',
    'provider configuration issuer or feed origin differs');
  const rules = [...literal.matchAll(/(?:^|\n)\s*['"]([\w-]+)['"]\s*:\s*\[\s*['"]([\w-]+)['"]\s*,\s*['"]release['"]/g)]
    .filter(match => 'https://xml.irpocket.com/' + symbolCode + '/JS/' + match[2] + '.js' === feedUrl);
  check(rules.length === 1 && [...activeHtml(issuerHtml).matchAll(/\bid\s*=\s*['"]([^'"]+)['"]/g)]
    .filter(match => match[1] === rules[0][1]).length === 1,
    'exact publication feed rule must have one matching official-page element');
  return { symbolCode, feedUrl, ruleId: rules[0][1], sourceTimeZone: 'Asia/Tokyo',
    timeZoneBasis: 'JAPANESE_ISSUER_IRPOCKET_PUBLISHED_FIELD' };
}

export function individualIrpocketPublication(body, sourceUrl, record, documentUrl, documentTitle) {
  https(sourceUrl); https(documentUrl);
  const wrapper = noComments(body).trim().match(/^(?:window\.ir20handler|irpocket\.handlerRelease)\s*\(([\s\S]*)\)\s*;?$/);
  check(wrapper && record && typeof record.id === 'string' && record.id
    && record.field === 'published' && record.documentField === 'content'
    && typeof record.title === 'string' && typeof record.anchorText === 'string'
    && integratedTitle(documentTitle), 'an exact integrated-report publication record is required');
  const parsed = JSON.parse(wrapper[1]);
  check(Array.isArray(parsed.item) && parsed.item.length <= 10000, 'unsupported or unbounded publication records');
  const records = parsed.item.filter(item => item.id === record.id);
  check(records.length === 1 && norm(records[0].title) === norm(record.title)
    && records[0].published === record.value && typeof records[0].content === 'string',
    'individual publication record is missing, duplicated or differs');
  const value = records[0].published;
  check(/^20\d{2}-\d{2}-\d{2} [0-2]\d:[0-5]\d:[0-5]\d$/.test(value), 'official publication clock is missing');
  const publicationAt = value.replace(' ', 'T') + '+09:00'; instant(publicationAt);
  const anchors = links(records[0].content, sourceUrl).filter(link => link.url === documentUrl
    && link.title === norm(record.anchorText));
  check(anchors.length === 1 && norm(record.anchorText).replace(/^[▶►▸]+\s*/u, '') === norm(documentTitle),
    'publication record must link the exact titled original PDF');
  return { publicationDate: value.slice(0, 10), publicationAt, sourcePublishedValue: value,
    sourceTimeZone: 'Asia/Tokyo', timeZoneBasis: 'JAPANESE_ISSUER_IRPOCKET_PUBLISHED_FIELD',
    title: norm(documentTitle), listedUrl: documentUrl, publicationFieldEvidence: value, recordId: record.id };
}

function clockedLabel(publication, title, label) {
  const jst = new Date(instant(publication) + 9 * 3600 * 1000).toISOString();
  const prefix = jst.slice(0, 10) + ' ' + norm(title) + '(' + jst.slice(11, 16);
  return norm(label) === prefix + ')' || norm(label) === prefix + ' JST)';
}

export function loadIssuerDateEvidence({ file, sha256, privateWorkspace, reports, state, now = () => Date.now() }) {
  check(hex(sha256) && path.isAbsolute(privateWorkspace), 'host path/SHA and private workspace are required');
  const workspace = fs.realpathSync(privateWorkspace), artifacts = new Map();
  const read = (file, expected, maximum) => {
    check(hex(expected), 'every original must have an exact SHA256');
    const raw = bytes(file, maximum, workspace);
    check(hash(raw) === expected, 'original bytes differ from the host-reviewed SHA256');
    artifacts.set(file, { sha256: expected, maximum });
    return raw;
  };
  const raw = read(file, sha256, 1024 * 1024), proof = JSON.parse(raw.toString('utf8').replace(/^\uFEFF/, ''));
  check(proof.schema === 'PREMIUM_INDIVIDUAL_ISSUER_DATE_EVIDENCE_V1' && proof.synthetic === false
    && proof.platform_signature_claimed === false && typeof proof.claimId === 'string' && proof.claimId,
    'unsupported host evidence/provenance');
  const recordedAt = instant(proof.recordedAt);
  const assertAge = () => check(now() >= recordedAt && now() - recordedAt <= MAX_AGE, 'host review is future-dated or older than one day');
  assertAge();
  check(Array.isArray(reports) && reports.length && Array.isArray(proof.alerts) && proof.alerts.length,
    'an exact owned batch is required');
  const owned = new Map(reports.map(report => [report.alertId, report])), documents = new Map(), originals = [], seen = new Set();
  const freshlyVerified = new Set();
  check(owned.size === reports.length, 'duplicate report identity');
  for (const alert of proof.alerts) {
    const report = owned.get(alert.alertId), claim = state?.claims?.[alert.alertId];
    check(report && claim?.claimId === proof.claimId && !state.posted?.[alert.alertId] && !seen.has(alert.alertId)
      && /^[0-9A-Z]{4}$/.test(alert.symbolCode) && report.symbolCode === alert.symbolCode && claim.symbolCode === alert.symbolCode
      && (claim.analysisCutoff ? report.analysisCutoff === claim.analysisCutoff && alert.analysisCutoff === claim.analysisCutoff
        : alert.analysisCutoff === proof.recordedAt),
      'claim, alert, issuer or immutable analysis cutoff differs');
    const cutoff = instant(alert.analysisCutoff);
    check(cutoff <= now() && (!claim.claimedAt || instant(claim.claimedAt) <= cutoff), 'analysis cutoff is future-dated or predates ownership');
    const cutoffDay = new Date(cutoff + 9 * 3600 * 1000).toISOString().slice(0, 10);
    seen.add(alert.alertId);
    check(Array.isArray(alert.sources) && alert.sources.length > 0 && alert.sources.length <= 64, 'bounded individual sources are required');
    const rendered = report.fields?.find(f => f.name === '開示リンク')?.value || '';
    const labels = [...String(rendered).matchAll(/\[([^\]\n]+)\]\((https:\/\/[^)]+)\)/g)];
    for (const source of alert.sources) {
      const url = https(source.url), origin = https(source.sourceUrl);
      const clocked = source.format === 'irpocket-release-jst-v1';
      check(source.kind === 'issuer-file' && (clocked ? source.publicationTimeKnown === true
        : source.format === 'issuer-ir-record-v1' && source.publicationTimeKnown === false)
        && source.readComplete === true && Number.isSafeInteger(source.pagesRead) && source.pagesRead > 0
        && source.pagesRead === source.totalPages && typeof source.issuerIdentityMarker === 'string' && source.issuerIdentityMarker.trim(),
        'individual issuer original must be fully reviewed with its actual publication precision');
      const publicationDate = date(source.publicationDate);
      check(labels.some(m => m[2] === source.url && norm(m[1]) === norm(source.label)), 'individual label or URL differs');
      const metadata = report.disclosures?.filter(item => item.url === source.url) || [];
      check(metadata.length === 1 && metadata[0].contentReviewed === true, 'reviewed individual disclosure differs');
      if (clocked) {
        const published = instant(source.publicationAt);
        check(source.sourceTimeZone === 'Asia/Tokyo' && source.issuerIdentityMarker === norm(claim.symbolName)
          && integratedTitle(metadata[0].title) && metadata[0].publishedAtPrecision !== 'date_only'
          && instant(metadata[0].publishedAt) === published && metadata[0].contentSha256 === source.documentSha256
          && metadata[0].reviewedPageCount === source.totalPages && metadata[0].totalPageCount === source.totalPages && published <= cutoff
          && cutoff - published <= 45 * 86400000 && clockedLabel(source.publicationAt, metadata[0].title, source.label),
          'current integrated original clock, title, read pages, hash or cutoff differs');
      } else {
        check(publicationDate < cutoffDay && norm(source.label).startsWith(publicationDate + ' ')
          && /^20\d{2}-\d{2}-\d{2} .+\(時刻記載なし\)$/.test(norm(source.label))
          && metadata[0].publishedAt === publicationDate && metadata[0].publishedAtPrecision === 'date_only',
          'date-only metadata or exact prior-day label differs');
      }
      const body = read(source.sourcePath, source.sourceSha256, 4 * 1024 * 1024).toString('utf8');
      if (source.issuerIdentityProfile) {
        const profile = source.issuerIdentityProfile;
        check(!clocked && source.issuerIdentityMarker === norm(claim.symbolName),
          'linked profile must preserve the owned date-only issuer identity');
        verifyIssuerProfileIdentity({ sourceBody: body, sourceUrl: source.sourceUrl, documentUrl: source.url,
          profileBody: read(profile.sourcePath, profile.sourceSha256, 4 * 1024 * 1024).toString('utf8'),
          profileUrl: profile.url, formalName: profile.formalName, symbolName: claim.symbolName });
      } else check(body.includes(source.issuerIdentityMarker), 'official issuer identity marker is missing');
      if (clocked) check(https(source.issuerUrl).origin === url.origin,
        'the integrated PDF must remain on its linked official issuer origin');
      if (clocked) verifyIrpocketIssuerChain({
        issuerHtml: read(source.issuerPath, source.issuerSha256, 4 * 1024 * 1024).toString('utf8'), issuerUrl: source.issuerUrl,
        loaderBody: read(source.loaderPath, source.loaderSha256, 1024 * 1024).toString('utf8'), loaderUrl: source.loaderUrl,
        configBody: read(source.configPath, source.configSha256, 1024 * 1024).toString('utf8'), configUrl: source.configUrl,
        feedUrl: source.sourceUrl, symbolCode: alert.symbolCode, symbolName: claim.symbolName,
      });
      const publication = clocked ? individualIrpocketPublication(body, source.sourceUrl, source.record, source.url, metadata[0].title)
        : individualIssuerPublication(body, source.sourceUrl, source.record);
      check(publication.publicationDate === publicationDate, 'official publication day differs');
      if (clocked) check(instant(publication.publicationAt) === instant(source.publicationAt), 'official publication clock differs');
      if (publication.listedUrl !== source.url) {
        const listing = source.documentListing;
        check(listing && https(publication.listedUrl).origin === origin.origin && listing.sourceUrl === publication.listedUrl,
          'individual row must link the exact reviewed document listing');
        libraryAnchor(read(listing.sourcePath, listing.sourceSha256, 4 * 1024 * 1024).toString('utf8'), listing, url.href);
      }
      const original = read(source.documentPath, source.documentSha256, 16 * 1024 * 1024);
      check(original.subarray(0, 5).toString() === '%PDF-', 'individual source is not original PDF bytes');
      const key = alert.alertId + '\n' + source.url;
      check(!documents.has(key), 'duplicate individual source');
      const dateOnlyIntegrated = !clocked && integratedTitle(metadata[0].title)
        && origin.origin === url.origin
        && metadata[0].contentSha256 === source.documentSha256
        && metadata[0].reviewedPageCount === source.totalPages
        && metadata[0].totalPageCount === source.totalPages
        && norm(source.label) === publicationDate + ' ' + norm(metadata[0].title) + '(時刻記載なし)'
        && norm(source.documentListing?.title || source.record.title).replace(/^[▶►▸]+\s*/u, '') === norm(metadata[0].title)
        && publicationDate >= new Date(cutoff + 9 * 3600000 - 45 * 86400000).toISOString().slice(0, 10);
      documents.set(key, { alertId: alert.alertId, symbolCode: alert.symbolCode, analysisCutoff: alert.analysisCutoff,
        cutoffSource: claim.analysisCutoff ? 'IMMUTABLE_CLAIM' : 'HOST_RESOLUTION_OBSERVATION',
        url: source.url, label: norm(source.label), documentSha256: source.documentSha256, publication,
        integratedOriginal: clocked || dateOnlyIntegrated,
        verificationMethod: source.verificationMethod || 'EXPLICIT_HOST_INDIVIDUAL_ORIGINAL_REVIEW',
        contentReviewBasis: source.contentReviewBasis || 'EXPLICIT_HOST_REVIEW_PACKET' });
      originals.push({ source, alert });
    }
  }
  const assertUnchanged = () => {
    assertAge();
    for (const [file, item] of artifacts) check(hash(bytes(file, item.maximum, workspace)) === item.sha256, 'reviewed evidence changed during validation');
  };
  const evidence = Object.freeze({ schema: proof.schema, path: path.resolve(file), sha256, claimId: proof.claimId, documents: [...documents.values()] });
  const freshObservations = [];
  return { fingerprint: evidence, assertUnchanged, freshObservations,
    async reverify({ fetchImpl = fetch, cache = new Map() } = {}) {
      assertUnchanged();
      freshlyVerified.clear();
      const failures = [];
      for (const { source, alert } of originals) {
        try {
          const body = (await freshOriginal(source.sourceUrl, 4 * 1024 * 1024, fetchImpl, cache)).toString('utf8');
          const clocked = source.format === 'irpocket-release-jst-v1';
          let chainObservation = null;
          let profileObservation = null;
          if (source.issuerIdentityProfile) {
            const profile = source.issuerIdentityProfile;
            check(!clocked && source.issuerIdentityMarker === norm(state.claims[alert.alertId].symbolName),
              'fresh linked profile must retain the owned date-only issuer identity');
            const original = await freshOriginal(profile.url, 4 * 1024 * 1024, fetchImpl, cache);
            // The reviewed local artifact stays byte-pinned. A live company page may
            // change asset cache keys while still proving the exact owned name.
            // Revalidate that name and its issuer link against the fresh page.
            const identity = verifyIssuerProfileIdentity({ sourceBody: body, sourceUrl: source.sourceUrl,
              documentUrl: source.url, profileBody: original.toString('utf8'), profileUrl: profile.url,
              formalName: profile.formalName, symbolName: state.claims[alert.alertId].symbolName });
            profileObservation = { ...identity, sourceSha256: hash(original), reviewedSourceSha256: profile.sourceSha256 };
          } else check(body.includes(source.issuerIdentityMarker), 'fresh official issuer identity differs');
          if (clocked) {
            const issuer = await freshOriginal(source.issuerUrl, 4 * 1024 * 1024, fetchImpl, cache);
            const loader = await freshOriginal(source.loaderUrl, 1024 * 1024, fetchImpl, cache);
            const config = await freshOriginal(source.configUrl, 1024 * 1024, fetchImpl, cache);
            const chain = verifyIrpocketIssuerChain({ issuerHtml: issuer.toString('utf8'), issuerUrl: source.issuerUrl,
              loaderBody: loader.toString('utf8'), loaderUrl: source.loaderUrl,
              configBody: config.toString('utf8'), configUrl: source.configUrl,
              feedUrl: source.sourceUrl, symbolCode: alert.symbolCode, symbolName: state.claims[alert.alertId].symbolName });
            chainObservation = { ...chain, issuerUrl: source.issuerUrl, issuerSha256: hash(issuer),
              loaderUrl: source.loaderUrl, loaderSha256: hash(loader), configUrl: source.configUrl, configSha256: hash(config) };
          }
          const documentTitle = reports.find(report => report.alertId === alert.alertId).disclosures.find(item => item.url === source.url).title;
          const publication = clocked ? individualIrpocketPublication(body, source.sourceUrl, source.record, source.url, documentTitle)
            : individualIssuerPublication(body, source.sourceUrl, source.record);
          check(publication.publicationDate === source.publicationDate, 'fresh individual publication date differs');
          if (clocked) check(instant(publication.publicationAt) === instant(source.publicationAt), 'fresh official publication clock differs');
          if (source.documentListing) libraryAnchor((await freshOriginal(source.documentListing.sourceUrl,
            4 * 1024 * 1024, fetchImpl, cache)).toString('utf8'), source.documentListing, source.url);
          const pdf = await freshOriginal(source.url, 16 * 1024 * 1024, fetchImpl, cache);
          check(pdf.subarray(0, 5).toString() === '%PDF-' && hash(pdf) === source.documentSha256,
            'fresh original PDF differs from the individually read and pinned original');
          freshlyVerified.add(alert.alertId + '\n' + source.url);
          freshObservations.push({ alertId: alert.alertId, url: source.url, sourceUrl: source.sourceUrl,
            observedAt: new Date(now()).toISOString(), publicationDate: source.publicationDate,
            ...(clocked ? { publicationAt: publication.publicationAt, sourcePublishedValue: publication.sourcePublishedValue,
              sourceTimeZone: publication.sourceTimeZone, timeZoneBasis: publication.timeZoneBasis, issuerChain: chainObservation } : {}),
            sourceHtmlSha256: hash(Buffer.from(body)), documentSha256: hash(pdf),
            ...(profileObservation ? { issuerIdentityProfile: profileObservation } : {}),
            verificationMethod: 'FRESH_ISSUER_ROW_ANCHOR_AND_ORIGINAL_HASH' });
        } catch (error) {
          failures.push({ alertId: alert.alertId, symbolCode: alert.symbolCode,
            issues: [{ rule: 'freshIndividualIssuerPublication', message: error.message, url: source.url }] });
        }
      }
      if (failures.length) {
        const error = new Error('fresh individual issuer original verification requires targeted repair');
        error.repairTargets = failures; throw error;
      }
      assertUnchanged(); return freshObservations;
    },
    allows(report, label, url) {
      const item = documents.get(report.alertId + '\n' + url);
      return Boolean(item && item.symbolCode === report.symbolCode
        && (item.cutoffSource !== 'IMMUTABLE_CLAIM' || item.analysisCutoff === report.analysisCutoff) && item.label === norm(label));
    },
    allowsCurrentIntegrated(report, label, url) {
      const key = report.alertId + '\n' + url, item = documents.get(key);
      return Boolean(item?.integratedOriginal && freshlyVerified.has(key) && item.symbolCode === report.symbolCode
        && (item.cutoffSource !== 'IMMUTABLE_CLAIM' || item.analysisCutoff === report.analysisCutoff) && item.label === norm(label));
    } };
}

// The model supplies only a locator into the already-read individual source.
// This host operation independently retrieves and parses the original bytes;
// neither a report's "verified" flag nor its claimed hash grants an exception.
export async function resolveIssuerDateEvidence({ reports, state, privateWorkspace, outputDirectory,
  skipVerified = () => false, fetchImpl = fetch, now = () => Date.now() }) {
  const needs = report => state.posted?.[report.alertId] ? [] : [...String(report.fields?.find(f => f.name === '開示リンク')?.value || '')
    .matchAll(/\[([^\]\n]+)\]\((https:\/\/[^)]+)\)/g)]
    .filter(m => integratedTitle(m[1]) || (/\(時刻記載なし\)$/.test(norm(m[1])) && !skipVerified(report, m[1], m[2])));
  if (!reports.some(report => needs(report).length)) return null;
  const workspace = fs.realpathSync(privateWorkspace), output = path.resolve(outputDirectory);
  check(path.isAbsolute(outputDirectory) && output !== workspace && !output.startsWith(workspace + path.sep),
    'resolver output must be host-owned outside the private report workspace');
  fs.mkdirSync(output, { recursive: true });
  check(fs.realpathSync(output) === output && !fs.lstatSync(output).isSymbolicLink(), 'resolver output must be a real local directory');
  const run = path.join(output, randomUUID()); fs.mkdirSync(run, { mode: 0o700 });
  const observed = new Date(now()).toISOString(), cache = new Map(), alerts = [], repairTargets = [];
  const retrieve = async (url, maximum) => {
    const raw = await freshOriginal(url, maximum, fetchImpl, cache);
    const sha256 = hash(raw), file = path.join(run, sha256 + '.original');
    if (!fs.existsSync(file)) fs.writeFileSync(file, raw, { flag: 'wx', mode: 0o600 });
    return { raw, path: file, sha256 };
  };
  for (const report of reports) {
    const claim = state?.claims?.[report.alertId], sources = [];
    const selected = needs(report);
    for (const [, label, url] of selected) {
      try {
        check(claim?.claimId && claim.symbolCode === report.symbolCode && claim.symbolName,
          'individual date resolver requires the owned issuer identity');
        check(!claim.analysisCutoff || claim.analysisCutoff === report.analysisCutoff,
          'report.analysisCutoff must equal the immutable host ledger cutoff: ' + claim.analysisCutoff);
        const candidates = report.disclosures?.filter(item => item.url === url) || [];
        check(candidates.length === 1, 'individual disclosure metadata is missing or duplicated');
        const disclosure = candidates[0];
        const clocked = integratedTitle(disclosure.title) && !/\(時刻記載なし\)$/.test(norm(label));
        check(disclosure.contentReviewed === true
          && Number.isSafeInteger(disclosure.reviewedPageCount) && disclosure.reviewedPageCount > 0,
          'retain the individually read PDF with its real publication precision and reviewedPageCount');
        if (clocked) {
          instant(disclosure.publishedAt);
          check(disclosure.publishedAtPrecision !== 'date_only' && integratedTitle(label)
            && Number.isSafeInteger(disclosure.totalPageCount) && disclosure.totalPageCount === disclosure.reviewedPageCount,
            'the timestamped integrated original must preserve its known clock and complete actual page review');
        } else {
          check(disclosure.publishedAtPrecision === 'date_only', 'retain date_only precision for the individual untimed original');
          date(disclosure.publishedAt);
        }
        const record = disclosure.publicationRecord;
        check(disclosure.publicationSourceUrl && record, 'individual publicationSourceUrl and publicationRecord locator are required');
        const source = await retrieve(disclosure.publicationSourceUrl, 4 * 1024 * 1024);
        const issuerIdentityMarker = norm(claim.symbolName);
        let issuerIdentityProfile = null;
        if (disclosure.issuerIdentityProfile) {
          const locator = disclosure.issuerIdentityProfile;
          check(!clocked, 'linked issuer profiles are only supported for individually dated HTML records');
          check(https(locator.url).origin === https(disclosure.publicationSourceUrl).origin
            && https(url).origin === https(disclosure.publicationSourceUrl).origin,
            'issuer profile and original must remain on the exact official source origin');
          const original = await retrieve(locator.url, 4 * 1024 * 1024);
          verifyIssuerProfileIdentity({ sourceBody: source.raw.toString('utf8'), sourceUrl: disclosure.publicationSourceUrl,
            documentUrl: url, profileBody: original.raw.toString('utf8'), profileUrl: locator.url,
            formalName: locator.formalName, symbolName: claim.symbolName });
          issuerIdentityProfile = { url: locator.url, formalName: norm(locator.formalName),
            sourcePath: original.path, sourceSha256: original.sha256 };
        } else check(plain(source.raw.toString('utf8')).includes(issuerIdentityMarker), 'retrieved official source does not identify the owned issuer');
        const original = await retrieve(url, 16 * 1024 * 1024);
        check(original.raw.subarray(0, 5).toString() === '%PDF-' && hex(disclosure.contentSha256)
          && original.sha256 === disclosure.contentSha256, 'retrieved PDF differs from the individually read original hash');
        const entry = { kind: 'issuer-file', format: clocked ? 'irpocket-release-jst-v1' : 'issuer-ir-record-v1', url, label,
          publicationDate: clocked ? new Date(instant(disclosure.publishedAt) + 9 * 3600000).toISOString().slice(0, 10) : disclosure.publishedAt,
          publicationTimeKnown: clocked,
          sourceUrl: disclosure.publicationSourceUrl, sourcePath: source.path, sourceSha256: source.sha256,
          issuerIdentityMarker, record, documentPath: original.path, documentSha256: original.sha256,
          readComplete: true, pagesRead: disclosure.reviewedPageCount, totalPages: disclosure.reviewedPageCount,
          verificationMethod: 'HOST_INDEPENDENT_ISSUER_ROW_AND_ORIGINAL_HASH',
          contentReviewBasis: 'RETAINED_REPORT_CONTENT_REVIEW_WITH_MATCHED_ORIGINAL_HASH' };
        if (issuerIdentityProfile) entry.issuerIdentityProfile = issuerIdentityProfile;
        if (clocked) {
          const issuerUrls = [...new Set([disclosure.publicationIssuerUrl || report.sourceChecks?.find(item => item.role === 'official_ir' && item.checked === true)?.url].filter(Boolean))];
          check(issuerUrls.length === 1, 'the owned official issuer publication page is required');
          const issuer = await retrieve(issuerUrls[0], 4 * 1024 * 1024);
          const providerPrefix = '/' + report.symbolCode + '/irpocket/';
          const loaders = scriptUrls(issuer.raw.toString('utf8'), issuerUrls[0]).filter(value => {
            const parsed = new URL(value); return parsed.hostname === 'irpocket.com'
              && parsed.pathname.startsWith(providerPrefix) && /^loader[\w.-]*\.js$/.test(parsed.pathname.slice(providerPrefix.length));
          });
          check(loaders.length === 1, 'one issuer-linked publication loader is required');
          const loader = await retrieve(loaders[0], 1024 * 1024);
          const configs = scriptUrls(noComments(loader.raw.toString('utf8')), loaders[0]).filter(value => {
            const parsed = new URL(value); return parsed.hostname === 'irpocket.com'
              && parsed.pathname.startsWith(providerPrefix) && /^config[\w.-]*\.js$/.test(parsed.pathname.slice(providerPrefix.length));
          });
          check(configs.length === 1, 'one issuer-linked publication configuration is required');
          const config = await retrieve(configs[0], 1024 * 1024);
          verifyIrpocketIssuerChain({ issuerHtml: issuer.raw.toString('utf8'), issuerUrl: issuerUrls[0],
            loaderBody: loader.raw.toString('utf8'), loaderUrl: loaders[0], configBody: config.raw.toString('utf8'), configUrl: configs[0],
            feedUrl: disclosure.publicationSourceUrl, symbolCode: report.symbolCode, symbolName: claim.symbolName });
          const publication = individualIrpocketPublication(source.raw.toString('utf8'), disclosure.publicationSourceUrl, record, url, disclosure.title);
          check(instant(publication.publicationAt) === instant(disclosure.publishedAt), 'official individual publication clock differs from the retained report');
          Object.assign(entry, { publicationAt: publication.publicationAt, sourceTimeZone: publication.sourceTimeZone,
            issuerUrl: issuerUrls[0], issuerPath: issuer.path, issuerSha256: issuer.sha256,
            loaderUrl: loaders[0], loaderPath: loader.path, loaderSha256: loader.sha256,
            configUrl: configs[0], configPath: config.path, configSha256: config.sha256 });
        } else if (record.listedUrl !== url) {
          const locator = disclosure.documentListing;
          check(locator && locator.sourceUrl === record.listedUrl, 'individual document library locator is required');
          const library = await retrieve(locator.sourceUrl, 4 * 1024 * 1024);
          entry.documentListing = { ...locator, sourcePath: library.path, sourceSha256: library.sha256,
            identityMarker: issuerIdentityMarker };
        }
        sources.push(entry);
      } catch (error) {
        repairTargets.push({ alertId: report.alertId, symbolCode: report.symbolCode,
          issues: [{ rule: 'individualIssuerPublicationDate', message: error.message, url }] });
      }
    }
    if (sources.length) {
      const alert = { alertId: report.alertId, symbolCode: report.symbolCode, analysisCutoff: claim.analysisCutoff || observed, sources };
      const individual = { schema: 'PREMIUM_INDIVIDUAL_ISSUER_DATE_EVIDENCE_V1', claimId: claim.claimId,
        recordedAt: observed, synthetic: false, platform_signature_claimed: false, alerts: [alert] };
      const file = path.join(run, hash(Buffer.from(report.alertId)) + '.json');
      fs.writeFileSync(file, JSON.stringify(individual) + '\n', { flag: 'wx', mode: 0o600 });
      try {
        loadIssuerDateEvidence({ file, sha256: hash(fs.readFileSync(file)), privateWorkspace, reports: [report], state, now });
        alerts.push(alert);
      } catch (error) {
        repairTargets.push({ alertId: report.alertId, symbolCode: report.symbolCode,
          issues: [{ rule: 'individualIssuerPublicationDate', message: error.message }] });
      }
    }
  }
  if (repairTargets.length) {
    const error = new Error('individual issuer publication verification requires targeted repair');
    error.repairTargets = repairTargets; throw error;
  }
  if (!alerts.length) return null;
  const claimIds = new Set(alerts.map(alert => state.claims[alert.alertId].claimId));
  check(claimIds.size === 1, 'individual date evidence cannot span different owners');
  const proof = { schema: 'PREMIUM_INDIVIDUAL_ISSUER_DATE_EVIDENCE_V1', claimId: [...claimIds][0],
    recordedAt: observed, synthetic: false, platform_signature_claimed: false, alerts };
  const file = path.join(run, 'issuer-date-evidence.json');
  fs.writeFileSync(file, JSON.stringify(proof, null, 2) + '\n', { flag: 'wx', mode: 0o600 });
  const sha256 = hash(fs.readFileSync(file));
  // Reuse exactly the same strict loader as the full CLI before exposing a pin.
  const verified = loadIssuerDateEvidence({ file, sha256, privateWorkspace, reports, state, now });
  return { path: file, sha256, ...verified };
}
