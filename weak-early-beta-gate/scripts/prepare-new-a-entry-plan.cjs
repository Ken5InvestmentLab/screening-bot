'use strict';
// Pure local calculation from the already verified daily bundle. No provider or
// notification transport is loaded, and no future price is read.
const fs = require('node:fs/promises');
const assert = require('node:assert/strict');
const path = require('node:path');
const { openVerifiedBundle } = require('./prepare-new-a-member-projection.cjs');
const { validateManifest } = require('../src/new-a-private.ts');
const { SHARED_TRIAL_DEFAULTS, OPEN_EXIT_POLICY } = require('../src/new-a-preferences.ts');
const { planNextEntries } = require('./new-a-ui-source/engine/finite-engine.cjs');
function portfolioAssets(model, asOf, snapshotSha) {
 const last = model?.daily?.at(-1);
 const number = value => typeof value === 'number' && Number.isFinite(value);
 const period = Array.isArray(model?.period) && model.period.length === 2
  && model.period.every(value => typeof value === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(value))
  && model.period[0] <= model.period[1] ? [...model.period] : null;
 const initial = model?.metrics?.initialCash;
 const positions = model?.open_positions && typeof model.open_positions === 'object'
  && !Array.isArray(model.open_positions) ? Object.values(model.open_positions) : null;
 const marks = positions?.map(position => position?.last_mark);
 const marked = marks?.every(value => number(value) && value >= 0)
  ? marks.reduce((sum,value) => sum + value, 0) : null;
 // 数字の証券コードはObjectで列挙順が変わるため、加算順の浮動小数誤差だけを許容する。
 const markTolerance = Number.EPSILON * Math.max(1,Math.abs(last?.holdings_value ?? 0)) * Math.max(2,positions?.length ?? 0) * 4;
 const equityTolerance = Number.EPSILON * Math.max(1,Math.abs(last?.cash ?? 0),
  Math.abs(last?.holdings_value ?? 0),Math.abs(last?.equity_diagnostic ?? 0)) * 2 * 4;
 const resolved = model?.resolved === true && period?.[1] === asOf && last?.date === asOf
  && last.unresolved === false && last.stale_marks === 0
  && [last.cash,last.holdings_value,last.equity_diagnostic].every(value => number(value) && value >= 0)
  && number(initial) && initial > 0 && Math.abs(last.cash + last.holdings_value-last.equity_diagnostic) <= equityTolerance
  && positions !== null && last.positions === positions.length && marked !== null
  && Math.abs(marked-last.holdings_value) <= markTolerance;
 return {schema:'NEW_A_PORTFOLIO_ASSETS_V1',as_of:asOf,snapshot_sha256:snapshotSha,period,
  initial_cash_yen:number(initial) && initial > 0 ? initial : null,resolved,
  cash_yen:resolved ? last.cash : null,holdings_value_yen:resolved ? last.holdings_value : null,
  total_assets_yen:resolved ? last.equity_diagnostic : null};
}
async function prepareEntryPlan(bundle, asOf, nextSession, snapshotSha) {
 const manifest = validateManifest(JSON.parse(await fs.readFile(path.join(bundle, 'manifest.json'), 'utf8')));
 assert(manifest.as_of === asOf && manifest.daily_snapshot_sha256 === snapshotSha, 'Entry plan snapshot differs');
 const data = await openVerifiedBundle(bundle, manifest);
 assert(data.current?.as_of === asOf && data.current.source_snapshot_sha256 === snapshotSha, 'Entry plan current differs');
 const options = { exitPolicy: OPEN_EXIT_POLICY, trialPreset: 'profit' };
 const full = data.runtime.simulate(SHARED_TRIAL_DEFAULTS, options);
 const portfolio = data.runtime.currentPortfolio(SHARED_TRIAL_DEFAULTS, asOf, { ...options, fullResult: full });
 const model = portfolio?.result ?? full;
 const plan = nextSession ? planNextEntries({ asOf, nextSession, intents: data.runtime.input.intents,
  result: model, quotes: data.runtime.quotes,
  restrictionExits: data.runtime.input.limits.restrictionExitActions ?? [],
 }, SHARED_TRIAL_DEFAULTS, options) : {available:false,rows:[]};
 return { ...plan, source_version: manifest.source_version, snapshot_sha256: snapshotSha,
  portfolio_assets:portfolioAssets(portfolio?.result, asOf, snapshotSha) };
}
module.exports = { prepareEntryPlan, portfolioAssets };
if (require.main === module) prepareEntryPlan(...process.argv.slice(2))
 .then(value => process.stdout.write(JSON.stringify(value)))
 .catch(error => { console.error(error.message); process.exitCode = 1; });
