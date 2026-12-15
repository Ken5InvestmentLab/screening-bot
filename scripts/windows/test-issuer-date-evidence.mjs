import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { individualIssuerPublication, verifyIssuerProfileIdentity, resolveIssuerDateEvidence,
  loadIssuerDateEvidence } from './cloud-premium-references/issuer-date-evidence.mjs';

// All fixtures below are inert synthetic data with no network or delivery.
// Whole genuine issuer originals were separately checked outside the repository.
const digest = raw => createHash('sha256').update(raw).digest('hex');
const sourceUrl = 'https://issuer.example/ir/';
const pdfUrl = 'https://issuer.example/original.pdf';
const profileUrl = 'https://issuer.example/company/';
const title = '個別開示資料';
const record = { tag: 'li', publicationField: { tag: 'span' }, listedUrl: pdfUrl, title };
const row = `<li><span>2026年12月10日</span><a href="${pdfUrl}">${title}</a></li>`;
const profileBody = '<table><tr><th>社名</th><td>株式会社実在しない試験会社</td></tr></table>';
const name = '実在しない試験会社';
const html = `<ul><li><a href="#menu">無関係なナビ</a></li>${row}</ul><a href="${profileUrl}">会社概要</a>`;
const identity = { sourceBody: html, sourceUrl, documentUrl: pdfUrl, profileBody,
  profileUrl, formalName: '株式会社' + name, symbolName: name };

test('only selected row fields are inspected; selected row remains strict', () => {
  assert.equal(individualIssuerPublication(html, sourceUrl, record).publicationDate, '2026-12-10');
  const linked = `<li><p class="date">2026-12-10</p><div class="file"><a href="${pdfUrl}">${title}</a></div></li>`;
  assert.equal(individualIssuerPublication(`<li>別種の行</li>${linked}`, sourceUrl, { ...record,
    publicationField: { tag: 'p', className: 'date' }, linkField: { tag: 'div', className: 'file' } }).publicationDate,
    '2026-12-10');
  assert.throws(() => individualIssuerPublication(row.replace('</li>', '<a href="#bad">内部リンク</a></li>'),
    sourceUrl, record), /exact public HTTPS/);
  assert.throws(() => individualIssuerPublication(row, sourceUrl, { ...record, linkField: { tag: 'div' } }),
    /field is missing/);
});

test('exact URL title duplicates clocks dates and inert injection remain rejected', () => {
  const bad = [
    [row, { ...record, listedUrl: pdfUrl + '#fragment' }, /exact public HTTPS/],
    [row, { ...record, listedUrl: 'http://issuer.example/original.pdf' }, /exact public HTTPS/],
    [row, { ...record, title: '別の開示' }, /row is missing/],
    [row + row, record, /row is missing or ambiguous/],
    [row.replace('</li>', `<a href="${pdfUrl}">${title}</a></li>`), record, /anchor is missing or duplicated/],
    [row.replace('2026年12月10日', '2026年12月10日 15:30'), record, /known publication clock/],
    [row.replace('2026年12月10日', '2026年12月10日 2026年12月09日'), record, /date is missing or ambiguous/],
    [row.replace('2026年12月10日', '2026年02月30日'), record, /invalid publication calendar/],
    [`<!--${row}-->`, record, /row is missing/],
    [`<script>${row}</script>`, record, /row is missing/],
    [`<template>${row}</template>`, record, /row is missing/],
  ];
  for (const [body, locator, reason] of bad) assert.throws(() => individualIssuerPublication(body, sourceUrl, locator), reason);
});

test('formal identity refuses cross-origin aliases unlinked pages and ambiguous name rows', () => {
  assert.equal(verifyIssuerProfileIdentity(identity).symbolName, name);
  const bad = [
    [{ profileUrl: 'https://other.example/company/' }, /exact official source origin/],
    [{ documentUrl: 'https://other.example/original.pdf' }, /exact official source origin/],
    [{ formalName: '試験略称' }, /without aliases/],
    [{ symbolName: '他社' }, /without aliases/],
    [{ sourceBody: row }, /must link the exact/],
    [{ profileBody: profileBody + profileBody }, /unique official company-name/],
    [{ profileBody: profileBody.replace('社名', '取引先') }, /unique official company-name/],
    [{ profileBody: profileBody.replace(name, '他社') }, /unique official company-name/],
    [{ profileBody: `<!--${profileBody}-->` }, /unique official company-name/],
  ];
  for (const [changes, reason] of bad) assert.throws(() => verifyIssuerProfileIdentity({ ...identity, ...changes }), reason);
});

