'use strict';
const { paymentsFor } = require('./dividends.cjs');
// Pure local calculation from the already verified daily bundle. No provider or
// notification transport is loaded, and no future price is read.
const fs = require('node:fs/promises');
const assert = require('node:assert/strict');
const path = require('node:path');
const { openVerifiedBundle } = require('./prepare-new-a-member-projection.cjs');
const { validateManifest } = require('../src/new-a-private.ts');
const { SHARED_TRIAL_DEFAULTS, OPEN_EXIT_POLICY } = require('../src/new-a-preferences.ts');
const { planNextEntries, trialTerms } = require('./new-a-ui-source/engine/finite-engine.cjs');
const { validDay } = require('./new-a-ui-source/engine/dataset-runtime.cjs');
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
// Use the replay's current order and the next-session plan's closing-equity order.
function monthlyOrderChange(model, plan, assets, asOf, nextSession, snapshotSha) {
 if (!nextSession || asOf.slice(0,7) === nextSession.slice(0,7)
  || plan?.available !== true || plan.monthly_sizing !== true || assets?.resolved !== true) return {};
 if (plan.as_of !== asOf || plan.next_session !== nextSession || nextSession <= asOf
  || assets.as_of !== asOf || assets.snapshot_sha256 !== snapshotSha) throw Error('monthly_change_context');
 const previous = model?.monthly_order;
 const unit = SHARED_TRIAL_DEFAULTS;
 const validOrder = order => Number.isSafeInteger(order?.base_shares) && order.base_shares > 0
  && order.base_shares % unit.base_shares === 0 && Number.isSafeInteger(order.per_order_cap_yen)
  && order.per_order_cap_yen === order.base_shares / unit.base_shares * unit.per_order_cap_yen;
 if (!validOrder(previous) || !validOrder(plan)) throw Error('monthly_change_order');
 if (previous.base_shares === plan.base_shares) return {};
 return {monthly_order_change:{schema:'NEW_A_MONTHLY_ORDER_CHANGE_V1',as_of:asOf,next_session:nextSession,
  snapshot_sha256:snapshotSha,previous_base_shares:previous.base_shares,
  previous_per_order_cap_yen:previous.per_order_cap_yen,base_shares:plan.base_shares,
  per_order_cap_yen:plan.per_order_cap_yen}};
}
// A forced exit may shorten the trial but must match the rule already applied
// by replay. A rule announced after the current close cannot justify a notice.
function matchesExitSchedule(symbol, position, normal, nextIndex, rules, asOf, nextSession) {
 const restrictions = rules.filter(r => r.symbol === symbol && r.confirmed_on >= position.entry_date && r.confirmed_on <= asOf);
 if (!restrictions.length) {
  return position.exit_i === normal
   && !['exit_reason','forced_exit_reason','restriction_confirmed_on'].some(k => Object.hasOwn(position,k));
 }
 const [rule] = restrictions;
 return restrictions.length === 1 && rule.confirmed_on === asOf && rule.exit_date === nextSession
  && position.restriction_confirmed_on === asOf && position.exit_reason === 'RESTRICTED_FORCED_EXIT'
  && position.forced_exit_reason === rule.reason && position.exit_i === nextIndex && position.exit_i <= normal;
}

