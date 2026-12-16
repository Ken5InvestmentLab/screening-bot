'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const {createHash} = require('node:crypto');
const {execFileSync} = require('node:child_process');
const {nextSessionExits} = require('../weak-early-beta-gate/scripts/prepare-new-a-entry-plan.cjs');
const {SHARED_TRIAL_DEFAULTS, OPEN_EXIT_POLICY} = require('../weak-early-beta-gate/src/new-a-preferences.ts');
const {createDatasetRuntime} = require('../weak-early-beta-gate/scripts/new-a-ui-source/engine/dataset-runtime.cjs');

const days = ['2026-12-07','2026-12-08','2026-12-09','2026-12-10','2026-12-11','2026-12-14','2026-12-15','2026-12-16'];
const asOf = days.at(-1), next = '2026-12-17', snapshot = 'b'.repeat(64);
const quote = {open:400,high:402,low:398,close:401,actual_close:401,volume:1000,actual_volume:1000,source_usable:true};
const intent = (symbol,trigger_date=days[0],episode_id=1) =>
 ({symbol,trigger_date,candidate_date:trigger_date,episode_id,priority_score:1});
const force = {symbol:'125A',confirmed_on:asOf,exit_date:next,reason:'上場廃止決定'};
const unavailable = {next_session_exits_status:'UNAVAILABLE'};
const expected = symbols => ({next_session_exits:{session:next,symbols,snapshot_sha256:snapshot}});

function source(intents, restrictionExitActions=[], calendar=days) {
 return {source_version:'d'.repeat(64),calendar:[...calendar],intents,episodes:intents,watches:[],
  limits:{completeThrough:calendar.at(-1),identityUnverifiedBefore:{},restrictionExitActions}};
}
function select(input, {missing,trialPreset='profit'}={}) {
 const day=input.calendar.at(-1);
 const runtime=createDatasetRuntime(input,{get(symbol,date){
  assert(input.calendar.includes(date) && date<=day,'no future price');
  return missing?.(symbol,date) ? null : quote;
 }});
 const options={trialPreset,exitPolicy:OPEN_EXIT_POLICY};
 const fullResult=runtime.simulate(SHARED_TRIAL_DEFAULTS,options);
 const portfolio=runtime.currentPortfolio(SHARED_TRIAL_DEFAULTS,day,{...options,fullResult});
 return {fullResult,portfolio,input,read:session=>nextSessionExits(portfolio,input,day,session,snapshot)};
}

test('the shared profit account counts the filled opening as day one and matches the next replay',()=>{
 const intents=[intent('970A'),intent('1234'),intent('4400',days[1]),intent('1111',asOf)];
 const {portfolio,read}=select(source(intents));
 const original=structuredClone(portfolio);
 assert.equal(portfolio.result.open_positions['1234'].entry_date,days[1]);
 assert.deepEqual(read(next),expected(['1234','970A']));
 assert.deepEqual(portfolio,original);
 const tomorrow=select(source(intents,[],[...days,next])).portfolio.result;
 assert.deepEqual(tomorrow.trades.map(t=>t.symbol).sort(),['1234','970A']);
 assert(tomorrow.trades.every(t=>t.exit_date===next && t.actual_exit_timing==='OPEN'));
 assert.deepEqual(Object.keys(tomorrow.open_positions).sort(),['1111','4400']);
});

test('only filled and still-open holdings qualify, including a later entry after a settled episode',()=>{
 const more=['2026-11-24','2026-11-25','2026-11-26','2026-11-27','2026-11-30',
  '2026-12-01','2026-12-02','2026-12-03','2026-12-04',...days];
 const s=select(source([intent('1010',more[0]),intent('1010',days[0],2),intent('2020',more[0])],[],more));
 assert.equal(s.portfolio.result.trades.length,2);
 assert.deepEqual(s.read(next),expected(['1010']));
 assert.deepEqual(select(source([intent('1010',more[0])],[],more)).read(next),{});
 assert.deepEqual(select(source([intent('1234',days[2]),intent('4567',asOf)])).read(next),{});
 assert.deepEqual(select(source([])).read(next),{});
 const unfilled=select(source([intent('1234')]),{missing:(_,date)=>date===days[1]});
 assert.equal(unfilled.portfolio.result.orders[0].status,'UNFILLED');
 assert.deepEqual(unfilled.read(next),{});
});

