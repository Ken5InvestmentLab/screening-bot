'use strict';
const { test } = require('node:test');
const assert = require('node:assert/strict');
const { DatabaseSync } = require('node:sqlite');
const { AsyncLocalStorage } = require('node:async_hooks');
const { createECDH, createHash, randomBytes } = require('node:crypto');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { modules } = require('./helpers/cloud-worker-modules.cjs');

const read = file => readFileSync(join(__dirname, '../weak-early-beta-gate', file), 'utf8');
const vars = JSON.parse(read('wrangler.jsonc')).vars;
const migration = read('member-state-migrations/0001_member_state.sql');
const origin = 'https://tentei-kyokuchi-cloud.ipo-ken5-5489.workers.dev';
const endpoint = origin + '/api/cloud/new-a-view/preferences';
const receipt = origin + '/cloud-app/notify-receipt';
const provider = 'https://push.example.invalid';
const mobile = 'Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0.0.0 Mobile Safari/537.36';
const owner = '100000000000000001', member = '100000000000000002';
const sha = value => createHash('sha256').update(value).digest('hex');
const choices = { entry: true, exit: true, rights: true, earnings: true };
const header = 'x-cloud-member-session';
const now = Date.parse('2026-12-29T10:00:00Z');

// No real credentials, accounts, provider requests, databases or subscriptions.
// These observers are confined to the VM's in-memory transport boundary.
const context = new AsyncLocalStorage();
const { load } = modules({
  clock: { get now() { return context.getStore()?.time ?? now; } },
  fetchMock: async (url, init) => {
    const state = context.getStore();
    const prefix = 'https://discord.com/api/v10/guilds/' + vars.DISCORD_GUILD_ID + '/members/';
    if (url.startsWith(prefix)) {
      const id = url.slice(prefix.length);
      state.roles.push(id);
      return state.onRole(id);
    }
    if (url.startsWith(provider + '/') && init.method === 'POST' && init.headers['Content-Encoding'] === 'aes128gcm') {
      state.posts.push(url);
      state.lastTtl = init.headers.TTL;
      return state.onPost();
    }
    state.unexpected++;
    throw new Error('network_forbidden');
  },
});
const transport = load('cloud-web-push');
const encrypt = transport.encryptPushPayload;
transport.encryptPushPayload = async (sub, body) => {
  context.getStore().payload = JSON.parse(body);
  return encrypt(sub, body);
};
const { memberPushPreferences, memberPushReceipt } = load('new-a-member-push');
const { campaignStart, campaignEnd, roleFacade } = load('new-a-role-facade');

function subscription(label) {
  return { endpoint: provider + '/send/' + label, expirationTime: null,
    keys: { auth: randomBytes(16).toString('base64url'), p256dh: createECDH('prime256v1').generateKeys().toString('base64url') } };
}
const allow = id => Response.json({ user: { id }, roles: [vars.DISCORD_ALLOWED_ROLE_IDS] });
const freeRole = id => Response.json({ user: { id }, roles: [] });
const freeMember = { subject: member, tier: 'free' };
const enroll = sub => ({ action: 'enroll', subscription: sub, choices, revision: 0 });
const action = (name, sub, revision = 1) => ({ action: name, revision, device_hash: sha(sub.endpoint) });
const selfTest = (sub, test_seq = 0, revision = 1) => ({ ...action('self_test', sub, revision), test_seq });
const setting = (sub, revision, enabled, updates = {}) => ({
  ...action('settings', sub, revision), enabled, choices: { ...choices, ...updates },
});
function fixture(t) {
  const db = new DatabaseSync(':memory:');
  db.exec('PRAGMA foreign_keys=ON');
  db.exec('CREATE TABLE old_devices (id INTEGER); INSERT INTO old_devices VALUES(123)');
  db.exec(migration);
  const state = { time: now, db, roles: [], posts: [], unexpected: 0, onRole: allow,
    onPost: () => new Response(null, { status: 201 }), sub: subscription('owner'), other: subscription('second') };
  db.function('unixepoch', () => Math.floor((state.sqlTime ?? state.time) / 1000));
  t.after(() => {
    assert.equal(state.unexpected, 0);
    assert.equal(db.prepare('SELECT id FROM old_devices').get().id, 123);
    assert.equal(db.prepare('PRAGMA integrity_check').get().integrity_check, 'ok');
    assert.equal(db.prepare('PRAGMA foreign_key_check').all().length, 0);
    db.close();
  });
  const key = createECDH('prime256v1');
  state.env = {
    ...vars, CLOUD_OWNER_ONLY_ENABLED: 'true', CLOUD_OWNER_DISCORD_ID: owner,
    SESSION_SECRET: randomBytes(32).toString('hex'), CLOUD_DISCORD_BOT_TOKEN: 'synthetic',
    CLOUD_PUSH_ALLOWED_ORIGINS: provider, CLOUD_VAPID_SUBJECT: 'https://cloud.example.invalid/',
    CLOUD_VAPID_PUBLIC_KEY: key.generateKeys().toString('base64url'),
    CLOUD_VAPID_PRIVATE_KEY: Buffer.from(key.getPrivateKey('hex').padStart(64, '0'), 'hex').toString('base64url'),
    CLOUD_DB: { prepare() { state.unexpected++; throw new Error('legacy_db_forbidden'); } },
    CLOUD_MEMBER_DB: { withSession() { state.unexpected++; throw new Error('publication_db_forbidden'); } },
    CLOUD_MEMBER_STATE_DB: { withSession(mode) {
      assert.equal(mode, 'first-primary');
      return { prepare(sql) {
        if (state.dbFail?.test(sql)) throw new Error('synthetic_unavailable');
        const stmt = db.prepare(sql);
        return { bind: (...params) => ({ first: async () => {
          await state.beforeSql?.(sql);
          return stmt.get(...params) ?? null;
        } }) };
      } };
    } },
  };
  state.pilot = () => db.prepare("UPDATE new_a_push_gate SET phase='owner_test',revision=1,updated_at_ms=? WHERE phase='off'").run(state.time - 1);
  state.phase = () => db.prepare('SELECT phase FROM new_a_push_gate').get().phase;
  state.devices = () => db.prepare('SELECT * FROM new_a_push_devices').all();
  state.trial = () => db.prepare('SELECT * FROM new_a_push_test').get();
  state.attempts = () => db.prepare('SELECT * FROM new_a_push_self_tests ORDER BY seq').all();
  state.api = async (body, options = {}) => {
    const { url = endpoint, subject = owner, tier = 'premium', method = body === undefined ? 'GET' : 'PUT' } = options;
    const headers = new Headers({ 'user-agent': mobile, [header]: sha('verified_session'), 'x-cloud-member-push': 'v1',
      ...(body === undefined ? {} : { 'content-type': 'application/json', origin }),
      ...(options.sub ? { 'x-cloud-device-hash': sha(options.sub.endpoint) } : {}), ...options.headers });
    if (options.missing) headers.delete(options.missing);
    const req = new Request(url, { method, headers, body: body === undefined ? undefined : typeof body === 'string' ? body : JSON.stringify(body) });
    const res = await memberPushPreferences(req, state.env, subject, tier);
    assert.match(res.headers.get('cache-control'), /no-store/);
    const raw = await res.text();
    for (const value of [owner, member, provider, state.payload?.proof, state.env.SESSION_SECRET, state.env.CLOUD_VAPID_PRIVATE_KEY]) {
      if (value) assert.equal(raw.includes(value), false, 'sensitive response');
    }
    return { status: res.status, data: raw && JSON.parse(raw) };
  };
  state.get = async (sub = state.sub, options = {}) => (await state.api(undefined, { sub, ...options })).data;
  state.ack = async (stage, proof = state.payload?.proof, options = {}) => {
    const req = new Request(options.url || receipt, { method: 'POST',
      headers: { origin, 'content-type': 'application/json', ...options.headers },
      body: JSON.stringify({ proof, stage, ...options.extra }) });
    return (await memberPushReceipt(req, state.env)).status;
  };
  state.begin = async () => {
    state.pilot();
    const result = await state.api(enroll(state.sub));
    assert.equal(result.status, 200);
    assert.equal(result.data.device, 'active');
    assert.equal(result.data.test, 'none');
    assert.equal(result.data.revision, 1);
    assert.equal(state.posts.length, 0);
  };
  state.send = () => state.api(action('test', state.sub));
  state.activate = () => {
    // Operator-only compare-and-set; there is deliberately no HTTP route for it.
    const sql = `UPDATE new_a_push_gate AS g SET phase='paid',revision=2,updated_at_ms=?
      WHERE singleton=1 AND phase='owner_test' AND revision=1 AND EXISTS (
        SELECT 1 FROM new_a_push_test t JOIN new_a_push_devices d ON d.device_hash=t.device_hash AND d.scope=t.scope
        WHERE t.singleton=1 AND d.test_device=1 AND d.enabled=1 AND d.revoked_at_ms IS NULL
        AND (d.expires_at_ms IS NULL OR d.expires_at_ms>?) AND d.enrolled_at_ms BETWEEN g.updated_at_ms AND t.reserved_at_ms
        AND t.status='accepted' AND t.accepted_at_ms BETWEEN t.reserved_at_ms AND ?
        AND t.clicked_at_ms BETWEEN t.reserved_at_ms AND ? AND t.display_failed_at_ms IS NULL)`;
    return db.prepare(sql).run(...Array(4).fill(state.time)).changes;
  };
  state.paid = async () => {
    await state.begin();
    assert.equal((await state.send()).status, 200);
    assert.equal(await state.ack('clicked'), 204);
    assert.equal(state.activate(), 1);
  };
  return state;
}
function check(name, fn) {
  test(name, t => {
    const state = fixture(t);
    return context.run(state, () => fn(state));
  });
}

