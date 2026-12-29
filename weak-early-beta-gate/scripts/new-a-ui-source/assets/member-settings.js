/* Account settings common to the current Cloud trial and display. */
(function (g) {
 'use strict';
 const specs = [
  { group:'preferences', key:'initial_cash_yen', label:'初期資金（円）', min:1, max:1e12, step:1 },
  { group:'preferences', key:'max_positions', label:'同時保有上限（銘柄）', min:1, max:1000, step:1 },
  { group:'preferences', key:'per_order_cap_yen', label:'1注文の購入上限（円）', min:1, max:1e12, step:1 },
  { group:'view_preferences', key:'theme', label:'テーマ', display:true, options:[
   ['dark','ダーク'], ['light','ライト'], ['system','端末に合わせる'],
  ] },
  { group:'view_preferences', key:'font_size', label:'文字サイズ', display:true, options:[
   ['x-small','最小'], ['small','小さめ'], ['standard','標準'], ['large','大きめ'], ['x-large','最大'],
  ] },
  { group:'view_preferences', key:'page_size', label:'一覧件数', display:true, options:[
   [20,'20件'], [50,'50件'], [100,'100件'],
  ] },
 ];
 const equal = (a,b) => JSON.stringify(a) === JSON.stringify(b);
 function state() {
  let saved = null, draft = null, busy = false;
  return {
   load(s) { saved = structuredClone(s); draft = structuredClone(s); busy = false; },
   edit(group,key,value) {
    if (busy || !saved) throw Error('locked');
    if (!specs.some(item => item.group === group && item.key === key)) throw Error('field');
    draft[group][key] = value;
   },
   cancel() {
    if (busy) throw Error('locked');
    draft = structuredClone(saved);
    return draft;
   },
   draft: () => structuredClone(draft),
   displayUnchanged: () => equal(saved.view_preferences,draft.view_preferences),
   begin() {
    if (!saved || busy) throw Error('locked');
    busy = true;
    return { expected_revision:saved.revision, save_binding:saved.save_binding,
     preferences:draft.preferences, view_preferences:draft.view_preferences };
   },
   verify(s) {
    if (!busy || s.revision !== saved.revision + 1 || !equal(s.preferences,draft.preferences)
      || !equal(s.view_preferences,draft.view_preferences)) throw Error('receipt_mismatch');
    saved = structuredClone(s); draft = structuredClone(s); busy = false;
   },
   fail() { busy = false; },
  };
 }
 function createForm(out,{showDisplay=false,displayOnly=false,notifications=null,onTab=()=>{}}={}) {
  const form = document.createElement('form');
  form.className = 'cloud-settings-current';
  const trial = displayOnly ? null : document.createElement('div');
  const display = showDisplay || displayOnly ? document.createElement('div') : null;
  const actions = document.createElement('div');
  let tabs = [], selectNotifications;
  if (trial) trial.className = 'filters';
  if (display) display.className = 'filters';
  if (displayOnly && !notifications) {
   form.append(display);
  } else if (display) {
   const tablist = document.createElement('div');
   tablist.className = 'settings-tabs';
   tablist.setAttribute('role','tablist');
   tablist.setAttribute('aria-label','設定の項目');
   const panes = trial ? [['trial','試算方法',trial],['display','表示',display]]
    : [['display','表示',display],['notifications','通知',notifications]];
   tabs = panes.map(([key,label,panel]) => {
    const button = document.createElement('button');
    button.type = 'button';
    button.id = 'cloud-setting-tab-' + key;
    button.textContent = label;
    button.setAttribute('role','tab');
    button.setAttribute('aria-controls','cloud-setting-pane-' + key);
    panel.id = 'cloud-setting-pane-' + key;
    panel.setAttribute('role','tabpanel');
    panel.setAttribute('aria-labelledby',button.id);
    tablist.append(button);
    return { button,panel };
   });
   function selectTab(selected, initial=false) {
    if (selected.button.disabled) return;
    for (const item of tabs) {
     item.button.setAttribute('aria-selected',String(item === selected));
     item.button.tabIndex = item === selected ? 0 : -1;
     item.panel.hidden = item !== selected;
    }
    actions.hidden = selected.panel === notifications;
    if (!initial) return onTab(actions.hidden);
   }
   for (const [i,item] of tabs.entries()) {
    item.button.addEventListener('click',() => selectTab(item));
    item.button.addEventListener('keydown',event => {
     if (!['ArrowLeft','ArrowRight','Home','End'].includes(event.key)) return;
     event.preventDefault();
     const next = event.key === 'Home' ? tabs[0] : event.key === 'End' ? tabs.at(-1) : tabs[1-i];
     selectTab(next);
     next.button.focus();
    });
   }
   form.append(tablist,...tabs.map(item => item.panel));
   selectTab(tabs[0],true);
   if (notifications) selectNotifications = () => selectTab(tabs[1]);
  } else {
   form.append(trial);
  }
  const fields = specs.filter(spec => displayOnly ? spec.display : showDisplay || !spec.display).map(spec => {
   const label = document.createElement('label');
   label.className = 'filter-field';
   const caption = document.createElement('span');
   caption.textContent = spec.label;
   const field = document.createElement(spec.options ? 'select' : 'input');
   field.name = spec.key;
   if (spec.options) {
    for (const [value, text] of spec.options) {
     const option = document.createElement('option');
     option.value = String(value);
     option.textContent = text;
     field.append(option);
    }
   } else {
    field.type = 'number';
    field.required = true;
    field.min = String(spec.min);
    field.max = String(spec.max);
    field.step = String(spec.step);
    field.inputMode = spec.step === 1 ? 'numeric' : 'decimal';
   }
   label.append(caption,field);
   (spec.display ? display : trial).append(label);
   return { spec, field };
  });
  // Screen width is local to this browser. Keep it outside account preferences.
  let layout = null;
  if (displayOnly && g.CloudScreenLayout) {
   const label = document.createElement('label');
   label.className = 'filter-field';
   const caption = document.createElement('span');
   caption.textContent = '画面レイアウト（この端末）';
   layout = document.createElement('select');
   layout.id = 'cloud-screen-layout';
   for (const [value,text] of [['auto','自動'],['pc','PC表示']]) {
    const option = document.createElement('option');
    option.value = value;
    option.textContent = text;
    layout.append(option);
   }
   label.append(caption,layout);
   display.append(label);
  }
  actions.className = 'settings-actions';
  const cancel = document.createElement('button');
  cancel.type = 'button';
  cancel.className = 'settings-secondary';
  cancel.textContent = 'キャンセル';
  const save = document.createElement('button');
  save.type = 'submit';
  save.className = 'settings-primary';
  save.textContent = '設定を保存';
  actions.append(cancel,save);
  form.append(actions);
  out.replaceChildren(form);
  return {
   form, cancel, save, layout, selectNotifications,
   lockTabs(locked) { for (const {button} of tabs) button.disabled = locked; },
   lock(locked) {
    for (const {field} of fields) field.disabled = locked;
    if (layout) layout.disabled = locked;
    save.disabled = cancel.disabled = locked;
   },
   paint(saved) {
    if (layout) layout.value = g.CloudScreenLayout.get();
    for (const {spec,field} of fields) {
     const value = saved[spec.group][spec.key];
     field.value = value ?? '';
    }
   },
   edits() {
    return fields.map(({spec,field}) => {
     const value = field.value === '' ? null : !spec.options || spec.key === 'page_size' ? Number(field.value) : field.value;
     return [spec.group,spec.key,value];
    });
   },
  };
 }
 // A registration on the legacy root scope must never supply a member device.
 const pushScope = '/cloud-app/';
 const pushScript = pushScope + 'notify-sw.js';
 const pushTopics = [
  ['entry','仮想保有開始候補'], ['exit','翌営業日の仮想保有終了予定'],
  ['rights','翌営業日の権利付け日'], ['earnings','翌営業日の決算発表'],
 ];
 const testStages = {
  none:'', reserved:'送信を準備中', accepted:'配信サービスが受け付けました。届いた通知をタップしてください',
  received:'端末で受信しました。通知をタップしてください', displayed:'通知を表示しました。通知をタップしてください',
  clicked:'通知のタップを確認しました', display_failed:'端末で通知を表示できませんでした',
  rejected:'通知を送信できませんでした', unknown:'送信結果を確認できません。再送はしません',
  expired:'テストの有効期限が切れました',
 };
 const selfStages = {
  none:'テストは1分に1回まで', reserved:'テスト通知を送信中',
  accepted:'配信サービスが受け付けました', received:'この端末で受信しました',
  displayed:'通知を表示しました。通知を開いてください', clicked:'通知を開いたことを確認しました',
  display_failed:'通知を表示できませんでした', rejected:'テスト通知を送信できませんでした',
  unknown:'送信結果は不明です。自動再送はしません', expired:'テストの有効期限が切れました',
 };
 const selfInterval = 60000;
 function hasSelfTest(data) {
  return data?.phase === 'paid' && typeof data.self_test === 'string' && Object.hasOwn(selfStages,data.self_test)
   && Number.isSafeInteger(data.test_seq) && data.test_seq >= 0 && data.test_seq < Number.MAX_SAFE_INTEGER
   && Number.isSafeInteger(data.retry_after_ms) && data.retry_after_ms >= 0 && data.retry_after_ms <= selfInterval;
 }
 function selectionSummary(selection) {
  const presets = { defensive:'守り', medium:'中間', return_priority:'利益優先' };
  const filters = ['除外なし','権利落ち日を除外','決算跨ぎを除外','権利落ち日・決算跨ぎを除外'];
  if (!selection || !Object.hasOwn(presets,selection.preset) || !Number.isInteger(selection.event_filter)
      || !filters[selection.event_filter]) return '';
  return presets[selection.preset] + ' ／ ' + filters[selection.event_filter];
 }
 function pushPlatform() {
  const browser = g.navigator || {};
  const ua = browser.userAgent || '';
  const ios = /iPhone|iPad|iPod/.test(ua) || (browser.platform === 'MacIntel' && browser.maxTouchPoints > 1);
  const installed = !!browser.standalone || g.matchMedia?.('(display-mode: standalone)').matches;
  const android = /Android/.test(ua);
  // An Android WebView may identify as Chrome. A Custom Tab may be
  // indistinguishable from the regular browser, so show the handoff on both.
  const embedded = android && /;\s*wv\b|\bDiscord\b|\bAndroid WebView\b/i.test(ua);
  const androidChrome = android && !embedded && /Chrome\//.test(ua)
   && !/EdgA|Opera|OPR\/|SamsungBrowser|Firefox|; wv\b|YaBrowser|UCBrowser/i.test(ua)
   && (!browser.userAgentData?.brands?.length || browser.userAgentData.brands.some(item => item.brand === 'Google Chrome'));
  const install = ios && !installed;
  const supported = !install && !embedded && g.isSecureContext && browser.serviceWorker?.getRegistration && browser.serviceWorker.register
   && g.PushManager && g.Notification?.requestPermission && g.crypto?.subtle;
  return { install,installed,ios,android,androidChrome,supported:!!supported };
 }
 function decodeKey(value) {
  if (typeof value !== 'string' || !/^[A-Za-z0-9_-]{87}=?$/.test(value)) return null;
  const key = Uint8Array.from(g.atob(value.replace(/-/g,'+').replace(/_/g,'/')),c => c.charCodeAt(0));
  return key.length === 65 && key[0] === 4 ? key : null;
 }
 function confirmKey(subscription, key) {
  const previous = subscription.options?.applicationServerKey;
  if (!previous) return;
  const bytes = new Uint8Array(previous);
  if (bytes.length !== key.length || !bytes.every((byte,i) => byte === key[i])) throw Error('different_key');
 }
 async function deviceHash(subscription) {
  if (!subscription) return null;
  if (!subscription.endpoint || !subscription.endpoint.startsWith('https://')) throw Error('invalid_device');
  const bytes = new TextEncoder().encode(subscription.endpoint);
  const digest = await g.crypto.subtle.digest('SHA-256',bytes);
  return Array.from(new Uint8Array(digest),byte => byte.toString(16).padStart(2,'0')).join('');
 }
 async function browserTask(task, timeout=10000) {
  let timer;
  const stop = new Promise((_,reject) => { timer = setTimeout(() => reject(Error('browser_timeout')),timeout); });
  try { return await Promise.race([task,stop]); }
  finally { clearTimeout(timer); }
 }
 async function memberRegistration(create=false) {
  const worker = g.navigator.serviceWorker;
  const reg = await browserTask(create
   ? worker.register(pushScript,{scope:pushScope,updateViaCache:'none'})
   : worker.getRegistration(pushScope));
  if (!reg || reg.scope !== g.location.origin + pushScope) {
   if (create) throw Error('wrong_scope');
   return null;
  }
  const expected = g.location.origin + pushScript;
  if ([reg.active,reg.waiting,reg.installing].some(sw => sw && sw.scriptURL !== expected)) throw Error('wrong_worker');
  // Settings itself is outside the worker scope. Wait for this worker alone.
  const sw = reg.active || reg.installing || reg.waiting;
  if (!sw) throw Error('no_worker');
  if (sw.state !== 'activated') {
   let change;
   try {
    await browserTask(new Promise((resolve,reject) => {
     change = () => {
      if (sw.state === 'activated') resolve();
      if (sw.state === 'redundant') reject(Error('no_worker'));
     };
     sw.addEventListener('statechange',change);
     change();
    }));
   } finally { sw.removeEventListener('statechange',change); }
  }
  if (reg.active?.scriptURL !== expected || reg.active.state !== 'activated') throw Error('no_worker');
  return reg;
 }
 async function currentDevice() {
  const registration = await memberRegistration();
  const subscription = registration ? await browserTask(registration.pushManager.getSubscription()) : null;
  return { subscription, hash:await deviceHash(subscription) };
 }
 function validNotice(data, hash) {
  return data && ['off','owner_test','paid'].includes(data.phase)
   && ['owner','available','eligible'].every(key => typeof data[key] === 'boolean')
   && ((data.beta_until_ms == null && data.beta_now_ms == null)
    || (data.phase === 'paid' && [data.beta_until_ms,data.beta_now_ms].every(stamp =>
      Number.isSafeInteger(stamp) && stamp > 0 && Number.isFinite(new Date(stamp).getTime()))))
   && (data.public_key === null || typeof data.public_key === 'string')
   && Number.isSafeInteger(data.revision) && data.revision >= 0
   && ['absent','other','active','paused','expired'].includes(data.device)
   && (hash || data.device === 'absent' || data.device === 'other')
   && Object.hasOwn(testStages,data.test)
   && pushTopics.every(([key]) => typeof data.choices?.[key] === 'boolean');
 }
 function noticePanel(panel,{ active,signal,verifyAccess,readSelection,request,lock }) {
  const platform = pushPlatform();
  let state = null, hash = null, summary = '', busy = false, attempted = false;
  let pendingRemoval = null, cleanupHash = null, retryHash = null;
  let betaTimer, selfTimer, pendingSelf;
  const live = () => active() && !panel.hidden;
  const registered = () => ['active','paused','expired'].includes(state?.device) && !!hash;
  const enabled = () => state?.device === 'active';
  const clock = () => g.performance?.now() ?? Date.now();
  const eligible = () => !!state?.eligible && (state.beta_until_ms == null || clock() < state.betaDeadline);
  const allowed = () => !!(state?.available && eligible() && platform.supported && summary && state.device !== 'other'
    && state.device !== 'expired' && !cleanupHash && (state.phase === 'paid'
     || (state.phase === 'owner_test' && state.owner && platform.androidChrome)));
  function clearBetaTimer() {
   if (betaTimer !== undefined) clearTimeout(betaTimer);
   betaTimer = undefined;
  }
  function watchBeta() {
   clearBetaTimer();
   if (!live() || !state?.eligible || state.beta_until_ms == null) return;
   const remaining = state.betaDeadline - clock();
   if (remaining <= 0) return;
   betaTimer = setTimeout(() => {
    if (!live()) return;
    if (eligible()) watchBeta();
    else render();
   },Math.min(Math.ceil(remaining),0x7fffffff));
  }
  signal.addEventListener('abort',clearBetaTimer,{once:true});
  function clearSelfTimer() {
   if (selfTimer !== undefined) clearTimeout(selfTimer);
   selfTimer = undefined;
  }
  signal.addEventListener('abort',clearSelfTimer,{once:true});
  function el(tag,className,text='') {
   const node = document.createElement(tag);
   node.className = className;
   node.textContent = text;
   return node;
  }
  function action(text,handle,className='settings-secondary') {
   const button = el('button',className,text);
   button.type = 'button';
   button.addEventListener('click',event => {
    if (live() && !busy && !button.disabled && !button.hidden && event.isTrusted) return handle();
   });
   return button;
  }
  function toggle(label,key) {
   const button = action('',() => change(key),'notice-toggle');
   button.id = 'cloud-notice-' + key;
   button.setAttribute('role','switch');
   button.setAttribute('aria-label',label);
   const knob = el('span','notice-knob');
   knob.setAttribute('aria-hidden','true');
   button.append(el('span','',label),knob);
   return button;
  }
  const master = toggle('この端末で受け取る','device');
  const message = el('p','notice-message');
  message.setAttribute('role','status');
  message.setAttribute('aria-atomic','true');
  const retry = action('端末登録を再試行',() => {
   if (retryHash && retryHash === hash && state?.device === 'absent' && g.Notification?.permission === 'granted') {
    return change('device');
   }
  },'settings-primary');
  retry.hidden = true;
  const deviceHelp = el('div','notice-guide');
  const conditions = el('div','notice-conditions');
  const chosen = el('strong','');
  conditions.append(el('span','','運用条件'),chosen);
  const topics = el('div','notice-topics');
  const switches = pushTopics.map(([key,label]) => [key,toggle(label,key)]);
  topics.append(...switches.map(([,button]) => button));
  const schedule = el('p','note notice-schedule');
  const test = el('div','notice-test');
  const stage = el('p','note');
  const send = action('この端末にテスト通知を送る',() => change(state?.phase === 'paid' ? 'self_test' : 'test'),'settings-primary');
  send.id = 'cloud-notice-test';
  stage.id = 'cloud-notice-test-status';
  send.setAttribute('aria-describedby',stage.id);
  test.append(stage,send);
  const controls = el('div','notice-controls');
  const reload = action('状態を確認',() => refresh());
  const unlink = action('この端末の登録を解除',() => {
   confirm.hidden = false;
   controls.hidden = true;
   cancel.focus();
  },'settings-secondary notice-remove');
  controls.append(reload,unlink);
  const confirm = el('div','notice-confirm');
  const warning = el('strong','');
  const cancel = action('解除をやめる',() => {
   confirm.hidden = true;
   controls.hidden = false;
   unlink.focus();
  });
  const revoke = action('登録を解除する',() => change('revoke'),'settings-secondary notice-remove');
  confirm.append(warning,cancel,revoke);
  const cleanup = action('この端末の解除を完了する',() => change('cleanup'));
  confirm.hidden = true;
  panel.className = 'member-notices';
  panel.append(master,message,retry,deviceHelp,conditions,test,topics,schedule,controls,confirm,cleanup);
  function installCard(title,items,android=false) {
   const card = el('div','notice-install');
   const icon = el('img','');
   icon.src = android ? '/cloud-app/cloud-192.png' : '/cloud-app/cloud-180.png';
   icon.alt = '';
   icon.width = icon.height = 40;
   const steps = el('ol','');
   for (const text of items) steps.append(el('li','',text));
   card.append(icon,el('strong','',title),steps);
   deviceHelp.append(card);
   return card;
  }
  function androidHelp(required) {
   const card = installCard(!platform.supported ? 'この画面では通知を使えません'
    : required ? '通知はChromeで設定してください' : 'Discordから開いた方へ',[
    'Discord内ならメニューからChromeで開く',
    '「ホーム画面に追加」でアイコンを作成（任意）',
    '「設定」の「通知」で受け取りをオンにして許可',
   ],true);
   browserLink(card,'Chrome',required);
  }
  function browserLink(card,browser,primary) {
   // Never copy an OAuth return URL, a session value, or the current query.
   const url = g.location.origin + '/weak_early_beta_settings.html#notifications';
   const feedback = el('div','notice-copy-result');
   feedback.setAttribute('role','status');
   const copy = action(browser + 'で開くURLをコピー',async () => {
    try {
     await g.navigator.clipboard.writeText(url);
     feedback.replaceChildren(el('span','','コピーしました。' + browser + 'に貼り付けてください'));
    } catch {
     const field = el('input','');
     field.type = 'url';
     field.readOnly = true;
     field.value = url;
     field.setAttribute('aria-label',browser + 'で開くURL');
     feedback.replaceChildren(el('span','','長押しでコピーして' + browser + 'に貼り付けてください'),field);
     field.focus();
     field.select?.();
    }
   },primary ? 'settings-primary' : 'settings-secondary');
   card.append(copy,feedback);
  }
  function guide() {
   deviceHelp.replaceChildren();
   const note = text => deviceHelp.append(el('p','note',text));
   if (!state) return;
   if (state.device === 'other') return note('別の端末またはアカウントで登録済みです');
   if (state.phase === 'off' || (state.phase === 'owner_test' && !state.owner)) return note('通知は準備中です');
   if (!eligible()) return note(enabled() ? '通知はPremium会員限定です。配信は停止中です'
    : '通知はPremium会員限定です');
   if (state.beta_until_ms != null) {
    const date = new Intl.DateTimeFormat('ja-JP',{timeZone:'Asia/Tokyo',month:'long',day:'numeric'}).format(state.beta_until_ms);
    note('オープンベータ期間中　' + date + 'からPremium限定');
   }
   if (state.device === 'expired') return note(state.phase === 'owner_test'
    ? 'テスト端末の有効期限が切れました。テスト中は別の端末に変更できません'
    : '端末登録の有効期限が切れました。登録を解除してから再登録してください');
   const needsChrome = state.phase === 'owner_test' && !platform.androidChrome;
   if (platform.android && (needsChrome || !platform.supported)) return androidHelp(true);
   if (needsChrome) return note('テストにはAndroidのChromeを使ってください');
   if (!state.available || (state.device === 'absent' && !decodeKey(state.public_key))) {
    return note('現在、通知を利用できません。時間をおいて状態を確認してください');
   }
   if (!summary || cleanupHash) return;
   if (platform.install) {
    const card = installCard('ホーム画面への追加が必要です',[
      'Discord内ならSafariで開く',
      'Safariの「共有」で「ホーム画面に追加」',
      '「Webアプリとして開く」があればオン',
      '「追加」を押し、アイコンから開く',
      '「設定」の「通知」でオンにして許可']);
    browserLink(card,'Safari',false);
   } else if (!platform.supported) {
    note(platform.ios ? '通知にはiOS・iPadOS 16.4以降が必要です' : 'このブラウザでは通知を利用できません');
   } else if (g.Notification.permission === 'denied') {
    note(platform.ios ? '端末の「設定」の「通知」で天底極致の通知を許可してください'
     : 'ブラウザのサイト設定で通知を許可し「状態を確認」を押してください');
    if (platform.android && !platform.installed && !enabled()) androidHelp(false);
   } else if (platform.android && !platform.installed && state.device === 'absent') {
    androidHelp(false);
   } else if (!enabled() && g.Notification.permission === 'default') {
    note('オンにして通知を「許可」してください');
   } else if (state.device === 'paused') note('通知を一時停止中です。端末の登録は残ります');
  }
  function readyForSelfTest() {
   return hasSelfTest(state) && registered() && enabled() && state.available && eligible()
    && platform.supported && g.Notification.permission === 'granted' && !cleanupHash;
  }
  function unresolvedSelf() {
   return pendingSelf && pendingSelf.hash === hash && pendingSelf.seq === state.test_seq;
  }
  function remainingSelf() {
   return Math.max(state.retryDeadline,unresolvedSelf() ? pendingSelf.until : 0) - clock();
  }
  function showSelfTest() {
   clearSelfTimer();
   test.hidden = send.hidden = false;
   const remaining = remainingSelf();
   const result = unresolvedSelf() ? 'unknown' : state.self_test;
   let detail = selfStages[result];
   if (result === 'accepted' || result === 'display_failed') {
    detail += '\n' + (platform.ios ? '未着なら「設定」の「通知」で天底極致を確認'
     : platform.androidChrome ? '未着ならAndroidの設定でChromeの通知を確認'
     : '未着なら端末とブラウザの通知設定を確認');
   }
   if (remaining > 0) detail += '\n再テストまであと' + Math.ceil(remaining/1000) + '秒';
   stage.textContent = detail;
   send.disabled = busy || remaining > 0;
   if (!busy && remaining > 0) {
    // The countdown only paints the UI. Never schedule a new send or poll.
    selfTimer = setTimeout(() => {
     if (!live()) return;
     if (readyForSelfTest()) showSelfTest();
     else render();
    },Math.min(1000,Math.ceil(remaining)));
   }
  }
  function render(text='',error=false) {
   watchBeta();
   clearSelfTimer();
   const granted = g.Notification?.permission === 'granted';
   const canStart = allowed() && (granted || g.Notification.permission === 'default')
    && (state.device !== 'absent' || !!decodeKey(state.public_key));
   const deviceLabel = enabled() && !eligible() && state.phase === 'paid'
    ? 'Premium利用時に受け取る' : 'この端末で受け取る';
   master.children[0].textContent = deviceLabel;
   master.setAttribute('aria-label',deviceLabel);
   master.setAttribute('aria-checked',String(enabled()));
   master.disabled = busy || !(enabled() ? registered() : canStart);
   retry.hidden = !retryHash || retryHash !== hash || !canStart || !granted || state.device !== 'absent';
   retry.disabled = busy;
   conditions.hidden = !state;
   chosen.textContent = summary || '未確認';
   const testDevice = state?.phase === 'owner_test' && state.owner && platform.androidChrome && platform.supported;
   topics.hidden = !eligible() || state.device === 'other' || state.phase === 'off'
    || (state.phase === 'owner_test' && (!testDevice || !state.available));
   schedule.hidden = topics.hidden;
   for (const [key,button] of switches) {
    button.setAttribute('aria-checked',String(!!state?.choices[key]));
    button.disabled = busy || !enabled() || !allowed() || !granted;
   }
   schedule.textContent = schedule.hidden ? '' : testDevice ? 'テスト中はこの端末に確認用の通知だけが届きます'
    : enabled() && !Object.values(state.choices).some(Boolean) ? '受け取る項目をオンにしてください'
    : '15時30分以降の更新後、対象がある日だけ1通にまとめてお知らせします';
   if (readyForSelfTest()) {
    showSelfTest();
   } else {
    test.hidden = !testDevice || !registered();
    stage.textContent = test.hidden ? '' : testStages[state.test] || (attempted ? testStages.unknown : '通知が届いたらタップしてください');
    if (!test.hidden && state.test === 'accepted') stage.textContent += '\n未着ならAndroidの設定でChromeの通知を確認';
    if (!test.hidden && ['reserved','received','displayed'].includes(state.test)) stage.textContent += '\n「状態を確認」で更新できます';
    send.hidden = test.hidden || attempted || state.test !== 'none' || !enabled() || !granted || !allowed();
    send.disabled = busy;
   }
   reload.disabled = unlink.disabled = cleanup.disabled = busy;
   unlink.hidden = !registered();
   warning.textContent = state?.phase === 'owner_test'
    ? '登録を解除しますか？ テスト中は再登録できません' : 'この端末だけ登録を解除しますか？';
   controls.hidden = false;
   confirm.hidden = true;
   cleanup.hidden = !cleanupHash || hash !== cleanupHash || state?.device !== 'absent';
   guide();
   message.textContent = text;
   message.dataset.state = error ? 'error' : '';
  }
  function requireLive() { if (!live()) throw Error('closed'); }
  function requireEligible() {
   requireLive();
   if (!eligible()) throw Error('premium_only');
  }
  async function checkAccess() {
   requireLive();
   if (!await verifyAccess()) throw Error('access_denied');
   requireLive();
  }
  async function noticeRequest(target,body) {
   requireLive();
   const headers = {'x-cloud-member-push':'v1'};
   if (!body && target) headers['x-cloud-device-hash'] = target;
   if (body) headers['content-type'] = 'application/json';
   const start = clock();
   const data = await request({ headers,...(body ? {method:'PUT',body:JSON.stringify(body)} : {}) });
   requireLive();
   if (!validNotice(data,target)) throw Error('invalid_notice');
   // Count the entire round trip against this temporary server grant. The
   // user's wall clock and time zone must never extend the beta window.
   return {...data,
    betaDeadline:data.beta_until_ms == null ? null : start + (data.beta_until_ms - data.beta_now_ms),
    retryDeadline:hasSelfTest(data) ? clock() + data.retry_after_ms : 0,
   };
  }
  async function refresh() {
   if (!live() || busy) return;
   busy = true;
   state = hash = retryHash = null;
   summary = '';
   render('通知の設定を確認中');
   let text = '', error = false;
   try {
    const [browser,record] = await Promise.all([
     platform.supported ? currentDevice() : { hash:null },
     readSelection().catch(() => null),
    ]);
    const data = await noticeRequest(browser.hash);
    await checkAccess();
    summary = selectionSummary(record);
    state = data;
    hash = browser.hash;
    if (pendingRemoval && pendingRemoval === hash && state.device === 'absent') cleanupHash = hash;
    pendingRemoval = null;
    if (hash !== cleanupHash || state.device !== 'absent') cleanupHash = null;
    if (cleanupHash) {
     text = '配信は停止済みです。この端末の解除を完了してください';
     error = true;
    } else if (!summary) {
     text = '運用条件を読み込めませんでした';
     error = true;
    }
   } catch {
    text = '通知の設定を確認できませんでした';
    error = true;
   } finally {
    busy = false;
    if (live()) render(text,error);
   }
  }
  async function enroll(saved,local) {
   requireEligible();
   const key = decodeKey(saved.public_key);
   if (!key) throw Error('invalid_key');
   let subscription = local.subscription;
   if (!subscription) {
    const reg = await memberRegistration(true);
    requireLive();
    if (await browserTask(reg.pushManager.getSubscription())) throw Error('changed');
    requireEligible();
    subscription = await browserTask(reg.pushManager.subscribe({userVisibleOnly:true, applicationServerKey:key}),30000);
   }
   confirmKey(subscription,key);
   const target = await deviceHash(subscription);
   const actual = await currentDevice();
   if (!target || target !== actual.hash || g.Notification.permission !== 'granted') throw Error('changed');
   const value = subscription.toJSON();
   if (value.endpoint !== subscription.endpoint || !value.keys?.p256dh || !value.keys.auth) throw Error('invalid_device');
   return { target, body:{ action:'enroll',subscription:value,choices:saved.choices,revision:saved.revision } };
  }
  // Do not remove a local subscription until the server confirms that this
  // account released this exact device. A changed endpoint is never touched.
  async function finishRemoval(target) {
   if (!target || hash !== target || state.device !== 'absent' || state.revision !== 0) throw Error('not_removed');
   cleanupHash = target;
   const local = await currentDevice();
   if (local.hash) {
    if (local.hash !== target) throw Error('changed');
    requireLive();
    await browserTask(local.subscription.unsubscribe());
   }
   if ((await currentDevice()).hash) throw Error('not_removed');
   requireLive();
   pendingRemoval = cleanupHash = hash = null;
  }
  async function change(key) {
   if (!live() || busy || !state) return;
   const saved = state;
   const starting = key === 'device' && !enabled();
   const stopping = key === 'device' && enabled();
   const removing = key === 'revoke' || key === 'cleanup';
   const self = key === 'self_test';
   const testing = self || key === 'test';
   if (!stopping && !removing && !eligible()) return render();
   if (self && (!readyForSelfTest() || remainingSelf() > 0)) return render();
   if (!self && (key === 'cleanup' ? !cleanupHash || cleanupHash !== hash || saved.device !== 'absent'
     : (key === 'revoke' || stopping) ? !registered()
     : !allowed() || (!starting && !enabled()))) return;
   if (key === 'test' && (attempted || saved.phase !== 'owner_test' || !saved.owner || saved.test !== 'none')) return;
   let target = hash, submitted = false, text = '', error = false;
   busy = true;
   retryHash = null;
   lock(true);
   render(removing ? '登録を解除しています' : testing ? '送信結果を確認中' : '通知の設定を更新中');
   try {
    // Only an explicit switch operation may open the native permission prompt.
    // Call it during user activation, before the first asynchronous check.
    if (starting && g.Notification.permission === 'default') {
     if (await browserTask(g.Notification.requestPermission(),60000) !== 'granted') {
      text = '通知はオフのままです';
      return;
     }
    }
    if (!removing && !stopping) {
     requireEligible();
     if (g.Notification.permission !== 'granted') throw Error('permission');
    }
    await checkAccess();
    const local = await currentDevice();
    if (local.hash !== target) throw Error('changed');
    requireLive();
    if (key === 'cleanup') {
     state = await noticeRequest(target);
     await finishRemoval(target);
     text = 'この端末の登録を解除しました';
     return;
    }
    let body;
    if (starting && saved.device === 'absent') {
     ({ target,body } = await enroll(saved,local));
     await checkAccess();
     if ((await currentDevice()).hash !== target) throw Error('changed');
    } else {
     if (!target) throw Error('missing_device');
     body = {action:testing || removing ? key : 'settings',device_hash:target,revision:saved.revision};
     if (self) body.test_seq = saved.test_seq;
     if (body.action === 'settings') {
      body.enabled = !stopping;
      body.choices = {...saved.choices};
      if (key !== 'device') body.choices[key] = !body.choices[key];
     }
    }
    requireLive();
    if (!removing && !stopping) requireEligible();
    if (key === 'test') attempted = true;
    if (self) {
     if (!readyForSelfTest() || remainingSelf() > 0) return;
     pendingSelf = {hash:target,seq:saved.test_seq,until:clock()+selfInterval};
    }
    if (key === 'revoke') pendingRemoval = target;
    submitted = true;
    // A timed-out write might have committed. Resolve it with a GET, never a repeat PUT.
    let failure;
    try { await noticeRequest(target,body); } catch (reason) { failure = reason; }
    requireLive();
    state = await noticeRequest(target);
    await checkAccess();
    hash = target;
    if (key === 'revoke') {
     if (state.device !== 'absent' || state.revision !== 0) throw Error('not_removed');
     await finishRemoval(target);
     text = 'この端末の登録を解除しました';
    } else if ((await currentDevice()).hash !== target) {
     throw Error('changed');
    } else if ((!stopping && !eligible()) || (self && state.device === 'expired')) {
     text = '';
    } else if (self) {
     const reason = failure?.message;
     const conflict = reason === 'self_test_conflict' || reason === 'device_conflict'
      || state.revision !== saved.revision || state.test_seq > saved.test_seq + 1;
     if (conflict || reason === 'self_test_unavailable' || state.test_seq !== saved.test_seq
         || (reason === 'self_test_too_soon' && state.retry_after_ms > 0)) pendingSelf = null;
     if (conflict) text = '別の更新がありました。最新の状態を表示しています';
     else if (reason === 'self_test_unavailable') text = '現在、この端末にはテスト通知を送れません';
     else if (reason === 'self_test_too_soon') text = 'テストは1分に1回までです';
     else if (!hasSelfTest(state) || state.test_seq !== saved.test_seq + 1 || state.self_test === 'none') {
      text = '送信結果を「状態を確認」で読み直してください';
     }
     error = !!text;
    } else if (key === 'test') {
     if (state.test === 'none') throw Error('test_unknown');
    } else if (failure?.message === 'device_revoked' && state.device === 'absent') {
     cleanupHash = target;
     text = '以前の登録が残っています。この端末の解除を完了してください';
     error = true;
    } else if (body.action === 'enroll' && state.device === 'absent' && state.revision === 0) {
     // Only an authoritative read of this same, unregistered browser can offer a retry.
     // Never echo provider details or replay an ambiguous PUT.
     const code = failure?.message;
     if (code === 'provider_not_allowed') text = 'この端末の通知サービスは未対応です';
     else if (code === 'invalid_subscription') text = 'この端末の通知情報を登録できませんでした';
     else if (code === 'notification_eligibility_required') text = '通知の利用資格を確認してください';
     else if (code === 'registration_unavailable') text = '現在この端末は登録できません';
     else if (code === 'origin_required' || code === 'cross_site') text = 'ブラウザで設定を開き直してください';
     else {
      text = failure?.status === 503 ? '端末登録が一時的にできません（503）' : 'この端末は登録されていません';
      if (!failure?.status || failure.status >= 500) retryHash = target;
     }
     error = true;
    } else if (failure?.message === 'device_conflict' || state.revision !== saved.revision + 1 || state.device !== (stopping ? 'paused' : 'active')
        || !pushTopics.every(([name]) => state.choices[name] === body.choices[name])) {
     text = failure?.message === 'provider_not_allowed' ? 'この端末の通知サービスは未対応です'
      : failure?.message === 'invalid_subscription' ? 'この端末の通知サービスを登録できませんでした'
      : '保存を確認できませんでした。現在の設定を表示しています';
     error = true;
    } else text = stopping ? 'この端末の通知を一時停止しました' : !starting ? '通知の項目を保存しました'
     : state.phase === 'owner_test' ? 'テスト通知を受け取る準備ができました' : 'この端末の通知をオンにしました';
   } catch (reason) {
    error = true;
    if (reason.message === 'premium_only') text = '';
    else if (cleanupHash && reason.message !== 'changed') text = '配信は停止済みです。この端末の解除を完了してください';
    else if (reason.message === 'permission') text = '通知の許可を確認してください';
    else if (reason.message === 'different_key') text = 'この端末の登録情報が一致しません';
    else if (reason.message === 'test_unknown') text = testStages.unknown;
    else {
     state = null;
     text = self && submitted ? '送信結果は不明です。再送せず「状態を確認」で読み直してください'
      : submitted ? '変更結果を確認できませんでした。「状態を確認」で読み直してください'
      : '端末の状態を確認できませんでした。「状態を確認」で読み直してください';
    }
   } finally {
    busy = false;
    if (active()) lock(false);
    if (live()) render(text,error);
   }
  }
  return refresh;
 }
 g.NewAMemberSettings = { state, specs, createForm };
 if (typeof module !== 'undefined') module.exports = g.NewAMemberSettings;
 g.mountMemberSettings = async function(out,status,{ signal,active,session,verifyAccess,accessDenied,setBusy=()=>{},close,
    onLoaded=()=>{},onSaved=()=>{},readSelection }) {
  const model = state();
  const notifications = readSelection ? document.createElement('div') : null;
  let openNotifications;
  const ui = createForm(out,{displayOnly:true,notifications,onTab:show => {
   if (!active()) return;
   status.textContent = '';
   if (show) return openNotifications?.();
  }});
  const endpoint = '/api/cloud/new-a-view/preferences';
  async function request(options = {}) {
   const push = options.headers?.['x-cloud-member-push'] === 'v1';
   const controller = new AbortController();
   const abort = () => controller.abort();
   const ended = new Promise((_,reject) => controller.signal.addEventListener('abort',
    () => reject(Error('settings_request_ended')), { once:true }));
   signal.addEventListener('abort',abort,{once:true});
   if (signal.aborted) abort();
   const timer = setTimeout(abort,options.method === 'PUT' ? 12000 : 8000);
   try {
    return await Promise.race([ended,fetch(endpoint,{ credentials:'same-origin',cache:'no-store',redirect:'manual',
     ...options,signal:controller.signal,headers:{...options.headers,'x-cloud-member-session':session} }).then(response => {
      if (controller.signal.aborted) throw Error('settings_request_ended');
      const reauthenticate = response.type === 'opaqueredirect' || response.status === 401;
      if (reauthenticate || (response.status === 403 && !push)) {
       if (active()) accessDenied(reauthenticate);
       throw Error('access_denied');
      }
      if (push) return response.json().then(data => {
       if (response.status !== 200) throw Object.assign(Error(data?.error || 'notification'),{status:response.status});
       return data;
      });
      if (options.method === 'PUT') return response;
      if (!response.ok) throw Error('load');
      return response.json();
     })]);
   } finally {
    clearTimeout(timer);
    signal.removeEventListener('abort',abort);
   }
  }
  async function read() {
   const saved = await request();
   if (!active() || !await verifyAccess()) throw Error('access_denied');
   if (!Number.isSafeInteger(saved?.revision) || !saved.view_preferences || !saved.preferences) throw Error('load');
   return saved;
  }
  async function reload() {
   ui.lock(true);
   const saved = await read();
   if (!active()) return;
   model.load(saved);
   ui.paint(saved);
   ui.lock(false);
   onLoaded(saved);
  }
  let pending = null;
  ui.cancel.addEventListener('click',() => {
   if (!active()) return;
   if (close) return close();
   ui.paint(model.cancel());
   status.textContent = '';
  });
  ui.form.addEventListener('submit',async event => {
   event.preventDefault();
   if (!active() || ui.save.disabled || (notifications && !notifications.hidden)) return;
   ui.lock(true);
   ui.lockTabs(true);
   try {
    // A lost response may still have committed. A subsequent click only reads
    // the authoritative revision until this particular write is reconciled.
    if (!pending) {
     for (const [group,key,value] of ui.edits()) model.edit(group,key,value);
     const layout = ui.layout && ui.layout.value !== g.CloudScreenLayout.get() ? ui.layout.value : null;
     if (layout && model.displayUnchanged()) {
      const applied = g.CloudScreenLayout.save(layout);
      status.textContent = applied ? '画面レイアウトを保存しました。' : 'この端末に画面レイアウトを保存できませんでした。';
      ui.lock(false);
      if (applied) close?.();
      return;
     }
     const body = model.begin();
     pending = { body, conflict:false, layout };
     setBusy(true);
     status.textContent = '設定を保存しています。';
     const response = await request({ method:'PUT',headers:{'content-type':'application/json'},
      body:JSON.stringify(body) }).catch(() => null);
     if (!active()) return;
     pending.conflict = response?.status === 409;
     setBusy(false);
    }
    status.textContent = '保存結果を確認しています。';
    const saved = await read();
    if (!active()) return;
    const { body,conflict,layout } = pending;
    if (saved.revision < body.expected_revision) throw Error('stale');
    if (conflict || saved.revision > body.expected_revision && (saved.revision !== body.expected_revision + 1
      || !equal(saved.preferences,body.preferences) || !equal(saved.view_preferences,body.view_preferences))) {
     model.load(saved);
     ui.paint(saved);
     onLoaded(saved);
     status.textContent = '別の更新がありました。保存済みの設定を読み直しました。';
    } else if (saved.revision === body.expected_revision) {
     model.fail();
     status.textContent = '保存を確認できませんでした。入力内容を保持しています。';
    } else {
     model.verify(saved);
     const applied = !layout || g.CloudScreenLayout.save(layout);
     ui.paint(saved);
     onSaved(saved);
     status.textContent = applied ? '設定を保存しました。' : '設定を保存しました。画面レイアウトは保存できませんでした。';
     if (layout && applied) close?.();
    }
    pending = null;
    ui.save.textContent = '設定を保存';
    ui.lock(false);
   } catch {
    if (active()) {
     status.textContent = '保存結果を確認できませんでした。再送せず、保存済みの設定を確認します。';
     ui.save.textContent = '保存結果を確認';
     ui.save.disabled = false;
     if (close) ui.cancel.disabled = false;
    }
   } finally {
    if (active()) { setBusy(false); ui.lockTabs(false); }
   }
  });
  await reload();
  if (!active()) return;
  status.textContent = '';
  if (notifications) {
   openNotifications = noticePanel(notifications,{
    active:() => active() && !signal.aborted,signal,verifyAccess,readSelection,request,
    lock(busy) { ui.lockTabs(busy); setBusy(busy); },
   });
   if (!close && g.location?.hash === '#notifications') await ui.selectNotifications();
  }
 };
})(globalThis);
