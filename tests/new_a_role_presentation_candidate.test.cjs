const {test}=require('node:test'),a=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const {webcrypto}=require('node:crypto');
const src=path.join(__dirname,'../weak-early-beta-gate/scripts/new-a-ui-source/assets');
const context={module:{exports:{}},TextEncoder,URL,require:require('node:module').createRequire(path.join(src,'member-presentation.js'))};vm.runInNewContext(fs.readFileSync(path.join(src,'member-presentation.js'),'utf8'),context);const ui=context.module.exports;
const metrics={net_profit:1200,max_drawdown_pct:-3.25,win_rate_pct:60,trade_count:5};const presets=['defensive','medium','return_priority'].map(preset=>({preset,from:'2026-01-01',through:'2026-11-19',resolved:true,metrics}));
const premiumHome = {
 mode:'home',access:'premium',asOf:'2026-11-19',presets,selected:'medium',
 rows:[{date:'2026-11-19',symbol:'1234',state:'WATCHING'}],chartRows:[],personal:null,
 dashboard:{
  today:[
   {date:'2026-11-19',symbol:'234A',state:'WATCH_STARTED',price:39213},
   {date:'2026-11-19',symbol:'456A',state:'HOLD_STARTED',owner_position:'owner-only'},
   {date:'2026-11-19',symbol:'567A',state:'HOLD_ENDED'},
  ],
  watching:[{date:'2026-11-18',symbol:'345A',state:'WATCHING'}],
 },
};
test('record card sorting groups every label before code and retains code and Japanese name options',()=>{
 const cards=[['WATCH_STARTED','3000','あさ'],['ENTRY_CANDIDATE','2000','かさ'],['ENTRY_CANDIDATE','1000','さけ'],
  ['WATCH_TERMINAL','0500','なみ'],['HOLD_STARTED','0800','たけ'],['HOLD_ENDED','4000','らん'],['WATCH_STARTED','1100','はな']]
  .map(([referenceKind,referenceSymbol,referenceName])=>({dataset:{referenceKind,referenceSymbol,referenceName}}));
 const codes=order=>ui.sortReferenceCards(cards,order).map(card=>card.dataset.referenceSymbol);
 a.deepEqual(Array.from(codes('kind')),['1000','2000','4000','0800','1100','3000','0500']);
 a.deepEqual(Array.from(codes('symbol')),['0500','0800','1000','1100','2000','3000','4000']);
 a.deepEqual(Array.from(codes('name')),['3000','2000','1000','0800','0500','1100','4000']);
 a.equal(cards[0].dataset.referenceSymbol,'3000');
});
test('partial dashboard keeps entry candidates and all other movements in the same card grid',()=>{
 const html=ui.view({...premiumHome,dashboard:{...premiumHome.dashboard,today:[
  ...premiumHome.dashboard.today,{date:premiumHome.asOf,symbol:'789A',state:'ENTRY_CANDIDATE'},
 ]}});
 const activity=html.slice(html.indexOf('id="new-a-current"'),html.indexOf('aria-labelledby="member-holdings-heading"'));
 a.equal((activity.match(/class="cloud-stock-grid"/g)||[]).length,1);
 a.equal((activity.match(/<article>/g)||[]).length,4);
 for(const code of ['234A','456A','567A','789A'])a.ok(activity.includes(code));
 a.ok(activity.includes('cloud-transition--entry-candidate'));
 a.ok(!activity.includes('cloud-reference-events'));
});
test('saved dashboard references merge candidate and other cards without dropping details or label groups',()=>{
 const card=(kind,symbol,label)=>({localName:'article',dataset:{referenceKind:kind,referenceSymbol:symbol},
  querySelectorAll:selector=>selector==='.cloud-transition'?[{textContent:label}]:[],
  querySelector(selector){return selector===':scope > [data-entry-plan]'?this.note??null
    :selector===':scope > .cloud-entry-state > [data-entry-plan]'?this.planState?this.note:null
    :selector===':scope > .cloud-stock-detail > dl.scenario-stats'?this.stats??null
    :selector===':scope > .cloud-entry-state'?this.planState??null:null;},
  insertBefore(note,next){if(note.localName==='div'){a.equal(next,this.note);this.planState=note;}
    else{a.equal(next,null);this.note=note;}}});
 const candidate=card('ENTRY_CANDIDATE','9000','仮想保有開始候補');
 const stats=candidate.stats={
  querySelector(selector){a.equal(selector,':scope > [data-planned-shares]');return this.shares;},
  append(field){a.ok(!this.shares);this.shares=field;field.remove=()=>{delete this.shares;};},
 };
 const checkPlanned=(amount,title='保有予定株数')=>{
  a.equal(candidate.note.children.length,1);
  a.equal(stats.shares.dataset.stockField,'shares');
  a.equal(stats.shares.dataset.plannedShares,'');
  const [dt,dd]=stats.shares.children;
  a.equal(dt.localName,'dt');a.equal(dt.textContent,title);
  a.equal(dd.localName,'dd');a.equal(dd.textContent,amount);
 };
 const watch=card('OTHER','1000','監視開始'),ended=card('HOLD_ENDED','8000','仮想保有終了');
 const first={children:[candidate],replaceChildren(...nodes){this.children=nodes;}};
 const extra={children:[watch,ended],remove(){this.removed=true;}};
 const wrapper={remove(){this.removed=true;}},heading={textContent:'仮想保有開始候補・終了銘柄'};
 const button={textContent:'候補を先に'};
 const group={querySelectorAll:selector=>selector==='[data-reference-cards]'?[first,extra]
   :selector==='.cloud-other-events'?[wrapper]:[],
  querySelector:selector=>selector===':scope > h3'?heading:selector===':scope > [data-common-entry-rules]'?null:button,
  insertAdjacentHTML(position,markup){a.equal(position,'afterbegin');this.commonRules=markup;}};
 const fragment={querySelectorAll:selector=>selector==='.cloud-stock-grid > article'?[candidate,watch,ended]
   :selector==='.cloud-reference-events'?[group]:[]};
 const source=fs.readFileSync(path.join(src,'member-loader.js'),'utf8');
 const start=source.indexOf('  function expandStockCards(fragment) {');
 const end=source.indexOf('  async function analyticsOverview(',start);
 a.ok(start>0&&end>start);
 const normalize=vm.runInNewContext('('+source.slice(start,end).trim()+')',
  {g:{NewAMemberPresentation:ui},selected:'return_priority',document:{
   createElement(tag){a.ok(['p','div','dt','dd'].includes(tag),'Do not reconstruct an existing stock card');
    return {localName:tag,dataset:{},querySelector:()=>null,classList:{add(){}},replaceChildren(...nodes){this.children=nodes;},
      append(...nodes){this.children=[...(this.children??[]),...nodes];}};},
   createTextNode(text){return {textContent:text};},
  }});
 normalize(fragment);
 a.deepEqual(first.children,[candidate,ended,watch]);
 a.equal(watch.dataset.referenceKind,'WATCH_STARTED');
 a.equal(extra.removed,true);a.equal(wrapper.removed,true);
 a.equal(heading.textContent,'銘柄一覧');a.equal(button.textContent,'ラベル順');
 a.equal(candidate.note.dataset.entryPlan,'UNCONFIRMED');
 a.match(candidate.note.children[0].textContent,/未確認/);
 checkPlanned('未定');
 candidate.note.dataset.entryPlan='PLANNED_CONDITIONAL';
 normalize(fragment);
 checkPlanned('未定');
 a.equal(candidate.planState.children[0],candidate.note);
 a.equal((group.commonRules.match(/data-common-entry-rules/g)||[]).length,1);
 a.match(group.commonRules,/100株・1注文50万円/);
 a.doesNotMatch(group.commonRules,/34万円/);
 group.dataset={baseShares:'100',orderCapYen:'340000'};
 normalize(fragment);
 a.match(group.commonRules,/100株・1注文34万円まで（始値3,400円以下）/);
 checkPlanned('100株');
 a.doesNotMatch(group.commonRules,/50万円/);
 delete group.dataset.baseShares;
 a.throws(()=>normalize(fragment),/entry_rule_invalid/);
 group.dataset={baseShares:'200',orderCapYen:'680000',monthlySizing:'true'};
 normalize(fragment);
 a.match(group.commonRules,/次の取引日の新規買付<strong>200株・1注文68万円まで<\/strong><span>（始値3,400円以下）<\/span>/);
 a.equal(candidate.note.children[0].textContent,'開始予定');
 checkPlanned('200株');
 candidate.note.dataset.entryPlan='DAILY_CAP_STANDBY';
 normalize(fragment);
 a.match(candidate.note.children[0].textContent,/補欠候補/);
 checkPlanned('200株','補欠採用時の株数');
 for(const status of ['CAPACITY','CASH_INSUFFICIENT','DUPLICATE_HELD','PRICE_CAP','VERIFIED_RESTRICTED']){
  candidate.note.dataset.entryPlan=status;
  normalize(fragment);
  a.match(candidate.note.children[0].textContent,/見送り予定/);
  a.equal(candidate.note.children.length,1);
  a.equal(stats.shares,undefined);
 }
 candidate.note.dataset.entryPlan='UNCONFIRMED';
 normalize(fragment);
 checkPlanned('未定');
 candidate.note.dataset.entryPlan='PLANNED_CONDITIONAL';
 a.match(group.commonRules,/前月末の総資産100万円ごとに100株（最低100株）/);
 a.doesNotMatch(group.commonRules,/100株・1注文34万円/);
 group.dataset={monthlySizing:'true'};
 normalize(fragment);
 a.match(group.commonRules,/株数・注文上限は未確定/);
 checkPlanned('未定');
 delete candidate.stats;
 normalize(fragment);
 a.equal(candidate.note.children.length,1);
 a.doesNotMatch(group.commonRules,/100株・1注文/);
 group.dataset={monthlySizing:'false'};
 a.throws(()=>normalize(fragment),/entry_rule_invalid/);
 a.equal(watch.note,undefined);a.equal(ended.note,undefined);
});
test('free and partial dashboards display the published rule without exposing locked stock details',()=>{
 for(const {preset:selected} of presets){
  for(const access of ['free','premium']){
   const render=entryRule=>ui.view({...premiumHome,access,selected,entryRule});
   const updated=render({base_shares:100,per_order_cap_yen:340000});
   a.match(updated,/100株・1注文34万円まで（始値3,400円以下）/);
   a.doesNotMatch(updated,/50万円|前月末/);
   a.match(render(null),/100株・1注文50万円まで（始値5,000円以下）/);
   if(access==='free')a.doesNotMatch(updated,/234A|345A|456A|567A/);
   const monthly=render({base_shares:200,per_order_cap_yen:680000,monthly_sizing:true,
    ...(selected==='defensive'?{max_positions:4,exit_sessions:6}:{})});
   a.match(monthly,/前月末の総資産100万円ごとに100株（最低100株）.*100株あたり34万円まで/);
   a.match(monthly,/月中は固定.*保有中の株数は変えません/);
   if(selected==='defensive')a.match(monthly,/同時保有は最大4銘柄.*6営業日目の始値/);
   if(access==='free'){
    a.doesNotMatch(monthly,/234A|345A|456A|567A|次の取引日の新規買付|200株|68万円|100株・1注文/);
    a.match(monthly,/始値3,400円以下/);
   }else a.match(monthly,/次の取引日の新規買付<strong>200株・1注文68万円まで<\/strong><span>（始値3,400円以下）<\/span>/);
  }
 }
});
test('shared dashboard follows the prior owner heading, daily cards, holdings, watch and history order',()=>{
 const html=ui.view({...premiumHome,chartRows:[{date:premiumHome.asOf,equity_yen:9500,holding_count:2}]});
 const order=['最終公開分の対象日','ダッシュボード','運用レベル','対象日の動き',
  '234A','456A','567A','現在の仮想保有','現在の監視','345A','>検出履歴<'];
 let previous=-1;
 for(const label of order){
  const index=html.indexOf(label);
  a.ok(index>previous,label);
  previous=index;
 }
 a.match(html,/class="page-heading"/);
 a.doesNotMatch(html,/検出履歴へ|href="#history"/);
 a.match(html,/<section class="panel" id="history" tabindex="-1" aria-labelledby="member-history-heading">/);
 a.doesNotMatch(html,/today-kpis|純損益|最大DD|勝率|日足始値と仮想保有の結果/);
 a.match(html,/class="cloud-stock-grid"/);
 a.match(html,/現在の仮想保有<\/h2><span class="badge">2銘柄/);
 a.match(html,/cloud-transition--watch-start/);
 a.match(html,/cloud-transition--hold-start/);
 a.match(html,/cloud-transition--hold-end/);
 a.match(html,/aria-label="対象日の件数".*監視開始 <b>1件.*仮想保有開始 <b>1件.*仮想保有終了 <b>1件/);
 a.match(html,/<span id="member-date-label">最終公開分の対象日<\/span> <time datetime="2026-11-19">2026-11-19<\/time><\/p>/);
 a.equal((html.match(/最終公開分の対象日/g)||[]).length,1);
 a.doesNotMatch(html,/<select|owner-only|39213|決済件数|新A|（A）|運用レベルは|仮想保有の動き|日次資金推移|対象 <time/);
});
test('shared action details use only the verified projected candidate code',()=>{
 const today=[...premiumHome.dashboard.today,{date:premiumHome.asOf,symbol:'987A',state:'ENTRY_CANDIDATE',
  company_name:'DO_NOT_SHOW_COMPANY',price:87431,holding_detail:'DO_NOT_SHOW_POSITION'}];
 const html=ui.view({...premiumHome,dashboard:{...premiumHome.dashboard,today}});
 a.match(html,/987A<\/strong>.*cloud-transition--entry-candidate">仮想保有開始候補<\/span>/);
 a.ok(!html.includes('<section class="cloud-reference-events">'));
 a.doesNotMatch(html,/<details[^>]*cloud-reference-events/);
 a.doesNotMatch(html,/DO_NOT_SHOW|87431|日足始値/);
});
test('current monitoring shows eight recent rows and a closed native disclosure for remaining rows',()=>{
 const watching=Array.from({length:11},(_,i)=>({symbol:String(9000+i),date:'2026-11-'+(19-i),state:'WATCHING'}));
 const report=rows=>ui.view({...premiumHome,dashboard:{...premiumHome.dashboard,watching:rows}});
 const section=html=>html.slice(html.indexOf('<section class="panel" aria-labelledby="member-watching-heading">'))
  .split('</section>')[0];
 const watch=section(report(watching));
 a.match(watch,/現在の監視.*11銘柄/);
 a.doesNotMatch(watch,/状況|監視中<\/span>/);
 const disclosure='<details class="cloud-table-details"><summary>残り3銘柄</summary>';
 a.ok(watch.includes(disclosure));
 const [visible, remaining]=watch.split(disclosure);
 a.equal((visible.match(/<tr><td/g)||[]).length,8);
 a.equal((remaining.match(/<tr><td/g)||[]).length,3);
 watching.forEach(({symbol},index)=>a.match(index<8?visible:remaining,new RegExp('>'+symbol+'</td>')));
 a.doesNotMatch(section(report(watching.slice(0,8))),/<details/);
 a.match(section(report([])),/監視中の銘柄なし/);
});
test('dashboard level offers three native radio choices and the current choice matches the holdings count',()=>{
 const changed=presets.map(item=>item.preset==='return_priority'
  ? {...item,metrics:{...metrics,net_profit:5678}} : item);
 const html=ui.view({...premiumHome,presets:changed,selected:'return_priority',
  chartRows:[{date:premiumHome.asOf,equity_yen:9500,holding_count:0}]});
 a.match(html,/<fieldset id="member-preset" class="member-level"><legend>運用レベル<\/legend>/);
 for (const [value,label] of [['defensive','守り'],['medium','中間'],['return_priority','利益優先']]){
  a.ok(html.includes('name="new-a-dashboard-level" value="'+value+'"'+(value==='return_priority'?' checked':'')+
   '><span>'+label+'</span>'),value);
 }
 a.equal((html.match(/type="radio"/g)||[]).length,3);
 a.equal((html.match(/ checked>/g)||[]).length,1);
 a.doesNotMatch(html,/5,678円/);
 a.match(html,/現在の仮想保有<\/h2><span class="badge">0銘柄/);
});
test('dashboard does not substitute stale or unresolved holding counts',()=>{
 const older={date:'2026-11-18',equity_yen:9500,holding_count:7};
 const latest={date:premiumHome.asOf,equity_yen:9500,holding_count:2};
 const unknown=presets.map(item=>item.preset==='medium'?{...item,resolved:false,metrics:null}:item);
 a.match(ui.view({...premiumHome,chartRows:[older]}),/現在の仮想保有<\/h2><span class="badge">未確定/);
 a.match(ui.view({...premiumHome,presets:unknown,chartRows:[latest]}),/現在の仮想保有<\/h2><span class="badge">未確定/);
 a.match(ui.view({...premiumHome,chartRows:[{...latest,equity_yen:null,holding_count:null}]}),/現在の仮想保有<\/h2><span class="badge">未確定/);
 a.match(ui.view({...premiumHome,dashboard:{today:[],watching:[]}}),/仮想保有開始 <b>未確定/);
});
async function renderLevelPage({mode,session,storage,access='premium'}) {
 const body={dataset:{page:mode}}, requested=[];
 let change, focused=false, rendered=Promise.withResolvers();
 const preset={
  addEventListener(type,listener){if(type==='change')change=listener;},
  querySelector(selector){a.equal(selector,'input:checked');return {focus(){focused=true;}};},
 };
 const node=()=>({addEventListener(){},append(){},setAttribute(){}});
 const status=node(),retry=node();
 const out={...node(),replaceChildren(){document.activeElement=body;}};
 const elements={
  'member-state':status,'member-retry':retry,'member-content':out,'member-preset':preset,
  history:node(),'member-history-content':node(),'member-history-open':node(),'member-history-state':node(),
  'member-free-history':{...node(),replaceChildren(){}},
 };
 const document={
  body,activeElement:body,visibilityState:'visible',createElement:node,addEventListener(){},
  getElementById:id=>elements[id],querySelectorAll:()=>[],
 };
 vm.runInNewContext(fs.readFileSync(path.join(src,'member-loader.js'),'utf8'),{
  document,location:{hash:''},AbortController,AbortSignal,TextEncoder,crypto:webcrypto,sessionStorage:storage,
  addEventListener(){},setInterval(){},
  NewAMemberPresentation:{view(value){rendered.resolve(value);return '';},freeHistoryRows:ui.freeHistoryRows},
  async fetch(route){
   const url=new URL(route,'https://fixture.invalid');
   if(url.pathname.endsWith('/session'))return new Response(null,{status:204,headers:{
    'x-cloud-member-session':session,'x-cloud-member-access':access,
   }});
   if(url.pathname.endsWith('/reference.json'))return new Response(null,{status:404});
   if(url.pathname.endsWith('/chart.json'))requested.push(url.searchParams.get('preset'));
   return Response.json({as_of:premiumHome.asOf,generation:'2'.repeat(64),presets,rows:[],page:1,pages:1});
  },
 });
 const initial=await rendered.promise;
 return {
  initial,status,requested,
  async choose(value){
   rendered=Promise.withResolvers();
   const radio={value};
   document.activeElement=radio;
   change({target:radio});
   return {view:await rendered.promise,focused};
  },
 };
}
test('both pages default to 利益優先 and retain the chosen radio for the same verified tab session', {timeout:3000}, async()=>{
 const stored=new Map();
 const storage={getItem:key=>stored.get(key),setItem:(key,value)=>stored.set(key,value)};
 const session='1'.repeat(64);
 const home=await renderLevelPage({mode:'home',session,storage});
 a.equal(home.initial.selected,'return_priority');
 a.match(home.status.textContent,/一部の表示/);
 const changed=await home.choose('defensive');
 a.equal(changed.view.selected,'defensive');
 a.ok(changed.focused);
 a.deepEqual(home.requested,['return_priority','defensive']);
 a.deepEqual([...stored.values()],['defensive']);
 a.ok(![...stored.keys()].some(key=>key.includes(session)));
 const analytics=await renderLevelPage({mode:'analytics',session,storage});
 a.equal(analytics.initial.selected,'defensive');
 const recent=await analytics.choose('medium');
 a.equal(recent.view.selected,'medium');
 a.ok(recent.focused);
 a.deepEqual(analytics.requested,['defensive','medium']);
 const returnHome=await renderLevelPage({mode:'home',session,storage});
 a.equal(returnHome.initial.selected,'medium');

 const anotherUser=await renderLevelPage({mode:'analytics',session:'a'.repeat(64),storage});
 a.equal(anotherUser.initial.selected,'return_priority');
 a.deepEqual(anotherUser.requested,['return_priority']);
 const free=await renderLevelPage({mode:'home',session,storage,access:'free'});
 a.equal(free.initial.access,'free');
 a.equal(free.initial.selected,'return_priority');
 await free.choose('defensive');
 a.equal((await renderLevelPage({mode:'home',session,storage,access:'free'})).initial.selected,'defensive');
 a.equal((await renderLevelPage({mode:'home',session:'b'.repeat(64),storage,access:'free'})).initial.selected,'return_priority');
 a.equal((await renderLevelPage({mode:'home',session,storage,access:'premium'})).initial.selected,'medium');
 a.ok(![...stored.keys()].some(key=>key.includes(session)));
 a.deepEqual(free.requested,[]);
});
test('the radio remains usable when the browser blocks tab storage', {timeout:3000}, async()=>{
 const storage={getItem(){throw Error('blocked');},setItem(){throw Error('blocked');}};
 const analytics=await renderLevelPage({mode:'analytics',session:'1'.repeat(64),storage});
 a.equal(analytics.initial.selected,'return_priority');
 const chosen=await analytics.choose('defensive');
 a.equal(chosen.view.selected,'defensive');
 a.ok(chosen.focused);
});
test('Premium Analytics annualizes only the selected resolved projection over its actual calendar days',()=>{
 const from='2025-01-02',through='2026-01-02';
 const chartRows=[{date:from,equity_yen:10_000_000},{date:through,equity_yen:11_400_000}];
 const selected={...presets[0],from,through,metrics:{...metrics,net_profit:1_400_000}};
 const pages={mode:'analytics',access:'premium',asOf:through,presets:[selected,...presets.slice(1)],
  selected:selected.preset,rows:[],chartRows,personal:metrics};
 const value=label=>new RegExp('年率換算損益率</span><b>'+label+'</b>');
 const html=ui.view(pages);
 a.match(html,value('14\\.01%'));
 a.match(html,/<h2>日次資金推移<\/h2><div class="research-chart"/);
 const operatingLevel=html.match(/<fieldset id="member-preset"[\s\S]*?<\/fieldset>/)?.[0];
 const home=ui.view({...premiumHome,selected:selected.preset});
 a.ok(operatingLevel);
 a.ok(home.includes(operatingLevel));
 a.doesNotMatch(html,/見方を変える|<select/);
 a.doesNotMatch(html,/運用レベルの比較/);
 a.equal((html.match(/年率換算損益率/g)||[]).length,1);
 a.match(html,/累積損益率を経過年数で割った値/);
 a.doesNotMatch(ui.view(premiumHome),/年率換算損益率/);

 const loss={...selected,metrics:{...selected.metrics,net_profit:-1_000_000}};
 a.match(ui.view({...pages,presets:[loss],chartRows:[chartRows[0],{...chartRows[1],equity_yen:9_000_000}]}),value('-10\\.01%'));
 const cases=[
  {chartRows:[]},
  {chartRows:[chartRows[0]]},
  {chartRows:[{...chartRows[0],equity_yen:0},chartRows[1]]},
  {chartRows:[chartRows[0],{...chartRows[1],equity_yen:null}]},
  {chartRows:[chartRows[0],{...chartRows[1],equity_yen:11_500_000}]},
  {chartRows:[chartRows[0],{...chartRows[1],date:'2026-01-01'}]},
  {presets:[{...selected,resolved:false,metrics:null}]},
  {presets:[{...selected,from:'2025-02-29'}]},
 ];
 for(const patch of cases)a.match(ui.view({...pages,...patch}),value('未確定'));
});
test('analytics offers the three controls without duplicating the preset comparisons',()=>{
 const html=ui.view({mode:'analytics',access:'premium',asOf:'2026-11-19',presets,selected:'defensive',rows:[],chartRows:[],personal:null});
 for(const text of ['守り','中間','利益優先','準備中'])a.ok(html.includes(text));
 a.doesNotMatch(html,/運用レベルの比較/);
});
test('shared reference document leaves only an authorized insertion slot and retains Premium history',()=>{
 const home=ui.view({...premiumHome,reference:true});
 a.match(home,/<h1>ダッシュボード<\/h1>.*id="member-preset".*id="member-reference-content".*<h2 id="member-history-heading">検出履歴/);
 a.doesNotMatch(home,/検出履歴へ|日足始値と仮想保有の結果|39213|owner-only/);
 const analytics=ui.view({...premiumHome,mode:'analytics',reference:true});
 a.match(analytics,/<h1>アナリティクス<\/h1>.*id="member-preset".*id="member-reference-content"/);
 a.doesNotMatch(analytics,/member-history-heading|運用レベルの比較/);
 a.doesNotMatch(ui.view({...premiumHome,access:'free',reference:true}),/member-reference-content/);
 a.match(ui.view({...premiumHome,access:'free',reference:true}),/member-preset.*member-history-open/);
});
test('reference envelope requires the verified date, generation and variant selection',()=>{
 const item='dashboard.return_priority';
 const payload={as_of:premiumHome.asOf,generation:'a'.repeat(64),markup:'<section>合成データ</section>'};
 a.equal(ui.referencePayload(payload,item),true);
 a.equal(ui.referencePayload({...payload,item},item),true);
 for (const invalid of [null,{...payload,item:'dashboard.medium'},{...payload,markup:''},{...payload,generation:'b'},
   {...payload,as_of:'2026-02-31'},{...payload,owner:'private'},{...payload,markup:'あ'.repeat(700000)}]){
  a.equal(ui.referencePayload(invalid,item),false);
 }
});
test('reference history shows the selected settlement instead of legacy reference endpoints using only confirmed row tokens',()=>{
 const asOf='2026-11-19',date='2026-11-10',entry=['2026-11-12',100,100,10000];
 const visible={date,symbol:'234A',has_fundamental:true};
 const other={date,symbol:'456A',has_fundamental:false};
 const row={date,symbol:visible.symbol,companyName:'<合成>',chartAllowed:true,signalClose:95,
  d5:['2026-11-17',105,true],d6:null,item:'2.2026-11-10.234A',
  levels:[['PRICE_CAP',false,null,null],['FILLED',true,entry,null],['FILLED',true,entry,['2026-11-19',120,2000,.2]]]};
 const {item,...unlinked}=row;
 const held={...unlinked,symbol:other.symbol,companyName:null,signalClose:null,chartAllowed:false};
 const decode=(rows,page=2)=>ui.referenceHistory(JSON.stringify({page,rows}),2,asOf,[visible,other]);
 const referenceHistoryRows=decode([row,held]);
 a.equal(referenceHistoryRows.length,2);
 const render=selected=>ui.view({...premiumHome,asOf,selected,reference:true,referenceHistoryRows});
 const html=render('return_priority');
 for(const text of ['検出日','銘柄','試算条件','状況','試算開始日・始値','決済日・始値','8営業日目','試算損益',
   '検出日終値 95円','仮想決済済','寄付 100円','+2,000円','2026-11-19<small>寄付 120円','チャート保留']){
  a.ok(html.includes(text),text);
 }
 a.match(html,/colspan="7" class="history-record"/);
 a.match(html,/cloud-history-result positive/);
 a.doesNotMatch(html,/5営業日後 終値|6営業日後 始値|価格のみ参照/);
 a.match(html,/data-member-history-details aria-expanded="false">詳細を見る/);
 for (const control of ['証券コード・銘柄名で検索','検出日（開始日）','検出日（終了日）','決済日の新しい順','決済日の古い順','証券コード順','検索をクリア']) {
  a.ok(html.includes(control),control);
 }
 a.match(html,/data-member-fundamental="2\.2026-11-10\.234A">ファンダ/);
 a.match(html,/symbol=TSE%3A234A/);
 a.match(html,/&lt;合成&gt;/);
 a.doesNotMatch(html,/<合成>|symbol=TSE%3A456A|検出履歴へ|運用レベルの比較/);
 a.doesNotMatch(render('medium'),/仮想保有中|234A|456A/);
 a.doesNotMatch(render('medium'),/2026-11-19<small>寄付 120円/);
 a.doesNotMatch(render('defensive'),/株価上限|234A|456A/);
 a.equal(decode([row,held],1),null);
 a.equal(decode([held,row]),null);
 for(const invalid of [{...row,item:'1.2026-11-10.234A'},{...row,chartAllowed:false},{...row,d5:['2026-11-20',22,true]},
   {...row,levels:[row.levels[0],row.levels[1],['EXPIRED',true,null,['2026-11-19',120,2000,.2]]]},
   {...row,owner_preference:10}]){
  a.equal(decode([invalid,held]),null);
 }
});
test('history index lookup supports legacy code/name, date range and sort while rejecting malformed indexes',()=>{
 const names=['岡田','合成システム'];
 const index={names,rows:[['2026-11-19','4444',1],['2026-11-18','234A',1],['2026-11-16','3210',0],['2026-11-15','1001',null]]};
 const asOf='2026-11-19';
 const validated=ui.referenceHistoryIndex(JSON.stringify(index),asOf,1);
 a.equal(JSON.stringify(validated),JSON.stringify(index));
 const defaults={symbol:'',from:'',through:'',order:'newest'};
 a.deepEqual(Array.from(ui.matchingHistory(validated,{...defaults,symbol:'　２３４ａ　'})),[1]);
 a.deepEqual(Array.from(ui.matchingHistory(validated,{...defaults,symbol:'合成',from:'2026-11-18',through:'2026-11-18'})),[1]);
 a.deepEqual(Array.from(ui.matchingHistory(validated,{...defaults,order:'oldest'})),[3,2,1,0]);
 a.deepEqual(Array.from(ui.matchingHistory(validated,{...defaults,order:'symbol'})),[3,1,2,0]);
 for (const invalid of [{...index,rows:[index.rows[0],index.rows[0]]},{...index,rows:[['2026-11-20','234A',0]]},
   {...index,rows:[['2026-11-18','234A',-1]]},{...index,rows:[['2026-11-18','234A',2]]}]){
  a.equal(ui.referenceHistoryIndex(JSON.stringify(invalid),asOf,1),null);
 }
});
test('free dashboard shares the Premium section order with data-free locked rows',()=>{
 const rows=[
  {date:'2026-11-18',symbol:'1234',state:'HOLD_ENDED'},
  {date:'2026-11-18',symbol:'4321',state:'EXPIRED'},
  {date:'2026-11-19',symbol:'999Z',state:'HOLD_STARTED',companyName:'PRIVATE_NAME'},
 ];
 const privateRow={symbol:'567Z',companyName:'PRIVATE_NAME',price:987654};
 const dashboard={today:[privateRow],watching:[privateRow],holding:[privateRow]};
 const shell={...premiumHome,access:'free',rows,personal:metrics};
 const html=ui.view({...shell,dashboard});
 a.equal(html,ui.view({...shell,dashboard:undefined}));
 for(const value of ['<h1>ダッシュボード</h1>','member-history-content','member-history-open','member-preset'])a.ok(html.includes(value),value);
 a.doesNotMatch(html,/1234|4321|999Z|567Z|PRIVATE_NAME|987654|日次資金推移/);
 a.doesNotMatch(html,/today-summary|today-kpis|data-symbol|data-member-fundamental|class="badge"|member-locked-mask/);

 const headings=markup=>Array.from(markup.matchAll(/<h2 [^>]+>([^<]+)<\/h2>/g),entry=>entry[1]);
 const premium=ui.view(premiumHome);
 a.deepEqual(headings(html),['対象日の動き','現在の仮想保有','現在の監視','検出履歴']);
 a.deepEqual(headings(html),headings(premium));
 const rowsWithUpgrade=Array.from(html.matchAll(/<div class="member-locked-row">([\s\S]*?)<\/div>/g));
 a.equal(rowsWithUpgrade.length,3);
 for(const [,body] of rowsWithUpgrade){
  a.equal(body,'<span class="member-locked-message">銘柄・詳細は<wbr>プレミアム会員限定</span>'
   +'<a class="member-purchase" href="/purchase">Premiumアクセス権を購入する</a>');
 }
 a.doesNotMatch(html,/<details class="member-locked-row"|member-locked-action|member-locked-upgrade/);
 a.equal((html.match(/href="\/purchase"/g)||[]).length,rowsWithUpgrade.length);
 a.doesNotMatch(premium,/member-locked-row/);
 a.match(ui.freeHome(),/member-locked-row/);
 a.match(ui.freeHome(),/<div id="member-history-content"><\/div>/);
 a.match(ui.referenceHistoryTable([],'return_priority'),/該当する銘柄がありません。/);
 const analytics=ui.view({...premiumHome,mode:'analytics',access:'free',reference:true,personal:metrics});
 a.match(analytics,/<h1>アナリティクス<\/h1>.*id="member-preset".*id="member-reference-content"/);
 a.doesNotMatch(analytics,/href="\/purchase"|検出履歴|試算結果を準備中|TODAY_ONLY|234A/);
});
test('only verified Premium history rows have the exact page, date and symbol analysis button',()=>{
 const match={date:'2026-11-18',symbol:'234A',state:'HOLD_ENDED',has_fundamental:true};
 const rows=[match,{...match,symbol:'345A',has_fundamental:false},
   {...match,symbol:'456A',has_fundamental:'true'},{...match,symbol:'567A',date:'2026-11-31'}];
 const html=ui.view({...premiumHome,rows,historyPage:42});
 a.equal((html.match(/data-member-fundamental=/g)||[]).length,1);
 a.match(html,/class="fundamental-toggle cloud-stock-action"[^>]*aria-haspopup="dialog"/);
 a.match(html,/data-member-fundamental="42\.2026-11-18\.234A">ファンダ<\/button>/);
 a.doesNotMatch(ui.view({...premiumHome,rows}),/>ファンダ<\/button>/);
 a.doesNotMatch(ui.view({...premiumHome,rows,access:'free',historyPage:42}),/ファンダ|has_fundamental|data-member-fundamental/);
});
test('verified report fields keep the existing dialog copy, escape content and reject mismatches',()=>{
 const expected={asOf:'2026-11-19',date:'2026-11-18',symbol:'234A',generation:'a'.repeat(64)};
 const labels=['材料インパクト','事業概要','足元材料','ファンダ要点','注意点','開示リンク','Sources'];
 const report={as_of:expected.asOf,date:expected.date,symbol:expected.symbol,generation:expected.generation,
  company_name:'<銘柄名>',analysis_cutoff:'2026-11-18T16:15:00+09:00',
  fields:labels.map(label=>({label,text:'確定\n<script>alert(1)</script> https://example.invalid/'})),
 };
 const html=ui.fundamentalMarkup(report,expected);
 a.match(html,/ファンダ分析を閉じる/);
 a.match(html,/<dl><dt>材料インパクト<\/dt><dd>/);
 a.match(html,/&lt;銘柄名&gt;\(234A\)/);
 a.match(html,/検出日 2026-11-18/);
 a.match(html,/分析時点 2026-11-18T16:15:00\+09:00/);
 a.match(html,/確定<br>&lt;script&gt;/);
 a.doesNotMatch(html,/<script|href=/);
 for(const invalid of [{...report,date:'2026-11-17'},{...report,symbol:'345A'},{...report,generation:'b'.repeat(64)},
   {...report,draft:true},{...report,fields:[...report.fields].reverse()},{...report,analysis_cutoff:'2026-11-18T16:15:00'}]){
  a.equal(ui.fundamentalMarkup(invalid,expected),null);
 }
});
test('the member popup uses the old report palette only for a leading verified impact category',()=>{
 const expected={asOf:'2026-11-19',date:'2026-11-18',symbol:'234A',generation:'a'.repeat(64)};
 const labels=['材料インパクト','事業概要','足元材料','ファンダ要点','注意点','開示リンク','Sources'];
 const cases=[
  ['  ポジティブ材料：確定事項',' impact-positive'],
  ['ネガティブ材料：確認結果',' impact-negative'],
  ['様子見：要確認',' impact-watch'],
  ['混在/要確認：確定事項あり',' impact-watch'],
  ['分類未記載。ポジティブ材料を後日確認。',''],
  ['ポジティブ材料を確認中',''],
 ];
 for (const [impact, palette] of cases) {
  const fields=labels.map((label,index)=>({label,text:index===0?impact:'様子見の補足'}));
  const report={as_of:expected.asOf,date:expected.date,symbol:expected.symbol,generation:expected.generation,
   company_name:null,analysis_cutoff:'2026-11-18T16:15:00+09:00',fields};
  const html=ui.fundamentalMarkup(report,expected);
  a.ok(html.includes('class="discord-embed'+palette+'"'));
  a.ok(html.includes(impact));
  a.match(html,/<dt>注意点<\/dt><dd>様子見の補足<\/dd>/);
 }
});
test('verified disclosure and Sources fields render only safe titled HTTPS links',()=>{
 const expected={asOf:'2026-11-19',date:'2026-11-18',symbol:'234A',generation:'a'.repeat(64)};
 const fields=['材料インパクト','事業概要','足元材料','ファンダ要点','注意点','開示リンク','Sources']
  .map(label=>({label,text:'確認済みの本文'}));
 fields[1].text='[事業概要内の文字列](https://body.example/)';
 fields[3].text='判断の根拠\n・[決算解説 [資料]](https://fundamental.example/report)';
 fields[5].text='・[2026-11-18 決算資料 \\[別紙\\](15:00)](https://disclosure.example/file?a=1&b=2)\n'
  +'[危険](javascript:alert%281%29)\n[HTTP](http://insecure.example/)\n[無題](https://invalid [url])';
 fields[6].text='・[公式IR・開示一覧 <IR>](https://source.example/)\n'
  +'[認証情報付き](https://user:pw@source.example/)\n[https://bare.example/](https://bare.example/)\n'
  +'https://unlabeled.example/\n<a href="https://markup.example/">未確認</a>';
 const html=ui.fundamentalMarkup({as_of:expected.asOf,date:expected.date,symbol:expected.symbol,
  generation:expected.generation,company_name:null,analysis_cutoff:'2026-11-18T16:15:00+09:00',fields},expected);
 a.equal((html.match(/<a href=/g)||[]).length,3);
 a.match(html,/・<a href="https:\/\/disclosure\.example\/file\?a=1&amp;b=2" target="_blank" rel="noopener noreferrer">2026-11-18 決算資料 \[別紙\]\(15:00\)<\/a>/);
 a.match(html,/・<a href="https:\/\/source\.example\/" target="_blank" rel="noopener noreferrer">公式IR・開示一覧 &lt;IR&gt;<\/a>/);
 a.match(html,/<dt>ファンダ要点<\/dt><dd>判断の根拠<br>・<a href="https:\/\/fundamental\.example\/report" [^>]+>決算解説 \[資料\]<\/a>/);
 a.match(html,/\[事業概要内の文字列\]\(https:\/\/body\.example\/\)/);
 a.doesNotMatch(html,/href="(?:javascript|http:|https:\/\/(?:invalid|user:|bare\.example|unlabeled\.example|body\.example))/);
 a.match(html,/&lt;a href=&quot;https:\/\/markup\.example\/&quot;&gt;/);
});
test('chart gaps never joined and values not normalized to fake zero',()=>{const html=ui.chart([{date:'2026-11-17',equity_yen:100},{date:'2026-11-18',equity_yen:null},{date:'2026-11-19',equity_yen:120}]);a.equal((html.match(/<polyline/g)||[]).length,2);a.ok(!/NaN|Infinity/.test(html));a.ok(ui.chart([{date:'2026-11-19',equity_yen:null}]).includes('未確定'));});
test('untrusted labels escaped and unresolved metrics never shown',()=>{a.ok(!ui.history([{date:'<script>',symbol:'<img>',state:'<script>'}]).includes('<script>'));a.ok(ui.metrics(null).includes('未確定'));a.ok(!ui.metrics(null).includes('0円'));});
test('member transport never loads owner inputs, worker or notifications',()=>{const js=fs.readFileSync(path.join(src,'member-loader.js'),'utf8');a.doesNotMatch(js,/new-a-finite|input\/manifest|new Worker|notification-preferences/);});


test('settled history paginates after level confirmation across sparse source pages, retaining original selectors',async()=>{
 const exit=['2026-11-19',120,2000,.2],entry=['2026-11-12',100,100,10000];
 const rows=Array.from({length:12},(_,i)=>({symbol:String(1000+i),item:'2.2026-11-10.'+(1000+i),
  levels:[['EXPIRED',false,null,null],['FILLED',true,entry,i===8?exit:null],
   ['FILLED',true,entry,[2,7,8,11].includes(i)?exit:null]]}));
 let reads=[];
 const read=async i=>{reads.push(i);return rows[i];},matches=rows.map((_,i)=>i);
 const first=await ui.settledHistoryPage(matches,read,'return_priority',0,2);
 a.deepEqual(Array.from(first.rows,r=>r.symbol),['1002','1007']);
 a.equal(first.hasMore,true);a.equal(first.total,null);a.equal(Math.max(...reads),8);
 const second=await ui.settledHistoryPage(matches,read,'return_priority',2,2);
 a.deepEqual(Array.from(second.rows,r=>r.item),['2.2026-11-10.1008','2.2026-11-10.1011']);
 a.equal(second.hasMore,false);a.equal(second.total,4);
 const medium=await ui.settledHistoryPage(matches,read,'medium',0,20);
 a.deepEqual(Array.from(medium.rows,r=>r.symbol),['1008']);a.equal(medium.total,1);
 const empty=await ui.settledHistoryPage(matches,read,'defensive',0,20);
 a.equal(empty.rows.length,0);a.equal(empty.total,0);
 const reverse=await ui.settledHistoryPage([...matches].reverse(),read,'return_priority',0,2);
 a.deepEqual(Array.from(reverse.rows,r=>r.symbol),['1011','1008']);
 await a.rejects(ui.settledHistoryPage(matches,async()=>{throw Error('generation changed');},'medium',0,20),/generation changed/);
});

test('holding total sums displayed amounts and keeps unknown prices unknown',()=>{
 a.equal(ui.holdingProfitTotal(['-2,300円 (-4.2%)','+2,100円 (+1.94%)','-900円 (-1.01%)',
  '-5,200円 (-7.54%)','+1,400円 (+0.72%)','-1,100円 (-4.12%)','+2,250円 (+1.41%)',
  '-7,700円 (-6.8%)','-16,200円 (-5.91%)']),-27650);
 a.equal(ui.holdingProfitTotal(['+500円 (+2%)','−200円 (-1%)']),300);
 a.equal(ui.holdingProfitTotal(['0円 (0%)']),0);
 for(const values of [['未確認'],['+500円','未確認'],['1,20円'],['+2%'],['NaN円']])a.equal(ui.holdingProfitTotal(values),null);
});

test('selected history shows the 6, 5 or 8 session settlement and colors only nonzero profit',()=>{
 const entry=['2026-11-02',100,100,10000];
 const row={date:'2026-11-01',symbol:'234A',companyName:'合成',chartAllowed:true,signalClose:99,
  d5:['2026-11-06',99991,false],d6:['2026-11-09',99992,false],
  levels:[['FILLED',true,entry,['2026-11-10',110,1000,.1]],
   ['FILLED',true,entry,['2026-11-06',90,-1000,-.1]],
   ['FILLED',true,entry,['2026-11-11',100,0,0]]]};
 const defensive=ui.referenceHistoryTable([row],'defensive'),medium=ui.referenceHistoryTable([row],'medium'),profit=ui.referenceHistoryTable([row],'return_priority');
 a.match(defensive,/決済日・始値<small>6営業日目/);a.match(medium,/決済日・始値<small>5営業日目/);
 a.match(profit,/決済日・始値<small>8営業日目/);
 a.match(defensive,/2026-11-10<small>寄付 110円/);a.match(medium,/2026-11-06<small>寄付 90円/);
 a.match(profit,/2026-11-11<small>寄付 100円/);
 a.match(defensive,/cloud-history-result positive"><strong>\+1,000円<\/strong><small>\+10%/);
 a.match(medium,/cloud-history-result negative"><strong>-1,000円<\/strong><small>-10%/);
 a.match(profit,/cloud-history-result"><strong>0円<\/strong><small>0%/);
 for(const markup of [defensive,medium,profit])a.doesNotMatch(markup,/5営業日後 終値|6営業日後 始値|99,991|99,992/);
 const forced=structuredClone(row);forced.levels[2]=['FORCED_EXIT_RESTRICTED',true,entry,['2026-11-04',80,-2000,-.2]];
 const actual=ui.referenceHistoryTable([forced],'return_priority');
 a.match(actual,/強制決済 · 整理銘柄入り/);a.match(actual,/2026-11-04<small>寄付 80円/);
 const neutral=structuredClone(row);neutral.levels[2][3][2]=-.0000001;neutral.levels[2][3][3]=-.00000000001;
 a.doesNotMatch(ui.referenceHistoryTable([neutral],'return_priority'),/cloud-history-result (?:positive|negative)/);
});

test('history date ordering follows the pre-sorted settlement index rather than the detection dates',()=>{
 const index={names:[],rows:[['2026-10-30','1003',null],['2026-11-01','1001',null],['2026-11-04','1002',null]]};
 const filters={symbol:'',from:'',through:'',order:'newest'};
 a.deepEqual(Array.from(ui.matchingHistory(index,filters)),[0,1,2]);
 a.deepEqual(Array.from(ui.matchingHistory(index,{...filters,order:'oldest'})),[2,1,0]);
 a.deepEqual(Array.from(ui.matchingHistory(index,{...filters,order:'symbol'})),[1,2,0]);
});

// A small DOM fixture exercises node moves and identity without adding a browser dependency.
function stockLayoutDocument() {
 const doc={};
 const descendants=node=>node.children.flatMap(child=>[child,...descendants(child)]);
 const matches=(node,selector)=>{
  const tag=selector.match(/^[a-z][\w-]*/)?.[0];
  if(tag&&node.localName!==tag)return false;
  const id=selector.match(/#([\w-]+)/)?.[1];
  if(id&&node.getAttribute('id')!==id)return false;
  for(const [,name] of selector.matchAll(/\.([\w-]+)/g))if(!node.classList.contains(name))return false;
  for(const [,name,value] of selector.matchAll(/\[([\w-]+)(?:="([^"]*)")?\]/g)){
   if(!node.hasAttribute(name)||value!==undefined&&node.getAttribute(name)!==value)return false;
  }
  return true;
 };
 class Node {
  constructor(tag,text=''){this.localName=tag;this.value=text;this.childNodes=[];this.attrs=new Map();this.ownerDocument=doc;
   this.dataset=new Proxy({},{set:(obj,key,value)=>{obj[key]=value;this.attrs.set('data-'+key.replace(/[A-Z]/g,c=>'-'+c.toLowerCase()),String(value));return true;}});}
  get children(){return this.childNodes.filter(node=>node.localName);}
  get cells(){return this.localName==='tr'?this.children.filter(node=>['td','th'].includes(node.localName)):undefined;}
  get className(){return this.getAttribute('class')||'';}
  set className(value){this.setAttribute('class',value);}
  get classList(){return {contains:name=>this.className.split(/\s+/).includes(name),add:(...names)=>{this.className=[...new Set([...this.className.split(/\s+/).filter(Boolean),...names])].join(' ');}};}
  get textContent(){return this.localName?this.childNodes.map(node=>node.textContent).join(''):this.value;}
  set textContent(value){this.replaceChildren(new Node(null,String(value)));}
  get hidden(){return this.hasAttribute('hidden');}
  set hidden(value){if(value)this.setAttribute('hidden','');else this.attrs.delete('hidden');}
  setAttribute(name,value){this.attrs.set(name,String(value));}
  getAttribute(name){return this.attrs.get(name)??null;}
  hasAttribute(name){return this.attrs.has(name);}
  append(...nodes){for(let node of nodes){if(typeof node==='string')node=new Node(null,node);node.remove();node.parentNode=this;this.childNodes.push(node);}}
  prepend(...nodes){const old=[...this.childNodes];this.replaceChildren(...nodes,...old);}
  replaceChildren(...nodes){for(const node of this.childNodes)node.parentNode=null;this.childNodes=[];this.append(...nodes);}
  remove(){if(this.parentNode){this.parentNode.childNodes=this.parentNode.childNodes.filter(node=>node!==this);this.parentNode=null;}}
  querySelectorAll(selector){let current=[this],direct=false;
   for(const part of selector.replaceAll('>',' > ').trim().split(/\s+/)){
    if(part===':scope')continue;
    if(part==='>'){direct=true;continue;}
    current=[...new Set(current.flatMap(node=>(direct?node.children:descendants(node)).filter(child=>matches(child,part))))];direct=false;
   }
   return current;
  }
  querySelector(selector){return this.querySelectorAll(selector)[0]??null;}
 }
 doc.createElement=tag=>new Node(tag);
 doc.createTextNode=text=>new Node(null,text);
 doc.node=(tag,attrs={},...children)=>{const node=doc.createElement(tag);for(const [key,value] of Object.entries(attrs))node.setAttribute(key,value);node.append(...children);return node;};
 doc.fingerprint=node=>JSON.stringify([node.localName,[...node.attrs],node.value,node.childNodes.map(doc.fingerprint)]);
 return doc;
}

function stockLayoutFixture() {
 const doc=stockLayoutDocument(),n=doc.node;
 const stat=(label,value,date)=>n('div',{},n('dt',{},label),n('dd',{},value,...(date?[n('small',{},date)]:[])));
 const details=(profit='1,700円（6.8%）',exitDate)=>n('div',{class:'cloud-stock-detail'},
  n('dl',{class:'scenario-stats'},stat('対象日終値','267円','2026-12-02'),stat('検出日終値','248円','2026-11-18'),
   stat('仮想開始価格','250円','2026-11-27'),stat(exitDate?'仮想決済 成績':'仮想保有 評価損益',profit,exitDate)),
  n('div',{class:'actions'},n('button',{'data-member-fundamental':'7.2026-11-18.2120',class:'cloud-stock-action'},'ファンダ'),
   n('a',{href:'https://jp.tradingview.com/chart/?symbol=TSE%3A2120',class:'cloud-stock-action'},'チャート')));
 const holdingDetail=details(),button=holdingDetail.querySelector('button'),chart=holdingDetail.querySelector('a');
 const holding=n('tr',{'data-original-row':'holding'},n('td',{'data-label':'銘柄'},'LIFULL (2120)',holdingDetail),
  n('td',{'data-label':'評価損益'},n('span',{class:'cloud-pnl positive'},'+1,700円 ',n('small',{},'（+6.8%）'))),
  n('td',{'data-label':'仮想買付日'},'2026-11-27'),n('td',{'data-label':'仮想決済予定日'},'2026-12-08'));
 const watchDetail=details();
 const stats=watchDetail.querySelector('dl');
 stats.replaceChildren(stat('対象日終値','未確認'),stat('検出日終値','248円','2026-11-18'),stat('個別成績','未確定'));
 const watchStock=n('span',{class:'cloud-stock'},n('strong',{},'監視銘柄'),n('small',{},'2120'));
 const watch=n('tr',{'data-current-watch':'',hidden:'','data-original-row':'watch'},n('td',{},watchStock),n('td',{},'2026-11-18'),n('td',{},watchDetail));
 const endedDetail=details('-2,500円（-10%）','2026-12-02');
 const ended=n('article',{'data-reference-kind':'HOLD_ENDED','data-reference-symbol':'2120'},
  n('span',{class:'cloud-stock'},'LIFULL'),n('div',{class:'cloud-card-pnl'},n('small',{},'確定損益'),
   n('span',{class:'cloud-pnl negative'},'-2,500円 ',n('small',{},'（-10%）'))),endedDetail);
 const other=n('article',{'data-reference-kind':'HOLD_STARTED'},n('div',{class:'cloud-card-pnl'},
  n('span',{class:'cloud-pnl'},'別の損益')),details());
 const fragment=n('main',{},n('section',{id:'new-a-model-holdings'},n('table',{'data-finite-table':'holdings'},n('tbody',{},holding))),
  n('section',{'aria-labelledby':'new-a-watch-heading'},n('table',{},n('tbody',{},watch))),n('div',{class:'cloud-stock-grid'},ended,other));
 const source=fs.readFileSync(path.join(src,'member-loader.js'),'utf8');
 const begin=source.indexOf('  function normalizeCurrentStockLayout(fragment) {');
 const end=source.indexOf('  function acknowledgeSourceHolds(',begin);
 a.ok(begin>0&&end>begin);
 const normalize=vm.runInNewContext('('+source.slice(begin,end).trim()+')',{document:doc});
 return {doc,fragment,holding,holdingDetail,watch,watchStock,watchDetail,ended,endedDetail,other,button,chart,normalize};
}

test('current rows keep prices, dates, hidden watches and original fundamental nodes in a single layout',()=>{
 const f=stockLayoutFixture(),item=f.button.getAttribute('data-member-fundamental'),items=new Map([[item,f.button]]);
 f.normalize(f.fragment);
 a.equal(f.holding.cells.length,1);a.equal(f.holding.cells[0].getAttribute('colspan'),'4');
 a.ok(f.holding.classList.contains('cloud-current-row'));
 a.equal(f.holding.querySelector('.cloud-current-stock').textContent,'LIFULL (2120)');
 a.match(f.holding.querySelector('.cloud-current-result').textContent,/^評価損益\+1,700円/);
 a.deepEqual(f.holdingDetail.querySelector('dl').children.map(node=>node.dataset.stockField),['current','signal','entry','planned']);
 a.equal((f.holding.textContent.match(/1,700円/g)||[]).length,1);
 a.equal((f.holding.textContent.match(/2026-11-27/g)||[]).length,1);
 for(const value of ['267円','248円','250円','2026-12-02','2026-11-18','2026-11-27','2026-12-08'])a.ok(f.holding.textContent.includes(value),value);
 a.equal(f.holdingDetail.querySelector('button'),f.button);a.equal(items.get(item),f.button);
 a.equal(f.button.getAttribute('data-member-fundamental'),item);a.equal(f.holdingDetail.querySelector('a'),f.chart);
 a.equal(f.chart.getAttribute('href'),'https://jp.tradingview.com/chart/?symbol=TSE%3A2120');
 a.equal(f.watch.hidden,true);a.ok(f.watch.hasAttribute('data-current-watch'));a.equal(f.watch.cells.length,1);
 a.equal(f.watch.querySelector('.cloud-stock'),f.watchStock);
 a.equal(f.watch.querySelector('.cloud-current-meta').textContent,'監視開始日2026-11-18');
 a.match(f.watchDetail.textContent,/対象日終値未確認/);a.doesNotMatch(f.watchDetail.textContent,/個別成績未確定/);
 a.equal(f.holding.getAttribute('data-original-row'),'holding');a.equal(f.watch.getAttribute('data-original-row'),'watch');
 const snapshot=f.doc.fingerprint(f.fragment);f.normalize(f.fragment);a.equal(f.doc.fingerprint(f.fragment),snapshot);
});

test('daily exit omits signal and settlement but keeps entry, profit and differing values',()=>{
 const f=stockLayoutFixture();f.normalize(f.fragment);
 a.equal((f.ended.textContent.match(/2,500円/g)||[]).length,1);
 a.deepEqual(f.endedDetail.querySelector('dl').children.map(node=>node.dataset.stockField),['current','entry']);
 a.doesNotMatch(f.endedDetail.textContent,/検出日終値|仮想決済日|2026-11-18/);
 a.match(f.endedDetail.textContent,/仮想開始価格250円2026-11-27/);
 a.ok(f.ended.querySelector('.cloud-card-pnl').classList.contains('cloud-current-result'));
 a.ok(f.other.textContent.includes('別の損益'));a.ok(f.other.textContent.includes('1,700円（6.8%）'));
 a.equal(f.ended.getAttribute('data-reference-kind'),'HOLD_ENDED');
 a.equal(f.ended.getAttribute('data-reference-symbol'),'2120');
 const source=fs.readFileSync(path.join(src,'member-loader.js'),'utf8');
 a.match(source,/if \(!aggregatesOnly\) \{\s*addHoldingProfitTotal\(template.content\);\s*acknowledgeSourceHolds\(template.content,asOf\);\s*normalizeCurrentStockLayout\(template.content\);\s*\}/);
});

test('all seven daily labels use one price row while preserving actions and reasons',()=>{
 for(const kind of ['HOLD_SKIPPED','HOLD_STARTED','FORCED_EXIT','HOLD_ENDED','WATCH_STARTED','WATCH_TERMINAL','ENTRY_CANDIDATE']){
  const f=stockLayoutFixture(),card=f.ended,stats=f.endedDetail.querySelector('dl');
  const [current,signal,entry,outcome]=stats.children;
  const trade=kind.startsWith('HOLD_')||kind==='FORCED_EXIT';
  const button=card.querySelector('button'),chart=card.querySelector('a');
  card.setAttribute('data-reference-kind',kind);
  if(!trade||kind==='HOLD_SKIPPED'){
   card.querySelector('.cloud-card-pnl').remove();
   outcome.querySelector('dt').textContent='個別成績';outcome.querySelector('dd').textContent='未確定';
   if(!trade)entry.remove();
   else{
    entry.querySelector('dt').textContent='開始価格（参考）';
    card.append(f.doc.node('small',{},'注文上限超過'));
   }
  }else if(kind==='HOLD_STARTED'){
   card.querySelector('.cloud-pnl').textContent='未確認';
   outcome.querySelector('dt').textContent='個別成績';outcome.querySelector('dd').textContent='仮想保有中・評価未確認';
  }
  f.normalize(f.fragment);
  a.deepEqual(stats.children,[current,trade?entry:signal],kind);
  a.equal(card.querySelector('button'),button);a.equal(card.querySelector('a'),chart);
  if(kind==='HOLD_SKIPPED')a.match(card.textContent,/開始価格（参考）.*注文上限超過/);
  if(kind==='HOLD_STARTED')a.match(card.textContent,/未確認/);
 }
});

test('distinct entry dates and unresolved valuations remain visible instead of being normalized to duplicates',()=>{
 const f=stockLayoutFixture();
 const stats=f.holdingDetail.querySelector('dl'),entry=stats.children.find(node=>node.querySelector('dt').textContent==='仮想開始価格');
 entry.querySelector('small').textContent='2026-11-26';
 const outcome=stats.children.find(node=>node.querySelector('dt').textContent==='仮想保有 評価損益');
 outcome.querySelector('dt').textContent='個別成績';outcome.querySelector('dd').textContent='仮想保有中・評価未確認';
 f.holding.querySelector('.cloud-pnl').textContent='未確認';
 f.normalize(f.fragment);
 a.deepEqual(stats.children.map(node=>node.dataset.stockField),['current','signal','entry','entry-date','planned','outcome']);
 a.ok(f.holding.textContent.includes('2026-11-26'));a.ok(f.holding.textContent.includes('仮想買付日2026-11-27'));
 a.ok(f.holding.textContent.includes('個別成績仮想保有中・評価未確認'));
 a.equal(f.holding.querySelector('.cloud-current-result').textContent,'評価損益未確認');
 a.equal(f.watchDetail.querySelector('dl').children[0].dataset.stockField,'current');
 a.equal(f.watchDetail.querySelector('dl').children[1].dataset.stockField,'signal');
});
