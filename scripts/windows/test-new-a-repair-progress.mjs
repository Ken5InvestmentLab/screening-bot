import test from 'node:test';
import assert from 'node:assert/strict';
import { trackRepairProgress } from './new-a-repair-progress.mjs';
import { premiumFormatIssues } from './new-a-premium-format.mjs';

const cutoff = '2026-12-15T08:37:30.689Z';
const alerts = ['1234', '2345', '3456'].map(symbolCode => ({
  symbolCode, alertId: 'alert-' + symbolCode, analysisCutoff: cutoff,
}));
const [first, second] = alerts;
const url = 'https://issuer.example/annual.pdf';
const label = '2026-08-25 2026年5月期 有価証券報告書(時刻記載なし)';
const draft = (note, original = url, title = label) => ({
  fields: [{ name: '開示リンク', value: '[' + title + '](' + original + ')' }],
  disclosures: [{ url: original }], validationNotes: [note],
});
const make = (alert, ...issues) => ({ ...alert, issues });
const host = { rule: 'individualIssuerPublicationDate', message: 'a reviewed individual record is required', url };
const stale = { rule: 'assertNoStaleDisclosureProxyLabels', message: 'stale/proxy document: ' + label };
const date = { rule: 'assertDisclosureLinksAreDirectDisclosures', message: 'date-only labels require a verified individual disclosure: ' + label };
const pending = { ...first, reason: "forward report requires auditStatus='pass'" };

test('changing review notes or unrelated issuers never resets a blocked source', () => {
  const observe = trackRepairProgress({ alerts });
  for (let pass = 0; pass < 3; pass++) {
    const failures = [make(first, host), pending, make(first, stale, date)];
    if (pass < 2) failures.push(make(second, host));
    const result = observe(pass, failures, new Map(alerts.map(a => [a.alertId, draft('review ' + pass)])));
    if (pass < 2) assert.deepEqual(result, []);
    else {
      assert.deepEqual(result.map(r => r.rule), [host.rule, stale.rule, date.rule]);
      for (const row of result) {
        assert.equal(row.alertId, first.alertId);
        assert.equal(row.analysisCutoff, cutoff);
        assert.deepEqual(row.observations, [0, 1, 2].map(pass => ({ pass, urls: [url] })));
      }
    }
  }
});

test('duplicate errors count once per check and alternate messages cannot hide the same original', () => {
  const observe = trackRepairProgress({ alerts });
  const reports = new Map([[first.alertId, draft(1)]]);
  for (let pass = 0; pass < 5; pass++) {
    const issue = pass % 2 ? stale : { ...host, message: 'source check ' + pass };
    const result = observe(pass, [make(first, issue, issue), make(first, issue)], reports);
    if (pass < 4) assert.deepEqual(result, []);
    else assert.deepEqual(result[0].observations.map(o => o.pass), [0, 2, 4]);
  }
});

test('allow real progress on successive originals, including more than two different repairs', () => {
  const observe = trackRepairProgress({ alerts });
  const urls = Array.from({ length: 6 }, (_, i) => url + '?document=' + i);
  const reports = new Map([[first.alertId, { disclosures: urls.map(url => ({ url })) }]]);
  for (const [pass, url] of urls.entries()) {
    assert.deepEqual(observe(pass, [make(first, { ...host, url }), pending], reports), []);
  }
  assert.deepEqual(observe(6, [], reports), []);
});

test('rotating new URLs, labels or pending-only notes cannot defeat the hold', () => {
  const observe = trackRepairProgress({ alerts });
  for (let pass = 0; pass < 4; pass++) {
    const original = url + '?changed=' + pass;
    const title = label + ' ' + pass;
    const reports = new Map([[first.alertId, draft(pass, original, title)]]);
    const result = observe(pass, [make(first, { ...date, message: 'label rejected: ' + title })], reports);
    assert.equal(result.length, Number(pass === 3));
  }
  const pendingOnly = trackRepairProgress({ alerts });
  for (let pass = 0; pass < 3; pass++) {
    assert.equal(pendingOnly(pass, [pending], new Map()).length, Number(pass === 2));
  }
});

test('keep diagnostics owned and allow distinct feedback without any blanket retry cap', () => {
  const observe = trackRepairProgress({ alerts });
  assert.throws(() => observe(0, [{ ...pending, symbolCode: '9999' }], new Map()), /owned claim/);
  for (let pass = 0; pass < 8; pass++) {
    assert.deepEqual(observe(pass, [{ ...first, reason: 'Different missing field ' + pass }], new Map()), []);
  }
});

for (const rule of ['directUrls', 'freshIndividualIssuerPublication']) {
  test(rule + ' tracks the actual original despite equal HTTP messages and repeated diagnostics', () => {
    const observe = trackRepairProgress({ alerts });
    const urls = [url, url + '?other=2', url + '?other=3'];
    const reports = new Map([[first.alertId, { disclosures: urls.map(url => ({ url })) }]]);
    const issue = (url, status) => ({ rule, url, message: 'disclosure URL is unreachable: HTTP ' + status });
    for (const [pass, original] of [...urls, url, url].entries()) {
      const error = issue(original, pass < 3 ? 403 : 503);
      const result = observe(pass, [make(first, error, error), pending, make(first, error)], reports);
      if (pass < 4) assert.deepEqual(result, []);
      else {
        assert.equal(result.length, 1);
        assert.equal(result[0].rule, rule);
        assert.deepEqual(result[0].observations, [0, 3, 4].map(pass => ({ pass, urls: [url] })));
      }
    }
  });
}

