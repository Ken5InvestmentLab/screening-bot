const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { DatabaseSync } = require('node:sqlite');
const { test } = require('node:test');
const { modules: loadCloudModules } = require('./helpers/cloud-worker-modules.cjs');
// Historical feature contract, isolated from the deployed default.
const modules = options => loadCloudModules({ ...options, legacyCloudFeatures: true });

const { createMemberSettings, createMemberPersonalReader } = modules().load('new-a-member-storage');
const migration = fs.readFileSync(path.join(__dirname, '../weak-early-beta-gate/member-migrations/0001_new_a_member_storage.sql'), 'utf8');
const origin = 'https://member-test.example.invalid';
const url = origin + '/api/cloud/new-a-view/preferences';
const first = '111111111111111111';
const second = '222222222222222222';
const source = {
  status: 'READY', dataset_id: 'a-' + '4'.repeat(20), revision: 8,
  as_of: '2026-11-19', source_version: '3'.repeat(64),
};

function makeDb(t) {
  const sqlite = new DatabaseSync(':memory:');
  sqlite.exec('PRAGMA foreign_keys = ON');
  sqlite.exec(migration);
  t.after(() => sqlite.close());
  const db = {
    prepare(sql) {
      const statement = sqlite.prepare(sql);
      return { bind: (...params) => ({
        first: async () => statement.get(...params) ?? null,
        run: async () => ({ success: true, meta: { changes: statement.run(...params).changes } }),
      }) };
    },
  };
  const memberSettings = createMemberSettings(db, 'test-secret-member-settings');
  const settings = (request, subject, tier = 'premium') => memberSettings(request, subject, tier);
  return { db, sqlite, settings, personal: createMemberPersonalReader(db) };
}

function payload(state, theme = 'light') {
  return {
    expected_revision: state.revision, save_binding: state.save_binding,
    preferences: state.preferences, view_preferences: { ...state.view_preferences, theme },
  };
}

function save(body, headers = { origin, 'content-type': 'application/json' }) {
  return new Request(url, { method: 'PUT', headers, body: typeof body === 'string' ? body : JSON.stringify(body) });
}

test('default and saved settings isolate two authorized accounts, including across account changes', async t => {
  const { sqlite, settings } = makeDb(t);
  const initial = await (await settings(new Request(url), first)).json();
  const other = await (await settings(new Request(url), second)).json();
  assert.equal(initial.revision, 0);
  assert.equal(initial.view_preferences.theme, 'dark');
  assert.notEqual(initial.save_binding, other.save_binding);
  assert.equal((await settings(save(payload(initial)), second)).status, 409);
  assert.equal(sqlite.prepare('SELECT COUNT(*) n FROM new_a_member_settings').get().n, 0);

  const response = await settings(save(payload(initial)), first);
  assert.equal(response.status, 200);
  assert.equal(response.headers.get('cache-control'), 'private, no-store');
  const saved = await response.json();
  assert.equal(saved.revision, 1);
  assert.equal(saved.view_preferences.theme, 'light');
  assert.notEqual(saved.save_binding, initial.save_binding);
  assert.deepEqual(await (await settings(new Request(url), first)).json(), saved);
  assert.deepEqual(await (await settings(new Request(url), second)).json(), other);
  const stored = sqlite.prepare('SELECT * FROM new_a_member_settings').get();
  assert.match(stored.scope, /^[0-9a-f]{64}$/);
  assert.doesNotMatch(JSON.stringify(stored), new RegExp(first));
  assert.equal(await (await settings(new Request(url, { method: 'HEAD' }), first)).text(), '');
});

