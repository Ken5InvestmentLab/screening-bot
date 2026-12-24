import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { loadIssuerDateEvidence, resolveIssuerDateEvidence } from './cloud-premium-references/issuer-date-evidence.mjs';

// Synthetic installation, catalog and PDF. Every GET is intercepted.
const hash = bytes => createHash('sha256').update(bytes).digest('hex');
const cutoff = '2026-12-01T10:00:00Z';
const origin = 'https://ssl4.eir-parts.net';
const issuerUrl = 'https://issuer.example/ir/news/';
const loaderUrl = 'https://issuer.example/js/eir/eir.js?stamp=1&v=2';
const url = origin + '/doc/1234/yuho_pdf/S100TEST/00.pdf';
const title = '2026年5月期 有価証券報告書';
const label = '2026-08-25 ' + title + '(時刻記載なし)';
const pdf = '%PDF-1.7\nSYNTHETIC ONLY\n%%EOF';
const provider = "var eirUrl = ('https:' == document.location.protocol ? 'https://ssl4' : 'http://v4') + '.eir-parts.net';";
const issuerScript = '<script src="/js/eir/eir.js?stamp=1&#038;v=2"></script>';
const guid = 'yuho_1234567';

function fixture(t, v5 = false, retained = false) {
  const root = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'synthetic-eir-')));
  t.after(() => { assert(path.basename(root).startsWith('synthetic-eir-')); fs.rmSync(root, { recursive: true }); });
  const privateWorkspace = path.join(root, 'private');
  fs.mkdirSync(privateWorkspace);
  const configUrl = origin + (v5 ? '/Custom/public/v5parts/1234/jp/abc/app/conf/common_conf.js'
    : '/Custom/public/parts/1234/abc/parts/conf/annual.js');
  const id = v5 ? '0' : '4', callback = 'eolparts_announcement_' + id;
  const feedUrl = origin + '/V4Public/' + (v5 ? 'eir' : 'EIR') + '/1234/ja/announcement/announcement_' + id + '.js';
  const feedSetting = feedUrl.replace(origin, 'http://v4.eir-parts.net');
  const issuer = '<title>有報｜株式会社試験会社</title>' + issuerScript + '<script>' + (v5
    ? "scriptLoader.setSrc(eirPassCore + 'eir_common.js');"
    : provider + "\nvar eirPass = eirUrl + '/Custom/public/parts/' + eirCode + '/' + uniCodeEir + '/parts/';\nwrite(eirPass + 'junction.js');")
    + "\nsetParts('annual');</script>";
  const loader = "var eirCode = '1234';\nvar uniCodeEir = 'abc';" + (v5
    ? "\nconst eirLanguage = 'jp';\n" + provider.replace('var ', 'const ') + "\nvar eirPass = eirUrl + '/Custom/' + eirLevel + '/v5parts/' + eirCode + '/' + eirLanguage + '/' + uniCodeEir + '/';" : '');
  const config = (v5 ? '_e.env.testMode = false;\n_e.json' : 'var testFlg = false;\nvar json') + " = '" + feedSetting + "';";
  const header = { customer_code: '1234', parts_id: id, category: 'announcement', language: 'ja', callback,
    yuho_display: 'True', pdf_type: 'True', date_format: v5 ? '52' : '60' };
  const row = { guid, date: '2026/08/25 00:00:00', format_date: v5 ? '2026.08.25' : '2026年08月25日',
    display_date: '', title, link: url, type: 'pdf', news_type: 'yuho', sub_type: 'Annual', fiscal_ym: '202605',
    tray_code: 'S100TEST', parent_tray_code: '', page_num: '97' };
  const data = { header: [header], item_count: '1', item: [row] };
  const files = new Map([[issuerUrl, issuer], [loaderUrl, loader], [configUrl, config], [url, pdf]]);
  const publicationRecord = { format: 'eir-annual-v1', guid, title, listedUrl: url };
  if (retained) Object.assign(publicationRecord, v5
    ? { format: 'eir_announcement_jsonp', field: 'format_date', value: row.format_date,
      rawDateField: 'date', rawDateValue: row.date, documentField: 'link' }
    : { format: 'eir_jsonp', callback, publicationField: 'date', rawPublicationValue: row.date,
      displayDateField: 'format_date', displayDateValue: row.format_date, pageCountField: 'page_num', pageCountValue: row.page_num });
  const disclosure = { url, title, publicationSourceUrl: feedUrl, publicationRecord,
    publishedAt: '2026-08-25', publishedAtPrecision: 'date_only', contentReviewed: true,
    reviewedPageCount: 97, totalPageCount: 97, contentSha256: hash(pdf) };
  if (!v5) disclosure.publicationIssuerUrl = issuerUrl;
  const claim = { symbolCode: '1234', symbolName: '試験会社', analysisCutoff: cutoff, claimId: 'synthetic-owner' };
  const report = { ...claim, alertId: 'event', disclosures: [disclosure],
    sourceChecks: [{ role: 'official_ir', checked: true, url: issuerUrl }],
    fields: [{ name: '開示リンク', value: '[' + label + '](' + url + ')' }] };
  const state = { claims: { event: claim }, posted: {} };
  const calls = [];
  const feed = () => callback + '(' + JSON.stringify(data) + ');';
  const fetchImpl = async (requested, options) => {
    assert.equal(options.method, 'GET');
    assert.equal(options.redirect, 'error');
    assert(requested.startsWith('https://'));
    calls.push(requested);
    if (files.has(requested)) return new Response(files.get(requested));
    assert.equal(requested, feedUrl);
    return new Response(feed());
  };
  const options = { privateWorkspace, reports: [report], state, now: () => Date.parse('2026-12-02T11:00:00Z') };
  const resolve = () => resolveIssuerDateEvidence({ ...options, outputDirectory: path.join(root, 'proof'), fetchImpl });
  const load = proof => loadIssuerDateEvidence({ ...options, file: proof.fingerprint.path, sha256: proof.fingerprint.sha256 });
  return { resolve, load, fetchImpl, report, claim, disclosure, feed, feedUrl, configUrl, header, row, data, files, calls,
    reports: options.reports, state };
}

