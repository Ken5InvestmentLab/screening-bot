const assert = require('node:assert/strict');
const { createHash, createHmac } = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const { runInNewContext } = require('node:vm');
const { DatabaseSync } = require('node:sqlite');
const { test } = require('node:test');
const { modules } = require('./helpers/cloud-worker-modules.cjs');

const stage = 'https://tentei-kyokuchi-cloud-member-stage.ipo-ken5-5489.workers.dev';
const production = 'https://tentei-kyokuchi-cloud.ipo-ken5-5489.workers.dev';
const day = '2026-11-19';
const owner = '111111111111111111';
const allowed = '222222222222222222';
const denied = '333333333333333333';
const otherAllowed = '444444444444444444';
const otherFree = '555555555555555555';
const dateTime = day + 'T08:00:00Z';
const digest = text => createHash('sha256').update(text).digest('hex');
const loadSql = name => fs.readFileSync(path.resolve(__dirname, '../weak-early-beta-gate', name), 'utf8');
const clock = { now: Date.parse('2026-12-13T03:00:00Z') };
const workerModules = modules({ clock });
const worker = workerModules.load('index').default;
const sourceCommit = workerModules.load('operational-build.generated').operationalBuild.source_commit;
const workerVersion = '87654321-4321-4321-aaaa-123456789abc';
const makeSession = workerModules.load('shared-report-gate').__test.createSession;
const preferences = '/api/cloud/new-a-view/preferences';
const history = '/api/cloud/new-a-view/history.json';
const dashboard = '/api/cloud/new-a-view/dashboard.json';
const fundamental = '/api/cloud/new-a-view/fundamental.json';
const sessionPath = '/api/cloud/new-a-view/session';
const ended = { date: '2026-11-18', symbol: '0010', state: 'EXPIRED' };
const closed = { date: '2026-11-18', symbol: '0020', state: 'HOLD_ENDED' };
const reportFixture = {
  date: ended.date, symbol: ended.symbol, company_name: 'テスト会社', analysis_cutoff: '2026-11-18T07:00:00Z',
  fields: ['材料インパクト', '事業概要', '足元材料', 'ファンダ要点', '注意点', '開示リンク', 'Sources']
    .map(label => ({ label, text: 'AUDITED_REPORT_FIXTURE\nhttps://example.com/source' })),
};
const documentPath = '/weak_early_beta_latest.html';

function openDb(t, sql, stateOnly = false) {
  const db = new DatabaseSync(':memory:');
  db.exec('PRAGMA foreign_keys = ON');
  const schema = loadSql(sql);
  db.exec(stateOnly ? schema.slice(schema.indexOf('CREATE TABLE new_a_member_settings')) : schema);
  t.after(() => db.close());
  let count = 0;
  return {
    db,
    reads: () => count,
    binding: {
      withSession(constraint) {
        assert.equal(constraint, 'first-primary');
        return { prepare(sql) {
          const statement = db.prepare(sql);
          const first = async (...params) => { count++; return statement.get(...params) ?? null; };
          return { first, bind: (...params) => ({ first: () => first(...params),
            all: async () => { count++; return { results: statement.all(...params) }; },
            run: async () => statement.run(...params) }) };
        } };
      },
    },
  };
}

function setup(t, { report } = {}) {
  const ownerDb = openDb(t, 'schema/new-a-private.sql');
  const memberDb = openDb(t, 'member-migrations/0001_new_a_member_storage.sql');
  const stateDb = openDb(t, 'member-migrations/0001_new_a_member_storage.sql', true);
  const version = 'e'.repeat(64);
  const manifest = JSON.stringify({
    schema: 'A_BROWSER_PRIVATE_INPUT_V1', audience: 'EXISTING_CLOUD_OWNER_ONLY', strategy: 'A_BASE', as_of: day,
    source_version: version, input_header: { source_version: version },
    collections: { episodes: [], intents: [], watches: [], presentation: [], current_daily: [] },
    quotes: [{ name: 'quotes-000.json', sha256: digest('[]'), bytes: 2, rows: 0 }],
  });
  const id = 'a-' + digest(manifest).slice(0, 24);
  ownerDb.db.prepare('INSERT INTO new_a_private_datasets VALUES (?,?,?,?,?,?)')
    .run(id, version, manifest, digest(manifest), 'READY', dateTime);
  ownerDb.db.prepare("INSERT INTO new_a_active_pointer VALUES ('owner',?,?,?)").run(id, 1, dateTime);

  const source = { status: 'READY', dataset_id: id, revision: 1, as_of: day, source_version: version };
  const identity = JSON.stringify(source);
  const presets = ['defensive', 'medium', 'return_priority'];
  const parts = [
    { kind: 'history', index: 0, rows: [{ date: day, symbol: '123A', state: 'WATCHING' }, ended] },
    { kind: 'history', index: 1, rows: [
      { ...ended, completed_on: ended.date }, { ...closed, completed_on: day },
    ] },
    { kind: 'history', index: 2, rows: [
      { date: day, symbol: '123A', state: 'WATCH_STARTED', lane: 'today' },
      { date: day, symbol: '123A', state: 'WATCHING', lane: 'watching' },
    ] },
    { kind: 'analytics', index: 0, rows: presets.map(preset => ({ preset, from: day, through: day, resolved: false, metrics: null })) },
    ...presets.map((_, index) => ({ kind: 'chart', index, rows: [{ date: day, equity_yen: null, holding_count: null }] })),
  ];
  const reportText = report && JSON.stringify(report);
  if (report) parts[0].rows[1] = { ...ended, fundamental_sha256: digest(reportText) };
  const shared = JSON.stringify({
    schema: report ? 'NEW_A_SHARED_READONLY_VIEW_V3' : 'NEW_A_SHARED_READONLY_VIEW_V2',
    ...(report ? { fundamental_reports: 1 } : {}),
    audience: 'AUTHENTICATED_TIERED_DISCORD_VIEW',
    history_layout: { premium_pages: 1, completed_pages: 1 },
    basis: 'SHARED_SIMULATION_DEFAULTS_NOT_OWNER_SETTINGS', source, parts: parts.map(part => {
      const json = JSON.stringify(part);
      return { kind: part.kind, index: part.index, rows: part.rows.length, bytes: Buffer.byteLength(json), sha256: digest(json) };
    }),
  });
  const sharedDigest = digest(shared);
  memberDb.db.prepare('INSERT INTO private_projection_manifest VALUES (?,?,?)').run(identity, sharedDigest, shared);
  for (const part of parts) memberDb.db.prepare('INSERT INTO private_projection_part VALUES (?,?,?,?)')
    .run(identity, part.kind, part.index, JSON.stringify(part));
  memberDb.db.prepare('INSERT INTO private_projection_ready VALUES (1,?,?)').run(identity, sharedDigest);
  if (report) {
    memberDb.db.exec(loadSql('member-migrations/0005_new_a_member_fundamental_reports.sql'));
    memberDb.db.prepare('INSERT INTO private_projection_fundamental VALUES (?,?,?)')
      .run(identity, digest(reportText), reportText);
  }
  const paid = new Set([allowed, otherAllowed, owner]);
  const env = {
    ASSETS: { fetch: async url => /\/(member-loader|member-settings|reference-analytics)\.js$/.test(url)
      ? new Response('fixture code') : new Response(null, { status: 404 }) },
    CLOUD_DB: ownerDb.binding, CLOUD_MEMBER_DB: memberDb.binding, CLOUD_MEMBER_STATE_DB: stateDb.binding,
    CLOUD_OWNER_DISCORD_ID: owner, CLOUD_OWNER_ONLY_ENABLED: 'true',
    CLOUD_MEMBER_VIEW_ENABLED: 'true', CLOUD_MEMBER_STAGE_ORIGIN: stage, PUBLIC_BASE_URL: stage,
    DISCORD_GUILD_ID: '1479418833352785944', DISCORD_ALLOWED_ROLE_IDS: '1487089073385373828',
    DISCORD_CLIENT_ID: 'fixture-client', SESSION_SECRET: 'isolated-worker-test-key',
    ACCESS_PURCHASE_URL: 'https://whop.com/scoring-bot/tenteikyokuchi/',
    CLOUD_ROLE_AUTHORITY: { idFromName: value => value, get: () => ({
      fetch: async (url, options) => {
        assert.equal(url, 'https://cloud-role-authority.invalid/check');
        const { accessToken } = JSON.parse(options.body);
        const now = clock.now;
        return Response.json({ status: [...paid].some(subject => accessToken === 'fixture-' + subject) ? 'paid' : 'free',
          checkedAt: now, validUntil: now + 60000, source: 'discord' });
      },
    }) },
  };
  const request = async (route, user, origin = stage) => {
    const headers = {};
    if (user) {
      const now = Math.floor(clock.now / 1000);
      const cookie = await makeSession({ sub: user, accessToken: 'fixture-' + user, exp: now + 1800,
        tokenExp: now + 1800, roleCheckedAt: now, roles: [] }, env.SESSION_SECRET);
      headers.cookie = '__Host-report_gate_session=' + encodeURIComponent(cookie);
    }
    return new Request(origin + route, { headers });
  };
  return { env, request, ownerDb, memberDb, stateDb, revoke: subject => paid.delete(subject) };
}

function productionFixture(t) {
  const fixture = setup(t);
  delete fixture.env.CLOUD_MEMBER_STAGE_ORIGIN;
  delete fixture.env.PUBLIC_BASE_URL;
  fixture.env.CLOUD_MEMBER_AUDIENCE = 'role_only';
  fixture.env.CLOUD_VERSION_METADATA = { id: workerVersion, tag: sourceCommit };
  return {
    ...fixture,
    call: async (route, user, env = fixture.env) => worker.fetch(await fixture.request(route, user, production), env),
    migrate: () => {
      for (const file of ['0002_new_a_member_release_policy.sql', '0004_new_a_member_access_tiers.sql']) {
        fixture.memberDb.db.exec(loadSql('member-migrations/' + file));
      }
    },
    setPolicy(mode, { source = sourceCommit, version = workerVersion, nonce = null, tag = null, freeTag = null } = {}) {
      fixture.memberDb.db.prepare('INSERT INTO new_a_member_release_policy VALUES (1,1,?,?,?,?,?,?)'
        + ' ON CONFLICT(singleton) DO UPDATE SET revision=revision+1, mode=excluded.mode, source_commit=excluded.source_commit,'
        + ' worker_version_id=excluded.worker_version_id, canary_nonce=excluded.canary_nonce,'
        + ' canary_subject_hmac=excluded.canary_subject_hmac, canary_free_subject_hmac=excluded.canary_free_subject_hmac')
        .run(mode, source, version, nonce, tag, freeTag);
    },
  };
}

test('the real app entry point retires notification preferences even for the owner',async t => {
  const f = productionFixture(t);
  f.migrate();
  f.stateDb.db.exec(loadSql('member-migrations/0007_new_a_member_push.sql'));
  f.setPolicy('enabled');
  const env = { ...f.env, CLOUD_MEMBER_AUDIENCE:'tiered' };
  const tags = {};
  for (const user of [owner,allowed,denied]) {
    const settings = await f.call('/weak_early_beta_settings.html',user,env);
    assert.equal(settings.status,200);
    assert.match(settings.headers.get('content-security-policy'), /worker-src 'self';/);
    const html = await settings.text();
    assert.match(html, /data-member-selection="v1"/);
    assert.doesNotMatch(html, /owner-loader\.js/);
    tags[user] = (await f.call(sessionPath,user,env)).headers.get('x-cloud-member-session');
    assert.match(tags[user],/^[a-f0-9]{64}$/);
  }
  const status = async (user, tag, extra = {}) => {
    const request = await f.request(preferences,user,production);
    request.headers.set('x-cloud-member-push','v1');
    if (tag) request.headers.set('x-cloud-member-session',tag);
    for (const [name,value] of Object.entries(extra)) request.headers.set(name,value);
    return worker.fetch(request,env);
  };
  for (const user of [owner,allowed,denied]) {
    assert.equal((await status(user)).status,user === denied ? 403 : 410);
    assert.equal((await status(user,user === owner ? tags[allowed] : tags[owner])).status,403);
    for (const response of [await status(user,tags[user],{'x-cloud-member-selection':'v1'}),
      await status(user,tags[user])]) {
      assert.equal(response.status,410);
      assert.equal(await response.text(),'');
    }
  }
  assert.equal(f.stateDb.db.prepare('select count(*) n from new_a_push_devices').get().n,0);
  assert.equal((await status(undefined,tags[owner])).status,401);
});

test('the standalone push script is scoped to notifications and reports only the test stages', async t => {
  const f = productionFixture(t);
  const env = { ...f.env, CLOUD_MEMBER_AUDIENCE: 'tiered' };
  const route = '/cloud-app/notify-sw.js';
  const response = await f.call(route,undefined,env);
  assert.equal(response.status,200);
  assert.match(response.headers.get('content-type'),/^application\/javascript/);
  assert.equal(response.headers.get('service-worker-allowed'),'/cloud-app/');
  assert.equal(response.headers.get('cache-control'),'no-store');
  assert.equal(response.headers.get('cross-origin-resource-policy'),'same-origin');
  assert.equal(response.headers.get('x-content-type-options'),'nosniff');
  assert.equal(response.headers.has('set-cookie'),false);
  const code = await response.text();
  assert(!code.includes('caches.') && !code.includes('importScripts('));
  for (const user of [owner,allowed,denied]) assert.equal(await (await f.call(route,user,env)).text(),code);
  const head = await worker.fetch(new Request(production + route, {method:'HEAD'}), env);
  assert.equal(head.status,200);
  assert.equal(await head.text(),'');
  assert.equal((await f.call(route + '?bad=1',undefined,env)).status,404);
  assert.equal((await worker.fetch(new Request(production + route,{headers:{origin:'https://other.example'}}),env)).status,403);
  const seen=[], opened=[], shown=[], hooks={};
  let fails=false,offline=false;
  const self = {
    location:new URL(production+route),
    skipWaiting:async()=>{},
    addEventListener:(name,handler)=>{hooks[name]=handler;},
    clients:{openWindow:async href=>opened.push(href)},
    registration:{showNotification:async (title,opts)=>{
      if (fails) throw new Error('fixture permission denied');
      shown.push({title,...opts});
    }},
  };
  runInNewContext(code,{ self, URL, fetch:async (path,init)=>{
    seen.push({path,init,body:JSON.parse(init.body)});
    if (offline) throw new Error('fixture disconnected');
    return new Response(null,{status:204});
  }});
  assert.deepEqual(Object.keys(hooks).sort(),['install','notificationclick','push']);
  async function fire(name,fields) {
    const pending=[];
    hooks[name]({...fields,waitUntil:promise=>pending.push(promise)});
    await Promise.all(pending);
  }
  const push = value => fire('push',{data:{json:()=>value}});
  const tap = notice => fire('notificationclick',{notification:{...notice,close(){}}});
  await fire('install',{});
  const testMessage = {v:1,kind:'test',title:'天底極致 Cloud 2.0',tag:'cloud-member-device-test',
    body:'テスト通知です。タップして受信を確認してください',proof:'a'.repeat(64)};
  const daily = {v:1,kind:'daily',title:testMessage.title,tag:'cloud-daily-2026-12-30',
    body:'12/30（水）\n仮想保有開始候補 1件\n仮想保有終了予定 2件'};
  await fire('push',{data:{json(){ throw new Error('invalid'); }}});
  for (const invalid of [null,{}, {...testMessage,proof:'no'}, {...testMessage,url:'https://other.example'},
    {...testMessage,title:'unexpected'}, {...daily,tag:'cloud-daily-2026-12-31'}, {...daily,body:'link'},
    {...daily,proof:testMessage.proof}, {...daily,body:'12/30（水）\n決算発表予定 0件'}]) await push(invalid);
  assert.equal(shown.length,0);
  assert.equal(seen.length,0);
  await push(testMessage);
  assert.equal(shown[0].title,testMessage.title);
  assert.equal(shown[0].icon,'/cloud-app/cloud-192.png');
  assert.equal(shown[0].body,testMessage.body);
  assert.equal(shown[0].tag,testMessage.tag);
  assert.equal(opened.length,0);
  await tap(shown[0]);
  assert.deepEqual(seen.map(s=>s.body.stage),['received','displayed','clicked']);
  assert.deepEqual(opened,[production+'/weak_early_beta_settings.html#notifications']);
  for (const {path,init,body} of seen) {
    assert.equal(path,'/cloud-app/notify-receipt');
    assert.equal(init.credentials,'omit');
    assert.equal(init.mode,'same-origin');
    assert.equal(init.redirect,'error');
    assert.equal(init.method,'POST');
    assert.equal(init.cache,'no-store');
    assert.equal(init.headers['content-type'],'application/json');
    assert.equal(body.proof,testMessage.proof);
    assert.deepEqual(Object.keys(body).sort(),['proof','stage']);
  }
  await push(daily);
  await tap(shown[1]);
  assert.equal(opened[1],production+documentPath);
  assert.equal(shown[1].data.kind,'daily');
  assert.equal(Object.hasOwn(shown[1].data,'proof'),false);
  assert.equal(seen.length,3);
  fails=true;
  await push(testMessage);
  assert.deepEqual(seen.slice(3).map(s=>s.body.stage),['received','display_failed']);
  assert.equal(shown.length,2);
  fails=false;
  offline=true;
  await push(testMessage);
  await tap(shown[2]);
  assert.equal(shown.length,3);
  assert.equal(opened[2],production+'/weak_early_beta_settings.html#notifications');
  await tap({tag:testMessage.tag,data:{kind:'test',proof:'unrelated'}});
  assert.equal(opened.length,3);
  assert.equal(f.memberDb.reads()+f.ownerDb.reads(),0);
});

