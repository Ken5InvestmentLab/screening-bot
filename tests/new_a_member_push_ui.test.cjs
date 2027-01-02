// Every browser object, service worker, API, account and subscription is synthetic.
const { test } = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { createHash, webcrypto } = require('node:crypto');
const path = require('node:path');
const vm = require('node:vm');
const base = path.join(__dirname,'../weak-early-beta-gate/scripts/new-a-ui-source');
const source = readFileSync(path.join(base,'assets/member-settings.js'),'utf8');
const origin = 'https://cloud.invalid';
const endpoint = 'https://delivery.invalid/dummy-test-subscription';
const hash = createHash('sha256').update(endpoint).digest('hex');
const publicKey = Buffer.concat([Buffer.from([4]),Buffer.alloc(64,1)]).toString('base64url');
const session = 'a'.repeat(64);
const android = 'Android 15; Mobile Chrome/140.0.0';
const defaults = { entry:true,exit:true,rights:true,earnings:true };
const saved = { revision:3,save_binding:'b'.repeat(64),preferences:{},view_preferences:{theme:'dark',font_size:'standard',page_size:20} };
const all = node => [node,...node.children.flatMap(all)];
function element(tag) {
 return {
  tag,children:[],events:{},attrs:{},dataset:{},hidden:false,disabled:false,
  append(...nodes) { this.children.push(...nodes); },
  replaceChildren(...nodes) { this.children = nodes; },
  setAttribute(key,value) { this.attrs[key]=value; },
  addEventListener(type,handler) { this.events[type]=handler; },
  focus() { this.focused=true; },
 };
}
async function mount(options={}) {
 const out=element('div'), status=element('p'), controller=new AbortController();
 const calls=[], writes=[], timeline=[], busy=[];
 const device=options.device ?? 'absent';
 const registered=['active','paused','expired','other'].includes(device);
 const data = {
  phase:'paid',owner:false,eligible:true,available:true,public_key:publicKey,
  beta_until_ms:null,beta_now_ms:null,
  revision:registered ? 1 : 0,device,choices:{...defaults},test:'none',...options.server,
 };
 const local = { alive:true,permission:options.permission ?? (registered ? 'granted' : 'default'),
  selection:{ preset:'return_priority',event_filter:0,...options.selection },
  cleanupError:options.cleanupError,deny:false,expired:false,
 };
 function subscription(address=endpoint) {
  return {
   endpoint:address,
   options:{ applicationServerKey:Buffer.from(options.key ?? publicKey,'base64url') },
   toJSON() { return { endpoint:address,expirationTime:null,keys:{p256dh:'synthetic',auth:'synthetic'} }; },
   async unsubscribe() {
    timeline.push('unsubscribe');
    if (local.cleanupError) return false;
    local.sub=null;
    return true;
   },
  };
 }
 local.sub = (options.sub ?? registered) ? subscription() : null;
 const sw={ state:'activated',scriptURL:origin+'/cloud-app/notify-sw.js' };
 const registration = {
  scope:origin+'/cloud-app/',active:sw,
  pushManager:{
   async getSubscription() { return local.sub; },
   async subscribe(init) {
    timeline.push('subscribe');
    local.subscribe=init;
    local.sub=subscription();
    return local.sub;
   },
  },
 };
 let existing = local.sub ? registration : null;
 if (options.legacy) existing = { scope:origin+'/',active:{scriptURL:origin+'/legacy.js'},pushManager:registration.pushManager };
 if (options.wrongWorker) sw.scriptURL=origin+'/cloud-app/old.js';
 const navigator={
  userAgent:options.ua ?? android,standalone:options.standalone ?? false,...options.navigator,
  serviceWorker:{
   async getRegistration(scope) { timeline.push('inspect:'+scope); return existing; },
   async register(script,args) {
    timeline.push('register');
    local.register={script,...args};
    existing=registration;
    if (options.installing) {
     registration.active=null;
     registration.installing={
      ...sw,state:'installing',
      addEventListener(_,handler) {
       queueMicrotask(() => {
        this.state='activated'; registration.active=this; registration.installing=null;
        handler();
       });
      },
      removeEventListener(){},
     };
    }
    return registration;
   },
  },
 };
 const Notification={
  get permission(){ return local.permission; },
  async requestPermission(){
   timeline.push('permission');
   local.permission=options.decision ?? 'granted';
   if (options.onPermission) await options.onPermission(local, controller);
   return local.permission;
  },
 };
 const transport=async(url,init) => {
  const headers=init.headers || {}, method=init.method || 'GET';
  const isPush=headers['x-cloud-member-push']==='v1';
  calls.push({url,headers,method,credentials:init.credentials,redirect:init.redirect,cache:init.cache});
  if (options.page && url==='/api/cloud/new-a-view/session') {
   const during=options.page==='guest' || options.page==='betaMember';
   return new Response(null,{status:204,headers:{
    'x-cloud-member-session':session,'x-cloud-member-access':during ? 'premium' : 'free',
    ...(during ? {'x-cloud-campaign-start':String(campaignEnd-3600000),
     'x-cloud-campaign-end':String(campaignEnd),'x-cloud-campaign-now':String(campaignEnd-10000)} : {}),
    ...(options.page==='guest' ? {'x-cloud-campaign-view-only':'true'} : {}),
   }});
  }
  if (options.page && headers['x-cloud-member-selection']==='v1') {
   return Response.json({revision:4,save_binding:'c'.repeat(64),selection:local.selection});
  }
  if (!isPush) return Response.json(saved);
  if (method==='GET') {
   timeline.push('GET:'+data.device);
   if (local.offline) throw Error('offline');
   if (options.read) return options.read(data,local,writes);
   return Response.json(data);
  }
  const body=JSON.parse(init.body);
  writes.push(body);
  timeline.push('PUT:'+body.action);
  if (options.write) return options.write(body,data,local,subscription);
  if (body.action==='test') data.test='accepted';
  else if (body.action==='revoke') { data.device='absent'; data.revision=0; }
  else {
   data.device=body.enabled===false ? 'paused' : 'active';
   data.choices=body.choices;
   data.revision++;
  }
  return Response.json(data);
 };
 const context=vm.createContext({
  navigator,Notification,CloudScreenLayout:options.layout,PushManager:options.unsupported ? null : function(){},
  location:{origin,hash:options.anchor ?? ''},document:{createElement:element},
  isSecureContext:options.secure ?? true,fetch:transport,crypto:webcrypto,atob,AbortController,
  structuredClone,setTimeout,clearTimeout,TextEncoder,matchMedia:() => ({matches:!!options.pwa}),
  ...options.clock?.runtime,
 });
 vm.runInContext(source,context);
 if(options.page){
  const nodes={'member-state':status,'member-content':out,'member-retry':element('button')};
  Object.assign(context.document,{documentElement:element('html'),visibilityState:'visible',
   body:{dataset:{page:'settings',memberSelection:'v1'}},getElementById:key=>nodes[key],addEventListener(){}});
  Object.assign(context,{setInterval(){},addEventListener(){}});
  const loader = readFileSync(path.join(base,'assets/member-loader.js'),'utf8');
  // The retained notification panel is tested separately from the shipped settings shell.
  vm.runInContext(options.currentUi ? loader : loader.replace('const notificationControlsEnabled = false;',
   'const notificationControlsEnabled = true;'),context);
  await new Promise(resolve=>setImmediate(resolve));
 } else await context.mountMemberSettings(out,status,{
  signal:controller.signal,active:()=>local.alive && !controller.signal.aborted,
  session,verifyAccess:async()=>!local.expired,accessDenied(){local.deny=true;local.alive=false;},
  setBusy(value) { busy.push(value); },
  readSelection:async()=>{
   timeline.push('selection');
   if (options.noSelection) throw Error('selection_unavailable');
   return local.selection;
  },
  ...(options.modal ? {close(){controller.abort();}} : {}),
 });
 const find=value=>all(out).find(node=>node.id===value || node.textContent===value);
 const click=async(value,trusted=true)=>{
  const item=find(value);
  assert.ok(item,'Missing button '+value);
  return item.events.click({isTrusted:trusted});
 };
 const tab=()=>click('cloud-setting-tab-notifications');
 const toggle=key=>click('cloud-notice-'+(key||'device'));
 const checked=key=>find('cloud-notice-'+(key||'device')).attrs['aria-checked']==='true';
 const content=()=>all(out).map(node=>node.textContent).join(' ');
 const message=()=>all(out).find(node=>node.className==='notice-message').textContent;
 const effects=()=>timeline.filter(item=>['permission','register','subscribe','unsubscribe'].includes(item)||item.startsWith('PUT:'));
 return {out,status,local,tab,find,click,toggle,checked,content,message,effects,calls,writes,timeline,data,controller,busy,subscription};
}
const send='この端末にテスト通知を送る';
const unlink='この端末の登録を解除';
const confirm='登録を解除する';
const pilot={phase:'owner_test',owner:true};
const campaignEnd=Date.parse('2032-06-09T15:00:00Z'); // A synthetic Japanese midnight.
const beta=remaining=>({beta_until_ms:campaignEnd,beta_now_ms:campaignEnd-remaining});
const free={eligible:false,available:false,public_key:null,beta_now_ms:null,beta_until_ms:null};
function campaignClock(){
 let now=20,id=0;
 const jobs=new Map();
 return {
  runtime:{
   performance:{now:()=>now},
   setTimeout(handler,delay){ jobs.set(++id,{handler,at:now+delay}); return id; },
   clearTimeout(handle){ jobs.delete(handle); },
  },
  pending:()=>jobs.size,
  advance(ms,run=true){
   now+=ms;
   for(const [key,job] of [...jobs]) if(run && job.at<=now && jobs.delete(key)) job.handler();
  },
 };
}