test('saved and requested legacy trial fees are fixed at zero', async t => {
  const { sqlite, settings } = makeDb(t);
  const initial = await (await settings(new Request(url), first)).json();
  const stored = await (await settings(save(payload(initial)), first)).json();
  const prior = { ...stored.preferences, cost_percent: 0.35 };
  sqlite.prepare('UPDATE new_a_member_settings SET trial_json=?').run(JSON.stringify(prior));
  const current = await (await settings(new Request(url), first)).json();
  assert.deepEqual(current, stored);
  assert.deepEqual(JSON.parse(sqlite.prepare('SELECT trial_json FROM new_a_member_settings').get().trial_json), prior);

  const previousClient = await settings(save({ ...payload(current), preferences: prior }), first);
  assert.equal(previousClient.status, 200);
  const accepted = await previousClient.json();
  assert.equal(accepted.preferences.cost_percent, 0);
  assert.equal(JSON.parse(sqlite.prepare('SELECT trial_json FROM new_a_member_settings').get().trial_json).cost_percent, 0);

  const { cost_percent, ...noFeeInput } = accepted.preferences;
  const next = await settings(save({ ...payload(accepted), preferences: noFeeInput }), first);
  assert.equal(next.status, 200);
  assert.deepEqual((await next.json()).preferences, accepted.preferences);
});

test('Free display saves preserve the stored trial and reject stale tiers and other accounts', async t => {
  const { sqlite, settings } = makeDb(t);
  const initial = await (await settings(new Request(url), first)).json();
  const adjusted = { ...initial.preferences, initial_cash_yen: 5_000_000, base_shares: 200 };
  const premium = await (await settings(save({ ...payload(initial, 'system'), preferences: adjusted }), first)).json();
  sqlite.prepare('UPDATE new_a_member_settings SET trial_json=?, requested_at=?')
    .run(JSON.stringify({ ...adjusted, cost_percent: 0.25 }), '2026-11-19T07:00:00Z');
  const trialRow = () => sqlite.prepare('SELECT trial_json, requested_at FROM new_a_member_settings').get();
  const priorTrial = trialRow();

  const free = await (await settings(new Request(url), first, 'free')).json();
  assert.equal(free.revision, premium.revision);
  assert.equal(free.view_preferences.theme, 'system');
  assert.deepEqual(free.preferences, initial.preferences);
  assert.notEqual(free.save_binding, premium.save_binding);
  assert.equal((await settings(save(payload(premium)), first, 'free')).status, 409);
  assert.equal((await settings(save(payload(free)), first)).status, 409);
  assert.equal((await settings(save(payload(free)), second, 'free')).status, 409);
  for (const preferences of [adjusted, { ...free.preferences, cost_percent: 1 }]) {
    assert.equal((await settings(save({ ...payload(free), preferences }), first, 'free')).status, 400);
  }
  const result = await settings(save(payload(free, 'light')), first, 'free');
  assert.equal(result.status, 200);
  const saved = await result.json();
  assert.equal(saved.revision, free.revision + 1);
  assert.equal(saved.view_preferences.theme, 'light');
  assert.deepEqual(saved.preferences, initial.preferences);
  assert.deepEqual(trialRow(), priorTrial);
  assert.equal((await settings(save(payload(free)), first, 'free')).status, 409);
  const restored = await (await settings(new Request(url), first)).json();
  assert.equal(restored.view_preferences.theme, 'light');
  assert.deepEqual(restored.preferences, adjusted);
  assert.equal((await (await settings(new Request(url), second, 'free')).json()).revision, 0);
});

test('one CAS wins, the written revision keeps its durable trial request and an old save cannot overwrite it', async t => {
  const { sqlite, settings } = makeDb(t);
  const initial = await (await settings(new Request(url), first)).json();
  const replies = await Promise.all([
    settings(save(payload(initial, 'light')), first),
    settings(save(payload(initial, 'system')), first),
  ]);
  assert.deepEqual(replies.map(reply => reply.status).sort(), [200, 409]);
  const stored = sqlite.prepare('SELECT revision, requested_at FROM new_a_member_settings').get();
  assert.equal(stored.revision, 1);
  assert.ok(Number.isFinite(Date.parse(stored.requested_at)));
  assert.equal((await settings(save(payload(initial)), first)).status, 409);
});