check('fresh migration is inert, includes no old devices, and never opens paid access on phase alone', async s => {
  assert.equal(s.phase(), 'off');
  assert.deepEqual(await s.get(), { owner: true, eligible: true, phase: 'off', available: false,
    beta_until_ms: null, beta_now_ms: null, public_key: null, device: 'absent', choices, revision: 0, test: 'none' });
  assert.equal((await s.api(enroll(s.sub))).status, 403);
  s.db.exec("UPDATE new_a_push_gate SET phase='paid',revision=2");
  assert.equal((await s.get(s.other, { subject: member })).available, false);
  assert.equal((await s.api(enroll(s.other), { subject: member })).status, 403);
  assert.deepEqual(s.devices(), []);
  assert.deepEqual(s.roles, []);
  assert.deepEqual(s.posts, []);
});

check('production session, route, origin, method, request shape and small byte limits fail closed', async s => {
  s.pilot();
  for (const [options, expected] of [
    [{ missing: header }, 403], [{ missing: 'x-cloud-member-push' }, 400], [{ missing: 'origin' }, 403],
    [{ headers: { 'x-cloud-member-selection': 'v1' } }, 400], [{ headers: { 'x-cloud-device-hash': 'x' } }, 400],
    [{ headers: { 'sec-fetch-site': 'cross-site' } }, 403], [{ headers: { origin: 'https://example.invalid' } }, 403],
    [{ headers: { 'content-type': 'text/plain' } }, 415], [{ headers: { 'content-encoding': 'gzip' } }, 415],
    [{ url: endpoint + '?user=123' }, 403], [{ url: receipt }, 403], [{ method: 'DELETE' }, 405],
  ]) assert.equal((await s.api(enroll(s.sub), options)).status, expected);
  assert.equal((await s.api('[')).status, 400);
  assert.equal((await s.api('あ'.repeat(2800))).status, 413);
  assert.equal((await s.api({ ...enroll(s.sub), subject: member })).status, 400);
  assert.equal((await s.api({ ...enroll(s.sub), choices: { ...choices, exit: 1 } })).status, 400);
  assert.equal((await s.api({ ...enroll(s.sub), revision: 3 })).status, 400);
  assert.equal((await s.api(enroll({ ...s.sub, endpoint: 'https://other.invalid/foreign' }))).data.error, 'provider_not_allowed');
  assert.equal((await s.api(enroll({ ...s.sub, keys: {} }))).data.error, 'invalid_subscription');
  assert.equal((await s.api(undefined, { method: 'HEAD' })).data, '');
  s.env.CLOUD_MEMBER_STAGE_ORIGIN = 'https://stage.example.invalid';
  assert.equal((await s.api(enroll(s.sub))).status, 403);
  delete s.env.CLOUD_MEMBER_STAGE_ORIGIN;
  const state = s.env.CLOUD_MEMBER_STATE_DB;
  for (const invalid of [undefined, s.env.CLOUD_MEMBER_DB, s.env.CLOUD_DB]) {
    s.env.CLOUD_MEMBER_STATE_DB = invalid;
    assert.equal((await s.api(enroll(s.sub))).status, 503);
    assert.equal(await s.ack('clicked', sha('synthetic')), 503);
  }
  s.env.CLOUD_MEMBER_STATE_DB = state;
  s.env.CLOUD_MEMBER_DB = s.env.CLOUD_DB;
  assert.equal((await s.api(enroll(s.sub))).status, 503);
  assert.deepEqual(s.devices(), []);
  assert.deepEqual(s.roles, []);
});