test('free beta members can opt in and edit kinds until the exclusive server boundary, then pause and release only',async()=>{
 const clock=campaignClock();
 const ui=await mount({server:beta(100),clock,anchor:'#notifications'});
 assert.match(ui.content(),/オープンベータ期間中.*6月10日からPremium限定/);
 assert.equal(ui.find('cloud-notice-device').disabled,false);
 assert.equal(clock.pending(),1);
 await ui.toggle(); await ui.toggle('exit');
 assert.equal(ui.checked(),true);
 assert.equal(ui.checked('exit'),false);
 assert.deepEqual(ui.effects(),['permission','register','subscribe','PUT:enroll','PUT:settings']);
 clock.advance(99);
 assert.equal(ui.find('cloud-notice-entry').disabled,false);
 Object.assign(ui.data,free);
 clock.advance(1);
 assert.equal(clock.pending(),0);
 assert.match(ui.content(),/通知はPremium会員限定.*配信は停止中/);
 assert.equal(ui.find('cloud-notice-device').attrs['aria-label'],'Premium利用時に受け取る');
 assert.match(ui.content(),/Premium利用時に受け取る/);
 assert.doesNotMatch(ui.content(),/オープンベータ期間中|1通にまとめて/);
 await ui.toggle('entry');
 assert.equal(ui.writes.length,2);
 await ui.toggle();
 assert.equal(ui.writes.at(-1).enabled,false);
 assert.equal(ui.checked(),false);
 assert.equal(ui.find('cloud-notice-device').disabled,true);
 await ui.toggle(); await ui.click(unlink); await ui.click(confirm);
 assert.deepEqual(ui.writes.map(body=>body.action),['enroll','settings','settings','revoke']);
 assert.equal(ui.local.sub,null);
});

test('shipped settings omit notifications even on a notification deep link',async()=>{
 for (const page of ['betaMember','free']) {
  const ui=await mount({currentUi:true,page,anchor:'#notifications',clock:campaignClock(),
   server:page==='free' ? free : beta(10000)});
  assert.equal(ui.find('cloud-setting-tab-notifications'),undefined);
  assert.equal(ui.find('cloud-notice-device'),undefined);
  assert.ok(!ui.calls.some(c=>c.headers['x-cloud-member-selection'] || c.headers['x-cloud-member-push']));
  assert.deepEqual(ui.effects(),[]);
  assert.match(ui.content(),/テーマ.*文字サイズ/);
  ui.controller.abort();
 }
});

test('normal settings open on display with the PC layout intact, without push or selection queries',async()=>{
 for (const page of ['betaMember','free']) {
  const layout={get:()=> 'pc',save:()=>assert.fail('unexpected layout change')};
  const ui=await mount({page,layout,clock:campaignClock(),server:page==='free' ? free : beta(10000)});
  assert.equal(ui.find('cloud-setting-tab-display').attrs['aria-selected'],'true');
  assert.equal(ui.find('cloud-setting-pane-notifications').hidden,true);
  assert.equal(ui.find('cloud-screen-layout').value,'pc');
  assert.ok(!ui.calls.some(c=>c.headers['x-cloud-member-selection'] || c.headers['x-cloud-member-push']));
  assert.deepEqual(ui.timeline,[]);
  await ui.tab(); await ui.click('cloud-setting-tab-display');
  assert.equal(ui.find('cloud-screen-layout').value,'pc');
  assert.deepEqual(ui.effects(),[]);
  ui.controller.abort();
 }
});

