// All HTML and publication payloads below are generated fixtures. No network,
// external evidence files, production report or actual announcement is read.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { resolveIssuerDateEvidence, loadIssuerDateEvidence } from './cloud-premium-references/issuer-date-evidence.mjs';
import { ISSUER_HTML_FORMAT, ISSUER_ARTICLE_DIGEST_FORMAT, issuerHtmlLocator,
  supportsIssuerHtml, verifyIssuerHtml } from './cloud-premium-references/issuer-html-evidence.mjs';

const sha = value => createHash('sha256').update(value).digest('hex');
const title = '合成の検証資料';
const bodyText = 'これは検証専用の合成本文です。発行元の実資料や第三者の文章は含みません。'.repeat(4);
const cutoff = '2026-12-28T08:58:44.710Z';
const names = { '3001': '片倉工業', '6137': '小池酸素工業', '4075': 'ブレインズテクノロジー', '7191': 'イントラスト' };
const raw = text => Buffer.from(text, 'utf8');
const html = (head, content) => '<html><head>' + head + '</head><body>' + content + '</body></html>';
const canonical = url => '<link rel="canonical" href="' + url.replaceAll('&', '&amp;') + '">';
const meta = (prop, value) => '<meta property="' + prop + '" content="' + value + '">';
const ld = data => '<script type="application/ld+json">' + JSON.stringify(data) + '</script>';
function rss(url, at) {
  return raw('<rss><channel><item><title>' + title + '</title><link>' + url + '</link><pubDate>'
    + new Date(at).toUTCString().replace(' GMT', ' +0000') + '</pubDate></item></channel></rss>');
}
function fixture(code) {
  const claim = { claimId: 'synthetic-isolated-claim', symbolCode: code, symbolName: names[code], analysisCutoff: cutoff };
  const item = { title, contentFormat: 'html', contentReviewed: true, reviewedPageCount: 1, totalPageCount: 1 };
  const report = { alertId: 'synthetic-' + code, symbolCode: code, symbolName: names[code], analysisCutoff: cutoff, disclosures: [item], fields: [] };
  const bodies = {};
  if (code === '3001') {
    item.url = 'https://www.katakura.co.jp/news/2026/004332.html';
    item.publicationSourceUrl = 'https://www.katakura.co.jp/news/';
    item.publishedAt = '2026-11-16'; item.publishedAtPrecision = 'date_only';
    item.publicationRecord = { tag: 'li', title, listedUrl: item.url };
    const row = category => '<li><div><span class="date">2026/11/16</span><span class="category">' + category
      + '</span><a href="2026/004332.html"><span>' + title + '</span></a></div></li>';
    bodies.listing = raw(html('<title>ニュース - 片倉工業株式会社</title>', '<ul>' + row('Topics') + row('') + '</ul>'));
    bodies.document = raw(html('<title>' + title + ' - ニュース - 片倉工業株式会社</title>', '<h2>' + title
      + '</h2><div class="text"><p>2026/11/16</p></div><div class="text section newsbody"><p>' + bodyText + '</p></div>'));
  } else if (code === '6137') {
    item.url = 'https://koike-japan.com/pages/1?detail=1&b_id=206&r_id=535#block206';
    const url = item.url.replace('#block206', '');
    item.publicationSourceUrl = 'https://koike-japan.com/'; item.publishedAt = '2026-12-03'; item.publishedAtPrecision = 'date_only';
    item.publicationRecord = { tag: 'div', id: 'block206-535', title, listedUrl: item.url };
    const article = '<div id="block206-535"><h3 class="record-title"><span>' + title + '</span></h3>'
      + '<div data-switch="date">2026-12-03</div><div class="general"><div>' + bodyText + '</div></div></div>';
    const json = { '@type': 'Article', headline: title, datePublished: item.publishedAt, dateModified: '2026-12-14T10:17:19+09:00',
      url, mainEntityOfPage: { '@id': url }, author: { name: '小池酸素工業株式会社' }, publisher: { name: '小池酸素工業株式会社' } };
    bodies.document = raw(html(canonical(url) + meta('og:url', url) + ld(json), article));
    bodies.listing = raw(html('', '<div role="listitem" id="block206-535"><div data-switch="date"><span></span>2026-12-03</div>'
      + '<a href="' + item.url.replaceAll('&', '&amp;') + '"><span>' + title + '</span></a></div>'));
    item.contentDigestFormat = ISSUER_ARTICLE_DIGEST_FORMAT; item.contentSha256 = sha(article);
    item.retainedPreviousContentSha256 = sha('unavailable historical wrapper, preserved separately');
    item.reviewedHtmlRawSha256 = sha(bodies.document);
  } else if (code === '4075') {
    item.url = 'https://www.brains-tech.co.jp/news/20261225/';
    item.publicationSourceUrl = 'https://www.brains-tech.co.jp/news/'; item.publishedAt = '2026-12-25T11:59:02+09:00';
    item.publicationClockEvidence = { rssUrl: 'https://www.brains-tech.co.jp/feed/' };
    const org = { '@type': 'Organization', '@id': 'https://www.brains-tech.co.jp/#organization', name: 'ブレインズテクノロジー株式会社' };
    const article = { '@type': 'Article', headline: title, datePublished: item.publishedAt, publisher: { '@id': org['@id'] } };
    bodies.document = raw(html(canonical(item.url) + meta('og:url', item.url) + meta('og:title', title)
      + meta('article:published_time', item.publishedAt) + ld({ '@graph': [org, article] }), '<h1>' + title
      + '</h1><section id="news_contents" class="section"><p>' + bodyText + '</p></section>'));
    bodies.listing = raw(html('', '<ul><li><p class="date">2026/12/25</p><a href="/news/20261225/">' + title + '</a><li>別の合成行</ul>'));
    bodies.rss = rss(item.url, item.publishedAt);
  } else if (code === '7191') {
    item.url = 'https://www.entrust-inc.jp/press/2026/2594/';
    item.publicationSourceUrl = 'https://www.entrust-inc.jp/wp-json/wp/v2/press/2594';
    item.publishedAt = '2026-12-24T15:35:01+09:00';
    const rest = { id: 2594, type: 'press', status: 'publish', link: item.url, title: { rendered: title },
      date: '2026-12-24T15:35:01', date_gmt: '2026-12-24T06:35:01', modified: '2026-12-25T12:27:04', modified_gmt: '2026-12-25T03:27:04',
      _links: { self: [{ href: item.publicationSourceUrl }] } };
    bodies.rest = raw(JSON.stringify(rest)); bodies.rss = rss(item.url, item.publishedAt);
    item.publicationClockEvidence = { restUrl: item.publicationSourceUrl, rssUrl: 'https://www.entrust-inc.jp/feed/?post_type=press',
      localDateValue: rest.date, value: rest.date_gmt, restResponseSha256: sha(bodies.rest), rssSha256: sha(bodies.rss) };
    bodies.document = raw(html('<title>' + title + '｜株式会社イントラスト</title>' + canonical(item.url) + meta('og:url', item.url), '<h1>' + title
      + '</h1><p class="c-news-item-date">2026/12/24</p><!-- .p-contents --><div><p>' + bodyText + '</p></div><!-- /.p-contents -->'));
  } else throw new Error('unsupported synthetic fixture');
  item.contentSha256 ??= sha(bodies.document);
  const clock = item.publishedAtPrecision !== 'date_only';
  const stamp = clock ? new Date(Date.parse(item.publishedAt) + 9 * 3600000).toISOString() : null;
  const label = clock ? stamp.slice(0, 10) + ' ' + title + '(' + stamp.slice(11, 16) + ')' : item.publishedAt + ' ' + title + '(時刻記載なし)';
  report.fields = [{ name: '開示リンク', value: '[' + label + '](' + item.url + ')' }];
  const { locations } = issuerHtmlLocator(report, claim, item.url, label);
  const source = { format: ISSUER_HTML_FORMAT, kind: 'issuer-detail', url: item.url, label, locations,
    sourceUrl: locations.listing || locations.rest || locations.document, publicationTimeKnown: clock, documentSha256: sha(bodies.document),
    ...(code === '6137' ? { contentDigestFormat: ISSUER_ARTICLE_DIGEST_FORMAT, reviewedContentSha256: item.contentSha256 } : {}) };
  return { report, claim, source, bodies };
}
const item = x => x.report.disclosures[0];
function rehash(x) { x.source.documentSha256 = sha(x.bodies.document); if (x.report.symbolCode !== '6137') item(x).contentSha256 = x.source.documentSha256; }