check('real facade refuses a tag from another account, changed role or guest before the push handler', async s => {
  s.pilot();
  const route = (request, subject, premium, guest = false) => roleFacade(request, s.env, new Response(null, { status: 403 }), {
    identity: async () => ({ subject, discord_authorized: premium, campaignViewerOnly: guest }),
    preferences: (req, id, tier) => memberPushPreferences(req, s.env, id, tier),
  }, async () => 'enabled');
  const session = await route(new Request(origin + '/api/cloud/new-a-view/session'), owner, true);
  const request = () => new Request(endpoint, { method: 'PUT', headers: { [header]: session.headers.get(header),
    'x-cloud-member-push': 'v1', origin, 'content-type': 'application/json', 'user-agent': mobile },
    body: JSON.stringify(enroll(s.sub)) });
  assert.equal((await route(request(), member, true)).status, 403);
  assert.equal((await route(request(), owner, false)).status, 403);
  assert.equal((await route(request(), owner, false, true)).status, 403);
  assert.deepEqual(s.roles, []);
  assert.equal((await route(request(), owner, true)).status, 200);
  assert.deepEqual(s.roles, [owner]);
  assert.equal(s.devices().length, 1);
});

check('owner pilot requires Android Chrome, healthy credentials and the existing fresh managed role', async s => {
  s.pilot();
  assert.equal((await s.get()).available, true);
  for (const options of [
    { subject: member }, { tier: 'free' }, { headers: { 'user-agent': 'Chrome/141 Safari/537.36' } },
    { headers: { 'user-agent': mobile + ' EdgA/141' } }, { headers: { 'user-agent': mobile.replace('K)', 'K; wv)') } },
    { headers: { 'sec-ch-ua-platform': '"Windows"' } }, { headers: { 'sec-ch-ua': '"Chromium";v="141"' } },
  ]) {
    const status = await s.get(s.sub, options);
    assert.equal(status.available, false);
    assert.equal(status.public_key, null);
    assert.equal((await s.api(enroll(s.sub), options)).status, 403);
  }
  s.env.CLOUD_PUSH_SCHEDULER_ENABLED = 'true';
  assert.equal((await s.api(enroll(s.sub))).status, 403);
  s.env.CLOUD_PUSH_SCHEDULER_ENABLED = 'false';
  assert.deepEqual(s.roles, []);
  s.onRole = id => Response.json({ user: { id }, roles: [] });
  assert.equal((await s.api(enroll(s.sub))).status, 403);
  s.onRole = () => new Response(null, { status: 429 });
  assert.equal((await s.api(enroll(s.sub))).status, 503);
  s.onRole = () => { throw new Error('unavailable'); };
  assert.equal((await s.api(enroll(s.sub))).status, 503);
  assert.deepEqual(s.devices(), []);
  assert.deepEqual(s.posts, []);
});

check('simultaneous enrollments bind exactly one encrypted device, without a test send', async s => {
  s.pilot();
  const joined = Promise.withResolvers();
  s.onRole = async id => {
    if (s.roles.length === 2) joined.resolve();
    await joined.promise;
    return allow(id);
  };
  const pair = await Promise.all([s.api(enroll(s.sub)), s.api(enroll(s.other))]);
  assert.deepEqual(pair.map(r => r.status).sort(), [200, 409]);
  const [first, second] = pair[0].status === 200 ? [s.sub, s.other] : [s.other, s.sub];
  const [device] = s.devices();
  assert.equal(s.devices().length, 1);
  assert.equal(device.device_hash, sha(first.endpoint));
  assert.equal(device.scope, sha(JSON.stringify(['new-a-member-selection-v1', owner])));
  assert.equal(device.test_device, 1);
  for (const raw of [first.endpoint, owner, first.keys.auth, first.keys.p256dh]) {
    assert.equal(JSON.stringify(device).includes(raw), false);
  }
  assert.equal((await s.get(first)).device, 'active');
  assert.equal((await s.get(second)).available, false);
  assert.equal((await s.api(enroll(second))).status, 403);
  assert.equal((await s.api(action('test', second))).status, 403);
  assert.equal((await s.api(action('test', first), { subject: member })).status, 403);
  assert.equal((await s.api(action('test', first), { headers: { 'user-agent': 'desktop' } })).status, 403);
  assert.deepEqual(s.posts, []);
});

check('disabling the pilot during fresh enrollment prevents the insert', async s => {
  s.pilot();
  s.onRole = id => {
    s.db.exec("UPDATE new_a_push_gate SET phase='off', revision=revision+1");
    return allow(id);
  };
  assert.equal((await s.api(enroll(s.sub))).status, 409);
  assert.equal(s.devices().length, 0);
});

check('one manual reservation, token only inside the encrypted test, tap then separate operator activation', async s => {
  await s.begin();
  const started = Promise.withResolvers(), finish = Promise.withResolvers();
  s.onPost = async () => { started.resolve(); await finish.promise; return new Response(null, { status: 201 }); };
  const pending = s.send();
  await started.promise;
  assert.equal(s.trial().status, 'reserved');
  assert.equal((await s.get()).test, 'reserved');
  assert.equal((await s.send()).status, 409);
  assert.equal(s.activate(), 0);
  assert.equal(s.payload.kind, 'test');
  assert.equal(s.trial().proof_hash, sha(s.payload.proof));
  assert.equal(JSON.stringify(s.trial()).includes(s.payload.proof), false);
  assert.equal(await s.ack('received'), 204);
  assert.equal((await s.get()).test, 'received');
  finish.resolve();
  assert.equal((await pending).data.test, 'received');
  assert.equal(s.trial().status, 'accepted');
  assert.equal(await s.ack('displayed'), 204);
  assert.equal((await s.get()).test, 'displayed');
  assert.equal(s.activate(), 0);
  assert.equal((await s.api(enroll(s.other), { subject: member })).status, 403);
  assert.equal(await s.ack('clicked', sha('not a proof')), 204);
  assert.equal(s.trial().clicked_at_ms, null);
  assert.equal(await s.ack('clicked'), 204);
  assert.equal((await s.get()).test, 'clicked');
  assert.equal(s.phase(), 'owner_test');
  assert.equal((await s.get(s.other, { subject: member })).available, false);
  s.time += 100;
  assert.equal(await s.ack('clicked'), 204);
  assert.equal(s.trial().clicked_at_ms, now);
  assert.equal(await s.ack('display_failed'), 204);
  assert.equal(s.trial().display_failed_at_ms, null);
  assert.equal(s.activate(), 1);
  assert.equal(s.activate(), 0);
  assert.equal((await s.send()).status, 403);
  assert.equal((await s.get(s.other, { subject: member })).available, true);
  assert.deepEqual(s.roles, [owner, owner]);
  assert.deepEqual(s.posts, [s.sub.endpoint]);
  s.env.CLOUD_OWNER_DISCORD_ID = member;
  assert.equal((await s.get(s.other, { subject: member })).available, false);
});