test('the member loader opens real settings for free members during and after beta, but no guest settings',async()=>{
 const options={anchor:'#notifications',selection:{preset:'medium',event_filter:3}};
 const during=await mount({...options,clock:campaignClock(),server:beta(10000),page:'betaMember'});
 assert.equal(during.out.hidden,false);
 assert.match(during.content(),/6月10日からPremium限定/);
 assert.match(during.content(),/中間 ／ 権利落ち日・決算跨ぎを除外/);
 assert.match(during.content(),/翌営業日の権利付け日.*翌営業日の決算発表/);
 assert.doesNotMatch(during.content(),/翌営業日の権利落ち/);
 assert.equal(during.find('cloud-notice-device').disabled,false);
 await during.toggle();
 assert.deepEqual(during.effects(),['permission','register','subscribe','PUT:enroll']);
 assert.ok(during.calls.every(call=>call.url.endsWith('/session') ||
  (call.url==='/api/cloud/new-a-view/preferences' && call.headers['x-cloud-member-session']===session)));
 const after=await mount({...options,clock:campaignClock(),server:free,page:'free'});
 assert.equal(after.out.hidden,false);
 assert.match(after.content(),/通知はPremium会員限定/);
 await after.toggle();
 assert.deepEqual(after.effects(),[]);
 const guest=await mount({...options,clock:campaignClock(),server:beta(10000),page:'guest'});
 assert.match(guest.status.textContent,/閲覧専用.*Discordサーバーへの参加/);
 assert.equal(guest.find('cloud-setting-tab-notifications'),undefined);
 assert.deepEqual(guest.calls.map(call=>call.url),['/api/cloud/new-a-view/session']);
});

test('the beta window never extends for a delayed timer, a slow read, or a pending permission prompt',async()=>{
 for(const remaining of [0,-1]){
  const ui=await mount({server:beta(remaining),clock:campaignClock()});
  await ui.tab(); await ui.toggle();
  assert.deepEqual(ui.effects(),[]);
  assert.match(ui.content(),/Premium会員限定/);
 }
 const slow=campaignClock();
 const aged=await mount({server:beta(2),clock:slow,read(data){slow.advance(2);return Response.json(data);}});
 await aged.tab(); await aged.toggle();
 assert.deepEqual(aged.effects(),[]);
 const sleeping=campaignClock();
 const restored=await mount({server:beta(2),clock:sleeping});
 await restored.tab(); sleeping.advance(2,false); await restored.toggle();
 assert.deepEqual(restored.effects(),[]);
 assert.match(restored.content(),/Premium会員限定/);
 const waiting=campaignClock();
 const pending=await mount({server:beta(25),clock:waiting,onPermission(){waiting.advance(25);}});
 await pending.tab(); await pending.toggle();
 assert.deepEqual(pending.effects(),['permission']);
 assert.match(pending.content(),/Premium会員限定/);
});

test('a server cutoff during a write is never reported as an active notification, without touching another account',async()=>{
 const clock=campaignClock();
 const ui=await mount({device:'paused',server:beta(500),clock,write(_,data){
  Object.assign(data,free);
  return Response.json({error:'paid_role_required'},{status:403});
 }});
 await ui.tab(); await ui.toggle();
 assert.equal(ui.checked(),false);
 assert.equal(ui.find('cloud-notice-device').disabled,true);
 assert.match(ui.content(),/Premium会員限定/);
 assert.doesNotMatch(ui.content(),/通知をオンにしました/);
 assert.equal(clock.pending(),0);
 assert.equal(ui.writes.length,1);
 assert.equal(ui.find(unlink).hidden,false);
});

test('permanent members have no beta deadline and malformed grants cannot enroll or request browser permission',async()=>{
 const clock=campaignClock();
 const paid=await mount({clock});
 await paid.tab(); clock.advance(100000);
 assert.equal(clock.pending(),0);
 assert.doesNotMatch(paid.content(),/ベータ期間中|からPremium/);
 await paid.toggle();
 assert.equal(paid.checked(),true);
 for(const server of [{beta_now_ms:campaignEnd-1},{beta_until_ms:campaignEnd},{...beta(1),beta_now_ms:'invalid'},
  {...pilot,...beta(10)}]){
  const ui=await mount({server,clock});
  await ui.tab(); await ui.toggle();
  assert.deepEqual(ui.effects(),[]);
  assert.match(ui.content(),/確認できません/);
 }
 const modal=await mount({server:beta(0x80000001),modal:true,clock});
 await modal.tab(); clock.advance(0x7fffffff);
 assert.equal(clock.pending(),1);
 modal.controller.abort();
 assert.equal(clock.pending(),0);
});

test('an owner test never promises delivery on PC, iPhone, WebView or an unavailable Android device',async()=>{
 for(const options of [{ua:'Windows Chrome/140'}, {ua:'iPhone Safari'}, {ua:android+'; wv)'}, {unsupported:true},
  {server:{...pilot,available:false}}]){
  const ui=await mount({server:pilot,...options});
  await ui.tab(); await ui.toggle();
  assert.doesNotMatch(ui.content(),/確認用の通知だけが届きます/);
  assert.equal(ui.find(send).hidden,true);
  assert.deepEqual(ui.effects(),[]);
 }
});

test('display is isolated until the notices tab opens, with an accessible keyboard path and no native prompts',async()=>{
 const ui=await mount({modal:true,anchor:'#notifications'});
 assert.equal(ui.calls.length,1);
 assert.deepEqual(ui.timeline,[]);
 const tab=ui.find('cloud-setting-tab-display');
 const notices=ui.find('cloud-setting-pane-notifications');
 assert.equal(tab.attrs['aria-selected'],'true');
 assert.equal(notices.hidden,true);
 assert.equal(ui.find('設定を保存').type,'submit');
 await ui.tab();
 assert.equal(notices.hidden,false);
 assert.equal(ui.find('cloud-notice-device').attrs.role,'switch');
 assert.equal(ui.checked(),false);
 assert.equal(ui.find('cloud-notice-entry').disabled,true);
 await ui.click('cloud-notice-device',false);
 await ui.out.children[0].events.submit({preventDefault(){}});
 assert.deepEqual(ui.effects(),[]);
 ui.find('cloud-setting-tab-notifications').events.keydown({key:'Home',preventDefault(){}});
 assert.equal(notices.hidden,true);
 assert.equal(tab.focused,true);
 assert.equal(ui.calls.length,2);
 assert.equal(ui.calls.at(-1).headers['x-cloud-device-hash'],undefined);
});

