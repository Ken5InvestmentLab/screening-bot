const { test } = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const fs = require('node:fs');
const vm = require('node:vm');
const { webcrypto } = require('node:crypto');
const ts = require('../weak-early-beta-gate/node_modules/typescript');
const { modules } = require('./helpers/cloud-worker-modules.cjs');

const gate = path.resolve(__dirname, '../weak-early-beta-gate');
const transpile = filename => ts.transpileModule(fs.readFileSync(path.join(gate, 'src', filename), 'utf8'), {
  compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS },
}).outputText;
const referenceModule = { exports: modules().load('new-a-member-reference') };
const { analyticsReferenceMarkup } = require(path.join(gate, 'scripts/new-a-ui-source/reference-analytics.cjs'));
const projectionModule = { exports: {} };
vm.runInNewContext(transpile('new-a-member-projection.ts'), {
  module: projectionModule, exports: projectionModule.exports, TextEncoder,
});
const servicesModule = { exports: {} };
vm.runInNewContext(transpile('new-a-member-services.ts'), {
  module: servicesModule,
  exports: servicesModule.exports,
  require: name => {
    if (name === './new-a-preferences') return modules().load('new-a-preferences');
    if (name === './new-a-completed-history') return modules().load('new-a-completed-history');
    if (name === './new-a-member-reference') return referenceModule.exports;
    if (name === './new-a-member-projection') return projectionModule.exports;
    assert.equal(name, './new-a-member-frame.generated');
    return { memberFrame: () => '' };
  },
  crypto: webcrypto,
  TextEncoder,
  Request,
  Response,
  URL,
});
const { memberServices } = servicesModule.exports;
const subject = '123456789012345678';
const day = '2026-11-19';
const origin = 'https://example.invalid/api/cloud/new-a-view/';

test('analytics overview labels the plotted trading days at quarters without loading the daily table', () => {
  const { memberReferenceMarkup } = referenceModule.exports;
  const days = ['2023-01-04', '2023-12-29', '2024-01-04', '2024-12-30', '2025-12-30', '2026-11-19'];
  const finite = {
    number: String, esc: String, TRIAL_PRESETS: {},
    render: () => '<div class="cloud-chart" id="new-a-daily-chart"></div><div id="new-a-daily-table"></div>'
      + '<button id="new-a-daily-more"></button><section class="panel" aria-labelledby="analytics-export">',
    table: () => '<div class="table-wrap"><table class="scenario-table" data-finite-table="daily">'
      + '<thead></thead><tbody><tr><td>Saved row</td></tr></tbody></table></div>',
  };
  const markupFor = selected => analyticsReferenceMarkup({ result: {
    resolved: true, metrics: {},
    daily: selected.map((date, index) => ({ date, equity_diagnostic: date === days[2] ? null : 100 + index })),
  } }, finite);
  const labels = markup => Array.from(markup.matchAll(/<text x="([^"]+)"[^>]* data-equity-date[^>]*>([^<]+)<\/text>/g),
    match => [match[1], match[2]]);
  const full = markupFor(days);
  const overview = memberReferenceMarkup(full, 'overview');
  assert.deepEqual(labels(overview), [
    ['132.00', days[0]], ['305.50', days[1]], ['479.00', days[3]], ['652.50', days[4]], ['826.00', days[5]],
  ]);
  assert.equal(overview.match(/<path class="equity-line"[^>]+>/)[0], full.match(/<path class="equity-line"[^>]+>/)[0]);
  assert.doesNotMatch(overview, /new-a-reference-daily-values|Saved row/);
  assert.match(memberReferenceMarkup(full, 'daily'), /^<template id="new-a-reference-daily-values">/);
  assert.deepEqual(labels(memberReferenceMarkup(markupFor(days.slice(0, 1)), 'overview')), [['132.00', days[0]]]);
  assert.deepEqual(labels(memberReferenceMarkup(markupFor(days.slice(0, 2)), 'overview')),
    [['132.00', days[0]], ['826.00', days[1]]]);
});

function servicesFixture() {
  const source = {
    status: 'READY',
    dataset_id: 'synthetic-private-dataset',
    revision: 1,
    as_of: day,
    source_version: 'synthetic-private-source-version',
  };
  const adapters = {
    identity: async () => ({ subject, discord_authorized: true }),
    current: async () => source,
    common: async capture => ({ source: capture, history_pages: 2, rows: [] }),
    personal: async () => ({ trade_count: 2 }),
    preferences: async () => new Response(null),
    asset: async () => new Response(null),
  };
  return { source, adapters };
}

test('opaque generation is consistent across responses for a subject and rejects an old revision with unchanged date', async () => {
  const { source, adapters } = servicesFixture();
  const services = memberServices(adapters, 'synthetic-secret');
  const response = await services.aggregate(new Request(origin + 'analytics.json'), subject);
  const original = await response.json();
  assert.equal(response.status, 200);
  assert.match(original.generation, /^[a-f0-9]{64}$/);
  assert.doesNotMatch(JSON.stringify(original), /synthetic-private/);
  for (const route of ['history.json?page=2', 'chart.json?preset=medium', 'personal.json']) {
    const attached = await services.aggregate(new Request(origin + route, {
      headers: { 'x-cloud-generation': original.generation },
    }), subject);
    assert.equal(attached.status, 200, route);
    assert.equal((await attached.json()).generation, original.generation, route);
  }
  const other = await services.aggregate(new Request(origin + 'personal.json'), '223456789012345678');
  assert.notEqual((await other.json()).generation, original.generation);
  source.revision += 1;
  const changed = await services.aggregate(new Request(origin + 'history.json?page=2', {
    headers: { 'x-cloud-generation': original.generation },
  }), subject);
  assert.equal(changed.status, 409);
  const newer = await (await services.aggregate(new Request(origin + 'analytics.json'), subject)).json();
  assert.equal(newer.as_of, original.as_of);
  assert.notEqual(newer.generation, original.generation);
});

test('publication probes sign just the ready date and generation without reading history or private IDs', async () => {
  const { source, adapters } = servicesFixture();
  const request = new Request(origin + 'history.json?page=1', { method:'HEAD',
    headers:{'x-cloud-member-session':'c'.repeat(64),'x-cloud-publication':'check'} });
  adapters.common = adapters.reference = () => assert.fail('probe must not load a projection part');
  const services = memberServices(adapters, 'synthetic-secret');
  const probe = tier => services.aggregate(request,subject,tier);
  const first = await probe('free');
  assert.equal(first.status,204);
  assert.equal(first.body,null);
  assert.equal(first.headers.get('x-cloud-published-as-of'),day);
  assert.match(first.headers.get('x-cloud-generation'),/^[0-9a-f]{64}$/);
  assert.doesNotMatch(JSON.stringify([...first.headers]),/synthetic-private/);
  assert.notEqual((await probe('premium')).headers.get('x-cloud-generation'),first.headers.get('x-cloud-generation'));
  source.revision++;
  assert.notEqual((await probe('free')).headers.get('x-cloud-generation'),first.headers.get('x-cloud-generation'));
  source.status='STAGING';
  assert.equal((await probe('free')).status,503);
});

test('pointer changes during reads and missing signing configuration never return member data', async () => {
  const { source, adapters } = servicesFixture();
  adapters.personal = async () => {
    source.revision += 1;
    return { trade_count: 2 };
  };
  const request = new Request(origin + 'personal.json');
  const changed = await memberServices(adapters, 'synthetic-secret').aggregate(request, subject);
  assert.equal(changed.status, 409);
  assert.deepEqual(await changed.json(), { error: 'source_changed' });
  const unavailable = await memberServices(adapters, undefined).aggregate(request, subject);
  assert.equal(unavailable.status, 503);
});

const assets = path.join(gate, 'scripts/new-a-ui-source/assets');
const loader = fs.readFileSync(path.join(assets, 'member-loader.js'), 'utf8');
// Exercise the retained older controls separately from the shipped, unfiltered UI.
const legacyControlsLoader = loader.replace('const eventExclusionControlsEnabled = false;',
  'const eventExclusionControlsEnabled = true;');
const settings = fs.readFileSync(path.join(assets, 'member-settings.js'), 'utf8');
const presenter = { require: require('node:module').createRequire(path.join(assets, 'member-presentation.js')), module: { exports:{} }, TextEncoder };
vm.runInNewContext(fs.readFileSync(path.join(assets, 'member-presentation.js'), 'utf8'), presenter);

test('candidate messages distinguish prospective rejection from conditional plans and unknown data', () => {
  const message = presenter.module.exports.entryPlanMessage;
  for (const [status, reason] of [['CAPACITY','保有枠'],['CASH_INSUFFICIENT','資金'],
    ['DUPLICATE_HELD','同じ銘柄'],['PRICE_CAP','株価の上限'],['VERIFIED_RESTRICTED','整理銘柄']]) {
    assert.equal(message(status).title, '見送り予定');
    assert.ok(message(status).reason.includes(reason));
  }
  assert.equal(message('PLANNED_CONDITIONAL').title, '開始予定');
  assert.equal(message('PLANNED_CONDITIONAL').reason, '');
  assert.equal(message('DAILY_CAP_STANDBY').title, '補欠候補');
  assert.equal(message('DAILY_CAP_STANDBY').reason, '先順位の判定次第');
  for (const status of ['UNCONFIRMED','HALTED_UNRESOLVED','SIGNAL_PRICE_UNVERIFIED','unknown']) {
    assert.match(message(status).title, /未確認/);
    assert.doesNotMatch(message(status).title, /見送り予定/);
  }
});
test('one public entry-rule block explains the selected level without account amounts or stock data', () => {
  const rules = presenter.module.exports.entryRulesMarkup;
  for (const [preset,label,cap] of [['defensive','守り','1日最大3銘柄'],['medium','中間','1日の開始件数に上限なし'],
                                  ['return_priority','利益優先','1日最大3銘柄']]) {
    const markup = rules(preset);
    assert.equal((markup.match(/data-common-entry-rules/g) || []).length, 1);
    for (const text of [label,cap,'次の営業日の始値','100株・1注文34万円まで（始値3,400円以下）','残資金・保有枠',
                       '有効な日足・正の出来高・値幅','監視開始が早い順','他の候補の成立状況']) assert.ok(markup.includes(text), text);
    assert.doesNotMatch(markup, /details|summary|hidden|data-symbol|cash_yen|現在の現金|[0-9]{4}-[0-9]{2}-[0-9]{2}/);
    assert.doesNotMatch(markup, /見送られた場合に開始対象|繰り上げ|自動.*代入/);
    const shared = modules().load('new-a-preferences').SHARED_TRIAL_DEFAULTS;
    const limits = modules().load('new-a-member-reference').defensiveRule;
    const active = preset === 'defensive' ? {...shared,...limits} : shared;
    assert.equal(markup, rules(preset, active));
    assert.doesNotMatch(rules(preset, shared), /最大4銘柄|6営業日目/);
    if (preset === 'defensive') {
      const policy = require('../weak-early-beta-gate/scripts/new-a-ui-source/engine/finite-engine.cjs').trialTerms(preset);
      assert.equal(policy.exit_sessions,limits.exit_sessions);
      assert.equal(policy.max_positions,limits.max_positions);
      assert.match(markup,/同時保有は最大4銘柄.*当日決済分を含む.*6営業日目の始値/);
      assert.throws(() => rules(preset,{...active,exit_sessions:5}),/entry_rule_invalid/);
    } else assert.doesNotMatch(markup, /最大4銘柄|6営業日目/);
    assert.match(rules(preset, null), /100株・1注文50万円まで（始値5,000円以下）/);
    assert.match(rules(preset, {...shared,base_shares:200}), /200株・1注文34万円まで（始値1,700円以下）/);
  }
  assert.throws(() => rules('medium', {base_shares:100,per_order_cap_yen:'340000'}), /entry_rule_invalid/);
  assert.throws(() => rules('unknown'), /preset_unavailable/);
});
const {
  fundamentalItem, fundamentalMarkup, fundamentalSelector, referencePayload, referenceHistory,
  referenceHistoryIndex, matchingHistory, settledHistoryPage, holdingProfitTotal, referenceHistoryTable, historyContent, freeHistoryRows,
} = presenter.module.exports;
const initialToken = 'a'.repeat(64);
const nextToken = 'b'.repeat(64);
const initialSession = 'c'.repeat(64);
const nextSession = 'd'.repeat(64);
const flush = () => new Promise(resolve => setImmediate(resolve));

test('defensive history and filtered history show the verified settlement day, including V6 fallback',()=>{
  const settled=['FILLED',true,['2026-11-17',1000,100,100000],['2026-11-25',1010,1000,0.01]];
  const row={date:'2026-11-11',symbol:'1234',companyName:'試験',levels:[settled,settled,settled]};
  const v6={base_shares:100,per_order_cap_yen:340000};
  const v7={...v6,max_positions:4,exit_sessions:6};
  for(const [preset,rule,day] of [['defensive',v7,6],['defensive',null,5],['defensive',v6,5],['medium',v6,5],['return_priority',v6,8]]){
    for(const text of [referenceHistoryTable([row],preset,rule),historyContent([],1,[row],preset,rule)])
      assert.match(text,new RegExp('<small>'+day+'営業日目</small>'));
  }
});

test('older browser abort signals use a cleared timer and always reject with a usable error', async () => {
  const timers = new Map();
  let nextTimer = 0;
  let requestSignal;
  class OlderController {
    constructor() { this.signal = new EventTarget(); this.signal.aborted = false; }
    abort() {
      if (this.signal.aborted) return;
      this.signal.aborted = true;
      this.signal.dispatchEvent(new Event('abort'));
    }
  }
  const context = {
    AbortController: OlderController,
    AbortSignal: {},
    setTimeout(callback, milliseconds) { timers.set(++nextTimer, { callback, milliseconds }); return nextTimer; },
    clearTimeout(timer) { timers.delete(timer); },
    fetch: (_route, init) => { requestSignal = init.signal; return new Promise(() => {}); },
  };
  vm.runInNewContext(loader, context);
  const request = context.NewAMemberTransport.reference('dashboard.return_priority');
  assert.equal(timers.size, 1);
  assert.equal([...timers.values()][0].milliseconds, 12000);
  [...timers.values()][0].callback();
  await assert.rejects(request, /現在読み込めません/);
  assert.equal(requestSignal.aborted, true);
  assert.equal(timers.size, 0);

  context.fetch = async () => Response.json({ generation: initialToken });
  assert.equal((await context.NewAMemberTransport.analytics()).generation, initialToken);
  assert.equal(timers.size, 0);
});