check('same-origin, bounded receipts are limited to the current owner, proof and live subscription', async s => {
  await s.begin();
  assert.equal((await s.send()).data.test, 'accepted');
  const proof = s.payload.proof;
  assert.equal(await s.ack('clicked', proof, { headers: { origin: 'https://untrusted.invalid' } }), 403);
  assert.equal(await s.ack('clicked', proof, { url: receipt + '?x=1' }), 403);
  assert.equal(await s.ack('clicked', proof, { extra: { device_hash: sha(s.sub.endpoint) } }), 400);
  assert.equal(await s.ack('clicked', proof.repeat(10)), 413);
  assert.equal(await s.ack('clicked', 'invalid'), 400);
  assert.equal(await s.ack('bad_stage'), 400);
  s.env.CLOUD_OWNER_DISCORD_ID = member;
  assert.equal(await s.ack('clicked'), 204);
  s.env.CLOUD_OWNER_DISCORD_ID = owner;
  assert.equal(s.trial().clicked_at_ms, null);
  assert.equal(await s.ack('received'), 204);
  s.time += 86400001;
  assert.equal(await s.ack('clicked'), 204);
  assert.equal(s.trial().clicked_at_ms, null);
  assert.equal(s.activate(), 0);
});

check('display failure is distinct from provider acceptance and never opens paid registration', async s => {
  await s.begin();
  assert.equal((await s.send()).data.test, 'accepted');
  assert.equal(await s.ack('display_failed'), 204);
  assert.equal(await s.ack('received'), 204);
  assert.equal(await s.ack('clicked'), 204);
  assert.equal((await s.get()).test, 'display_failed');
  assert.equal(s.activate(), 0);
  assert.equal((await s.send()).status, 409);
  assert.deepEqual(s.posts, [s.sub.endpoint]);
});

for (const [response, status, ui] of [[410, 'expired', 'expired'], [400, 'rejected', 'rejected'],
  [null, 'unknown', 'unknown'], ['unverified', 'held', 'rejected']]) {
  check('single durable test result with no retries for ' + status, async s => {
    await s.begin();
    if (response === 'unverified') s.onRole = () => new Response(null, { status: 403 });
    s.onPost = () => {
      if (response === null) throw new Error('lost_after_post');
      return new Response(null, { status: response });
    };
    assert.equal((await s.send()).status, 503);
    assert.equal(s.trial().status, status);
    assert.equal(s.trial().accepted_at_ms, null);
    assert.equal((await s.get()).test, ui);
    assert.equal((await s.send()).status, 409);
    assert.equal(s.posts.length, response === 'unverified' ? 0 : 1);
    assert.deepEqual(s.roles, [owner, owner]);
    if (s.payload) assert.equal(await s.ack('clicked'), 204);
    assert.equal(s.activate(), 0);
  });
}

check('a failed result write cannot silently create another reservation or retry', async s => {
  await s.begin();
  s.dbFail = /UPDATE new_a_push_test SET status/;
  assert.equal((await s.send()).status, 503);
  s.dbFail = null;
  assert.equal(s.trial().status, 'reserved');
  s.time += 60001;
  assert.equal((await s.get()).test, 'unknown');
  assert.equal((await s.send()).status, 409);
  assert.equal(s.posts.length, 1);
});

check('revocation before final role result suppresses a reserved send and destroys the sealed endpoint', async s => {
  await s.begin();
  const started = Promise.withResolvers(), finish = Promise.withResolvers();
  s.onRole = async id => { started.resolve(); await finish.promise; return allow(id); };
  const request = s.send();
  await started.promise;
  assert.equal(s.trial().status, 'reserved');
  const removed = await s.api(action('revoke', s.sub), { tier: 'free' });
  assert.equal(removed.data.device, 'absent');
  assert.equal(removed.data.revision, 0);
  finish.resolve();
  assert.equal((await request).status, 503);
  assert.equal(s.trial().status, 'held');
  assert.equal(s.devices()[0].sealed, '');
  assert.equal(s.devices()[0].enabled, 0);
  assert.equal((await s.api(enroll(s.other))).status, 403);
  assert.equal(await s.ack('clicked'), 204);
  assert.equal(s.trial().clicked_at_ms, null);
  assert.deepEqual(s.posts, []);
});

check('paid devices are independent, versioned and removable only by their original account', async s => {
  await s.paid();
  s.time = campaignEnd;
  const options = { subject: member, headers: { 'user-agent': 'Safari' } };
  assert.equal((await s.api(enroll(s.other), { ...options, tier: 'free' })).status, 403);
  const added = await s.api(enroll(s.other), options);
  assert.equal(added.data.device, 'active');
  assert.equal(added.data.test, 'none');
  assert.equal(s.devices().length, 2);
  assert.equal((await s.get(s.other)).device, 'other');
  assert.equal((await s.get(s.other)).revision, 0);
  assert.equal((await s.get(s.sub, options)).test, 'none');
  assert.equal((await s.api(enroll(s.other))).status, 409);
  assert.equal((await s.api(action('revoke', s.other))).status, 409);
  assert.equal((await s.api(setting(s.other, 1, false))).status, 409);
  const update = await s.api(setting(s.other, 1, true, { exit: false }), options);
  assert.equal(update.data.revision, 2);
  assert.equal(update.data.choices.exit, false);
  assert.equal((await s.api(setting(s.other, 1, false), options)).status, 409);
  assert.equal((await s.get(s.other, options)).choices.exit, false);
  assert.equal((await s.get()).choices.exit, true);
  const free = { ...options, tier: 'free' };
  const roleCount = s.roles.length;
  s.onRole = () => { throw new Error('must_not_be_called'); };
  assert.equal((await s.api(setting(s.other, 2, false), free)).data.device, 'paused');
  assert.equal((await s.api(setting(s.other, 3, true), free)).status, 403);
  assert.equal((await s.api(action('revoke', s.other, 3), free)).data.device, 'absent');
  assert.equal((await s.get(s.other, free)).revision, 0);
  assert.equal((await s.api(enroll(s.other), options)).data.error, 'device_revoked');
  assert.equal((await s.api(enroll(s.other))).status, 409);
  assert.equal(s.roles.length, roleCount);
  assert.equal(s.phase(), 'paid');
  assert.equal((await s.get()).device, 'active');
  assert.deepEqual(s.posts, [s.sub.endpoint]);
});

check('expired or changed device must not receive a test or be resumed', async s => {
  s.sub.expirationTime = now + 200;
  await s.begin();
  s.time += 201;
  assert.equal((await s.get()).device, 'expired');
  assert.equal((await s.send()).status, 409);
  assert.equal((await s.api(setting(s.sub, 1, true))).status, 409);
  assert.equal((await s.api(action('revoke', s.sub))).data.device, 'absent');
  assert.deepEqual(s.posts, []);
});

