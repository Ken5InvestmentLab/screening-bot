const { test } = require('node:test');
const assert = require('node:assert/strict');
const { createHash } = require('node:crypto');
const { DatabaseSync } = require('node:sqlite');
const fs = require('node:fs');
const path = require('node:path');
const { modules } = require('./helpers/cloud-worker-modules.cjs');
const loaded = modules();
const origin = 'https://example.invalid';
const subject = '111111111111111111';

test('nonzero event filters are rejected before reading a source', async () => {
  let reads = 0;
  const service = loaded.load('new-a-member-services').memberServices({
    current: async () => { reads++; return null; },
  }, 'fixture-secret');
  for (const filter of ['1', '2', '3', 'bogus', '00']) {
    const response = await service.aggregate(new Request(origin + '/api/cloud/new-a-view/dashboard.json', {
      headers: { 'x-cloud-event-filter': filter },
    }), subject, 'premium');
    assert.equal(response.status, 400);
    assert.equal(reads, 0);
  }
  assert.equal((await service.aggregate(new Request(origin + '/api/cloud/new-a-view/dashboard.json'), subject, 'premium')).status, 503);
  assert.equal(reads, 1);
});

test('historical filter values are preserved while disabled and after preset updates', async t => {
  const db = new DatabaseSync(':memory:');
  t.after(() => db.close());
  db.exec(fs.readFileSync(path.join(__dirname, '../weak-early-beta-gate/member-migrations/0001_new_a_member_storage.sql'), 'utf8'));
  const scope = createHash('sha256').update(JSON.stringify(['new-a-member-selection-v1', subject])).digest('hex');
  db.prepare('INSERT INTO new_a_member_settings VALUES (?,1,?,?,?)')
    .run(scope, '{}', JSON.stringify({ preset: 'medium', event_filter: 3 }), '2026-12-29T00:00:00Z');
  const adapter = { prepare(sql) {
    const statement = db.prepare(sql);
    return { bind: (...params) => ({
      first: async () => statement.get(...params) ?? null,
      run: async () => ({ success: true, meta: { changes: statement.run(...params).changes } }),
    }) };
  } };
  const settings = loaded.load('new-a-member-storage').createMemberSettings(adapter, 'fixture-secret');
  const headers = { 'x-cloud-member-selection': 'v1', 'x-cloud-member-session': 'fixture' };
  const url = origin + '/api/cloud/new-a-view/preferences';
  const initial = await (await settings(new Request(url, { headers }), subject, 'premium')).json();
  assert.equal(initial.selection.event_filter, 0);
  const put = filter => settings(new Request(url, { method: 'PUT', headers: {
    ...headers, origin, 'content-type': 'application/json',
  }, body: JSON.stringify({ expected_revision: initial.revision, save_binding: initial.save_binding,
    selection: { preset: 'defensive', event_filter: filter } }) }), subject, 'premium');
  assert.equal((await put(3)).status, 400);
  assert.equal(db.prepare('SELECT revision FROM new_a_member_settings').get().revision, 1);
  const saved = await put(0);
  assert.equal(saved.status, 200);
  assert.equal((await saved.json()).selection.event_filter, 0);
  assert.deepEqual(JSON.parse(db.prepare('SELECT view_json FROM new_a_member_settings').get().view_json),
    { preset: 'defensive', event_filter: 3 });
});

test('push entry points stop before reading environment or dispatch dependencies', async () => {
  const noAccess = new Proxy({}, { get() { throw new Error('unexpected environment access'); } });
  const { pushApi } = loaded.load('cloud-push');
  const response = await pushApi(new Request(origin + '/api/cloud/push-config'), noAccess, noAccess);
  assert.equal(response.status, 410);
  assert.equal((await response.json()).reason, 'push_disabled');
  const dispatch = loaded.load('cloud-push-dispatch');
  assert.equal((await dispatch.dispatchPersonalDeviceTest(new Request(origin), noAccess)).status, 'disabled');
  assert.equal((await dispatch.dispatchPersonalCandidate(new Request(origin), noAccess, 'event')).status, 'disabled');
  assert.equal((await dispatch.dispatchBackgroundPersonalCandidate(noAccess, 'event')).status, 'disabled');
  const noCall = async () => { throw new Error('unexpected dispatch dependency'); };
  const scheduled = await loaded.load('cloud-push-scheduler').runScheduledPersonalNotifications(
    { cron: '0 23 * * *', scheduledTime: Date.now() }, noAccess, Date.now(), { importInput: noCall, runBatch: noCall });
  assert.equal(scheduled.status, 'disabled');
  const owner = await loaded.load('new-a-owner-notice-queue').runNewAOwnerNoticeQueue(
    noAccess, { cron: '0 23 * * *', scheduledTime: Date.now() }, {}, Date.now(),
    { readRecipient: noCall, dispatch: noCall, readReceipt: noCall });
  assert.equal(owner.status, 'disabled');
  assert.equal(owner.queued, 0);
  assert.equal(owner.arrival_confirmed, false);
});

