const { test } = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const assets = path.join(__dirname,'../weak-early-beta-gate/scripts/new-a-ui-source/assets');
const source = name => readFileSync(path.join(assets,name),'utf8');
const modelContext = {module:{exports:{}},structuredClone};
vm.runInNewContext(source('member-settings.js'),modelContext);
const { state,specs } = modelContext.module.exports;
const preferences = {
 price_cap_yen:425.5,exit_endpoint:'a20_close',base_shares:200,cost_percent:0,year_scope:'2025',allocation:'stacked',
 initial_cash_yen:10000000,max_positions:20,per_order_cap_yen:500000,
};
const view_preferences = {trial_preset:'profit',theme:'dark',font_size:'standard',page_size:20};
const saved = {revision:3,save_binding:'b'.repeat(64),preferences,view_preferences};
const flush = () => new Promise(resolve => setImmediate(resolve));

test('all five font sizes survive account reload and cancel, with the original scales unchanged',async() => {
 const options = specs.find(spec=>spec.key==='font_size').options;
 assert.deepEqual(Array.from(options,pair=>Array.from(pair)),[
  ['x-small','最小'],['small','小さめ'],['standard','標準'],['large','大きめ'],['x-large','最大'],
 ]);
 const frame = source('../frame.html');
 const context = {module:{exports:{}}};
 vm.runInNewContext(source('finite-controller.js'),context);
 for (const [index,[font_size]] of options.entries()) {
  const scale = ['.8667','.9333','1','1.1333','1.2667'][index];
  const selector = font_size==='standard' ? ':root' : `:root[data-font-size="${font_size}"]`;
  assert.ok(frame.includes(`${selector}{--text-scale:${scale}}`));
  const account = {...saved,view_preferences:{...view_preferences,font_size}};
  const controller = context.module.exports.createController({
   calculateOnLoad:false,
   transport:async()=>Response.json({...account,schema_version:1,has_saved_preferences:true,
    has_saved_finite_preferences:true,default_proposal_verified:false}),
  });
  assert.equal(await controller.load(),true);
  assert.equal(controller.state().viewPreferences.font_size,font_size);
  const model = state();
  model.load(account);
  model.edit('view_preferences','font_size',options[(index+1)%options.length][0]);
  assert.equal(model.cancel().view_preferences.font_size,font_size);
 }
});

test('only current inputs are editable and legacy account values survive cancel and save',() => {
 assert.deepEqual(Array.from(specs,item=>item.key),[
  'initial_cash_yen','max_positions','per_order_cap_yen','theme','font_size','page_size',
 ]);
 const model = state();
 model.load(saved);
 model.edit('preferences','initial_cash_yen',2000000);
 assert.deepEqual(model.cancel().preferences,preferences);
 assert.throws(()=>model.edit('preferences','price_cap_yen',1));
 assert.throws(()=>model.edit('preferences','cost_percent',1));
 assert.throws(()=>model.edit('preferences','notifications',true));
 assert.throws(()=>model.edit('view_preferences','trial_preset','defensive'));
 model.edit('view_preferences','theme','light');
 assert.deepEqual(model.begin().preferences,preferences);
});

test('the finite controller ignores the fee in prior browser settings',async() => {
 const context = {module:{exports:{}}};
 vm.runInNewContext(source('finite-controller.js'),context);
 const controller = context.module.exports.createController({
  calculateOnLoad:false,
  localPreferences:{...preferences,cost_percent:1},
  transport:async()=>Response.json({schema_version:1,has_saved_preferences:false,
   has_saved_finite_preferences:false,default_proposal_verified:false,revision:0,preferences}),
 });
 assert.equal(await controller.load(),true);
 assert.equal(controller.state().applied.cost_percent,0);
 assert.equal(controller.state().draft.cost_percent,0);
 assert.equal(controller.state().applied.base_shares,preferences.base_shares);
});

test('save binds the original revision, locks edits and verifies its receipt',() => {
 const model = state();
 model.load(saved);
 model.edit('view_preferences','theme','light');
 const body = model.begin();
 assert.equal(body.expected_revision,3);
 assert.equal(body.save_binding,saved.save_binding);
 assert.throws(()=>model.cancel());
 assert.throws(()=>model.edit('view_preferences','theme','dark'));
 model.verify({...saved,revision:4,view_preferences:{...view_preferences,theme:'light'}});
 assert.equal(model.cancel().view_preferences.theme,'light');
});