test('only JSON, current origin, the verified session and allowed settings may write', async t => {
  const { sqlite, settings } = makeDb(t);
  const initial = await (await settings(new Request(url), first)).json();
  assert.equal((await settings(save(payload(initial), {}), first)).status, 403);
  assert.equal((await settings(save(payload(initial), { origin }), first)).status, 415);
  assert.equal((await settings(save(' '.repeat(8200)), first)).status, 413);
  assert.equal((await settings(save({ ...payload(initial), subject: second }), first)).status, 400);
  assert.equal((await settings(save({ ...payload(initial), view_preferences: { ...initial.view_preferences, theme: 'arbitrary' } }), first)).status, 400);
  assert.equal((await settings(save(payload(initial)), 'invalid')).status, 401);
  assert.equal(sqlite.prepare('SELECT COUNT(*) n FROM new_a_member_settings').get().n, 0);
});

test('personal metrics must match account, accepted settings revision, and exact dataset generation', async t => {
  const { sqlite, personal, settings } = makeDb(t);
  const initial = await (await settings(new Request(url), first)).json();
  const saved = await (await settings(save(payload(initial)), first)).json();
  const scope = sqlite.prepare('SELECT scope FROM new_a_member_settings').get().scope;
  const metrics = { net_profit: 3500, max_drawdown_pct: -3, trade_count: 2, win_rate_pct: 50 };
  sqlite.prepare('INSERT INTO new_a_member_results VALUES (?,?,?,?,?,?,?)').run(scope, saved.revision,
    source.dataset_id, source.revision, source.as_of, source.source_version, JSON.stringify(metrics));
  assert.deepEqual(JSON.parse(JSON.stringify(await personal(first, source))), metrics);
  assert.equal(await personal(second, source), null);
  assert.equal(await personal(first, { ...source, revision: 9 }), null);
  sqlite.prepare('UPDATE new_a_member_results SET metrics_json=?').run(JSON.stringify({ ...metrics, owner_notes: 'private' }));
  assert.equal(await personal(first, source), null);
  sqlite.prepare('UPDATE new_a_member_results SET metrics_json=?').run(JSON.stringify(metrics));
  sqlite.prepare('UPDATE new_a_member_settings SET trial_json=?')
    .run(JSON.stringify({ ...saved.preferences, cost_percent: 0.25 }));
  assert.equal(await personal(first, source), null);
  assert.equal((await settings(save(payload(saved, 'system')), first)).status, 200);
  assert.equal(await personal(first, source), null);
});

const selectHeader = { 'x-cloud-member-selection': 'v1', 'x-cloud-member-session': 'synthetic-session' };
const choice = { preset: 'medium', event_filter: 3 };
const initialChoice = { preset: 'return_priority', event_filter: 0 };
const selectRequest = () => new Request(url, { headers: selectHeader });
const selectBody = (state, selection = choice) => ({
  expected_revision: state.revision, selection, save_binding: state.save_binding,
});
const selectSave = (body, headers = {}) => save(body, { origin, 'content-type': 'application/json', ...selectHeader, ...headers });

