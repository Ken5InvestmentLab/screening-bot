'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { runInNewContext } = require('node:vm');
const { createECDH, createDecipheriv, createHash, hkdfSync, randomBytes, webcrypto } = require('node:crypto');
const { modules } = require('./helpers/cloud-worker-modules.cjs');

const vars = JSON.parse(fs.readFileSync(path.join(__dirname, '../weak-early-beta-gate/wrangler.jsonc'), 'utf8')).vars;
const owner = '100000000000000001', member = '100000000000000002';
const origin = 'https://push.example.invalid';
const hash = value => createHash('sha256').update(value).digest('hex');
const approve = async () => true;
const daily = {
  v: 1, kind: 'daily', title: '天底極致 Cloud 2.0', tag: 'cloud-daily-2027-01-04',
  body: '1/4（月）\n仮想保有開始候補 2件（開始日は権利落ち日 1件）\n仮想保有終了予定 1件\n権利付最終日 1件（権利落ち 1/5）\n決算発表予定 1件',
};
const testNotice = proof => ({
  v: 1, kind: 'test', title: daily.title, body: 'テスト通知です。タップして受信を確認してください',
  tag: 'cloud-member-device-test', proof,
});

// No real provider, credentials, identities, D1 or network. The browser and
// signing key pairs exist only in this test process.
function fixture() {
  const signing = createECDH('prime256v1'), browser = createECDH('prime256v1');
  const env = {
    ...vars, CLOUD_DB: {}, CLOUD_MEMBER_DB: {}, CLOUD_OWNER_ONLY_ENABLED: 'true',
    CLOUD_MEMBER_STATE_DB: { withSession() { throw new Error('unexpected storage access'); } },
    CLOUD_OWNER_DISCORD_ID: owner, CLOUD_DISCORD_BOT_TOKEN: randomBytes(24).toString('hex'),
    SESSION_SECRET: randomBytes(32).toString('hex'), CLOUD_PUSH_ALLOWED_ORIGINS: origin,
    CLOUD_VAPID_PUBLIC_KEY: signing.generateKeys().toString('base64url'),
    CLOUD_VAPID_PRIVATE_KEY: Buffer.from(signing.getPrivateKey('hex').padStart(64, '0'), 'hex').toString('base64url'),
    CLOUD_VAPID_SUBJECT: 'https://cloud.example.invalid/',
  };
  const sub = {
    endpoint: origin + '/send/' + randomBytes(24).toString('hex'), expirationTime: null,
    keys: { auth: randomBytes(16).toString('base64url'), p256dh: browser.generateKeys().toString('base64url') },
  };
  const clock = { now: Date.parse('2026-12-29T07:00:00Z') };
  const state = { clock, browser, env, sub, calls: [], roles: [env.DISCORD_ALLOWED_ROLE_IDS], status: 201 };
  const mock = async (url, init) => {
    const target = new URL(url);
    if (target.origin === 'https://discord.com') {
      state.calls.push('role');
      state.role = { url, init };
      clock.now += state.roleDelay ?? 0;
      if (state.roleError) throw new Error(env.CLOUD_DISCORD_BOT_TOKEN);
      if (state.roleStatus) return new Response('unavailable', { status: state.roleStatus });
      return Response.json({ user: { id: state.identity || target.pathname.split('/').at(-1) }, roles: state.roles });
    }
    state.calls.push('push');
    state.push = { url, init };
    if (state.throwAfterPost) throw new Error(sub.endpoint);
    state.provider = new Response('private provider diagnostics', { status: state.status, headers: state.providerHeaders });
    return state.provider;
  };
  const worker = modules({ fetchMock: mock, clock });
  state.core = worker.load('new-a-member-push-core');
  state.campaign = worker.load('new-a-role-facade');
  state.load = worker.load;
  return state;
}

// Fetch the real install resource through the isolated Worker, then simulate
// push events without credentials, a browser subscription or any live fetch.
async function simulatedDisplay(f, receipts = []) {
  const { memberRouteCandidate } = f.load('new-a-role-integration');
  const request = new Request(new URL('/cloud-app/notify-sw.js', vars.CLOUD_VAPID_SUBJECT));
  const response = await memberRouteCandidate(request, f.env, new Response(null, { status: 401 }), {});
  assert.equal(response.status, 200);
  const hooks = {}, shown = [];
  const self = {
    addEventListener(name, handler) { hooks[name] = handler; },
    registration: { showNotification: async (title, options) => shown.push({ title, ...options }) },
  };
  runInNewContext(await response.text(), { self, fetch: async (path, init) => {
    receipts.push({ path, method: init.method, credentials: init.credentials, ...JSON.parse(init.body) });
    return new Response(null, { status: 204 });
  } });
  return async value => {
    const pending = [];
    shown.length = 0;
    hooks.push({ data: { json: () => value }, waitUntil: promise => pending.push(promise) });
    await Promise.all(pending);
    return shown.map(item => item.body);
  };
}