test('direct #notifications restores all 12 account conditions without any consent or subscription side effects',async()=>{
 for (const [preset,label] of Object.entries({defensive:'守り',medium:'中間',return_priority:'利益優先'})) {
  for (const [event_filter,suffix] of ['除外なし','権利落ち日を除外','決算跨ぎを除外','権利落ち日・決算跨ぎを除外'].entries()) {
   const ui=await mount({anchor:'#notifications',selection:{preset,event_filter}});
   assert.equal(ui.find('cloud-setting-pane-notifications').hidden,false);
   assert.ok(ui.content().includes(label+' ／ '+suffix));
   assert.deepEqual(ui.effects(),[]);
   assert.match(ui.content(),/ホーム画面に追加.*任意/);
  }
 }
 const loader=readFileSync(path.join(base,'assets/member-loader.js'),'utf8');
 assert.match(loader,/readSelection:[\s\S]{1,220}selectionRequest\(context.signal, session, access\)/);
});

test('only a deliberate opt-in prompts, waits for activation in the member scope and binds an individual device',async()=>{
 const ui=await mount({installing:true,legacy:true});
 await ui.tab();
 await ui.toggle();
 assert.deepEqual(ui.effects(),['permission','register','subscribe','PUT:enroll']);
 assert.deepEqual(ui.local.register,{script:'/cloud-app/notify-sw.js',scope:'/cloud-app/',updateViaCache:'none'});
 assert.equal(ui.local.subscribe.userVisibleOnly,true);
 assert.equal(Buffer.from(ui.local.subscribe.applicationServerKey).toString('base64url'),publicKey);
 assert.equal(ui.writes[0].subscription.endpoint,endpoint);
 assert.deepEqual(ui.writes[0].choices,defaults);
 assert.equal(ui.writes[0].revision,0);
 assert.equal(ui.calls.at(-1).headers['x-cloud-device-hash'],hash);
 assert.equal(ui.checked(),true);
 assert.equal(ui.find(send).hidden,true);
 for (const call of ui.calls) {
  assert.equal(call.url,'/api/cloud/new-a-view/preferences');
  assert.equal(call.headers['x-cloud-member-session'],session);
  assert.equal(call.credentials,'same-origin');
  assert.equal(call.redirect,'manual');
  assert.equal(call.cache,'no-store');
  if (call.method==='PUT') assert.equal(call.headers['content-type'],'application/json');
 }
 assert.doesNotMatch(ui.content(),/delivery\.invalid|dummy-test-subscription|synthetic/);
 assert.equal(ui.content().includes(hash),false);
 assert.equal(ui.content().includes(publicKey),false);
 assert.deepEqual(ui.busy,[true,false]);
});

test('Android Discord WebViews use the Chrome handoff before enrollment, even when the owner test is unavailable',async()=>{
 for (const server of [{}, {...pilot,available:false,public_key:null}]) {
  for (const ua of [android+'; wv)', android+' Discord/253',android+' Android WebView']) {
   const ui=await mount({server,ua,permission:'granted'});
   await ui.tab();
   assert.equal(ui.find('cloud-notice-device').disabled,true);
   assert.match(ui.content(),/この画面では通知を使えません.*Chromeで開く.*ホーム画面に追加.*アイコン.*任意.*設定.*通知.*許可/);
   assert.equal(all(ui.out).find(n=>n.tag==='img').src,'/cloud-app/cloud-192.png');
   await ui.toggle();
   assert.deepEqual(ui.effects(),[]);
  }
 }
});
test('Android Custom Tabs retain normal permissions and offer a user-initiated clean link, no automatic clipboard access',async()=>{
 const copies=[];
 const link='Chromeで開くURLをコピー';
 const ui=await mount({anchor:'#notifications',navigator:{clipboard:{writeText:async url=>copies.push(url)}}});
 assert.match(ui.content(),/Discordから開いた方へ.*Chromeで開く.*ホーム画面に追加/);
 assert.equal(ui.find('cloud-notice-device').disabled,false);
 await ui.click(link,false);
 assert.deepEqual(copies,[]);
 await ui.click(link);
 assert.deepEqual(copies,[origin+'/weak_early_beta_settings.html#notifications']);
 assert.match(ui.content(),/コピーしました/);
 assert.deepEqual(ui.effects(),[]);
 await ui.toggle();
 assert.equal(ui.checked(),true);
 assert.doesNotMatch(ui.content(),/Chromeで開くURL|ホーム画面に追加/);
});
test('Android handoff falls back to a selectable, read-only URL when clipboard is missing or blocked',async()=>{
 for (const navigator of [{},{clipboard:{writeText:async()=>{throw Error('blocked');}}}]) {
  const ui=await mount({unsupported:true,navigator});
  await ui.tab();
  await ui.click('Chromeで開くURLをコピー');
  const field=all(ui.out).find(n=>n.attrs['aria-label']==='Chromeで開くURL');
  assert.equal(field.readOnly,true);
  assert.equal(field.value,origin+'/weak_early_beta_settings.html#notifications');
  assert.equal(field.focused,true);
  assert.match(ui.content(),/長押し/);
  assert.deepEqual(ui.effects(),[]);
 }
});
test('installed Android, non-eligible and not-yet-open accounts do not see installation prompts',async()=>{
 for (const options of [{pwa:true},{server:{eligible:false}},{server:{phase:'off'}},{server:{...pilot,owner:false}}]) {
  const ui=await mount(options);
  await ui.tab();
  assert.doesNotMatch(ui.content(),/Discordから開いた方へ|Chromeで開くURL|ホーム画面/);
  assert.deepEqual(ui.effects(),[]);
 }
});