for (const v5 of [false, true]) {
  for (const retained of [false, true]) {
    test('EIR ' + (v5 ? 'v5' : 'v4') + ' annual original, ' + (retained ? 'retained locator' : 'canonical locator'), async t => {
      const f = fixture(t, v5, retained);
      const proof = f.load(await f.resolve());
      const expected = [issuerUrl, loaderUrl, f.configUrl, f.feedUrl, url].sort();
      assert.deepEqual(f.calls.splice(0).sort(), expected);
      assert.equal(proof.allows(f.report, label, url), false);
      const [observed] = await proof.reverify({ fetchImpl: f.fetchImpl });
      assert.deepEqual(f.calls.sort(), expected);
      assert.equal(observed.recordId, guid);
      assert.equal(observed.publicationTimeKnown, false);
      assert.equal(observed.publicationDate, '2026-08-25');
      assert.equal(observed.documentSha256, hash(pdf));
      assert.equal(observed.issuerChain.configUrl, f.configUrl);
      assert.equal(proof.allows(f.report, label, url), true);
      assert.equal(proof.allows(f.report, label.replace('時刻記載なし', '00:00'), url), false);
      assert.equal(proof.allowsCurrentIntegrated(f.report, label, url), false);
    });
  }
}

test('a socket closed mid-PDF re-reads only that document under the same deadline', async t => {
  const f = fixture(t), proof = f.load(await f.resolve()), seen = [], signals = [];
  const observations = await proof.reverify({ fetchImpl: async (requested, opts) => {
    seen.push(requested);
    if (requested === url) {
      signals.push(opts.signal);
      if (signals.length === 1) return { status: 200, url, body: (async function* () {
        yield Buffer.from('%PDF-aborted');
        throw new TypeError('terminated', { cause: { code: 'UND_ERR_SOCKET' } });
      })() };
    }
    return f.fetchImpl(requested, opts);
  } });
  assert.equal(seen.length, 6);
  assert.equal(signals.length, 2);
  assert.equal(signals[0], signals[1]);
  assert.equal(observations[0].documentSha256, hash(pdf));
  assert.equal(proof.allows(f.report, label, url), true);
});

test('bounded original retry never permits a permanent response, partial body or changed hash', async t => {
  for (const [response, count] of [
    [() => new Response('', { status: 503 }), 2],
    [() => new Response('', { status: 503, headers: { 'retry-after': '60' } }), 1],
    [() => { throw Object.assign(new Error('interrupted'), { code: 'ECONNRESET' }); }, 2],
    [() => new Response('', { status: 403 }), 1],
    [() => new Response('', { status: 429 }), 1],
    [() => new Response('%PDF-changed'), 1],
    [() => ({ status: 200, url, redirected: true, body: new Response(pdf).body }), 1],
  ]) {
    const f = fixture(t), proof = f.load(await f.resolve());
    let requests = 0;
    await assert.rejects(proof.reverify({ fetchImpl: async (requested, opts) => {
      if (requested !== url) return f.fetchImpl(requested, opts);
      requests++;
      return response();
    } }), e => e.repairTargets?.[0]?.issues[0].rule === 'freshIndividualIssuerPublication');
    assert.equal(requests, count);
    assert.equal(proof.allows(f.report, label, url), false);
  }
});

