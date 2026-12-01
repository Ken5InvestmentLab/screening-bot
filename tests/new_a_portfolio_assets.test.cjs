const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const context = vm.createContext({module:{exports:{}}});
vm.runInContext(fs.readFileSync(path.join(__dirname,'../weak-early-beta-gate/scripts/new-a-ui-source/assets/finite-controller.js'),'utf8'),context);
const ui = context.module.exports;
const engine = require('../weak-early-beta-gate/scripts/new-a-ui-source/engine/finite-engine.cjs');
const days = ['2026-11-27','2026-11-30','2026-12-01'];
const preferences = {...ui.BASE,initial_cash_yen:1_000_000,price_cap_yen:null};
function model(initial=1_000_000){
 const quotes={get(_symbol,date){const close=100+days.indexOf(date)*10;return {
  open:100,high:close+10,low:90,close,actual_close:close,volume:10000,actual_volume:10000,source_usable:true,
 };}};
 return {...engine.replay({calendar:days,quotes,intents:[{symbol:'1234',candidate_date:days[0],trigger_date:days[0],episode_id:1,priority_score:1}]},
  {...preferences,initial_cash_yen:initial},{trialPreset:'profit'}),period:[days[0],days.at(-1)]};
}
test('assets use the selected real portfolio daily cash and marked holdings',()=>{
 const result=model();const expected=result.daily.at(-1);const assets=ui.portfolioAssets(result,days.at(-1));
 assert.equal(assets.resolved,true);assert.equal(assets.cash,expected.cash);assert.equal(assets.stocks,expected.holdings_value);
 assert.equal(assets.total,expected.cash+expected.holdings_value);assert.equal(assets.initialCash,1_000_000);
 assert.equal(assets.stocks,result.open_positions['1234'].last_mark);
});
test('period and initial funds follow the selected model rather than preferences or another model',()=>{
 const selected=model(2_000_000);selected.period=['2026-01-05',days.at(-1)];
 const html=ui.renderHoldings({preferences,result:model(),dashboard_year:model()}, {model:selected,asOf:days.at(-1)});
 assert.match(html,/試算対象期間 2026-01-05 〜 2026-12-01/);assert.match(html,/当初資金 2,000,000円/);
 assert.match(html,/合計資産/);assert.match(html,/株式資産（時価）/);assert.match(html,/現金資産/);
 assert.doesNotMatch(html,/対象日 ·|2026年の独立試算/);
});
test('an empty verified portfolio retains cash and has zero stock assets',()=>{
 const result=model();result.open_positions={};Object.assign(result.daily.at(-1),{positions:0,cash:1_024_000,holdings_value:0,equity_diagnostic:1_024_000});
 const assets=ui.portfolioAssets(result,days.at(-1));assert.equal(assets.resolved,true);assert.equal(assets.stocks,0);assert.equal(assets.cash,assets.total);
});
test('asset amounts are whole yen like the notification without rounding the calculation',()=>{
 for(const fraction of [.49,.5,.51,.9489135742]){
  const result=model();const last=result.daily.at(-1);last.cash+=fraction;last.equity_diagnostic+=fraction;
  const html=ui.renderHoldings({result,preferences},{asOf:days.at(-1)});
  const summary=html.match(/<div class="cloud-portfolio-assets"[\s\S]*?<\/div>/)[0];
  assert.match(summary,new RegExp(Math.floor(last.cash+.5).toLocaleString('ja-JP')+'円'));
  assert.match(summary,new RegExp(Math.floor(last.equity_diagnostic+.5).toLocaleString('ja-JP')+'円'));
  assert.doesNotMatch(summary,/\d+\.\d+円/);
  assert.equal(ui.portfolioAssets(result,days.at(-1)).cash,last.cash);
 }
});
test('unresolved, stale, missing or mismatched money is never presented as a confirmed asset amount',()=>{
 const changes=[r=>{r.resolved=false;},r=>{r.daily.at(-1).unresolved=true;},r=>{r.daily.at(-1).stale_marks=1;},
  r=>{r.daily.at(-1).date=days[0];},r=>{r.daily.at(-1).cash=null;},r=>{r.daily.at(-1).holdings_value=Infinity;},
  r=>{r.daily.at(-1).equity_diagnostic+=100;},r=>{r.daily.at(-1).positions=0;},r=>{r.open_positions['1234'].last_mark+=1;}];
 for(const change of changes){const result=model();change(result);const assets=ui.portfolioAssets(result,days.at(-1));
  assert.equal(assets.resolved,false);assert.equal(assets.cash,null);assert.equal(assets.stocks,null);assert.equal(assets.total,null);
  const html=ui.renderHoldings({result,preferences},{model:result,asOf:days.at(-1)});
  assert.match(html,/合計資産<\/span><strong>未確定/);
 }
});
test('a stale selected period and invalid calendar date cannot authorize a total',()=>{
 assert.equal(ui.portfolioAssets(model(),'2026-12-02').resolved,false);
 const result=model();result.period[0]='2026-02-30';assert.equal(ui.portfolioAssets(result,days.at(-1)).period,null);
});
test('new asset markup keeps the operating-level note for the existing profit total insertion',()=>{
 const result=model();const html=ui.renderHoldings({result,preferences},{asOf:days.at(-1)});
 assert.match(html,/<p class="note">[^<]+<\/p><div class="cloud-portfolio-assets"/);
 assert.match(html,/data-finite-table="holdings"/);
 const frame=fs.readFileSync(path.join(__dirname,'../weak-early-beta-gate/scripts/new-a-ui-source/frame.html'),'utf8');
 assert.match(frame,/\.cloud-portfolio-total\{[^}]*flex-wrap:wrap/);
 assert.match(frame,/\.cloud-portfolio-breakdown\{[^}]*flex-wrap:wrap/);
});