check('a changed session key or mismatched subscription invalidates a registration before reservation', async s => {
  await s.begin();
  s.env.SESSION_SECRET = randomBytes(32).toString('hex');
  assert.equal((await s.get()).device, 'expired');
  assert.equal((await s.send()).status, 409);
  assert.equal((await s.api(setting(s.sub, 1, true))).status, 409);
  assert.equal(s.trial(), undefined);
  assert.deepEqual(s.roles, [owner]);
  assert.deepEqual(s.posts, []);
  assert.equal((await s.api(action('revoke', s.sub))).data.device, 'absent');
});

check('paid gate keeps the original evidence after revocation and allows a new, distinct opt-in', async s => {
  await s.paid();
  assert.equal((await s.api(action('revoke', s.sub))).data.device, 'absent');
  assert.equal((await s.api(enroll(s.sub))).data.error, 'device_revoked');
  assert.equal((await s.api(enroll(s.other))).data.device, 'active');
  assert.equal((await s.get(s.other)).test, 'none');
  assert.equal((await s.get(s.other)).phase, 'paid');
  assert.deepEqual(s.devices().map(row => row.test_device).sort(), [0, 1]);
  assert.deepEqual(s.posts, [s.sub.endpoint]);
});

check('positive settings recheck the role and gate, while off and revocation remain possible', async s => {
  await s.paid();
  const options = { subject: member };
  assert.equal((await s.api(enroll(s.other), options)).status, 200);
  assert.equal((await s.api(setting(s.other, 1, false), options)).data.device, 'paused');
  s.onRole = id => Response.json({ user: { id }, roles: [] });
  assert.equal((await s.api(setting(s.other, 2, true), options)).status, 403);
  s.onRole = id => {
    s.db.exec("UPDATE new_a_push_gate SET phase='off',revision=revision+1");
    return allow(id);
  };
  assert.equal((await s.api(setting(s.other, 2, true), options)).status, 409);
  assert.equal((await s.get(s.other, options)).device, 'paused');
  assert.equal((await s.api(action('revoke', s.other, 2), options)).data.device, 'absent');
});

check('an open beta never enables a free account on the manual Android pilot', async s => {
  s.pilot();
  s.onRole = freeRole;
  for (const subject of [owner, member]) {
    const options = { subject, tier: 'free' };
    const info = await s.get(s.sub, options);
    assert.equal(info.eligible, false);
    assert.equal(info.available, false);
    assert.equal(info.beta_until_ms, null);
    assert.equal((await s.api(enroll(s.sub), options)).status, 403);
  }
  assert.equal(s.roles.length, 0);
  assert.equal((await s.api(enroll(s.sub))).status, 403);
  assert.deepEqual(s.roles, [owner]);
  assert.deepEqual(s.devices(), []);
  assert.deepEqual(s.posts, []);
});

check('free guild members enter at the shared inclusive start only after a new request', async s => {
  assert.equal(campaignStart % 1000, 0);
  assert.equal(campaignEnd % 1000, 0);
  s.time = campaignStart - 5000;
  await s.paid();
  s.onRole = freeRole;
  s.time = campaignStart - 1;
  const initial = await s.get(s.other, freeMember);
  assert.equal(initial.eligible, false);
  assert.equal(initial.available, false);
  assert.equal(initial.public_key, null);
  assert.equal(initial.beta_now_ms, null);
  assert.equal((await s.api(enroll(s.other), freeMember)).status, 403);
  s.beforeSql = () => { s.time = campaignStart; };
  assert.equal((await s.api(enroll(s.other), freeMember)).status, 403);
  s.beforeSql = undefined;
  assert.deepEqual(s.roles, [owner, owner]);
  const open = await s.get(s.other, freeMember);
  assert.equal(open.phase, 'paid');
  assert.equal(open.eligible, true);
  assert.equal(open.available, true);
  assert.equal(open.beta_now_ms, campaignStart);
  assert.equal(open.beta_until_ms, campaignEnd);
  const saved = await s.api(enroll(s.other), freeMember);
  assert.equal(saved.status, 200);
  assert.equal(saved.data.device, 'active');
  assert.equal(saved.data.beta_until_ms, campaignEnd);
  assert.deepEqual(s.roles, [owner, owner, member]);
  assert.deepEqual(s.posts, [s.sub.endpoint]);
});

check('a signed free guild session can opt in; a campaign guest never reaches the preferences handler', async s => {
  await s.paid();
  s.onRole = freeRole;
  const seen = [];
  const route = (request, guest) => roleFacade(request, s.env, new Response(null, { status: 403 }), {
    identity: async () => ({ subject: member, discord_authorized: false, campaignViewerOnly: guest }),
    preferences: (req, subject, tier) => {
      seen.push(tier);
      return memberPushPreferences(req, s.env, subject, tier);
    },
  }, async () => 'enabled');
  for (const guest of [true, false]) {
    const session = await route(new Request(origin + '/api/cloud/new-a-view/session'), guest);
    assert.equal(session.headers.get('x-cloud-member-access'), 'premium');
    const response = await route(new Request(endpoint, { method: 'PUT',
      headers: { [header]: session.headers.get(header), origin, 'x-cloud-member-push': 'v1', 'content-type': 'application/json' },
      body: JSON.stringify(enroll(s.other)) }), guest);
    if (guest) {
      assert.equal(response.status, 403);
      assert.deepEqual(seen, []);
      assert.equal(s.devices().length, 1);
    } else {
      assert.equal(response.status, 200);
      assert.equal((await response.json()).beta_until_ms, campaignEnd);
      assert.deepEqual(seen, ['free']);
      assert.equal(s.devices().length, 2);
    }
  }
  assert.deepEqual(s.roles, [owner, owner, member]);
});