function element(type) {
  let content = '';
  const node = {
    type,
    hidden: false,
    innerHTML: '',
    children: [],
    attributes: {},
    dataset: {},
    isConnected: true,
    get lastElementChild() { return this.children.at(-1); },
    get textContent() { return content; },
    set textContent(value) { content = value; this.children = []; },
    events: {},
    append(...children) {
      this.children.push(...children);
      for (const child of children) if (child && typeof child === 'object') child.parent = this;
    },
    replaceChildren(...children) { this.innerHTML = ''; this.children = children; },
    setAttribute(name, value) { this.attributes[name] = value; },
    getAttribute(name) { return this.attributes[name]; },
    removeAttribute(name) { delete this.attributes[name]; },
    contains(node) { return this.children.includes(node); },
    remove() {
      this.isConnected = false;
      if (this.parent) this.parent.children = this.parent.children.filter(child => child !== this);
    },
    focus() { this.focused = true; },
    addEventListener(type, handler) { this.events[type] = handler; },
  };
  if (type === 'dialog') {
    const close = element('button');
    node.querySelector = () => close;
    node.showModal = () => { node.open = true; };
    node.close = () => { node.open = false; node.events.close(); };
  }
  return node;
}
function browser(options = {}) {
  let access = 204;
  let tier = options.tier ?? 'premium';
  let session = options.session ?? initialSession;
  let interval;
  const requests = [];
  const windowEvents = {};
  const settingsDialog = {
    open:false,
    connect(mount,canOpen) { this.mount=mount; this.canOpen=canOpen; },
    close(force) { assert.equal(force,true); this.open=false; },
  };
  const nodes = Object.fromEntries(['state', 'retry', 'content', 'preset'].map(key => ['member-' + key, element()]));
  nodes['main-content'] = {
    ...element('main'), style:{ minHeight:'25vh' },
    getBoundingClientRect() { return { height:3600.5 }; },
  };
  nodes['member-invite'] = { ...element('aside'), dataset:{}, hidden:true };
  const historyPanel = element('section');
  const historyRegion = element('div');
  const containsMain = nodes['member-content'].contains.bind(nodes['member-content']);
  nodes['member-content'].contains = node => containsMain(node) || historyRegion.contains(node);
  const historyButton = element('button');
  const historyState = element('p');
  const historyRenderings = [];
  let intersectHistory;
  const historyFilters = element('div');
  const historyResults = element('div');
  const historyNotice = element('output');
  const clearSearch = element('button');
  const inputs = Object.fromEntries(['symbol','from','through','order'].map(key => [key, {
    ...element('input'), dataset:{historyFilter:key},
  }]));
  historyFilters.querySelector = selector => selector === '[data-history-clear]'
    ? clearSearch : inputs[selector.split('"')[1]];
  const referenceRoot = element('div');
  const referenceMounts = [];
  const dailyLoads = [];
  const freeHistoryRegion = element('div');
  const document = {
    documentElement: { dataset: {} },
    body: { dataset: { page: options.page ?? 'home', memberSelection:options.account ? 'v1' : undefined } },
    visibilityState: 'visible',
    events: {},
    getElementById(id) {
      if (id === 'member-reference-content' && nodes['member-content'].innerHTML === 'synthetic-reference-slot') return referenceRoot;
      if (id === 'member-free-history') return freeHistoryRegion;
      if (id === 'history') return historyPanel;
      if (id === 'member-history-content') return historyRegion;
      if (id === 'member-history-open') return historyButton;
      if (id === 'member-history-state') return historyState;
      if (options.historyFilters) {
        if (id === 'member-history-filters') return historyFilters;
        if (id === 'member-history-results') return historyResults;
        if (id === 'member-history-filter-status') return historyNotice;
      }
      return nodes[id];
    },
    querySelectorAll() { return []; },
    createElement(type) {
      const node = element(type);
      if (type === 'template') {
        const children = () => typeof options.referenceElements === 'function'
          ? options.referenceElements(node.innerHTML) : options.referenceElements ?? [];
        node.content = {
          querySelectorAll: selector => options.referenceMatches?.(selector, node.innerHTML) ?? children(),
          querySelector: selector => options.referenceQuery?.(selector) ?? children().find(item => '#' + item.id === selector),
          get children() { return children(); },
        };
      }
      return node;
    },
    addEventListener(type, handler) { this.events[type] = handler; },
  };
  const context = {
    document,
    location: { pathname: '/weak_early_beta_latest.html', hash: options.hash ?? '' },
    sessionStorage: options.storage, crypto: webcrypto, TextEncoder,
    IntersectionObserver: class {
      constructor(callback) { this.callback = callback; }
      observe(panel) {
        assert.equal(panel, historyPanel);
        intersectHistory = () => {
          if (!this.disconnected) this.callback([{ isIntersecting: true }]);
        };
        if (!options.historyOffscreen) queueMicrotask(intersectHistory);
      }
      disconnect() { this.disconnected = true; }
    },
    AbortSignal: options.abortSignal ?? AbortSignal,
    AbortController,
    addEventListener(name,handler) { windowEvents[name]=handler; },
    CloudSettingsDialog:settingsDialog,
    NewAReferenceAnalytics:{ mount(root, loadDaily, mask, showFilter) {
      referenceMounts.push(root);
      dailyLoads.push(loadDaily);
      options.analyticsFilter?.(mask, showFilter);
    } },
    structuredClone,
    performance: options.clock,
    setTimeout: options.schedule ?? (callback => setImmediate(callback)),
    clearTimeout: options.cancel ?? clearImmediate,
    setInterval(handler) { interval = handler; },
    NewAMemberPresentation: {
      view: values => {
        nodes['member-preset'].replaceChildren();
        options.capture?.(values);
        return values.reference ? 'synthetic-reference-slot'
          : values.access === 'premium' ? 'synthetic-private-content' : 'synthetic-closed-history';
      },
      lockedPage: mode => 'synthetic-premium-lock-' + mode,
      freeHome: () => 'synthetic-premium-purchase', freeHistoryRows,
      fundamentalItem, fundamentalMarkup, fundamentalSelector, referencePayload, referenceHistory,
      referenceHistoryIndex, matchingHistory, settledHistoryPage, holdingProfitTotal, referenceHistoryTable,
      historyContent(rows, page, referenceRows, selected) {
        historyRenderings.push({ page, referenceRows, selected });
        return historyContent(rows, page, referenceRows, selected);
      },
    },
    fetch: async (route, init) => {
      const url = new URL(route, 'https://example.invalid');
      const name = url.pathname.split('/').at(-1);
      requests.push({ name, url, init });
      if (name === 'session') {
        const response = await options.readSession?.(init);
        return response ?? new Response(null, {
          status: access,
          headers: access === 204 && session ? { 'x-cloud-member-session': session, 'x-cloud-member-access': tier } : undefined,
        });
      }
      if (options.read) {
        const result = await options.read(name, url, init);
        if (result) return result;
      }
      if (name === 'reference.json') return new Response(null,{status:404});
      return Response.json({ as_of: day, generation: initialToken, rows: [], presets: [], pages: 3,
        page: Number(url.searchParams.get('page')) });
    },
  };
  vm.createContext(context);
  if (options.page === 'settings' || options.sharedSettings) vm.runInContext(settings, context);
  vm.runInContext(options.legacyControls ? legacyControlsLoader : loader, context);
  return {
    document, requests, nodes, freeHistoryRegion, referenceRoot, referenceMounts, dailyLoads,
    historyFilters, historyResults, historyNotice, historyRegion, historyButton, historyState,
    historyRenderings, inputs, clearSearch, scrollToHistory() { intersectHistory(); },
    settingsDialog, restore() { windowEvents.pageshow({ persisted:true }); },
    navigateAway() { windowEvents.pagehide(); },
    poll() { interval(); },
    show() {
      document.visibilityState = 'visible';
      document.events.visibilitychange();
    },
    hide() {
      document.visibilityState = 'hidden';
      document.events.visibilitychange();
    },
    setAccess(status) { access = status; },
    setTier(value) { tier = value; },
    setSession(value) { session = value; },
  };
}

const betaStart = Date.parse('2026-12-20T20:00:00+09:00');
const betaEnd = Date.parse('2027-01-20T00:00:00+09:00');

function campaignTab(at, options = {}) {
  const timers = new Map();
  const clock = { now: () => clock.monotonic, monotonic: 0 };
  const state = { at, session: initialSession, guest: options.guest ?? false };
  function response() {
    const active = state.at >= betaStart && state.at < betaEnd;
    const headers = {
      'x-cloud-member-session': state.session, 'x-cloud-member-access': active ? 'premium' : 'free',
    };
    if (state.at < betaEnd) Object.assign(headers, {
      'x-cloud-campaign-start': String(betaStart), 'x-cloud-campaign-end': String(betaEnd),
      'x-cloud-campaign-now': String(state.at),
    });
    if (state.guest && active) headers['x-cloud-campaign-view-only'] = 'true';
    return new Response(null, { status:204, headers });
  }
  const view = browser({
    historyOffscreen:true, clock,
    schedule(fn, delay) { timers.set(fn, delay); return fn; }, cancel(id) { timers.delete(id); },
    readSession: () => state.override?.() ?? response(),
    ...options,
  });
  function fire(delay) {
    assert.equal(timers.size, 1);
    const [[callback, ms]] = timers;
    assert.equal(ms, delay);
    timers.delete(callback);
    clock.monotonic += ms;
    state.at += ms;
    callback();
  }
  return { ...view, state, clock, response, timers, fire, out: view.nodes['member-content'] };
}

function assertMemberGuide(markup) {
  markup = markup.replaceAll('<wbr>', '');
  assert.match(markup, /無料で見られるのは過去の成績と決済済みの取引履歴のみ/);
  assert.match(markup, /監視銘柄や仮想保有はプレミアム会員限定/);
  assert.match(markup, /<details><summary>購入済みの方へ<\/summary>/);
  assert.match(markup, /href="https:\/\/whop\.com\/scoring-bot\/exp_OLR9SbHutHXoVd\/app\/" target="_blank" rel="noopener noreferrer"/);
  assert.match(markup, /Cloudと同じDiscordアカウント.*Claim Access.*Add Account.*再読み込み/);
  assert.doesNotMatch(markup, /Discordに無料で参加|Discordに参加すると|Premium限定|プレミアム限定/);
}

test('only the final seven days show a reminder to preview users, based on server time', async () => {
  const notice = Date.parse('2027-01-13T00:00:00+09:00');
  for (const guest of [false, true]) {
    const tab = campaignTab(notice - 1, {guest});
    await flush();
    const invite = tab.nodes['member-invite'];
    assert.equal(invite.hidden, true);
    assert.equal(tab.out.innerHTML, 'synthetic-private-content');
    const count = tab.requests.length;
    tab.state.at = notice;
    tab.poll();
    await flush();
    // The usual session request and the existing publication HEAD probe only.
    assert.deepEqual(tab.requests.slice(count).map(r => r.name), ['session', 'history.json']);
    assert.equal(tab.requests.at(-1).init.method, 'HEAD');
    assert.equal(tab.requests.at(-1).init.headers['x-cloud-publication'], 'check');
    assert.equal(invite.hidden, false);
    assertMemberGuide(invite.innerHTML);
    assert.match(invite.innerHTML, /1月19日 23:59まで/);
    assert.equal(invite.innerHTML.includes('Discordで最新情報をチェック'), guest);
    assert.equal(invite.innerHTML.includes('天底極致サーバーへの'), guest);
    assert.equal(invite.innerHTML.includes('Discordで使い方を見る'), !guest);
    assert.equal(invite.innerHTML.includes('discord.gg/'), guest);
    assert.match(invite.innerHTML, /href="\/purchase"/);
    if (!guest) assert.match(invite.innerHTML, /discord\.com\/channels\/1479418833352785944\/1495976453869670430/);
    assert.equal(tab.out.innerHTML, 'synthetic-private-content');
    assert.equal(tab.timers.size, 1);
  }
});

test('a free tab opens and closes its view on server boundaries without additional polling', async () => {
  const tab = campaignTab(betaStart - 120);
  await flush();
  const invite = tab.nodes['member-invite'];
  assert.equal(invite.hidden, true);
  assert.equal(tab.out.innerHTML, 'synthetic-closed-history');
  tab.fire(120);
  assert.equal(tab.out.innerHTML, '');
  await flush();
  assert.equal(tab.out.innerHTML, 'synthetic-private-content');
  assert.equal(invite.hidden, true);
  const count = tab.requests.length;
  tab.fire(0x7fffffff);
  assert.equal(tab.requests.length, count);
  assert.equal(tab.out.innerHTML, 'synthetic-private-content');
  const delayed = Promise.withResolvers();
  tab.state.override = () => delayed.promise;
  tab.poll();
  await flush();
  const pending = tab.requests.at(-1);
  assert.equal(pending.name, 'session');
  const stale = tab.response();
  tab.state.override = null;
  tab.settingsDialog.open = true;
  tab.fire(betaEnd - betaStart - 0x7fffffff);
  assert.equal(tab.out.innerHTML, '');
  assert.equal(tab.settingsDialog.open, false);
  assert.equal(invite.hidden, true);
  assert.equal(pending.init.signal.aborted, true);
  await flush();
  assert.equal(tab.out.innerHTML, 'synthetic-closed-history');
  assertMemberGuide(invite.innerHTML);
  assert.doesNotMatch(invite.innerHTML, /discord\.gg|オープンβテスト|\/purchase/);
  delayed.resolve(stale);
  await flush();
  assert.equal(tab.timers.size, 0);
  assert.equal(tab.out.innerHTML, 'synthetic-closed-history');
  assert.equal(tab.requests.filter(r => r.name === 'dashboard.json').length, 1);
  assert.ok(tab.requests.every(r => r.name === 'session' || r.init.headers['x-cloud-member-session'] === initialSession));
});

test('campaign access rechecks on tab restore even if background timers were frozen', async () => {
  const tab = campaignTab(betaStart - 900);
  await flush();
  tab.hide();
  tab.state.at = betaStart + 60000;
  tab.show();
  assert.equal(tab.out.hidden, true);
  await flush();
  assert.equal(tab.out.innerHTML, 'synthetic-private-content');
  tab.navigateAway();
  tab.state.at = betaEnd;
  tab.restore();
  assert.equal(tab.out.hidden, true);
  await flush();
  assert.equal(tab.timers.size, 0);
  assert.equal(tab.out.innerHTML, 'synthetic-closed-history');
  assert.equal(tab.out.hidden, false);
});

test('expiration clears hidden pages immediately and requires the same account on return', async () => {
  for (const session of [initialSession, nextSession]) {
    const tab = campaignTab(betaEnd - 800);
    await flush();
    assert.equal(tab.out.innerHTML, 'synthetic-private-content');
    tab.hide();
    const count = tab.requests.length;
    tab.fire(800);
    assert.equal(tab.out.innerHTML, '');
    assert.equal(tab.requests.length, count);
    tab.state.session = session;
    tab.show();
    await flush();
    assert.equal(tab.out.innerHTML, session === initialSession ? 'synthetic-closed-history' : '');
    if (session === nextSession) assert.match(tab.nodes['member-state'].textContent, /アクセス権/);
  }
});

test('invalid session or campaign evidence clears the view and cancels pending renewal', async () => {
  for (const status of [401, 403, 503, 'expired', 'partial']) {
    const tab = campaignTab(betaEnd - 500);
    await flush();
    assert.equal(tab.out.innerHTML, 'synthetic-private-content');
    tab.state.override = () => {
      if (typeof status === 'number') return new Response(null,{status});
      const stale = tab.response();
      if (status === 'expired') tab.clock.monotonic += 510;
      else stale.headers.delete('x-cloud-campaign-end');
      return stale;
    };
    tab.poll();
    await flush();
    assert.equal(tab.out.innerHTML, '');
    assert.equal(tab.timers.size, 0);
    assert.equal(tab.nodes['member-retry'].hidden, false);
  }
});

test('round-trip latency cannot extend the temporary view or force an early renewal request', async () => {
  const tab = campaignTab(betaEnd - 1000);
  await flush();
  tab.state.override = () => {
    const result = tab.response();
    tab.clock.monotonic += 200;
    return result;
  };
  tab.poll();
  await flush();
  const before = tab.requests.length;
  tab.state.override = null;
  tab.fire(800);
  assert.equal(tab.out.innerHTML, '');
  assert.equal(tab.requests.length, before);
  tab.fire(200);
  await flush();
  assert.equal(tab.out.innerHTML, 'synthetic-closed-history');
  assert.equal(tab.timers.size, 0);
});

test('stale campaign evidence cannot grant indefinite access or create a tight retry loop', async () => {
  for (const status of ['same', 'missing']) {
    const tab = campaignTab(betaEnd - 100);
    await flush();
    const stale = tab.response();
    if (status === 'missing') {
      for (const key of ['start', 'end', 'now']) stale.headers.delete('x-cloud-campaign-' + key);
    }
    tab.state.override = () => stale;
    const before = tab.requests.length;
    tab.fire(100);
    await flush();
    assert.equal(tab.out.innerHTML, '');
    assert.equal(tab.requests.length - before, 1);
    assert.equal(tab.timers.size, 0);
    assert.equal(tab.nodes['member-retry'].hidden, false);
    tab.state.override = null;
    tab.poll();
    await flush();
    assert.equal(tab.out.innerHTML, 'synthetic-closed-history');
  }
});

test('a campaign does not replace a member’s open Settings form or grant new settings rights', async () => {
  const tab = campaignTab(betaStart - 1, {page:'settings',read(name) {
    return name === 'preferences' ? Response.json({
      revision:1, preferences:{}, view_preferences:{ theme:'dark', font_size:'standard', page_size:100 },
    }) : null;
  }});
  await flush();
  const form = tab.out.children[0];
  assert.ok(form);
  for (const t of [betaStart, betaEnd]) {
    tab.state.at = t;
    tab.poll();
    await flush();
    assert.equal(tab.timers.size, 0);
    assert.equal(tab.out.children[0], form);
    assert.equal(tab.requests.filter(r => r.name === 'preferences').length, 1);
  }
});

test('an expired preferences request also clears an already visible campaign view', async () => {
  const pending = Promise.withResolvers();
  const tab = campaignTab(betaEnd - 5000, {read: name => name === 'preferences' ? pending.promise : null});
  await flush();
  assert.equal(tab.out.innerHTML, 'synthetic-private-content');
  pending.resolve(new Response(null,{status:401}));
  await flush();
  assert.equal(tab.out.innerHTML, '');
  assert.equal(tab.timers.size, 0);
  assert.match(tab.nodes['member-state'].textContent, /アクセス権/);
});

test('only a confirmed guest sees the exit guide, even in a tab left open over expiry', async () => {
  const tab = campaignTab(betaEnd - 100, {guest:true});
  await flush();
  const invite = tab.nodes['member-invite'];
  assert.equal(invite.hidden, false);
  assertMemberGuide(invite.innerHTML);
  assert.match(invite.innerHTML, /テスト終了後に無料で見られるのは/);
  assert.match(invite.innerHTML, /Discordで最新情報をチェック/);
  assert.doesNotMatch(invite.innerHTML, /class="member-purchase[^"]*" href="https:\/\/discord/);
  assert.match(invite.innerHTML, /discord\.gg\/PX3cCQTxAz/);
  assert.match(invite.innerHTML, /href="\/purchase"/);
  assert.match(invite.innerHTML, /1月19日 23:59/);
  tab.state.override = () => new Response(null, {status:503, headers:{'x-cloud-campaign-ended':'true'}});
  tab.fire(100);
  await flush();
  assert.equal(tab.out.innerHTML, '');
  assert.match(invite.innerHTML, /オープンβテストは終了しました/);
  assertMemberGuide(invite.innerHTML);
  assert.match(invite.innerHTML, /discord\.gg\/PX3cCQTxAz/);
  assert.match(invite.innerHTML, /href="\/purchase"/);
  tab.state.override = () => new Response(null, {status:503});
  tab.nodes['member-retry'].events.click();
  await flush();
  assert.equal(invite.hidden, true);
  assert.equal(tab.out.innerHTML, '');
});

test('a confirmed Premium session never shows the campaign or purchase guide', async () => {
  const tab = browser({historyOffscreen:true});
  await flush();
  assert.equal(tab.nodes['member-content'].innerHTML, 'synthetic-private-content');
  assert.equal(tab.nodes['member-invite'].hidden, true);
});

test('temporary view-only accounts never read or save preferences', async () => {
  for (const page of ['home','settings']) {
    const tab = campaignTab(betaEnd - 400, {page, sharedSettings:true, guest:true});
    await flush();
    if (page === 'home') {
      assert.equal(tab.out.innerHTML,'synthetic-private-content');
      const message = element('p');
      await tab.settingsDialog.mount(element('div'), message, {active:() => true});
      assert.match(message.textContent, /閲覧専用/);
    } else {
      assert.match(tab.nodes['member-state'].textContent, /閲覧専用/);
    }
    assert.ok(tab.requests.every(r => r.name !== 'preferences'));
    tab.state.override = () => new Response(null,{status:403});
    tab.fire(400);
    await flush();
    assert.equal(tab.out.innerHTML, '');
    assert.match(tab.nodes['member-state'].textContent,/アクセス権/);
  }
});