test('the supplied exchange session can follow a long weekend, and the settled position then disappears',()=>{
 const calendar=['2026-11-11','2026-11-12','2026-11-13','2026-11-16','2026-11-17','2026-11-18','2026-11-19','2026-11-20'];
 const intents=[intent('109A',calendar[0])], afterBreak='2026-11-24';
 const s=select(source(intents,[],calendar));
 assert.deepEqual(s.read(afterBreak),{next_session_exits:{session:afterBreak,symbols:['109A'],snapshot_sha256:snapshot}});
 const settled=select(source(intents,[],[...calendar,afterBreak]));
 assert.equal(settled.portfolio.result.trades[0].exit_date,afterBreak);
 assert.deepEqual(settled.read('2026-11-25'),{});
});

test('the confirmed restriction advances an exit only to the supplied verified session',()=>{
 const intents=[intent('125A',days[5]),intent('4123')];
 const s=select(source(intents,[{...force}]));
 const pos=s.portfolio.result.open_positions['125A'];
 assert.equal(pos.exit_i,s.portfolio.result.daily.length);
 assert.equal(pos.forced_exit_reason,force.reason);
 assert.deepEqual(s.read(next),expected(['125A','4123']));
 assert.deepEqual(s.read('2026-12-18'),unavailable);
 s.input.limits.restrictionExitActions=[];
 assert.deepEqual(s.read(next),unavailable);
 const other=select(source(intents,[{...force}]));
 other.portfolio.result.open_positions['125A'].restriction_confirmed_on=days[5];
 assert.deepEqual(other.read(next),unavailable);
 const later=select(source(intents,[{...force,confirmed_on:next,exit_date:'2026-12-18'}]));
 assert.deepEqual(later.read(next),expected(['4123']));
});

test('standalone latest-year account uses the selected period and does not inherit unresolved prior holdings',()=>{
 const prior=['2025-12-29','2025-12-30'];
 const s=select(source([intent('1200',prior[0]),intent('1234')],[],[...prior,...days]),
  {missing:(symbol,date)=>symbol==='1200' && date===days[0]});
 assert.equal(s.fullResult.resolved,false);
 assert.equal(s.portfolio.basis,'LATEST_YEAR_STANDALONE');
 assert.deepEqual(s.read(next),expected(['1234']));
 s.portfolio.basis='SAVED_SCOPE';
 assert.deepEqual(s.read(next),unavailable);
});

test('incomplete calendars or unresolved accounts remain unavailable, never an empty list',()=>{
 const s=select(source([intent('1234')]));
 for(const session of ['',null,asOf,'2026-12-19','2026-12-32','not a date'])assert.deepEqual(s.read(session),unavailable);
 assert.deepEqual(nextSessionExits(s.portfolio,s.input,asOf,next,'bad'),unavailable);
 assert.deepEqual(select(source([intent('1234')]),{missing:(_,date)=>date===asOf}).read(next),unavailable);
 assert.deepEqual(select(source([intent('1234')]),{trialPreset:'balanced'}).read(next),unavailable);
 s.input.calendar.splice(3,1);
 assert.deepEqual(s.read(next),unavailable);
});

test('a stale or contradictory holding blocks the entire optional exit list, even with a valid peer',()=>{
 for(const corrupt of [
  r=>{r.period[0]=days[1];},r=>{r.daily[2].date=days[0];},r=>{r.daily.at(-1).stale_marks=1;},
  r=>{r.daily.at(-1).positions--;},r=>{r.unresolved.push({symbol:'1234'});},r=>{r.resolved=false;},
  r=>{r.metrics.open--;},r=>{r.metrics.fills--;},r=>{r.metrics.unresolvedCount++;},
  r=>{r.trial_policy.exit_sessions=7;},r=>{r.trial_policy.purchase_day_is_one=false;},
  r=>{r.orders[0].status='UNFILLED';},r=>{r.trades.push({symbol:'1234',exit_date:asOf});},
  (_,p)=>{p.entry_i=2;},(_,p)=>{p.entry_date=days[2];},(_,p)=>{p.exit_i='8';},
  (_,p)=>{p.exit_i=7;},(_,p)=>{p.exit_i=9;},(_,p)=>{p.shares=0;},(_,p)=>{p.episode_id++;},
  (_,p)=>{p.forced_exit_reason=force.reason;},(_,p)=>{p.last_mark=0;},
 ]){
  const s=select(source([intent('1234'),intent('5678')]));
  const result=s.portfolio.result;
  corrupt(result,result.open_positions['1234']);
  assert.deepEqual(s.read(next),unavailable,String(corrupt));
 }
});

