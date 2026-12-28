'use strict';
const { test } = require('node:test');
const assert = require('node:assert/strict');
const { replay, planNextEntries } = require('../weak-early-beta-gate/scripts/new-a-ui-source/engine/finite-engine.cjs');
const { DEFAULTS, SHARED_TRIAL_DEFAULTS, OPEN_EXIT_POLICY } = require('../weak-early-beta-gate/src/new-a-preferences.ts');
const prefs = {price_cap_yen:null,exit_endpoint:'d6_open',base_shares:100,cost_percent:0,year_scope:'all',allocation:'all',initial_cash_yen:1000000,max_positions:2,per_order_cap_yen:500000};
const calendar=['2026-11-02','2026-11-03','2026-11-04','2026-11-05','2026-11-06','2026-11-09','2026-11-10','2026-11-11','2026-11-12'];
const intent=(symbol,candidate_date,trigger_date)=>({symbol,candidate_date,trigger_date,priority_score:1,episode_id:1});
const intents=[intent('1111',calendar[0],calendar[0]),intent('2222',calendar[1],calendar[7]),intent('3333',calendar[2],calendar[7])];
const quote={open:100,high:101,low:99,close:100,actual_close:100,volume:10,actual_volume:10,source_usable:true};
const quotes={get:()=>quote};
test('shared orders use the same 340,000 yen limit in every mode without changing personal defaults',()=>{
 const shared=SHARED_TRIAL_DEFAULTS;
 assert.deepEqual(shared,{...DEFAULTS,price_cap_yen:null,initial_cash_yen:1_000_000,max_positions:10,per_order_cap_yen:340_000});
 assert.equal(DEFAULTS.per_order_cap_yen,500_000);
 assert.equal(shared.base_shares,100);
 const pending=[intent('1111',calendar[0],calendar[1])];
 for(const trialPreset of ['defensive','balanced','profit']){
  const options={trialPreset,exitPolicy:OPEN_EXIT_POLICY};
  const result=replay({calendar:calendar.slice(0,2),intents:pending,quotes},shared,options);
  result.period=calendar.slice(0,2);
  for(const [cash,limit] of [[1_000_000,3400],[340_000,3400],[339_900,3399]]){
   result.daily.at(-1).cash=cash;
   const plan=planNextEntries({asOf:calendar[1],nextSession:calendar[2],intents:pending,result,
    quotes:{get:(_,date)=>{assert.ok(date<=calendar[1]);return quote;}}},shared,options);
   assert.deepEqual(plan.rows.map(r=>[r.status,r.max_opening_yen]),[['PLANNED_CONDITIONAL',limit]]);
  }
  for(const [open,status] of [[3399,'FILLED'],[3400,'FILLED'],[3401,'LOT_EXCEEDS_ALLOCATION']]){
   const actual=replay({calendar:calendar.slice(0,3),intents:pending,quotes:{get:(_,day)=>day===calendar[2]
    ? {...quote,open,high:open+1,low:open-1,close:open,actual_close:open}:quote}},shared,options);
   assert.deepEqual(actual.orders.map(r=>r.status),[status]);
   if(status==='FILLED')assert.equal(actual.orders[0].entry_cost,open*100);
  }
 }
});
function before(){const result=replay({calendar:calendar.slice(0,-1),intents,quotes},prefs,{trialPreset:'profit'});return {...result,period:[calendar[0],calendar[7]]};}
test('next-session monthly lots match the replay across New Year, including cash-limited and rejected rows',()=>{
 const days=['2026-12-29','2026-12-30','2027-01-04','2027-01-05','2027-01-06'];
 const signals=['1111','2222','3333','4444'].map((symbol,i)=>intent(symbol,days[i],days[i]));
 const options={trialPreset:'profit',exitPolicy:OPEN_EXIT_POLICY,monthlySizing:true};
 const prices={get(symbol,day){
  const open={1111:1000,2222:3400,3333:1100,4444:100}[symbol];
  // December closes at 2,000,000 yen including the first holding. It falls back
  // to 1,000,000 at the next close, without changing January's new entries.
  const close=symbol==='1111'&&day===days[1]?11000:open;
  return {...quote,open,high:Math.max(open,close)+1,low:open-1,close,actual_close:close};
 }};
 function through(i){
  const dates=days.slice(0,i+1);
  return {...replay({calendar:dates,intents:signals.slice(0,i+1),quotes:prices},SHARED_TRIAL_DEFAULTS,options),
   period:[dates[0],dates.at(-1)]};
 }
 for(const [i,limit] of [[1,3400],[2,1100],[3,null]]){
  const result=through(i);
  assert.equal(result.daily.at(-1).equity_diagnostic,i===1?2_000_000:1_000_000);
  const plan=planNextEntries({asOf:days[i],nextSession:days[i+1],intents:signals.slice(0,i+1),result,
   quotes:{get:()=>assert.fail('next opening price is unknown')}},SHARED_TRIAL_DEFAULTS,options);
  assert.equal(plan.monthly_sizing,true);
  assert.equal(plan.base_shares,200);
  assert.equal(plan.per_order_cap_yen,680_000);
  assert.deepEqual(plan.rows.map(row=>[row.status,row.max_opening_yen]),
   [[limit===null?'CASH_INSUFFICIENT':'PLANNED_CONDITIONAL',limit]]);
  const actual=through(i+1);
  assert.equal(actual.orders.at(-1).status,limit===null?'CASH_INSUFFICIENT':'FILLED');
  assert.equal(actual.open_positions['1111'].shares,100);
  if(limit!==null)assert.equal(actual.open_positions[signals[i].symbol].shares,plan.base_shares);
 }
});
test('evening plan and actual replay share the same slot priority including same-open exits',()=>{
 const result=before();assert.equal(Object.keys(result.open_positions).length,1);
 const plan=planNextEntries({asOf:calendar[7],nextSession:calendar[8],intents,result,
  quotes:{get:(symbol,day)=>{assert.ok(day<=calendar[7],'future quote must never be read');return quote;}}},prefs);
 assert.deepEqual(plan.rows.map(r=>[r.symbol,r.status]),[['2222','PLANNED_CONDITIONAL'],['3333','CAPACITY']]);
 const actual=replay({calendar,intents,quotes},prefs,{trialPreset:'profit'});
 assert.deepEqual(actual.orders.filter(r=>r.order_date===calendar[8]).map(r=>[r.symbol,r.status]),[['3333','CAPACITY'],['2222','FILLED']]);
 assert.equal(actual.trades[0].exit_date,calendar[8]);
 assert.equal(Object.keys(actual.open_positions).length,1);
});
test('plans remain conditional on unknown opening prices and remaining cash',()=>{
 const result=before();result.daily.at(-1).cash=12345;
 const plan=planNextEntries({asOf:calendar[7],nextSession:calendar[8],intents,result,quotes},prefs);
 assert.equal(plan.rows[0].status,'PLANNED_CONDITIONAL');assert.equal(plan.rows[0].max_opening_yen,123.45);
 assert.equal(plan.rows[1].max_opening_yen,null);
});
test('unresolved or stale accounts do not produce an affirmative plan',()=>{
 for(const result of [{...before(),resolved:false},{...before(),period:[calendar[0],calendar[6]]}]){
  assert.deepEqual(planNextEntries({asOf:calendar[7],nextSession:calendar[8],intents,result,quotes},prefs),{available:false,rows:[]});
 }
});
test('daily cap is a conditional standby and duplicate holdings are explicitly excluded',()=>{
 const result={...before(),open_positions:{},daily:[{date:calendar[7],cash:1000000}]};
 const many=['2222','3333','4444','5555'].map(s=>intent(s,calendar[1],calendar[7]));
 const plan=planNextEntries({asOf:calendar[7],nextSession:calendar[8],intents:many,result,quotes},{...prefs,max_positions:10});
 assert.deepEqual(plan.rows.map(r=>r.status),['PLANNED_CONDITIONAL','PLANNED_CONDITIONAL','PLANNED_CONDITIONAL','DAILY_CAP_STANDBY']);
 result.open_positions={'2222':{}};
 assert.equal(planNextEntries({asOf:calendar[7],nextSession:calendar[8],intents:many,result,quotes},{...prefs,max_positions:10}).rows[0].status,'DUPLICATE_HELD');
});