test('iPhone and iPad require the home screen even if browser APIs are present; installed apps can opt in',async()=>{
 for (const options of [{ua:'iPhone Safari'}, {ua:'Macintosh Safari',navigator:{platform:'MacIntel',maxTouchPoints:5}}]) {
  const ui=await mount(options);
  await ui.tab();
  assert.match(ui.content(),/Discord内ならSafariで開く.*Safariの「共有」.*ホーム画面に追加.*Webアプリとして開く.*アイコンから.*許可/);
  await ui.click('Safariで開くURLをコピー');
  assert.equal(all(ui.out).find(n=>n.attrs['aria-label']==='Safariで開くURL').value,origin+'/weak_early_beta_settings.html#notifications');
  assert.equal(all(ui.out).find(item=>item.tag==='img').src,'/cloud-app/cloud-180.png');
  await ui.toggle();
  assert.deepEqual(ui.effects(),[]);
 }
 for (const flags of [{pwa:true},{standalone:true}]) {
  const ui=await mount({ua:'iPhone Safari',...flags});
  await ui.tab();
  assert.doesNotMatch(ui.content(),/ホーム画面に追加/);
  await ui.toggle();
  assert.equal(ui.checked(),true);
 }
});

test('unsupported, denied, unavailable, expired or ambiguous devices never prompt, enroll or send',async()=>{
 for (const [options,expected] of [
  [{unsupported:true},/この画面では通知を使えません/],[{secure:false},/この画面では通知を使えません/],
  [{permission:'denied'},/サイト設定/],[{server:{eligible:false}},/Premium会員限定/],
  [{server:{available:false}},/利用できません/],[{server:{phase:'off'}},/準備中/],
  [{device:'expired'},/有効期限/],[{device:'other'},/別の端末またはアカウント/],
  [{device:'active',wrongWorker:true},/確認できません/],
  [{server:{device:'active'}},/確認できません/],
  [{server:{public_key:null}},/利用できません/],[{noSelection:true},/運用条件を読み込めません/],
  [{server:{choices:{entry:true}}},/確認できません/],
 ]) {
  const ui=await mount(options);
  await ui.tab();
  assert.match(ui.content(),expected);
  await ui.toggle();
  await ui.click(send);
  assert.deepEqual(ui.effects(),[]);
  if (options.device==='other') assert.equal(ui.find(unlink).hidden,true);
 }
 for (const decision of ['default','denied']) {
  const ui=await mount({decision});
  await ui.tab(); await ui.toggle();
  assert.deepEqual(ui.effects(),['permission']);
  assert.equal(ui.checked(),false);
 }
});

test('an account change, a closed panel, a changed browser endpoint or a stale application key blocks writes',async()=>{
 for (const onPermission of [local=>{local.alive=false;},(_,controller)=>controller.abort(),local=>{local.expired=true;}]) {
  const ui=await mount({onPermission});
  await ui.tab(); await ui.toggle();
  assert.deepEqual(ui.effects(),['permission']);
 }
 const changed=await mount({device:'active'});
 await changed.tab();
 changed.local.sub=changed.subscription(endpoint+'-different');
 await changed.toggle('rights');
 assert.deepEqual(changed.effects(),[]);
 const oldKey=Buffer.concat([Buffer.from([4]),Buffer.alloc(64,2)]).toString('base64url');
 const mismatch=await mount({sub:true,permission:'granted',key:oldKey});
 await mismatch.tab(); await mismatch.toggle();
 assert.deepEqual(mismatch.effects(),[]);
 assert.match(mismatch.message(),/一致しません/);
});

test('notification kinds and pause/resume apply immediately only to the current hash and preserve the subscription',async()=>{
 const ui=await mount({device:'active'});
 await ui.tab();
 assert.equal(ui.calls.at(-1).headers['x-cloud-device-hash'],hash);
 const selected={...defaults};
 for (const [i,key] of Object.keys(defaults).entries()) {
  selected[key]=false;
  await ui.toggle(key);
  assert.equal(ui.checked(key),false);
  assert.deepEqual(ui.writes.at(-1),{action:'settings',device_hash:hash,revision:i+1,enabled:true,choices:selected});
 }
 assert.match(ui.content(),/受け取る項目をオン/);
 await ui.toggle();
 assert.equal(ui.checked(),false);
 assert.equal(ui.data.device,'paused');
 assert.ok(ui.local.sub);
 assert.equal(ui.find('cloud-notice-earnings').disabled,true);
 await ui.toggle();
 assert.equal(ui.checked(),true);
 assert.deepEqual(ui.data.choices,selected);
 assert.deepEqual(ui.effects(),Array(6).fill('PUT:settings'));
});

test('a free account can pause and release its own device, without renewing permission or changing another device',async()=>{
 const ui=await mount({device:'active',permission:'denied',server:{eligible:false,available:false,public_key:null}});
 await ui.tab(); await ui.toggle();
 assert.equal(ui.checked(),false);
 assert.equal(ui.find('cloud-notice-device').disabled,true);
 await ui.toggle();
 await ui.click(unlink);
 assert.equal(ui.writes.length,1);
 await ui.click(confirm);
 assert.deepEqual(ui.writes.at(-1),{action:'revoke',revision:2,device_hash:hash});
 assert.deepEqual(ui.effects(),['PUT:settings','PUT:revoke','unsubscribe']);
 assert.ok(ui.timeline.indexOf('GET:absent')>ui.timeline.indexOf('PUT:revoke'));
 assert.ok(ui.timeline.indexOf('unsubscribe')>ui.timeline.indexOf('GET:absent'));
 assert.equal(ui.local.sub,null);
 assert.equal(ui.find(unlink).hidden,true);
 assert.match(ui.message(),/登録を解除しました/);
});

test('a partial release remains recoverable, and a failed or changed release never unsubscribes the other device',async()=>{
 const ui=await mount({device:'active',cleanupError:true});
 await ui.tab(); await ui.click(unlink); await ui.click(confirm);
 assert.match(ui.message(),/配信は停止済み/);
 assert.doesNotMatch(ui.message(),/登録を解除しました/);
 ui.local.cleanupError=false;
 await ui.click('この端末の解除を完了する');
 assert.equal(ui.writes.length,1);
 assert.equal(ui.local.sub,null);
 assert.match(ui.message(),/登録を解除しました/);
 for (const write of [
  () => Response.json({error:'device_conflict'},{status:409}),
  (_,data,local,make) => { data.device='absent';data.revision=0;local.sub=make(endpoint+'-new');return Response.json(data); },
 ]) {
  const changed=await mount({device:'active',write});
  await changed.tab(); await changed.click(unlink); await changed.click(confirm);
  assert.deepEqual(changed.effects(),['PUT:revoke']);
  assert.doesNotMatch(changed.message(),/登録を解除しました/);
 }
});

const memberTest = { self_test:'none',test_seq:0,retry_after_ms:0 };
function acceptedTest(body,data) {
 data.test_seq=body.test_seq+1;
 data.self_test='accepted';
 data.retry_after_ms=60000;
 return Response.json(data);
}

