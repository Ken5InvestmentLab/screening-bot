'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { replay, planNextEntries } = require('../weak-early-beta-gate/scripts/new-a-ui-source/engine/finite-engine.cjs');
const { createDatasetRuntime } = require('../weak-early-beta-gate/scripts/new-a-ui-source/engine/dataset-runtime.cjs');
const { SHARED_TRIAL_DEFAULTS } = require('../weak-early-beta-gate/src/new-a-preferences.ts');
const { plannedHoldingExit } = require('../weak-early-beta-gate/src/new-a-market-calendar.ts');

const calendar = ['2026-12-28','2026-12-29','2026-12-30','2027-01-04','2027-01-05','2027-01-29','2027-02-01'];
const prefs = { ...SHARED_TRIAL_DEFAULTS, initial_cash_yen: 1_950_000 };
const options = { trialPreset: 'profit', monthlySizing: true };
const intent = (symbol, i, priority_score = 1) => ({ symbol, candidate_date: calendar[i],
  trigger_date: calendar[i], episode_id: 1, priority_score });
function quote(open, close = open, split = 1) {
  return { open, close, high: Math.max(open, close) + 1, low: Math.min(open, close) - 1,
    actual_close: close / split, volume: 100, actual_volume: 100, source_usable: true };
}
const quotes = { get(symbol, day) {
  if (symbol !== '1111') return quote(1000);
  const index = calendar.indexOf(day);
  return quote(index <= 2 ? 1000 : 1400, index <= 2 ? 2000 : 1400);
}};
const intents = [intent('1111',0),intent('2222',2),intent('3333',3),intent('4444',5)];
function replayTo(i, data = {}, profile = prefs, policy = options) {
  const days = calendar.slice(0,i+1);
  const model = replay({ calendar:days, intents:intents.filter(e=>e.trigger_date<=days.at(-1)), quotes, ...data },
    profile, policy);
  return { ...model, period: [days[0],days.at(-1)] };
}
function plan(result, nextSession, signals = intents, profile = prefs, policy = options) {
  return planNextEntries({ result, asOf: result.period[1], nextSession, intents: signals, quotes }, profile, policy);
}
test('each shared level fixes new lots within each month, moves up and down, and leaves carried holdings intact',()=>{
  for (const trialPreset of ['defensive','balanced','profit']) {
    const policy = { ...options, trialPreset };
    const result = replayTo(6,{},prefs,policy);
    assert.equal(result.resolved,true);
    assert.equal(result.daily[2].equity_diagnostic,2_050_000);
    assert.equal(result.daily[3].equity_diagnostic,1_990_000);
    assert.equal(result.daily[5].equity_diagnostic,1_990_000);
    assert.deepEqual(result.orders.map(o=>o.entry_cost),[100_000,200_000,200_000,100_000]);
    const positions = [...result.trades,...Object.values(result.open_positions)];
    assert.deepEqual(positions.map(p=>p.shares),[100,200,200,100]);
    assert.deepEqual(result.monthly_order,{base_shares:100,per_order_cap_yen:340000});
  }
});
test('next-session sizing matches the replay even at year-end or when no order is pending',()=>{
  for (const [i,shares] of [[1,100],[2,200],[3,200],[5,100]]) {
    const result = replayTo(i);
    const next = plannedHoldingExit(calendar[i],calendar[i],2);
    assert.equal(next,calendar[i+1]);
    for (const signals of [[],[intent('5555',i)]]) {
      const entry = plan(result,next,signals);
      assert.equal(entry.monthly_sizing,true);
      assert.equal(entry.base_shares,shares);
      assert.equal(entry.per_order_cap_yen,shares*3400);
      if (signals.length) assert.equal(entry.rows[0].max_opening_yen,3400);
      else assert.deepEqual(entry.rows,[]);
    }
  }
});
test('the exact boundary counts payment-day dividends, does not count pending dividends, and has a one-lot floor',()=>{
  const pay = {symbol:'1111',name:'Example',ex:calendar[2],pay:calendar[3],yen:100};
  const flat = { get:()=>quote(1000) };
  for(const [start,expected] of [[1_989_999,100],[1_990_000,200],[2_980_000,300],[500_000,100]]){
    const profile = {...prefs,initial_cash_yen:start};
    const data = {quotes:flat,intents:[intents[0]],dividends:[pay]};
    const pre = replayTo(2,data,profile);
    assert.equal(pre.metrics.dividendIncome,0);
    assert.equal(plan(pre,calendar[3],[],profile).base_shares,Math.max(1,Math.floor(start/1e6))*100);
    const post = replayTo(5,data,profile);
    assert.equal(post.metrics.dividendIncome,(start>=2e6?200:100)*pay.yen);
    assert.equal(plan(post,calendar[6],[],profile).base_shares,expected);
    assert.equal(replayTo(6,data,profile).monthly_order.base_shares,expected);
  }
});
test('the price ceiling stays at 3,400 yen and insufficient cash cannot trigger a smaller fallback purchase',()=>{
  const profile = {...prefs,initial_cash_yen:2e6};
  const prices = [3400.01,3400,3400,3300];
  const pending = prices.map((_,i)=>intent(String(1000+i),0,4-i));
  const result = replayTo(1,{intents:pending,quotes:{get:s=>quote(prices[Number(s)-1000])}},profile);
  assert.deepEqual(result.orders.map(o=>o.status),['LOT_EXCEEDS_ALLOCATION','FILLED','FILLED','CASH_INSUFFICIENT']);
  assert.equal(result.daily[1].cash,640000);
  const entry = plan(result,calendar[2],[intent('5555',1)],profile);
  assert.equal(entry.base_shares,200);
  assert.equal(entry.rows[0].max_opening_yen,3200);
});
test('a split adjusts held shares without rewriting the original purchase',()=>{
  const result = replayTo(3,{intents:[intents[0]],quotes:{get:(_,day)=>quote(1000,1000,day>=calendar[2]?2:1)}});
  assert.equal(result.open_positions['1111'].shares,200);
  assert.equal(result.open_positions['1111'].entry_shares,100);
  assert.equal(result.open_positions['1111'].entry_cost,100000);
  assert.equal(result.metrics.endEquity,prefs.initial_cash_yen);
});
test('missing month-end values never unlock purchases using a later mark',()=>{
  const data = {quotes:{get:(s,date)=>date===calendar[2]?null:quotes.get(s,date),decisionSkipped:()=>true}};
  const result = replayTo(3,data);
  assert.equal(result.resolved,false);
  assert.ok(result.unresolved.some(x=>x.reason==='MONTH_END_EQUITY_UNAVAILABLE'));
  assert.equal(result.orders.at(-1).status,'HALTED_UNRESOLVED');
  assert.deepEqual(plan(result,calendar[4]),{available:false,rows:[]});
});
test('personal and archived simulations retain fixed sizes and cannot supply a stale cached shared plan',()=>{
  for(const policy of [{},{trialPreset:'defensive',legacyProjection:true}]){
    assert.deepEqual(replayTo(5,{},prefs,policy),replayTo(5,{},prefs,{...policy,monthlySizing:true}));
  }
  const runtime = createDatasetRuntime({calendar,intents,episodes:intents,watches:intents,
    limits:{identityUnverifiedBefore:{},completeThrough:calendar.at(-1)}},quotes);
  const fixed = runtime.simulate(prefs,{trialPreset:'profit'});
  assert.equal(fixed.orders[1].entry_cost,100000);
  assert.throws(()=>plan(fixed,'2027-02-02'),/sizing_mismatch/);
  const model = runtime.simulate(prefs,options);
  assert.equal(model.orders[1].entry_cost,200000);
  assert.deepEqual(runtime.currentPortfolio(prefs,calendar.at(-1),{...options,fullResult:fixed}).result,model);
  assert.deepEqual(runtime.simulate(prefs,{trialPreset:'profit'}),fixed);
  assert.deepEqual(runtime.currentPortfolio(prefs,calendar.at(-1),{trialPreset:'profit',fullResult:model}).result,fixed);
});