// Independent test receiver decrypts only messages encrypted for our own
// transient test subscription, using Node's standard Web Push primitives.
function delivered(browser, sub, bytes) {
  const data = Buffer.from(bytes);
  assert.equal(data.readUInt32BE(16), 4096);
  assert.equal(data[20], 65);
  const sender = data.subarray(21, 86);
  const secret = browser.computeSecret(sender);
  const context = Buffer.concat([Buffer.from('WebPush: info\0'), browser.getPublicKey(), sender]);
  const material = hkdfSync('sha256', secret, Buffer.from(sub.keys.auth, 'base64url'), context, 32);
  const key = hkdfSync('sha256', material, data.subarray(0, 16), 'Content-Encoding: aes128gcm\0', 16);
  const nonce = hkdfSync('sha256', material, data.subarray(0, 16), 'Content-Encoding: nonce\0', 12);
  const decipher = createDecipheriv('aes-128-gcm', key, nonce);
  decipher.setAuthTag(data.subarray(-16));
  const plain = Buffer.concat([decipher.update(data.subarray(86, -16)), decipher.final()]);
  assert.equal(plain.at(-1), 2);
  return JSON.parse(plain.subarray(0, -1));
}

test('the four choices require exact booleans, including an explicit all-off selection', async () => {
  const { core, calls } = fixture();
  const off = { entry: false, exit: false, rights: false, earnings: false };
  for (const choices of [off, { ...off, entry: true, earnings: true }])
    assert.deepEqual({ ...core.parseChoices(choices) }, choices);
  for (const bad of [null, [], true, {}, { ...off, rights: 'false' }, { ...off, extra: true }, { ...off, exit: 1 }])
    assert.equal(core.parseChoices(bad), null);
  const proofs = Array.from({ length: 32 }, () => core.randomProof());
  assert.equal(new Set(proofs).size, proofs.length);
  for (const proof of proofs) assert.match(proof, /^[a-f0-9]{64}$/);
  assert.equal(await core.pushScope(member), hash(JSON.stringify(['new-a-member-selection-v1', member])));
  await assert.rejects(core.pushScope(123), /invalid_subject/);
  assert.deepEqual(calls, []);
});

test('preflight checks the actual VAPID pair and isolated production policy without network access', async () => {
  const { env, core, calls } = fixture();
  assert.equal(await core.pushConfigured(env), true);
  for (const state of [undefined, env.CLOUD_DB, env.CLOUD_MEMBER_DB, {}]) {
    assert.equal(await core.pushConfigured({ ...env, CLOUD_MEMBER_STATE_DB: state }), false);
  }
  assert.equal(await core.pushConfigured({ ...env, CLOUD_PUSH_ALLOWED_ORIGINS: origin + ', https://backup.example.invalid' }), true);
  const overrides = {
    CLOUD_DB: null, CLOUD_MEMBER_DB: env.CLOUD_DB, CLOUD_MEMBER_STAGE_ORIGIN: 'https://stage.example.invalid',
    CLOUD_MEMBER_VIEW_ENABLED: 'false', CLOUD_MEMBER_AUDIENCE: 'role_only', CLOUD_OWNER_ONLY_ENABLED: 'false',
    CLOUD_PUSH_MEMBERSHIP_POLICY: 'whop_api', CLOUD_PUSH_AUDIENCE: 'authenticated', CLOUD_PUSH_MODE: 'personal_test',
    CLOUD_PUSH_REGISTRATION_ENABLED: 'false', CLOUD_NEW_A_OWNER_PUSH_ENABLED: 'true', CLOUD_PUSH_SCHEDULER_ENABLED: 'true',
    DISCORD_ALLOWED_ROLE_IDS: 'not-the-paid-role', DISCORD_GUILD_ID: '', SESSION_SECRET: '', CLOUD_OWNER_DISCORD_ID: '',
    CLOUD_DISCORD_BOT_TOKEN: '', CLOUD_VAPID_SUBJECT: 'http://cloud.example.invalid/',
    CLOUD_VAPID_PRIVATE_KEY: randomBytes(32).toString('base64url'), CLOUD_VAPID_PUBLIC_KEY: 'bad',
  };
  for (const [key, bad] of Object.entries(overrides))
    assert.equal(await core.pushConfigured({ ...env, [key]: bad }), false, key);
  for (const bad of ['', '*', 'https://*.example.invalid', 'https://localhost', 'https://127.0.0.1', 'https://.example.invalid',
    origin + '/path', origin + ':8443', origin + ',http://bad.invalid'])
    assert.equal(await core.pushConfigured({ ...env, CLOUD_PUSH_ALLOWED_ORIGINS: bad }), false);
  assert.deepEqual(calls, []);
});