test('wrong readback is not a success and an explicit conflict reload replaces the draft',() => {
 const model = state();
 model.load(saved);
 model.edit('preferences','initial_cash_yen',2000000);
 model.begin();
 assert.throws(()=>model.verify({...saved,revision:4}));
 model.fail();
 assert.equal(model.draft().preferences.initial_cash_yen,2000000);
 model.load({...saved,revision:7});
 assert.equal(model.draft().preferences.initial_cash_yen,preferences.initial_cash_yen);
});

function element(tag) {
 return {
  tag,children:[],events:{},attrs:{},dataset:{},hidden:false,disabled:false,isConnected:true,style:{},
  get lastElementChild() { return this.children.at(-1); },
  append(...nodes){ this.children.push(...nodes); },
  replaceChildren(...nodes){ this.children=nodes; },
  setAttribute(key,value){ this.attrs[key]=value; },
  addEventListener(type,handler){ this.events[type]=handler; },
  focus(){ this.focused=true; },
 };
}
function items(node) { return [node,...node.children.flatMap(items)]; }
function settingsHarness(owner, override = {}, device = null) {
 const dialog = element('dialog');
 dialog.showModal = () => { dialog.open=true; };
 dialog.close = () => { dialog.open=false; dialog.events.close(); };
 const content = element('div'), status = element('p'), close = element('button'), retry = element('button');
 const nodes = { 'cloud-settings-dialog':dialog,'cloud-settings-content':content,'cloud-settings-status':status,
  'cloud-settings-close':close,'cloud-settings-retry':retry };
 const events = {}, paths = [];
 const document = { createElement:element,getElementById:id=>nodes[id],addEventListener:(name,fn)=>{events[name]=fn;} };
 if (device) device.attach(document,content);
 let pref = {...saved};
 let savedCallback = null;
 const route = owner ? '/api/cloud/new-a-finite/preferences' : '/api/cloud/new-a-view/preferences';
 const transport = async (url,init={}) => {
  const method = init.method ?? 'GET';
  paths.push([method,url]);
  assert.equal(url,route);
  if (!owner) assert.equal(init.headers['x-cloud-member-session'],'s'.repeat(64));
  const fields = owner ? {schema_version:1,has_saved_preferences:true,has_saved_finite_preferences:true,default_proposal_verified:false} : {};
  if (method==='PUT') {
   const sent=JSON.parse(init.body);
   assert.equal(sent.expected_revision,pref.revision);
   assert.equal(sent.save_binding,pref.save_binding);
   assert.deepEqual(sent.preferences,preferences);
   assert.deepEqual(sent.view_preferences,owner?{...view_preferences,theme:'light'}
    :{...view_preferences,theme:'light',font_size:'large',page_size:50});
   pref={revision:pref.revision+1,save_binding:'c'.repeat(64),preferences:sent.preferences,view_preferences:sent.view_preferences};
   return Response.json({...fields,...pref,request_id:sent.request_id});
  }
  return Response.json({...fields,...pref});
 };
 const context = vm.createContext({document,structuredClone,AbortController,fetch:transport,setTimeout,clearTimeout,
  addEventListener(){},removeEventListener(){},...device?.globals,...override});
 for (const name of ['../settings-dialog.js','member-settings.js','finite-controller.js','owner-settings.js']) vm.runInContext(source(name),context);
 context.CloudSettingsDialog.connect((out,message,ui)=>owner
  ? context.mountOwnerSettings(out,message,{...ui,transport,onRevoked(){assert.fail('unexpected role loss');},
   onSaved(state,trialChanged){savedCallback={state,trialChanged};}})
  : context.mountMemberSettings(out,message,{...ui,session:'s'.repeat(64),verifyAccess:async()=>true,
   readSelection:async()=>assert.fail('Display must not query the notification settings'),
   accessDenied(){assert.fail('unexpected role loss');},onSaved(state){savedCallback={state};}}));
 const trigger=element('a');
 trigger.closest = selector => selector.startsWith('a[') ? trigger : null;
 const click=(options={})=>{
  let prevented=false;
  events.click({target:trigger,button:0,preventDefault(){prevented=true;},...options});
  return prevented;
 };
 return {dialog,content,status,close,trigger,click,route,paths,saved:()=>savedCallback};
}
for (const owner of [true,false]) {
 const scope=owner?'owner':'member';
 test(scope+' opens settings in the current page, reads only preferences, and cancel restores focus',async()=>{
  const ui=settingsHarness(owner);
  assert.equal(ui.click({ctrlKey:true}),false);
  assert.equal(ui.click(),true);
  assert.equal(ui.dialog.open,true);
  assert.equal(ui.close.focused,true);
  await flush();
  await flush();
  assert.deepEqual(ui.paths,[['GET',ui.route]]);
  const form=ui.content.children[0];
  assert.ok(form);
  assert.equal(items(form).some(node=>node.name==='price_cap_yen'),false);
  assert.equal(items(form).some(node=>node.name==='exit_endpoint'),false);
  assert.equal(items(form).some(node=>node.textContent==='プッシュ通知'),false);
  const shown=items(form).map(node=>node.name);
  for (const key of ['theme','font_size','page_size']) assert.ok(shown.includes(key));
  if (owner) {
   const display = items(form).find(node=>node.textContent==='表示');
   display.events.click();
   assert.equal(display.attrs['aria-selected'],'true');
   assert.equal(items(form).find(node=>node.id==='cloud-setting-pane-display').hidden,false);
   assert.deepEqual(items(form).filter(node=>node.attrs.role==='tab').map(node=>node.textContent),['試算方法','表示']);
  } else {
   assert.deepEqual(shown.filter(Boolean),['theme','font_size','page_size']);
   assert.deepEqual(items(form).filter(node=>node.attrs.role==='tab').map(node=>node.textContent),['表示','通知']);
   assert.equal(items(form).find(node=>node.id==='cloud-setting-pane-display').hidden,false);
   assert.equal(items(form).find(node=>node.id==='cloud-setting-pane-notifications').hidden,true);
  }
  assert.equal(shown.includes('trial_preset'),false);
  assert.equal(shown.includes('cost_percent'),false);
  const cancel=items(form).find(node=>node.textContent==='キャンセル');
  cancel.events.click();
  assert.equal(ui.dialog.open,false);
  assert.equal(ui.trigger.focused,true);
  assert.deepEqual(ui.paths,[['GET',ui.route]]);
 });

 test(scope+' saves its editable fields while preserving hidden fields and never requesting quotes or push',async()=>{
  const ui=settingsHarness(owner);
  ui.click();
  await flush();
  await flush();
  const form=ui.content.children[0];
  items(form).find(node=>node.name==='theme').value='light';
  if (!owner) {
   items(form).find(node=>node.name==='font_size').value='large';
   items(form).find(node=>node.name==='page_size').value='50';
  }
  await form.events.submit({preventDefault(){}});
  if (owner) {
   assert.deepEqual(JSON.parse(JSON.stringify(ui.saved()?.state.viewPreferences)),{...view_preferences,theme:'light'});
   assert.equal(ui.saved()?.trialChanged,false);
  } else {
   assert.equal(ui.saved()?.state.preferences.cost_percent,0);
   assert.deepEqual(ui.saved()?.state.preferences,preferences);
   assert.deepEqual(ui.saved()?.state.view_preferences,{...view_preferences,theme:'light',font_size:'large',page_size:50});
  }
  assert.deepEqual(ui.paths,owner?[['GET',ui.route],['PUT',ui.route]]:[['GET',ui.route],['PUT',ui.route],['GET',ui.route]]);
  assert.match(ui.status.textContent,/設定を保存しました/);
 });
}
test('member settings bound PUT and readback, release the dialog and never automatically resubmit an unknown write',async()=>{
 for(const scenario of ['put-timeout','get-body-timeout','both-timeout','unchanged','conflict']){
  const waiting=Promise.withResolvers(), timers=new Map(), methods=[];
  let account=structuredClone(saved);
  const ui=settingsHarness(false,{
   setTimeout(fn,ms){timers.set(fn,ms);return fn;},clearTimeout(fn){timers.delete(fn);},
   async fetch(_url,{method='GET',body,headers}){
    methods.push(method);
    assert.equal(headers['x-cloud-member-session'],'s'.repeat(64));
    if(method==='PUT'){
     const request=JSON.parse(body);
     if(scenario!=='unchanged')account={...account,revision:account.revision+1,view_preferences:request.view_preferences};
     if(scenario==='conflict')return new Response(null,{status:409});
     if(scenario==='unchanged')throw Error('offline');
     if(scenario!=='get-body-timeout')return waiting.promise;
    }else if(methods.length===3 && ['get-body-timeout','both-timeout'].includes(scenario)){
     return {ok:true,json:()=>waiting.promise};
    }
    return Response.json(account);
   },
  });
  ui.click();
  await flush();
  const form=ui.content.children[0];
  const submit=()=>form.events.submit({preventDefault(){}});
  items(form).find(node=>node.name==='theme').value='light';
  const saving=submit();
  if(['put-timeout','both-timeout'].includes(scenario)){
   assert.equal(ui.close.disabled,true);
   assert.deepEqual([...timers.values()],[12000]);
   [...timers.keys()][0]();
  }
  await flush();
  assert.equal(ui.close.disabled,false);
  if(['get-body-timeout','both-timeout'].includes(scenario)){
   assert.deepEqual([...timers.values()],[8000]);
   [...timers.keys()][0]();
   await saving;
   assert.match(ui.status.textContent,/保存結果を確認できません/);
   assert.equal(ui.saved(),null);
   assert.ok(items(form).some(node=>node.textContent==='保存結果を確認' && !node.disabled));
   await submit();
  }
  await saving;
  assert.equal(methods.filter(method=>method==='PUT').length,1);
  assert.equal(methods.at(-1),'GET');
  assert.equal(timers.size,0);
  if(['unchanged','conflict'].includes(scenario)){
   assert.equal(ui.saved(),null);
   assert.match(ui.status.textContent,scenario==='conflict'?/別の更新/:/保持しています/);
  }else{
   assert.match(ui.status.textContent,/設定を保存しました/);
   assert.equal(ui.saved().state.view_preferences.theme,'light');
   assert.equal(ui.saved().state.revision,4);
  }
  ui.dialog.events.cancel({preventDefault(){}});
  assert.equal(ui.dialog.open,false);
  waiting.resolve(new Response(null,{status:403}));
  await flush();
  assert.equal(methods.filter(method=>method==='PUT').length,1);
 }
});