check('one fresh check per beta opt-in, edit or resume; exclusive end keeps only pause and revoke', async s => {
  await s.paid();
  s.onRole = freeRole;
  const save = (revision, enabled, updates) => s.api(setting(s.other, revision, enabled, updates), freeMember);
  assert.equal((await s.api(enroll(s.other), freeMember)).status, 200);
  assert.equal((await save(1, false)).data.device, 'paused');
  assert.equal((await save(2, true)).data.device, 'active');
  s.time = campaignEnd - 1;
  const edited = await save(3, true, { earnings: false });
  assert.equal(edited.status, 200);
  assert.equal(edited.data.beta_now_ms, campaignEnd - 1);
  assert.equal(edited.data.choices.earnings, false);
  assert.deepEqual(s.roles, [owner, owner, member, member, member]);
  s.time = campaignEnd;
  const ended = await s.get(s.other, freeMember);
  assert.equal(ended.device, 'active');
  assert.equal(ended.eligible, false);
  assert.equal(ended.available, false);
  assert.equal(ended.public_key, null);
  assert.equal(ended.beta_until_ms, null);
  assert.equal(ended.beta_now_ms, null);
  assert.equal((await save(4, true, { earnings: true })).status, 403);
  const paused = (await save(4, false, { earnings: true })).data;
  assert.equal(paused.device, 'paused');
  assert.equal(paused.choices.earnings, false, 'a pause cannot also change a category');
  assert.equal((await save(5, true)).status, 403);
  assert.equal((await s.api(action('revoke', s.other, 5), freeMember)).data.device, 'absent');
  assert.equal((await s.api(enroll(subscription('new')), freeMember)).status, 403);
  assert.deepEqual(s.roles, [owner, owner, member, member, member]);
  assert.equal((await s.get()).available, true);
  assert.equal((await s.get()).beta_until_ms, null);
  assert.deepEqual(s.posts, [s.sub.endpoint]);
});

check('a stale signed tier, changed identity or unavailable role is not a verified beta member', async s => {
  await s.paid();
  for (const [onRole, expected] of [
    [allow, 403],
    [() => Response.json({ user: { id: owner }, roles: [] }), 503],
    [() => Response.json({ user: { id: member } }), 503],
    [() => new Response(null, { status: 404 }), 503],
    [() => new Response(null, { status: 429 }), 503],
  ]) {
    s.onRole = onRole;
    assert.equal((await s.api(enroll(s.other), freeMember)).status, expected);
  }
  s.onRole = freeRole;
  assert.equal((await s.api(enroll(s.other), { subject: member })).status, 403);
  assert.equal(s.devices().length, 1);
  assert.deepEqual(s.posts, [s.sub.endpoint]);
});

check('expiry while loading preferences withdraws availability and the key; clients cannot supply a deadline', async s => {
  await s.paid();
  s.onRole = freeRole;
  s.time = campaignEnd - 1;
  s.beforeSql = sql => { if (sql.includes('FROM new_a_push_devices WHERE device_hash=?')) s.time = campaignEnd; };
  const ended = await s.get(s.other, freeMember);
  assert.equal(ended.beta_until_ms, null);
  assert.equal(ended.beta_now_ms, null);
  assert.equal(ended.public_key, null);
  assert.equal(ended.available, false);
  assert.equal(ended.eligible, false);
  const spoofed = { ...enroll(s.other), beta_now_ms: now, beta_until_ms: campaignEnd + 1000 };
  assert.equal((await s.api(spoofed, freeMember)).status, 400);
  assert.deepEqual(s.roles, [owner, owner]);
  assert.equal(s.devices().length, 1);
});

for (const boundary of ['role lookup', 'database write']) {
  check('a beta request cannot cross the exclusive end during ' + boundary, async s => {
    await s.paid();
    s.onRole = freeRole;
    const existing = subscription('existing');
    assert.equal((await s.api(enroll(existing), freeMember)).status, 200);
    const count = s.roles.length;
    const cross = async body => {
      s.time = campaignEnd - 1;
      s.sqlTime = undefined;
      s.onRole = id => {
        if (boundary === 'role lookup') s.time = campaignEnd;
        else s.sqlTime = campaignEnd;
        return freeRole(id);
      };
      const response = await s.api(body, freeMember);
      assert.equal(response.status, boundary === 'role lookup' ? 403 : 409);
    };
    await cross(enroll(s.other));
    await cross(setting(existing, 1, true, { entry: false }));
    assert.equal(s.roles.length, count + 2);
    assert.equal(s.devices().length, 2);
    const current = await s.get(existing, freeMember);
    assert.equal(current.revision, 1);
    assert.equal(current.choices.entry, true);
    assert.deepEqual(s.posts, [s.sub.endpoint]);
  });
}

function withoutSelfTest(data) {
  for (const key of ['self_test', 'test_seq', 'retry_after_ms']) assert.equal(Object.hasOwn(data, key), false);
}

const premiumMember = { subject: member, headers: { 'user-agent': 'Safari' } };
async function prepareMember(s, options = premiumMember) {
  await s.paid();
  if (options.tier === 'free') s.onRole = freeRole;
  const enrolled = await s.api(enroll(s.other), options);
  assert.equal(enrolled.status, 200);
  assert.equal(enrolled.data.self_test, 'none');
  assert.equal(enrolled.data.test_seq, 0);
  assert.equal(enrolled.data.retry_after_ms, 0);
}

check('self-test is a separate opt-in action for an active device and leaves the pilot and daily slots intact', async s => {
  await prepareMember(s);
  const pilot = s.trial(), pilotProof = s.payload.proof;
  const devices = s.devices();
  const target = sha(s.other.endpoint);
  const batch = sha('daily');
  s.db.prepare('INSERT INTO new_a_push_batches VALUES (?,?,?,NULL,?,?,2,?,?)')
    .run(batch, now, now + 30000, 'a'.repeat(36), 'b'.repeat(40), '{}', JSON.stringify([{ device_hash: target, revision: 1 }]));
  s.db.prepare('INSERT INTO new_a_push_deliveries VALUES (?,?,?,1,0,?,?)')
    .run(target, '2026-12-29', batch, 'accepted', now);
  const stable = () => ['new_a_push_gate', 'new_a_push_test', 'new_a_push_devices', 'new_a_push_batches',
    'new_a_push_deliveries'].map(name => s.db.prepare('SELECT * FROM ' + name).all());
  const snapshot = stable();
  const roles = s.roles.length;
  const sent = await s.api(selfTest(s.other), premiumMember);
  assert.equal(sent.status, 200);
  assert.equal(sent.data.test, 'none');
  assert.equal(sent.data.self_test, 'accepted');
  assert.equal(sent.data.test_seq, 1);
  assert.equal(sent.data.retry_after_ms, 60000);
  assert.equal(sent.data.revision, 1);
  assert.deepEqual(s.roles.slice(roles), [member]);
  assert.deepEqual(s.posts, [s.sub.endpoint, s.other.endpoint]);
  assert.equal(s.lastTtl, '60');
  assert.equal(s.payload.kind, 'test');
  assert.equal(s.payload.tag, 'cloud-member-device-test');
  assert.equal(s.payload.body, 'テスト通知です。タップして受信を確認してください');
  assert.notEqual(s.payload.proof, pilotProof);
  const [attempt] = s.attempts();
  assert.equal(attempt.scope, sha(JSON.stringify(['new-a-member-selection-v1', member])));
  assert.equal(attempt.proof_hash, sha(JSON.stringify(['new-a-member-self-test-v1', s.payload.proof])));
  for (const secret of [s.payload.proof, member, s.other.keys.auth, s.other.endpoint]) {
    assert.equal(JSON.stringify(attempt).includes(secret), false);
  }
  assert.equal(await s.ack('clicked', pilotProof), 204);
  assert.equal(s.attempts()[0].clicked_at_ms, null);
  for (const stage of ['received', 'displayed', 'clicked']) {
    s.time += 100;
    assert.equal(await s.ack(stage), 204);
    assert.equal((await s.get(s.other, premiumMember)).self_test, stage);
  }
  assert.equal(await s.ack('display_failed'), 204);
  assert.equal(s.attempts()[0].display_failed_at_ms, null);
  const ownerStatus = await s.get();
  assert.equal(ownerStatus.test, 'clicked');
  assert.equal(ownerStatus.self_test, 'none');
  assert.equal((await s.api(selfTest(s.sub))).data.self_test, 'accepted');
  assert.equal((await s.get()).test, 'clicked');
  assert.deepEqual(s.trial(), pilot);
  assert.deepEqual(s.devices(), devices);
  assert.deepEqual(stable(), snapshot);
});