test('device ciphertext is randomized and binds subscription, account, VAPID key and endpoint hash', async () => {
  const { core, env, sub, calls, clock } = fixture();
  sub.endpoint += 'z'.repeat(1600) + '?value=abc';
  sub.expirationTime = clock.now + 60000;
  const first = await core.sealDevice(env, member, sub);
  const other = await core.sealDevice(env, member, sub);
  assert.notEqual(first.sealed, other.sealed);
  assert.equal(first.scope, await core.pushScope(member));
  assert.equal(first.device_hash, hash(sub.endpoint));
  assert.equal(first.expires_at, sub.expirationTime);
  for (const secret of [member, sub.endpoint, sub.keys.auth, sub.keys.p256dh, env.SESSION_SECRET])
    assert.equal(JSON.stringify(first).includes(secret), false);
  const { sealed, device_hash, scope } = first;
  const opened = await core.openDevice(env, scope, device_hash, sealed);
  assert.equal(opened.subject, member);
  assert.equal(opened.expires_at, sub.expirationTime);
  assert.deepEqual({ ...opened.subscription }, { endpoint: sub.endpoint, ...sub.keys });
  const tampered = sealed.slice(0, 41) + (sealed[41] === 'a' ? 'b' : 'a') + sealed.slice(42);
  for (const args of [
    [env, await core.pushScope(owner), device_hash, sealed], [env, scope, hash('other'), sealed],
    [{ ...env, SESSION_SECRET: 'rotated' }, scope, device_hash, sealed],
    [{ ...env, CLOUD_VAPID_PUBLIC_KEY: sub.keys.p256dh }, scope, device_hash, sealed],
    [{ ...env, CLOUD_PUSH_ALLOWED_ORIGINS: 'https://other.example.invalid' }, scope, device_hash, sealed],
    [env, scope, device_hash, tampered], [env, scope, device_hash, '1.' + 'a'.repeat(5000)],
  ]) await assert.rejects(core.openDevice(...args), { message: 'invalid_device' });
  clock.now = sub.expirationTime;
  assert.equal((await core.sendMemberPush(env, first, daily, approve)).status, 'expired');
  assert.deepEqual(calls, []);
});

test('unapproved providers and malformed or expired subscriptions are rejected before storage', async () => {
  const { env, core, sub, calls, clock } = fixture();
  const badEndpoints = [origin, origin + '/', origin + '/token#', origin + ':8443/device',
    'http://push.example.invalid/token', 'https://user@push.example.invalid/device', origin + '.bad.invalid/token',
    origin + '/secret token', origin + '/' + 'x'.repeat(2050)];
  for (const invalid of [...badEndpoints.map(endpoint => ({ ...sub, endpoint })), null, {}, { ...sub, private: 'extra' },
    { ...sub, expirationTime: clock.now }, { ...sub, expirationTime: 'tomorrow' },
    { ...sub, keys: { ...sub.keys, auth: 'abc' } }, { ...sub, keys: { ...sub.keys, p256dh: 'abc' } }])
    await assert.rejects(core.sealDevice(env, member, invalid), { message: 'invalid_device' });
  assert.deepEqual(calls, []);
});

test('a verified free account is distinguished from unavailable Discord credentials or identity', async () => {
  const f = fixture();
  const { core, env, sub, calls } = f;
  const device = await core.sealDevice(env, owner, sub);
  assert.equal(await core.freshPaid(env, owner), true);
  f.roles = [];
  assert.equal(await core.freshPaid(env, owner), false);
  for (const change of [{ roles: undefined }, { roles: null }, { roles: [false] }, { identity: member }, { roleStatus: 401 },
    { roleStatus: 302 }, { roleStatus: 307 }, { roleStatus: 403 }, { roleStatus: 404 },
    { roleStatus: 429 }, { roleStatus: 503 }, { roleError: true }]) {
    Object.assign(f, { identity: owner, roles: [env.DISCORD_ALLOWED_ROLE_IDS], roleStatus: null }, change);
    await assert.rejects(core.freshPaid(env, owner), { message: 'fresh_membership_unavailable' });
    await assert.rejects(core.freshPushEligibility(env, owner), { message: 'fresh_membership_unavailable' });
    calls.length = 0;
    assert.equal((await core.sendMemberPush(env, device, daily, approve)).status, 'held');
    assert.deepEqual(calls, ['role']);
  }
});