const availableAnalysis = { date: '2026-11-18', symbol: '234A', state: 'EXPIRED', has_fundamental: true };
const analysisItem = '1.2026-11-18.234A';
const analysis = {
  date: availableAnalysis.date, symbol: availableAnalysis.symbol, as_of: day, generation: initialToken,
  company_name: '合成の銘柄', analysis_cutoff: '2026-11-18T16:15:00+09:00',
  fields: ['材料インパクト','事業概要','足元材料','ファンダ要点','注意点','開示リンク','Sources']
    .map(label => ({ label, text: '検証済み分析' })),
};
const navigationView = { as_of: day, generation: initialToken, markup: '<section>合成旧表示</section>' };
function historyReference(page, rows = []) {
  return { ...navigationView, markup: JSON.stringify({ page, rows }) };
}
const detailRow = {
  date: availableAnalysis.date, symbol: availableAnalysis.symbol, companyName: '合成',
  chartAllowed: true, signalClose: 100, d5: null, d6: null, item: analysisItem,
  levels: [['EXPIRED',false,null,null],['EXPIRED',false,null,null],
    ['FILLED',true,['2026-11-18',100,100,10000],['2026-11-19',110,1000,.1]]],
};
function projectedElement(localName, values = {}) {
  return {
    localName, id:values.id ?? '',
    attributes:Object.entries(values).map(([name,value])=>({name,value})),
    hasAttribute:name=>Object.hasOwn(values,name),
    dataset:{memberFundamental:values['data-member-fundamental']},
  };
}

const eventHeader = 'x-cloud-event-filter';
function eventResponse(name, url, init) {
  if (name === 'preferences') return null;
  const mask = init.headers[eventHeader];
  const generation = String(Number(mask) + 1).repeat(64);
  const headers = { [eventHeader]:mask };
  const json = data => Response.json({ ...data, generation, as_of:day }, { headers });
  if (init.method === 'HEAD') return new Response(null, { status:204, headers:{
    ...headers, 'x-cloud-generation':generation, 'x-cloud-published-as-of':day,
  } });
  const active = mask === '0';
  if (name === 'history.json') return json({ page:1, pages:1, rows:active ? [availableAnalysis] : [] });
  if (name === 'fundamental.json') return json(analysis);
  if (name !== 'reference.json') return null;
  const item = url.searchParams.get('item');
  if (item.startsWith('history.fundamental.')) return json({ markup:JSON.stringify(analysis) });
  if (item.endsWith('.index')) return json({ markup:JSON.stringify({
    names:active ? ['合成'] : [], rows:active ? [[detailRow.date, detailRow.symbol, 0]] : [],
  }) });
  if (item.endsWith('.1')) return json(historyReference(1, active ? [detailRow] : []));
  return json({ ...navigationView, item });
}

function eventSwitches(view) {
  return view.nodes['member-preset'].children.find(child => child.className === 'member-event-filters')?.children ?? [];
}
function eventStates(view) {
  return eventSwitches(view).map(node => node.getAttribute('aria-checked'));
}
async function eventPage(options = {}) {
  const rendered = Promise.withResolvers();
  const view = browser({
    read:eventResponse, legacyControls:!options.currentUi, ...options,
    capture(values) { options.capture?.(values); rendered.resolve(); },
  });
  // A single turn does not await the per-session digest used to scope sessionStorage.
  await rendered.promise;
  await flush();
  return view;
}

const selectionHeader = 'x-cloud-member-selection';
const standardChoice = { preset:'return_priority', event_filter:0 };
const choiceDisplay = { revision:2, view_preferences:{ theme:'light', font_size:'large', page_size:50 } };

function accountServer({ retired = false } = {}) {
  const accounts = new Map();
  const sessions = new Map();
  const requests = [];
  const service = { accounts, sessions, requests,
    record(session) {
      const id = sessions.get(session) ?? session;
      if (!accounts.has(id)) accounts.set(id, { revision:0, selection:{...standardChoice} });
      return accounts.get(id);
    },
    read(name, url, init) {
      if (name !== 'preferences') return eventResponse(name, url, init);
      const session = init.headers['x-cloud-member-session'];
      const saved = service.record(session);
      const binding = () => saved.revision.toString(16).padStart(64, session[0]);
      const exposed = () => ({ ...saved, selection:retired ? {...saved.selection,event_filter:0} : saved.selection });
      const json = () => Response.json({ ...exposed(), save_binding:binding(), display:choiceDisplay });
      const body = init.body && JSON.parse(init.body);
      const request = { session, headers:init.headers, method:init.method ?? 'GET', body, saved, json };
      requests.push(request);
      if (request.method === 'GET') return service.readOverride?.(request) ?? json();
      const commit = () => {
        if (saved.revision !== body.expected_revision || body.save_binding !== binding()) return new Response(null, { status:409 });
        if (retired && body.selection.event_filter !== 0) return new Response(null, { status:400 });
        saved.revision++;
        saved.selection = retired ? {...body.selection,event_filter:saved.selection.event_filter} : body.selection;
        return Response.json({ ...exposed(), save_binding:binding() });
      };
      return service.writeOverride?.(request, commit) ?? commit();
    },
  };
  return service;
}

function choiceRetry(view) {
  return view.nodes['member-preset'].children.find(child => child.className === 'member-selection-retry')?.lastElementChild;
}

test('shipped pages show unfiltered results without controls and preserve saved filters on preset edits', async () => {
  for (const tier of ['premium','free']) for (const page of ['home','analytics']) {
    for (const mask of [0,1,2,3]) {
      const server = accountServer({retired:true});
      const saved = server.record(initialSession);
      saved.selection = { preset:'medium', event_filter:mask };
      const analyticsViews = [];
      const view = await eventPage({ currentUi:true, account:true, tier, page, read:server.read, historyOffscreen:true,
        analyticsFilter:(filter, showFilter) => analyticsViews.push({filter,showFilter}) });
      assert.deepEqual(eventSwitches(view), []);
      assert.equal(saved.selection.event_filter, mask);
      await view.nodes['member-preset'].events.change({ target:{ value:'defensive' } });
      assert.deepEqual(saved.selection, { preset:'defensive', event_filter:mask });
      const writes = server.requests.filter(request => request.method === 'PUT');
      assert.equal(writes.length, 1);
      assert.equal(writes[0].body.selection.event_filter, 0);
      assert.deepEqual(eventSwitches(view), []);
      const market = view.requests.filter(request => !['session','preferences'].includes(request.name));
      assert.ok(market.length > 0);
      assert.ok(market.every(request => request.init.headers?.[eventHeader] === '0'));
      assert.ok(!view.requests.some(request => request.init.headers?.['x-cloud-member-push']));
      if (page === 'analytics' && analyticsViews.length) {
        assert.ok(analyticsViews.every(({filter,showFilter}) => filter === 0 && showFilter === false));
      }
    }
  }
});

test('shipped legacy tabs ignore old local exclusion values without modifying them', async () => {
  const writes = [];
  const storage = { getItem:key => key.endsWith(':exclude-events-v1') ? '3' : 'medium',
    setItem:(...args) => writes.push(args) };
  const view = await eventPage({ currentUi:true, storage, historyOffscreen:true });
  assert.deepEqual(eventSwitches(view), []);
  assert.ok(view.requests.filter(request => request.name === 'reference.json')
    .every(request => request.init.headers[eventHeader] === '0'));
  assert.deepEqual(writes, []);
});

test('both screens use account event choices without enabling notifications', async () => {
  for (const tier of ['premium','free']) {
    const server = accountServer();
    const common = { account:true, tier, read:server.read, historyOffscreen:true };
    const home = await eventPage(common);
    await home.nodes['member-preset'].events.change({ target:{ value:'medium' } });
    await eventSwitches(home)[0].events.click();
    home.navigateAway();
    const analytics = await eventPage({ ...common, page:'analytics' });
    assert.deepEqual(eventStates(analytics), ['true','false']);
    await eventSwitches(analytics)[1].events.click();
    home.restore();
    await flush();
    assert.deepEqual(eventStates(home), ['true','true']);
    for (const view of [home, analytics]) {
      assert.ok(!view.requests.some(({init}) => init.headers?.['x-cloud-member-push']));
      const historyOnly = tier === 'free' && view === home;
      const last = view.requests.filter(r => r.name === (historyOnly ? 'history.json' : 'reference.json')).at(-1);
      assert.equal(last.init.headers[eventHeader], '3');
      assert.match(last.url.searchParams.get(historyOnly ? 'preset' : 'item'), /medium/);
    }
  }
});

test('account choices restore across tabs, devices, new logins and role changes without consulting browser storage', async () => {
  const server = accountServer();
  // A different session can belong to the same Discord subject.
  server.sessions.set(nextSession, initialSession);
  const stale = { reads:0, writes:0, getItem() { this.reads++; return '3'; }, setItem() { this.writes++; } };
  const account = { account:true, read:server.read, storage:stale, historyOffscreen:true };
  const home = await eventPage(account);
  assert.match(fs.readFileSync(path.join(assets, '../frame.html'), 'utf8'), /<body[^>]*data-member-selection="v1"/);
  assert.deepEqual(eventStates(home), ['false','false']);
  assert.deepEqual(home.requests.slice(0,3).map(r => r.name), ['session','preferences','reference.json']);
  assert.equal(home.requests[2].url.searchParams.get('item'), 'dashboard.return_priority');
  assert.equal(home.document.documentElement.dataset.theme, 'light');
  await home.nodes['member-preset'].events.change({ target:{ value:'defensive' } });
  await eventSwitches(home)[0].events.click();
  const analytics = await eventPage({ ...account, page:'analytics', session:nextSession, tier:'free' });
  assert.equal(analytics.requests[2].url.searchParams.get('item'), 'analytics.overview.defensive');
  assert.deepEqual(eventStates(analytics), ['true','false']);
  await eventSwitches(analytics)[1].events.click();
  home.navigateAway();
  home.restore();
  await flush();
  assert.deepEqual(eventStates(home), ['true','true']);
  assert.equal(home.requests.filter(r => r.name === 'reference.json').at(-1).init.headers[eventHeader], '3');
  const reentered = await eventPage({ ...account, storage:undefined, session:nextSession });
  assert.deepEqual(eventStates(reentered), ['true','true']);
  const other = await eventPage({ ...account, session:'e'.repeat(64) });
  assert.deepEqual(eventStates(other), ['false','false']);
  assert.equal(other.requests[2].url.searchParams.get('item'), 'dashboard.return_priority');
  const writes = server.requests.filter(r => r.method === 'PUT');
  assert.deepEqual(writes.map(r => [r.session, r.body.expected_revision, r.body.selection.preset, r.body.selection.event_filter]),
    [[initialSession,0,'defensive',0], [initialSession,1,'defensive',1], [nextSession,2,'defensive',3]]);
  for (const request of server.requests) {
    assert.equal(request.headers[selectionHeader], 'v1');
    assert.equal(request.headers['x-cloud-member-session'], request.session);
    assert.equal(request.headers[eventHeader], undefined);
    if (request.method === 'PUT') {
      assert.equal(request.headers['Content-Type'], 'application/json');
      assert.deepEqual(Object.keys(request.body).sort(), ['expected_revision','save_binding','selection']);
      assert.deepEqual(Object.keys(request.body.selection).sort(), ['event_filter','preset']);
    }
  }
  assert.equal(stale.reads + stale.writes, 0);
});

test('no market result is requested before a save receipt, or made visible before a resumed selection GET', async () => {
  const server = accountServer();
  const home = await eventPage({ account:true, read:server.read, historyOffscreen:true });
  const barrier = Promise.withResolvers();
  const writing = Promise.withResolvers();
  server.writeOverride = (request, commit) => { writing.resolve(commit); return barrier.promise; };
  const save = eventSwitches(home)[0].events.click();
  const commit = await writing.promise;
  const markets = () => home.requests.filter(r => r.name === 'reference.json');
  assert.equal(markets().length, 1);
  assert.equal(home.nodes['member-content'].innerHTML, '');
  barrier.resolve(commit());
  await save;
  assert.equal(markets().at(-1).init.headers[eventHeader], '1');
  const checking = Promise.withResolvers();
  const read = Promise.withResolvers();
  server.readOverride = ({json}) => { checking.resolve(json); return read.promise; };
  server.record(initialSession).revision++;
  server.record(initialSession).selection = { preset:'medium', event_filter:2 };
  home.hide();
  home.show();
  const json = await checking.promise;
  assert.ok(home.nodes['member-content'].hidden);
  assert.equal(markets().length, 2);
  read.resolve(json());
  await flush();
  assert.equal(markets().length, 3);
  assert.equal(markets().at(-1).url.searchParams.get('item'), 'dashboard.medium');
  assert.equal(markets().at(-1).init.headers[eventHeader], '2');
  assert.equal(home.nodes['member-content'].hidden, false);
  assert.equal(server.requests.filter(r => r.method === 'GET').length, 2);
});

test('selection save ambiguity is resolved by GET and only an explicit retry can apply a stale edit to the latest settings', async () => {
  for (const failure of ['lost-receipt', 'conflict', 'malformed', 'unavailable']) {
    const server = accountServer();
    const home = await eventPage({ account:true, read:server.read, historyOffscreen:true });
    server.writeOverride = ({saved}, commit) => {
      if (failure === 'lost-receipt') { commit(); throw Error('connection_lost'); }
      if (failure === 'conflict') {
        saved.revision++;
        saved.selection = { preset:'medium', event_filter:2 };
        return new Response(null, { status:409 });
      }
      if (failure === 'malformed') {
        return Response.json({ ...saved, revision:1, save_binding:initialToken });
      }
      return new Response(null, { status:503 });
    };
    await eventSwitches(home)[0].events.click();
    assert.deepEqual(server.requests.map(r => r.method), ['GET','PUT','GET']);
    if (failure === 'lost-receipt') {
      assert.equal(choiceRetry(home), undefined);
      assert.deepEqual(eventStates(home), ['true','false']);
      continue;
    }
    const latest = failure === 'conflict';
    assert.deepEqual(eventStates(home), ['false',String(latest)]);
    const last = home.requests.filter(r => r.name === 'reference.json').at(-1);
    assert.equal(last.init.headers[eventHeader], latest ? '2' : '0');
    assert.equal(choiceRetry(home).textContent, '再試行');
    server.writeOverride = undefined;
    await choiceRetry(home).events.click();
    assert.deepEqual(server.requests.map(r => r.method), ['GET','PUT','GET','PUT']);
    assert.deepEqual(server.requests.at(-1).body.selection,
      { preset:latest ? 'medium' : 'return_priority', event_filter:latest ? 3 : 1 });
    assert.equal(choiceRetry(home), undefined);
  }
});

test('a failed save readback keeps content hidden and retry only reads, never replays a PUT to another account', async () => {
  const server = accountServer();
  const home = await eventPage({ account:true, read:server.read, historyOffscreen:true });
  server.writeOverride = () => new Response(null, { status:503 });
  server.readOverride = () => new Response(null, { status:503 });
  await eventSwitches(home)[1].events.click();
  assert.deepEqual(server.requests.map(r => r.method), ['GET','PUT','GET']);
  assert.match(home.nodes['member-state'].textContent, /保存結果を確認できません/);
  assert.equal(home.nodes['member-content'].innerHTML, '');
  server.readOverride = undefined;
  home.setSession(nextSession);
  await home.nodes['member-retry'].events.click();
  assert.deepEqual(server.requests.map(r => r.method), ['GET','PUT','GET','GET']);
  assert.equal(server.requests.at(-1).session, nextSession);
  assert.deepEqual(eventStates(home), ['false','false']);
  assert.equal(choiceRetry(home), undefined);
});

test('changing the authenticated account during a conflicting PUT drops the old edit, binding and controls', async () => {
  const server = accountServer();
  const home = await eventPage({ account:true, read:server.read, historyOffscreen:true });
  const [oldButton] = eventSwitches(home);
  server.writeOverride = () => {
    home.setSession(nextSession);
    return new Response(null, { status:409 });
  };
  await oldButton.events.click();
  assert.deepEqual(server.requests.map(r => r.method), ['GET','PUT']);
  assert.equal(home.nodes['member-content'].innerHTML, '');
  await home.nodes['member-retry'].events.click();
  await oldButton.events.click();
  assert.deepEqual(server.requests.map(r => r.method), ['GET','PUT','GET']);
  assert.equal(server.requests.at(-1).session, nextSession);
  assert.equal(choiceRetry(home), undefined);
  assert.deepEqual(eventStates(home), ['false','false']);
});

test('view-only campaign and old Worker never receive account selection writes, malformed new responses fail closed', async () => {
  const guest = campaignTab(betaStart + 100, { guest:true, account:true, legacyControls:true, read:eventResponse });
  await flush();
  await eventSwitches(guest)[0].events.click();
  assert.equal(guest.requests.some(call => call.name === 'preferences'), false);
  assert.deepEqual(eventStates(guest), ['true','false']);
  const server = accountServer();
  const legacy = { ...choiceDisplay, preferences:{ initial_cash_yen:1000000 }, save_binding:initialToken };
  server.readOverride = () => Response.json(legacy);
  const home = await eventPage({ account:true, read:server.read, historyOffscreen:true });
  await home.nodes['member-preset'].events.change({ target:{ value:'medium' } });
  assert.deepEqual(server.requests.map(r => r.method), ['GET']);
  assert.equal(home.requests.filter(r => r.name === 'reference.json').at(-1).url.searchParams.get('item'), 'dashboard.medium');
  for (const invalid of [{ ...legacy, selection:null }, { ...legacy, selection:{ ...standardChoice, event_filter:4 } },
    { ...legacy, selection:{ ...standardChoice, unknown:true } }, { ...legacy, preferences:{} },
    { revision:0, save_binding:'wrong', selection:standardChoice }, { ...choiceDisplay }]) {
    server.readOverride = () => Response.json(invalid);
    const tab = browser({ account:true, read:server.read });
    await flush();
    assert.deepEqual(tab.requests.map(r => r.name), ['session','preferences']);
    assert.equal(tab.nodes['member-content'].innerHTML, '');
    assert.match(tab.nodes['member-state'].textContent, /運用条件を確認できません/);
  }
});