test('the replacement owner UI does not mount notifications or the push registration script',()=>{
 assert.doesNotMatch(source('owner-loader.js'),/AOwnerNotifications|owner-notifications\.js|weak-early-beta-push\.js/);
 assert.doesNotMatch(readFileSync(path.join(assets,'../settings-body.html'),'utf8'),/プッシュ通知|new-a-notification-settings/);
});

test('owner access reset clears an open modal and its direct fallback form',()=>{
 const loader=source('owner-loader.js');
 const reset=loader.slice(loader.indexOf(' function unavailable(){'),loader.indexOf(' async function start(){'));
 assert.match(reset,/CloudSettingsDialog\?\.close\(true\)/);
 assert.match(reset,/['"]cloud-settings-direct['"]/);
 assert.match(reset,/node\.replaceChildren\(\);node\.hidden=true/);
});

test('compact Help opens the current page dialog and returns focus on Esc, outside click and close',()=>{
 const dialog=element('dialog'),trigger=element('button'),close=element('button');
 dialog.showModal=()=>{ dialog.open=true; };
 dialog.close=()=>{ dialog.open=false; dialog.events.close(); };
 dialog.getBoundingClientRect=()=>({left:10,top:10,right:30,bottom:30});
 const nodes={'cloud-help-dialog':dialog,'cloud-help-open':trigger,'cloud-help-close':close};
 const document={getElementById:id=>nodes[id]};
 vm.runInNewContext(source('../settings-dialog.js'),{document});
 trigger.hidden=true;
 trigger.events.click();
 assert.equal(dialog.open,undefined);
 trigger.hidden=false;
 for (const dismiss of [
  ()=>{ let prevented=false; dialog.events.cancel({preventDefault(){prevented=true;}}); assert.equal(prevented,true); },
  ()=>{ dialog.events.click({target:dialog,clientX:20,clientY:20}); assert.equal(dialog.open,true);
   dialog.events.click({target:dialog,clientX:5,clientY:20}); },
  ()=>close.events.click(),
 ]) {
  trigger.focused=close.focused=false;
  trigger.events.click();
  assert.equal(dialog.open,true);
  assert.equal(close.focused,true);
  dismiss();
  assert.equal(dialog.open,false);
  assert.equal(trigger.focused,true);
 }
});

// The member shell runs settings-dialog.js before loading account settings, even
// on the direct settings page where the modal is absent.
function layoutDevice(storage = new Map(), page = 'home', mode = 'member') {
 const viewport = element('meta'), nav = element('span'), handlers = {};
 viewport.attrs.content = 'width=device-width,initial-scale=1';
 viewport.getAttribute = name => viewport.attrs[name];
 const globals = {
  localStorage:{
   getItem:key => storage.get(key) ?? null,
   setItem:(key,value) => storage.set(key,value),
   removeItem:key => storage.delete(key),
  },
  addEventListener(name,fn) { handlers[name] = fn; },
 };
 function attach(document,content) {
  document.body = {dataset:{cloudMode:mode,page}};
  document.querySelector = selector => selector === 'meta[name="viewport"]' ? viewport
   : selector === '.cloud-primary-nav' ? nav : null;
  const get = document.getElementById;
  document.getElementById = id => get?.(id) || items(content).find(node=>node.id === id);
 }
 function openDirect() {
  const out=element('div'), status=element('p'), document={createElement:element};
  attach(document,out);
  const context=vm.createContext({...globals,document,AbortController,structuredClone,setTimeout,clearTimeout,
   fetch:async(_url,init) => {
    assert.equal(init.method ?? 'GET','GET');
    return Response.json(saved);
   }});
  vm.runInContext(source('../settings-dialog.js'),context);
  vm.runInContext(source('member-settings.js'),context);
  return {context,out,status};
 }
 return {attach,globals,viewport,nav,handlers,openDirect};
}
test('member screen layout is a local choice, cancel is inert and a layout-only save issues no PUT',async()=>{
 const storage = new Map(), device = layoutDevice(storage);
 const ui = settingsHarness(false,{},device);
 const reset = device.nav.children[0];
 assert.equal(reset.hidden,true);
 ui.click(); await flush(); await flush();
 const field = () => items(ui.content).find(node=>node.id==='cloud-screen-layout');
 assert.equal(field().value,'auto');
 assert.deepEqual(field().children.map(node=>node.textContent),['自動','PC表示']);
 field().value='pc';
 items(ui.content).find(node=>node.textContent==='キャンセル').events.click();
 assert.equal(storage.size,0);
 ui.click(); await flush(); await flush();
 assert.equal(field().value,'auto');
 field().value='pc';
 await ui.content.children[0].events.submit({preventDefault(){}});
 assert.deepEqual(ui.paths,[['GET',ui.route],['GET',ui.route]]);
 assert.equal(ui.saved(),null);
 assert.deepEqual([...storage],[['cloud-screen-layout-v1','pc']]);
 assert.equal(device.viewport.attrs.content,'width=1280,user-scalable=yes');
 assert.equal(reset.hidden,false);
 assert.equal(ui.dialog.open,false);
 assert.equal(ui.trigger.focused,true);
 ui.click(); await flush(); await flush();
 assert.equal(field().disabled,false);
 assert.equal(field().value,'pc');
 const reopened = layoutDevice(storage,'analytics');
 const second = settingsHarness(false,{},reopened);
 assert.equal(reopened.viewport.attrs.content,'width=1280,user-scalable=yes');
 second.click(); await flush(); await flush();
 assert.equal(items(second.content).find(node=>node.id==='cloud-screen-layout').value,'pc');
 second.close.events.click();
 reopened.nav.children[0].events.click();
 assert.equal(storage.size,0);
 assert.equal(reopened.nav.children[0].hidden,true);
 assert.equal(reopened.viewport.attrs.content,'width=device-width,initial-scale=1');
 device.handlers.storage({key:'cloud-screen-layout-v1'});
 assert.equal(field().value,'auto');
 assert.equal(reset.hidden,true);
 storage.set('cloud-screen-layout-v1','pc');
 device.handlers.pageshow({persisted:true});
 assert.equal(field().value,'pc');
 storage.clear();
 device.handlers.storage({key:null});
 assert.equal(field().value,'auto');
});
test('direct settings shares the device layout and cancel restores both local and display fields',async()=>{
 const storage = new Map([['cloud-screen-layout-v1','pc']]), device=layoutDevice(storage,'settings');
 const {context,out,status} = device.openDirect();
 assert.equal(device.nav.children[0].hidden,false);
 await context.mountMemberSettings(out,status,{signal:new AbortController().signal,active:()=>true,
  session:'s'.repeat(64),verifyAccess:async()=>true,accessDenied:()=>assert.fail('access denied')});
 const layout=items(out).find(node=>node.id==='cloud-screen-layout');
 const theme=items(out).find(node=>node.name==='theme');
 assert.equal(layout.value,'pc');
 layout.value='auto';
 theme.value='light';
 items(out).find(node=>node.textContent==='キャンセル').events.click();
 assert.equal(layout.value,'pc');
 assert.equal(theme.value,'dark');
 layout.value='auto';
 await out.children[0].events.submit({preventDefault(){}});
 assert.equal(storage.size,0);
 assert.equal(device.viewport.attrs.content,'width=device-width,initial-scale=1');
});
test('mixed display and layout saves keep the local value outside the account revision',async()=>{
 const storage = new Map(), device = layoutDevice(storage,'analytics');
 const ui = settingsHarness(false,{},device);
 ui.click(); await flush(); await flush();
 const form = ui.content.children[0];
 items(form).find(node=>node.id==='cloud-screen-layout').value='pc';
 items(form).find(node=>node.name==='theme').value='light';
 items(form).find(node=>node.name==='font_size').value='large';
 items(form).find(node=>node.name==='page_size').value='50';
 await form.events.submit({preventDefault(){}});
 assert.equal(ui.dialog.open,false);
 assert.deepEqual(ui.saved().state.view_preferences,{...view_preferences,theme:'light',font_size:'large',page_size:50});
 assert.deepEqual(ui.paths,[['GET',ui.route],['PUT',ui.route],['GET',ui.route]]);
 assert.deepEqual([...storage],[['cloud-screen-layout-v1','pc']]);
});
test('invalid or blocked layout storage keeps the ordinary page usable, including the return button',()=>{
 const device = layoutDevice(new Map([['cloud-screen-layout-v1','bad']]));
 const {context} = device.openDirect();
 assert.equal(context.CloudScreenLayout.get(),'auto');
 assert.equal(context.CloudScreenLayout.save('other'),false);
 assert.equal(context.CloudScreenLayout.save('pc'),true);
 const other = layoutDevice().openDirect();
 assert.equal(other.context.CloudScreenLayout.get(),'auto');
 const owner = layoutDevice(new Map([['cloud-screen-layout-v1','pc']]),'home','owner').openDirect();
 assert.equal(owner.context.CloudScreenLayout,undefined);
 Object.defineProperty(context,'localStorage',{get(){throw Error('blocked');}});
 device.nav.children[0].events.click();
 assert.equal(context.CloudScreenLayout.get(),'auto');
 assert.equal(device.viewport.attrs.content,'width=device-width,initial-scale=1');
 assert.equal(context.CloudScreenLayout.save('pc'),false);
 assert.equal(context.CloudScreenLayout.get(),'auto');
 assert.match(source('../frame.html'),/#cloud-layout-auto\[hidden\]\{display:none\}/);
});

test('blocked local storage or conflicting account revision leaves the settings dialog open',async()=>{
 for (const conflict of [false,true]) {
  const storage = new Map(), device = layoutDevice(storage);
  if (!conflict) device.globals.localStorage.setItem = ()=>{throw Error('quota');};
  const requests = [];
  const ui = settingsHarness(false,{fetch:async(_,init)=>{
   requests.push(init.method ?? 'GET');
   return init.method === 'PUT' ? new Response(null,{status:409}) : Response.json(saved);
  }},device);
  ui.click(); await flush(); await flush();
  const form = ui.content.children[0];
  items(form).find(node=>node.id==='cloud-screen-layout').value='pc';
  if (conflict) items(form).find(node=>node.name==='theme').value='light';
  await form.events.submit({preventDefault(){}});
  assert.deepEqual(requests,conflict ? ['GET','PUT','GET'] : ['GET']);
  assert.equal(ui.dialog.open,true);
  assert.match(ui.status.textContent,conflict ? /別の更新/ : /この端末に画面レイアウトを保存できませんでした/);
  assert.equal(device.nav.children[0].hidden,true);
  assert.equal(storage.size,0);
 }
});