test('a paid device tests only on explicit action, with a per-device sequence independent of the pilot',async()=>{
 const clock=campaignClock();
 const ui=await mount({clock,anchor:'#notifications',device:'active',
  server:{...memberTest,owner:true,test:'clicked'},write:acceptedTest});
 const button=ui.find(send);
 assert.equal(button.hidden,false);
 assert.equal(button.disabled,false);
 assert.match(ui.content(),/1分に1回/);
 assert.doesNotMatch(ui.content(),/タップを確認しました/);
 await ui.click(send,false);
 assert.deepEqual(ui.effects(),[]);
 await Promise.all([ui.click(send),ui.click(send)]);
 assert.deepEqual(ui.effects(),['PUT:self_test']);
 assert.deepEqual(ui.writes,[{action:'self_test',device_hash:hash,revision:1,test_seq:0}]);
 assert.equal(ui.calls.at(-1).method,'GET');
 assert.equal(ui.calls.at(-1).headers['x-cloud-device-hash'],hash);
 assert.equal(button.disabled,true);
 assert.match(ui.content(),/受け付けました.*\n.*Android.*Chrome.*\n再テストまであと60秒/);
 assert.doesNotMatch(ui.content(),/受信しました|通知を表示しました|通知を開いたこと/);
 const count=ui.calls.length;
 clock.advance(59999);
 assert.match(ui.content(),/あと1秒/);
 await ui.click(send);
 assert.equal(ui.calls.length,count);
 clock.advance(1);
 assert.equal(ui.calls.length,count);
 assert.equal(button.disabled,false);
 assert.doesNotMatch(ui.content(),/再テストまで/);
 await ui.click(send);
 assert.deepEqual(ui.writes[1],{action:'self_test',device_hash:hash,revision:1,test_seq:1});
 assert.deepEqual(ui.data.choices,defaults);
 ui.controller.abort();
 assert.equal(clock.pending(),0);
});

test('opening or registering a device never sends, and a later visit restores the server countdown',async()=>{
 const clock=campaignClock();
 const ui=await mount({clock,write(body,data){
  if(body.action==='enroll'){
   Object.assign(data,memberTest,{device:'active',revision:1});
   return Response.json(data);
  }
  return acceptedTest(body,data);
 }});
 await ui.tab();
 assert.equal(ui.find(send).hidden,true);
 await ui.toggle();
 assert.deepEqual(ui.effects(),['permission','register','subscribe','PUT:enroll']);
 assert.equal(ui.find(send).hidden,false);
 await ui.click(send);
 assert.equal(ui.writes.length,2);
 ui.controller.abort();
 const next=await mount({clock,device:'active',server:{...ui.data,retry_after_ms:13001}});
 await next.tab();
 assert.equal(next.find(send).disabled,true);
 assert.match(next.content(),/あと14秒/);
 await next.click(send);
 clock.advance(13000);
 assert.match(next.content(),/あと1秒/);
 await next.click(send);
 assert.deepEqual(next.effects(),[]);
 clock.advance(1);
 assert.equal(next.find(send).disabled,false);
 assert.deepEqual(next.effects(),[]);
});

test('test controls are absent for other devices, missing capabilities, disabled settings and ungranted permission',async()=>{
 for (const changes of [
  {device:'absent'},{device:'other'},{device:'paused'},{device:'expired'},
  {server:{phase:'off'}},{server:{eligible:false}},{server:{available:false}},
  {permission:'denied'},{permission:'default'},{unsupported:true},{ua:android+'; wv)'},{ua:'iPhone Safari'},
  {server:{self_test:'bad'}},{server:{self_test:undefined}},{server:{test_seq:-1}},
  {server:{test_seq:1.5}},{server:{test_seq:Number.MAX_SAFE_INTEGER+1}},{server:{retry_after_ms:60001}},
  {server:{retry_after_ms:-1}},{server:{retry_after_ms:'500'}},{server:{retry_after_ms:undefined}},
 ]) {
  const ui=await mount({device:'active',...changes,server:{...memberTest,...changes.server},clock:campaignClock()});
  await ui.tab();
  assert.equal(ui.find(send).hidden,true,JSON.stringify(changes));
  await ui.click(send);
  assert.deepEqual(ui.effects(),[]);
 }
 const previous=await mount({device:'active',server:memberTest,clock:campaignClock()});
 await previous.tab();
 previous.local.sub=previous.subscription(endpoint+'-replaced');
 await previous.click(send);
 assert.deepEqual(previous.effects(),[]);
 const stale=await mount({device:'active',server:memberTest,clock:campaignClock()});
 await stale.tab(); stale.local.expired=true; await stale.click(send);
 assert.deepEqual(stale.effects(),[]);
});

test('manual readback distinguishes acceptance, receipt, display and opening on iOS and desktop',async()=>{
 for(const [options,hint] of [
  [{ua:'iPhone Safari',standalone:true},/設定.*通知.*天底極致/],
  [{ua:'Macintosh; Safari'},/端末とブラウザの通知設定/],
  [{ua:'Windows Chrome/140'},/端末とブラウザの通知設定/],
 ]) {
  const ui=await mount({...options,clock:campaignClock(),device:'active',server:memberTest,write:acceptedTest});
  await ui.tab(); await ui.click(send);
  assert.match(ui.content(),hint);
  assert.doesNotMatch(ui.content(),/Android/);
  for(const [result,text] of [['received','この端末で受信しました'],['displayed','通知を表示しました'],
    ['clicked','通知を開いたことを確認しました'],['display_failed','表示できませんでした'],
    ['rejected','送信できませんでした'],['expired','有効期限が切れました']]) {
   ui.data.self_test=result;
   await ui.click('状態を確認');
   assert.ok(ui.find('cloud-notice-test-status').textContent.includes(text));
   assert.equal(ui.find(send).disabled,true);
  }
  assert.deepEqual(ui.effects(),['PUT:self_test']);
  ui.controller.abort();
 }
});