test('authenticated legacy push routes cannot send or register', async () => {
  const env = { SESSION_SECRET: 'fixture-only-secret-long-enough', DISCORD_ALLOWED_ROLE_IDS: 'role', CLOUD_DB: { prepare() { throw new Error('unexpected storage access'); } } };
  const gate = loaded.load('shared-report-gate').__test;
  const sec = Math.floor(Date.now() / 1000);
  const session = await gate.createSession({ sub: subject, accessToken: 'fixture', exp: sec+86400, tokenExp: sec+3600,
    roleCheckedAt: sec, roles: [] }, env.SESSION_SECRET);
  const api = loaded.load('cloud-api').cloudApi;
  const request = (endpoint, method = 'GET') => new Request(origin + '/api/cloud/' + endpoint, {
    method, headers: { cookie: '__Host-report_gate_session=' + encodeURIComponent(session), origin,
      'content-type': 'application/json' }, ...(method === 'POST' ? { body: '{}' } : {}) });
  assert.equal((await api(request('push-config'), env)).status, 410);
  assert.equal((await api(request('push-subscriptions', 'POST'), env)).status, 410);
  assert.equal((await api(request('push-subscriptions/device', 'DELETE'), env)).status, 410);
  const result = await (await api(request('notifications/personal-test', 'POST'), env)).json();
  assert.equal(result.status, 'disabled');
  assert.equal(result.arrival_confirmed, false);
});

test('legacy preferences and dry-run remain compatible without any push transport', async t => {
  const db = new DatabaseSync(':memory:');
  t.after(() => db.close());
  const dir = path.join(__dirname, '../weak-early-beta-gate/migrations');
  for (const file of fs.readdirSync(dir).filter(f => f.endsWith('.sql')).sort()) db.exec(fs.readFileSync(path.join(dir, file), 'utf8'));
  const statements = [], requests = [];
  const adapter = { prepare(sql) {
    statements.push(sql);
    const stmt = db.prepare(sql);
    return { values: [], bind(...values) { this.values = values; return this; },
      async first() { return stmt.get(...this.values) ?? null; },
      async all() { return { success: true, results: stmt.all(...this.values) }; },
      async run() { return { success: true, meta: { changes: Number(stmt.run(...this.values).changes) } }; } };
  } };
  const current = modules({ fetchMock: async url => {
    requests.push(String(url));
    assert.match(String(url), /^https:\/\/discord[.]com\/api\/users\/@me\/guilds\/guild\/member$/);
    return Response.json({ roles: ['role'] });
  } });
  const env = { CLOUD_DB: adapter, SESSION_SECRET: 'fixture-only-secret-long-enough', DISCORD_ALLOWED_ROLE_IDS: 'role',
    DISCORD_GUILD_ID: 'guild', CLOUD_PUSH_MEMBERSHIP_POLICY: 'whop_managed_discord_role' };
  const gate = current.load('shared-report-gate').__test;
  const sec = Math.floor(Date.now() / 1000);
  const session = await gate.createSession({ sub: subject, accessToken: 'fixture', exp: sec+86400, tokenExp: sec+3600,
    roleCheckedAt: sec, roles: [] }, env.SESSION_SECRET);
  const api = current.load('cloud-api');
  const request = (route, method, body) => new Request(origin + '/api/cloud/' + route, { method,
    headers: { cookie: '__Host-report_gate_session=' + encodeURIComponent(session), origin,
      'content-type': 'application/json' }, body: JSON.stringify(body) });
  const prefs = { max_price: 1000, exit_endpoint: 'd6_open', base_shares: 100, cost_percent: 0,
    notifications: { new_detection: true, reminder: false } };
  const saved = await api.cloudApi(request('preferences', 'PUT', prefs), env);
  assert.equal(saved.status, 200);
  const member = await api.cloudMemberId(subject);
  assert.deepEqual(JSON.parse(db.prepare('SELECT preferences_json FROM cloud_member_preferences WHERE member_id = ?').get(member).preferences_json), prefs);
  const revision = 'a'.repeat(64);
  const event = { signal_id: 'private-signal', kind: 'new_detection', detection_date: '2026-12-30',
    adapter_version: 'cloud-ledger-v1', source_ledger_revision: revision, signal_actual_close: 900,
    signal_price_status: 'verified', endpoints: { d5_close: { date: '2027-01-08' }, d6_open: { date: '2027-01-12' } } };
  db.prepare('INSERT INTO cloud_notification_events VALUES (?, ?, ?, ?)').run('private-key', JSON.stringify(event),
    '2026-12-30T00:00:00.000Z', revision);
  const response = await api.cloudApi(request('notifications/dry-run', 'POST', {}), env);
  assert.equal(response.status, 200);
  const result = await response.json();
  assert.equal(result.sent, 0);
  assert.equal(result.delivery_mode, 'dry_run');
  assert.equal(result.results[0].status, 'would_send');
  assert.equal(db.prepare('SELECT status FROM cloud_notification_deliveries WHERE member_id = ?').get(member).status, 'dry_run_eligible');
  assert.ok(statements.some(sql => sql.includes('cloud_notification_scan_progress')));
  assert.ok(!statements.some(sql => sql.includes('cloud_push_dispatch_receipts')));
  assert.ok(requests.length >= 1);
});