test('event choices are shared between dashboard and Analytics in this account tab, including a restored page', async () => {
  const values = new Map();
  const storage = { getItem:key => values.get(key) ?? null, setItem:(key,value) => values.set(key, value) };
  const home = await eventPage({ storage, historyOffscreen:true });
  assert.deepEqual(eventStates(home), ['false','false']);
  const [rights, earnings] = eventSwitches(home);
  assert.deepEqual([rights, earnings].map(node => [node.getAttribute('role'), node.getAttribute('aria-label')]),
    [['switch','権利落ち日を除外'], ['switch','決算跨ぎを除外']]);
  home.document.activeElement = rights;
  const loading = rights.events.click();
  home.document.activeElement = home.document.body;
  await loading;
  assert.equal(eventSwitches(home)[0].focused, true);
  assert.deepEqual(eventStates(home), ['true','false']);
  // A detached control from an older render cannot change the active selection.
  await earnings.events.click();
  assert.deepEqual(eventStates(home), ['true','false']);
  home.navigateAway();

  const masks = [];
  const analytics = await eventPage({ storage, page:'analytics', analyticsFilter:mask => masks.push(mask) });
  assert.deepEqual(eventStates(analytics), ['true','false']);
  await eventSwitches(analytics)[1].events.click();
  await analytics.nodes['member-preset'].events.change({ target:{ value:'medium' } });
  await eventSwitches(analytics)[0].events.click();
  assert.deepEqual(masks, [1,3,3,2]);
  assert.deepEqual(eventStates(analytics), ['false','true']);
  assert.equal(analytics.requests.filter(call => call.name === 'reference.json').at(-1).url.searchParams.get('item'),
    'analytics.overview.medium');
  assert.equal(values.size, 2);
  assert.doesNotMatch(JSON.stringify([...values]), new RegExp(initialSession));
  assert.ok([...values].some(([key, value]) => key.endsWith(':exclude-events-v1') && value === '2'));

  home.restore();
  await flush();
  assert.deepEqual(eventStates(home), ['false','true']);
  const requests = home.requests.filter(call => call.name === 'reference.json');
  assert.deepEqual(requests.map(call => call.init.headers[eventHeader]), ['0','1','2']);
  assert.equal(requests.at(-1).url.searchParams.get('item'), 'dashboard.medium');
  assert.equal(requests.at(-1).init.headers['x-cloud-generation'], undefined);
  assert.ok(home.requests.filter(call => ['session','preferences'].includes(call.name))
    .every(call => call.init.headers?.[eventHeader] === undefined));

  for (const boundary of [{ session:nextSession }, { tier:'free' }]) {
    const other = await eventPage({ storage, ...boundary });
    assert.deepEqual(eventStates(other), ['false','false']);
  }
  const filter = [...values.keys()].find(key => key.endsWith(':exclude-events-v1'));
  values.set(filter, '03');
  assert.deepEqual(eventStates(await eventPage({ storage })), ['false','false']);
});

test('event filters require explicit capability and exact echoes without falling back to a different portfolio', async () => {
  const retained = await eventPage({ historyOffscreen:true, read:name => name === 'reference.json' ? Response.json(navigationView) : null });
  assert.equal(eventSwitches(retained).length, 0);
  for (const response of [
    () => Response.json(navigationView),
    () => Response.json(navigationView, { headers:{ [eventHeader]:'0' } }),
    () => new Response(null, { status:404 }),
    () => new Response(null, { status:503 }),
  ]) {
    const view = await eventPage({ historyOffscreen:true, read(name, url, init) {
      if (init.headers?.[eventHeader] === '1') return response();
      return eventResponse(name, url, init);
    } });
    await eventSwitches(view)[0].events.click();
    assert.equal(view.nodes['member-content'].innerHTML, '');
    assert.equal(view.nodes['member-retry'].hidden, false);
    assert.ok(view.requests.every(request => !['analytics.json','chart.json','personal.json','dashboard.json'].includes(request.name)));
    const reset = view.nodes['member-state'].lastElementChild;
    assert.equal(reset.textContent, '除外なしで表示');
    await reset.events.click();
    assert.deepEqual(eventStates(view), ['false','false']);
    assert.equal(view.nodes['member-content'].innerHTML, 'synthetic-reference-slot');
  }
  const wrongDefault = browser({ read:name => name === 'reference.json'
    ? Response.json(navigationView, { headers:{ [eventHeader]:'2' } }) : null });
  await flush();
  assert.equal(wrongDefault.nodes['member-content'].innerHTML, '');
});

test('switching conditions aborts prior analyses and rebuilds searchable history under the new generation for both tiers', async () => {
  for (const tier of ['premium','free']) {
    const pending = Promise.withResolvers();
    const view = await eventPage({ tier, historyFilters:true, read(name, url, init) {
      if (name === 'fundamental.json' || url.searchParams.get('item')?.startsWith('history.fundamental.')) return pending.promise;
      return eventResponse(name, url, init);
    } });
    const content = view.nodes['member-content'];
    const button = element('button');
    button.dataset.memberFundamental = analysisItem;
    button.closest = () => button;
    view.historyRegion.append(button);
    content.events.click({ target:button });
    await flush();
    const report = view.requests.find(r => r.name === 'fundamental.json' || r.url.searchParams.get('item')?.startsWith('history.fundamental.'));
    assert.equal(report.init.headers[eventHeader], '0');
    assert.equal(report.init.headers['x-cloud-generation'], '1'.repeat(64));
    const start = view.requests.length;
    await eventSwitches(view)[1].events.click();
    await flush();
    assert.ok(report.init.signal.aborted);
    pending.resolve(eventResponse(report.name, report.url, report.init));
    await flush();
    assert.ok(!content.children.some(node => node.type === 'dialog'));
    assert.deepEqual(eventStates(view), ['false','true']);
    assert.doesNotMatch(view.historyResults.innerHTML, /234A/);
    const filtered = view.requests.slice(start).filter(r => ['reference.json','history.json'].includes(r.name));
    assert.ok(filtered.some(r => r.name === 'history.json'));
    assert.ok(filtered.some(r => r.url.searchParams.get('item')?.endsWith('.index')));
    assert.ok(filtered.every(r => r.init.headers[eventHeader] === '2'));
    assert.ok(filtered.filter(r => r.url.searchParams.get('item')?.startsWith('history.closed.'))
      .every(r => r.init.headers['x-cloud-generation'] === '3'.repeat(64)));
    view.hide();
    view.show();
    await flush();
    assert.equal(view.requests.find(r => r.init.method === 'HEAD').init.headers[eventHeader], '2');
    assert.equal(view.nodes['member-state'].textContent, '');
  }
});

test('a daily analytics table accepts only the selected event response, including on Free', async () => {
  const data = JSON.stringify({ daily:[[day, 100, 0, 100, 0, false]] });
  const template = projectedElement('template', { id:'new-a-reference-daily-values' });
  template.content = { children:[], textContent:data };
  for (const tier of ['premium','free']) {
    let echo = true;
    const view = await eventPage({ page:'analytics', tier,
      referenceElements:markup => markup === 'daily-template' ? [template] : [],
      read(name, url, init) {
        const item = url.searchParams.get('item');
        if (item?.startsWith('analytics.daily.')) {
          return Response.json({ ...navigationView, item, markup:'daily-template', generation:'3'.repeat(64) },
            { headers:echo ? { [eventHeader]:'2' } : {} });
        }
        return eventResponse(name, url, init);
      },
    });
    await eventSwitches(view)[1].events.click();
    assert.equal(await view.dailyLoads.at(-1)(), data);
    const daily = view.requests.find(request => request.url.searchParams.get('item')?.startsWith('analytics.daily.'));
    assert.equal(daily.init.headers[eventHeader], '2');
    assert.equal(daily.init.headers['x-cloud-generation'], '3'.repeat(64));
    echo = false;
    assert.equal(await view.dailyLoads.at(-1)(), null);
    assert.equal(view.nodes['member-content'].innerHTML, '');
    assert.match(view.nodes['member-state'].textContent, /データが更新/);
  }
});

test('active event filters identify their win rates without changing server values or counting ties', () => {
  const context = { NewAMemberPresentation:presenter.module.exports, document:{ createElement:element } };
  vm.runInNewContext(fs.readFileSync(path.join(assets, 'reference-analytics.js'), 'utf8'), context);
  const labels = ['除外なし', '権利落ち日を除外', '決算跨ぎを除外', '権利落ち日・決算跨ぎを除外'];
  const shell = fs.readFileSync(path.join(assets, '../frame.html'), 'utf8');
  for (const [mask, label] of labels.entries()) {
    const titles = mask & 1 ? ['勝率'] : ['配当込み勝率','株価のみの勝率'];
    const panels = ['analytics-overview','analytics-latest-year'].map((id, index) => {
      const names = ['純損益','年率', ...titles, ...(index ? [] : ['最大下落率']), '決済済み'];
      const nodes = names.map(textContent => ({ textContent }));
      const classes = new Set();
      return { names, nodes, classes, classList:classes, querySelectorAll:selector => selector === '.kpi small' ? nodes : [] };
    });
    const summary = element('summary');
    summary.after = badge => { summary.badge = badge; };
    const applied = {
      closest:() => ({ querySelector:selector => selector === 'summary' ? summary : null }),
      querySelectorAll:() => [],
    };
    context.NewAReferenceAnalytics.mount({
      querySelector:selector => selector === '#cloud-applied-summary' ? applied : null,
      querySelectorAll:selector => selector.includes('analytics-overview') && selector.includes('analytics-latest-year') ? panels : [],
    }, null, mask);
    assert.equal(summary.badge.textContent, label);
    if (!mask) {
      delete summary.badge;
      context.NewAReferenceAnalytics.mount({
        querySelector:selector => selector === '#cloud-applied-summary' ? applied : null,
        querySelectorAll:selector => selector.includes('analytics-overview') && selector.includes('analytics-latest-year') ? panels : [],
      }, null, 0, false);
      assert.equal(summary.badge, undefined);
    }
    for (const panel of panels) {
      assert.ok(panel.classes.has('member-event-analytics'));
      assert.deepEqual(panel.nodes.map(node => node.textContent), panel.names);
      assert.ok(shell.includes('grid-template-columns:repeat(' + panel.names.length + ',minmax(0,1fr))'));
      for (const node of panel.nodes.filter(node => node.textContent.endsWith('勝率'))) {
        assert.match(node.title, /損益0円の引き分けを除外/);
        assert.match(node.title, node.textContent === '株価のみの勝率' ? /株価のみ/ : /受取配当を含めて/);
      }
    }
  }
});