test('a stalled test PUT reconciles by GET only, even when a late reply eventually reaches the tab',async()=>{
 const clock=campaignClock(), started=Promise.withResolvers(), late=Promise.withResolvers();
 const ui=await mount({device:'active',clock,server:memberTest,write(_,data){
  Object.assign(data,{self_test:'displayed',test_seq:1,retry_after_ms:48000});
  started.resolve();
  return late.promise;
 }});
 await ui.tab();
 const sending=ui.click(send);
 await started.promise;
 assert.equal(ui.find(send).disabled,true);
 await ui.click(send);
 clock.advance(12000);
 await sending;
 assert.equal(ui.calls.at(-1).method,'GET');
 assert.match(ui.content(),/通知を表示しました.*\n再テストまであと48秒/);
 assert.deepEqual(ui.busy,[true,false]);
 late.resolve(Response.json({...ui.data,self_test:'accepted'}));
 await new Promise(resolve=>setImmediate(resolve));
 assert.match(ui.content(),/通知を表示しました/);
 assert.doesNotMatch(ui.content(),/受け付けました/);
 assert.deepEqual(ui.effects(),['PUT:self_test']);
 ui.controller.abort();
});

test('a lost response and unknown or rejected provider result are never retried and cannot show a prior success',async()=>{
 for (const state of ['unknown','rejected','reserved','lost','unreadable']){
  const clock=campaignClock();
  const ui=await mount({device:'active',clock,server:{...memberTest,self_test:'clicked',test_seq:4},
   write(body,data,local){
    if (state==='unreadable') local.offline=true;
    if (['lost','unreadable'].includes(state)) throw Error('lost');
    Object.assign(data,{self_test:state,test_seq:5,retry_after_ms:60000});
    return Response.json({error:'self_test_unknown'},{status:503});
   }});
  await ui.tab(); await ui.click(send);
  if (state==='unreadable') {
   assert.match(ui.message(),/送信結果は不明/);
   assert.equal(ui.find(send).hidden,true);
   ui.local.offline=false;
   await ui.click('状態を確認');
  }
  assert.doesNotMatch(ui.content(),/通知を開いたことを確認/);
  assert.match(ui.content(),/送信結果は不明|送信できませんでした|通知を送信中/);
  assert.equal(ui.find(send).disabled,true);
  await ui.click('状態を確認'); await ui.click(send);
  clock.advance(60000);
  assert.deepEqual(ui.effects(),['PUT:self_test']);
  assert.equal(ui.calls.at(-1).method,'GET');
  ui.controller.abort();
 }
});

test('a rate limit or stale revision reloads state without replaying a test or changing notification kinds',async()=>{
 for(const status of [403,409,429]){
  const clock=campaignClock();
  const ui=await mount({device:'active',clock,server:memberTest,write(body,data){
   if(status===409) data.revision++;
   if(status===429) Object.assign(data,{test_seq:1,self_test:'accepted',retry_after_ms:44000});
   if(status===403) Object.assign(data,free);
   const error={403:'self_test_unavailable',409:'self_test_conflict',429:'self_test_too_soon'}[status];
   return Response.json({error},{status});
  }});
  await ui.tab(); await ui.click(send);
  assert.equal(ui.calls.at(-1).method,'GET');
  if(status===403) assert.equal(ui.find(send).hidden,true);
  if(status===409) assert.match(ui.message(),/別の更新/);
  if(status===429) {
   assert.match(ui.content(),/あと44秒/);
   await ui.click(send);
  }
  clock.advance(60000);
  assert.deepEqual(ui.effects(),['PUT:self_test']);
  assert.deepEqual(ui.data.choices,defaults);
  ui.controller.abort();
 }
});

test('free beta access can test while valid, then expiry blocks new attempts even if browser timers sleep',async()=>{
 for(const before of [true,false]){
  const clock=campaignClock();
  const ui=await mount({clock,device:'active',server:{...memberTest,...beta(100)},write:acceptedTest});
  await ui.tab();
  assert.equal(ui.find(send).hidden,false);
  if(before) await ui.click(send);
  clock.advance(100,before);
  await ui.click(send);
  assert.equal(ui.find(send).hidden,true);
  assert.equal(ui.writes.length,before?1:0);
  assert.equal(ui.find(unlink).hidden,false);
  assert.equal(clock.pending(),0);
 }
});

test('test notifications require a second user action on one Android Chrome owner device, never merely enrolling',async()=>{
 for (const [ua,extra] of [
  ['Chrome/140.0 Windows',{}],['iPhone Safari',{standalone:true}],
  [android+' EdgA/100',{}],[android+'; wv)',{}],[android+' SamsungBrowser/15',{}],
  [android,{navigator:{userAgentData:{brands:[{brand:'Chromium'}]}}}],
 ]) {
  const bad=await mount({server:pilot,ua,...extra});
  await bad.tab(); await bad.toggle();
  assert.equal(bad.find(send).hidden,true);
  assert.deepEqual(bad.effects(),[]);
 }
 const ui=await mount({server:pilot,navigator:{userAgentData:{brands:[{brand:'Google Chrome'}]}}});
 await ui.tab(); await ui.toggle();
 assert.equal(ui.find(send).hidden,false);
 assert.match(ui.content(),/テスト中は再登録できません/);
 assert.match(ui.content(),/確認用の通知だけ/);
 assert.doesNotMatch(ui.content(),/15時30分/);
 assert.deepEqual(ui.writes.map(body=>body.action),['enroll']);
 await Promise.all([ui.click(send),ui.click(send)]);
 assert.deepEqual(ui.writes[1],{action:'test',revision:1,device_hash:hash});
 assert.equal(ui.writes.length,2);
 assert.match(ui.content(),/受け付けました/);
 assert.doesNotMatch(ui.content(),/タップを確認しました/);
 for (const [stage,label] of [['received','受信しました'],['displayed','表示しました'],['clicked','タップを確認しました']]) {
  ui.data.test=stage;
  await ui.click('状態を確認');
  assert.ok(ui.content().includes(label));
  assert.equal(ui.find(send).hidden,true);
 }
 assert.equal(ui.writes.length,2);
});

test('expired test registrations never suggest switching devices, and a blocked provider cannot claim success',async()=>{
 const expired=await mount({server:pilot,device:'expired'});
 await expired.tab();
 assert.match(expired.content(),/テスト中は別の端末に変更できません/);
 assert.doesNotMatch(expired.content(),/再登録してください/);
 const blocked=await mount({server:pilot,write:()=>Response.json({error:'provider_not_allowed'},{status:403})});
 await blocked.tab(); await blocked.toggle();
 assert.match(blocked.message(),/通知サービスは未対応/);
 assert.equal(blocked.checked(),false);
 assert.equal(blocked.find(send).hidden,true);
});