function fails(rule) {
  return error => {
    assert.equal(error.repairTargets.length, 1);
    assert.equal(error.repairTargets[0].alertId, 'event');
    assert.equal(error.repairTargets[0].issues[0].rule, rule);
    return true;
  };
}
function replace(f, file, before, after) {
  const body = f.files.get(file);
  assert(body.includes(before));
  f.files.set(file, body.replace(before, after));
}

test('EIR rejects forged provenance, ambiguous records and known clocks without executing provider scripts', async t => {
  for (const change of [
    f => { f.report.sourceChecks[0].checked = false; },
    f => { f.disclosure.publicationIssuerUrl = 'https://other.example/'; },
    f => replace(f, issuerUrl, '試験会社', '別の試験会社'),
    f => replace(f, issuerUrl, issuerScript, '<!--' + issuerScript + '-->'),
    f => replace(f, issuerUrl, issuerScript, issuerScript.repeat(2)),
    f => replace(f, issuerUrl, '/js/eir/', 'https://other.example/js/eir/'),
    f => replace(f, loaderUrl, '1234', '1235'),
    f => replace(f, f.configUrl, 'false', 'true'),
    f => replace(f, f.configUrl, 'false;', 'false;\ntestFlg = true;'),
    f => replace(f, f.configUrl, '/1234/', '/1235/'),
    f => { f.header.customer_code = '5678'; },
    f => { f.header.parts_id = '3'; },
    f => { f.header.callback = 'untrusted'; },
    f => { f.data.item_count = '2'; },
    f => { f.data.item_count = '2'; f.data.item.push({ ...f.row, guid: 'yuho_7654321' }); },
    f => { f.data.item_count = '2'; f.data.item.push({ ...f.row, link: 'https://other.example/other.pdf' }); },
    f => { f.files.set(f.feedUrl, f.feed().replace('"guid":', '"gu\\u0069d":"duplicate","guid":')); },
    f => { f.files.set(f.feedUrl, f.feed() + ' throw Error("injected")'); },
    f => { f.files.set(f.feedUrl, f.feed().replace(/^eolparts/, 'bogus')); },
    f => { f.row.date = '2026/08/25 12:10:00'; },
    f => { f.row.display_date = '12:10'; },
    f => { f.row.format_date = '2026年08月24日'; },
    f => { f.row.publication_time = '12:10'; },
    f => { f.row.title = '要旨'; },
    f => { f.row.link = url + '?variant'; },
    f => { f.row.tray_code = 'S100FAKE'; },
    f => { f.row.sub_type = 'Interim'; },
    f => { f.row.fiscal_ym = '202505'; },
    f => { f.row.page_num = '98'; },
    f => { f.disclosure.reviewedPageCount = 96; },
    f => { f.disclosure.contentSha256 = '0'.repeat(64); },
    f => { f.disclosure.publicationRecord.guid = 'yuho_0000000'; },
    f => { f.disclosure.publishedAtPrecision = 'timestamp'; },
    f => { f.disclosure.publicationTimeKnown = true; },
    f => { f.report.fields[0].value = f.report.fields[0].value.replace('有価証券報告書', '別の報告書'); },
    f => { f.claim.analysisCutoff = f.report.analysisCutoff = '2026-08-25T04:00:00Z'; },
  ]) {
    const f = fixture(t);
    change(f);
    await assert.rejects(f.resolve(), fails('individualIssuerPublicationDate'), String(change));
  }
});

test('EIR pin, metadata and fresh GET each reject changed proof or original', async t => {
  const f = fixture(t, true, true);
  const proof = await f.resolve();
  f.disclosure.publicationRecord.value = '2026.08.26';
  assert.throws(() => f.load(proof), /EIR/);
  f.disclosure.publicationRecord.value = f.row.format_date;
  for (const change of [
    f => replace(f, issuerUrl, '試験会社', '別会社'),
    f => replace(f, loaderUrl, '1234', '5678'),
    f => replace(f, f.configUrl, 'announcement_0', 'announcement_1'),
    f => { f.row.comment = 'changed'; },
    f => { f.disclosure.contentSha256 = '0'.repeat(64); },
    f => { f.files.set(url, pdf + ' changed'); },
  ]) {
    const target = fixture(t, true);
    const result = await target.resolve();
    await result.reverify({ fetchImpl: target.fetchImpl });
    assert.equal(result.allows(target.report, label, url), true);
    change(target);
    await assert.rejects(result.reverify({ fetchImpl: target.fetchImpl }), fails('freshIndividualIssuerPublication'));
    assert.equal(result.allows(target.report, label, url), false);
  }
  const [source] = JSON.parse(fs.readFileSync(proof.fingerprint.path)).alerts[0].sources;
  fs.appendFileSync(source.configPath, 'changed');
  assert.throws(() => proof.assertUnchanged(), /changed/);
});