// Exercise the real CLI with a self-contained, hashed private bundle. No prices past asOf exist.
function makeBundle(t,intents) {
 const dir=fs.mkdtempSync(path.join(os.tmpdir(),'cloud-next-session-exits-'));
 t.after(()=>fs.rmSync(dir,{recursive:true,force:true}));
 const sha=raw=>createHash('sha256').update(raw).digest('hex');
 const part=(kind,rows)=>{
  const name=kind+'-000.json',raw=Buffer.from(JSON.stringify(rows));
  fs.writeFileSync(path.join(dir,name),raw);
  return [{name,bytes:raw.length,rows:rows.length,sha256:sha(raw)}];
 };
 const {episodes,watches,intents:orders,...header}=source(intents);
 const display=Buffer.from(JSON.stringify({schema:'NEW_A_OWNER_DAILY_DISPLAY_V1',as_of:asOf,strategy:'A_BASE',
  audience:'EXISTING_CLOUD_OWNER_ONLY',source_snapshot_sha256:snapshot,events:[],
  monitor_state:{schema:'NEW_A_CURRENT_MONITOR_STATE_V1',strategy:'A_BASE',actual_fills:false,watches:{},pending_references:[]}}));
 const current_daily=part('current_daily',[{schema:'NEW_A_CURRENT_JSON_FRAGMENT_V1',count:1,index:0,
  bytes_total:display.length,display_sha256:sha(display),payload_base64:display.toString('base64')}]);
 const rows=intents.flatMap(e=>days.map(d=>[e.symbol,d,Object.values(quote)]));
 const manifest={schema:'A_BROWSER_PRIVATE_INPUT_V1',audience:'EXISTING_CLOUD_OWNER_ONLY',source_version:header.source_version,
  as_of:asOf,daily_snapshot_sha256:snapshot,input_header:header,live:true,quote_fields:Object.keys(quote),
  quotes:part('quotes',rows),expected_quote_keys:rows.length,
  collections:{current_daily,episodes:part('episodes',episodes),intents:part('intents',orders),watches:part('watches',watches),presentation:[]}};
 fs.writeFileSync(path.join(dir,'manifest.json'),JSON.stringify(manifest));
 return session=>JSON.parse(execFileSync(process.execPath,[require.resolve('../weak-early-beta-gate/scripts/prepare-new-a-entry-plan.cjs'),
  dir,asOf,session,snapshot],{encoding:'utf8',windowsHide:true}));
}

test('verified CLI returns the optional exit fields and preserves the original planning and asset data',t=>{
 const run=makeBundle(t,[intent('921A'),intent('2333',asOf)]);
 const evening=run(next);
 assert.deepEqual(evening.next_session_exits,expected(['921A']).next_session_exits);
 assert(!Object.hasOwn(evening,'next_session_exits_status'));
 assert.deepEqual(evening.rows.map(r=>[r.symbol,r.status]),[['2333','PLANNED_CONDITIONAL']]);
 assert.equal(evening.open_slots,SHARED_TRIAL_DEFAULTS.max_positions-1);
 const unknown=run('');
 assert.equal(unknown.next_session_exits_status,'UNAVAILABLE');
 assert(!Object.hasOwn(unknown,'next_session_exits'));
 assert.deepEqual(unknown.portfolio_assets,evening.portfolio_assets);
 assert.equal(evening.portfolio_assets.resolved,true);
 const noExit=makeBundle(t,[intent('7777',days[1])])(next);
 assert(!Object.hasOwn(noExit,'next_session_exits')&&!Object.hasOwn(noExit,'next_session_exits_status'));
});