test('a failed owner enrollment can be retried on the same Android browser without subscribing or prompting twice',async()=>{
 let attempts=0;
 const retry='端末登録を再試行';
 const ui=await mount({pwa:true,server:pilot,write(body,data){
  assert.equal(body.action,'enroll');
  if (!attempts++) return Response.json({error:'push_unavailable'},{status:503});
  Object.assign(data,{device:'active',revision:1,choices:body.choices});
  return Response.json(data);
 }});
 await ui.tab(); await ui.click(retry); await ui.toggle();
 const sub=ui.local.sub;
 assert.equal(ui.checked(),false);
 assert.match(ui.message(),/端末登録.*503/);
 assert.equal(ui.find(retry).hidden,false);
 assert.equal(ui.find(send).hidden,true);
 assert.equal(ui.calls.at(-1).headers['x-cloud-device-hash'],hash);
 await ui.click(retry,false);
 assert.deepEqual(ui.effects(),['permission','register','subscribe','PUT:enroll']);
 await Promise.all([ui.click(retry),ui.click(retry)]);
 assert.equal(ui.local.sub,sub);
 assert.equal(ui.checked(),true);
 assert.equal(ui.find(retry).hidden,true);
 assert.equal(ui.find(send).hidden,false);
 assert.deepEqual(ui.effects(),['permission','register','subscribe','PUT:enroll','PUT:enroll']);
 assert.deepEqual(ui.writes[1],ui.writes[0]);
});

test('no enrollment replay for lost readback, revoked eligibility, or an unsupported subscription',async()=>{
 for (const [code,status,note] of [
  ['registration_unavailable',403,/現在この端末は登録できません/],
  ['notification_eligibility_required',403,/利用資格/],
  ['origin_required',403,/開き直して/],
  ['provider_not_allowed',403,/未対応/],
  ['invalid_subscription',400,/通知情報/],
  ['unreadable',503,/変更結果を確認できません/],
 ]) {
  const ui=await mount({server:pilot,write(_,data,local){
   if (code==='unreadable') local.offline=true;
   return Response.json({error:code},{status});
  }});
  await ui.tab(); await ui.toggle();
  assert.match(ui.message(),note);
  assert.equal(ui.find('端末登録を再試行').hidden,true);
  await ui.click('端末登録を再試行');
  ui.local.offline=false;
  await ui.click('状態を確認');
  assert.deepEqual(ui.effects(),['permission','register','subscribe','PUT:enroll']);
  assert.equal(ui.find(send).hidden,true);
 }
});

test('an expired subscription takes priority over a missing self-test status',async()=>{
 const ui=await mount({device:'active',clock:campaignClock(),server:memberTest,write(_,data){
  data.device='expired';
  delete data.self_test; delete data.test_seq; delete data.retry_after_ms;
  return Response.json({error:'self_test_expired'},{status:503});
 }});
 await ui.tab(); await ui.click(send);
 assert.match(ui.content(),/端末登録の有効期限.*登録を解除/);
 assert.doesNotMatch(ui.message(),/送信結果/);
 assert.equal(ui.find(send).hidden,true);
 assert.deepEqual(ui.effects(),['PUT:self_test']);
});

test('loss of a response is reconciled by GET; a test request is never retried on an unknown status',async()=>{
 for (const test of ['unknown','none','reserved','rejected','display_failed','expired']) {
  const ui=await mount({server:pilot,device:'active',write(_,data){data.test=test;throw Error('lost');}});
  await ui.tab(); await ui.click(send);
  assert.equal(ui.find(send).hidden,true);
  await ui.click('状態を確認'); await ui.click(send);
  assert.equal(ui.writes.length,1);
  assert.equal(ui.calls.at(-1).method,'GET');
 }
 const ui=await mount({device:'active',write(body,data,local){
  data.revision++; data.choices=body.choices; local.offline=true; throw Error('lost');
 }});
 await ui.tab(); await ui.toggle('earnings');
 assert.match(ui.message(),/変更結果を確認できません/);
 ui.local.offline=false;
 await ui.click('状態を確認');
 assert.equal(ui.checked('earnings'),false);
 assert.equal(ui.writes.length,1);
});

test('a rejected write does not claim success, copy server text into the UI or enable another account',async()=>{
 const ui=await mount({device:'active',write(_,data) {
  data.device='other';
  return Response.json({error:'malformed_server_text'},{status:403});
 }});
 await ui.tab(); await ui.toggle('entry');
 assert.equal(ui.local.deny,false);
 assert.doesNotMatch(ui.content(),/malformed_server_text|保存しました/);
 assert.equal(ui.find(unlink).hidden,true);
 assert.equal(ui.find('cloud-notice-device').disabled,true);
 const expired=await mount({read:()=>Response.json({},{status:401})});
 await expired.tab();
 assert.equal(expired.local.deny,true);
 assert.deepEqual(expired.effects(),[]);
});

test('lost revoke and readback responses reconcile the same device via GET and explicit local cleanup only',async()=>{
 const ui=await mount({device:'active',write(_,data,local) {
  data.device='absent'; data.revision=0; local.offline=true; throw Error('lost');
 }});
 await ui.tab(); await ui.click(unlink); await ui.click(confirm);
 assert.equal(ui.find('cloud-notice-device').disabled,true);
 assert.deepEqual(ui.effects(),['PUT:revoke']);
 ui.local.offline=false;
 await ui.click('状態を確認');
 assert.match(ui.message(),/配信は停止済み/);
 assert.equal(ui.find('cloud-notice-device').disabled,true);
 await ui.click('この端末の解除を完了する');
 assert.deepEqual(ui.effects(),['PUT:revoke','unsubscribe']);
 assert.equal(ui.local.sub,null);
});

test('a tombstoned subscription can be released but not reused, and a conflicting update cannot report success',async()=>{
 const stale=await mount({sub:true,permission:'granted',write:()=>Response.json({error:'device_revoked'},{status:409})});
 await stale.tab(); await stale.toggle();
 assert.equal(stale.find('cloud-notice-device').disabled,true);
 assert.match(stale.message(),/以前の登録/);
 await stale.click('この端末の解除を完了する');
 assert.deepEqual(stale.effects(),['PUT:enroll','unsubscribe']);
 const conflict=await mount({device:'active',write(body,data){
  data.choices=body.choices; data.revision++; return Response.json({error:'device_conflict'},{status:409});
 }});
 await conflict.tab(); await conflict.toggle('entry');
 assert.match(conflict.message(),/保存を確認できません/);
 assert.equal(conflict.checked('entry'),false);
 assert.equal(conflict.writes.length,1);
});