for (const code of Object.keys(names)) test('synthetic exact owned HTML ' + code, () => {
  const x = fixture(code), value = verifyIssuerHtml(x);
  assert.equal(value.publicationTimeKnown, x.source.publicationTimeKnown);
  assert.match(value.materialSha256, /^[a-f0-9]{64}$/);
  assert.equal(verifyIssuerHtml({ ...x, expectedMaterialSha256: value.materialSha256 }).materialSha256, value.materialSha256);
});
test('wrong issuer is rejected', () => { const x = fixture('3001'); x.claim.symbolCode = '3002'; assert.throws(() => verifyIssuerHtml(x)); });
test('arbitrary origin, route or fragment is rejected', () => {
  assert.equal(supportsIssuerHtml({ symbolCode: '3001' }, 'https://evil.example/news/2026/004332.html'), false);
  assert.equal(supportsIssuerHtml({ symbolCode: '6137' }, fixture('6137').source.url + 'x'), false);
  const x = fixture('7191'); x.source.locations.rest = 'https://evil.example/press/2594'; assert.throws(() => verifyIssuerHtml(x));
});
test('known publication clock cannot be downgraded', () => {
  const x = fixture('4075'); item(x).publishedAtPrecision = 'date_only'; item(x).publishedAt = '2026-12-25'; assert.throws(() => verifyIssuerHtml(x));
});
test('RSS publication seconds must match exactly', () => {
  const x = fixture('4075'); x.bodies.rss = raw(x.bodies.rss.toString().replace('02:59:02', '02:59:03')); assert.throws(() => verifyIssuerHtml(x), /RSS/);
});
test('conflicting repeated row is rejected', () => {
  const x = fixture('3001'); x.bodies.listing = raw(x.bodies.listing.toString().replace('2026/11/16', '2026/11/17')); assert.throws(() => verifyIssuerHtml(x), /duplicate rows disagree/);
});
test('Koike outer wrapper varies but exact article subtree must remain', () => {
  const x = fixture('6137'), first = verifyIssuerHtml(x);
  x.bodies.document = raw(x.bodies.document.toString().replace('</head>', '<meta name="csrf-token" content="random-next"></head>'));
  assert.throws(() => verifyIssuerHtml(x), /raw hash/); rehash(x);
  assert.equal(verifyIssuerHtml(x).materialSha256, first.materialSha256);
  x.bodies.document = raw(x.bodies.document.toString().replace('これは検証専用', 'これは改変された'));
  rehash(x); assert.throws(() => verifyIssuerHtml(x), /subtree digest/);
});
test('load requires actual raw document hash', () => {
  const x = fixture('6137'); x.source.documentSha256 = item(x).contentSha256; assert.throws(() => verifyIssuerHtml(x), /raw hash/);
});
test('Koike article hash is never treated as full raw hash', () => {
  const x = fixture('6137'); assert.notEqual(item(x).contentSha256, sha(x.bodies.document));
  item(x).contentSha256 = sha(x.bodies.document); x.source.reviewedContentSha256 = item(x).contentSha256;
  assert.throws(() => verifyIssuerHtml(x), /subtree digest/);
});
test('same-day date-only is rejected', () => {
  const x = fixture('3001'); item(x).publishedAt = '2026-12-28'; x.source.label = '2026-12-28 ' + title + '(時刻記載なし)';
  x.report.fields[0].value = '[' + x.source.label + '](' + x.source.url + ')'; assert.throws(() => verifyIssuerHtml(x), /prior-day/);
});
test('cutoff cannot be overridden and future known clock is rejected', () => {
  const x = fixture('4075'); assert.throws(() => verifyIssuerHtml({ ...x, cutoff: Infinity }), /immutable claim/);
  x.claim.analysisCutoff = '2026-12-24T00:00:00Z'; x.report.analysisCutoff = x.claim.analysisCutoff; assert.throws(() => verifyIssuerHtml(x), /before cutoff/);
});
test('changed metadata and canonical URL are rejected', () => {
  const x = fixture('4075'); x.bodies.document = raw(x.bodies.document.toString().replace('content="2026-12-25T11:59:02+09:00"', 'content="2026-12-25T11:59:03+09:00"'));
  rehash(x); assert.throws(() => verifyIssuerHtml(x), /HTML original clock/);
  const y = fixture('7191'); y.bodies.document = raw(y.bodies.document.toString().replace('rel="canonical"', 'rel="alternate"')); rehash(y); assert.throws(() => verifyIssuerHtml(y), /canonical/);
});
test('source binds immutable rendered disclosure label', () => {
  const x = fixture('3001'); x.report.fields[0].value = x.report.fields[0].value.replace(title, '別のタイトル'); assert.throws(() => verifyIssuerHtml(x), /immutable rendered/);
});
test('REST private status, wrong code and duplicate JSON key are rejected', () => {
  const x = fixture('7191'); x.bodies.rest = raw(x.bodies.rest.toString().replace('"publish"', '"private"')); assert.throws(() => verifyIssuerHtml(x), /REST/);
  const y = fixture('7191'); y.bodies.rest = raw(y.bodies.rest.toString().replace('"id":2594', '"id":2595')); assert.throws(() => verifyIssuerHtml(y), /REST/);
  const z = fixture('7191'); z.bodies.rest = raw(z.bodies.rest.toString().replace('"id":2594', '"id":2595,"id":2594')); assert.throws(() => verifyIssuerHtml(z), /duplicate publication JSON/);
});
test('unreviewed HTML or incomplete review never grants allowance', () => {
  const x = fixture('4075'); item(x).contentReviewed = false; assert.throws(() => verifyIssuerHtml(x));
  const y = fixture('3001'); item(y).totalPageCount = 2; assert.throws(() => verifyIssuerHtml(y));
});
test('fresh material cannot be changed with a self-reported new hash', () => {
  const x = fixture('3001'), proof = verifyIssuerHtml(x); x.bodies.document = raw(x.bodies.document.toString().replace(bodyText, bodyText + '追加合成文'));
  rehash(x); assert.throws(() => verifyIssuerHtml({ ...x, expectedMaterialSha256: proof.materialSha256 }), /fresh article/);
});