test('retired receipt and dispatch routes cannot consume reservations or access storage',async t=>{
  const f = productionFixture(t);
  f.stateDb.db.exec(loadSql('member-migrations/0007_new_a_member_push.sql'));
  const env = {...f.env,CLOUD_MEMBER_AUDIENCE:'tiered'};
  const receipt = '/cloud-app/notify-receipt', dispatch = '/cloud-app/notify-dispatch';
  const post = (route,headers={},context=env,host=production) => worker.fetch(new Request(host+route,{
    method:'POST',headers:{'content-type':'application/json',...headers},
    body:JSON.stringify(route.startsWith(receipt) ? {stage:'clicked',proof:'e'.repeat(64)} : {token:'e'.repeat(64)})
  }),context);
  const same = { origin:production, 'sec-fetch-site':'same-origin' };
  for (const response of [await post(receipt),await post(receipt,{...same,cookie:'irrelevant=1'}),
    await post(receipt,{origin:'https://other.example'}), await post(receipt+'?v=1',same),
    await post(receipt,same,{...env,CLOUD_MEMBER_AUDIENCE:'role_only'}),
    await post(receipt,{origin:stage},setup(t).env,stage),await post(dispatch,{referer:production}),
    await post(dispatch,same),await post(dispatch,{cookie:'irrelevant=1'}),await post(dispatch+'?v=1')]) {
    assert.ok([401,403].includes(response.status),String(response.status));
  }
  assert.equal(f.stateDb.reads(),0);
  for (const response of [await post(receipt,same),await post(dispatch)])
    assert.ok([401,403].includes(response.status));
  assert.equal(f.stateDb.reads(),0);
  assert.equal(f.memberDb.reads(),0);
  assert.equal(f.ownerDb.reads(),0);
  assert.equal(f.stateDb.db.prepare('SELECT count(*) AS n FROM new_a_push_test').get().n,0);
  assert.equal(f.stateDb.db.prepare('SELECT phase FROM new_a_push_gate').get().phase,'off');
});

test('installation resources contain only public artwork and always launch the gated dashboard', async t => {
  const f = productionFixture(t);
  const names = ['cloud-180.png', 'cloud-192.png', 'cloud-512.png', 'cloud-maskable-512.png'];
  const sourceBytes = name => fs.readFileSync(path.join(__dirname,'../weak-early-beta-gate/scripts/cloud-app-icons',name));
  let assets = 0;
  const env = { ...f.env, CLOUD_MEMBER_AUDIENCE:'tiered', ASSETS: {
    fetch: async url => {
      const name = path.basename(url);
      assert(names.includes(name));
      assert.equal(url,'https://assets.local/new-a-assets/report-assets/' + name);
      ++assets;
      return new Response(sourceBytes(name), { headers: { 'content-type':'image/png' } });
    },
  } };
  const manifest = '/cloud-app/app.webmanifest';
  for (const user of [undefined, allowed, denied, owner]) {
    const response = await f.call(manifest, user, env);
    assert.equal(response.status, 200);
    assert.equal(response.headers.get('content-type'),'application/manifest+json; charset=utf-8');
    assert(!response.headers.has('set-cookie') && !response.headers.has('x-cloud-member-session'));
    const data = await response.json();
    assert.deepEqual(Object.keys(data).sort(), ['background_color','display','icons','id','lang','name','scope','short_name','start_url','theme_color']);
    assert.equal(data.name,'天底極致 Cloud 2.0');
    assert.equal(data.start_url,documentPath);
    assert.equal(data.id,documentPath);
    assert.equal(data.display,'standalone');
    assert.deepEqual(data.icons.map(({src,sizes,purpose,type})=>[src,sizes,purpose,type]),[
      ['/cloud-app/cloud-192.png','192x192','any','image/png'],
      ['/cloud-app/cloud-512.png','512x512','any','image/png'],
      ['/cloud-app/cloud-maskable-512.png','512x512','maskable','image/png'],
    ]);
    for (const name of names) {
      const icon = await f.call('/cloud-app/' + name,user,env);
      assert.equal(icon.status,200);
      assert.equal(icon.headers.get('content-type'),'image/png');
      assert.equal(icon.headers.get('x-content-type-options'),'nosniff');
      assert.equal(icon.headers.get('cross-origin-resource-policy'),'same-origin');
      assert(!icon.headers.has('set-cookie'));
      assert.deepEqual(Buffer.from(await icon.arrayBuffer()),sourceBytes(name));
    }
  }
  assert.equal(assets,16);
  assert.equal(f.memberDb.reads(),0);
  assert.equal(f.ownerDb.reads(),0);
  for (const target of [manifest, ...names.map(name => '/cloud-app/' + name)]) {
    const fetch = options => worker.fetch(new Request(production + target,options),env);
    const head = await fetch({method:'HEAD'});
    assert.equal(head.status,200);
    assert.equal(await head.text(),'');
    assert.equal((await fetch({method:'POST'})).status,405);
    assert.equal((await fetch({headers:{origin:'https://example.org'}})).status,403);
    assert.equal((await fetch({headers:{'sec-fetch-site':'cross-site'}})).status,403);
    assert.equal((await f.call(target + '?debug=1',undefined,env)).status,404);
    assert.notEqual((await worker.fetch(new Request('https://example.org' + target),env)).status,200);
    assert.notEqual((await f.call(target,undefined,{...env,CLOUD_MEMBER_VIEW_ENABLED:'false'})).status,200);
  }
  for (const target of ['/cloud-app/cloud-123.png','/cloud-app/cloud-180.png/','/cloud-app/cloud-logo-dark.png',
    '/cloud-app/owner-loader.js','/new-a-assets/report-assets/cloud-180.png',documentPath,
    '/new-a-assets/member-loader.js','/api/cloud/new-a-finite/input/manifest.json']) {
    assert.notEqual((await f.call(target,undefined,env)).status,200,target);
  }
  const mismatch = { ...env, ASSETS:{fetch:async()=>new Response('unexpected HTML')} };
  assert.equal((await f.call('/cloud-app/cloud-180.png',undefined,mismatch)).status,404);
  assert.equal(f.memberDb.reads(),0);
  assert.equal(f.ownerDb.reads(),0);
  const stageEnv = setup(t);
  for (const target of [documentPath,'/weak_early_beta_analytics.html','/weak_early_beta_settings.html']) {
    const frame = await worker.fetch(await stageEnv.request(target,allowed),stageEnv.env);
    assert.equal(frame.status,200);
    assert.match(frame.headers.get('content-security-policy'),/manifest-src 'self';/);
    const markup = await frame.text();
    assert.match(markup, /<link rel="manifest" href="\/cloud-app\/app\.webmanifest">/);
    assert.match(markup, /<link rel="apple-touch-icon" sizes="180x180" href="\/cloud-app\/cloud-180\.png">/);
  }
});

test('the Worker serves assets and shared data to a verified member while keeping owner paths private', async t => {
  const f = setup(t);
  const call = async (route, user) => worker.fetch(await f.request(route, user), f.env);
  assert.equal((await call(documentPath)).status, 302);
  const freeFrame = await call(documentPath, denied);
  assert.equal(freeFrame.status, 200);
  assert.equal(freeFrame.headers.get('x-cloud-member-access'), 'free');
  const purchase = await call('/purchase', denied);
  assert.equal(purchase.status, 302);
  assert.equal(purchase.headers.get('location'), f.env.ACCESS_PURCHASE_URL);
  assert.equal((await call('/api/cloud/new-a-finite/input/manifest.json', allowed)).status, 403);
  assert.equal(f.ownerDb.reads(), 0);
  assert.equal(f.memberDb.reads(), 0);
  assert.match(await (await call(documentPath, allowed)).text(), /data-cloud-mode="member"/);
  assert.equal((await call('/new-a-assets/member-loader.js', allowed)).status, 200);
  assert.equal((await call(preferences, allowed)).status, 200);
  const result = await call(history, allowed);
  assert.equal(result.status, 200, await result.clone().text());
  const json = await result.json();
  assert.deepEqual(json.rows, [{ date: day, symbol: '123A', state: 'WATCHING' }, ended]);
  assert.doesNotMatch(JSON.stringify(json), /source_version|dataset_id|input_header/);
  const free = await call(history, denied);
  assert.equal(free.status, 200);
  assert.deepEqual((await free.json()).rows, [closed]);
  assert.equal((await call(dashboard, denied)).status, 403);
  const premiumDashboard = await call(dashboard, allowed);
  assert.equal(premiumDashboard.status, 200);
  assert.deepEqual((await premiumDashboard.json()).watching, [{ date: day, symbol: '123A', state: 'WATCHING' }]);
  f.ownerDb.db.exec('UPDATE new_a_active_pointer SET revision=2');
  const retained = await call(history, allowed);
  assert.equal(retained.status, 200);
  assert.equal((await retained.json()).generation, json.generation,
    'private owner staging must keep the fully published member generation');
  assert.equal((await call(dashboard, denied)).status, 403, 'staging does not widen Free access');
  assert.equal((await call('/api/cloud/new-a-finite/input/manifest.json', allowed)).status, 403);
});

test('complete Worker accepts each history operating level for both tiers and rejects unrelated or repeated query keys', async t => {
  const f = setup(t);
  const call = async (route,user) => worker.fetch(await f.request(route,user),f.env);
  for (const user of [allowed, denied]) {
    for (const preset of ['defensive', 'medium', 'return_priority']) {
      const response = await call(history + '?page=1&preset=' + preset, user);
      assert.equal(response.status, 200, await response.clone().text());
      assert.deepEqual((await response.json()).rows, user === denied ? [closed]
        : [{date:day,symbol:'123A',state:'WATCHING'},ended]);
    }
    assert.equal((await call(history + '?preset=medium&page=1', user)).status, 200);
    for (const query of ['?page=1&preset=unknown','?page=1&preset=', '?page=1&preset=medium&extra=1',
      '?page=1&page=2','?preset=medium&preset=defensive','?page=1&item=1']) {
      assert.equal((await call(history + query,user)).status,400,query);
    }
    assert.equal((await call(dashboard+'?preset=medium',user)).status,400);
    assert.equal((await call('/api/cloud/new-a-finite/input/manifest.json',user)).status,403);
  }
});

test('Cloud open beta grants only shared views under the full production release', async t => {
  const previous = clock.now;
  t.after(() => { clock.now = previous; });
  clock.now = Date.parse('2026-12-20T20:00:00+09:00');
  const f = productionFixture(t);
  f.migrate();
  const tiered = { ...f.env, CLOUD_MEMBER_AUDIENCE: 'tiered' };
  const missingRole = status => ({ ...tiered, CLOUD_ROLE_AUTHORITY: {
    idFromName: key => key,
    get: () => ({ fetch: async () => Response.json({
      status: 'unavailable', reason: 'discord_role_lookup_' + status, retryAfterSeconds: 5,
    }) }),
  } });
  const guest = missingRole(404);
  const nonce = 'b7'.repeat(32);
  const sign = subject => createHmac('sha256', Buffer.from(nonce, 'hex'))
    .update(JSON.stringify(['new-a-member-rollout-subject-v1', sourceCommit, workerVersion, subject])).digest('hex');
  f.setPolicy('canary', { nonce, tag: sign(allowed), freeTag: sign(denied) });
  assert.equal((await f.call(dashboard, denied, tiered)).status, 403);
  assert.equal((await f.call(sessionPath, denied, tiered)).headers.get('x-cloud-member-access'), 'free');
  assert.equal((await f.call(dashboard, denied, guest)).status, 503);
  assert.equal((await f.call(sessionPath, otherFree, tiered)).status, 403);
  f.setPolicy('enabled');
  assert.equal((await f.call(sessionPath, denied)).status, 403, 'role-only stays closed');
  const stageEnv = { ...tiered, CLOUD_MEMBER_STAGE_ORIGIN: stage, PUBLIC_BASE_URL: stage };
  assert.equal((await worker.fetch(await f.request(dashboard, denied), stageEnv)).status, 403);
  const premium = await f.call(sessionPath, allowed, tiered);
  assert.equal(premium.headers.get('x-cloud-member-access'), 'premium');
  assert.equal(premium.headers.has('x-cloud-campaign-now'), false);
  assert.equal((await f.call(sessionPath, undefined, guest)).status, 401);
  for (const status of [401, 403, 429, 503]) {
    assert.equal((await f.call(dashboard, denied, missingRole(status))).status, 503);
  }
  const now = Math.floor(clock.now / 1000);
  for (const times of [{ exp: now - 1, tokenExp: now + 1800 }, { exp: now + 1800, tokenExp: now - 1 }]) {
    const cookie = await makeSession({ sub: denied, accessToken: 'fixture-' + denied, ...times,
      roleCheckedAt: now, roles: [] }, guest.SESSION_SECRET);
    const req = new Request(production + dashboard, { headers: { cookie: '__Host-report_gate_session=' + encodeURIComponent(cookie) } });
    assert.equal((await worker.fetch(req, guest)).status, 401);
  }
  const paidData = await (await f.call(dashboard, allowed, tiered)).json();
  assert.equal(paidData.today.length, 1);
  const tags = [];
  for (const env of [tiered, guest]) {
    const session = await f.call(sessionPath, denied, env);
    assert.equal(session.status, 204);
    const tag = session.headers.get('x-cloud-member-session');
    tags.push(tag);
    assert.equal(session.headers.get('x-cloud-member-access'), 'premium');
    assert.equal(session.headers.get('x-cloud-campaign-view-only'), env === guest ? 'true' : null);
    assert.equal((await f.call(documentPath, denied, env)).status, 200);
    const data = await (await f.call(dashboard, denied, env)).json();
    assert.notEqual(data.generation, paidData.generation, 'generation remains account-bound');
    assert.deepEqual(data, { ...paidData, generation: data.generation });
    for (const path of [ownerManifest, '/api/cloud/new-a-finite/notification-preferences', '/api/cloud/new-a-view/personal.json']) {
      assert.equal((await f.call(path, denied, env)).status, 403, path);
    }
    const request = await f.request(preferences, denied, production);
    request.headers.set('x-cloud-member-session', tag);
    const result = await worker.fetch(request, env);
    if (env === guest) {
      assert.equal(result.status, 403);
      assert.deepEqual(await result.json(), { error: 'campaign_view_only' });
      assert.equal((await worker.fetch(new Request(request, { method: 'PUT' }), env)).status, 403);
    } else {
      assert.equal(result.status, 200);
      const state = await result.json();
      const body = JSON.stringify({ expected_revision: state.revision, save_binding: state.save_binding,
        preferences: { ...state.preferences, base_shares: 200 }, view_preferences: state.view_preferences });
      request.headers.set('origin', production);
      request.headers.set('content-type', 'application/json');
      assert.equal((await worker.fetch(new Request(request, { method: 'PUT', body }), env)).status, 400);
    }
  }
  assert.notEqual(tags[0], tags[1]);
  f.setPolicy('off');
  assert.equal((await f.call(sessionPath, denied, tiered)).status, 403);
  assert.equal((await f.call(sessionPath, denied, guest)).status, 403);
  f.setPolicy('enabled');
  clock.now = Date.parse('2027-01-20T00:00:00+09:00');
  for (const path of ['/', documentPath, '/weak_early_beta_analytics.html', '/weak_early_beta_settings.html']) {
    const blocked = await f.call(path, denied, guest);
    assert.equal(blocked.status, 403);
    assert.equal(blocked.headers.has('x-cloud-member-session'), false);
    assert.equal(blocked.headers.has('x-cloud-member-access'), false);
    assert.match(blocked.headers.get('cache-control'), /no-store/);
    const guide = (await blocked.text()).replaceAll('<wbr>', '');
    assert.match(guide, /オープンβテストは終了しました/);
    assert.match(guide, /天底極致サーバーの参加者が無料で見られるのは過去の成績と決済済みの取引履歴のみ/);
    assert.match(guide, /仮想保有はプレミアム会員限定/);
    assert.match(guide, /参加済みの方は再読み込み/);
    assert.match(guide, /<details><summary>購入済みの方へ<\/summary>/);
    assert.match(guide, /href="https:\/\/whop\.com\/scoring-bot\/exp_OLR9SbHutHXoVd\/app\/"/);
    assert.match(guide, /Cloudと同じDiscordアカウント.*Claim Access.*Add Account/);
    assert.doesNotMatch(guide, /Discordに無料で参加|参加後にCloudを開く|Premium限定|プレミアム限定/);
    assert.match(guide, /href="https:\/\/discord\.gg\/PX3cCQTxAz"/);
    assert.match(guide, /href="\/purchase"/);
    assert.doesNotMatch(guide, /member-loader|<script|AUDITED_REPORT_FIXTURE/);
  }
  const session = await f.call(sessionPath, denied, guest);
  assert.equal(session.status, 503);
  assert.equal(session.headers.get('x-cloud-campaign-ended'), 'true');
  assert.equal(session.headers.has('x-cloud-member-session'), false);
  for (const status of [401, 403, 429, 503]) {
    const error = await f.call(documentPath, denied, missingRole(status));
    assert.equal(error.status, 503);
    assert.doesNotMatch(await error.text(), /discord\.gg|purchase/);
  }
  assert.equal((await f.call(history, denied, guest)).status, 503);
  assert.equal((await f.call(dashboard, denied, tiered)).status, 403);
  assert.equal((await f.call(dashboard, denied, guest)).status, 503);
  assert.equal((await f.call(dashboard, allowed, tiered)).status, 200);
  const restored = await (await f.call(history, denied, tiered)).json();
  assert.deepEqual(restored.rows, [closed]);
});

