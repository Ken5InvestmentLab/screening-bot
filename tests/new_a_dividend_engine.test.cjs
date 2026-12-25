'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const {replay} = require('../weak-early-beta-gate/scripts/new-a-ui-source/engine/finite-engine.cjs');
const {createDatasetRuntime} = require('../weak-early-beta-gate/scripts/new-a-ui-source/engine/dataset-runtime.cjs');

const days = ['2025-12-22','2025-12-23','2025-12-24','2025-12-25','2025-12-26','2025-12-29',
  '2025-12-30','2026-01-05','2026-01-06','2026-01-07','2026-01-08','2026-01-09'];
const prefs = {initial_cash_yen:10000,max_positions:3,per_order_cap_yen:12000,base_shares:100,
  cost_percent:0,price_cap_yen:null,exit_endpoint:'d6_open',year_scope:'all',allocation:'all'};
const options = {trialPreset:'balanced'};
const intent = (symbol,day) => ({symbol,candidate_date:days[day],trigger_date:days[day],episode_id:1,priority_score:1});
const ex = {symbol:'1111',name:'Example',ex:days[5],pay:days[7],yen:10.25};
function input(dividends, {split=null,intents=[intent('1111',0)]}={}) {
 const quotes = {get(symbol,day) {
  const price = symbol==='1111'?100:110;
  const factor = split!==null&&day>=days[split]?2:1;
  return {open:price,close:price,high:price+1,low:price-1,actual_close:price/factor,
   volume:100,actual_volume:100,source_usable:true};
 }};
 return {calendar:days,quotes,intents,dividends};
}
test('ex-day exit retains rights after sale and posts once at the payment close',()=>{
 const data = input([ex, {...ex}],{intents:[intent('1111',0),intent('2222',6),intent('3333',7)]});
 const result = replay(data,prefs,options);
 assert.equal(result.resolved,true);
 assert.equal(result.trades[0].exit_date,ex.ex);
 assert.deepEqual(result.dividends,[{...ex,entitledOn:days[4],booked:ex.pay,shares:100,amount:1025}]);
 assert.deepEqual(result.orders.map(row=>row.status),['FILLED','CASH_INSUFFICIENT','FILLED']);
 assert.deepEqual(result.daily.slice(6,9).map(row=>row.cash),[10000,11025,25]);
 assert.equal(result.metrics.netProfit,1025);
 assert.equal(result.metrics.dividendIncome,1025);
 assert.equal(result.metrics.realizedProfit,0);
 assert.equal(result.metrics.unrealizedProfit,0);
 assert.deepEqual(result.yearly.map(y=>[y.year,y.dividendIncome,y.markedNetProfit]),[[2025,0,0],[2026,1025,1025]]);
});
test('entitlement excludes ex-day purchases and earlier exits, and respects pre-ex splits only',()=>{
 for(const day of [1,6]){
  const result=replay(input([{...ex,ex:days[day]}]),prefs,options);
  assert.deepEqual(result.dividends,[]);
  assert.equal(result.metrics.dividendIncome,0);
 }
 for(const [split,shares] of [[4,200],[5,100],[6,100]]){
  const result=replay(input([ex],{split}),prefs,options);
  assert.equal(result.dividends[0].shares,shares);
  assert.equal(result.metrics.netProfit,shares*ex.yen);
 }
});
test('two entitlements share a payment day without posting early, late or twice',()=>{
 const a={...ex,ex:days[2],pay:'2026-01-03',yen:8.2};
 const b={...ex,ex:days[3],pay:'2026-01-03',yen:0.29};
 const result=replay(input([a,b,{...ex,pay:'2026-02-20'}]),prefs,options);
 assert.deepEqual(result.dividends.map(d=>[d.booked,d.amount]),[[days[7],820],[days[7],29]]);
 assert.equal(result.daily[6].cash,10000);
 assert.equal(result.metrics.dividendIncome,849);
 assert.equal(result.metrics.endEquity,10849);
});
test('invalid payment facts and conflicting revisions never inflate cash',()=>{
 for(const change of [{ex:'2025-12-27'},{pay:'2026-02-29'},{pay:ex.ex},{yen:-1},{pay:null},{symbol:1111},{name:''}]){
  assert.throws(()=>replay(input([{...ex,...change}]),prefs,options),/dividend/);
 }
 assert.throws(()=>replay(input([ex,{...ex,yen:10}]),prefs,options),/dividend_conflict/);
});
test('runtime cache and standalone periods isolate income and preserve frozen projection',()=>{
 const {intents,quotes}=input();
 const rt=createDatasetRuntime({calendar:days,intents,episodes:intents,watches:intents,
  limits:{identityUnverifiedBefore:{},completeThrough:days.at(-1)}},quotes);
 const noFeed=rt.simulate(prefs,options);
 assert(!Object.hasOwn(noFeed,'dividends'));
 assert(!Object.hasOwn(noFeed.metrics,'dividendIncome'));
 assert(!Object.hasOwn(noFeed.yearly[0],'dividendIncome'));
 const withFeed={...options,dividends:[ex]};
 const actual=rt.simulate(prefs,withFeed);
 assert.equal(actual.metrics.dividendIncome,1025);
 actual.dividends[0].amount=0;
 assert.equal(rt.currentPortfolio(prefs,days.at(-1),withFeed).result.dividends[0].amount,1025);
 assert.equal(rt.simulate(prefs,{...options,dividends:[{...ex,yen:12}]}).metrics.dividendIncome,1200);
 assert.deepEqual(rt.simulate(prefs,options),noFeed);
 assert.equal(rt.currentPortfolio(prefs,days.at(-1),{...withFeed,fullResult:noFeed}).result.metrics.dividendIncome,1025);
 assert.deepEqual(rt.currentPortfolio(prefs,days.at(-1),{...options,fullResult:actual}).result,noFeed);
 assert.deepEqual(rt.simulate(prefs,{...withFeed,legacyProjection:true}),rt.simulate(prefs,{...options,legacyProjection:true}));
 assert.deepEqual(rt.simulateLatestYear(prefs,withFeed).dividends,[]);
});