test('all twelve level and event choices survive a fresh client without changing display, trial or personal results', async t => {
  const { db, sqlite, settings, personal } = makeDb(t);
  const prior = await (await settings(new Request(url), first)).json();
  const displayInput = payload(prior);
  displayInput.view_preferences.trial_preset = 'defensive';
  displayInput.preferences = { ...prior.preferences, initial_cash_yen: 3_000_000 };
  const display = await (await settings(save(displayInput), first)).json();
  const trial = sqlite.prepare('SELECT * FROM new_a_member_settings').get();
  const metrics = { net_profit: 3000, max_drawdown_pct: -4, trade_count: 2, win_rate_pct: 50 };
  sqlite.prepare('INSERT INTO new_a_member_results VALUES (?,?,?,?,?,?,?)').run(trial.scope, trial.revision,
    source.dataset_id, source.revision, source.as_of, source.source_version, JSON.stringify(metrics));
  let current = await (await settings(selectRequest(), first)).json();
  assert.equal(current.revision, 0);
  assert.deepEqual(current.selection, initialChoice);
  assert.deepEqual(current.display, { revision: display.revision, view_preferences: display.view_preferences });
  assert.deepEqual(Object.keys(current).sort(), ['display', 'revision', 'save_binding', 'selection']);
  assert.notEqual(prior.save_binding, current.save_binding);
  assert.doesNotMatch(JSON.stringify(current), /initial_cash_yen|3000000/);
  for (const preset of ['medium', 'defensive', 'return_priority']) {
    for (const event_filter of [0, 1, 2, 3]) {
      const selection = { preset, event_filter };
      const reply = await settings(selectSave(selectBody(current, selection)), first);
      assert.equal(reply.status, 200);
      assert.equal(reply.headers.get('cache-control'), 'private, no-store');
      const saved = await reply.json();
      assert.deepEqual(Object.keys(saved).sort(), ['revision', 'save_binding', 'selection']);
      assert.deepEqual(saved.selection, selection);
      assert.equal(saved.revision, current.revision + 1);
      assert.notEqual(saved.save_binding, current.save_binding);
      const secondDevice = createMemberSettings(db, 'test-secret-member-settings');
      const restored = await (await secondDevice(selectRequest(), first, 'premium')).json();
      assert.deepEqual(restored, { ...saved, display: current.display });
      current = restored;
    }
  }
  assert.deepEqual(sqlite.prepare('SELECT * FROM new_a_member_settings WHERE scope=?').get(trial.scope), trial);
  assert.deepEqual(await (await settings(new Request(url), first)).json(), display);
  assert.deepEqual(JSON.parse(JSON.stringify(await personal(first, source))), metrics);
  const only = sqlite.prepare('SELECT * FROM new_a_member_settings WHERE scope<>?').all(trial.scope);
  assert.equal(only.length, 1);
  assert.deepEqual(JSON.parse(only[0].trial_json), prior.preferences);
  assert.deepEqual(JSON.parse(only[0].view_json), current.selection);
  assert.doesNotMatch(JSON.stringify(only), new RegExp(first));
  assert.equal((await settings(save(payload(display, 'system')), first)).status, 200);
  const reopened = await (await settings(selectRequest(), first)).json();
  assert.equal(reopened.display.view_preferences.theme, 'system');
  assert.deepEqual(reopened.selection, current.selection);
  assert.equal(reopened.save_binding, current.save_binding);
});

test('selection binding rejects another account, tier, or settings form; exactly one writer wins a stale-tab race', async t => {
  const { sqlite, settings } = makeDb(t);
  const firstState = await (await settings(selectRequest(), first)).json();
  const other = await (await settings(selectRequest(), second)).json();
  const initial = await (await settings(new Request(url), first)).json();
  const body = selectBody(firstState);
  assert.notEqual(firstState.save_binding, other.save_binding);
  assert.equal((await settings(selectSave(body), second)).status, 409);
  assert.equal((await settings(selectSave(body), first, 'free')).status, 409);
  assert.equal((await settings(selectSave(selectBody(initial)), first)).status, 409);
  assert.equal((await settings(save({ ...payload(initial), save_binding: firstState.save_binding }), first)).status, 409);
  assert.equal((await settings(save(body), first)).status, 400);
  assert.equal((await settings(selectSave(payload(initial)), first)).status, 400);
  assert.equal(sqlite.prepare('SELECT COUNT(*) n FROM new_a_member_settings').get().n, 0);
  const otherChoice = { preset: 'defensive', event_filter: 1 };
  const [a, b] = await Promise.all([body, selectBody(firstState, otherChoice)].map(value => settings(selectSave(value), first)));
  assert.deepEqual([a.status, b.status].sort(), [200, 409]);
  const winner = a.ok ? choice : otherChoice;
  const downgraded = await (await settings(selectRequest(), first, 'free')).json();
  assert.deepEqual(downgraded.selection, winner);
  assert.equal(downgraded.revision, 1);
  assert.equal((await settings(selectSave(selectBody(downgraded)), first)).status, 409);
  const restored = await settings(selectSave(selectBody(downgraded, initialChoice)), first, 'free');
  assert.equal(restored.status, 200);
  assert.equal((await settings(selectSave(body), first)).status, 409);
  assert.deepEqual((await (await settings(selectRequest(), first)).json()).selection, initialChoice);
  assert.deepEqual(await (await settings(selectRequest(), second)).json(), other);
});

