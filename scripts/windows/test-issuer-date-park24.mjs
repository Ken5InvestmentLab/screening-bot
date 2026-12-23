import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { loadIssuerDateEvidence, resolveIssuerDateEvidence } from './cloud-premium-references/issuer-date-evidence.mjs';

// Synthetic fixtures only; every GET must be in this in-memory allowlist.
const origin = 'https://www.park24.co.jp', listing = origin + '/news/';
const article = origin + '/news/2026/12/20261217-1.html';
const title = '試験用の重要なお知らせ', day = '2026-12-17';
const label = day + ' ' + title + '(時刻記載なし)';
const hash = value => createHash('sha256').update(value).digest('hex');
const row = '<li><a href="/news/2026/12/20261217-1.html"><div class="mod-news-list_item">'
  + '<div class="mod-news-list_head"><div class="mod-news-list_head_inner"><p class="date">2026年12月17日</p>'
  + '<span class="mod-category theme-info"><span class="mod-category_inner">お知らせ</span></span></div></div>'
  + '<div class="mod-news-list_body"><p>' + title + '</p></div></div></a></li>';
function fixture(t) {
  const root = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'issuer-park24-')));
  t.after(() => { assert(path.basename(root).startsWith('issuer-park24-')); fs.rmSync(root, { recursive: true }); });
  const privateWorkspace = path.join(root, 'private'); fs.mkdirSync(privateWorkspace);
  const files = { [listing]: '<title>ニュースリリース｜パーク２４株式会社</title><ul>' + row + '</ul>',
    [article]: '<title>' + title + '｜パーク２４株式会社</title>'
      + '<h1 class="header_logo" itemscope="itemscope"><a href="/">パーク２４株式会社</a></h1>'
      + '<div class="mod-section-title"><h2>' + title + '</h2></div>'
      + '<p class="align-right">2026年12月17日</p><p>重要リスクを含む試験用本文</p>' };
  const item = { url: article, title, publishedAt: day, publishedAtPrecision: 'date_only',
    contentReviewed: true, contentFormat: 'html', contentSha256: hash(files[article]), reviewedPageCount: 1, totalPageCount: 1,
    publicationSourceUrl: listing, publicationSourceSha256: hash(files[listing]),
    publicationRecord: { tag: 'li', publicationField: { tag: 'p', className: 'date' },
      title: '2026年12月17日 お知らせ ' + title, listedUrl: article } };
  const claim = { claimId: 'test', symbolCode: '4666', symbolName: 'パーク２４', analysisCutoff: '2026-12-23T10:30:28.649Z' };
  const report = { ...claim, alertId: 'only', disclosures: [item], fields: [{ name: '開示リンク', value: '[' + label + '](' + article + ')' }] };
  const fetchImpl = async (url, options) => {
    assert.equal(options.method, 'GET'); assert.equal(options.redirect, 'error');
    assert(Object.hasOwn(files, url)); return new Response(files[url]);
  };
  const input = { privateWorkspace, reports: [report], state: { claims: { only: claim }, posted: {} },
    now: () => Date.parse('2026-12-23T11:00:00Z') };
  const resolve = () => resolveIssuerDateEvidence({ ...input, fetchImpl, outputDirectory: path.join(root, 'proof') });
  const load = result => loadIssuerDateEvidence({ ...input, file: result.path, sha256: result.sha256 });
  const rehash = () => { item.contentSha256 = hash(files[article]); item.publicationSourceSha256 = hash(files[listing]); };
  return { files, item, claim, report, resolve, load, fetchImpl, rehash };
}
test('Park24 exact issuer archive and separately read date-only HTML require fresh host proof', async t => {
  const f = fixture(t), proof = f.load(await f.resolve());
  assert.equal(proof.allowsDetail(f.report, label, article), false);
  const observations = await proof.reverify({ fetchImpl: f.fetchImpl });
  assert.equal(observations.length, 1);
  assert.equal(observations[0].publicationDate, day);
  assert.equal(observations[0].publicationTimeKnown, false);
  assert.equal(observations[0].publicationAt, undefined);
  assert(proof.allowsDetail(f.report, label, article));
  assert(proof.allows(f.report, label, article));
  for (const diff of [{ symbolCode: '1234' }, { symbolName: '別会社' }, { alertId: 'other' },
    { analysisCutoff: '2026-12-24T00:00:00Z' }, { disclosures: [] }]) {
    assert.equal(proof.allowsDetail({ ...f.report, ...diff }, label, article), false);
  }
  f.files[article] += 'changed';
  await assert.rejects(proof.reverify({ fetchImpl: f.fetchImpl }), /targeted repair/);
  assert.equal(proof.allowsDetail(f.report, label, article), false);
});
test('Park24 date-only PDFs keep the existing individual-PDF resolver and fresh hash checks', async t => {
  const f = fixture(t), pdf = origin + '/news/pdf/fixture.pdf';
  f.files[pdf] = '%PDF-1.7 synthetic original';
  f.files[listing] = '<title>パーク24</title><li><p class="date">2026年12月17日</p>'
    + '<a href="/news/pdf/fixture.pdf">' + title + '</a></li>';
  Object.assign(f.item, { url: pdf, contentFormat: 'pdf', contentSha256: hash(f.files[pdf]),
    publicationSourceSha256: hash(f.files[listing]), publicationRecord: { tag: 'li',
      publicationField: { tag: 'p', className: 'date' }, title, listedUrl: pdf } });
  f.report.fields[0].value = '[' + label + '](' + pdf + ')';
  const result = await f.resolve();
  assert.equal(JSON.parse(fs.readFileSync(result.path)).alerts[0].sources[0].format, 'issuer-ir-record-v1');
  const proof = f.load(result);
  await proof.reverify({ fetchImpl: f.fetchImpl });
  assert(proof.allows(f.report, label, pdf));
  assert.equal(proof.allowsDetail(f.report, label, pdf), false);
  f.files[pdf] += 'changed';
  await assert.rejects(proof.reverify({ fetchImpl: f.fetchImpl }), /targeted repair/);
});
for (const [reason, edit] of Object.entries({
  'different issuer': f => { f.claim.symbolName = '別会社'; },
  'same-day unknown clock': f => { f.report.analysisCutoff = f.claim.analysisCutoff = '2026-12-17T23:59:00+09:00'; },
  'future publication': f => { f.report.analysisCutoff = f.claim.analysisCutoff = '2026-12-16T23:59:00+09:00'; },
  'cutoff mismatch': f => { f.report.analysisCutoff = '2026-12-24T00:00:00Z'; },
  'wrong source origin': f => { f.item.publicationSourceUrl = 'https://example.com/news/'; },
  'wrong URL locator': f => { f.item.publicationRecord.listedUrl = listing; },
  'invented timestamp': f => { f.item.publishedAtPrecision = 'timestamp'; },
  'incomplete review': f => { f.item.totalPageCount = 2; },
  'no actual review': f => { f.item.contentReviewed = false; },
  'PDF format claim': f => { f.item.contentFormat = 'pdf'; },
  'different listing day': f => { f.files[listing] = f.files[listing].replace('17日', '16日'); },
  'different listing title': f => { f.files[listing] = f.files[listing].replace(title, '別件'); },
  'different listing category': f => { f.files[listing] = f.files[listing].replace('お知らせ', 'IR情報'); },
  'duplicate exact row': f => { f.files[listing] += row; },
  'unaccounted anchor': f => { f.files[listing] += '<a href="' + article + '">別件</a>'; },
  'missing issuer identity': f => { f.files[article] = f.files[article].replaceAll('パーク２４株式会社', '別会社'); },
  'different article day': f => { f.files[article] = f.files[article].replace('17日', '16日'); },
  'different article heading': f => { f.files[article] = f.files[article].replace('<h2>' + title, '<h2>別件'); },
  'empty original body': f => { f.files[article] = f.files[article].replace('重要リスクを含む試験用本文', ''); },
  'new publication clock': f => { f.files[article] += '<time datetime="2026-12-17T12:00:00+09:00">12:00</time>'; },
  'base URL override': f => { f.files[article] += '<base href="https://example.com/">'; },
  'general reference mistaken for disclosure': f => { f.item.url = origin + '/ir/stock/memo.html'; f.report.fields[0].value = '[' + label + '](' + f.item.url + ')'; },
})) test('Park24 rejects ' + reason + ' despite supplied matching hashes', async t => {
  const f = fixture(t); edit(f); f.rehash();
  await assert.rejects(f.resolve(), /targeted repair/);
});
for (const kind of ['article', 'listing']) test('Park24 rejects changed ' + kind + ' pinned bytes', async t => {
  const f = fixture(t); f.files[kind === 'article' ? article : listing] += 'changed';
  await assert.rejects(f.resolve(), /targeted repair/);
});
