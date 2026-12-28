import assert from 'node:assert/strict';
import test from 'node:test';
import os from 'node:os';
import fs from 'node:fs';
import path from 'node:path';
import { compareArchivedText, requiresVisibleByProof, resolveIssuerDateEvidence } from './cloud-premium-references/issuer-date-evidence.mjs';

const fixture = {
  archived: '資料日2026年12月10日\n\n11月全店74%　既存店98% (\\*1)',
  extracted: '資料日 2026年12月10日\n11月全店 74% 既存店 98% (*1)',
  acquiredUtcDay: '2026-12-25', documentDate: '2026-12-10',
  cutoff: '2026-12-27T00:00:00+09:00', lastCutoffJstDay: '2027-01-24',
};
test('full UTC acquisition day conservatively maps to the following JST date', () => {
  const result = compareArchivedText(fixture);
  assert.equal(result.latestDayJst, '2026-12-26');
  assert.equal(result.exclusiveUpperBoundUtc, '2026-12-26T00:00:00.000Z');
  assert.equal(result.publicationDate, undefined);
  assert.equal(result.publishedAt, undefined);
  assert.equal(result.materialSha256.length, 64);
});
for (const [name, changes] of Object.entries({
  'same JST date even after end of capture window': { cutoff: '2026-12-26T14:59:59.999Z' },
  'capture window overlaps cutoff': { cutoff: '2026-12-26T08:01:00+09:00' },
  'capture in future': { cutoff: '2026-12-24T21:00:00+09:00' },
  'document postdates observation': { documentDate: '2026-12-26' },
  'review period expired': { cutoff: '2027-01-25T00:00:00+09:00' },
  'impossible observation date': { acquiredUtcDay: '2026-11-31' },
  'invented observation clock': { acquiredUtcDay: '2026-12-25T00:00:00Z' },
  'local ambiguous cutoff': { cutoff: '2026-12-27' },
  'missing table': { archived: fixture.archived.split('\n')[0] },
  'changed small number': { extracted: fixture.extracted.replace('74%', '75%') },
  'changed character form': { extracted: fixture.extracted.replace('74%', '７４％') },
  'changed date': { extracted: fixture.extracted.replace('10日', '11日') },
  'changed table order': { extracted: fixture.extracted.split('\n').reverse().join('\n') },
  'capitalized text changed': { extracted: fixture.extracted + '訂正' },
  'two empty fragments': { extracted: '  ', archived: '\n' },
})) test('reject public-by material or timing mismatch: ' + name, () => {
  assert.throws(() => compareArchivedText({ ...fixture, ...changes }), /individual issuer date evidence/);
});

const url = 'https://www.look-holdings.jp/irinfo/monthly/pdf/261210.pdf';
test('only the individually reviewed URL or an explicit bound requires the new path', () => {
  assert.equal(requiresVisibleByProof({}, url), true);
  assert.equal(requiresVisibleByProof({}, url + '?other'), false);
  assert.equal(requiresVisibleByProof({ disclosures: [{ url: 'https://example.com/other.pdf', verifiedVisibleBy: {} }] },
    'https://example.com/other.pdf'), true);
});
for (const clock of ['時刻記載なし', '09:37']) test('no self-attestation or fabricated clock: ' + clock, async t => {
  const root = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'issuer-public-bound-')));
  t.after(() => { assert(path.basename(root).startsWith('issuer-public-bound-')); fs.rmSync(root, { recursive: true }); });
  const privateWorkspace = path.join(root, 'workspace'); fs.mkdirSync(privateWorkspace);
  const claim = { claimId: 'fixture', symbolCode: '8029', symbolName: 'ルックホールディングス',
    analysisCutoff: '2026-12-28T08:58:44.710Z' };
  const report = { ...claim, alertId: 'test', disclosures: [{ url, title: '月次売上概況（11月度）',
    publishedAt: '2026-12-10', publicationDateVerified: true, verifiedVisibleBy: { asserted: true } }],
    fields: [{ name: '開示リンク', value: '[2026-12-10 月次売上概況（11月度）(' + clock + ')](' + url + ')' }] };
  let requests = 0;
  await assert.rejects(resolveIssuerDateEvidence({ reports: [report], privateWorkspace, outputDirectory: path.join(root, 'out'),
    state: { claims: { test: claim }, posted: {} }, skipVerified: () => true,
    fetchImpl: async () => { requests++; throw new Error('unexpected network'); } }), e =>
    e.repairTargets?.[0]?.symbolCode === '8029' && /reviewed availability/.test(e.repairTargets[0].issues[0].message));
  assert.equal(requests, 0);
});