test('selection writes require the signed session path, JSON, exact fields, numeric mask, and same origin', async t => {
  const { sqlite, settings } = makeDb(t);
  const current = await (await settings(selectRequest(), first)).json();
  const body = selectBody(current);
  assert.equal((await settings(selectRequest(), 'invalid')).status, 401);
  assert.equal((await settings(selectSave(body, { 'x-cloud-member-selection': 'v2' }), first)).status, 400);
  assert.equal((await settings(selectSave(body, { 'x-cloud-member-session': '' }), first)).status, 403);
  assert.equal((await settings(selectSave(body, { origin: 'https://other.example.invalid' }), first)).status, 403);
  assert.equal((await settings(selectSave(body, { 'sec-fetch-site': 'cross-site' }), first)).status, 403);
  assert.equal((await settings(selectSave(body, { 'content-type': 'text/plain' }), first)).status, 415);
  assert.equal((await settings(selectSave('x'.repeat(8193)), first)).status, 413);
  assert.equal((await settings(selectSave('{'), first)).status, 400);
  for (const selection of [null, [], {}, { ...choice, preset: 'balanced' }, { ...choice, subject: second },
    ...[-1, 4, 1.5, true, '2', null].map(event_filter => ({ ...choice, event_filter }))]) {
    assert.equal((await settings(selectSave({ ...body, selection }), first)).status, 400);
  }
  assert.equal((await settings(selectSave({ ...body, subject: second }), first)).status, 400);
  assert.equal(sqlite.prepare('SELECT COUNT(*) n FROM new_a_member_settings').get().n, 0);
});

test('selection writes use one D1 run per attempt and never recreate missing rows from a stale revision', async t => {
  const { db, sqlite } = makeDb(t);
  const writes = [];
  const settings = createMemberSettings({
    prepare(sql) {
      if (/^SELECT/.test(sql)) return db.prepare(sql);
      assert.doesNotMatch(sql, /RETURNING|SELECT/i);
      writes.push(sql.split(' ')[0]);
      return { bind: (...args) => ({ run: () => db.prepare(sql).bind(...args).run() }) };
    },
  }, 'test-secret-member-settings');
  const read = async () => (await settings(selectRequest(), first, 'premium')).json();
  const put = state => settings(selectSave(selectBody(state)), first, 'premium');
  const zero = await read();
  const inserted = await put(zero);
  assert.equal(inserted.status, 200);
  assert.equal((await put(zero)).status, 409);
  const one = await inserted.json();
  const updated = await put(one);
  assert.equal(updated.status, 200);
  const two = await updated.json();
  assert.equal(two.revision, 2);
  assert.equal((await put(one)).status, 409);
  sqlite.exec('DELETE FROM new_a_member_settings');
  assert.equal((await put(two)).status, 409);
  assert.equal((await read()).revision, 0);
  assert.deepEqual(writes, ['INSERT','INSERT','UPDATE','UPDATE','UPDATE']);
});

test('a denied or unconfirmed D1 selection write exposes only its stage, never a receipt or an automatic retry', async t => {
  const { settings } = makeDb(t);
  const zero = await (await settings(selectRequest(), first)).json();
  const one = await (await settings(selectSave(selectBody(zero)), first)).json();
  for (const [state, error] of [[zero, 'selection_insert_unavailable'], [one, 'selection_update_unavailable']]) {
    for (const result of [null, {success:false, meta:{changes:0}}, {success:true}, {success:true, meta:{changes:2}}]) {
      let attempts = 0;
      const attempt = createMemberSettings({
        prepare: () => ({ bind: () => ({ run: async () => {
          attempts++;
          if (!result) throw Error('synthetic D1 rejection containing private details');
          return result;
        } }) }),
      }, 'test-secret-member-settings');
      const response = await attempt(selectSave(selectBody(state)), first, 'premium');
      assert.equal(response.status, 503);
      assert.equal(response.headers.get('cache-control'), 'private, no-store');
      assert.deepEqual(await response.json(), {error});
      assert.equal(attempts, 1);
    }
  }
});