test('beta membership uses a single fresh lookup inside both campaign boundaries', async () => {
  const f = fixture();
  const { core, env, clock, calls, campaign: { campaignStart: start, campaignEnd: end } } = f;
  f.roles = [];
  for (const [at, elapsed, expected] of [
    [start - 1, 0, 'ineligible'], [start - 1, 1, 'ineligible'], [start, 0, 'beta'],
    [end - 2, 1, 'beta'], [end - 1, 1, 'ineligible'], [end, 0, 'ineligible'],
    [end + 1, 0, 'ineligible'], [end - 1, -1, 'ineligible'],
  ]) {
    clock.now = at;
    f.roleDelay = elapsed;
    calls.length = 0;
    assert.equal(await core.freshPushEligibility(env, member), expected);
    assert.deepEqual(calls, ['role']);
  }
  f.roleDelay = 0;
  clock.now = start;
  f.roles = ['100000000000000009'];
  assert.equal(await core.freshPushEligibility(env, member), 'beta');
  f.roles = [env.DISCORD_ALLOWED_ROLE_IDS];
  for (const at of [start - 1, start, end, end + 1]) {
    clock.now = at;
    assert.equal(await core.freshPushEligibility(env, member), 'premium');
  }
});

test('beta sends stop across role or reservation delays and never qualify an unpaid pilot', async () => {
  const f = fixture();
  const { core, env, sub, clock, calls, campaign: { campaignStart: start, campaignEnd: end } } = f;
  const device = await core.sealDevice(env, member, sub);
  const pilot = await core.sealDevice(env, owner, sub);
  f.roles = [];
  assert.equal((await core.sendMemberPush(env, pilot, testNotice(core.randomProof()), approve)).status, 'held');
  assert.deepEqual(calls, ['role']);
  for (const [at, roleDelay, recheckDelay, expected] of [
    [start - 1, 1, 0, ['role']], [end - 1, 1, 0, ['role']], [end, 0, 0, ['role']],
    [end - 2, 1, 1, ['role', 'recheck']], [end - 3000, 0, 3001, ['role', 'recheck']],
  ]) {
    calls.length = 0;
    clock.now = at;
    f.roleDelay = roleDelay;
    const result = await core.sendMemberPush(env, device, daily, async () => {
      calls.push('recheck');
      clock.now += recheckDelay;
      return true;
    });
    assert.equal(result.status, 'held');
    assert.deepEqual(calls, expected);
  }
  assert.equal(f.push, undefined);
});

test('beta TTL accounts for all reads and transit, while premium remains unchanged at cutoff', async () => {
  const f = fixture();
  const { core, env, sub, clock, calls, campaign: { campaignStart: start, campaignEnd: end } } = f;
  const device = await core.sealDevice(env, member, sub);
  const pilot = await core.sealDevice(env, owner, sub);
  f.roles = [];
  for (const [at, roleDelay, recheckDelay, ttl] of [
    [start, 0, 0, 300], [end - 308000, 0, 0, 300], [end - 307999, 0, 0, 299],
    [end - 20000, 1000, 2000, 9], [end - 9000, 0, 0, 1],
    [end - 8999, 0, 0, 0], [end - 1, 0, 0, 0],
  ]) {
    clock.now = at;
    f.roleDelay = roleDelay;
    calls.length = 0;
    const result = await core.sendMemberPush(env, device, daily, async subject => {
      calls.push('recheck');
      clock.now += recheckDelay;
      return subject === member;
    });
    assert.equal(result.status, 'accepted');
    assert.deepEqual(calls, ['role', 'recheck', 'push']);
    assert.equal(f.push.init.headers.TTL, String(ttl));
    assert.deepEqual(delivered(f.browser, sub, f.push.init.body), daily);
  }
  clock.now = end;
  calls.length = 0;
  assert.equal((await core.sendMemberPush(env, device, daily, approve)).status, 'held');
  assert.deepEqual(calls, ['role']);
  f.roles = [env.DISCORD_ALLOWED_ROLE_IDS];
  for (const [target, payload] of [[device, daily], [pilot, testNotice(core.randomProof())]]) {
    clock.now = end - 1;
    calls.length = 0;
    const result = await core.sendMemberPush(env, target, payload, async () => { clock.now = end; return true; });
    assert.equal(result.status, 'accepted');
    assert.deepEqual(calls, ['role', 'push']);
    assert.equal(f.push.init.headers.TTL, '300');
  }
});