function fixture(t, withProfile = true) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'issuer-date-defensive-fixture-'));
  const workspace = path.join(root, 'private'); fs.mkdirSync(workspace);
  t.after(() => {
    const relative = path.relative(fs.realpathSync(os.tmpdir()), root);
    assert(!relative.startsWith('..') && !path.isAbsolute(relative) && path.basename(root).startsWith('issuer-date-defensive-fixture-'));
    fs.rmSync(root, { recursive: true });
  });
  const pdf = Buffer.from('%PDF-synthetic-inert-unit-test-only');
  const originalHtml = withProfile ? html : html.replace(row, row + name);
  const originals = new Map([[sourceUrl, Buffer.from(originalHtml)], [profileUrl, Buffer.from(profileBody)], [pdfUrl, pdf]]);
  const calls = [];
  const fetchImpl = async url => {
    calls.push(url); assert(originals.has(url), 'unexpected URL must never reach real fetch');
    return { status: 200, url, body: (async function* () { yield originals.get(url); })() };
  };
  const alertId = 'inert-local-alert', claimId = 'c'.repeat(64), cutoff = '2026-12-11T10:00:00Z';
  const claim = { claimId, symbolCode: '1234', symbolName: name, analysisCutoff: cutoff };
  const report = { alertId, symbolCode: '1234', analysisCutoff: cutoff,
    fields: [{ name: '開示リンク', value: `[2026-12-10 ${title}(時刻記載なし)](${pdfUrl})` }],
    disclosures: [{ title, url: pdfUrl, publishedAt: '2026-12-10', publishedAtPrecision: 'date_only',
      contentReviewed: true, reviewedPageCount: 1, contentSha256: digest(pdf),
      publicationSourceUrl: sourceUrl, publicationRecord: record,
      ...(withProfile ? { issuerIdentityProfile: { url: profileUrl, formalName: '株式会社' + name } } : {}) }] };
  const state = { claims: { [alertId]: claim }, posted: {} };
  const now = () => Date.parse('2026-12-11T11:00:00Z');
  return { root, workspace, report, state, originals, calls, fetchImpl, now,
    options: { reports: [report], state, privateWorkspace: workspace, outputDirectory: path.join(root, 'host'), fetchImpl, now } };
}

test('resolver -> exact host load -> fresh reverify consumes pinned linked profile bytes', async t => {
  const f = fixture(t);
  const result = await resolveIssuerDateEvidence(f.options);
  assert(result); assert.equal(f.state.claims[f.report.alertId].symbolName, name);
  const proof = JSON.parse(fs.readFileSync(result.path));
  assert.equal(proof.alerts[0].sources[0].issuerIdentityProfile.sourceSha256, digest(Buffer.from(profileBody)));
  const loaded = loadIssuerDateEvidence({ file: result.path, sha256: result.sha256, privateWorkspace: f.workspace,
    reports: [f.report], state: f.state, now: f.now });
  await loaded.reverify({ fetchImpl: f.fetchImpl });
  assert.equal(loaded.freshObservations[0].issuerIdentityProfile.symbolName, name);
  assert.equal(f.calls.filter(url => url === profileUrl).length, 2);
});

test('fresh profile asset changes preserve exact identity and both raw hashes', async t => {
  const f = fixture(t); const result = await resolveIssuerDateEvidence(f.options);
  const proof = JSON.parse(fs.readFileSync(result.path));
  const profile = proof.alerts[0].sources[0].issuerIdentityProfile;
  const loaded = loadIssuerDateEvidence({ file: result.path, sha256: result.sha256, privateWorkspace: f.workspace,
    reports: [f.report], state: f.state, now: f.now });
  const changed = Buffer.from(profileBody + '\n<link rel="stylesheet" href="/style.css?=651"><script src="/script.js?=651"></script>');
  f.originals.set(profileUrl, changed);
  await loaded.reverify({ fetchImpl: f.fetchImpl });
  const identity = loaded.freshObservations[0].issuerIdentityProfile;
  assert.equal(identity.symbolName, name);
  assert.equal(identity.formalName, '株式会社' + name);
  assert.equal(identity.reviewedSourceSha256, profile.sourceSha256);
  assert.equal(identity.sourceSha256, digest(changed));
  assert.notEqual(identity.sourceSha256, identity.reviewedSourceSha256);
  loaded.assertUnchanged();
  fs.appendFileSync(profile.sourcePath, 'local mutation');
  assert.throws(loaded.assertUnchanged, /reviewed evidence changed/);
});