test('an authenticated Free member can save only their display settings in the tiered Worker', async t => {
  const f = productionFixture(t);
  f.migrate();
  f.setPolicy('enabled');
  const page = '/weak_early_beta_settings.html';
  const asset = '/new-a-assets/member-settings.js';
  for (const path of [page, asset, preferences]) {
    assert.equal((await f.call(path, denied)).status, 403, path);
  }
  const tiered = { ...f.env, CLOUD_MEMBER_AUDIENCE: 'tiered' };
  for (const path of [page, asset]) {
    const response = await f.call(path, denied, tiered);
    assert.equal(response.status, 200, path);
    assert.equal(response.headers.get('x-cloud-member-access'), 'free');
    assert.equal(response.headers.get('cache-control'), 'private, no-store');
  }
  assert.equal((await f.call(preferences, undefined, tiered)).status, 401);
  assert.deepEqual(await (await f.call(preferences, denied, tiered)).json(), { error: 'member_session_required' });

  const sessionTag = async user => (await f.call(sessionPath, user, tiered)).headers.get('x-cloud-member-session');
  const [tag, otherTag, premiumTag] = await Promise.all([denied, otherFree, allowed].map(sessionTag));
  const settings = async (user, token, body) => {
    const request = await f.request(preferences, user, production);
    request.headers.set('x-cloud-member-session', token);
    if (body === undefined) return worker.fetch(request, tiered);
    request.headers.set('origin', production);
    request.headers.set('content-type', 'application/json');
    return worker.fetch(new Request(request, { method: 'PUT', body: JSON.stringify(body) }), tiered);
  };
  assert.equal((await settings(denied, premiumTag)).status, 403);
  assert.equal((await settings(denied, otherTag)).status, 403);
  const start = await (await settings(denied, tag)).json();
  const other = await (await settings(otherFree, otherTag)).json();
  const edit = {
    expected_revision: start.revision, save_binding: start.save_binding, preferences: start.preferences,
    view_preferences: { ...start.view_preferences, theme: 'light', font_size: 'large', page_size: 50 },
  };
  assert.equal((await settings(otherFree, otherTag, edit)).status, 409);
  assert.equal((await settings(denied, tag, { ...edit, preferences: { ...edit.preferences, base_shares: 200 } })).status, 400);
  const response = await settings(denied, tag, edit);
  assert.equal(response.status, 200);
  const saved = await response.json();
  assert.equal(saved.revision, start.revision + 1);
  assert.deepEqual(saved.view_preferences, edit.view_preferences);
  assert.deepEqual(saved.preferences, start.preferences);
  assert.deepEqual(await (await settings(denied, tag)).json(), saved);
  let current = saved;
  for (const font_size of ['x-small', 'small', 'standard', 'large', 'x-large', 'invalid']) {
    const update = {
      expected_revision: current.revision, save_binding: current.save_binding, preferences: current.preferences,
      view_preferences: { ...current.view_preferences, font_size },
    };
    const result = await settings(denied, tag, update);
    assert.equal(result.status, font_size === 'invalid' ? 400 : 200);
    if (result.ok) {
      current = await result.json();
      assert.equal(current.revision, update.expected_revision + 1);
      assert.deepEqual(current.view_preferences, update.view_preferences);
    }
    assert.deepEqual(await (await settings(denied, tag)).json(), current);
  }
  assert.deepEqual(await (await settings(otherFree, otherTag)).json(), other);
  assert.equal((await f.call(dashboard, denied, tiered)).status, 403);
  assert.equal((await f.call('/api/cloud/new-a-finite/input/manifest.json', denied, tiered)).status, 403);
});

test('Fundamentals requires the fresh Premium session and the exact visible history generation', async t => {
  const f = setup(t, { report: reportFixture });
  const call = async (route, user, headers = {}) => {
    const request = await f.request(route, user);
    for (const [key, value] of Object.entries(headers)) request.headers.set(key, value);
    return worker.fetch(request, f.env);
  };
  const route = fundamental + '?item=1.' + reportFixture.date + '.0010';
  const start = f.memberDb.reads();
  assert.equal((await call(route)).status, 401);
  assert.equal((await call(route, denied)).status, 403);
  assert.equal((await call(route, allowed)).status, 403);
  assert.equal(f.memberDb.reads(), start);
  const session = await call(sessionPath, allowed);
  assert.equal(session.status, 204);
  const memberSession = session.headers.get('x-cloud-member-session');
  assert.match(memberSession, /^[0-9a-f]{64}$/);
  const sameSession = { 'x-cloud-member-session': memberSession };
  const premium = await (await call(history, allowed, sameSession)).json();
  assert.deepEqual(premium.rows, [{ date: day, symbol: '123A', state: 'WATCHING' }, { ...ended, has_fundamental: true }]);
  assert.doesNotMatch(JSON.stringify(premium), /AUDITED_REPORT_FIXTURE|fundamental_sha256|company_name/);
  assert.deepEqual((await (await call(history, denied)).json()).rows, [closed]);
  assert.equal((await call(route, allowed, sameSession)).status, 403);
  const scoped = { ...sameSession, 'x-cloud-generation': premium.generation };
  assert.equal((await call(route, otherAllowed, scoped)).status, 403);
  assert.equal((await call(route, allowed, { ...scoped, 'x-cloud-generation': 'stale' })).status, 409);
  assert.equal((await call(route.replace('1.', '2.'), allowed, scoped)).status, 404);
  assert.equal((await call(route.replace(reportFixture.date, '2026-02-31'), allowed, scoped)).status, 400);
  const answer = await call(route, allowed, scoped);
  assert.equal(answer.status, 200);
  assert.match(answer.headers.get('cache-control'), /no-store/);
  assert.deepEqual(await answer.json(), { as_of: day, generation: premium.generation, ...reportFixture });
  f.revoke(allowed);
  assert.equal((await call(route, allowed, scoped)).status, 403);
});

test('Fundamentals rejects legacy, replaced and altered member projection bytes', async t => {
  const legacy = setup(t);
  const f = setup(t, { report: reportFixture });
  async function fetchAt(fixture, route, headers = {}) {
    const req = await fixture.request(route, allowed);
    for (const [name, value] of Object.entries(headers)) req.headers.set(name, value);
    return worker.fetch(req, fixture.env);
  }
  async function scope(fixture) {
    const session = await fetchAt(fixture, sessionPath);
    const list = await (await fetchAt(fixture, history)).json();
    return { 'x-cloud-member-session': session.headers.get('x-cloud-member-session'), 'x-cloud-generation': list.generation };
  }
  const route = fundamental + '?item=1.' + reportFixture.date + '.0010';
  const legacyReply = await fetchAt(legacy, route, await scope(legacy));
  assert.equal(legacyReply.status, 404);
  const scoped = await scope(f);
  f.memberDb.db.prepare('UPDATE private_projection_fundamental SET json=json || ?').run(' ');
  assert.equal((await fetchAt(f, route, scoped)).status, 503);
  f.ownerDb.db.exec('UPDATE new_a_active_pointer SET revision=2');
  assert.equal((await fetchAt(f, route, scoped)).status, 503,
    'corrupt published report bytes remain rejected while the private owner advances');
});

test('disabled member view or missing or shared D1 bindings cannot open the protected member route', async t => {
  const f = setup(t);
  const request = () => f.request(documentPath, allowed);
  assert.equal((await worker.fetch(await request(), { ...f.env, CLOUD_MEMBER_VIEW_ENABLED: 'false' })).status, 403);
  assert.equal((await worker.fetch(await request(), { ...f.env, CLOUD_MEMBER_DB: undefined })).status, 503);
  assert.equal((await worker.fetch(await request(), { ...f.env, CLOUD_MEMBER_DB: f.env.CLOUD_DB })).status, 503);
  assert.equal(f.ownerDb.reads(), 0);
  assert.equal(f.memberDb.reads(), 0);
});

test('normal origin preserves the existing owner response and requires a matching release row', async t => {
  const f = productionFixture(t);
  assert.deepEqual(await (await f.call('/api/cloud/new-a-finite/access', owner)).json(), { authorized: true, strategy: 'A_BASE' });
  assert.equal(f.memberDb.reads(), 0);
  const noTable = await f.call(documentPath, allowed);
  assert.equal(noTable.status, 403);
  assert.equal(noTable.headers.get('x-cloud-private'), 'true');
  f.migrate();
  assert.equal((await f.call(history, allowed)).status, 403);
  f.setPolicy('off');
  assert.equal((await f.call(documentPath, allowed)).status, 403);
  f.setPolicy('enabled', { source: 'c'.repeat(40) });
  assert.equal((await f.call(history, allowed)).status, 403);
  f.setPolicy('enabled', { version: '00000000-0000-4000-8000-000000000000' });
  assert.equal((await f.call('/new-a-assets/member-loader.js', allowed)).status, 403);
  f.setPolicy('enabled');
  const badMetadata = { ...f.env, CLOUD_VERSION_METADATA: { id: workerVersion, tag: 'c'.repeat(40) } };
  assert.equal((await f.call(history, allowed, badMetadata)).status, 403);
  assert.equal((await f.call(history, allowed, { ...f.env, CLOUD_VERSION_METADATA: undefined })).status, 403);
  assert.equal((await f.call(documentPath, allowed)).status, 200);
  assert.equal((await f.call(history, allowed)).status, 200);
  assert.equal((await f.call(dashboard, allowed)).status, 200);
  for (const route of [documentPath, history, dashboard, '/api/cloud/new-a-view/session',
    '/api/cloud/new-a-view/preferences', '/new-a-assets/member-loader.js']) {
    const deniedResponse = await f.call(route, denied);
    assert.equal(deniedResponse.status, 403);
    assert.equal(deniedResponse.headers.get('x-cloud-member-access'), null);
    assert.equal(deniedResponse.headers.get('x-cloud-member-session'), null);
    if (route === documentPath) {
      assert.match(deniedResponse.headers.get('content-type'), /text\/html/);
      assert.match(deniedResponse.headers.get('cache-control'), /no-store/);
      const html = await deniedResponse.text();
      assert.match(html, /href="\/purchase">Premiumアクセス権を購入する/);
      assert.doesNotMatch(html, /123A|0010|0020|data-cloud-mode|<script/);
    } else assert.deepEqual(await deniedResponse.json(), { error: 'role_required' });
  }
  for (const audience of [undefined, 'unknown']) {
    const invalid = { ...f.env, CLOUD_MEMBER_AUDIENCE: audience };
    assert.equal((await f.call(history, allowed, invalid)).status, 403);
    assert.deepEqual(await (await f.call('/api/cloud/new-a-finite/access', owner, invalid)).json(),
      { authorized: true, strategy: 'A_BASE' });
  }
  assert.equal((await f.call('/api/cloud/new-a-view/release', allowed)).status, 403);
  assert.equal((await f.call('/api/cloud/new-a-finite/input/manifest.json', allowed)).status, 403);
  assert.equal((await f.call(history)).status, 401);
});

test('the shared URLs use the Premium display for the owner and keep the raw-data boundary', async t => {
  const f = productionFixture(t);
  f.migrate();
  f.setPolicy('off');
  const ownerDoc = await f.call(documentPath, owner);
  assert.equal(ownerDoc.status, 200);
  assert.equal(ownerDoc.headers.get('cache-control'), 'private, no-store');
  const html = await ownerDoc.text();
  assert.match(html, /data-cloud-mode="member"/);
  assert.doesNotMatch(html, /owner-loader\.js|new-a-owner-access-check|new-a-history-jump/);
  assert.equal((await f.call('/new-a-assets/member-loader.js', owner)).status, 200);
  assert.equal((await f.call(sessionPath, owner)).status, 204);
  assert.equal((await f.call(history, owner)).status, 200);
  assert.equal((await f.call(history, allowed)).status, 403);
  assert.equal((await f.call(dashboard, denied)).status, 403);
  assert.deepEqual(await (await f.call('/api/cloud/new-a-finite/access', owner)).json(), { authorized: true, strategy: 'A_BASE' });
  assert.equal((await f.call('/api/cloud/new-a-finite/input/manifest.json', allowed)).status, 403);

  f.setPolicy('enabled');
  for (const route of ['/', '/report', '/index.html', documentPath,
    '/weak_early_beta_analytics.html', '/weak_early_beta_settings.html']) {
    const [ownerPage, memberPage] = await Promise.all([f.call(route, owner), f.call(route, allowed)]);
    assert.equal(ownerPage.status, 200, route);
    assert.equal(memberPage.status, 200, route);
    const memberHtml = await memberPage.text();
    assert.match(memberHtml, /member-loader\.js/);
    assert.doesNotMatch(memberHtml, /owner-loader\.js|new-a-owner-access-check|検出履歴へ/);
    assert.equal(await ownerPage.text(), memberHtml, route);
  }
  for (const route of [dashboard, history, '/api/cloud/new-a-view/analytics.json']) {
    const [ownerData, memberData] = await Promise.all([f.call(route, owner), f.call(route, allowed)]);
    assert.equal(ownerData.status, 200, route);
    assert.equal(memberData.status, 200, route);
    // Generation signatures are scoped to each logged-in account.
    const { generation: ownerGeneration, ...ownerProjection } = await ownerData.json();
    const { generation: memberGeneration, ...memberProjection } = await memberData.json();
    if (ownerGeneration !== undefined || memberGeneration !== undefined)
      assert.notEqual(ownerGeneration, memberGeneration, route);
    assert.deepEqual(ownerProjection, memberProjection, route);
  }
  for (const [route, destination] of [
    ['/research-a', documentPath],
    ['/weak_early_beta_latest_free.html', documentPath],
    ['/weak_early_beta_guide.html', documentPath],
    ['/weak_early_beta_analytics_free.html', '/weak_early_beta_analytics.html'],
  ]) {
    const redirected = await f.call(route, owner);
    assert.equal(redirected.status, 302, route);
    assert.equal(redirected.headers.get('location'), destination);
  }
  const disabled = await f.call(documentPath, owner, { ...f.env, CLOUD_MEMBER_VIEW_ENABLED: 'false' });
  assert.equal(disabled.status, 403);
  assert.doesNotMatch(await disabled.text(), /owner-loader\.js/);
  assert.equal((await f.call('/research-a', allowed)).status, 403);

  f.revoke(owner);
  for (const route of [documentPath, history, dashboard, sessionPath, '/api/cloud/new-a-finite/access']) {
    const result = await f.call(route, owner);
    assert.equal(result.status, 403);
    assert.equal(result.headers.get('x-cloud-member-session'), null);
  }
  assert.equal((await f.call(documentPath)).status, 302);
});