for (const code of Object.keys(names)) test('host resolver, pinned load and fresh permit remain bound ' + code, async () => {
  const x = fixture(code), temp = fs.mkdtempSync(path.join(os.tmpdir(), 'issuer-html-host-'));
  const workspace = path.join(temp, 'drafts'); fs.mkdirSync(workspace);
  const state = { posted: {}, claims: { [x.report.alertId]: x.claim } };
  const now = () => Date.parse('2026-12-28T10:00:00Z');
  let tamper = false, calls = 0;
  const fetchImpl = async url => {
    const key = Object.keys(x.source.locations).find(k => x.source.locations[k] === url);
    assert(key, 'unexpected URL');
    let value = x.bodies[key];
    if (key === 'document' && code === '6137') {
      value = raw(value.toString().replace('</head>', '<meta name="dynamic-wrapper" content="' + ++calls + '"></head>'));
    }
    if (tamper && key === 'document') value = raw(value.toString().replace(bodyText, bodyText + '本文の変更'));
    return new Response(value, { status: 200 });
  };
  try {
    const resolved = await resolveIssuerDateEvidence({ reports: [x.report], state, privateWorkspace: workspace,
      outputDirectory: path.join(temp, 'proof'), fetchImpl, now });
    const loaded = loadIssuerDateEvidence({ file: resolved.path, sha256: resolved.sha256,
      privateWorkspace: workspace, reports: [x.report], state, now });
    assert.equal(loaded.allowsDetail(x.report, x.source.label, x.source.url), false);
    await loaded.reverify({ fetchImpl });
    assert.equal(loaded.allowsDetail(x.report, x.source.label, x.source.url), true);
    assert.equal(loaded.allows(x.report, x.source.label, x.source.url), true);
    const other = structuredClone(x.report); other.disclosures[0].title = '別の資料';
    assert.equal(loaded.allowsDetail(other, x.source.label, x.source.url), false);
    tamper = true;
    await assert.rejects(loaded.reverify({ fetchImpl }));
    assert.equal(loaded.allowsDetail(x.report, x.source.label, x.source.url), false);
    const packet = JSON.parse(fs.readFileSync(resolved.path));
    const artifact = packet.alerts[0].sources[0].files.document.path;
    fs.appendFileSync(artifact, 'tampered');
    assert.throws(() => loadIssuerDateEvidence({ file: resolved.path, sha256: resolved.sha256,
      privateWorkspace: workspace, reports: [x.report], state, now }));
  } finally { fs.rmSync(temp, { recursive: true, force: true }); }
});