test('each authorized POST is encrypted for the exact device, with fresh role and final reservation read', async () => {
  const f = fixture();
  const { env, sub, calls, core, browser, clock } = f;
  for (const [subject, payload] of [[member, daily], [owner, testNotice(core.randomProof())],
    [owner, { ...daily, body: '1/4（月）\n決算発表予定 1000件' }]]) {
    calls.length = 0;
    const device = await core.sealDevice(env, subject, sub);
    const result = await core.sendMemberPush(env, device, payload, async restoredSubject => {
      calls.push('recheck');
      return restoredSubject === subject;
    });
    assert.deepEqual({ ...result }, { status: 'accepted', reason: 'provider_accepted_not_arrival' });
    assert.deepEqual(calls, ['role', 'recheck', 'push']);
    assert.equal(f.role.url, 'https://discord.com/api/v10/guilds/' + env.DISCORD_GUILD_ID + '/members/' + subject);
    assert.equal(f.role.init.cache, 'no-store');
    assert.equal(f.role.init.redirect, 'manual');
    assert.ok(f.role.init.headers.Authorization === 'Bot ' + env.CLOUD_DISCORD_BOT_TOKEN);
    assert.equal(f.push.url, sub.endpoint);
    assert.equal(f.provider.bodyUsed, true);
    const { init } = f.push;
    assert.equal(init.method, 'POST');
    assert.equal(init.cache, 'no-store');
    assert.equal(init.redirect, 'manual');
    assert.ok(init.signal instanceof AbortSignal);
    assert.equal(init.headers['Content-Encoding'], 'aes128gcm');
    assert.equal(init.headers['Content-Type'], 'application/octet-stream');
    assert.equal(init.headers.Urgency, payload.kind === 'test' ? 'high' : 'normal');
    assert.equal(init.headers.TTL, '300');
    const [, jwt, key] = /^vapid t=(.+), k=(.+)$/.exec(init.headers.Authorization);
    assert.equal(key, env.CLOUD_VAPID_PUBLIC_KEY);
    const [header, claims, signature] = jwt.split('.');
    assert.deepEqual(JSON.parse(Buffer.from(claims, 'base64url')), {
      aud: origin, sub: env.CLOUD_VAPID_SUBJECT, exp: Math.floor(clock.now / 1000) + 3600,
    });
    const pub = await webcrypto.subtle.importKey('raw', Buffer.from(key, 'base64url'),
      { name: 'ECDSA', namedCurve: 'P-256' }, false, ['verify']);
    assert.equal(await webcrypto.subtle.verify({ name: 'ECDSA', hash: 'SHA-256' }, pub,
      Buffer.from(signature, 'base64url'), Buffer.from(header + '.' + claims)), true);
    assert.deepEqual(delivered(browser, sub, init.body), payload);
    assert.equal(Buffer.from(init.body).includes(payload.proof || payload.body), false);
  }
});

test('test sends require the owner and an exact receipt template, daily allows only date and counts', async () => {
  const { core, env, sub, calls } = fixture();
  const device = await core.sealDevice(env, member, sub);
  const testDevice = await core.sealDevice(env, owner, sub);
  const payload = testNotice(core.randomProof());
  assert.equal((await core.sendMemberPush(env, device, payload, approve)).status, 'held');
  for (const bad of [{ ...payload, proof: 'bad' }, { ...payload, body: 'other' }, { ...payload, url: sub.endpoint },
    { ...daily, proof: payload.proof }, { ...daily, title: member }, { ...daily, tag: 'cloud-daily-2027-01-05' },
    { ...daily, body: '1/4（月）' }, { ...daily, body: '1/4（月）\n権利落ち日 0件' },
    { ...daily, body: '1/4（月）\n権利落ち日 1件\n権利落ち日 1件' }, { ...daily, body: '1/4（月）\n仮想保有開始候補 1001件' },
    { ...daily, body: daily.body + '\n' + member }])
    assert.equal((await core.sendMemberPush(env, testDevice, bad, approve)).status, 'held');
  assert.equal((await core.sendMemberPush(env, testDevice, payload)).status, 'held');
  assert.deepEqual(calls, []);
});