check('no self-test before paid activation, for another account, a stopped device or malformed input', async s => {
  withoutSelfTest(await s.get());
  assert.equal((await s.api(selfTest(s.sub))).status, 403);
  await s.begin();
  withoutSelfTest(await s.get());
  assert.equal((await s.api(selfTest(s.sub))).status, 403);
  assert.equal(s.trial(), undefined);
  assert.equal((await s.send()).status, 200);
  const trial = s.trial();
  assert.equal((await s.api(selfTest(s.sub))).status, 403);
  assert.deepEqual(s.trial(), trial);
  await s.ack('clicked');
  assert.equal(s.activate(), 1);
  withoutSelfTest(await s.get(s.other, premiumMember));
  assert.equal((await s.api(selfTest(s.other), premiumMember)).status, 409);
  assert.equal((await s.api(enroll(s.other), premiumMember)).status, 200);
  const roles = s.roles.length;
  withoutSelfTest(await s.get(s.other));
  assert.equal((await s.api(selfTest(s.other))).status, 409);
  assert.equal((await s.api(selfTest(s.sub), premiumMember)).status, 409);
  for (const malformed of [
    action('self_test', s.other), { ...selfTest(s.other), proof: sha('spoofed') },
    { ...selfTest(s.other), body: 'no free text' }, { ...selfTest(s.other), subject: member },
    { ...selfTest(s.other), subscription: s.sub }, ...[-1, 0.5, '0', null, Number.MAX_SAFE_INTEGER].map(seq => selfTest(s.other, seq)),
  ]) assert.equal((await s.api(malformed, premiumMember)).status, 400);
  assert.equal((await s.api(selfTest(s.other, 1), premiumMember)).status, 409);
  assert.equal((await s.api(selfTest(s.other, 0, 2), premiumMember)).status, 409);
  assert.equal((await s.api(selfTest(s.other), { ...premiumMember, missing: header })).status, 403);
  assert.equal((await s.api(selfTest(s.other), { ...premiumMember, sub: s.sub })).status, 400);
  assert.equal((await s.api(action('test', s.other), premiumMember)).status, 403);
  const paused = await s.api(setting(s.other, 1, false), premiumMember);
  assert.equal(paused.data.device, 'paused');
  withoutSelfTest(paused.data);
  assert.equal((await s.api(selfTest(s.other, 0, 2), premiumMember)).status, 409);
  assert.equal((await s.api(action('revoke', s.other, 2), premiumMember)).status, 200);
  assert.equal((await s.api(selfTest(s.other, 0, 3), premiumMember)).status, 409);
  assert.equal(s.roles.length, roles);
  assert.equal(s.attempts().length, 0);
  assert.deepEqual(s.posts, [s.sub.endpoint]);
});

check('two tabs reaching the reservation together claim only once; stale sequence is never replayed', async s => {
  await prepareMember(s);
  const joined = Promise.withResolvers();
  let joins = 0;
  s.beforeSql = async sql => {
    if (!sql.includes('INSERT INTO new_a_push_self_tests')) return;
    if (++joins === 2) joined.resolve();
    await joined.promise;
  };
  const roles = s.roles.length;
  const run = seq => s.api(selfTest(s.other, seq), premiumMember);
  const responses = await Promise.all([run(0), run(0)]);
  s.beforeSql = undefined;
  assert.equal(joins, 2);
  assert.deepEqual(responses.map(r => r.status).sort(), [200, 409]);
  assert.equal(s.attempts().length, 1);
  assert.deepEqual(s.roles.slice(roles), [member]);
  const oldProof = s.payload.proof;
  assert.equal((await run(1)).status, 429);
  s.time += 59999;
  assert.equal((await s.get(s.other, premiumMember)).retry_after_ms, 1);
  assert.equal((await run(1)).status, 429);
  s.time++;
  assert.equal((await run(0)).status, 409);
  assert.equal((await s.get(s.other, premiumMember)).retry_after_ms, 0);
  const next = await run(1);
  assert.equal(next.status, 200);
  assert.equal(next.data.test_seq, 2);
  assert.equal(next.data.revision, 1);
  assert.notEqual(s.payload.proof, oldProof);
  assert.equal(await s.ack('clicked', oldProof), 204);
  assert.equal((await s.get(s.other, premiumMember)).self_test, 'accepted');
  assert.equal(s.attempts()[0].clicked_at_ms, s.time);
  assert.equal(s.attempts()[1].clicked_at_ms, null);
  assert.equal(await s.ack('display_failed'), 204);
  assert.equal(await s.ack('clicked'), 204);
  assert.equal((await s.get(s.other, premiumMember)).self_test, 'display_failed');
  assert.deepEqual(s.roles.slice(roles), [member, member]);
  assert.deepEqual(s.posts, [s.sub.endpoint, s.other.endpoint, s.other.endpoint]);
});

check('receipts can precede the provider response, and a repeated tap cannot replace the recorded time', async s => {
  await prepareMember(s);
  const started = Promise.withResolvers(), finish = Promise.withResolvers();
  s.onPost = async () => { started.resolve(); await finish.promise; return new Response(null, { status: 201 }); };
  const pending = s.api(selfTest(s.other), premiumMember);
  await started.promise;
  assert.equal(s.attempts()[0].status, 'reserved');
  assert.equal((await s.get(s.other, premiumMember)).self_test, 'reserved');
  assert.equal(await s.ack('received'), 204);
  assert.equal(await s.ack('displayed'), 204);
  assert.equal((await s.get(s.other, premiumMember)).self_test, 'displayed');
  assert.equal((await s.api(selfTest(s.other), premiumMember)).status, 409);
  finish.resolve();
  assert.equal((await pending).data.self_test, 'displayed');
  assert.equal(s.attempts()[0].status, 'accepted');
  assert.equal(await s.ack('clicked'), 204);
  s.time += 1000;
  assert.equal(await s.ack('clicked'), 204);
  assert.equal(s.attempts()[0].clicked_at_ms, now);
  assert.equal(s.posts.length, 2);
});