test('missing or aliased state storage cannot read or update historical member rows', async t => {
  const f = productionFixture(t);
  f.migrate();
  f.setPolicy('enabled');
  const valid = await (await f.call(preferences, owner)).json();
  const request = await f.request(preferences, owner, production);
  const body = JSON.stringify({ expected_revision:0, save_binding:valid.save_binding,
    preferences:valid.preferences, view_preferences:valid.view_preferences });
  const headers = new Headers(request.headers);
  headers.set('origin', production);
  headers.set('content-type', 'application/json');
  for (const binding of [undefined, f.env.CLOUD_DB, f.env.CLOUD_MEMBER_DB,
    { ...f.env.CLOUD_MEMBER_DB }, { ...f.env.CLOUD_DB }]) {
    const env = { ...f.env, CLOUD_MEMBER_STATE_DB: binding };
    assert.equal((await f.call(preferences, owner, env)).status, 503);
    const put = new Request(request.url, { method:'PUT', headers, body });
    assert.equal((await worker.fetch(put, env)).status, 503);
    assert.equal((await f.call(sessionPath, owner, env)).status, 204);
  }
  for (const db of [f.memberDb.db, f.stateDb.db]) {
    assert.equal(db.prepare('SELECT count(*) AS n FROM new_a_member_settings').get().n, 0);
  }
});

test('personal results require the dedicated settings and the published generation', async t => {
  const f = productionFixture(t);
  f.migrate();
  f.setPolicy('enabled');
  const scope = digest(JSON.stringify(['new-a-member-storage-v1', owner]));
  const source = JSON.parse(f.memberDb.db.prepare('SELECT identity FROM private_projection_ready').get().identity);
  const seed = (db, profit) => {
    db.prepare('INSERT INTO new_a_member_settings VALUES (?,1,?,?,?)')
      .run(scope, JSON.stringify({ cost_percent:0 }), '{}', dateTime);
    const metrics = { max_drawdown_pct:-2, net_profit:profit, trade_count:2, win_rate_pct:50 };
    db.prepare('INSERT INTO new_a_member_results VALUES (?,1,?,?,?,?,?)').run(scope,
      source.dataset_id, source.revision, source.as_of, source.source_version, JSON.stringify(metrics));
  };
  const get = async () => {
    const response = await f.call('/api/cloud/new-a-view/personal.json', owner);
    assert.equal(response.status, 200);
    return (await response.json()).metrics;
  };
  seed(f.memberDb.db, 10);
  assert.equal(await get(), null);
  seed(f.stateDb.db, 20);
  assert.equal((await get()).net_profit, 20);
  f.stateDb.db.exec('UPDATE new_a_member_results SET dataset_revision=dataset_revision+1');
  assert.equal(await get(), null);
});

test('owner settings in the shared frame affect only the verified owner member account', async t => {
  const f = productionFixture(t);
  f.migrate();
  f.setPolicy('enabled');
  const rawPointer = f.ownerDb.db.prepare('SELECT * FROM new_a_active_pointer').get();
  const ownerReads = f.ownerDb.reads();
  const initial = await (await f.call(preferences, owner)).json();
  const other = await (await f.call(preferences, allowed)).json();
  assert.equal(initial.revision, 0);
  assert.notEqual(initial.save_binding, other.save_binding);
  const session = await f.call(sessionPath, owner);
  const request = await f.request(preferences, owner, production);
  const headers = new Headers(request.headers);
  headers.set('origin', production);
  headers.set('content-type', 'application/json');
  headers.set('x-cloud-member-session', session.headers.get('x-cloud-member-session'));
  const save = saveBinding => worker.fetch(new Request(request.url, {
    method: 'PUT', headers,
    body: JSON.stringify({
      expected_revision: initial.revision, save_binding: saveBinding,
      preferences: initial.preferences, view_preferences: { ...initial.view_preferences, theme: 'light' },
    }),
  }), f.env);
  assert.equal((await save(other.save_binding)).status, 409);
  const saved = await save(initial.save_binding);
  assert.equal(saved.status, 200, await saved.clone().text());
  assert.equal((await saved.json()).view_preferences.theme, 'light');
  assert.equal((await (await f.call(preferences, owner)).json()).revision, 1);
  assert.deepEqual(await (await f.call(preferences, allowed)).json(), other);
  assert.equal(f.stateDb.db.prepare('SELECT count(*) AS n FROM new_a_member_settings').get().n, 1);
  assert.equal(f.memberDb.db.prepare('SELECT count(*) AS n FROM new_a_member_settings').get().n, 0);
  assert.deepEqual(f.ownerDb.db.prepare('SELECT * FROM new_a_active_pointer').get(), rawPointer);
  assert.equal(f.ownerDb.reads(), ownerReads);
});

test('the exact canary proof narrows the normal role and is removed immediately for later requests', async t => {
  const f = productionFixture(t);
  f.migrate();
  const nonce = 'b7'.repeat(32);
  const sign = (subject, version = workerVersion) => createHmac('sha256', Buffer.from(nonce, 'hex'))
    .update(JSON.stringify(['new-a-member-rollout-subject-v1', sourceCommit, version, subject])).digest('hex');
  f.setPolicy('canary', { nonce, tag: sign(allowed), freeTag: sign(denied) });
  const response = await f.call(documentPath, allowed);
  assert.equal(response.status, 200);
  const body = await response.text();
  assert.match(body, /data-cloud-mode="member"/);
  for (const value of [nonce, sign(allowed), allowed]) {
    assert.ok(!body.includes(value));
    assert.ok(!JSON.stringify([...response.headers]).includes(value));
  }
  const session = '/api/cloud/new-a-view/session';
  assert.equal((await f.call(session, allowed)).status, 204);
  assert.equal((await f.call(history, denied)).status, 403);
  assert.equal((await f.call(dashboard, denied)).status, 403);
  assert.equal((await f.call(history, otherFree)).status, 403);
  assert.equal((await f.call(session, otherAllowed)).status, 403);
  f.setPolicy('canary', { nonce, tag: sign(denied) });
  assert.equal((await f.call(history, denied)).status, 403);
  f.setPolicy('canary', { nonce, tag: sign(allowed, '00000000-0000-4000-8000-000000000000'), freeTag: sign(denied) });
  assert.equal((await f.call(history, allowed)).status, 403);
  f.setPolicy('enabled');
  assert.equal((await f.call(history, otherAllowed)).status, 200);
  f.setPolicy('off');
  assert.equal((await f.call(session, allowed)).status, 403);
  assert.equal((await f.call(history, otherAllowed)).status, 403);
});

test('production cannot select the isolated stage with request or environment origin hints', async t => {
  const f = productionFixture(t);
  const stageRequest = await f.request(documentPath, allowed, stage);
  assert.equal((await worker.fetch(stageRequest, f.env)).status, 403);
  const request = await f.request(documentPath, allowed, production);
  request.headers.set('x-forwarded-host', new URL(stage).host);
  assert.equal((await worker.fetch(request, f.env)).status, 403);
  const unsafeStageEnv = { ...f.env, CLOUD_MEMBER_STAGE_ORIGIN: production, PUBLIC_BASE_URL: production };
  assert.equal((await worker.fetch(request, unsafeStageEnv)).status, 403);
  const stageEnv = { ...f.env, CLOUD_MEMBER_STAGE_ORIGIN: stage, PUBLIC_BASE_URL: stage };
  assert.equal((await worker.fetch(request, stageEnv)).status, 403);
});

test('the private migration has no default grant and rejects malformed policy rows', t => {
  const f = productionFixture(t);
  f.migrate();
  assert.equal(f.memberDb.db.prepare('SELECT count(*) AS count FROM new_a_member_release_policy').get().count, 0);
  assert.throws(() => f.setPolicy('enabled', { nonce: 'b7'.repeat(32) }), /CHECK constraint/);
  assert.throws(() => f.setPolicy('canary', { nonce: 'b7'.repeat(32) }), /CHECK constraint/);
  assert.throws(() => f.setPolicy('canary', { nonce: 'b7'.repeat(32), tag: 'F'.repeat(64) }), /CHECK constraint/);
  assert.throws(() => f.setPolicy('enabled', { version: '87654321-b321-4321-áaaa-123456789abc' }), /CHECK constraint/);
});

const ownerManifest = '/api/cloud/new-a-finite/input/manifest.json';
const observationBuild = workerModules.load('operational-build.generated').operationalBuild;

function observationFixture(t) {
  const f = setup(t);
  const tasks = [];
  const now = clock.now;
  const windowId = 'ab'.repeat(32);
  const key = '51'.repeat(32);
  const subjects = [allowed, denied];
  f.env.CLOUD_VERSION_METADATA = { id: workerVersion, tag: sourceCommit, timestamp: new Date(now - 120_000).toISOString() };
  for (const file of ['0002_new_a_member_release_policy.sql', '0003_new_a_member_response_observations.sql',
    '0004_new_a_member_access_tiers.sql', '0006_new_a_role_only_response_observations.sql']) {
    f.memberDb.db.exec(loadSql('member-migrations/' + file));
  }
  function tag(subject) {
    const target = ['new-a-member-observation-subject-v1', windowId, stage, sourceCommit,
      observationBuild.build_input_sha256, workerVersion, subject];
    return createHmac('sha256', Buffer.from(key, 'hex')).update(JSON.stringify(target)).digest('hex');
  }
  function open({ origin = stage, source = sourceCommit, build = observationBuild.build_input_sha256, id = workerVersion,
    opens = now - 1_000, closes = now + 60_000 } = {}) {
    f.memberDb.db.exec('DELETE FROM new_a_member_observation_window_v1');
    f.memberDb.db.prepare('INSERT INTO new_a_member_observation_window_v1 VALUES (1,?,?,?,?,?,?,?,?,?,?)')
      .run(windowId, origin, source, build, id, opens, closes, key, tag(allowed), tag(denied));
  }
  async function call(route, user, { env = f.env, headers = {} } = {}) {
    const request = await f.request(route, user);
    for (const [name, value] of Object.entries(headers)) request.headers.set(name, value);
    const response = await worker.fetch(request, env, { waitUntil: task => tasks.push(task) });
    await Promise.all(tasks.splice(0));
    return response;
  }
  const rows = (table = 'new_a_member_response_observation_v2') =>
    f.memberDb.db.prepare('SELECT * FROM ' + table + ' ORDER BY subject_hmac,route').all();
  return { ...f, key, subjects, tag, open, call, rows, windowId };
}

test('exact signed nonowner responses record both free and premium routes', async t => {
  const f = observationFixture(t);
  f.open();
  for (const user of f.subjects) {
    for (const route of [documentPath, history, dashboard, ownerManifest]) {
      const response = await f.call(route, user);
      const status = route === ownerManifest || (route === dashboard && user === denied) ? 403 : 200;
      assert.equal(response.status, status);
      for (const hidden of [f.key, user, f.tag(user)]) {
        assert.ok(!JSON.stringify([...response.headers]).includes(hidden));
        assert.ok(!(await response.clone().text()).includes(hidden));
      }
    }
  }
  const recorded = f.rows();
  assert.equal(recorded.length, 8);
  for (const row of recorded) {
    assert.equal(row.origin, stage);
    assert.equal(row.source_commit, sourceCommit);
    assert.equal(row.build_input_sha256, observationBuild.build_input_sha256);
    assert.equal(row.worker_version_id, workerVersion);
    assert.equal(row.window_id, f.windowId);
    assert.ok(Number.isSafeInteger(row.observed_at_ms));
    const actualRole = row.subject_hmac === f.tag(allowed) ? 'allowed' : row.subject_hmac === f.tag(denied) ? 'denied' : '';
    assert.ok(actualRole);
    assert.equal(row.role_result, row.route === ownerManifest ? 'not_checked' : actualRole);
    assert.equal(row.status, row.route === ownerManifest || (row.route === dashboard && actualRole === 'denied') ? 403 : 200);
    for (const hidden of [f.key, ...f.subjects]) assert.ok(!JSON.stringify(row).includes(hidden));
  }
  await f.call(documentPath, allowed);
  assert.deepEqual(f.rows(), recorded);
});

test('the role-only stage observes that roleless accounts receive no document or data', async t => {
  const f = observationFixture(t);
  f.env.CLOUD_MEMBER_AUDIENCE = 'role_only';
  f.open();

  for (const user of f.subjects) {
    for (const route of [documentPath, history, dashboard, ownerManifest]) {
      const result = await f.call(route, user);
      assert.equal(result.status, user === denied || route === ownerManifest ? 403 : 200);
      if (user === denied && route !== ownerManifest) {
        if (route === documentPath) assert.match(await result.text(), /href="\/purchase"/);
        else assert.deepEqual(await result.json(), { error: 'role_required' });
      }
    }
  }

  assert.deepEqual(f.rows(), []);
  const rows = f.rows('new_a_member_response_observation_v3');
  assert.equal(rows.length, 8);
  const denials = rows.filter(row => row.subject_hmac === f.tag(denied));
  assert.equal(denials.length, 4);
  assert.ok(denials.every(row => row.status === 403));
  assert.ok(denials.every(row => row.role_result === (row.route === ownerManifest ? 'not_checked' : 'denied')));
});

test('feeds no observation for unrelated actor, expired or mismatched window, or spoofed request', async t => {
  const f = observationFixture(t);
  assert.equal((await f.call(documentPath, allowed)).status, 200);
  assert.equal(f.rows().length, 0);
  for (const override of [{ origin: production }, { id: '11111111-1111-4111-8111-111111111111' },
    { build: 'c'.repeat(64) }, { source: 'd'.repeat(40) }, { opens: clock.now - 10_000, closes: clock.now - 1 }]) {
    f.open(override);
    assert.equal((await f.call(documentPath, allowed)).status, 200);
    assert.equal(f.rows().length, 0);
  }
  f.open();
  assert.equal((await f.call(documentPath, otherAllowed)).status, 200);
  assert.equal((await f.call(documentPath)).status, 302);
  assert.equal((await f.call(history + '?page=1', allowed)).status, 200);
  assert.equal((await f.call(documentPath, allowed, { headers: { 'x-forwarded-host': new URL(stage).host } })).status, 200);
  assert.equal((await f.call(history, allowed, { env: { ...f.env, CLOUD_VERSION_METADATA: {
    ...f.env.CLOUD_VERSION_METADATA, tag: 'e'.repeat(40),
  } } })).status, 200);
  assert.equal(f.rows().length, 0);
});

test('worker never counts Discord lookup failure or an observation revoked before storage', async t => {
  const f = observationFixture(t);
  f.open();
  const unavailable = { ...f.env, CLOUD_ROLE_AUTHORITY: { ...f.env.CLOUD_ROLE_AUTHORITY,
    get: () => ({ fetch: async () => Response.json({ status: 'unavailable', reason: 'discord_role_lookup_503' }) }),
  } };
  assert.equal((await f.call(documentPath, denied, { env: unavailable })).status, 503);
  const db = f.memberDb.binding;
  const revoked = { ...f.env, CLOUD_MEMBER_DB: { withSession(constraint) {
    const session = db.withSession(constraint);
    return { prepare(sql) {
      if (sql.startsWith('INSERT INTO new_a_member_response_observation_v2')) {
        f.memberDb.db.exec('DELETE FROM new_a_member_observation_window_v1');
      }
      return session.prepare(sql);
    } };
  } } };
  assert.equal((await f.call(documentPath, allowed, { env: revoked })).status, 200);
  assert.equal(f.rows().length, 0);
});