test('monthly notices reuse the replay and next-session order only at a changed month boundary',()=>{
  const {monthlyOrderChange}=require('../weak-early-beta-gate/scripts/prepare-new-a-entry-plan.cjs');
  const sha='a'.repeat(64);
  const make=(result,next)=>{
    const asOf=result.period[1], entry=plan(result,next,[]);
    return monthlyOrderChange(result,entry,{resolved:true,as_of:asOf,snapshot_sha256:sha},asOf,next,sha);
  };
  const up=make(replayTo(2),calendar[3]).monthly_order_change;
  assert.equal(up.previous_base_shares,100);assert.equal(up.base_shares,200);
  assert.equal(up.previous_per_order_cap_yen,340000);assert.equal(up.per_order_cap_yen,680000);
  assert.deepEqual(make(replayTo(1),calendar[2]),{});
  const down=make(replayTo(5),calendar[6]).monthly_order_change;
  assert.equal(down.previous_base_shares,200);assert.equal(down.base_shares,100);
  const jump=replayTo(2,{quotes:{get:(_,day)=>quote(1000,day===calendar[2]?15000:1000)}});
  const multi=make(jump,calendar[3]).monthly_order_change;
  assert.equal(multi.previous_base_shares,100);assert.equal(multi.base_shares,300);
  assert.deepEqual(monthlyOrderChange(jump,{available:false},{resolved:false},calendar[2],calendar[3],sha),{});
  const entry=plan(jump,calendar[3],[]), assets={resolved:true,as_of:calendar[2],snapshot_sha256:sha};
  assert.deepEqual(monthlyOrderChange({...jump,monthly_order:{base_shares:300,per_order_cap_yen:1020000}},
    entry,assets,calendar[2],calendar[3],sha),{});
  assert.throws(()=>monthlyOrderChange(jump,{...entry,next_session:calendar[4]},assets,
    calendar[2],calendar[3],sha),/monthly_change_context/);
  assert.throws(()=>monthlyOrderChange({...jump,monthly_order:{base_shares:100,per_order_cap_yen:1}},
    entry,assets,calendar[2],calendar[3],sha),/monthly_change_order/);
});