test('one failed source keeps the entire alert out of a strictly pinned diagnostic subset', async t => {
  const f = fixture(t);
  const other = { ...structuredClone(f.report), alertId: 'other' };
  f.state.claims.other = { ...f.claim };
  f.reports.push(other);
  const broken = 'https://issuer.example/unresolved.pdf';
  other.fields[0].value += '\n[2026-08-26 追加資料(時刻記載なし)](' + broken + ')';
  const error = await f.resolve().then(() => assert.fail('mixed validation must throw'), error => error);
  assert.deepEqual(error.repairTargets.map(t => t.alertId), ['other']);
  assert.equal(error.repairTargets[0].issues[0].url, broken);
  const subset = error.verifiedSubset;
  assert.equal(subset.sha256, hash(fs.readFileSync(subset.path)));
  assert.deepEqual(JSON.parse(fs.readFileSync(subset.path)).alerts.map(item => item.alertId), ['event']);
  const loaded = f.load(subset);
  assert.deepEqual(loaded.fingerprint, subset.fingerprint);
  assert.deepEqual(loaded.fingerprint.documents.map(doc => doc.alertId), ['event']);
  await loaded.reverify({ fetchImpl: f.fetchImpl });
  assert.equal(loaded.allows(f.report, label, url), true);
  assert.equal(loaded.allows(other, label, url), false);
});

test('a failed alert without a verified peer yields no subset, even with one valid original', async t => {
  const f = fixture(t);
  f.report.fields[0].value += '\n[2026-08-26 追加資料(時刻記載なし)](https://issuer.example/unresolved.pdf)';
  await assert.rejects(f.resolve(), error => {
    assert.equal(error.verifiedSubset, null);
    assert.equal(error.repairTargets.length, 1);
    return true;
  });
});

test('attribute a loader error only when a single original is unambiguous', async t => {
  for (const multiple of [false, true]) {
    const f = fixture(t);
    f.claim.analysisCutoff = f.report.analysisCutoff = '2026-08-25T04:00:00Z';
    if (multiple) f.report.fields[0].value += '\n' + f.report.fields[0].value;
    await assert.rejects(f.resolve(), error => {
      assert.equal(error.verifiedSubset, null);
      assert.equal(error.repairTargets.length, 1);
      assert.equal(error.repairTargets[0].issues[0].url, multiple ? undefined : url);
      return true;
    });
  }
});

function promotional(f) {
  replace(f, issuerUrl, '<title>有報｜株式会社試験会社</title>', '<title>IR | 総合ITソリューションの試験会社</title><meta name="description" content="株式会社試験会社のオフィシャルサイトです。事業案内"><meta name="keywords" content="株式会社試験会社,IT">');
}
function legacyV5(f) {
  replace(f, loaderUrl, "const eirLanguage = 'jp';", "var language = 'jp';");
  replace(f, loaderUrl, "const eirUrl =", "var eirUrl =");
  replace(f, loaderUrl, " + eirLanguage + ", " + language + ");
}
test('EIR v5 alternate loader and legacy Japanese installation retain fresh annual proof', async t => {
  for (const legacy of [false,true]) {
    const f=fixture(t,true); promotional(f);
    if(legacy) legacyV5(f);
    const alternate=loaderUrl.replace('eir.js','eir_v5.js');
    replace(f,issuerUrl,'eir.js','eir_v5.js'); f.files.set(alternate,f.files.get(loaderUrl));f.files.delete(loaderUrl);
    const proof=f.load(await f.resolve());await proof.reverify({fetchImpl:f.fetchImpl});
    assert(proof.allows(f.report,label,url));
  }
});
test('EIR promotional identity and alternate installation reject nearby or ambiguous evidence', async t => {
  const changes=[
    f=>replace(f,issuerUrl,'株式会社試験会社のオフィシャル','株式会社別社のオフィシャル'),
    f=>replace(f,issuerUrl,'content="株式会社試験会社,IT"','content="株式会社別社,IT"'),
    f=>replace(f,issuerUrl,'ソリューションの試験会社','ソリューションの別の試験会社'),
    f=>replace(f,issuerUrl,'<meta name="description"','<meta name="description" content="株式会社試験会社のオフィシャルサイトです。"><meta name="description"'),
    f=>replace(f,issuerUrl,'eir.js','eir_v6.js'),
    f=>replace(f,issuerUrl,issuerScript,issuerScript+issuerScript.replace('eir.js','eir_v5.js')),
    f=>{legacyV5(f);replace(f,loaderUrl,"language = 'jp'","language = 'en'");},
    f=>replace(f,loaderUrl,"const eirLanguage = 'jp';","const eirLanguage = 'jp';\nvar language = 'jp';"),
    f=>{legacyV5(f);replace(f,loaderUrl,"eirCode = '1234'","eirCode = '5678'");},
  ];
  for(const change of changes){const f=fixture(t,true);promotional(f);change(f);await assert.rejects(f.resolve(),fails('individualIssuerPublicationDate'));}
});