test('ordinary direct-name path still verifies without a profile', async t => {
  const f = fixture(t, false); const result = await resolveIssuerDateEvidence(f.options);
  assert(result); assert(!f.calls.includes(profileUrl));
});

test('a transient original GET can recover without another model pass or a partial proof', async t => {
  const f = fixture(t, false);
  let pdfRequests = 0;
  const result = await resolveIssuerDateEvidence({ ...f.options, fetchImpl: async url => {
    if (url === pdfUrl && ++pdfRequests === 1) return new Response('', { status: 503 });
    return f.fetchImpl(url);
  } });
  assert.equal(pdfRequests, 2);
  assert.equal(f.calls.filter(url => url === sourceUrl).length, 1);
  const loaded = loadIssuerDateEvidence({ ...f.options, file: result.path, sha256: result.sha256 });
  const deadline = [];
  const [proof] = await loaded.reverify({ fetchImpl: async (url, opts) => {
    if (url === pdfUrl && deadline.push(opts.signal) === 1) {
      return { status: 200, url, body: (async function* () {
        yield Buffer.from('discard this incomplete response');
        throw new TypeError('terminated', { cause: { code: 'UND_ERR_SOCKET' } });
      })() };
    }
    return f.fetchImpl(url);
  } });
  assert.equal(deadline.length, 2);
  assert.equal(deadline[0], deadline[1]);
  assert.equal(proof.documentSha256, digest(f.originals.get(pdfUrl)));
});

test('resolver retains missing formal identity as a repair target without alias fallback', async t => {
  const f = fixture(t); delete f.report.disclosures[0].issuerIdentityProfile;
  await assert.rejects(resolveIssuerDateEvidence(f.options), error =>
    error.repairTargets?.[0]?.issues.some(issue => /does not identify the owned issuer/.test(issue.message)));
  assert(!f.calls.includes(profileUrl));
});

test('cross-origin locator rejected before fetching the unrelated origin', async t => {
  const f = fixture(t); f.report.disclosures[0].issuerIdentityProfile.url = 'https://other.example/company/';
  await assert.rejects(resolveIssuerDateEvidence(f.options), error =>
    error.repairTargets?.[0]?.issues.some(issue => /exact official source origin/.test(issue.message)));
  assert.deepEqual(f.calls, [sourceUrl]);
});

test('local pinned profile tampering and fresh identity/link/PDF changes all fail', async t => {
  const f = fixture(t); const result = await resolveIssuerDateEvidence(f.options);
  const load = () => loadIssuerDateEvidence({ file: result.path, sha256: result.sha256, privateWorkspace: f.workspace,
    reports: [f.report], state: f.state, now: f.now });
  const loaded = load();
  f.originals.set(profileUrl, Buffer.from(profileBody.replace(name, '別会社')));
  await assert.rejects(loaded.reverify({ fetchImpl: f.fetchImpl }), error =>
    error.repairTargets?.[0]?.issues.some(issue => /unique official company-name/.test(issue.message)));
  f.originals.set(profileUrl, Buffer.from(profileBody));
  f.originals.set(sourceUrl, Buffer.from(row));
  await assert.rejects(loaded.reverify({ fetchImpl: f.fetchImpl }), error =>
    error.repairTargets?.[0]?.issues.some(issue => /must link the exact issuer profile/.test(issue.message)));
  f.originals.set(sourceUrl, Buffer.from(html));
  f.originals.set(pdfUrl, Buffer.from('%PDF-changed'));
  await assert.rejects(loaded.reverify({ fetchImpl: f.fetchImpl }), error =>
    error.repairTargets?.[0]?.issues.some(issue => /fresh original PDF differs/.test(issue.message)));
  const proof = JSON.parse(fs.readFileSync(result.path));
  fs.appendFileSync(proof.alerts[0].sources[0].issuerIdentityProfile.sourcePath, 'changed');
  assert.throws(load, /original bytes differ/);
});