check('a changed notification revision cannot reset the test timer or transfer a stale button operation', async s => {
  await prepareMember(s);
  assert.equal((await s.api(selfTest(s.other), premiumMember)).status, 200);
  const oldProof = s.payload.proof;
  const revised = await s.api(setting(s.other, 1, true, { rights: false }), premiumMember);
  assert.equal(revised.data.revision, 2);
  assert.equal(revised.data.test_seq, 1);
  assert.equal((await s.api(selfTest(s.other, 1, 2), premiumMember)).status, 429);
  assert.equal((await s.api(selfTest(s.other, 1, 1), premiumMember)).status, 409);
  assert.equal(await s.ack('clicked', oldProof), 204);
  assert.equal(s.attempts()[0].clicked_at_ms, null);
  assert.equal((await s.api(action('revoke', s.other, 2), premiumMember)).status, 200);
  assert.equal(await s.ack('clicked', oldProof), 204);
  assert.equal(s.attempts()[0].clicked_at_ms, null);
  assert.equal(s.posts.length, 2);
});

for (const change of ['pause', 'revoke', 'proof', 'gate', 'expiry', 'reservation']) {
  check('self-test rechecks the original device and permission after a concurrent ' + change, async s => {
    await prepareMember(s);
    const started = Promise.withResolvers(), finish = Promise.withResolvers();
    s.onRole = async id => { started.resolve(); await finish.promise; return allow(id); };
    const pending = s.api(selfTest(s.other), premiumMember);
    await started.promise;
    assert.equal(s.attempts()[0].status, 'reserved');
    if (change === 'pause') assert.equal((await s.api(setting(s.other, 1, false), premiumMember)).status, 200);
    if (change === 'revoke') assert.equal((await s.api(action('revoke', s.other), premiumMember)).status, 200);
    if (change === 'proof') s.db.exec('UPDATE new_a_push_test SET clicked_at_ms=NULL');
    if (change === 'gate') s.db.exec("UPDATE new_a_push_gate SET phase='off',revision=revision+1");
    if (change === 'expiry') s.db.prepare('UPDATE new_a_push_devices SET expires_at_ms=? WHERE device_hash=?')
      .run(s.time, sha(s.other.endpoint));
    if (change === 'reservation') s.time += 60001;
    finish.resolve();
    assert.equal((await pending).status, 503);
    assert.equal(s.attempts()[0].status, 'held');
    assert.deepEqual(s.posts, [s.sub.endpoint]);
  });
}

check('free beta member can self-test while eligible, then loses the button and all sending rights at expiry', async s => {
  await prepareMember(s, freeMember);
  const count = s.roles.length;
  assert.equal((await s.api(selfTest(s.other), freeMember)).status, 200);
  assert.deepEqual(s.roles.slice(count), [member]);
  s.time = campaignEnd - 1;
  s.onRole = id => {
    s.time = campaignEnd;
    return freeRole(id);
  };
  assert.equal((await s.api(selfTest(s.other, 1), freeMember)).status, 503);
  assert.equal(s.attempts()[1].status, 'held');
  withoutSelfTest(await s.get(s.other, freeMember));
  assert.equal((await s.api(selfTest(s.other, 2), freeMember)).status, 403);
  assert.deepEqual(s.roles.slice(count), [member, member]);
  assert.deepEqual(s.posts, [s.sub.endpoint, s.other.endpoint]);
});

check('expiry in the SQL queue prevents a free member reservation and a role request', async s => {
  await prepareMember(s, freeMember);
  s.time = campaignEnd - 1;
  const count = s.roles.length;
  s.beforeSql = sql => { if (sql.includes('INSERT INTO new_a_push_self_tests')) s.sqlTime = campaignEnd; };
  assert.equal((await s.api(selfTest(s.other), freeMember)).status, 409);
  assert.equal(s.attempts().length, 0);
  assert.equal(s.roles.length, count);
  assert.deepEqual(s.posts, [s.sub.endpoint]);
});

for (const outcome of ['expired', 'rejected', 'held', 'unknown', 'receipt_write_failure']) {
  check('member self-test stores ' + outcome + ' without automatic redelivery', async s => {
    await prepareMember(s);
    const roles = s.roles.length;
    if (outcome === 'held') s.onRole = () => new Response(null, { status: 404 });
    if (outcome === 'receipt_write_failure') s.dbFail = /UPDATE new_a_push_self_tests SET status/;
    s.onPost = () => {
      if (outcome === 'unknown') throw new Error('lost_response');
      return new Response(null, { status: outcome === 'expired' ? 410 : outcome === 'rejected' ? 400 : 201 });
    };
    const send = seq => s.api(selfTest(s.other, seq), premiumMember);
    assert.equal((await send(0)).status, 503);
    s.dbFail = null;
    assert.equal(s.attempts()[0].status, outcome === 'receipt_write_failure' ? 'reserved' : outcome);
    const next = await s.get(s.other, premiumMember);
    if (outcome === 'expired') {
      assert.equal(next.device, 'expired');
      withoutSelfTest(next);
    } else {
      assert.equal(next.test_seq, 1);
      assert.equal(next.self_test, outcome === 'receipt_write_failure' ? 'reserved' : outcome === 'held' ? 'rejected' : outcome);
    }
    s.time += 60001;
    assert.equal((await send(0)).status, 409);
    if (outcome === 'expired') assert.equal((await send(1)).status, 409);
    if (outcome === 'receipt_write_failure') assert.equal((await s.get(s.other, premiumMember)).self_test, 'unknown');
    assert.deepEqual(s.roles.slice(roles), [member]);
    assert.equal(s.posts.length, outcome === 'held' ? 1 : 2);
  });
}

check('unreadable self-test ledger keeps legacy status and opt-out available without assuming a fresh test', async s => {
  await prepareMember(s);
  s.dbFail = /new_a_push_self_tests/;
  const existing = await s.get(s.other, premiumMember);
  assert.equal(existing.device, 'active');
  withoutSelfTest(existing);
  assert.equal((await s.api(selfTest(s.other), premiumMember)).status, 503);
  assert.equal((await s.api(action('revoke', s.other), premiumMember)).data.device, 'absent');
  assert.equal(s.attempts().length, 0);
  assert.deepEqual(s.posts, [s.sub.endpoint]);
});