test('planned settlement uses Tokyo cash-market sessions with the entry session counted first', () => {
  const { plannedHoldingExit } = workerModules.load('new-a-market-calendar');
  for (const [entry, sessions, expected] of [
    ['2026-11-20', 5, '2026-11-27'], ['2026-11-20', 8, '2026-12-02'],
    ['2026-12-29', 5, '2027-01-06'], ['2026-12-29', 8, '2027-01-12'],
    ['2026-12-30', 8, '2027-01-13'],
  ]) assert.equal(plannedHoldingExit(entry, entry, sessions), expected, entry);
  for (const [entry, asOf, sessions] of [
    ['2026-02-30', '2026-03-02', 5],
    ['2026-11-21', '2026-11-24', 5],
    ['2026-11-23', '2026-11-24', 5],
    ['2026-11-20\n', '2026-11-20', 5],
    ['2026-11-20', '2026-11-23', 5],
    ['2026-11-20', '2026-11-19', 5],
    ['2026-11-20', '2026-11-27', 5],
    ['2027-12-30', '2027-12-30', 5],
    ['2026-11-20', '2026-11-20', 0],
  ]) assert.equal(plannedHoldingExit(entry, asOf, sessions), null);
});

test('reference views require tier-bound sessions and Free receives only aggregate analytics from verified chunks', async t => {
  const f = productionFixture(t);
  f.migrate();
  f.setPolicy('enabled');
  const storage = f.memberDb.db;
  const source = JSON.parse(storage.prepare('SELECT identity FROM private_projection_ready').get().identity);
  const schema = 'NEW_A_MEMBER_REFERENCE_V2';
  const identity = JSON.stringify(source) + '\n' + schema;
  const keys = ['dashboard', 'analytics'].flatMap(name =>
    ['defensive', 'medium', 'return_priority'].map(preset => name + '.' + preset));
  keys.push('history.1');
  const summary = ['defensive', 'medium', 'return_priority'].map(preset =>
    ({ preset, from: day, through: day, resolved: false, metrics: null }));
  const dashboardRows = [{ date: day, symbol: '5678', state: 'WATCHING', lane: 'watching' }];
  const chartRows = [{ date: day, equity_yen: 2000001, holding_count: 0 }];
  const data = new Map([
    ['data.dashboard', dashboardRows],
    ['data.analytics', summary],
    ...summary.map(({ preset }) => ['data.chart.' + preset, chartRows]),
  ]);
  keys.push(...data.keys());
  const dailyMarkup = '<template id="new-a-reference-daily-values">'
    + '{"daily":[["2026-11-19",90,10,100,1,false]],"summary":[["private probe","123A"]]}</template>';
  const chartMarkup = '<div class="cloud-chart" id="new-a-daily-chart"><svg><path d="M1 1"></path></svg></div>';
  const dailyTable = '<div id="new-a-daily-table"><div class="table-wrap"><table class="scenario-table" data-finite-table="daily">'
    + '<thead><tr><th>日付</th></tr></thead><tbody><tr><td>2026-11-19</td></tr></tbody></table></div></div>'
    + '<button id="new-a-daily-more" hidden>次の50営業日</button>';
  const analyticsMarkup = chartMarkup + '<details><summary>日次表</summary>' + dailyTable + '</details>' + dailyMarkup;
  const holdingRow = (entry, exit) => '<tr><td data-label="仮想買付日">' + entry
    + '</td><td data-label="仮想決済予定日">' + exit + '</td></tr>';
  const knownRow = holdingRow('2026-11-18', '2026-11-26');
  const invalidRow = holdingRow('2026-11-23', '未確認');
  const pendingRow = holdingRow('2026-11-18', '未確認');
  const holdingsMarker = '<table class="scenario-table" data-finite-table="holdings"><thead></thead><tbody>';
  const holdingsTail = knownRow + invalidRow + '</tbody></table>';
  const unrelatedTable = '<table class="scenario-table"><tbody>' + pendingRow + '</tbody></table>';
  const dashboardMarkup = unrelatedTable + holdingsMarker + pendingRow + holdingsTail;
  const finiteModule = { exports: {} };
  const finitePath = path.resolve(__dirname, '../weak-early-beta-gate/scripts/new-a-ui-source/assets/finite-controller.js');
  runInNewContext(fs.readFileSync(finitePath, 'utf8'), { module: finiteModule });
  const finite = finiteModule.exports;
  const { analyticsReferenceMarkup } = require('../weak-early-beta-gate/scripts/new-a-ui-source/reference-analytics.cjs');
  const generated = analyticsReferenceMarkup({
    preferences: finite.BASE,
    result: {
      period: ['2026-11-18', day], counts: { WATCHING: 1, FILLED: 1 }, resolved: true, yearly: [],
      metrics: { initialCash: 100, endEquity: 103, netProfit: 3, realizedProfit: 2, unrealizedProfit: 1, closed: 1 },
      open_positions: { '5678': { symbol: '5678' } },
      watches: [{ symbol: '123A' }, { symbol: '5678' }],
      trades: [{ symbol: '0020', profit: 2 }],
      daily: [{ date: day, cash: 90, holdings_value: 13, equity_diagnostic: 103, positions: 1,
        unresolved: false, symbols: ['123A', '5678'] }],
    },
  }, finite);
  const chunks = [];
  const variants = keys.map((item, index) => {
    const markup = data.has(item) ? JSON.stringify(data.get(item))
      : item === 'history.1' ? '{"page":1,"rows":[{"symbol":"123A"}]}'
      : item.startsWith('dashboard.') ? dashboardMarkup
      : item === 'analytics.return_priority' ? analyticsMarkup
      : item === 'analytics.medium' ? generated : '<section>表示 ' + item + '</section>';
    const json = JSON.stringify({ markup });
    chunks.push(json);
    return { item, bytes: Buffer.byteLength(markup), sha256: digest(markup),
      parts: [{ index, bytes: Buffer.byteLength(json), sha256: digest(json) }] };
  });
  const manifest = JSON.stringify({ schema, source, variants });
  const hash = digest(manifest);
  storage.prepare('INSERT INTO private_projection_manifest VALUES (?,?,?)').run(identity, hash, manifest);
  const add = storage.prepare("INSERT INTO private_projection_part VALUES (?,'analytics',?,?)");
  for (const [index, json] of chunks.entries()) add.run(identity, index, json);
  const legacySchema = 'NEW_A_MEMBER_REFERENCE_V1';
  const legacyIdentity = JSON.stringify(source) + '\n' + legacySchema;
  const legacyManifest = JSON.stringify({ schema: legacySchema, source,
    variants: variants.filter(variant => !data.has(variant.item)) });
  const legacyDigest = digest(legacyManifest);
  storage.prepare('INSERT INTO private_projection_manifest VALUES (?,?,?)').run(legacyIdentity, legacyDigest, legacyManifest);
  for (const [index, json] of chunks.entries()) add.run(legacyIdentity, index, json);
  add.run(legacyIdentity, 10_000, JSON.stringify({ digest: legacyDigest }));
  const route = '/api/cloud/new-a-view/reference.json?item=dashboard.return_priority';
  const session = await f.call(sessionPath, allowed);
  const tag = session.headers.get('x-cloud-member-session');
  const historyResponse = await f.call(history, allowed);
  const { generation } = await historyResponse.json();
  const fetchReference = async (path, member = allowed, token = tag, generationPin = generation, env = f.env) => {
    const request = await f.request(path, member, production);
    request.headers.set('x-cloud-member-session', token);
    request.headers.set('x-cloud-generation', generationPin);
    return worker.fetch(request, env);
  };
  assert.equal((await f.call(route, denied)).status, 403);
  assert.equal((await f.call(route, allowed)).status, 403);
  assert.equal((await fetchReference(route)).status, 404);
  add.run(identity, 10_000, JSON.stringify({ digest: hash }));
  const ready = await fetchReference(route);
  assert.equal(ready.status, 200);
  assert.deepEqual(await ready.json(), {
    as_of: day, generation, markup: unrelatedTable + holdingsMarker + holdingRow('2026-11-18', '2026-11-30') + holdingsTail,
  });
  for (const preset of ['defensive', 'medium']) {
    const variant = await fetchReference(route.replace('return_priority', preset));
    assert.equal(variant.status, 200);
    assert.equal((await variant.json()).markup,
      unrelatedTable + holdingsMarker + holdingRow('2026-11-18', '2026-11-25') + holdingsTail);
  }
  assert.equal(storage.prepare("SELECT json FROM private_projection_part WHERE identity=? AND kind='analytics' AND idx=2")
    .get(identity).json, chunks[2]);
  assert.equal((await fetchReference('/api/cloud/new-a-view/reference.json?item=data.dashboard')).status, 400);
  assert.deepEqual(await (await fetchReference(dashboard)).json(), {
    as_of: day, generation, today: [], watching: [{ date: day, symbol: '5678', state: 'WATCHING' }],
  });
  assert.deepEqual(await (await fetchReference('/api/cloud/new-a-view/analytics.json')).json(), {
    as_of: day, generation, presets: summary,
  });
  assert.deepEqual(await (await fetchReference('/api/cloud/new-a-view/chart.json?preset=return_priority')).json(), {
    as_of: day, generation, preset: 'return_priority', rows: chartRows,
  });
  const oldGeneration = createHmac('sha256', f.env.SESSION_SECRET).update(JSON.stringify([
    'new-a-member-generation-v2', allowed, 'premium', source.dataset_id, source.revision, source.as_of, source.source_version,
  ])).digest('hex');
  assert.equal((await fetchReference(route, allowed, tag, oldGeneration)).status, 409);
  const overviewRoute = '/api/cloud/new-a-view/reference.json?item=analytics.overview.return_priority';
  const dailyRoute = '/api/cloud/new-a-view/reference.json?item=analytics.daily.return_priority';
  const compact = await fetchReference(overviewRoute);
  assert.equal(compact.status, 200);
  assert.deepEqual(await compact.json(), {
    as_of: day, generation, markup: analyticsMarkup.replace('<tr><td>2026-11-19</td></tr>', '').replace(dailyMarkup, ''),
  });
  const daily = await fetchReference(dailyRoute);
  assert.equal(daily.status, 200);
  assert.deepEqual(await daily.json(), { as_of: day, generation, markup: dailyMarkup });
  const full = await fetchReference('/api/cloud/new-a-view/reference.json?item=analytics.return_priority');
  assert.equal(full.status, 200);
  assert.deepEqual(await full.json(), { as_of: day, generation, markup: analyticsMarkup });
  assert.equal((await f.call(dailyRoute, denied)).status, 403);
  assert.equal((await fetchReference(dailyRoute, otherAllowed)).status, 403);
  assert.equal((await fetchReference(dailyRoute, allowed, tag, 'f'.repeat(64))).status, 409);
  const missingGeneration = await f.request(dailyRoute, allowed, production);
  missingGeneration.headers.set('x-cloud-member-session', tag);
  assert.deepEqual(await (await worker.fetch(missingGeneration, f.env)).json(), { error: 'generation_required' });
  assert.equal((await fetchReference('/api/cloud/new-a-view/reference.json?item=analytics.daily.invalid')).status, 400);
  const oldMarkup = await fetchReference('/api/cloud/new-a-view/reference.json?item=analytics.overview.defensive');
  assert.deepEqual(await oldMarkup.json(), { as_of: day, generation, markup: '<section>表示 analytics.defensive</section>' });
  assert.equal((await fetchReference('/api/cloud/new-a-view/reference.json?item=analytics.daily.defensive')).status, 404);
  const page = await fetchReference('/api/cloud/new-a-view/reference.json?item=history.1');
  assert.equal(page.status, 200);
  assert.equal(JSON.parse((await page.json()).markup).page, 1);
  assert.equal((await fetchReference(route, otherAllowed)).status, 403);
  assert.equal((await fetchReference(route, allowed, tag, 'f'.repeat(64))).status, 409);
  assert.equal((await fetchReference('/api/cloud/new-a-view/reference.json?item=history.999')).status, 400);

  const tiered = { ...f.env, CLOUD_MEMBER_AUDIENCE: 'tiered' };
  const freeSession = await f.call(sessionPath, denied, tiered);
  assert.equal(freeSession.status, 204);
  const freeTag = freeSession.headers.get('x-cloud-member-session');
  const freeHistory = await (await f.call(history, denied, tiered)).json();
  assert.deepEqual(freeHistory.rows, [closed]);
  assert.doesNotMatch(JSON.stringify(freeHistory), /123A|5678|0010|completed_on/);
  const freeGeneration = freeHistory.generation;
  const freeReference = (route, token = freeTag, pin = freeGeneration) => fetchReference(route, denied, token, pin, tiered);
  const analyticsPage = await f.call('/weak_early_beta_analytics.html', denied, tiered);
  assert.equal(analyticsPage.status, 200);
  assert.equal(analyticsPage.headers.get('x-cloud-member-access'), 'free');
  assert.doesNotMatch(await analyticsPage.text(), /123A|5678|0010/);
  assert.equal((await f.call('/new-a-assets/reference-analytics.js', denied, tiered)).status, 200);
  assert.equal((await f.call(overviewRoute, denied, tiered)).status, 403);
  assert.equal((await freeReference(dailyRoute, tag)).status, 403);
  assert.equal((await freeReference(dailyRoute, freeTag, generation)).status, 409);
  const freeDaily = await freeReference(dailyRoute);
  assert.equal(freeDaily.status, 200);
  assert.deepEqual(await freeDaily.json(), { as_of: day, generation: freeGeneration,
    markup: '<template id="new-a-reference-daily-values">{"daily":[["2026-11-19",90,10,100,1,false]]}</template>' });
  const freeOverview = await freeReference(overviewRoute.replace('return_priority', 'medium'));
  assert.equal(freeOverview.status, 200, await freeOverview.clone().text());
  const { markup: freeMarkup } = await freeOverview.json();
  assert.match(freeMarkup, /日次資金推移/);
  assert.match(freeMarkup, /class="equity-line"/);
  assert.doesNotMatch(freeMarkup, /123A|5678|0020|new-a-reference-daily-values|適用中の設定|weak_early_beta_settings|analytics-export/);
  assert.equal((await freeReference(overviewRoute.replace('return_priority', 'defensive'))).status, 404);
  for (const restricted of [route, dashboard, '/api/cloud/new-a-finite/input/manifest.json',
    '/api/cloud/new-a-view/chart.json?preset=medium', '/api/cloud/new-a-view/reference.json?item=analytics.medium',
    '/api/cloud/new-a-view/reference.json?item=history.index', '/api/cloud/new-a-view/reference.json?item=history.1',
    '/api/cloud/new-a-view/fundamental.json?item=1.2026-11-18.0020']) {
    assert.equal((await freeReference(restricted)).status, 403, restricted);
  }
  storage.prepare("UPDATE private_projection_part SET json='{}' WHERE identity=? AND kind='analytics' AND idx=2").run(identity);
  assert.equal((await fetchReference(route)).status, 503);
});