test('member test verifies once, sends only the fixed encrypted template and matches the service worker proof', async () => {
  const f = fixture();
  const { core, env, sub, browser, clock, calls, campaign: { campaignEnd: end } } = f;
  const receipts = [];
  const display = await simulatedDisplay(f, receipts);
  const device = await core.sealDevice(env, member, sub);
  clock.now = end;
  const proof = core.randomProof();
  const result = await core.sendMemberSelfTest(env, device, proof, async subject => {
    calls.push('recheck');
    return subject === member;
  });
  assert.deepEqual({ ...result }, { status: 'accepted', reason: 'provider_http_201_wns_unspecified' });
  assert.deepEqual(calls, ['role', 'recheck', 'push']);
  assert.equal(f.push.url, sub.endpoint);
  const { init } = f.push;
  assert.equal(init.headers.TTL, '60');
  assert.equal(init.headers.Urgency, 'high');
  assert.equal(init.headers['Content-Encoding'], 'aes128gcm');
  assert.equal(init.redirect, 'manual');
  assert.ok(!Buffer.from(init.body).includes(proof) && !JSON.stringify(init.headers).includes(proof));
  const message = delivered(browser, sub, init.body);
  assert.deepEqual(message, testNotice(proof));
  assert.deepEqual(await display(message), [message.body]);
  assert.deepEqual(receipts, ['received', 'displayed'].map(stage => ({
    path: '/cloud-app/notify-receipt', method: 'POST', credentials: 'omit', stage, proof,
  })));
  calls.length = 0;
  assert.equal((await core.sendMemberPush(env, device, message, approve, 'self_test')).status, 'held');
  assert.deepEqual(calls, []);
});

test('member test cannot take arbitrary text, bypass the reservation or select another account', async () => {
  const f = fixture();
  const { core, env, sub, calls } = f;
  const device = await core.sealDevice(env, member, sub);
  const proof = core.randomProof();
  for (const bad of [undefined, null, '', 'A'.repeat(64), proof + '0', testNotice(proof), daily,
    { proof, body: 'untrusted' }, { toJSON() { return proof; } }])
    assert.equal((await core.sendMemberSelfTest(env, device, bad, approve)).status, 'held');
  assert.equal((await core.sendMemberSelfTest(env, device, proof)).status, 'held');
  const other = { ...device, scope: await core.pushScope(owner) };
  assert.equal((await core.sendMemberSelfTest(env, other, proof, approve)).status, 'held');
  assert.deepEqual(calls, []);
  for (const verify of [subject => subject === owner, () => false, () => 1,
    () => { throw new Error(sub.endpoint); }, () => { f.clock.now += 30001; return true; }]) {
    calls.length = 0;
    const result = await core.sendMemberSelfTest(env, device, proof, async subject => {
      calls.push('recheck');
      return verify(subject);
    });
    assert.equal(result.status, 'held');
    assert.match(result.reason, /^[a-z_]{1,100}$/);
    assert.deepEqual(calls, ['role', 'recheck']);
  }
  assert.equal(f.push, undefined);
});

test('free self-test uses the same beta boundaries, including expiration during either last read', async () => {
  const f = fixture();
  const { core, env, sub, calls, clock, campaign: { campaignStart: start, campaignEnd: end } } = f;
  const device = await core.sealDevice(env, member, sub);
  f.roles = [];
  for (const [at, roleDelay, recheckDelay, ttl, rechecked] of [
    [start - 1, 1, 0, null, false], [start, 0, 0, 60, true], [end - 68000, 0, 0, 60, true],
    [end - 22000, 2000, 1000, 11, true], [end - 1, 0, 0, 0, true],
    [end - 2, 1, 1, null, true], [end - 1, 1, 0, null, false], [end, 0, 0, null, false],
  ]) {
    clock.now = at;
    f.roleDelay = roleDelay;
    calls.length = 0;
    const result = await core.sendMemberSelfTest(env, device, core.randomProof(), async subject => {
      calls.push('recheck');
      clock.now += recheckDelay;
      return subject === member;
    });
    assert.equal(result.status, ttl === null ? 'held' : 'accepted');
    assert.deepEqual(calls, ['role', ...(rechecked ? ['recheck'] : []), ...(ttl === null ? [] : ['push'])]);
    if (ttl !== null) assert.equal(f.push.init.headers.TTL, String(ttl));
  }
});

test('member test refuses unavailable identities and revoked devices, and never retries an uncertain POST', async () => {
  const f = fixture();
  const { core, env, calls, sub, clock } = f;
  const device = await core.sealDevice(env, member, sub);
  for (const change of [{ roles: undefined }, { identity: owner }, { roleStatus: 404 }, { roleStatus: 429 },
    { roleStatus: 503 }, { roleError: true }]) {
    Object.assign(f, { identity: member, roles: [], roleStatus: null, roleError: false }, change);
    calls.length = 0;
    const result = await core.sendMemberSelfTest(env, device, core.randomProof(), async () => {
      calls.push('recheck');
      return true;
    });
    assert.equal(result.status, 'held');
    assert.deepEqual(calls, ['role']);
  }
  f.roleError = false;
  const expiring = await core.sealDevice(env, member, { ...sub, expirationTime: clock.now + 1 });
  calls.length = 0;
  assert.equal((await core.sendMemberSelfTest(env, expiring, core.randomProof(), async () => {
    clock.now += 1;
    return true;
  })).status, 'expired');
  assert.deepEqual(calls, ['role']);
  calls.length = 0;
  f.throwAfterPost = true;
  const result = await core.sendMemberSelfTest(env, device, core.randomProof(), approve);
  assert.deepEqual({ ...result }, { status: 'unknown', reason: 'delivery_outcome_unknown_no_auto_retry' });
  assert.deepEqual(calls, ['role', 'push']);
});