test('another failed document withholds the issuer proof without consuming a valid sibling’s repairs', () => {
  const observe = trackRepairProgress({ alerts });
  const sources = [1, 2, 3].map(n => url + '?other=' + n);
  const report = draft(1);
  report.disclosures.push(...sources.map(url => ({ url })));
  const reports = new Map([[first.alertId, report]]);
  const secondary = make(first, stale, date);
  for (const [pass, original] of sources.entries()) {
    // The full worker cannot see a proof for this issuer until every source passes.
    const failures = [secondary, pending, make(first, { ...host, url: original })];
    const originalFailures = structuredClone(failures);
    assert.deepEqual(observe(pass, failures, reports), []);
    assert.deepEqual(failures, originalFailures);
  }
  assert.deepEqual(observe(3, [secondary], reports), []);
  assert.deepEqual(observe(4, [secondary], reports), []);
  const blocked = observe(5, [secondary], reports);
  assert.deepEqual(blocked.map(item => item.rule), [stale.rule, date.rule]);
  assert.deepEqual(blocked[0].observations.map(item => item.pass), [3, 4, 5]);
});

test('missing evidence for one issuer never resets prior observations or masks a different issuer', () => {
  const observe = trackRepairProgress({ alerts });
  const reports = new Map([[first.alertId, draft(1)], [second.alertId, draft(2)]]);
  const errors = [make(first, date), make(second, stale)];
  assert.deepEqual(observe(0, errors, reports), []);
  assert.deepEqual(observe(1, [...errors, make(first, { ...host, url: url + '?other' })], reports), []);
  assert.deepEqual(observe(2, errors, reports).map(row => row.alertId), [second.alertId]);
  const [blocked] = observe(3, [make(first, date)], reports);
  assert.deepEqual(blocked.observations.map(item => item.pass), [0, 2, 3]);
});

function formattedFailure(caution, business = 60, impact = 60) {
  const names = ['材料インパクト', '事業概要', '足元材料', 'ファンダ要点', '注意点', '開示リンク', 'Sources'];
  const sizes = [impact, business, 60, 60, caution, 60, 60];
  const fields = names.map((name, i) => ({ name, value: '字'.repeat(sizes[i]) }));
  const problems = premiumFormatIssues({ embeds: [{ title: '検証', fields }] });
  return { ...first, reason: problems.join('。') };
}

test('formatted length uses the best observation for each field, even with changing totals and duplicate errors', () => {
  const observe = trackRepairProgress({ alerts });
  for (const [pass, length] of [1370, 1280, 1160, 1110, 1150, 1130].entries()) {
    const issue = formattedFailure(length, 5020 - pass * 100);
    const conflicts = observe(pass, [issue, issue], new Map());
    if (pass < 5) assert.deepEqual(conflicts, []);
    else {
      assert.equal(conflicts.length, 1);
      assert.match(conflicts[0].message, /^注意点は整形後1130字/);
      assert.deepEqual(conflicts[0].observations.map(o => o.pass), [3, 4, 5]);
    }
  }
});

test('total length cannot rotate its retry key when oversized fields change', () => {
  const observe = trackRepairProgress({ alerts });
  for (const [pass, sizes] of [[6100, 10, 10], [10, 6200, 10], [10, 10, 6150]].entries()) {
    const issue = formattedFailure(...sizes);
    const conflicts = observe(pass, [issue], new Map());
    if (pass < 2) assert.deepEqual(conflicts, []);
    else {
      assert.equal(conflicts.length, 1);
      assert.match(conflicts[0].message, /^全体は予備を含め/);
    }
  }
});

test('a disclosure continuation number is not a new length budget', () => {
  const observe = trackRepairProgress({ alerts });
  for (let pass = 0; pass < 3; pass++) {
    const name = pass === 0 ? '開示リンク' : '開示リンク（続き' + (pass + 1) + '）';
    const reason = name + 'は整形後' + (1040 + pass) + '字で上限1,024字を超えています';
    const conflicts = observe(pass, [{ ...first, reason }], new Map());
    if (pass < 2) assert.deepEqual(conflicts, []);
    else assert.deepEqual(conflicts[0].observations.map(o => o.size), [1040, 1041, 1042]);
  }
});

test('rendered originals remain distinct during repairs of incomplete disclosure metadata', () => {
  const observe = trackRepairProgress({ alerts });
  const urls = [url, url + '?one', url + '?two'];
  const fields = [{ name: '開示リンク', value: urls.map(href => '[一次資料](' + href + ')').join('\n') }];
  const reports = new Map([[first.alertId, { fields, disclosures: [] }]]);
  for (const [pass, href] of urls.entries()) {
    const issue = { rule: 'directUrls', url: href, message: 'disclosure URL is unreachable: HTTP 403' };
    assert.deepEqual(observe(pass, [make(first, issue)], reports), []);
  }
});