// New display revisions retain earlier references for the same owner generation.
{
const assert = require('node:assert/strict');
const { createHash } = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const { DatabaseSync } = require('node:sqlite');
const { test } = require('node:test');
const { modules } = require('./helpers/cloud-worker-modules.cjs');

const reference = modules().load('new-a-member-reference');
const digest = text => createHash('sha256').update(text).digest('hex');
const source = { status: 'READY', dataset_id: 'a-' + '1'.repeat(24), revision: 24,
  as_of: '2026-12-01', source_version: '2'.repeat(64) };
const sourceIdentity = JSON.stringify(source);
const dashboard = 'dashboard.return_priority';
const completed = 'history.closed.return_priority.1';

function fixture(t) {
  const db = new DatabaseSync(':memory:');
  t.after(() => db.close());
  db.exec('PRAGMA foreign_keys=ON');
  db.exec(fs.readFileSync(path.resolve(__dirname,
    '../weak-early-beta-gate/member-migrations/0001_new_a_member_storage.sql'), 'utf8'));
  db.prepare('INSERT INTO private_projection_manifest VALUES (?,?,?)')
    .run(sourceIdentity, 'f'.repeat(64), '{}');
  db.prepare('INSERT INTO private_projection_ready VALUES (1,?,?)').run(sourceIdentity, 'f'.repeat(64));
  const binding = { withSession(constraint) {
    assert.equal(constraint, 'first-primary');
    return { prepare(sql) { return { bind(...args) {
      return { first: async () => db.prepare(sql).get(...args) ?? null,
        all: async () => ({ results: db.prepare(sql).all(...args) }) };
    } }; } };
  } };
  const reader = reference.createMemberReferenceReader(binding);
  const keys = ['dashboard', 'analytics'].flatMap(page =>
    ['defensive', 'medium', 'return_priority'].map(preset => page + '.' + preset));
  keys.push('data.dashboard', 'data.analytics', ...[
    'defensive', 'medium', 'return_priority'].map(preset => 'data.chart.' + preset),
    completed, 'history.closed.return_priority.index', 'history.closed.defensive.1', 'history.closed.defensive.index',
    'history.closed.medium.1', 'history.closed.medium.index');
  function add(schema, label, ready = true, alter = () => {}, display = (_item, text) => text) {
    const identity = sourceIdentity + '\n' + schema;
    const chunks = [];
    const variants = keys.map((item, index) => {
      const markup = display(item, item.startsWith('data.') ? (item === 'data.analytics' ? '[{},{},{}]' : '[]')
        : item === 'history.closed.defensive.1' ? JSON.stringify({page:1,rows:[{date:'2026-11-02',symbol:'1234',label,
          levels:[['FILLED',true,['2026-11-04',1000,100,100000],['2026-11-11',1020,2000,0.02]],null,null]}]})
        : item === 'history.closed.medium.1' ? JSON.stringify({page:1,rows:[{date:'2026-11-02',symbol:'1234',label,
          levels:[null,['FILLED',true,['2026-11-04',1000,100,100000],['2026-11-10',1020,2000,0.02]],null]}]})
        : item === completed ? JSON.stringify({ page: 1, rows: [{ date: '2026-11-02', symbol: '1234', label,
          levels: [null, null, ['HOLD_ENDED', true, ['2026-11-04', 1000, 100, 0], ['2026-11-13', 1020, 2000, 2]]] }] })
        : item.endsWith('.index') ? '{"names":[],"rows":[["2026-11-02","1234",null]]}'
        : '<section>' + label + ':' + item + '</section>');
      const json = JSON.stringify({ markup });
      chunks.push(json);
      return { item, bytes: Buffer.byteLength(markup), sha256: digest(markup),
        parts: [{ index, bytes: Buffer.byteLength(json), sha256: digest(json) }] };
    });
    const value = { schema, source: { ...source }, variants };
    alter(value);
    const manifest = JSON.stringify(value);
    const hash = digest(manifest);
    db.prepare('INSERT INTO private_projection_manifest VALUES (?,?,?)').run(identity, hash, manifest);
    const insert = db.prepare("INSERT INTO private_projection_part VALUES (?,'analytics',?,?)");
    for (const [index, json] of chunks.entries()) insert.run(identity, index, json);
    const activate = () => insert.run(identity, 10_000, JSON.stringify({ digest: hash }));
    if (ready) activate();
    return { identity, hash, activate, chunks };
  }
  const rows = identity => ({
    manifest: db.prepare('SELECT * FROM private_projection_manifest WHERE identity=?').get(identity),
    parts: db.prepare('SELECT * FROM private_projection_part WHERE identity=? ORDER BY kind,idx').all(identity),
  });
  return { db, reader, add, rows };
}

test('V6 selects all three operating levels together only after READY and leaves V5 intact', async t => {
  const f = fixture(t);
  f.add('NEW_A_MEMBER_REFERENCE_V4', 'v4');
  const v5 = f.add('NEW_A_MEMBER_REFERENCE_V5', 'v5');
  const retained = f.rows(v5.identity);
  const ownerMarker = f.db.prepare('SELECT * FROM private_projection_ready').get();
  const v6 = f.add('NEW_A_MEMBER_REFERENCE_V6', 'v6', false);
  async function verify(expected) {
    for (const preset of ['defensive', 'medium', 'return_priority']) {
      for (const page of ['dashboard', 'analytics']) {
        const item = page + '.' + preset;
        assert.equal(await f.reader(source, item), '<section>' + expected + ':' + item + '</section>');
      }
    }
    assert.equal(JSON.parse(await f.reader(source, completed)).rows[0].label, expected);
    assert.deepEqual(f.rows(v5.identity), retained);
    assert.deepEqual(f.db.prepare('SELECT * FROM private_projection_ready').get(), ownerMarker);
  }
  await verify('v5');
  v6.activate();
  await verify('v6');
});

test('Free history exposes only the verified V6 order rule and never mixes display revisions', async t => {
  const { memberServices } = modules().load('new-a-member-services');
  const f = fixture(t);
  f.add('NEW_A_MEMBER_REFERENCE_V5', 'v5');
  const v6 = f.add('NEW_A_MEMBER_REFERENCE_V6', 'v6', false);
  const history = (reader = f.reader, tier = 'free') => memberServices({
    current: async () => source, reference: reader,
  }, 'local-secret').aggregate(new Request('https://example.test/api/cloud/new-a-view/history.json'), 'user', tier);
  const previous = await (await history()).json();
  assert.equal('entry_rule' in previous, false);
  assert.deepEqual(previous.rows, [{ date: '2026-11-02', symbol: '1234', state: 'HOLD_ENDED' }]);
  // Activate after reading the index, before reading its matching first page.
  let index;
  const mixed = await history(async (source, item, versions) => {
    if (item.endsWith('.index')) {
      index = f.reader(source, item, versions);
      return index;
    }
    await index;
    v6.activate();
    return f.reader(source, item, versions);
  });
  assert.equal(mixed.status, 409);
  assert.deepEqual(await mixed.json(), { error: 'source_changed' });
  const current = await (await history()).json();
  assert.deepEqual(current, { ...previous, entry_rule: { base_shares: 100, per_order_cap_yen: 340000 } });
  assert.equal('entry_rule' in await (await history(f.reader, 'premium')).json(), false);
});

test('same owner keeps V4 during V5 staging then selects V5 without changing prior references', async t => {
  const f = fixture(t);
  const v3 = f.add('NEW_A_MEMBER_REFERENCE_V3', 'v3');
  const v4 = f.add('NEW_A_MEMBER_REFERENCE_V4', 'v4');
  const retained = [f.rows(v3.identity), f.rows(v4.identity)];
  const ownerMarker = f.db.prepare('SELECT * FROM private_projection_ready').get();
  const v5 = f.add('NEW_A_MEMBER_REFERENCE_V5', 'v5-history', false);
  assert.match(await f.reader(source, dashboard), /v4:/);
  assert.match(await f.reader(source, completed), /v4/);
  assert.deepEqual([f.rows(v3.identity), f.rows(v4.identity)], retained);
  v5.activate();
  assert.match(await f.reader(source, dashboard), /v5-history:/);
  assert.match(await f.reader(source, completed), /v5-history/);
  assert.deepEqual([f.rows(v3.identity), f.rows(v4.identity)], retained);
  assert.deepEqual(f.db.prepare('SELECT * FROM private_projection_ready').get(), ownerMarker);
});

test('V7 changes only the selected defensive schedule and presents one consistent rule on both tiers',async t=>{
  const {memberServices}=modules().load('new-a-member-services');
  const f=fixture(t);
  const sample=(item,text)=>item.startsWith('dashboard.')
    ? '<table class="scenario-table" data-finite-table="holdings"><tbody><tr><td data-label="仮想買付日">2026-12-01</td><td data-label="仮想決済予定日">未確認</td></tr></tbody></table>' : text;
  const v6=f.add('NEW_A_MEMBER_REFERENCE_V6','v6',true,undefined,sample);
  const original=f.rows(v6.identity);
  const v7=f.add('NEW_A_MEMBER_REFERENCE_V7','v7',false,undefined,sample);
  const history=(tier,reader=f.reader)=>memberServices({current:async()=>source,reference:reader},'local-secret')
    .aggregate(new Request('https://example.test/api/cloud/new-a-view/history.json?preset=defensive'),'user',tier);
  const amount={base_shares:100,per_order_cap_yen:340000};
  assert.match(await f.reader(source,'dashboard.defensive'),/2026-12-07/);
  assert.deepEqual((await (await history('free')).json()).entry_rule,amount);
  assert.equal((await (await history('premium')).json()).entry_rule,undefined);
  let index;
  const mixed=await history('premium',async (source,item,seen)=>{
    if(item.endsWith('.index'))return index=f.reader(source,item,seen);
    await index;v7.activate();return f.reader(source,item,seen);
  });
  assert.equal(mixed.status,409);
  for(const tier of ['free','premium']){
    const body=await (await history(tier)).json();
    assert.deepEqual(body.entry_rule,{...amount,exit_sessions:6,max_positions:4});
    assert.deepEqual(body.rows,[{date:'2026-11-02',symbol:'1234',state:'HOLD_ENDED'}]);
  }
  assert.match(await f.reader(source,'dashboard.defensive'),/2026-12-08/);
  assert.match(await f.reader(source,'dashboard.medium'),/2026-12-07/);
  assert.match(await f.reader(source,'dashboard.return_priority'),/2026-12-10/);
  assert.deepEqual(f.rows(v6.identity),original);
});

test('V8 dividends and V9 presentation wait for READY and keep V7 history rules without mixing revisions', async t => {
  const { memberServices } = modules().load('new-a-member-services');
  const f = fixture(t);
  const sample = (item, text) => item === 'dashboard.defensive'
    ? '<table class="scenario-table" data-finite-table="holdings"><tbody><tr><td data-label="仮想買付日">2026-12-01</td><td data-label="仮想決済予定日">未確認</td></tr></tbody></table>'
    : text;
  const v7 = f.add('NEW_A_MEMBER_REFERENCE_V7', 'v7', true, undefined, sample);
  const before = f.rows(v7.identity);
  const published = f.db.prepare('SELECT * FROM private_projection_ready').get();
  const equity = JSON.stringify([{ date: source.as_of, equity_yen: 1001200, holding_count: 0 }]);
  const v8 = f.add('NEW_A_MEMBER_REFERENCE_V8', 'v8', false, undefined, (item, text) =>
    item === 'data.chart.medium' ? equity : sample(item, text));
  const history = (tier, reader = f.reader) => memberServices({ current: async () => source, reference: reader },
    'local-secret').aggregate(new Request('https://example.test/api/cloud/new-a-view/history.json?preset=defensive'),
    'user', tier);
  async function verify(label) {
    const seen = new Set();
    for (const preset of ['defensive', 'medium', 'return_priority']) {
      for (const page of ['dashboard', 'analytics']) {
        const item = page + '.' + preset;
        const markup = await f.reader(source, item, seen);
        if (item === 'dashboard.defensive') assert.match(markup, /2026-12-08/);
        else assert.equal(markup, '<section>' + label + ':' + item + '</section>');
      }
    }
    assert.equal(JSON.parse(await f.reader(source, completed, seen)).rows[0].label, label);
    assert.equal(await f.reader(source, 'data.chart.medium', seen), label === 'v7' ? '[]' : equity);
    assert.deepEqual([...seen], ['NEW_A_MEMBER_REFERENCE_' + label.toUpperCase()]);
    for (const tier of ['free', 'premium']) {
      const body = await (await history(tier)).json();
      assert.deepEqual(body.entry_rule, { base_shares: 100, per_order_cap_yen: 340000, exit_sessions: 6, max_positions: 4 });
    }
    assert.deepEqual(f.rows(v7.identity), before);
    assert.deepEqual(f.db.prepare('SELECT * FROM private_projection_ready').get(), published);
  }
  await verify('v7');
  let first;
  const mixed = await history('free', async (src, item, seen) => {
    if (item.endsWith('.index')) return first = f.reader(src, item, seen);
    await first;
    v8.activate();
    return f.reader(src, item, seen);
  });
  assert.equal(mixed.status, 409);
  await verify('v8');
  const retainedV8 = f.rows(v8.identity);
  const v9 = f.add('NEW_A_MEMBER_REFERENCE_V9', 'v9', false, undefined, (item, text) =>
    item === 'data.chart.medium' ? equity : sample(item, text));
  await verify('v8');
  v9.activate();
  await verify('v9');
  assert.deepEqual(f.rows(v8.identity), retainedV8);
  const retainedV9 = f.rows(v9.identity);
  const v10 = f.add('NEW_A_MEMBER_REFERENCE_V10', 'v10', false, undefined, (item, text) =>
    item === 'data.chart.medium' ? equity : sample(item, text));
  await verify('v9');
  v10.activate();
  await verify('v10');
  assert.deepEqual(f.rows(v9.identity), retainedV9);
});

test('V11 switches all three levels to monthly units only for the same verified READY display', async t => {
  const { memberServices } = modules().load('new-a-member-services');
  const f = fixture(t);
  assert.equal(reference.usesMonthlySizing('NEW_A_MEMBER_REFERENCE_V11'), true);
  const old = f.add('NEW_A_MEMBER_REFERENCE_V10', 'v10');
  const retained = f.rows(old.identity);
  const marker = f.db.prepare('SELECT * FROM private_projection_ready').get();
  const next = f.add('NEW_A_MEMBER_REFERENCE_V11', 'v11', false);
  const history = (preset, tier, reader = f.reader) =>
    memberServices({ current: async () => source, reference: reader }, 'local-secret').aggregate(
      new Request('https://example.test/api/cloud/new-a-view/history.json?preset=' + preset), 'user', tier);
  async function verify(label) {
    for (const preset of ['defensive', 'medium', 'return_priority']) {
      for (const page of ['dashboard', 'analytics']) {
        const item = page + '.' + preset;
        assert.equal(await f.reader(source, item), '<section>' + label + ':' + item + '</section>');
      }
      const unit = { base_shares: 100, per_order_cap_yen: 340000,
        ...(label === 'v11' ? { monthly_sizing: true } : {}) };
      for (const tier of ['free', 'premium']) {
        const body = await (await history(preset, tier)).json();
        const rule = preset === 'defensive' ? { ...unit, exit_sessions: 6, max_positions: 4 }
          : tier === 'free' ? unit : undefined;
        assert.deepEqual(body.entry_rule, rule);
        assert.deepEqual(body.rows, [{ date: '2026-11-02', symbol: '1234', state: 'HOLD_ENDED' }]);
      }
    }
    assert.deepEqual(f.rows(old.identity), retained);
    assert.deepEqual(f.db.prepare('SELECT * FROM private_projection_ready').get(), marker);
  }
  await verify('v10');
  let index;
  const mixed = await history('medium', 'free', async (src, item, seen) => {
    if (item.endsWith('.index')) return index = f.reader(src, item, seen);
    await index;
    next.activate();
    return f.reader(src, item, seen);
  });
  assert.equal(mixed.status, 409);
  assert.deepEqual(await mixed.json(), { error: 'source_changed' });
  await verify('v11');
});

function addEventDisplay(db, filter, { ready = true, alter = () => {} } = {}) {
  const schema = 'NEW_A_MEMBER_REFERENCE_V12';
  const base = db.prepare('SELECT identity FROM private_projection_ready').get().identity;
  const identity = base + '\n' + schema + (filter ? '\nfilter=' + filter : '');
  const owner = JSON.parse(base);
  const date = reportFixture.date, today = owner.as_of, symbol = String(8000 + filter);
  const presets = ['defensive', 'medium', 'return_priority'];
  const entry = [date, 1000, 100, 100000], exit = [today, 1100, 10000, 0.1];
  const settled = ['FILLED', true, entry, exit];
  const closed = { date, symbol, levels: presets.map(() => settled) };
  const original = { date, symbol: reportFixture.symbol, chartAllowed: true, item: '1.' + date + '.' + reportFixture.symbol,
    levels: [filter & 1 ? ['UNFILLED', false, null, null] : settled, ['FILLED', true, entry, null], null] };
  const variants = {
    'history.1': JSON.stringify({ page: 1, rows: [closed, original] }),
    'history.index': JSON.stringify({ names: [], rows: [[date, symbol, null], [date, original.symbol, null]] }),
    'data.dashboard': JSON.stringify([{ date, symbol, state: 'WATCHING', lane: 'watching' }]),
    'data.analytics': JSON.stringify(presets.map(preset => ({ preset, from: date, through: today, resolved: true,
      metrics: { net_profit: 1000 + filter, max_drawdown_pct: -2, win_rate_pct: filter === 3 ? null : 50,
        trade_count: 2 } }))),
  };
  for (const preset of presets) {
    const prefix = 'history.closed.' + preset + '.';
    const rows = [closed, ...(preset === 'defensive' && !(filter & 1) ? [original] : [])].map(row => ({
      ...row, levels: presets.map(level => level === preset ? settled : ['UNFILLED', false, null, null]),
    }));
    variants[prefix + '1'] = JSON.stringify({ page: 1, rows });
    variants[prefix + 'index'] = JSON.stringify({ names: [], rows: rows.map(row => [date, row.symbol, null]) });
    variants['data.chart.' + preset] = JSON.stringify([{ date: today, equity_yen: 1000 + filter, holding_count: 0 }]);
    variants['dashboard.' + preset] = '<section>' + symbol + ':' + preset + '</section>';
    variants['analytics.' + preset] = '<section>filter=' + filter + '</section>'
      + '<table class="scenario-table" data-finite-table="daily"><thead></thead><tbody></tbody></table></div></div>'
      + '<button id="new-a-daily-more"></button><template id="new-a-reference-daily-values">'
      + JSON.stringify({ daily: [[today, 1000, filter, 1000 + filter, 0, false]] }) + '</template>';
  }
  const chunks = [];
  const manifest = { schema, source: owner, filter, variants: Object.entries(variants).map(([item, markup], index) => {
    const json = JSON.stringify({ markup });
    chunks.push(json);
    return { item, bytes: Buffer.byteLength(markup), sha256: digest(markup),
      parts: [{ index, bytes: Buffer.byteLength(json), sha256: digest(json) }] };
  }) };
  alter(manifest);
  const text = JSON.stringify(manifest), hash = digest(text);
  db.prepare('INSERT INTO private_projection_manifest VALUES (?,?,?)').run(identity, hash, text);
  const insert = db.prepare("INSERT INTO private_projection_part VALUES (?,'analytics',?,?)");
  for (const [index, chunk] of chunks.entries()) insert.run(identity, index, chunk);
  const activate = () => insert.run(identity, 10_000, JSON.stringify({ digest: hash }));
  if (ready) activate();
  return { identity, activate };
}

test('the unfiltered member view retains V11 until V12 is ready and rejects retired filters', async t => {
  assert.equal(reference.currentReferenceSchema, 'NEW_A_MEMBER_REFERENCE_V12');
  const f = fixture(t);
  const { memberServices } = modules().load('new-a-member-services');
  const old = f.add('NEW_A_MEMBER_REFERENCE_V11', 'old');
  const retained = f.rows(old.identity);
  const service = memberServices({ current: async () => source, reference: f.reader,
    common: () => assert.fail('filtered history must never fall back to common rows') }, 'test');
  const fetch = (mask, generation) => service.aggregate(new Request('https://example.test/history.json?preset=defensive',
    { headers: { ...(mask === undefined ? {} : { 'x-cloud-event-filter': String(mask) }),
      ...(generation && { 'x-cloud-generation': generation }) } }), 'member', 'free');
  const before = await (await fetch()).json();
  assert.deepEqual(before.entry_rule, { monthly_sizing: true, base_shares: 100, per_order_cap_yen: 340000,
    exit_sessions: 6, max_positions: 4 });
  for (const mask of [1, 2, 3]) addEventDisplay(f.db, mask);
  const next = addEventDisplay(f.db, 0, { ready: false });
  for (const mask of [1, 2, 3]) {
    assert.equal((await fetch(mask)).status, 400);
    assert.equal(await f.reader(source, dashboard, new Set(), mask), null);
  }
  const staging = await fetch(0);
  assert.equal(staging.headers.has('x-cloud-event-filter'), false);
  assert.deepEqual(await staging.json(), before);
  next.activate();
  assert.equal((await fetch(0, before.generation)).status, 409);
  const defaultBody = await (await fetch()).json();
  assert.equal(defaultBody.rows[0].symbol, '8000');
  assert.equal(defaultBody.generation, (await (await fetch(0)).json()).generation);
  for (const mask of [0, 1, 2, 3]) {
    // The retained reader can still inspect historical artifacts in isolation.
    assert.equal(await f.reader(source, dashboard, new Set(), mask), '<section>' + (8000 + mask) + ':return_priority</section>');
    if (mask) assert.equal((await fetch(mask)).status, 400);
    else {
      assert.deepEqual(defaultBody.entry_rule, before.entry_rule);
      assert.equal(defaultBody.rows[0].symbol, '8000');
    }
  }
  assert.deepEqual(f.rows(old.identity), retained);
});

test('both tiers bind all member routes to the unfiltered generation and reject retired filters', async t => {
  const f = setup(t, { report: reportFixture });
  for (const mask of [1, 2, 3, 0]) addEventDisplay(f.memberDb.db, mask);
  const generations = new Set();
  const report = '1.' + reportFixture.date + '.' + reportFixture.symbol;
  for (const user of [allowed, denied]) {
    const session = await worker.fetch(await f.request(sessionPath, user), f.env);
    const fetch = async (path, filter, generation, probe = false) => {
      const req = await f.request('/api/cloud/new-a-view/' + path, user);
      req.headers.set('x-cloud-member-session', session.headers.get('x-cloud-member-session'));
      req.headers.set('x-cloud-event-filter', String(filter));
      if (generation) req.headers.set('x-cloud-generation', generation);
      if (probe) req.headers.set('x-cloud-publication', 'check');
      return worker.fetch(probe ? new Request(req, { method: 'HEAD' }) : req, f.env);
    };
    for (const mask of ['', '01', '4', '-1', '1, 2', '1.0', 'none'])
      assert.equal((await fetch('history.json', mask)).status, 400);
    for (const mask of [0]) {
      const symbol = String(8000 + mask);
      const first = await fetch('history.json?preset=defensive', mask);
      assert.equal(first.status, 200);
      assert.equal(first.headers.get('x-cloud-event-filter'), String(mask));
      const { generation, rows } = await first.json();
      assert.equal(rows[0].symbol, symbol);
      assert.equal(rows.some(row => row.symbol === reportFixture.symbol), !(mask & 1));
      assert.equal(generations.has(generation), false);
      generations.add(generation);
      const read = async path => {
        const response = await fetch(path, mask, generation);
        assert.equal(response.status, 200, path);
        assert.equal(response.headers.get('x-cloud-event-filter'), String(mask));
        const body = await response.json();
        assert.equal(body.generation, generation);
        for (const retired of [1,2,3]) assert.equal((await fetch(path, retired, generation)).status, 400, path);
        return body;
      };
      const probe = await fetch('history.json?page=1', mask, undefined, true);
      assert.equal(probe.status, 204);
      assert.equal(probe.body, null);
      assert.equal(probe.headers.get('x-cloud-event-filter'), String(mask));
      assert.equal(probe.headers.get('x-cloud-generation'), generation);
      const ref = 'reference.json?item=';
      for (const preset of ['defensive', 'medium', 'return_priority']) {
        const page = await read(ref + 'history.closed.' + preset + '.1');
        assert.equal(JSON.parse(page.markup).rows[0].symbol, symbol);
        const index = await read(ref + 'history.closed.' + preset + '.index');
        assert.equal(JSON.parse(index.markup).rows[0][1], symbol);
        assert.match((await read(ref + 'analytics.overview.' + preset)).markup, new RegExp('filter=' + mask));
        assert.match((await read(ref + 'analytics.daily.' + preset)).markup, new RegExp(String(1000 + mask)));
      }
      const completedReport = ref + 'history.fundamental.defensive.' + report;
      assert.equal(JSON.parse((await read(completedReport)).markup).symbol, reportFixture.symbol);
      assert.equal((await fetch(ref + 'history.fundamental.medium.' + report, mask, generation)).status, 403);
      if (user === allowed) {
        assert.equal((await read('dashboard.json')).watching[0].symbol, symbol);
        const summary = (await read('analytics.json')).presets[0].metrics;
        assert.equal(summary.net_profit, 1000 + mask);
        assert.equal(summary.win_rate_pct, mask === 3 ? null : 50);
        assert.equal((await read('chart.json?preset=medium')).rows[0].equity_yen, 1000 + mask);
        assert.equal((await read('fundamental.json?item=' + report)).symbol, reportFixture.symbol);
        assert.equal((await read(ref + dashboard)).markup, '<section>' + symbol + ':return_priority</section>');
        if (mask) assert.equal((await fetch('personal.json', mask, generation)).status, 503);
      } else {
        for (const path of [ref + dashboard, ref + 'history.1', 'dashboard.json', 'fundamental.json?item=' + report])
          assert.equal((await fetch(path, mask, generation)).status, 403);
      }
      for (const retired of [1,2,3]) {
        const probe = await fetch('history.json?page=1', retired, undefined, true);
        assert.equal(probe.status, 400);
      }
    }
  }
  assert.equal(generations.size, 2);
});

test('only a draw-excluding display may have completed trades and no win rate', () => {
  const { validateRows } = modules().load('new-a-member-projection');
  const rows = ['defensive', 'medium', 'return_priority'].map(preset => ({
    preset, from: day, through: day, resolved: true,
    metrics: { net_profit: 0, max_drawdown_pct: 0, trade_count: 3, win_rate_pct: null },
  }));
  assert.throws(() => validateRows('analytics', rows, day, false), /invalid_member_projection/);
  validateRows('analytics', rows, day, false, true);
  for (const [count, rate] of [[3, -1], [3, 101], [3, '50'], [0, 0], [-1, null]]) {
    Object.assign(rows[0].metrics, { trade_count: count, win_rate_pct: rate });
    assert.throws(() => validateRows('analytics', rows, day, false, true), /invalid_member_projection/);
  }
});

test('V12 refuses mismatched, damaged and incomplete displays without legacy fallback', async t => {
  for (const [name, alter] of [
    ['wrong mask', value => { value.filter = 0; }],
    ['missing mask', value => { delete value.filter; }],
    ['string mask', value => { value.filter = '1'; }],
    ['wrong source', value => { value.source.revision++; }],
    ['missing original history', value => { value.variants = value.variants.filter(row => row.item !== 'history.1'); }],
    ['missing original index', value => { value.variants = value.variants.filter(row => row.item !== 'history.index'); }],
    ['missing history', value => { value.variants = value.variants.filter(row => !row.item.startsWith('history.closed.')); }],
  ]) await t.test(name, async t => {
    const f = fixture(t);
    f.add('NEW_A_MEMBER_REFERENCE_V11', 'v11');
    addEventDisplay(f.db, 1, { alter });
    for (const mask of [2, 3, 0]) addEventDisplay(f.db, mask);
    await assert.rejects(f.reader(source, dashboard, new Set(), 1), /invalid_member_reference/);
  });
  const f = fixture(t);
  f.add('NEW_A_MEMBER_REFERENCE_V11', 'v11');
  const missing = addEventDisplay(f.db, 3, { ready: false });
  const other = addEventDisplay(f.db, 2);
  for (const mask of [1, 0]) addEventDisplay(f.db, mask);
  await assert.rejects(f.reader(source, dashboard), /invalid_member_reference/);
  missing.activate();
  assert.equal(await f.reader({ ...source, revision: 25 }, dashboard, new Set(), 2), null);
  f.db.prepare("UPDATE private_projection_part SET json='{}' WHERE identity=? AND idx=10000").run(other.identity);
  await assert.rejects(f.reader(source, dashboard), /invalid_member_reference/);
  await assert.rejects(f.reader(source, dashboard, new Set(), 2), /invalid_member_reference/);
});

test('corrupt READY V5 through V11 displays never fall back to earlier data', async t => {
  const changes = {
    'wrong marker': (f, current) => f.db.prepare(
      'UPDATE private_projection_part SET json=? WHERE identity=? AND idx=10000')
      .run(JSON.stringify({ digest: 'e'.repeat(64) }), current.identity),
    'wrong manifest hash': (f, current) => f.db.prepare(
      'UPDATE private_projection_manifest SET digest=? WHERE identity=?').run('d'.repeat(64), current.identity),
    'broken chunk': (f, current) => f.db.prepare(
      "UPDATE private_projection_part SET json='{}' WHERE identity=? AND idx=2").run(current.identity),
    'missing chunk': (f, current) => f.db.prepare(
      'DELETE FROM private_projection_part WHERE identity=? AND idx=2').run(current.identity),
    'oversized manifest': (f, current) => f.db.prepare(
      'UPDATE private_projection_manifest SET json=? WHERE identity=?')
      .run(JSON.stringify({ padding: 'x'.repeat(70_000) }), current.identity),
    'oversized ready marker': (f, current) => f.db.prepare(
      'UPDATE private_projection_part SET json=? WHERE identity=? AND idx=10000')
      .run(JSON.stringify({ digest: current.hash, padding: 'x'.repeat(128) }), current.identity),
  };
  for (const version of [5, 6, 7, 8, 9, 10, 11]) {
    for (const [name, corrupt] of Object.entries(changes)) await t.test('V' + version + ' ' + name, async t => {
      const f = fixture(t);
      f.add('NEW_A_MEMBER_REFERENCE_V3', 'valid-v3');
      f.add('NEW_A_MEMBER_REFERENCE_V4', 'valid-v4');
      if (version >= 6) f.add('NEW_A_MEMBER_REFERENCE_V5', 'valid-v5');
      if (version >= 7) f.add('NEW_A_MEMBER_REFERENCE_V6', 'valid-v6');
      if (version >= 8) f.add('NEW_A_MEMBER_REFERENCE_V7', 'valid-v7');
      if (version >= 9) f.add('NEW_A_MEMBER_REFERENCE_V8', 'valid-v8');
      if (version >= 10) f.add('NEW_A_MEMBER_REFERENCE_V9', 'valid-v9');
      if (version >= 11) f.add('NEW_A_MEMBER_REFERENCE_V10', 'valid-v10');
      const current = f.add('NEW_A_MEMBER_REFERENCE_V' + version, 'current');
      corrupt(f, current);
      await assert.rejects(f.reader(source, dashboard), /invalid_member_reference/);
    });
  }
});

for (const version of [5, 6, 7, 8, 9, 10, 11]) {
  test('V' + version + ' requires its exact owner generation and requested variant', async t => {
    const current = 'NEW_A_MEMBER_REFERENCE_V' + version;
    const previous = 'NEW_A_MEMBER_REFERENCE_V' + (version - 1);
    for (const [name, alter, item] of [
      ['wrong owner revision', value => value.source.revision++, dashboard],
      ['wrong schema', value => { value.schema = previous; }, dashboard],
      ['missing dashboard', value => { value.variants = value.variants.filter(row => row.item !== dashboard); }, dashboard],
      ['missing completed view', value => { value.variants = value.variants.filter(row => !row.item.startsWith('history.closed.')); }, completed],
    ]) await t.test(name, async t => {
      const f = fixture(t);
      f.add(previous, 'valid-previous');
      f.add(current, 'current', true, alter);
      await assert.rejects(f.reader(source, item), /invalid_member_reference/);
    });
    const f = fixture(t);
    f.add(current, 'current');
    assert.equal(await f.reader({ ...source, revision: source.revision + 1 }, dashboard), null);
    f.db.prepare('DELETE FROM private_projection_ready').run();
    assert.equal(await f.reader(source, dashboard), null);
  });
}

test('completed V6 staging retains V5, V4 or V3 and never selects V2', async t => {
  const f = fixture(t);
  f.add('NEW_A_MEMBER_REFERENCE_V2', 'v2');
  const v5 = f.add('NEW_A_MEMBER_REFERENCE_V5', 'v5', false);
  const v6 = f.add('NEW_A_MEMBER_REFERENCE_V6', 'v6', false);
  assert.equal(await f.reader(source, completed), null);
  assert.match(await f.reader(source, dashboard), /v2:/);
  f.add('NEW_A_MEMBER_REFERENCE_V3', 'v3');
  assert.match(await f.reader(source, completed), /v3/);
  f.add('NEW_A_MEMBER_REFERENCE_V4', 'v4');
  assert.match(await f.reader(source, completed), /v4/);
  v5.activate();
  assert.match(await f.reader(source, completed), /v5/);
  v6.activate();
  assert.match(await f.reader(source, completed), /v6/);
  assert.equal(reference.isMemberFreeReference(dashboard), false);
  assert.equal(reference.isMemberFreeReference(completed), true);
});

test('same owner keeps V3 during V4 staging then selects complete V4 without mutating V3', async t => {
  const f = fixture(t);
  f.add('NEW_A_MEMBER_REFERENCE_V2', 'v2');
  assert.match(await f.reader(source, dashboard), /v2:/);
  const v3 = f.add('NEW_A_MEMBER_REFERENCE_V3', 'v3', false);
  assert.match(await f.reader(source, dashboard), /v2:/);
  v3.activate();
  assert.match(await f.reader(source, dashboard), /v3:/);
  const retained = f.rows(v3.identity);
  const ownerMarker = f.db.prepare('SELECT * FROM private_projection_ready').get();
  const v4 = f.add('NEW_A_MEMBER_REFERENCE_V4', 'v4-assets', false);
  assert.match(await f.reader(source, dashboard), /v3:/);
  assert.deepEqual(f.rows(v3.identity), retained);
  v4.activate();
  assert.match(await f.reader(source, dashboard), /v4-assets:/);
  assert.deepEqual(f.rows(v3.identity), retained);
  assert.deepEqual(f.db.prepare('SELECT * FROM private_projection_ready').get(), ownerMarker);
});

test('READY V4 corruption fails closed instead of hiding it behind valid V3', async t => {
  const changes = {
    'wrong marker': (f, v4) => f.db.prepare(
      "UPDATE private_projection_part SET json=? WHERE identity=? AND idx=10000")
      .run(JSON.stringify({ digest: 'e'.repeat(64) }), v4.identity),
    'wrong manifest hash': (f, v4) => f.db.prepare(
      'UPDATE private_projection_manifest SET digest=? WHERE identity=?').run('d'.repeat(64), v4.identity),
    'broken chunk': (f, v4) => f.db.prepare(
      "UPDATE private_projection_part SET json='{}' WHERE identity=? AND idx=2").run(v4.identity),
    'missing chunk': (f, v4) => f.db.prepare(
      'DELETE FROM private_projection_part WHERE identity=? AND idx=2').run(v4.identity),
    'oversized manifest': (f, v4) => f.db.prepare(
      'UPDATE private_projection_manifest SET json=? WHERE identity=?')
      .run(JSON.stringify({ padding: 'x'.repeat(70_000) }), v4.identity),
    'oversized ready marker': (f, v4) => f.db.prepare(
      'UPDATE private_projection_part SET json=? WHERE identity=? AND idx=10000')
      .run(JSON.stringify({ digest: v4.hash, padding: 'x'.repeat(128) }), v4.identity),
  };
  for (const [name, corrupt] of Object.entries(changes)) await t.test(name, async t => {
    const f = fixture(t);
    f.add('NEW_A_MEMBER_REFERENCE_V3', 'valid-v3');
    const v4 = f.add('NEW_A_MEMBER_REFERENCE_V4', 'v4');
    corrupt(f, v4);
    await assert.rejects(f.reader(source, dashboard), /invalid_member_reference/);
  });
});

test('V4 remains tied to exact source generation and complete variant inventory', async t => {
  for (const [name, alter] of [
    ['wrong owner revision', value => value.source.revision++],
    ['missing dashboard variant', value => { value.variants = value.variants.filter(row => row.item !== dashboard); }],
  ]) await t.test(name, async t => {
    const f = fixture(t);
    f.add('NEW_A_MEMBER_REFERENCE_V3', 'valid-v3');
    f.add('NEW_A_MEMBER_REFERENCE_V4', 'v4', true, alter);
    await assert.rejects(f.reader(source, dashboard), /invalid_member_reference/);
  });
  const f = fixture(t);
  f.add('NEW_A_MEMBER_REFERENCE_V4', 'v4');
  assert.equal(await f.reader({ ...source, revision: source.revision + 1 }, dashboard), null);
  f.db.prepare('DELETE FROM private_projection_ready').run();
  assert.equal(await f.reader(source, dashboard), null);
});

test('completed references preserve V3 availability and never fall back to V2', async t => {
  const f = fixture(t);
  f.add('NEW_A_MEMBER_REFERENCE_V2', 'v2');
  assert.equal(await f.reader(source, completed), null);
  const v3 = f.add('NEW_A_MEMBER_REFERENCE_V3', 'v3');
  const retained = f.rows(v3.identity);
  assert.match(await f.reader(source, completed), /v3/);
  const v4 = f.add('NEW_A_MEMBER_REFERENCE_V4', 'v4', false);
  assert.match(await f.reader(source, completed), /v3/);
  v4.activate();
  assert.match(await f.reader(source, completed), /v4/);
  assert.deepEqual(f.rows(v3.identity), retained);
  assert.equal(await f.reader(source, 'history.closed.return_priority.201'), null);
  assert.equal(reference.isMemberFreeReference(dashboard), false);
  assert.equal(reference.isMemberFreeReference(completed), true);
});

// Isolated pre-retirement contracts use the pinned test-only source snapshots.
const legacyModules = modules({ clock, legacyCloudFeatures:true });
const legacyWorker = legacyModules.load('index').default;
test('legacy contract: the real app entry point gates notification preferences by member session even for the owner',async t => {
  const f = productionFixture(t);
  f.migrate();
  f.stateDb.db.exec(loadSql('member-migrations/0007_new_a_member_push.sql'));
  f.setPolicy('enabled');
  const env = { ...f.env, CLOUD_MEMBER_AUDIENCE:'tiered' };
  const tags = {};
  for (const user of [owner,allowed,denied]) {
    const settings = await f.call('/weak_early_beta_settings.html',user,env);
    assert.equal(settings.status,200);
    assert.match(settings.headers.get('content-security-policy'), /worker-src 'self';/);
    const html = await settings.text();
    assert.match(html, /data-member-selection="v1"/);
    assert.doesNotMatch(html, /owner-loader\.js/);
    tags[user] = (await f.call(sessionPath,user,env)).headers.get('x-cloud-member-session');
    assert.match(tags[user],/^[a-f0-9]{64}$/);
  }
  const status = async (user, tag, extra = {}) => {
    const request = await f.request(preferences,user,production);
    request.headers.set('x-cloud-member-push','v1');
    if (tag) request.headers.set('x-cloud-member-session',tag);
    for (const [name,value] of Object.entries(extra)) request.headers.set(name,value);
    return legacyWorker.fetch(request,env);
  };
  for (const user of [owner,allowed,denied]) {
    assert.equal((await status(user)).status,403);
    assert.equal((await status(user,user === owner ? tags[allowed] : tags[owner])).status,403);
    assert.equal((await status(user,tags[user],{'x-cloud-member-selection':'v1'})).status,400);
    const response = await status(user,tags[user]);
    assert.equal(response.status,200);
    const value = await response.json();
    assert.equal(value.phase,'off');
    assert.equal(value.owner,user === owner);
    assert.equal(value.available,false);
    assert.equal(value.eligible,user !== denied);
    assert.equal(value.public_key,null);
    assert.equal(value.device,'absent');
    assert.equal(value.test,'none');
  }
  assert.equal(f.stateDb.db.prepare('select count(*) n from new_a_push_devices').get().n,0);
  assert.equal((await status(undefined,tags[owner])).status,401);
});


test('legacy contract: test receipts and single-use batches reach only the production gate without a login cookie',async t=>{
  const f = productionFixture(t);
  f.stateDb.db.exec(loadSql('member-migrations/0007_new_a_member_push.sql'));
  const env = {...f.env,CLOUD_MEMBER_AUDIENCE:'tiered'};
  const receipt = '/cloud-app/notify-receipt', dispatch = '/cloud-app/notify-dispatch';
  const post = (route,headers={},context=env,host=production) => legacyWorker.fetch(new Request(host+route,{
    method:'POST',headers:{'content-type':'application/json',...headers},
    body:JSON.stringify(route.startsWith(receipt) ? {stage:'clicked',proof:'e'.repeat(64)} : {token:'e'.repeat(64)})
  }),context);
  const same = { origin:production, 'sec-fetch-site':'same-origin' };
  for (const response of [await post(receipt),await post(receipt,{...same,cookie:'irrelevant=1'}),
    await post(receipt,{origin:'https://other.example'}), await post(receipt+'?v=1',same),
    await post(receipt,same,{...env,CLOUD_MEMBER_AUDIENCE:'role_only'}),
    await post(receipt,{origin:stage},setup(t).env,stage),await post(dispatch,{referer:production}),
    await post(dispatch,same),await post(dispatch,{cookie:'irrelevant=1'}),await post(dispatch+'?v=1')]) {
    assert.ok([401,403].includes(response.status),String(response.status));
  }
  assert.equal(f.stateDb.reads(),0);
  const proofNotFound = await post(receipt,same);
  assert.equal(proofNotFound.status,204);
  assert.equal(await proofNotFound.text(),'');
  assert.equal(f.stateDb.reads(),2);
  assert.ok([403,409].includes((await post(dispatch)).status));
  assert.equal(f.stateDb.reads(),4);
  assert.equal(f.memberDb.reads(),0);
  assert.equal(f.ownerDb.reads(),0);
  assert.equal(f.stateDb.db.prepare('SELECT count(*) AS n FROM new_a_push_test').get().n,0);
  assert.equal(f.stateDb.db.prepare('SELECT phase FROM new_a_push_gate').get().phase,'off');
});


test('legacy contract: V12 keeps V11 active for all tiers until all event-filter references are published together', async t => {
  assert.equal(reference.currentReferenceSchema, 'NEW_A_MEMBER_REFERENCE_V12');
  const f = fixture(t);
  const { memberServices } = legacyModules.load('new-a-member-services');
  const old = f.add('NEW_A_MEMBER_REFERENCE_V11', 'old');
  const retained = f.rows(old.identity);
  const service = memberServices({ current: async () => source, reference: f.reader,
    common: () => assert.fail('filtered history must never fall back to common rows') }, 'test');
  const fetch = (mask, generation) => service.aggregate(new Request('https://example.test/history.json?preset=defensive',
    { headers: { ...(mask === undefined ? {} : { 'x-cloud-event-filter': String(mask) }),
      ...(generation && { 'x-cloud-generation': generation }) } }), 'member', 'free');
  const before = await (await fetch()).json();
  assert.deepEqual(before.entry_rule, { monthly_sizing: true, base_shares: 100, per_order_cap_yen: 340000,
    exit_sessions: 6, max_positions: 4 });
  for (const mask of [1, 2, 3]) addEventDisplay(f.db, mask);
  const next = addEventDisplay(f.db, 0, { ready: false });
  for (const mask of [1, 2, 3]) {
    assert.equal((await fetch(mask)).status, 503);
    assert.equal(await f.reader(source, dashboard, new Set(), mask), null);
  }
  const staging = await fetch(0);
  assert.equal(staging.headers.has('x-cloud-event-filter'), false);
  assert.deepEqual(await staging.json(), before);
  next.activate();
  assert.equal((await fetch(0, before.generation)).status, 409);
  const defaultBody = await (await fetch()).json();
  assert.equal(defaultBody.rows[0].symbol, '8000');
  assert.equal(defaultBody.generation, (await (await fetch(0)).json()).generation);
  for (const mask of [0, 1, 2, 3]) {
    const body = await (await fetch(mask)).json();
    assert.deepEqual(body.entry_rule, before.entry_rule);
    assert.equal(body.rows[0].symbol, String(8000 + mask));
    assert.equal(await f.reader(source, dashboard, new Set(), mask), '<section>' + (8000 + mask) + ':return_priority</section>');
  }
  assert.deepEqual(f.rows(old.identity), retained);
});

test('legacy contract: V12 binds both tiers, probes, history, reports, charts and analytics to exactly one event filter', async t => {
  const f = setup(t, { report: reportFixture });
  for (const mask of [1, 2, 3, 0]) addEventDisplay(f.memberDb.db, mask);
  const generations = new Set();
  const report = '1.' + reportFixture.date + '.' + reportFixture.symbol;
  for (const user of [allowed, denied]) {
    const session = await legacyWorker.fetch(await f.request(sessionPath, user), f.env);
    const fetch = async (path, filter, generation, probe = false) => {
      const req = await f.request('/api/cloud/new-a-view/' + path, user);
      req.headers.set('x-cloud-member-session', session.headers.get('x-cloud-member-session'));
      req.headers.set('x-cloud-event-filter', String(filter));
      if (generation) req.headers.set('x-cloud-generation', generation);
      if (probe) req.headers.set('x-cloud-publication', 'check');
      return legacyWorker.fetch(probe ? new Request(req, { method: 'HEAD' }) : req, f.env);
    };
    for (const mask of ['', '01', '4', '-1', '1, 2', '1.0', 'none'])
      assert.equal((await fetch('history.json', mask)).status, 400);
    for (const mask of [0, 1, 2, 3]) {
      const symbol = String(8000 + mask);
      const first = await fetch('history.json?preset=defensive', mask);
      assert.equal(first.status, 200);
      assert.equal(first.headers.get('x-cloud-event-filter'), String(mask));
      const { generation, rows } = await first.json();
      assert.equal(rows[0].symbol, symbol);
      assert.equal(rows.some(row => row.symbol === reportFixture.symbol), !(mask & 1));
      assert.equal(generations.has(generation), false);
      generations.add(generation);
      const read = async path => {
        const response = await fetch(path, mask, generation);
        assert.equal(response.status, 200, path);
        assert.equal(response.headers.get('x-cloud-event-filter'), String(mask));
        const body = await response.json();
        assert.equal(body.generation, generation);
        assert.equal((await fetch(path, mask ^ 1, generation)).status, 409, path);
        return body;
      };
      const probe = await fetch('history.json?page=1', mask, undefined, true);
      assert.equal(probe.status, 204);
      assert.equal(probe.body, null);
      assert.equal(probe.headers.get('x-cloud-event-filter'), String(mask));
      assert.equal(probe.headers.get('x-cloud-generation'), generation);
      const ref = 'reference.json?item=';
      for (const preset of ['defensive', 'medium', 'return_priority']) {
        const page = await read(ref + 'history.closed.' + preset + '.1');
        assert.equal(JSON.parse(page.markup).rows[0].symbol, symbol);
        const index = await read(ref + 'history.closed.' + preset + '.index');
        assert.equal(JSON.parse(index.markup).rows[0][1], symbol);
        assert.match((await read(ref + 'analytics.overview.' + preset)).markup, new RegExp('filter=' + mask));
        assert.match((await read(ref + 'analytics.daily.' + preset)).markup, new RegExp(String(1000 + mask)));
      }
      const completedReport = ref + 'history.fundamental.defensive.' + report;
      if (mask & 1) assert.equal((await fetch(completedReport, mask, generation)).status, 403);
      else assert.equal(JSON.parse((await read(completedReport)).markup).symbol, reportFixture.symbol);
      assert.equal((await fetch(ref + 'history.fundamental.medium.' + report, mask, generation)).status, 403);
      if (user === allowed) {
        assert.equal((await read('dashboard.json')).watching[0].symbol, symbol);
        const summary = (await read('analytics.json')).presets[0].metrics;
        assert.equal(summary.net_profit, 1000 + mask);
        assert.equal(summary.win_rate_pct, mask === 3 ? null : 50);
        assert.equal((await read('chart.json?preset=medium')).rows[0].equity_yen, 1000 + mask);
        assert.equal((await read('fundamental.json?item=' + report)).symbol, reportFixture.symbol);
        assert.equal((await read(ref + dashboard)).markup, '<section>' + symbol + ':return_priority</section>');
        if (mask) assert.equal((await fetch('personal.json', mask, generation)).status, 503);
      } else {
        for (const path of [ref + dashboard, ref + 'history.1', 'dashboard.json', 'fundamental.json?item=' + report])
          assert.equal((await fetch(path, mask, generation)).status, 403);
      }
    }
  }
  assert.equal(generations.size, 8);
});
}
