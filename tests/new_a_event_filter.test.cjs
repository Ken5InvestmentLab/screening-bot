'use strict';
const assert = require('node:assert/strict');
const { test } = require('node:test');
const { classify, prepareCalendar, nextNoticeCounts, winRates, settledWinRate } =
  require('../weak-early-beta-gate/scripts/event-calendar.cjs');

const earlier = '2026-12-25', trigger = '2026-12-28', entry = '2026-12-29';
const tomorrow = '2026-12-30', exit = '2027-01-04';
const rights = (date,benefit='dividend') => ({kind:'rights',date,benefit});
const earnings = (date,time) => ({kind:'earnings',date,...(time?{time}:{})});
const observe = (symbol,observed,events,coverage=['rights','earnings']) => ({symbol,observed,events,coverage});
const intent = (symbol,trigger_date=trigger) => ({symbol,trigger_date,candidate_date:earlier,episode_id:1});
const candidate = (symbol,session=trigger,reference_entry_date=entry) =>
  ({...intent(symbol,session),kind:'ENTRY_CANDIDATE',session,reference_entry_date});
function fixture(mask=0, observations=[], options={}) {
  const dates = options.dates ?? [earlier,trigger];
  const as_of = dates.at(-1), source = {as_of,revision:1}, next = options.next ?? entry;
  const input = {schema:'CLOUD_MEMBER_EVENTS_V1',historyThrough:options.through ?? trigger,
    historical:options.historical ?? [],observations,source};
  const candidates = ['7128','407A','1234'].map(symbol=>candidate(symbol,as_of,next));
  const data = {runtime:{input:{intents:options.intents ?? candidates.map(e=>intent(e.symbol,as_of))},quotes:{}},
    current:{as_of,events:[...candidates,{session:as_of,symbol:'7128',kind:'WATCH_STARTED'}]}};
  const level = prepareCalendar(input,source,dates,next,mask);
  return { data, active:level(data,options.sessions ?? 3), level };
}
test('ex dates include both opens, while purchases on the ex date do not earn the payment',()=>{
  for (const [day,value] of [[earlier,null],[trigger,null],[entry,true],[tomorrow,false],[exit,false],['2027-01-05',null]]) {
    const fact = classify(rights(day),entry,exit);
    if (value === null) assert.equal(fact,null);
    else assert.deepEqual(fact,{...rights(day),purchaseDay:value,bit:1});
  }
});
test('earnings at the opening boundaries, uncertain exit times and completed releases',()=>{
  for (const [date,time,expected] of [[trigger,'16:00',null],[entry,'09:00',null],[entry,'09:00:01',2],
    [entry,null,2],[tomorrow,'08:30',2],[exit,'08:59:59',2],[exit,'09:00',null],[exit,'15:00',null],[exit,null,0]]) {
    assert.equal(classify(earnings(date,time),entry,exit)?.bit ?? null,expected);
  }
  assert.equal(classify({...earnings(tomorrow),released:true},entry,exit),null);
  assert.throws(()=>classify(earnings(tomorrow,'24:00'),entry,exit));
  assert.throws(()=>classify(rights(tomorrow,'unknown'),entry,exit));
  assert.throws(()=>classify(rights('2026-02-30'),entry,exit));
});
test('filters precede allocation and leave watch records and the input intact',()=>{
  const events=[observe('7128',trigger,[rights(entry,'both')]),observe('407A',trigger,[earnings(exit,'08:30')])];
  const accepted=[['7128','407A','1234'],['407A','1234'],['7128','1234'],['1234']];
  for (const mask of [0,1,2,3]) {
    const {active,data}=fixture(mask,events);
    assert.deepEqual(active.current.events.filter(e=>e.kind==='ENTRY_CANDIDATE').map(e=>e.symbol),accepted[mask]);
    assert.deepEqual(active.runtime.input.intents.map(e=>e.symbol),accepted[mask]);
    assert.equal(active.current.events.at(-1).kind,'WATCH_STARTED');
    assert.equal(data.current.events.length,4);
    assert.equal(data.runtime.input.intents.length,3);
  }
});
test('cards use the last trading day, not a calendar subtraction, and unknown is distinct from clear',()=>{
  const {active}=fixture(0,[observe('7128',trigger,[rights(entry,'both')]),
    observe('407A',trigger,[rights(exit),earnings(tomorrow,'13:00')])]);
  const dayOne=active.schedule('7128',entry);
  assert.match(dayOne,/<b>開始日は権利落ち　12\/29（火）<\/b><span>配当・優待対象外/);
  assert.match(dayOne,/<small>権利付最終日　12\/28（月）<\/small>/);
  assert.doesNotMatch(dayOne,/<details|<summary/);
  assert.match(active.schedule('407A',entry),/決算発表　12\/30（水） 13:00.*権利付最終日　12\/30（水）.*保有中・配当対象.*権利落ち日　1\/4（月）/);
  assert.match(active.schedule('1234',entry),/日程未確認/);
  assert.equal(fixture(0,[observe('1234',trigger,[])]).active.schedule('1234',entry),'');
});
test('updates affect open cards but do not retroactively change a verified order',()=>{
  const opts={dates:[earlier,trigger,entry],next:tomorrow,intents:[intent('7128'),intent('407A')]};
  const {active}=fixture(3,[observe('7128',trigger,[]),observe('407A',trigger,[earnings(tomorrow)]),
    observe('7128',entry,[rights(entry),earnings(tomorrow)]),observe('407A',entry,[])],opts);
  assert.deepEqual(active.runtime.input.intents.map(row=>row.symbol),['7128']);
  assert.doesNotMatch(active.schedule('7128',entry),/権利落ち/);
  assert.match(active.schedule('7128',entry),/決算発表/);
  assert.equal(active.schedule('407A',entry),'');
  const finished=fixture(0,[observe('7128',entry,[{...earnings(entry),released:true}])],opts);
  assert.equal(finished.active.schedule('7128',entry),'');
});
test('historical comparisons use actual dates only before the frozen live boundary',()=>{
  const f=fixture(3,[],{dates:[earlier,trigger,entry],next:tomorrow,through:entry,
    historical:[{...rights(entry),symbol:'7128'}],intents:[intent('7128'),intent('407A'),intent('7128',entry)]});
  assert.deepEqual(f.active.runtime.input.intents,[intent('407A'),intent('7128',entry)]);
  assert.throws(()=>fixture(4));
  assert.throws(()=>fixture(0,[observe('7128',entry,[])]));
  assert.throws(()=>fixture(0,[observe('7128',trigger,[]),observe('7128',trigger,[])]));
  assert.throws(()=>fixture(0,[observe('7128',trigger,[{...earnings(entry),released:true}])]));
  assert.throws(()=>fixture(0,[observe('7128',trigger,[earnings(entry,'<script>')])]));
});
test('win rates exclude ties independently for both measures, for every event mask',()=>{
  const trade=(symbol,profit)=>({symbol,entry_date:entry,exit_date:exit,profit});
  const result={resolved:true,trades:[trade('0001',-100),trade('0002',-50),trade('0003',0),
    trade('0004',100),trade('0005',-1e-9),trade('0006',-300)],
    dividends:[{symbol:'0001',ex:exit,amount:100},{symbol:'0002',ex:tomorrow,amount:100},
      {symbol:'0003',ex:entry,amount:300},{symbol:'0006',ex:'2027-01-05',amount:400}]};
  assert.equal(settledWinRate(result,true),2/3);
  assert.equal(settledWinRate(result,false),1/4);
  for (const mask of [0,2]) assert.deepEqual(winRates(result,mask),[['配当込み勝率',66.67],['株価のみの勝率',25]]);
  for (const mask of [1,3]) assert.deepEqual(winRates(result,mask),[['勝率',66.67]]);
  assert.deepEqual(winRates({resolved:true,trades:[trade('0001',0)]},0),[['配当込み勝率',null],['株価のみの勝率',null]]);
  assert.deepEqual(winRates({resolved:false},1),[['勝率',null]]);
  const tied={resolved:true,trades:Array.from({length:796},(_,i)=>trade('0001',i<420?1:i<783?-1:0))};
  assert.deepEqual(winRates(tied,1),[['勝率',53.64]]);
});
test('the private digest mirrors visible entries, standby events, open holdings and scheduled exits',()=>{
  const {active}=fixture(0,[observe('7128',trigger,[rights(entry,'both')]),
    observe('407A',trigger,[earnings(entry,'14:00')]),observe('1234',trigger,[rights(entry)]),
    observe('5678',trigger,[rights(entry),earnings(entry,'10:00')])]);
  const model={resolved:true,period:[earlier,trigger],open_positions:{'5678':{entry_date:earlier}}};
  const plan={available:true,as_of:trigger,next_session:entry,
    rows:active.runtime.input.intents.map((e,i)=>({...e,status:['PLANNED_CONDITIONAL','DAILY_CAP_STANDBY','CAPACITY'][i]}))};
  assert.deepEqual(nextNoticeCounts(active,model,plan,entry,3),{entry:3,entry_ex:2,exit:1,rights:0,earnings:1});
  assert.equal(nextNoticeCounts(active,{...model,resolved:false},plan,entry,3),null);
  assert.equal(nextNoticeCounts(active,model,null,entry,3),null);
  assert.equal(nextNoticeCounts(active,model,{...plan,rows:[]},entry,3),null);
  assert.equal(nextNoticeCounts(active,model,plan,null,3),null);
});
function preview(active,dates,next_session,open_positions={}) {
  const as_of=dates.at(-1);
  const model={resolved:true,period:dates,open_positions};
  const plan={available:true,as_of,next_session,
    rows:active.runtime.input.intents.map(e=>({...e,status:'PLANNED_CONDITIONAL'}))};
  return nextNoticeCounts(active,model,plan,next_session,3);
}
test('an exit at the open only counts confirmed pre-open earnings, without losing other scheduled announcements',()=>{
  for (const mask of [0,1,2,3]) {
    for (const [time,count] of [[undefined,0],['08:59',1],['09:00',0],['15:30',0]]) {
      const {active}=fixture(mask,[observe('5678',trigger,[earnings(entry,time)])]);
      const counts=preview(active,[earlier,trigger],entry,{'5678':{entry_date:earlier}});
      assert.equal(counts.earnings,count);
      assert.equal(counts.exit,1);
    }
    const {active}=fixture(mask,[observe('5678',trigger,[earnings(entry)])]);
    const held=preview(active,[earlier,trigger],entry,{'5678':{entry_date:trigger}});
    assert.equal(held.earnings,1);
    assert.equal(held.exit,0);
  }
});
test('Friday evening covers Monday cum-rights for entrants and existing holdings, including an ex-open exit',()=>{
  const dates=['2026-12-24',earlier];
  const observations=[observe('7128',earlier,[rights(entry)]),observe('5678',earlier,[rights(entry,'both')]),
    observe('5000',earlier,[rights(entry)]),observe('407A',earlier,[earnings(trigger,'13:00')])];
  const positions={'5678':{entry_date:earlier},'5000':{entry_date:dates[0]}};
  for (const mask of [0,1,2,3]) {
    const {active}=fixture(mask,observations,{dates,next:trigger,through:earlier});
    assert.match(active.schedule('5678',earlier),/権利付最終日　12\/28（月）.*権利落ち日　12\/29（火）/);
    assert.equal(active.schedule('5000',dates[0]),''); // exits at the cum-rights open
    assert.deepEqual(preview(active,dates,trigger,positions),{
      entry:3-Number(!!(mask&1))-Number(!!(mask&2)),entry_ex:0,exit:1,
      rights:mask&1?1:2,earnings:mask&2?0:1});
  }
});
test('an ex-day entry is marked once on the candidate and the cum-rights reminder is never repeated',()=>{
  const dates=[earlier,trigger];
  const observations=[observe('7128',trigger,[rights(entry,'both')]),observe('5678',trigger,[rights(entry)])];
  for (const mask of [0,1,2,3]) {
    const {active}=fixture(mask,observations);
    const held=active.schedule('5678',earlier);
    assert.match(held,/<b>権利落ち日　12\/29（火）.*保有中・配当対象.*権利付最終日　12\/28（月）/);
    assert.doesNotMatch(held,/開始日は権利落ち/);
    assert.deepEqual(preview(active,dates,entry,{'5678':{entry_date:earlier}}),
      {entry:mask&1?2:3,entry_ex:mask&1?0:1,exit:1,rights:0,earnings:0});
  }
});
test('the last session before the new year uses the January ex date and rejects incorrect or unknown sessions',()=>{
  const dates=[earlier,trigger,entry];
  const {active}=fixture(0,[observe('7128',entry,[rights(exit)]),observe('407A',entry,[rights(tomorrow)])],
    {dates,next:tomorrow});
  assert.deepEqual(preview(active,dates,tomorrow),{entry:3,entry_ex:1,exit:0,rights:1,earnings:0});
  assert.match(active.schedule('7128',tomorrow),/権利付最終日　12\/30（水）.*権利落ち日　1\/4（月）/);
  for (const [asOf,next] of [[entry,exit],[tomorrow,'2026-12-31'],['2027-12-29','2027-12-30']]) {
    const f=fixture(0,[],{dates:[asOf],next});
    assert.equal(preview(f.active,[asOf],next),null);
  }
});