test('candidate heights align by row and collapse in the single-column layout, with or without dated events', () => {
  const frame = fs.readFileSync(path.join(assets, '../frame.html'), 'utf8');
  assert.match(frame, /\.cloud-stock-grid\[data-reference-cards\]\{grid-auto-rows:auto;align-items:stretch\}/);
  assert.match(frame, /@media\(max-width:820px\)\{\.cloud-stock-grid\[data-reference-cards\]>article\{grid-template-rows:auto\}\}/);
  assert.doesNotMatch(frame, /\.cloud-stock-grid\[data-reference-cards\]\{grid-auto-rows:1fr/);
});

test('event schedules stay above details if the last row has no empty cell', async () => {
  const labels = texts => texts.map(textContent => ({ textContent, removed:false, remove() { this.removed = true; } }));
  const pending = labels(['決算日未確認','日程未確認']);
  const earnings = labels(['決算発表　1/6（水）　終了日・時刻未定','決算発表　1/5（火） 15:30','決算発表　1/6（水） 08:45']);
  const rights = ['配当対象外','優待対象外','配当・優待対象外','保有中・配当対象','保有中・優待','保有中・配当・優待']
    .map(textContent => ({ textContent, hidden:false, remove() { this.hidden = true; } }));
  const rows = ['candidate','holding'].map(kind => {
    const detail = element('div');
    detail.querySelector = () => null;
    const schedules = ['権利落ち日','決算'].map(name => ({ kind, name }));
    const row = element(kind);
    row.append(detail);
    row.querySelector = selector => selector === ':scope > .cloud-stock-detail' ? detail : null;
    row.querySelectorAll = selector => selector === '.member-schedule' ? schedules : [];
    row.insertBefore = (badge, target) => row.children.splice(row.children.indexOf(target), 0, badge);
    return { row, detail, schedules };
  });
  const list = element('ul');
  list.before = detail => { list.wrapper = detail; };
  const rule = { querySelector:selector => selector === ':scope > ul' ? list
    : selector === ':scope > .cloud-entry-next-order' ? element('p') : null };
  const tab = await eventPage({ historyOffscreen:true, referenceMatches(selector) {
    if (selector === '.member-schedule-rights > span') return rights;
    if (selector === '.member-schedule-pending') return pending;
    if (selector === '.member-schedule-earnings') return earnings;
    if (selector === '[data-common-entry-rules]') return [rule];
    if (selector.includes('ENTRY_CANDIDATE') && selector.includes('new-a-model-holdings')) return rows.map(item => item.row);
    return [];
  } });
  assert.deepEqual(eventStates(tab), ['false','false']);
  assert.deepEqual(rights.map(label => label.hidden), [true,true,true,false,false,false]);
  assert.ok(pending.every(label => label.removed));
  assert.deepEqual(earnings.map(label => label.removed), [true,false,false]);
  for (const { row, detail, schedules } of rows) assert.deepEqual(row.children, [...schedules, detail]);
  assert.equal(list.wrapper.children[0].textContent, '判定条件を見る');
});

test('both card layouts put chronological dates beside planned shares or the scheduled exit', async () => {
  function rights(order, caption) {
    const lead = { textContent:order === 'ex' ? caption : '権利付最終日　12/28（月）' };
    const small = { textContent:order === 'ex' ? '権利付最終日　12/28（月）' : '権利落ち日　12/29（火）' };
    return { children:[lead,small], classList:{contains:key=>key==='member-schedule-rights'},
      querySelector:q=>q===':scope > small'?small:q===':scope > b'?lead:null,
      insertBefore(item,target) {
        assert.equal(item,small);
        assert.equal(target,lead);
        this.children=[small,lead];
      } };
  }
  const dateLabels = ['権利落ち日　12/29（火）','決算発表　1/5（火） 15:30',
    '権利付け日　 12/28 （月）','権利落ち日 1/4\u00a0(月)','決算発表  1/7　（木） 14:00'].map(textContent => Object.assign(element('b'),{textContent}));
  const dates = [rights('ex','権利落ち日　12/29（火）'),rights('ex','開始日は権利落ち　12/29（火）'),rights('last')];
  const earnings = {classList:{contains:key=>key==='member-schedule-earnings'}};
  function card(localName,empty,schedules) {
    const stats = [];
    const field = localName === 'td' ? '[data-stock-field="planned"]' : '[data-planned-shares]';
    const anchor = {after:node=>stats.push(node)};
    const detail={querySelector:q=>q.endsWith(field+':nth-child(odd):last-child')&&empty?anchor:null};
    return {localName, stats, children:[detail],
      querySelector:q=>q===':scope > .cloud-stock-detail'?detail:null,
      querySelectorAll:q=>q==='.member-schedule'?schedules:[],
      insertBefore(b,t){assert.equal(t,detail);this.children.splice(this.children.length-1,0,b);}};
  }
  const rows = [card('td',true,[dates[0]]),card('article',true,[dates[1]]),card('td',false,[dates[2]]),
    card('td',true,[earnings,dates[0]]),card('td',true,[dates[0],dates[2]]),card('td',true,[earnings])];
  await eventPage({deferredControls:false,historyOffscreen:true,referenceMatches(q) {
    if (q==='.member-schedule-rights') return dates;
    if (q==='.member-schedule > b, .member-schedule > small') return dateLabels;
    if (q.includes('ENTRY_CANDIDATE') && q.includes('new-a-model-holdings')) return rows;
    return [];
  }});
  for (const badge of dates) {
    assert.equal(badge.children[0].textContent,'権利付け日　12/28（月）');
    assert.equal(badge.children[1].textContent,'権利落ち日　12/29（火）');
  }
  assert.deepEqual(dateLabels.map(d=>d.children[1].textContent),['12/29（火）','1/5（火）','12/28（月）','1/4(月)','1/7（木）']);
  assert.equal(dateLabels[1].children[2],' 15:30');
  assert.deepEqual(dateLabels.map(d=>d.children[0]),['権利落ち日 ','決算発表 ','権利付け日 ','権利落ち日 ','決算発表 ']);
  assert.equal(dateLabels[4].children[2],' 14:00');
  assert.ok(dateLabels.every(d=>d.children[1].className==='member-schedule-date'));
  assert.deepEqual(rows.map(r=>r.stats.length),[1,1,0,1,1,1]);
  assert.equal(rows[2].children[0],dates[2]);
  assert.equal(rows[1].stats[0].className,'member-calendar-slot');
  assert.equal(rows[1].stats[0].children[1].children[0],dates[1]);
  assert.equal(rows[3].stats[0].children[1].children[1],dates[0]);
  const css = fs.readFileSync(path.join(assets,'../frame.html'),'utf8');
  assert.match(css,/\.member-schedule-date\{[^}]*white-space:nowrap/);
  assert.match(css,/\.scenario-stats>\.member-calendar-slot\{grid-column:2;/);
});

test('the market transport pins event headers independently of the current DOM or preferences', async () => {
  const requests = [];
  const context = {
    AbortController, AbortSignal,
    fetch:async (path, init) => {
      requests.push([path, init.headers[eventHeader]]);
      return Response.json({ generation:initialToken }, { headers:{ [eventHeader]:'3' } });
    },
  };
  vm.runInNewContext(loader, context);
  const api = context.NewAMemberTransport;
  const options = { eventFilter:3, session:initialSession };
  await Promise.all([api.analytics(options), api.dashboard(options), api.reference('dashboard.medium',options),
    api.chart('medium',options), api.history(1,options), api.fundamental(analysisItem,options), api.preferences(options)]);
  assert.deepEqual(requests.map(([, filter]) => filter), ['3','3','3','3','3','3',undefined]);
  for (const eventFilter of [-1, 4, '1', 0.5]) await assert.rejects(api.analytics({eventFilter}), /現在読み込めません/);
  assert.equal(requests.length, 7);
  context.fetch = async () => Response.json({ generation:initialToken });
  await assert.rejects(api.history(1,{ eventFilter:0, eventFiltersReady:true }), /データが更新/);
});

test('publication change is opt-in, visible-tab only and reloads the same history filters for both tiers',async()=>{
  for (const tier of ['free','premium']) {
    let generation=initialToken;
    const view=browser({tier,historyFilters:true,read(name,url,init){
      if (init.method==='HEAD') return new Response(null,{status:204,headers:{
        'x-cloud-generation':generation,'x-cloud-published-as-of':day,
      }});
      if (name==='history.json') return Response.json({as_of:day,generation,page:1,pages:1,rows:[availableAnalysis]});
      if (name!=='reference.json') return null;
      const item=url.searchParams.get('item');
      if (item.endsWith('.index')) return Response.json({...navigationView,generation,
        markup:JSON.stringify({names:['合成'],rows:[[detailRow.date,detailRow.symbol,0]]})});
      if (item.endsWith('.1')) return Response.json({...historyReference(1,[detailRow]),generation});
      return Response.json({...navigationView,generation});
    }});
    await flush();
    view.inputs.symbol.value='234A';
    view.historyFilters.events.input({target:view.inputs.symbol});
    for(const [key,value] of [['from','2026-11-01'],['through',day],['order','oldest']]){
      view.inputs[key].value=value;
      view.historyFilters.events.change({target:view.inputs[key]});
      await flush();
    }
    const previous=view.historyResults.innerHTML;
    assert.match(previous,/234A/);
    const probes=()=>view.requests.filter(call=>call.init.method==='HEAD');
    view.hide();
    generation=nextToken;
    view.poll();
    await flush();
    assert.equal(probes().length,0);
    view.show();
    await flush();
    assert.equal(probes().length,1);
    assert.equal(probes()[0].init.headers['x-cloud-member-session'],initialSession);
    assert.equal(probes()[0].init.headers['x-cloud-publication'],'check');
    assert.equal(view.historyResults.innerHTML,previous);
    assert.match(view.nodes['member-state'].textContent,/新しい結果があります/);
    view.poll();
    await flush();
    assert.equal(probes().length,1);
    for (const input of Object.values(view.inputs)) input.value='';
    await view.nodes['member-retry'].events.click();
    await flush();
    assert.deepEqual(Object.values(view.inputs).map(field=>field.value),['234A','2026-11-01',day,'oldest']);
    assert.match(view.historyResults.innerHTML,/234A/);
    assert.equal(view.requests.filter(r=>r.url.searchParams.get('item')?.endsWith('.index')).at(-1)
      .init.headers['x-cloud-generation'],nextToken);
    assert.equal(view.nodes['member-retry'].hidden,true);
  }
});

test('publication check respects access loss, stale responses, unchanged dates and transient errors',async()=>{
  for (const outcome of ['denied','delayed','same','unavailable','next']) {
    const hold=Promise.withResolvers();
    const response=new Response(null,{status:outcome==='denied'?403:outcome==='unavailable'?503:204,
      headers:{'x-cloud-generation':outcome==='same'?initialToken:nextToken,'x-cloud-published-as-of':'2026-11-20'}});
    const view=browser({page:'analytics',read(name,url,init){
      if (init.method==='HEAD') return outcome==='delayed'?hold.promise:response;
      if (name==='reference.json') return Response.json(navigationView);
    }});
    await flush();
    view.poll();
    await flush();
    if (outcome==='delayed'){
      view.setSession(nextSession);
      view.poll();
      await flush();
      hold.resolve(response);
      await flush();
    }
    const denied=outcome==='denied'||outcome==='delayed';
    assert.equal(view.nodes['member-content'].innerHTML,denied?'':'synthetic-reference-slot');
    if(denied)assert.match(view.nodes['member-state'].textContent,/アクセス権/);
    assert.equal(view.nodes['member-state'].textContent.includes('新しい結果'),outcome==='next');
    if(outcome==='next')assert.match(view.nodes['member-state'].textContent,/2026-11-20/);
  }
});

test('monthly orders show the next lot on the dashboard and the rule across historical performance',()=>{
  const context={module:{exports:{}}};
  vm.runInNewContext(fs.readFileSync(path.join(assets,'finite-controller.js'),'utf8'),context);
  const finite=context.module.exports;
  const {entryRulesMarkup}=presenter.module.exports;
  const {memberReferenceMarkup}=referenceModule.exports;
  const {trialTerms}=require('../weak-early-beta-gate/scripts/new-a-ui-source/engine/finite-engine.cjs');
  const shared=modules().load('new-a-preferences').SHARED_TRIAL_DEFAULTS;
  for (const [preset,trial,shares] of [['defensive','defensive',100],['medium','balanced',200],['return_priority','profit',300]]) {
    const preferences={...shared,monthly_sizing:true,base_shares:shares,per_order_cap_yen:shares*3400};
    const dashboard=entryRulesMarkup(preset,{...preferences,...(preset==='defensive'?{max_positions:4,exit_sessions:6}:{})});
    assert.ok(dashboard.includes('<strong>'+shares+'株・1注文'+shares*34/100+'万円まで</strong><span>（始値3,400円以下）</span>'));
    assert.match(dashboard,/前月末の総資産100万円ごとに100株（最低100株）/);
    assert.doesNotMatch(dashboard,/hidden|<details|cash_yen|data-symbol/);
    const result={trial_policy:trialTerms(trial),resolved:true,period:[day,day],metrics:{},counts:{},
      watches:[],yearly:[],daily:[{date:day,cash:1000000,holdings_value:0,equity_diagnostic:1000000,positions:0,unresolved:false}]};
    const markup=analyticsReferenceMarkup({result,preferences},finite);
    for (const free of [false,true]) {
      const overview=memberReferenceMarkup(markup,'overview',free);
      assert.match(overview,/新規買付は前月末の総資産100万円ごとに100株（最低100株）。1注文は100株あたり34万円まで/);
      if (free) {
        assert.doesNotMatch(overview,/cloud-applied-summary|適用中の設定|680,000円|1,020,000円/);
        continue;
      }
      assert.match(overview,/監視開始日の終値<\/dt><dd>上限なし.*仮想買付日の始値<\/dt><dd>3,400円以下/);
      assert.match(overview,/新規買付株数<\/dt><dd>前月末の総資産100万円ごとに100株（最低100株）/);
      assert.match(overview,/1注文の上限<\/dt><dd>100株あたり34万円.*月末に翌月の新規買付分だけを変更/);
      assert.match(overview,/売買手数料<\/dt><dd>片道0\.00%/);
      assert.ok(overview.includes('同時保有上限</dt><dd>'+(preset==='defensive'?4:10)+'銘柄'));
      assert.doesNotMatch(overview,/株数・手数料|保有・注文上限|100株・片道|200株・片道|300株・片道|680,000円|1,020,000円/);
    }
  }
  for(const [base_shares,per_order_cap_yen] of [[150,510000],[200,340000],[null,340000],[100,null]]) {
    assert.throws(()=>entryRulesMarkup('medium',{monthly_sizing:true,base_shares,per_order_cap_yen}),/entry_rule_invalid/);
  }
});

test('retained Premium analytics distinguishes watch close from order open without a display-settings link',()=>{
  const heading=element('summary');
  heading.after=node=>{heading.explanation=node;};
  const link=element('a');
  const panel={querySelector:selector=>selector==='summary'?heading:selector.startsWith('a[')?link:null};
  const context={NewAMemberPresentation:presenter.module.exports,document:{createElement:element}};
  vm.runInNewContext(fs.readFileSync(path.join(assets,'reference-analytics.js'),'utf8'),context);
  function mount(positions,amount,shares='100株',price='上限なし') {
    const applied=element('dl');
    applied.closest=selector=>selector==='details'?panel:null;
    applied.querySelectorAll=selector=>selector==='dt'?applied.children.map(row=>row.children[0]):[];
    applied.prepend=(...rows)=>applied.replaceChildren(...rows,...applied.children.filter(row=>!rows.includes(row)));
    for (const [label,value] of [
      ['決済方法','運用レベル別'],['株価上限',price],
      ['株数・手数料',shares+'・片道 0%'],['保有・注文上限',positions+'銘柄・'+amount+'円'],
    ]) {
      const row=element('div'),dt=element('dt'),dd=element('dd');
      dt.textContent=label;
      dd.textContent=value;
      dt.parentElement=row;
      dt.nextElementSibling=dd;
      row.append(dt,dd);
      applied.append(row);
    }
    context.NewAReferenceAnalytics.mount({querySelector:selector=>selector==='#cloud-applied-summary'?applied:null,
      querySelectorAll:()=>[]});
    return applied.children.map(row=>row.children.map(item=>item.textContent));
  }
  for (const positions of [4,10]) {
    assert.deepEqual(mount(positions,'340,000'),[
      ['監視開始日の終値','上限なし'],['仮想買付日の始値','3,400円以下'],
      ['株数・手数料','100株・片道 0%'],['1注文の上限','340,000円'],
      ['決済方法','運用レベル別'],['同時保有上限',positions+'銘柄'],
    ]);
  }
  assert.deepEqual(mount(20,'500,000','200株','4,000円').slice(0,2),[
    ['監視開始日の終値','4,000円'],['仮想買付日の始値','2,500円以下'],
  ]);
  for (const [amount,shares] of [['340,000','0株'],['340,001','100株'],['340,000','不明']]) {
    const original=mount(10,amount,shares);
    assert.equal(original.length,4);
    assert.deepEqual(original.at(-1),['保有・注文上限','10銘柄・'+amount+'円']);
  }
  assert.equal(heading.textContent,'成績の試算条件');
  assert.match(heading.explanation.textContent,/全会員共通/);
  assert.equal(link.isConnected,false);
});

test('approved reference renders with pinned member scope and uses neither legacy data nor quote downloads', async () => {
  for (const mode of ['home','analytics']) {
    const item = (mode === 'home' ? 'dashboard' : 'analytics.overview') + '.return_priority';
    const view = browser({ page:mode, read:(name,url)=>name === 'reference.json'
      ? Response.json(url.searchParams.get('item') === 'history.closed.return_priority.1' ? historyReference(1) : {...navigationView,item}) : null });
    await flush();
    const requests = view.requests.map(request=>request.name);
    assert.deepEqual(requests, mode === 'home'
      ? ['session','preferences','reference.json','session','session','history.json','reference.json','session']
      : ['session','preferences','reference.json','session']);
    const fetched = view.requests.find(request=>request.name==='reference.json');
    assert.equal(fetched.url.searchParams.get('item'),item);
    assert.equal(fetched.init.headers['x-cloud-member-session'],initialSession);
    assert.equal(view.nodes['member-content'].innerHTML,'synthetic-reference-slot');
    assert.equal(view.referenceRoot.children.length,1);
    assert.deepEqual(view.referenceMounts, mode === 'analytics' ? [view.referenceRoot] : []);
    assert.equal(view.nodes['member-state'].textContent,'');
  }
});

test('a stalled dashboard request or response body stops loading and can retry without a late repaint', async () => {
  for (const stall of ['headers', 'body']) {
    const pending = Promise.withResolvers();
    const deadlines = [];
    let recovering = false;
    const view = browser({
      historyOffscreen: true,
      abortSignal: {
        timeout(milliseconds) {
          const controller = new AbortController();
          deadlines.push({ milliseconds, controller });
          return controller.signal;
        },
      },
      read(name, url) {
        if (name !== 'reference.json') return null;
        const report = { ...navigationView, item: url.searchParams.get('item') };
        if (recovering) return Response.json(report);
        return stall === 'headers' ? pending.promise : { ok: true, status: 200, json: () => pending.promise };
      },
    });
    await flush();
    assert.equal(view.nodes['member-state'].textContent, '読込中', stall);
    assert.equal(view.nodes['member-retry'].hidden, true, stall);
    assert.equal(view.referenceRoot.children.length, 0, stall);
    const request = view.requests.find(call => call.name === 'reference.json');
    for (const deadline of deadlines.filter(value => value.milliseconds === 12000)) {
      deadline.controller.abort(Error('synthetic request deadline'));
    }
    await flush();
    assert.equal(request.init.signal.aborted, true, stall);
    assert.equal(view.nodes['member-state'].textContent, '現在読み込めません', stall);
    assert.equal(view.nodes['member-retry'].hidden, false, stall);
    assert.equal(view.nodes['member-content'].innerHTML, '', stall);

    recovering = true;
    view.nodes['member-retry'].events.click();
    await flush();
    assert.equal(view.referenceRoot.children.length, 1, stall);
    assert.equal(view.nodes['member-state'].textContent, '', stall);
    const obsolete = { ...navigationView, generation: nextToken };
    pending.resolve(stall === 'headers' ? Response.json(obsolete) : obsolete);
    await flush();
    assert.equal(view.referenceRoot.children.length, 1, stall);
    assert.equal(view.nodes['member-state'].textContent, '', stall);
    assert.equal(view.nodes['member-content'].innerHTML, 'synthetic-reference-slot', stall);
  }
});

test('a stalled session check enforces its shorter deadline and successful requests release old deadlines', async () => {
  const pending = Promise.withResolvers();
  const deadlines = [];
  let stalled = true;
  const view = browser({
    historyOffscreen: true,
    abortSignal: {
      timeout(milliseconds) {
        const controller = new AbortController();
        deadlines.push({ milliseconds, controller });
        return controller.signal;
      },
    },
    readSession: () => stalled ? pending.promise : null,
    read: name => name === 'reference.json' ? Response.json(navigationView) : null,
  });
  await flush();
  assert.deepEqual(view.requests.map(call => call.name), ['session']);
  assert.equal(deadlines[0].milliseconds, 8000);
  assert.equal('timeout' in view.requests[0].init, false);
  deadlines[0].controller.abort(Error('synthetic session deadline'));
  await flush();
  assert.equal(view.requests[0].init.signal.aborted, true);
  assert.equal(view.nodes['member-state'].textContent, '現在読み込めません');
  assert.equal(view.nodes['member-retry'].hidden, false);
  assert.equal(view.nodes['member-content'].innerHTML, '');

  stalled = false;
  view.nodes['member-retry'].events.click();
  await flush();
  assert.equal(view.referenceRoot.children.length, 1);
  for (const deadline of deadlines) deadline.controller.abort(Error('completed request deadline'));
  pending.resolve(new Response(null, { status: 403 }));
  await flush();
  assert.equal(view.nodes['member-state'].textContent, '');
  assert.equal(view.nodes['member-content'].innerHTML, 'synthetic-reference-slot');
});

test('dashboard cards render before offscreen or stalled history and history uses the active generation', async () => {
  const delayedHistory = Promise.withResolvers();
  const dashboard = browser({
    historyOffscreen: true,
    read(name, url) {
      if (name === 'history.json') return delayedHistory.promise;
      if (name === 'reference.json') return Response.json(url.searchParams.get('item') === 'history.closed.return_priority.1'
        ? historyReference(1) : navigationView);
      return null;
    },
  });
  await flush();
  assert.deepEqual(dashboard.requests.map(call => call.name), ['session', 'preferences', 'reference.json', 'session']);
  assert.equal(dashboard.referenceRoot.children.length, 1);
  assert.equal(dashboard.historyRenderings.length, 0);
  dashboard.scrollToHistory();
  await flush();
  const history = dashboard.requests.find(call => call.name === 'history.json');
  assert.equal(history.init.headers['x-cloud-generation'], initialToken);
  assert.equal(history.init.headers['x-cloud-member-session'], initialSession);
  assert.equal(dashboard.historyRegion.getAttribute('aria-busy'), 'true');
  assert.equal(dashboard.historyRenderings.length, 0);
  assert.equal(dashboard.referenceRoot.children.length, 1);

  delayedHistory.resolve(Response.json({ as_of: day, generation: initialToken, page: 1, pages: 1, rows: [] }));
  await flush();
  assert.equal(dashboard.historyRenderings.length, 1);
  assert.equal(dashboard.historyRegion.getAttribute('aria-busy'), undefined);
  assert.equal(dashboard.referenceRoot.children.length, 1);
});

test('account display settings apply without blocking cards or skipping saved history', async () => {
  const preferences = Promise.withResolvers();
  const rows = Array.from({ length: 107 }, (_, index) => ({
    date: day, symbol: String(1000 + index), state: 'HOLD_ENDED',
  }));
  const view = browser({ historyOffscreen: true, read: (name, url, init) => {
    if (name === 'preferences') {
      assert.equal(init.headers['x-cloud-member-session'], initialSession);
      return preferences.promise;
    }
    if (url.searchParams.get('item') === 'dashboard.return_priority') {
      return Response.json({ ...navigationView, item: 'dashboard.return_priority' });
    }
    if (name === 'history.json') {
      const page = Number(url.searchParams.get('page'));
      return Response.json({ ...navigationView, page, pages: 2, rows: rows.slice((page - 1) * 100, page * 100) });
    }
    return null;
  } });
  await flush();
  assert.equal(view.nodes['member-content'].innerHTML, 'synthetic-reference-slot');
  preferences.resolve(Response.json({ revision: 2, view_preferences: { theme: 'light', font_size: 'large', page_size: 20 } }));
  await flush();
  assert.deepEqual(view.document.documentElement.dataset, { theme: 'light', fontSize: 'large' });
  view.scrollToHistory();
  const next = () => view.historyRegion.lastElementChild.children.at(-1).events.click();
  const historyReads = () => view.requests.filter(request => request.name === 'history.json');
  for (let index = 0; index < 5; index++) {
    await flush();
    assert.match(view.historyRegion.innerHTML, new RegExp(String(1000 + index * 20)));
    assert.doesNotMatch(view.historyRegion.innerHTML, new RegExp(String(1000 + (index + 1) * 20)));
    assert.equal(historyReads().length, 1);
    next();
  }
  await flush();
  assert.match(view.historyRegion.innerHTML, /1100/);
  assert.match(view.historyRegion.innerHTML, /1106/);
  assert.equal(view.historyRegion.lastElementChild.children.at(-1).disabled, true);
  assert.equal(historyReads().length, 2);
  view.setAccess(403);
  view.poll();
  await flush();
  assert.deepEqual(view.document.documentElement.dataset, { theme: 'dark' });
});

test('transient access failure clears content and a fresh successful check reloads it', async () => {
  for (const tier of ['premium', 'free']) {
    for (const resume of ['poll', 'show', 'restore']) {
      const view = browser({ tier });
      await flush();
      assert.notEqual(view.nodes['member-content'].innerHTML, '');
      view.setAccess(503);
      view.poll();
      await flush();
      assert.equal(view.nodes['member-content'].innerHTML, '');
      assert.match(view.nodes['member-state'].textContent, /現在読み込めません/);
      const before = view.requests.length;
      view.setAccess(204);
      view[resume]();
      await flush();
      assert.notEqual(view.nodes['member-content'].innerHTML, '', tier + ':' + resume);
      assert.ok(view.requests.slice(before).filter(call => call.name === 'session').length >= 2);
    }
  }
});

test('denied access stays cleared after subsequent successful periodic checks', async () => {
  for (const status of [401, 403]) {
    const view = browser();
    await flush();
    view.setAccess(status);
    view.poll();
    await flush();
    const before = view.requests.length;
    view.setAccess(204);
    view.poll();
    await flush();
    assert.equal(view.nodes['member-content'].innerHTML, '');
    assert.match(view.nodes['member-state'].textContent, /アクセス権/);
    assert.ok(view.requests.slice(before).every(call => call.name === 'session'));
  }
});

test('role loss aborts delayed dashboard history and does not repaint either protected region', async () => {
  const delayedHistory = Promise.withResolvers();
  const dashboard = browser({
    read(name) { return name === 'history.json' ? delayedHistory.promise
      : name === 'reference.json' ? Response.json(navigationView) : null; },
  });
  await flush();
  const history = dashboard.requests.find(call => call.name === 'history.json');
  assert.ok(history);
  dashboard.setAccess(403);
  dashboard.poll();
  await flush();
  assert.equal(history.init.signal.aborted, true);
  delayedHistory.resolve(Response.json({ as_of: day, generation: initialToken, page: 1, pages: 1, rows: [] }));
  await flush();
  assert.equal(dashboard.nodes['member-content'].innerHTML, '');
  assert.equal(dashboard.historyRenderings.length, 0);
  assert.match(dashboard.nodes['member-state'].textContent, /アクセス権/);
});

test('only absent reference uses a partial V3 render; mismatched, blocked and unsafe reference stays hidden', async () => {
  const missing = browser();
  await flush();
  assert.ok(missing.requests.some(request=>request.name==='dashboard.json'));
  assert.match(missing.nodes['member-state'].textContent,/一部の表示/);
  assert.equal(missing.nodes['member-retry'].hidden,false);
  const failures = [
    [()=>new Response(null,{status:403}), [], /アクセス権/],
    [()=>new Response(null,{status:409}), [], /データが更新/],
    [()=>Response.json(null), [], /現在読み込めません/],
    [()=>Response.json({...navigationView,item:'dashboard.medium'}), [], /現在読み込めません/],
    [()=>Response.json(navigationView), [projectedElement('script')], /現在読み込めません/],
    [()=>Response.json(navigationView), [projectedElement('button',{onclick:'bad'})], /現在読み込めません/],
    [()=>Response.json(navigationView), [projectedElement('a',{href:'javascript:false'})], /現在読み込めません/],
  ];
  for (const [response, referenceElements, message] of failures) {
    const view = browser({referenceElements,read:name=>name==='reference.json'?response():null});
    await flush();
    assert.equal(view.nodes['member-content'].innerHTML,'');
    assert.equal(view.referenceRoot.children.length,0);
    assert.match(view.nodes['member-state'].textContent,message);
    assert.equal(view.requests.some(request=>request.name==='dashboard.json'),false);
  }
});

test('a dashboard reference stock opens only its exact generation-scoped report even off the current history page', async () => {
  const item = '42.2026-11-18.234A';
  const view = browser({
    referenceElements:[projectedElement('button',{'data-member-fundamental':item})],
    read:(name,url)=>name==='reference.json'?Response.json(url.searchParams.get('item')==='history.closed.return_priority.1'
      ? historyReference(1) : navigationView)
      : name==='fundamental.json'?Response.json(analysis):null,
  });
  await flush();
  const content = view.nodes['member-content'];
  assert.equal(view.requests.some(request=>request.name==='fundamental.json'),false);
  const button = element('button');
  button.dataset = {memberFundamental:item};
  button.closest = () => button;
  content.append(button);
  content.events.click({target:button});
  await flush();
  const request = view.requests.find(call=>call.name==='fundamental.json');
  assert.equal(request.url.searchParams.get('item'),item);
  assert.equal(request.init.headers['x-cloud-generation'],initialToken);
  assert.equal(request.init.headers['x-cloud-member-session'],initialSession);
  assert.ok(content.children.some(child=>child.type==='dialog' && child.open));
  view.hide();
  assert.equal(content.children.some(child=>child.type==='dialog'),false);
});

function analysisBrowser(options = {}) {
  const view = browser({ ...options, read: (name, url, init) => {
    if (name === 'history.json') return Response.json({ as_of: day, generation: initialToken, pages: 3,
      page: Number(url.searchParams.get('page')), rows: [availableAnalysis] });
    return options.read?.(name, url, init);
  } });
  const content = view.nodes['member-content'];
  const button = element('button');
  button.dataset = { memberFundamental: analysisItem };
  button.closest = () => button;
  return { ...view, content, button, click() {
    view.historyRegion.append(button);
    content.events.click({ target: button });
  },
    dialog: () => content.children.find(child => child.type === 'dialog') };
}

test('loading history preserves an in-flight dashboard analysis with the same item and generation', async () => {
  const delayedReport = Promise.withResolvers();
  const delayedHistory = Promise.withResolvers();
  const view = browser({
    historyOffscreen: true,
    referenceElements: [projectedElement('button', { 'data-member-fundamental': analysisItem })],
    read(name, url) {
      if (name === 'history.json') return delayedHistory.promise;
      if (name === 'fundamental.json') return delayedReport.promise;
      if (name === 'reference.json') return Response.json(url.searchParams.get('item') === 'history.closed.return_priority.1'
        ? historyReference(1, [detailRow]) : navigationView);
      return null;
    },
  });
  await flush();
  const content = view.nodes['member-content'];
  const button = element('button');
  button.dataset = { memberFundamental: analysisItem };
  button.closest = () => button;
  content.append(button);
  content.events.click({ target: button });
  view.scrollToHistory();
  await flush();
  const report = view.requests.find(request => request.name === 'fundamental.json');
  assert.ok(report);
  delayedHistory.resolve(Response.json({ as_of: day, generation: initialToken, page: 1, pages: 1, rows: [availableAnalysis] }));
  await flush();
  assert.equal(view.historyRenderings.length, 1);
  assert.equal(report.init.signal.aborted, false);
  delayedReport.resolve(Response.json(analysis));
  await flush();
  assert.ok(content.children.find(child => child.type === 'dialog' && child.open));
});

test('reference history follows the page generation, controls mobile details and opens only a verified exact analysis', async () => {
  const view = analysisBrowser({ read: (name,url) => {
    const item = url.searchParams.get('item');
    if (name === 'reference.json') return Response.json(item.startsWith('dashboard.') ? navigationView
      : historyReference(Number(item.split('.').at(-1)), [{...detailRow,item:item === 'history.closed.return_priority.1' ? analysisItem : '2.2026-11-18.234A'}]));
    if (name === 'fundamental.json') return Response.json(analysis);
    return null;
  } });
  await flush();
  assert.equal(view.historyRenderings.at(-1).referenceRows[0].item, analysisItem);
  const detail = element('button');
  const classes = new Set();
  const record = { classList:{ toggle(name, open) { if (open) classes.add(name); else classes.delete(name); } } };
  detail.closest = selector => selector === '[data-member-history-details]' ? detail
    : selector === '#detection-table .history-record' ? record : null;
  view.content.append(detail);
  for (const open of [true,false]) {
    view.content.events.click({target:detail});
    assert.equal(classes.has('history-details-open'),open);
    assert.equal(detail.getAttribute('aria-expanded'),String(open));
    assert.equal(detail.textContent,open?'詳細を閉じる':'詳細を見る');
  }
  view.click();
  await flush();
  assert.equal(view.dialog().open,true);
  view.historyRegion.children[0].lastElementChild.events.click();
  await flush();
  assert.equal(view.dialog(),undefined);
  assert.equal(view.historyRenderings.at(-1).referenceRows[0].item, '2.2026-11-18.234A');
  assert.equal(view.requests.filter(request => request.url.searchParams.get('item')?.startsWith('dashboard.')).length, 1);
  const page2 = view.requests.find(request=>request.url.searchParams.get('item')==='history.closed.return_priority.2');
  assert.equal(page2.init.headers['x-cloud-generation'],initialToken);
  assert.equal(page2.init.headers['x-cloud-member-session'],initialSession);
});

test('history reference falls back independently only on explicit 404', async () => {
  const responses = [
    [new Response(null,{status:404}), /検出履歴の詳細を読み込めません/, true],
    [new Response(null,{status:403}), /アクセス権/, false],
    [new Response(null,{status:409}), /データが更新/, false],
    [Response.json({...historyReference(1),generation:nextToken}), /データが更新/, false],
    [Response.json(historyReference(2)), /検出履歴を読み込めません/, true],
    [Response.json(historyReference(1,[{...detailRow,item:'2.2026-11-18.9999'}])), /検出履歴を読み込めません/, true],
  ];
  for (const [response, message, dashboardRemains] of responses) {
    const view = analysisBrowser({read:(name,url)=>name==='reference.json'
      ? url.searchParams.get('item')==='history.closed.return_priority.1' ? response : Response.json(navigationView) : null});
    await flush();
    assert.equal(view.content.innerHTML, dashboardRemains ? 'synthetic-reference-slot' : '');
    assert.match((dashboardRemains ? view.historyState : view.nodes['member-state']).textContent, message);
    assert.equal(view.requests.some(request=>request.name==='dashboard.json'),false);
  }
});

test('old filters lazily resolve only matching rich pages and clear back to native history', async () => {
  const rows = Array.from({length:140},(_,offset)=>({
    ...detailRow,
    date:offset < 100 ? '2026-11-18' : '2026-11-10',
    symbol:String(1000 + offset),
    companyName:offset < 100 ? '銘柄' : '合成検索',
  })).map(({item,...row})=>row);
  const index = { names:['銘柄','合成検索'], rows:rows.map((row,offset)=>[row.date,row.symbol,offset < 100 ? 0 : 1]) };
  const view = browser({historyFilters:true, read:(name,url)=>{
    if (name === 'history.json') return Response.json({as_of:day,generation:initialToken,page:1,pages:2,rows:rows.slice(0,100)});
    if (name !== 'reference.json') return null;
    const item = url.searchParams.get('item');
    if (item === 'history.closed.return_priority.index') return Response.json({...navigationView,markup:JSON.stringify(index)});
    if (item === 'history.closed.return_priority.1') return Response.json(historyReference(1,rows.slice(0,100)));
    if (item === 'history.closed.return_priority.2') return Response.json(historyReference(2,rows.slice(100)));
    return Response.json(navigationView);
  }});
  await flush();
  const asked = item => view.requests.filter(c=>c.url.searchParams.get('item')===item);
  assert.equal(asked('history.closed.return_priority.index').length,1);
  assert.equal(asked('history.closed.return_priority.2').length,0);
  view.inputs.symbol.value = '合成検索';
  view.historyFilters.events.input({target:view.inputs.symbol});
  await flush();
  await flush();
  assert.match(view.historyNotice.textContent,/20件以上/);
  assert.equal(asked('history.closed.return_priority.index').length,1);
  assert.equal(asked('history.closed.return_priority.2').length,1);
  assert.equal(asked('history.closed.return_priority.index')[0].init.headers['x-cloud-generation'],initialToken);
  assert.match(view.historyResults.innerHTML,/>1100<.*>1119</);
  assert.doesNotMatch(view.historyResults.innerHTML,/>1120</);
  view.historyResults.lastElementChild.lastElementChild.events.click();
  await flush();
  assert.equal(asked('history.closed.return_priority.index').length,1);
  assert.match(view.historyResults.innerHTML,/>1120<.*>1139</);
  view.clearSearch.events.click();
  await flush();
  assert.match(view.historyNotice.textContent,/20件以上/);
  assert.match(view.historyResults.innerHTML,/>1000<.*>1019</);
  assert.doesNotMatch(view.historyResults.innerHTML,/>1020</);
  assert.equal(view.inputs.symbol.focused,true);
});

test('old history filters clear the protected view when the lazy index is denied or changes generation', async () => {
  const index = { names:['合成'], rows:[[detailRow.date,detailRow.symbol,0]] };
  for (const [getIndex,message] of [
    [()=>new Response(null,{status:403}),/アクセス権/],
    [()=>Response.json({...navigationView,generation:nextToken,markup:JSON.stringify(index)}),/データが更新/],
  ]) {
    const view = browser({historyFilters:true,read:(name,url)=>{
      if (name === 'history.json') return Response.json({as_of:day,generation:initialToken,page:1,pages:1,rows:[availableAnalysis]});
      if (name !== 'reference.json') return null;
      const item = url.searchParams.get('item');
      if (item === 'history.closed.return_priority.index') return getIndex();
      if (item === 'history.closed.return_priority.1') return Response.json(historyReference(1,[detailRow]));
      return Response.json(navigationView);
    }});
    await flush();
    view.inputs.order.value = 'oldest';
    view.historyFilters.events.change({target:view.inputs.order});
    await flush();
    assert.equal(view.nodes['member-content'].innerHTML,'');
    assert.match(view.nodes['member-state'].textContent,message);
    assert.equal(view.requests.some(request=>request.name==='dashboard.json'),false);
  }
});

test('fundamental dialog lazily uses the exact history page, session and generation', async () => {
  const view = analysisBrowser({ read: name => name === 'fundamental.json' ? Response.json(analysis) : null });
  await flush();
  assert.equal(view.requests.some(request => request.name === 'fundamental.json'), false);
  view.click();
  await flush();
  const fetched = view.requests.find(request => request.name === 'fundamental.json');
  assert.equal(fetched.url.searchParams.get('item'), analysisItem);
  assert.equal(fetched.init.headers['x-cloud-member-session'], initialSession);
  assert.equal(fetched.init.headers['x-cloud-generation'], initialToken);
  assert.equal(view.dialog().open, true);
  assert.match(view.dialog().innerHTML, /検証済み分析/);
  view.dialog().close();
  assert.equal(view.dialog(), undefined);
  assert.equal(view.button.focused, true);
  view.click();
  await flush();
  assert.equal(view.dialog().open, true);
  view.setTier('free');
  view.poll();
  await flush();
  assert.equal(view.dialog(), undefined);

  const free = analysisBrowser({ tier: 'free' });
  await flush();
  free.click();
  await flush();
  assert.equal(free.requests.some(request => request.name === 'fundamental.json'), false);
});

test('page or role change aborts an in-flight report and prevents a late response from opening it', async () => {
  for (const changed of ['page','role']) {
    let deliver;
    const pending = new Promise(resolve => { deliver = resolve; });
    const view = analysisBrowser({ read: name => name === 'fundamental.json' ? pending : null });
    await flush();
    view.click();
    await flush();
    const fetch = view.requests.find(request => request.name === 'fundamental.json');
    if (changed === 'page') view.historyRegion.children[0].lastElementChild.events.click();
    else { view.setTier('free'); view.poll(); }
    await flush();
    assert.equal(fetch.init.signal.aborted, true);
    deliver(Response.json(analysis));
    await flush();
    assert.equal(view.dialog(), undefined);
  }
});

test('404 removes an unavailable row action and a mismatched generation clears current member data', async () => {
  const missing = analysisBrowser({ read: name => name === 'fundamental.json' ? new Response(null,{status:404}) : null });
  await flush();
  missing.click();
  await flush();
  assert.equal(missing.button.isConnected, false);
  assert.equal(missing.dialog(), undefined);
  assert.equal(missing.content.innerHTML, 'synthetic-private-content');

  const newer = analysisBrowser({ read: name => name === 'fundamental.json'
    ? Response.json({ ...analysis,generation:nextToken }) : null });
  await flush();
  newer.click();
  await flush();
  assert.equal(newer.dialog(), undefined);
  assert.equal(newer.content.innerHTML, '');
  assert.match(newer.nodes['member-state'].textContent, /データが更新/);
});

test('free home pages completed history with its verified generation', async () => {
  const free = browser({ tier: 'free' });
  await flush();
  assert.deepEqual(free.requests.slice(0,4).map(request=>request.name),['session','preferences','history.json','session']);
  assert.equal(free.nodes['member-content'].innerHTML, 'synthetic-closed-history');
  assert.equal(free.settingsDialog.canOpen(), true);
  free.historyRegion.lastElementChild.children.at(-1).events.click();
  await flush();
  const history = free.requests.filter(request => request.name === 'history.json');
  assert.deepEqual(history.map(request => request.url.searchParams.get('page')), ['1', '2']);
  assert.equal(history[1].init.headers['x-cloud-generation'], initialToken);
  assert.equal(history[1].init.headers['x-cloud-member-session'], initialSession);
  assert.deepEqual(new Set(free.requests.map(request => request.name)), new Set(['session', 'preferences', 'history.json','reference.json']));
});

test('member pages apply all five saved font sizes on load', async () => {
  for (const font_size of ['x-small', 'small', 'standard', 'large', 'x-large']) {
    const view = browser({ tier: 'free', read(name) {
      if (name !== 'preferences') return null;
      return Response.json({ revision: 2, view_preferences: { theme: 'light', font_size, page_size: 20 } });
    } });
    await flush();
    assert.deepEqual(view.document.documentElement.dataset, { theme: 'light', fontSize: font_size });
  }
});

test('free settings save only display fields and update history page size without extra market requests', async () => {
  const anchors = { initial_cash_yen: 1000000, max_positions: 12, per_order_cap_yen: 100000 };
  let saved = { revision: 1, save_binding: 'binding-one', preferences: anchors,
    view_preferences: { theme: 'dark', font_size: 'standard', page_size: 100 } };
  let writes = 0;
  const rows = Array.from({ length: 100 }, (_, index) => ({ date: day, symbol: String(1100 + index), state: 'HOLD_ENDED' }));
  const read = (name, url, options) => {
    if (name === 'preferences') {
      assert.equal(options.headers['x-cloud-member-session'], initialSession);
      if (options.method === 'PUT') {
        const update = JSON.parse(options.body);
        assert.deepEqual(update.preferences, anchors);
        assert.deepEqual(update.view_preferences, { theme: 'light', font_size: 'large', page_size: 20 });
        assert.equal(update.expected_revision, 1);
        assert.equal(update.save_binding, saved.save_binding);
        saved = { ...saved, revision: 2, save_binding: 'binding-two', view_preferences: update.view_preferences };
        writes++;
      }
      return Response.json(saved);
    }
    if (name === 'history.json') {
      const page = Number(url.searchParams.get('page'));
      return Response.json({ as_of: day, generation: initialToken, page, pages: 2,
        rows: page === 1 ? rows : [{ ...rows[0], symbol: '1200' }] });
    }
    return null;
  };
  const view = browser({ tier: 'free', sharedSettings: true, read });
  await flush();
  assert.match(view.historyRegion.innerHTML, />1199</);
  const target = element('div');
  await view.settingsDialog.mount(target, element('p'), { signal: new AbortController().signal, active: () => true });
  const form = target.children[0];
  const fields = form.children[0].children.map(label => label.children[1]);
  assert.deepEqual(fields.map(field => field.name), ['theme', 'font_size', 'page_size']);
  [fields[0].value, fields[1].value, fields[2].value] = ['light', 'large', '20'];
  await form.events.submit({ preventDefault() {} });
  assert.equal(writes, 1);
  assert.deepEqual(view.document.documentElement.dataset, { theme: 'light', fontSize: 'large' });
  assert.match(view.historyRegion.innerHTML, />1119</);
  assert.doesNotMatch(view.historyRegion.innerHTML, />1199</);

  const next = () => view.historyRegion.lastElementChild.children.at(-1).events.click();
  await next();
  assert.match(view.historyRegion.innerHTML, />1139</);
  assert.doesNotMatch(view.historyRegion.innerHTML, />1100</);
  assert.equal(view.requests.filter(request => request.name === 'history.json').length, 1);
  for(let i=0;i<4;i++){await next();await flush();}
  assert.match(view.historyRegion.innerHTML, />1200</);

  const direct = browser({ page: 'settings', tier: 'free', account:true, read });
  await flush();
  assert.deepEqual(direct.requests.map(request => request.name), ['session', 'preferences', 'session']);
  assert.equal(direct.requests[1].init.headers[selectionHeader], undefined);
  assert.equal(direct.nodes['member-content'].children[0].type, 'form');
});

test('free analytics switches aggregate presets and loads daily only on demand', async () => {
  const daily = JSON.stringify({ daily: [[day, 100, 0, 100, 0, false]] });
  const dailyElement = projectedElement('template', { id: 'new-a-reference-daily-values' });
  dailyElement.content = { children: [], textContent: daily };
  const shown = [];
  const view = browser({
    page: 'analytics',
    tier: 'free',
    capture: values => shown.push(values.selected),
    referenceElements: markup => markup === 'fixture-daily-template' ? [dailyElement] : [],
    read(name, url) {
      if (name !== 'reference.json') return null;
      const item = url.searchParams.get('item');
      return Response.json({ ...navigationView, item, ...(item.startsWith('analytics.daily.')
        ? { markup: 'fixture-daily-template' } : {}) });
    },
  });
  await flush();
  const items = () => view.requests.filter(request => request.name === 'reference.json')
    .map(request => request.url.searchParams.get('item'));
  assert.deepEqual(items(), ['analytics.overview.return_priority']);
  assert.equal(view.nodes['member-content'].innerHTML, 'synthetic-reference-slot');
  assert.equal(view.settingsDialog.canOpen(), true);
  assert.equal(await view.dailyLoads[0](), daily);
  view.nodes['member-preset'].events.change({ target: { value: 'defensive' } });
  await flush();
  assert.deepEqual(shown, ['return_priority', 'defensive']);
  assert.deepEqual(items(), ['analytics.overview.return_priority', 'analytics.daily.return_priority',
    'analytics.overview.defensive']);
  const dailyRead = view.requests.find(request => request.url.searchParams.get('item') === 'analytics.daily.return_priority');
  assert.equal(dailyRead.init.headers['x-cloud-generation'], initialToken);
  assert.equal(dailyRead.init.headers['x-cloud-member-session'], initialSession);
  assert.deepEqual(new Set(view.requests.map(request => request.name)), new Set(['session', 'preferences', 'reference.json']));
});

test('free analytics rejects missing, legacy or protected overview data without using a broader API', async () => {
  for (const [response, referenceElements] of [
    [() => new Response(null, { status: 400 }), []],
    [() => new Response(null, { status: 404 }), []],
    [() => Response.json(navigationView), [projectedElement('a', { href: './weak_early_beta_settings.html' })]],
    [() => Response.json(navigationView), [projectedElement('button', { 'data-member-fundamental': analysisItem })]],
  ]) {
    const view = browser({
      page: 'analytics', tier: 'free', referenceElements,
      read: name => name === 'reference.json' ? response() : null,
    });
    await flush();
    assert.equal(view.nodes['member-content'].innerHTML, '');
    assert.equal(view.nodes['member-retry'].hidden, false);
    assert.deepEqual(view.requests.map(request => request.name), ['session', 'preferences', 'reference.json']);
    assert.equal(view.requests[2].url.searchParams.get('item'), 'analytics.overview.return_priority');
  }
});

test('confirmed Free access keeps the purchase action during a history outage', async () => {
  let historyStatus = 503;
  const view = browser({ tier: 'free', read: name => name === 'history.json' && historyStatus !== 200
    ? new Response(null, { status: historyStatus }) : null });
  assert.equal(view.nodes['member-content'].innerHTML, '');
  await flush();
  assert.equal(view.nodes['member-content'].innerHTML, 'synthetic-premium-purchase');
  assert.match(view.nodes['member-state'].textContent, /履歴を読み込めません/);
  assert.equal(view.nodes['member-retry'].hidden, false);
  assert.deepEqual(view.requests.map(request => request.name), ['session', 'preferences', 'history.json', 'session']);

  historyStatus = 200;
  view.nodes['member-retry'].events.click();
  await flush();
  assert.equal(view.nodes['member-content'].innerHTML, 'synthetic-closed-history');

  historyStatus = 403;
  view.historyRegion.lastElementChild.children.at(-1).events.click();
  await flush();
  assert.equal(view.nodes['member-content'].innerHTML, '');
});

test('changed tier clears the older Premium view before it can repaint', async () => {
  const view = browser();
  await flush();
  assert.equal(view.settingsDialog.canOpen(), true);
  assert.equal(view.nodes['member-content'].innerHTML, 'synthetic-private-content');
  view.setTier('free');
  view.poll();
  await flush();
  assert.equal(view.settingsDialog.canOpen(), false);
  assert.equal(view.nodes['member-content'].innerHTML, '');
  const before = view.requests.length;
  view.nodes['member-retry'].events.click();
  await flush();
  assert.deepEqual(view.requests.slice(before,before+4).map(request=>request.name),['session','preferences','history.json','session']);
  assert.ok(view.requests.slice(before).every(r=>['session','preferences','history.json','reference.json'].includes(r.name)));
  assert.equal(view.nodes['member-content'].innerHTML, 'synthetic-closed-history');
});

test('browser refuses mixed parallel responses even if their dates agree', async () => {
  const view = browser({ read: name => name === 'chart.json'
    ? Response.json({ generation: nextToken, as_of: day, rows: [] }) : null });
  await flush();
  assert.equal(view.nodes['member-content'].innerHTML, '');
  assert.match(view.nodes['member-state'].textContent, /データが更新/);
  assert.equal(view.nodes['member-retry'].hidden, false);
});

test('later pages send the last generation and rollback to page one after a source change', async () => {
  let change = false;
  const view = browser({ read: (name, url) => change && name === 'history.json' && url.searchParams.get('page') === '2'
    ? new Response(null, { status: 409 }) : null });
  await flush();
  assert.equal(view.nodes['member-content'].innerHTML, 'synthetic-private-content');
  change = true;
  view.historyRegion.children[0].lastElementChild.events.click();
  await flush();
  const page2 = view.requests.find(request => request.url.searchParams.get('page') === '2');
  assert.equal(page2.init.headers['x-cloud-generation'], initialToken);
  assert.equal(page2.init.headers['x-cloud-member-session'], initialSession);
  assert.match(view.nodes['member-state'].textContent, /データが更新/);
  view.nodes['member-retry'].events.click();
  await flush();
  assert.equal(view.requests.filter(r => r.name === 'history.json').at(-1).url.searchParams.get('page'), '1');
  assert.equal(view.nodes['member-content'].innerHTML, 'synthetic-private-content');
});

test('revocation aborts an in-flight private view and ignores a late response', async () => {
  let settle;
  const late = new Promise(resolve => { settle = resolve; });
  const view = browser({ read: name => name === 'chart.json' ? late : null });
  await flush();
  const call = view.requests.find(r => r.name === 'chart.json');
  assert.ok(call);
  view.setAccess(403);
  view.poll();
  await flush();
  assert.equal(call.init.signal.aborted, true);
  settle(Response.json({ generation: initialToken, as_of: day, rows: [] }));
  await flush();
  assert.equal(view.nodes['member-content'].innerHTML, '');
  assert.match(view.nodes['member-state'].textContent, /アクセス権/);
});

test('tab and bfcache suspension reserve layout until the same session is verified', async () => {
  for (const transition of ['show', 'restore']) {
    let settle;
    let delay = false;
    const view = browser({ readSession: () => delay ? new Promise(resolve => { settle = resolve; }) : null });
    await flush();
    const main = view.nodes['main-content'];
    delay = true;
    view.hide();
    assert.equal(main.style.minHeight, '3600.5px');
    main.getBoundingClientRect = () => assert.fail('repeated suspension must keep the original height');
    view.navigateAway();
    view.show();
    if (transition === 'restore') view.restore();
    assert.equal(view.nodes['member-content'].hidden, true);
    assert.equal(main.style.minHeight, '3600.5px');
    assert.equal(view.settingsDialog.canOpen(), false);
    settle(new Response(null, { status:204, headers:{
      'x-cloud-member-session':initialSession, 'x-cloud-member-access':'premium',
    } }));
    await flush();
    assert.equal(view.nodes['member-content'].hidden, false);
    assert.equal(view.nodes['member-content'].innerHTML, 'synthetic-private-content');
    assert.equal(main.style.minHeight, '25vh');
  }
});

test('a session response received in the background keeps the reserved layout until return', async () => {
  let settle;
  let delay = false;
  const view = browser({ readSession: () => delay ? new Promise(resolve => { settle = resolve; }) : null });
  await flush();
  delay = true;
  view.poll();
  view.hide();
  settle(new Response(null, { status:204, headers:{
    'x-cloud-member-session':initialSession, 'x-cloud-member-access':'premium',
  } }));
  await flush();
  assert.equal(view.nodes['member-content'].hidden, true);
  assert.equal(view.nodes['main-content'].style.minHeight, '3600.5px');
  delay = false;
  view.show();
  await flush();
  assert.equal(view.nodes['member-content'].hidden, false);
  assert.equal(view.nodes['main-content'].style.minHeight, '25vh');
});

test('failed or changed access clears protected content and releases its reserved layout', async () => {
  for (const failure of [401, 403, 503, 'session', 'tier']) {
    const view = browser();
    await flush();
    view.hide();
    assert.equal(view.nodes['main-content'].style.minHeight, '3600.5px');
    if (failure === 'session') view.setSession(nextSession);
    else if (failure === 'tier') view.setTier('free');
    else view.setAccess(failure);
    view.show();
    await flush();
    assert.equal(view.nodes['member-content'].innerHTML, '', String(failure));
    assert.equal(view.nodes['main-content'].style.minHeight, '25vh', String(failure));
  }
});

test('returning to the tab requires the same authorized session and hides revoked content', async () => {
  const view = browser();
  await flush();
  assert.equal(view.nodes['member-content'].hidden, false);
  view.hide();
  assert.equal(view.nodes['member-content'].hidden, true);
  view.setSession(nextSession);
  view.show();
  assert.equal(view.nodes['member-content'].hidden, true);
  await flush();
  assert.equal(view.nodes['member-content'].innerHTML, '');
  assert.match(view.nodes['member-state'].textContent, /アクセス権/);
});

test('member settings close before visibility and restored-page access rechecks settle', async () => {
  const view = browser();
  await flush();
  const dialog = view.settingsDialog;
  assert.equal(dialog.canOpen(),true);
  for (const transition of ['hide','show','restore','navigateAway']) {
    dialog.open=true;
    view[transition]();
    assert.equal(dialog.open,false,transition);
    assert.equal(view.nodes['member-content'].hidden,true,transition);
    assert.equal(dialog.canOpen(),false,transition);
    await flush();
  }
});

test('role loss clears settings and a delayed settings response cannot repaint them', async () => {
  let settle;
  const late = new Promise(resolve => { settle = resolve; });
  const view = browser({ page: 'settings', read: name => name === 'preferences' ? late : null });
  await flush();
  const preferences = view.requests.find(r => r.name === 'preferences');
  assert.equal(preferences.init.headers['x-cloud-member-session'], initialSession);
  assert.equal(view.nodes['member-content'].children.length, 1);
  view.setAccess(401);
  view.poll();
  await flush();
  settle(Response.json({ revision: 1, save_binding: 'synthetic', preferences: {}, view_preferences: {} }));
  await flush();
  assert.equal(preferences.init.signal.aborted, true);
  assert.equal(view.nodes['member-content'].children.length, 0);
  assert.match(view.nodes['member-state'].textContent, /アクセス権/);
});

test('expired login offers a user-clicked Discord link while role denial and outages offer safe retry', async () => {
  for (const status of [401, 403, 503]) {
    const view = browser();
    await flush();
    view.setAccess(status);
    view.poll();
    await flush();
    const link = view.nodes['member-state'].children.at(-1);
    assert.equal(view.nodes['member-content'].innerHTML, '');
    assert.equal(view.nodes['member-retry'].hidden, false);
    assert.equal(link?.href, status === 401 ? '/auth/login?return_to=%2Fweak_early_beta_latest.html' : undefined);
    view.setAccess(204);
    view.nodes['member-retry'].events.click();
    await flush();
    assert.equal(view.nodes['member-content'].innerHTML, 'synthetic-private-content');
    assert.equal(view.nodes['member-state'].children.length, 0);
  }
});


test('acknowledging holds removes the hold section while preserving nested stock details',async()=>{
 let heldRemoved=false,nestedRemoved=false;
 const nested={querySelector:()=>({textContent:'銘柄の詳細'}),querySelectorAll:()=>[],remove(){nestedRemoved=true;}};
 const held={querySelector:()=>({textContent:'データ保留 49銘柄'}),querySelectorAll:()=>[],remove(){heldRemoved=true;}};
 const watch={querySelector:selector=>selector===':scope > details.cloud-table-details'?held:nested,querySelectorAll:()=>[]};
 const view=browser({referenceQuery:selector=>selector==='[aria-labelledby="new-a-watch-heading"]'?watch:null,
   read:(name,url)=>name==='reference.json'?Response.json(url.searchParams.get('item')==='history.closed.return_priority.1'?historyReference(1):navigationView):null});
 await flush();assert.equal(heldRemoved,true);assert.equal(nestedRemoved,false);
 assert.equal(view.nodes['member-state'].textContent,'');
});
const {completedHistoryPages}=require('../weak-early-beta-gate/scripts/new-a-ui-source/reference-history.cjs');
function parityRow(symbol='0010',closed=true){
 const entry=['2026-11-02',100,100,10000],exit=['2026-11-10',110,1000,0.1];
 return {date:'2026-11-01',symbol,companyName:'Company '+symbol,chartAllowed:true,signalClose:99,d5:null,d6:null,
  levels:[['FILLED',true,entry,closed?exit:null],['FILLED',true,entry,closed?exit:null],['FILLED',true,entry,null]],
  item:'7.2026-11-01.'+symbol};
}
function parityHarness(){
 const ready={status:'READY',dataset_id:'a-'+'a'.repeat(24),revision:20,as_of:'2026-11-19',source_version:'b'.repeat(64)};
 const row=parityRow(),closed=completedHistoryPages([{page:7,rows:[row,parityRow('9999',false)]}],0);
 const prefix='history.closed.defensive.';
 const refs=new Map([[prefix+'1',JSON.stringify(closed[0])],[prefix+'index',JSON.stringify({names:['Company 0010'],rows:[['2026-11-01','0010',0]]})],['history.7',JSON.stringify({page:7,rows:[row,parityRow('9999',false)]})]]);
 const fields=['材料インパクト','事業概要','足元材料','ファンダ要点','注意点','開示リンク','Sources'].map(label=>({label,text:'Verified '+label}));
 let calls=0;
 const service=memberServices({identity:async()=>({}),current:async()=>ready,reference:async(_s,item)=>refs.get(item)??null,
  common:async(_s,kind,index,selector)=>{calls++;assert.equal(kind,'fundamental');assert.equal(index,6);assert.equal(selector.symbol,'0010');
   return {source:ready,history_pages:1,rows:[{date:row.date,symbol:row.symbol,company_name:row.companyName,analysis_cutoff:'2026-11-01T07:00:00Z',fields}]};},
  preferences:async()=>new Response(),asset:async()=>new Response()},'parity-generation-secret');
 async function get(item,generation,preset='defensive',tier='free'){
  const url=new URL(origin+(item===null?'history.json?page=1&preset='+preset:'reference.json?item='+encodeURIComponent(item)));
  const response=await service.aggregate(new Request(url,{headers:generation?{'x-cloud-generation':generation}:{}}),subject,tier);
  return {response,body:await response.json()};
 }
 return {get,refs,row,closed,ready,fields,calls:()=>calls};
}

test('Free history retains every settled record and original report selector while removing unfinished levels and stocks',()=>{
 const rows=Array.from({length:235},(_,i)=>parityRow(String(i+1000),i%3!==0));
 const pages=[{page:7,rows:rows.slice(0,100)},{page:8,rows:rows.slice(100,200)},{page:9,rows:rows.slice(200)}];
 const closed=completedHistoryPages(pages,0),all=closed.flatMap(p=>p.rows);
 assert.equal(closed.length,2);assert.equal(all.length,rows.filter(r=>Array.isArray(r.levels[0][3])).length);
 assert.deepEqual(all.map(r=>r.symbol),rows.filter(r=>r.levels[0][3]).map(r=>r.symbol));
 assert.ok(all.every(r=>JSON.stringify(r.levels[2])===JSON.stringify(['UNFILLED',false,null,null])));
 assert.deepEqual(all.map(r=>r.item),rows.filter(r=>r.levels[0][3]).map(r=>r.item));
 assert.deepEqual(completedHistoryPages(pages,2),[{page:1,rows:[]}]);
});

test('Free closed-history endpoint serves names, full results and original report IDs but no unfinished stock',async()=>{
 const h=parityHarness(),initial=await h.get(null);assert.equal(initial.response.status,200);assert.equal(initial.body.rows.length,1);
 assert.equal(initial.body.rows[0].symbol,'0010');assert.equal(initial.body.rows[0].has_fundamental,undefined);
 const page=await h.get('history.closed.defensive.1',initial.body.generation);assert.equal(page.response.status,200);
 const rows=JSON.parse(page.body.markup).rows;assert.equal(rows[0].item,'7.2026-11-01.0010');
 assert.equal(rows[0].levels[0][3][2],1000);assert.ok(!page.body.markup.includes('9999'));assert.ok(!page.body.markup.includes('"FILLED",true,["2026-11-02",100,100,10000],null'));
 const index=await h.get('history.closed.defensive.index',initial.body.generation);assert.ok(!index.body.markup.includes('9999'));
});

test('Free fundamentals require a matching settled original-page record at the selected level',async()=>{
 const h=parityHarness(),initial=await h.get(null),g=initial.body.generation;
 const result=await h.get('history.fundamental.defensive.7.2026-11-01.0010',g);assert.equal(result.response.status,200);
 assert.deepEqual(JSON.parse(result.body.markup).fields,h.fields);assert.equal(h.calls(),1);
 for(const item of ['history.fundamental.return_priority.7.2026-11-01.0010','history.fundamental.defensive.7.2026-11-01.9999','history.fundamental.defensive.6.2026-11-01.0010']){
  const denied=await h.get(item,g);assert.equal(denied.response.status,403);assert.equal(h.calls(),1);
 }
 assert.equal((await h.get('history.fundamental.defensive.7.2026-11-01.0010')).response.status,403);
 assert.equal((await h.get('history.fundamental.defensive.7.2026-11-01.0010','c'.repeat(64))).response.status,409);
 assert.equal((await h.get('history.7',g)).response.status,403);
 assert.equal((await h.get('dashboard.return_priority',g)).response.status,403);
});

test('Free and Premium render identical settled history details, search controls, charts and fundamental buttons',()=>{
 const context={module:{exports:{}},TextEncoder,URL,require:require('node:module').createRequire(path.join(gate,'scripts/new-a-ui-source/assets/member-presentation.js'))};vm.runInNewContext(fs.readFileSync(path.join(gate,'scripts/new-a-ui-source/assets/member-presentation.js'),'utf8'),context);
 const ui=context.module.exports,row=parityRow(),closed=completedHistoryPages([{page:7,rows:[row]}],0)[0].rows;
 const basic=[{date:row.date,symbol:row.symbol,has_fundamental:true}];
 assert.equal(ui.referenceHistory(JSON.stringify({page:1,rows:closed}),1,day,basic,false,true)?.[0].item,row.item);
 assert.equal(ui.referenceHistory(JSON.stringify({page:1,rows:closed}),1,day,basic),null);
 assert.equal(ui.referenceHistoryTable([row],'defensive'),ui.referenceHistoryTable(closed,'defensive'));
 const input={mode:'home',asOf:day,selected:'defensive',rows:[],reference:true,deferHistory:true};
 const free=ui.view({...input,access:'free'}),premium=ui.view({...input,access:'premium'});
 assert.equal(free.slice(free.indexOf('<section class="panel" id="history"')),premium.slice(premium.indexOf('<section class="panel" id="history"')));
 assert.ok(free.includes('id="member-preset"'));assert.ok(free.includes('id="member-history-open"'));assert.ok(!free.includes('Company 9999'));
});

test('Only bounded, explicitly named completed history references gain Free access',()=>{
 const {isMemberFreeReference}=referenceModule.exports;
 for(const item of ['history.closed.defensive.index','history.closed.return_priority.200','history.fundamental.medium.7.2026-11-01.0010'])assert.equal(isMemberFreeReference(item),true);
 for(const item of ['history.index','history.7','dashboard.medium','data.dashboard','history.closed.defensive.1\n','history.closed.medium.201','history.fundamental.medium.7.2026-02-30.0010','history.fundamental.medium.0.2026-11-01.0010'])assert.equal(isMemberFreeReference(item),false);
});

test('settled history sorts the complete selected-level collection by exit date before pagination without changing original selectors',()=>{
 const make=(symbol,date,defensive,profit)=>{
  const row=parityRow(symbol);row.date=date;row.item='7.'+date+'.'+symbol;
  row.levels[0][3]=[defensive,110,1000,.1];
  row.levels[2][3]=profit?[profit,120,2000,.2]:null;
  return row;
 };
 const rows=[make('1001','2026-11-01','2026-11-12','2026-11-17'),
  make('1002','2026-11-04','2026-11-10','2026-11-19'),
  make('1003','2026-10-30','2026-11-18','2026-11-13'),
  make('1004','2026-11-03','2026-11-14',null)];
 const pages=[{page:7,rows:rows.slice(0,2)},{page:8,rows:rows.slice(2)}],original=JSON.stringify(pages);
 const closed=completedHistoryPages(pages,0,2),all=closed.flatMap(page=>page.rows);
 assert.deepEqual(closed.map(page=>page.rows.map(row=>row.symbol)),[['1003','1004'],['1001','1002']]);
 assert.deepEqual(all.map(row=>row.item),['7.2026-10-30.1003','7.2026-11-03.1004','7.2026-11-01.1001','7.2026-11-04.1002']);
 assert.deepEqual(completedHistoryPages(pages,2,2).flatMap(page=>page.rows).map(row=>row.symbol),['1002','1001','1003']);
 assert.equal(JSON.stringify(pages),original);
});

test('Premium and Free native history use the same settled preset pages and original report selectors',async()=>{
 const h=parityHarness();
 const free=await h.get(null),premium=await h.get(null,undefined,'defensive','premium');
 assert.equal(free.response.status,200);assert.equal(premium.response.status,200);
 assert.deepEqual(premium.body.rows,free.body.rows);assert.equal(premium.body.pages,free.body.pages);
 assert.ok(!JSON.stringify(premium.body).includes('9999'));
 const freePage=await h.get('history.closed.defensive.1',free.body.generation);
 const paidPage=await h.get('history.closed.defensive.1',premium.body.generation,'defensive','premium');
 assert.equal(paidPage.response.status,200);assert.equal(paidPage.body.markup,freePage.body.markup);
 assert.equal(JSON.parse(paidPage.body.markup).rows[0].item,'7.2026-11-01.0010');
});

test('retained stock detail disclosures become always visible while unrelated disclosures remain unchanged',async()=>{
 let replaced;
 const summary={localName:'summary'},prices={localName:'dl'},actions={localName:'div'};
 const detail={...projectedElement('details'),childNodes:[summary,prices,actions],
  matches:selector=>selector==='details.cloud-stock-detail',replaceWith:node=>{replaced=node;}};
 const annual={...projectedElement('details'),matches:()=>false,replaceWith:()=>assert.fail('unrelated disclosure changed')};
 const view=browser({referenceElements:[detail,annual],
  read:(name,url)=>name==='reference.json'?Response.json(url.searchParams.get('item')==='history.closed.return_priority.1'?historyReference(1):navigationView):null});
 await flush();
 assert.equal(replaced?.className,'cloud-stock-detail');assert.deepEqual(replaced.children,[prices,actions]);
 assert.equal(view.nodes['member-state'].textContent,'');
});

test('operating choice failures show fixed labels only, re-read the server and never silently replay an update', async () => {
  const sensitive = 'fixture-only-account-and-endpoint';
  for (const [failure, label] of [
    [400, '保存エラー400'], [409, '409・更新競合'], [429, '429・混雑'], [503, '保存エラー503'],
    ['network', '通信エラー'], ['timeout', '時間切れ'], ['malformed', '応答エラー'],
  ]) {
    const server = accountServer();
    const view = await eventPage({ account:true, read:server.read, page:'analytics', historyOffscreen:true });
    server.writeOverride = () => {
      if (failure === 'network') throw TypeError(sensitive);
      if (failure === 'timeout') throw Object.assign(Error(sensitive), { name:'TimeoutError' });
      if (failure === 'malformed') return new Response(sensitive, { status:200 });
      return Response.json({ error:sensitive }, { status:failure });
    };
    await eventSwitches(view)[1].events.click();
    assert.deepEqual(server.requests.map(r => r.method), ['GET','PUT','GET']);
    assert.deepEqual(eventStates(view), ['false','false']);
    const retry = choiceRetry(view);
    assert.equal(retry.parent.children[0], label);
    assert.doesNotMatch(retry.parent.children[0], /fixture-only|https?:|[a-f0-9]{64}/);
    server.writeOverride = undefined;
    await retry.events.click();
    assert.deepEqual(server.requests.map(r => r.method), ['GET','PUT','GET','PUT']);
    assert.deepEqual(eventStates(view), ['false','true']);
    assert.equal(choiceRetry(view), undefined);
  }
});

test('a 409 re-read acknowledges an already applied field and keeps the other device’s latest choices', async () => {
  for (const page of ['home','analytics']) {
    const server = accountServer();
    const view = await eventPage({ account:true, read:server.read, page, historyOffscreen:true });
    server.writeOverride = ({saved}) => {
      saved.revision += 2;
      saved.selection = { preset:'defensive', event_filter:3 };
      return new Response(null, { status:409 });
    };
    await eventSwitches(view)[0].events.click();
    assert.deepEqual(server.requests.map(r => r.method), ['GET','PUT','GET']);
    assert.equal(choiceRetry(view), undefined);
    assert.deepEqual(eventStates(view), ['true','true']);
    const last = view.requests.filter(r => r.name === 'reference.json').at(-1);
    assert.match(last.url.searchParams.get('item'), /defensive/);
    assert.equal(last.init.headers[eventHeader], '3');
  }
});

test('a stale tab cannot overwrite an unrelated switch on a new revision, even after another conflict', async () => {
  const server = accountServer();
  const view = await eventPage({ account:true, read:server.read, page:'analytics', historyOffscreen:true });
  const remote = server.record(initialSession);
  remote.selection = {preset:'return_priority', event_filter:1};
  remote.revision++;
  await view.nodes['member-preset'].events.change({ target:{ value:'medium' } });
  assert.deepEqual(eventStates(view), ['true','false']);
  const stale = choiceRetry(view);
  assert.ok(stale);
  remote.selection = {preset:'return_priority', event_filter:3};
  remote.revision++;
  await stale.events.click();
  assert.deepEqual(eventStates(view), ['true','true']);
  assert.equal(remote.selection.preset, 'return_priority');
  assert.equal(remote.revision, 2);
  await choiceRetry(view).events.click();
  assert.equal(remote.revision, 3);
  assert.deepEqual(remote.selection, {preset:'medium', event_filter:3});
  assert.deepEqual(server.requests.map(r=>r.method), ['GET','PUT','GET','PUT','GET','PUT']);
  assert.equal(choiceRetry(view), undefined);
});

test('a rejected identity never transfers a pending change to the next signed-in member', async () => {
  for (const status of [401,403]) {
    const server = accountServer();
    const view = await eventPage({ account:true, read:server.read, page:'analytics', historyOffscreen:true });
    const before = eventSwitches(view)[0];
    server.writeOverride = () => Response.json({error:'fixture-only-account'}, { status });
    await before.events.click();
    assert.deepEqual(server.requests.map(r => r.method), ['GET','PUT']);
    const message = view.nodes['member-state'].textContent;
    assert.match(message, status === 401 ? /401・認証期限切れ/ : /403・アクセス権/);
    assert.doesNotMatch(message, /fixture-only|[a-f0-9]{64}/);
    assert.equal(view.nodes['member-content'].innerHTML, '');
    view.setSession(nextSession);
    await view.nodes['member-retry'].events.click();
    await before.events.click();
    assert.deepEqual(server.requests.map(r => r.method), ['GET','PUT','GET']);
    assert.equal(server.requests.at(-1).session, nextSession);
    assert.deepEqual(eventStates(view), ['false','false']);
  }
});

test('both screens restore all choices and re-enable the controls on 503 with only fixed support codes', async () => {
  for (const page of ['home','analytics']) {
    for (const [reason, suffix] of [
      ['selection_insert_unavailable','-1'], ['selection_update_unavailable','-2'],
      ['authentication_unavailable','-3'], ['member_service_unavailable','-4'],
      ['private-unexpected-account',''], ['selection_insert_unavailable private',''],
      [['selection_insert_unavailable'],''], [null,''],
    ]) {
      const server = accountServer();
      const account = { account:true, page, read:server.read, historyOffscreen:true };
      const initial = suffix === '-1';
      const saved = server.record(initialSession);
      if (!initial) {
        saved.revision = 4;
        saved.selection = {preset:'medium', event_filter:1};
      }
      const view = await eventPage(account);
      const before = {...saved.selection};
      const states = [String(!initial),'false'];
      const failPreset = suffix === '-3';
      server.writeOverride = () => reason === null
        ? new Response('<html>private-unexpected-account</html>', {status:503})
        : Response.json({error:reason, detail:'private-unexpected-account'}, {status:503});
      if (failPreset) await view.nodes['member-preset'].events.change({target:{value:'defensive'}});
      else await eventSwitches(view)[1].events.click();
      assert.deepEqual(server.requests.map(r => r.method), ['GET','PUT','GET']);
      assert.deepEqual(saved.selection,before);
      assert.deepEqual(eventStates(view),states);
      assert.ok(!view.nodes['member-preset'].disabled);
      assert.ok(eventSwitches(view).every(button => !button.disabled));
      const latest = view.requests.filter(r => r.name === 'reference.json').at(-1);
      assert.ok(latest.url.searchParams.get('item').endsWith('.' + before.preset));
      assert.equal(latest.init.headers[eventHeader],String(before.event_filter));
      const retry = choiceRetry(view);
      assert.equal(retry.parent.children[0], '保存エラー503' + suffix);
      assert.equal(retry.textContent, '再試行');
      assert.ok(!retry.disabled);
      server.writeOverride = undefined;
      await retry.events.click();
      assert.deepEqual(server.requests.map(r => r.method), ['GET','PUT','GET','PUT']);
      assert.equal(choiceRetry(view),undefined);
      assert.deepEqual(saved.selection,failPreset
        ? {...before,preset:'defensive'} : {...before,event_filter:before.event_filter | 2});
      server.sessions.set(nextSession, initialSession);
      const other = await eventPage({...account, page:page === 'home' ? 'analytics' : 'home', session:nextSession});
      assert.deepEqual(eventStates(other),eventStates(view));
      assert.deepEqual(eventStates(view),[String(!initial),String(!failPreset)]);
      for (const screen of [view,other]) {
        const last = screen.requests.filter(r => r.name === 'reference.json').at(-1);
        assert.ok(last.url.searchParams.get('item').endsWith('.' + saved.selection.preset));
        assert.equal(last.init.headers[eventHeader],String(saved.selection.event_filter));
        assert.ok(!screen.requests.some(({init}) => init.headers?.['x-cloud-member-push']));
      }
    }
  }
});

test('both screens re-read 409 before an explicit retry preserves another device’s level and other switch', async () => {
  for (const page of ['home','analytics']) {
    const server = accountServer();
    const view = await eventPage({page, account:true, read:server.read, historyOffscreen:true});
    const remote = server.record(initialSession);
    remote.selection = {preset:'defensive',event_filter:2};
    remote.revision++;
    await eventSwitches(view)[0].events.click();
    assert.deepEqual(server.requests.map(r => r.method), ['GET','PUT','GET']);
    assert.deepEqual(eventStates(view),['false','true']);
    assert.equal(choiceRetry(view).parent.children[0], '409・更新競合');
    await choiceRetry(view).events.click();
    assert.deepEqual(server.requests.map(r => r.method), ['GET','PUT','GET','PUT']);
    assert.deepEqual(remote.selection,{preset:'defensive',event_filter:3});
    assert.deepEqual(eventStates(view),['true','true']);
    assert.equal(choiceRetry(view),undefined);
  }
});