test('candidate warnings and the next ex-date survive encryption and the real service worker', async () => {
  const f = fixture();
  const { env, sub, browser, core, calls } = f;
  const device = await core.sealDevice(env, member, sub);
  const display = await simulatedDisplay(f);
  const examples = [
    daily, { ...daily, body: '1/4（月）\n仮想保有開始候補 1件' },
    { ...daily, body: '1/4（月）\n仮想保有開始候補 1000件（開始日は権利落ち日 1000件）' },
    { ...daily, tag: 'cloud-daily-2026-12-30', body: '12/30（水）\n権利付最終日 1件（権利落ち 1/4）' },
    { ...daily, tag: 'cloud-daily-2027-01-08', body: '1/8（金）\n権利付最終日 2件（権利落ち 1/12）' },
    { ...daily, tag: 'cloud-daily-2026-05-01', body: '5/1（金）\n権利付最終日 4件（権利落ち 5/7）' },
    { ...daily, tag: 'cloud-daily-2027-04-30', body: '4/30（金）\n権利付最終日 1000件（権利落ち 5/6）' },
  ];
  for (const payload of examples) {
    calls.length = 0;
    assert.equal((await core.sendMemberPush(env, device, payload, approve)).status, 'accepted', payload.body);
    assert.deepEqual(calls, ['role', 'push']);
    const restored = delivered(browser, sub, f.push.init.body);
    assert.deepEqual(restored, payload);
    assert.deepEqual(await display(restored), [payload.body]);
  }
});

test('server and service worker both reject legacy, malformed, duplicated or identifying notice lines', async () => {
  const f = fixture();
  const { env, sub, core, calls } = f;
  const device = await core.sealDevice(env, member, sub);
  const display = await simulatedDisplay(f);
  const invalid = [
    '仮想保有開始候補 1件（開始日は権利落ち日 2件）', '仮想保有開始候補 2件（開始日は権利落ち日 0件）',
    '仮想保有開始候補 2件（開始日は権利落ち日 01件）', '仮想保有開始候補 1件（開始日は権利落ち日 1件） 余分',
    '仮想保有開始候補 1件（開始日は権利落ち日 1件）\n仮想保有開始候補 2件',
    '仮想保有終了予定 1件（開始日は権利落ち日 1件）', '権利落ち日 1件', '権利付最終日 1件',
    '権利付最終日 1件（権利落ち 1/5）\n権利付最終日 2件（権利落ち 1/5）',
    '権利付最終日 1件（権利落ち 1/5）\n仮想保有終了予定 1件',
    '権利付最終日 0件（権利落ち 1/5）', '権利付最終日 1001件（権利落ち 1/5）',
    '権利付最終日 1件（権利落ち 1/5） 7128', '権利付最終日 1件（権利落ち 1/5）\n7128',
    '決算発表予定 1件（権利落ち 1/5）', '仮想保有開始候補 1件\n権利落ち日 1件',
    ...['1/3', '1/4', '1/9', '1/10', '1/12', '1/32', '0/5', '01/5', '1/05', '1/5 ', '2027/1/5']
      .map(date => '権利付最終日 1件（権利落ち ' + date + '）'),
  ].map(line => ({ ...daily, body: '1/4（月）\n' + line }));
  invalid.push(
    { ...daily, tag: 'cloud-daily-2027-01-09', body: '1/9（土）\n権利付最終日 1件（権利落ち 1/12）' },
    { ...daily, tag: 'cloud-daily-2027-02-26', body: '2/26（金）\n権利付最終日 1件（権利落ち 2/29）' },
    { ...daily, tag: 'cloud-daily-2027-02-29', body: '2/29（月）\n権利付最終日 1件（権利落ち 3/2）' },
    { ...daily, tag: 'cloud-daily-2026-12-30', body: '12/30（水）\n権利付最終日 1件（権利落ち 1/7）' },
  );
  for (const payload of invalid) {
    assert.equal((await core.sendMemberPush(env, device, payload, approve)).status, 'held', payload.body);
    assert.deepEqual(await display(payload), [], payload.body);
  }
  assert.deepEqual(calls, []);
});

