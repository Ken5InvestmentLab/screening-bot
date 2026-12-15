import test from 'node:test';
import assert from 'node:assert/strict';
import { trackRepairProgress } from './new-a-repair-progress.mjs';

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