// nextSession comes from the verified exchange calendar in notifications.py.
// Never report a partial list. An unresolved account is different from no exits.
function nextSessionExits(portfolio, input, asOf, nextSession, snapshotSha) {
 const unavailable = { next_session_exits_status: 'UNAVAILABLE' };
 const result = portfolio?.result, calendar = input?.calendar;
 const marketDay = day => validDay(day) && ![0,6].includes(new Date(day + 'T00:00:00Z').getUTCDay());
 if (!marketDay(asOf) || !marketDay(nextSession) || nextSession <= asOf
  || typeof snapshotSha !== 'string' || !/^[a-f0-9]{64}$/.test(snapshotSha)
  || !Array.isArray(calendar) || calendar.at(-1) !== asOf || input.limits?.completeThrough !== asOf
  || calendar.some((day,i) => !marketDay(day) || (i && day <= calendar[i-1]))
  || !['SAVED_SCOPE','LATEST_YEAR_STANDALONE'].includes(portfolio?.basis)
  || !Array.isArray(result?.daily) || !result.daily.length || !Array.isArray(result.unresolved) || result.unresolved.length
  || !Array.isArray(result.orders) || !Array.isArray(result.trades)
  || !portfolioAssets(result, asOf, snapshotSha).resolved) return unavailable;
 const trial = trialTerms('profit'), policy = result.trial_policy;
 if (policy?.id !== trial.id || policy.exit_sessions !== trial.exit_sessions
  || policy.daily_fill_cap !== trial.daily_fill_cap || policy.purchase_day_is_one !== true
  || policy.timing !== 'OPEN' || policy.execution_status !== 'ANALYTICS_SIMULATION_ONLY') return unavailable;
 // A recovered latest-year trial has its own zero-based indices.
 const first = portfolio.basis === 'SAVED_SCOPE' ? 0 : calendar.findIndex(day => day.startsWith(asOf.slice(0,4)));
 const {daily, open_positions: positions, metrics} = result;
 const rules = input.limits.restrictionExitActions ?? [];
 if (first < 0 || (portfolio.basis === 'LATEST_YEAR_STANDALONE' && first === 0)
  || result.period[0] !== calendar[first] || first + daily.length !== calendar.length
  || daily.some((row,i) => row?.date !== calendar[first+i])
  || metrics.unresolvedCount !== 0 || metrics.open !== Object.keys(positions).length
  || metrics.closed !== result.trades.length || metrics.fills !== metrics.open + metrics.closed
  || !Array.isArray(rules) || metrics.open > SHARED_TRIAL_DEFAULTS.max_positions) return unavailable;
 const symbols = [];
 for (const [symbol,p] of Object.entries(positions)) {
  if (!/^[0-9A-Z]{4}$/.test(symbol) || !Number.isSafeInteger(p?.entry_i) || p.entry_i < 1 || p.entry_i >= daily.length
   || p.entry_date !== daily[p.entry_i].date || !Number.isSafeInteger(p.exit_i) || p.exit_i < daily.length
   || !Number.isSafeInteger(p.episode_id) || !Number.isFinite(p.shares) || p.shares <= 0
   || !Number.isFinite(p.entry_cost) || p.entry_cost <= 0 || p.last_mark <= 0
   || p.candidate_date >= p.entry_date || calendar.indexOf(p.candidate_date) < first
   || result.orders.filter(o => o.symbol === symbol && o.status === 'FILLED' && o.order_date === p.entry_date
     && o.candidate_date === p.candidate_date && o.episode_id === p.episode_id && o.entry_cost === p.entry_cost).length !== 1
   || result.trades.some(t => t.symbol === symbol && !(t.exit_date < p.entry_date))) return unavailable;
  const normal = p.entry_i + trial.exit_sessions - 1;
  if (!matchesExitSchedule(symbol,p,normal,daily.length,rules,asOf,nextSession)) return unavailable;
  if (p.exit_i === daily.length) symbols.push(symbol);
 }
 return symbols.length ? { next_session_exits: { session:nextSession, symbols:symbols.sort(), snapshot_sha256:snapshotSha } } : {};
}
async function prepareEntryPlan(bundle, asOf, nextSession, snapshotSha) {
 const manifest = validateManifest(JSON.parse(await fs.readFile(path.join(bundle, 'manifest.json'), 'utf8')));
 assert(manifest.as_of === asOf && manifest.daily_snapshot_sha256 === snapshotSha, 'Entry plan snapshot differs');
 const data = await openVerifiedBundle(bundle, manifest);
 assert(data.current?.as_of === asOf && data.current.source_snapshot_sha256 === snapshotSha, 'Entry plan current differs');
 const options = { exitPolicy: OPEN_EXIT_POLICY, trialPreset: 'profit', monthlySizing: true,
  dividends: paymentsFor(manifest, data.runtime.input.calendar) };
 const full = data.runtime.simulate(SHARED_TRIAL_DEFAULTS, options);
 const portfolio = data.runtime.currentPortfolio(SHARED_TRIAL_DEFAULTS, asOf, { ...options, fullResult: full });
 const model = portfolio?.result ?? full;
 const plan = nextSession ? planNextEntries({ asOf, nextSession, intents: data.runtime.input.intents,
  result: model, quotes: data.runtime.quotes,
  restrictionExits: data.runtime.input.limits.restrictionExitActions ?? [],
 }, SHARED_TRIAL_DEFAULTS, options) : {available:false,rows:[]};
 const assets = portfolioAssets(portfolio?.result, asOf, snapshotSha);
 return { ...plan, source_version: manifest.source_version, snapshot_sha256: snapshotSha,
  portfolio_assets:assets, ...monthlyOrderChange(model,plan,assets,asOf,nextSession,snapshotSha),
  ...nextSessionExits(portfolio, data.runtime.input, asOf, nextSession, snapshotSha) };
}
module.exports = { prepareEntryPlan, portfolioAssets, nextSessionExits, monthlyOrderChange };
if (require.main === module) prepareEntryPlan(...process.argv.slice(2))
 .then(value => process.stdout.write(JSON.stringify(value)))
 .catch(error => { console.error(error.message); process.exitCode = 1; });