test('the server requires the exact next published market session, even for plausible weekdays', async () => {
  const { core, env, sub, calls } = fixture();
  const device = await core.sealDevice(env, member, sub);
  for (const [day, label, wrong] of [
    ['2027-01-04', '1/4（月）', '1/6'], ['2026-12-30', '12/30（水）', '12/31'],
    ['2027-01-08', '1/8（金）', '1/11'], ['2026-05-01', '5/1（金）', '5/6'],
    ['2027-04-30', '4/30（金）', '5/7'], ['2027-12-30', '12/30（木）', '1/4'],
  ]) {
    const payload = { ...daily, tag: 'cloud-daily-' + day, body: label + '\n権利付最終日 1件（権利落ち ' + wrong + '）' };
    assert.equal((await core.sendMemberPush(env, device, payload, approve)).status, 'held', day);
  }
  assert.deepEqual(calls, []);
});

test('stale role, role errors, changed choices, revoked or expired devices and uncertain reads stop before POST', async () => {
  const f = fixture();
  const { core, env, sub, calls, clock } = f;
  clock.now = f.campaign.campaignEnd;
  const device = await core.sealDevice(env, member, sub);
  const send = callback => core.sendMemberPush(env, device, daily, callback);
  for (const change of [{ roles: [] }, { identity: owner }, { roleStatus: 429 }, { roleError: true }]) {
    Object.assign(f, { roles: [env.DISCORD_ALLOWED_ROLE_IDS], identity: member, roleStatus: null }, change);
    calls.length = 0;
    const result = await send(async () => { calls.push('recheck'); return true; });
    assert.equal(result.status, 'held');
    assert.deepEqual(calls, ['role']);
  }
  f.roleError = false;
  for (const recheck of [async () => false, async () => 1, async () => { throw new Error(sub.endpoint); },
    async () => { throw new Error('expired_subscription'); }, async () => { clock.now -= 5; return true; },
    async () => { clock.now += 30001; return true; }, async () => { env.CLOUD_PUSH_ALLOWED_ORIGINS = 'https://other.invalid'; return true; }]) {
    calls.length = 0;
    const result = await send(recheck);
    assert.equal(result.status, 'held');
    assert.match(result.reason, /^[a-z_]{1,100}$/);
    assert.deepEqual(calls, ['role']);
  }
  env.CLOUD_PUSH_ALLOWED_ORIGINS = origin;
  sub.expirationTime = clock.now + 100;
  const expiring = await core.sealDevice(env, member, sub);
  const result = await core.sendMemberPush(env, expiring, daily, async () => { clock.now += 100; return true; });
  assert.equal(result.status, 'expired');
  assert.equal(f.push, undefined);
});

test('expired, rejected and unknown outcomes never leak the endpoint or retry automatically', async () => {
  const f = fixture();
  const { core, env, sub, calls } = f;
  const device = await core.sealDevice(env, member, sub);
  for (const [http, status] of [[302, 'rejected'], [307, 'rejected'], [308, 'rejected'], [404, 'expired'],
    [410, 'expired'], [403, 'rejected'], [429, 'rejected'], [503, 'rejected'], [null, 'unknown']]) {
    calls.length = 0;
    f.status = http;
    f.throwAfterPost = http === null;
    const result = await core.sendMemberPush(env, device, daily, approve);
    assert.equal(result.status, status);
    assert.deepEqual(calls, ['role', 'push']);
    assert.deepEqual(Object.keys(result).sort(), ['reason', 'status']);
    assert.match(result.reason, /^[a-z_]{1,100}$/);
    if (http === null) assert.equal(result.reason, 'delivery_outcome_unknown_no_auto_retry');
  }
});

test('self-test records only bounded provider diagnostics without retrying', async () => {
  const f = fixture();
  const { core, env, sub, calls } = f;
  const device = await core.sealDevice(env, member, sub);
  for (const [http, header, status, reason] of [
    [201, 'received', 'accepted', 'provider_http_201_wns_received'],
    [201, 'dropped', 'rejected', 'provider_http_201_wns_dropped'],
    [201, 'channelthrottled', 'rejected', 'provider_http_201_wns_channelthrottled'],
    [403, 'secret-untrusted-value', 'rejected', 'provider_http_403_wns_unspecified'],
    [410, null, 'expired', 'provider_http_410_wns_unspecified'],
  ]) {
    calls.length = 0;
    f.status = http;
    f.providerHeaders = header ? { 'X-WNS-Status': header } : {};
    const result = await core.sendMemberSelfTest(env, device, core.randomProof(), approve);
    assert.deepEqual({ ...result }, { status, reason });
    assert.deepEqual(calls, ['role', 'push']);
  }
});