test('bad display data cannot erase the selection; corrupt selection is never shown as the default', async t => {
  const { sqlite, settings } = makeDb(t);
  const initial = await (await settings(new Request(url), first)).json();
  await settings(save(payload(initial)), first);
  const current = await (await settings(selectRequest(), first)).json();
  await settings(selectSave(selectBody(current)), first);
  sqlite.exec("UPDATE new_a_member_settings SET view_json='{}' WHERE json_extract(view_json,'$.theme') IS NOT NULL");
  const selected = await (await settings(selectRequest(), first)).json();
  assert.equal(selected.display, null);
  assert.deepEqual(selected.selection, choice);
  sqlite.exec("UPDATE new_a_member_settings SET view_json='{}'");
  await assert.rejects(settings(selectRequest(), first), /invalid_member_selection/);
  assert.deepEqual((await (await settings(selectRequest(), second)).json()).selection, initialChoice);
});

test('verified account switches and session renewal restore only that account, including when a save response was lost', async t => {
  const { db, sqlite } = makeDb(t);
  // The temporary guest role exists only on the public path. Requests stay
  // inside the network-disabled role facade and in-memory database.
  const site = 'https://tentei-kyokuchi-cloud.ipo-ken5-5489.workers.dev';
  const env = {
    CLOUD_OWNER_ONLY_ENABLED: 'true', CLOUD_MEMBER_VIEW_ENABLED: 'true', CLOUD_MEMBER_AUDIENCE: 'tiered',
    DISCORD_GUILD_ID: '1479418833352785944',
    DISCORD_ALLOWED_ROLE_IDS: '1487089073385373828', SESSION_SECRET: 'selection-synthetic-secret',
  };
  const { roleFacade } = modules({ clock: { now: Date.parse('2026-12-29T10:00:00Z') } }).load('new-a-role-facade');
  const account = (subject, guest = false) => {
    const services = {
      identity: async () => ({ subject, discord_authorized: !guest, campaignViewerOnly: guest }),
      preferences: createMemberSettings(db, env.SESSION_SECRET),
    };
    return (name, init) => roleFacade(new Request(site + '/api/cloud/new-a-view/' + name, init), env,
      new Response(null, { status: 403 }), services, async () => 'enabled');
  };
  const clientA = account(first);
  const clientB = account(second);
  const headers = { ...selectHeader, 'x-cloud-member-session': (await clientA('session')).headers.get('x-cloud-member-session') };
  const read = await clientA('preferences', { headers });
  assert.equal(read.status, 200);
  const state = await read.json();
  assert.equal((await clientB('preferences', { headers })).status, 403);
  assert.equal((await clientA('preferences', { headers: { 'x-cloud-member-selection': 'v1' } })).status, 403);
  const send = { method: 'PUT', headers: { ...headers, origin: site, 'content-type': 'application/json' },
    body: JSON.stringify(selectBody(state)) };
  assert.equal((await clientB('preferences', send)).status, 403);
  assert.equal((await account(first, true)('preferences', send)).status, 403);
  assert.equal(sqlite.prepare('SELECT COUNT(*) n FROM new_a_member_settings').get().n, 0);
  // A lost receipt is resolved by a read on a new client, not by overwriting the row.
  await clientA('preferences', send);
  const reconnected = account(first);
  const fresh = { ...headers, 'x-cloud-member-session': (await reconnected('session')).headers.get('x-cloud-member-session') };
  const recovered = await (await reconnected('preferences', { headers: fresh })).json();
  assert.equal(recovered.revision, 1);
  assert.deepEqual(recovered.selection, choice);
  assert.equal((await clientA('preferences', send)).status, 409);
  const other = { ...headers, 'x-cloud-member-session': (await clientB('session')).headers.get('x-cloud-member-session') };
  assert.deepEqual((await (await clientB('preferences', { headers: other })).json()).selection, initialChoice);
  sqlite.exec("UPDATE new_a_member_settings SET view_json='{}'");
  assert.equal((await reconnected('preferences', { headers: fresh })).status, 503);
});
