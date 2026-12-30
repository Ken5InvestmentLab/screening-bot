const assert = require('node:assert/strict');
const { AsyncLocalStorage } = require('node:async_hooks');
const { createECDH, createHash, randomBytes } = require('node:crypto');
const { readFileSync } = require('node:fs');
const path = require('node:path');
const { DatabaseSync } = require('node:sqlite');
const { test } = require('node:test');
const { modules } = require('./helpers/cloud-worker-modules.cjs');

const read = file => readFileSync(path.resolve(__dirname, '../weak-early-beta-gate', file), 'utf8');
const config = JSON.parse(read('wrangler.jsonc')).vars;
const endpoint = 'https://tentei-kyokuchi-cloud.ipo-ken5-5489.workers.dev/cloud-app/notify-dispatch';
const origin = 'https://push.invalid';
const ownerId = '100000000000000001';
const version = '00000000-0000-4000-8000-000000000001';
const build = { source_commit: 'b'.repeat(40), build_input_sha256: 'c'.repeat(64),
  target: { worker: 'tentei-kyokuchi-cloud', database: 'tentei-cloud-settings' } };
const time = Date.parse('2026-12-30T16:00:00+09:00');
const ready = { status: 'READY', dataset_id: 'a-' + 'd'.repeat(24), revision: 9, source_version: 'e'.repeat(64) };
const everyone = { entry: true, exit: true, rights: true, earnings: true };
const none = { entry: false, exit: false, rights: false, earnings: false };
const presets = ['defensive', 'medium', 'return_priority'];
const sha = input => createHash('sha256').update(input).digest('hex');
const token = sha('fixture token');
const nextToken = sha('another fixture token');
const zero = { accepted: 0, suppressed: 0, rejected: 0, expired: 0, unknown: 0 };

// Real dispatch, eligibility, sealed device and Web Push encryption. The VM
// has no access to global fetch. Only these two synthetic transports exist.
const context = new AsyncLocalStorage();
const { load } = modules({
  clock: { get now() { return context.getStore()?.now ?? time; } },
  fetchMock: async (url, options) => {
    const state = context.getStore();
    const discord = 'https://discord.com/api/v10/guilds/' + state.env.DISCORD_GUILD_ID + '/members/';
    if (url.startsWith(discord)) {
      const id = url.slice(discord.length);
      state.roles.push(id);
      return state.onRole(id);
    }
    if (url.startsWith(origin + '/') && options.method === 'POST') {
      state.ttls.push(Number(options.headers.TTL));
      state.posts.push({ url, encrypted: options.headers['Content-Encoding'] === 'aes128gcm'
        && options.body instanceof Uint8Array && !Buffer.from(options.body).includes('Cloud') });
      return state.onPost(url);
    }
    state.unexpected++;
    throw new Error('unexpected transport');
  },
});
const push = load('cloud-web-push');
const encrypt = push.encryptPushPayload;
push.encryptPushPayload = async (subscription, payload) => {
  context.getStore().messages.push(JSON.parse(payload));
  return encrypt(subscription, payload);
};
const { sealDevice } = load('new-a-member-push-core');
const { dispatchMemberPush } = load('new-a-member-push-dispatch');
const { currentReferenceSchema } = load('new-a-member-reference');
const { campaignStart, campaignEnd, campaignActive } = load('new-a-role-facade');
const { plannedHoldingExit } = load('new-a-market-calendar');
const afterBeta = campaignEnd + 16 * 3_600_000;
const freeMember = id => Response.json({ user: { id }, roles: [] });

function primary(db, state, readOnly) {
  return { withSession(constraint) {
    assert.equal(constraint, 'first-primary');
    return { prepare(sql) {
      if (readOnly && !/^\s*SELECT /i.test(sql)) {
        state.unexpected++;
        throw new Error('write outside member state');
      }
      state.queries++;
      const statement = db.prepare(sql);
      const bound = args => ({
        first: async () => {
          const row = statement.get(...args) ?? null;
          if (row?.owner_device) state.afterDeviceRead?.();
          return row;
        },
        all: async () => ({ results: statement.all(...args) }),
        run: async () => ({ success: true, meta: { changes: statement.run(...args).changes } }),
      });
      return { ...bound([]), bind: (...args) => bound(args) };
    } };
  } };
}

function published(owner, member, source) {
  const manifest = JSON.stringify({
    schema: 'A_BROWSER_PRIVATE_INPUT_V1', audience: 'EXISTING_CLOUD_OWNER_ONLY', strategy: 'A_BASE',
    as_of: source.as_of, source_version: source.source_version, input_header: { source_version: source.source_version },
    collections: { episodes: [], intents: [], watches: [], presentation: [], current_daily: [] },
    quotes: [{ name: 'quotes-000.json', sha256: 'a'.repeat(64), bytes: 2, rows: 0 }], live: false,
  });
  owner.prepare('INSERT INTO new_a_private_datasets VALUES (?,?,?,?,?,?)')
    .run(source.dataset_id, source.source_version, manifest, sha(manifest), 'READY', source.as_of);
  owner.prepare('INSERT INTO new_a_active_pointer VALUES (?,?,?,?)').run('owner', source.dataset_id, source.revision, source.as_of);
  const identity = JSON.stringify(source);
  const projection = JSON.stringify({ source, schema: 'NEW_A_SHARED_READONLY_VIEW_V3',
    audience: 'AUTHENTICATED_TIERED_DISCORD_VIEW', basis: 'SHARED_SIMULATION_DEFAULTS_NOT_OWNER_SETTINGS' });
  const register = member.prepare('INSERT INTO private_projection_manifest VALUES (?,?,?)');
  register.run(identity, sha(projection), projection);
  member.prepare('INSERT INTO private_projection_ready VALUES (1,?,?)').run(identity, sha(projection));
  for (let i = 0; i <= 3; i++) {
    const key = identity + '\n' + currentReferenceSchema + (i ? '\nfilter=' + i : '');
    const marker = JSON.stringify({ source, schema: currentReferenceSchema, filter: i });
    register.run(key, sha(marker), marker);
    member.prepare('INSERT INTO private_projection_part VALUES (?,?,?,?)')
      .run(key, 'analytics', 10000, JSON.stringify({ digest: sha(marker) }));
  }
  member.prepare('INSERT INTO new_a_member_release_policy VALUES (1,1,?,?,?,?,?,?)')
    .run('enabled', build.source_commit, version, null, null, null);
}

async function fixture(t, now = time) {
  const enrollment = Math.min(now, time);
  const as_of = new Date(now + 9 * 3_600_000).toISOString().slice(0, 10);
  const source = { status: ready.status, dataset_id: ready.dataset_id, revision: ready.revision,
    as_of, source_version: ready.source_version };
  const owner = new DatabaseSync(':memory:');
  const member = new DatabaseSync(':memory:');
  const db = new DatabaseSync(':memory:');
  const state = { now, roles: [], posts: [], ttls: [], messages: [], unexpected: 0, queries: 0,
    onRole: id => Response.json({ user: { id }, roles: [config.DISCORD_ALLOWED_ROLE_IDS] }),
    onPost: () => new Response(null, { status: 201 }) };
  t.after(() => {
    db.close();
    member.close();
    owner.close();
    assert.equal(state.unexpected, 0);
  });
  owner.exec(read('schema/new-a-private.sql'));
  for (const migration of ['0001_new_a_member_storage', '0002_new_a_member_release_policy',
    '0004_new_a_member_access_tiers', '0007_new_a_member_push', '0008_new_a_push_self_tests']) {
    const schema = read('member-migrations/' + migration + '.sql');
    member.exec(schema);
    if (migration.startsWith('0001')) db.exec(schema.slice(schema.indexOf('CREATE TABLE new_a_member_settings')));
    if (/^000[78]/.test(migration)) db.exec(schema);
  }
  db.function('unixepoch', () => Math.floor(state.now / 1000));
  published(owner, member, source);
  const key = createECDH('prime256v1');
  const env = state.env = { ...config, CLOUD_DB: primary(owner, state, true), CLOUD_MEMBER_DB: primary(member, state, true),
    CLOUD_MEMBER_STATE_DB: primary(db, state, false),
    CLOUD_OWNER_DISCORD_ID: ownerId, CLOUD_OWNER_ONLY_ENABLED: 'true', CLOUD_DISCORD_BOT_TOKEN: 'synthetic',
    SESSION_SECRET: randomBytes(32).toString('hex'), CLOUD_PUSH_ALLOWED_ORIGINS: origin,
    CLOUD_VAPID_PUBLIC_KEY: key.generateKeys().toString('base64url'),
    CLOUD_VAPID_PRIVATE_KEY: Buffer.concat([Buffer.alloc(32), key.getPrivateKey()]).subarray(-32).toString('base64url'),
    CLOUD_VAPID_SUBJECT: 'https://test.invalid/', CLOUD_VERSION_METADATA: { id: version, tag: build.source_commit } };
  async function device(index, choices = everyone, selection, account = index) {
    const subject = String(100000000000000001n + BigInt(account));
    const url = origin + '/synthetic-' + index;
    const record = await sealDevice(env, subject, { endpoint: url,
      keys: { p256dh: createECDH('prime256v1').generateKeys().toString('base64url'), auth: randomBytes(16).toString('base64url') } });
    const enrolledAt = enrollment - (index === 0 ? 60000 : 5000);
    db.prepare('INSERT INTO new_a_push_devices VALUES (?,?,?,?,1,1,?,?,?,NULL,NULL,?)')
      .run(record.device_hash, record.scope, record.sealed, sha(env.CLOUD_VAPID_PUBLIC_KEY), JSON.stringify(choices),
        enrolledAt, enrolledAt, index === 0 ? 1 : 0);
    if (selection) db.prepare("INSERT INTO new_a_member_settings VALUES (?,7,'{}',?,?)")
      .run(record.scope, JSON.stringify(selection), source.as_of);
    return { subject, url, scope: record.scope, hash: record.device_hash,
      target: { device_hash: record.device_hash, revision: 1 } };
  }
  const admin = await device(0);
  db.prepare("UPDATE new_a_push_gate SET phase='paid',revision=2,updated_at_ms=?").run(enrollment - 10000);
  db.prepare(`INSERT INTO new_a_push_test (singleton,device_hash,scope,proof_hash,status,reason,
    reserved_at_ms,accepted_at_ms,clicked_at_ms) VALUES (1,?,?,?,'accepted','accepted',?,?,?)`)
    .run(admin.hash, admin.scope, sha('proof'), enrollment - 50000, enrollment - 30000, enrollment - 40000);
  const plans = {};
  for (const preset of presets) for (let mask = 0; mask <= 3; mask++) {
    plans[preset + ':' + mask] = { entry: 1 + presets.indexOf(preset) * 4 + mask, entry_ex: 0, exit: 2, rights: 0, earnings: 4 };
  }
  const plan = { source: { ...source }, for_date: plannedHoldingExit(as_of, as_of, 2), plans };
  function issue(list, value = token, created = state.now - 50) {
    db.prepare('INSERT INTO new_a_push_batches VALUES (?,?,?,NULL,?,?,2,?,?)')
      .run(sha(value), created, created + 120000, version, build.source_commit, JSON.stringify(plan),
        JSON.stringify(list.map(item => item.target)));
  }
  function run(value = token, extra = {}) {
    const { url = endpoint, method = 'POST', headers = {}, body = JSON.stringify({ token: value }) } = extra;
    const request = new Request(url, { method, headers: { 'Content-Type': 'application/json', ...headers },
      body: method === 'GET' ? undefined : body });
    return context.run(state, async () => {
      const response = await dispatchMemberPush(request, env, build);
      assert.match(response.headers.get('cache-control'), /no-store/);
      const body = await response.json();
      if (!response.ok) assert.deepEqual(body, { error: 'dispatch_unavailable' });
      return { status: response.status, body };
    });
  }
  const receipts = () => db.prepare('SELECT * FROM new_a_push_deliveries ORDER BY rowid').all();
  const used = value => db.prepare('SELECT used_at_ms FROM new_a_push_batches WHERE token_hash=?').get(sha(value)).used_at_ms;
  return { db, owner, member, state, env, admin, device, issue, plan, run, receipts, used };
}

test('no dispatch or reservation through a missing, shared or aliased state binding', async t => {
  const f = await fixture(t);
  f.issue([f.admin]);
  for (const binding of [undefined, f.env.CLOUD_DB, f.env.CLOUD_MEMBER_DB, primary(f.member, f.state, true)]) {
    f.env.CLOUD_MEMBER_STATE_DB = binding;
    assert.notEqual((await f.run()).status, 200);
    assert.equal(f.used(token), null);
    assert.deepEqual(f.receipts(), []);
  }
  assert.deepEqual(f.state.roles, []);
  assert.deepEqual(f.state.posts, []);
});

test('a valid finite member-view overlap cannot reserve a batch, look up recipients, or send', async t => {
  const f=await fixture(t); f.issue([f.admin,await f.device(1)]);
  f.member.exec(read('member-migrations/0009_new_a_member_runner_transition.sql'));
  const oldSource='a'.repeat(40),oldVersion='00000000-0000-4000-8000-000000000099';
  f.member.prepare('UPDATE new_a_member_release_policy SET source_commit=?,worker_version_id=?').run(oldSource,oldVersion);
  const marker=f.member.prepare('SELECT * FROM private_projection_ready').get();
  const row={singleton:1,transition_kind:'runner_only',old_policy_revision:1,
    old_source_commit:oldSource,old_worker_version_id:oldVersion,new_source_commit:build.source_commit,
    new_worker_version_id:version,old_build_sha256:build.build_input_sha256,new_build_sha256:build.build_input_sha256,
    owner_database_id:'e0cdb3a7-b682-4db8-96ac-f2afcc9c23cb',member_database_id:'b2dd18ff-3424-4132-8d38-f10596902d8a',
    state_database_id:'7f3ee8d9-f935-44c9-b27b-1f4166e27767',approved_review_sha256:'a'.repeat(64),
    approval_message_sha256:'b'.repeat(64),unchanged_auth_sha256:'c'.repeat(64),
    starts_at_ms:f.state.now-1000,expires_at_ms:f.state.now+600000,
    projection_identity:marker.identity,projection_digest:marker.digest};
  const keys=Object.keys(row);
  f.member.prepare('INSERT INTO new_a_member_runner_transition ('+keys.join(',')+') VALUES ('+keys.map(()=>'?').join(',')+')')
    .run(...Object.values(row));
  const eligibility=await context.run(f.state,()=>load('new-a-member-release').memberReleaseScope(
    f.env.CLOUD_MEMBER_DB,build,f.env.CLOUD_VERSION_METADATA,ownerId,'premium',true));
  assert.equal(eligibility,'continuity');
  assert.equal((await f.run()).status,409);
  assert.equal(f.used(token),f.state.now,'preserve the existing one-use capability burn even on release refusal');
  assert.deepEqual(f.receipts(),[]);
  assert.deepEqual(f.state.roles,[]);assert.deepEqual(f.state.posts,[]);assert.deepEqual(f.state.messages,[]);
});

test('a release switch stops subsequent state reservations in the same batch', async t => {
  const f = await fixture(t);
  f.issue([await f.device(1), await f.device(2)]);
  f.state.onPost = () => {
    f.member.exec("UPDATE new_a_member_release_policy SET mode='off'");
    return new Response(null, { status:201 });
  };
  assert.equal((await f.run()).status, 409);
  assert.equal(f.state.posts.length, 1);
  assert.deepEqual(f.receipts().map(r => r.status), ['accepted']);
});

test('one use, counts only, account level + exclusions, independently selected devices and no zero-count lines', async t => {
  const f = await fixture(t);
  const first = await f.device(1);
  const second = await f.device(2, { ...none, entry: true }, { preset: 'defensive', event_filter: 3 });
  const third = await f.device(3, { ...none, exit: true }, undefined, 2);
  f.issue([first, second, third]);
  assert.deepEqual(await f.run(), { status: 200, body: { ...zero, accepted: 3 } });
  assert.deepEqual(f.state.messages, ['仮想保有開始候補 9件\n仮想保有終了予定 2件\n決算発表予定 4件', '仮想保有開始候補 4件', '仮想保有終了予定 2件']
    .map(body => ({ v: 1, kind: 'daily', title: '天底極致 Cloud 2.0', tag: 'cloud-daily-2027-01-04', body: '1/4（月）\n' + body })));
  assert.deepEqual(f.state.roles, [first.subject, second.subject, second.subject]);
  assert.deepEqual(f.state.posts, [first, second, third].map(row => ({ url: row.url, encrypted: true })));
  assert.deepEqual(f.receipts().map(row => row.selection_revision), [0, 7, 7]);
  assert.ok(f.state.queries + f.state.roles.length + f.state.posts.length <= 50);
  assert.equal(f.used(token), time);
  assert.equal((await f.run()).status, 409);
  assert.equal(f.state.posts.length, 3);
});

test('all 12 display selections use their own projection, including alerts added to an existing holding', async t => {
  const f = await fixture(t);
  let index = 0;
  for (const preset of presets) for (let event_filter = 0; event_filter <= 3; event_filter++) {
    const row = await f.device(++index, { ...none, entry: true, rights: true }, { preset, event_filter });
    const key = sha('selection ' + index);
    f.plan.plans[preset + ':' + event_filter].rights = 1;
    f.issue([row], key);
    assert.deepEqual(await f.run(key), { status: 200, body: { ...zero, accepted: 1 } });
    assert.equal(f.state.messages.at(-1).body, '1/4（月）\n仮想保有開始候補 ' + index + '件\n権利付最終日 1件（権利落ち 1/5）');
  }
});

test('all OFF, zero selected counts, and malformed settings do not fall back to a different selection', async t => {
  const f = await fixture(t);
  f.issue([await f.device(1, none), await f.device(2, { ...none, rights: true }),
    await f.device(3, everyone, { preset: 'medium', event_filter: '2' })]);
  assert.deepEqual(await f.run(), { status: 200, body: { ...zero, suppressed: 3 } });
  assert.deepEqual(f.receipts().map(r => r.status), ['suppressed', 'suppressed', 'suppressed']);
  assert.deepEqual(f.state.roles, []);
  assert.deepEqual(f.state.posts, []);
});

test('strict host-only POST body has no user, endpoint, message or ambiguous key channel', async t => {
  const f = await fixture(t);
  f.issue([f.admin]);
  for (const extra of [
    { method: 'GET' }, { method: 'PUT' }, { url: endpoint + '?extra' }, { url: endpoint + '/' },
    { url: 'https://preview.invalid/cloud-app/notify-dispatch' },
    { headers: { Origin: 'https://example.invalid' } }, { headers: { Cookie: 'session=x' } },
    { headers: { Referer: 'https://example.invalid' } }, { headers: { Host: 'other.invalid' } },
    { headers: { 'Content-Type': 'text/plain' } }, { headers: { 'Sec-Fetch-Site': 'same-origin' } },
    { headers: { 'Content-Encoding': 'gzip' } }, { headers: { 'Content-Length': '999' } },
    { body: ' '.repeat(256) + JSON.stringify({ token }) }, { body: '{"token":"' + token + '","token":"' + token + '"}' },
    { body: JSON.stringify({ token, subject: ownerId }) }, { body: JSON.stringify({ token, endpoint: origin }) },
    { body: JSON.stringify({ token, body: 'other' }) }, { body: JSON.stringify({ token: token.toUpperCase() }) },
  ]) assert.equal((await f.run(token, extra)).status, 403);
  assert.equal((await f.run(nextToken)).status, 409);
  assert.equal(f.used(token), null);
  assert.deepEqual(f.receipts(), []);
  assert.deepEqual(f.state.roles, []);
  assert.deepEqual(f.state.posts, []);
});

test('a consumed token cannot be revived after a failed release, owner proof, generation, or runtime check', async t => {
  const update = sql => f => f.db.exec(sql);
  const publication = sql => f => f.member.exec(sql);
  const checks = {
    off: update("UPDATE new_a_push_gate SET phase='off'"),
    ownerOnly: update("UPDATE new_a_push_gate SET phase='owner_test'"),
    gateRevision: update('UPDATE new_a_push_gate SET revision=3'),
    missingTap: update('UPDATE new_a_push_test SET clicked_at_ms=NULL'),
    unrelatedProof: update('UPDATE new_a_push_test SET device_hash=(SELECT device_hash FROM new_a_push_devices WHERE test_device=0)'),
    lateTap: update('UPDATE new_a_push_test SET clicked_at_ms=clicked_at_ms+60000'),
    acceptanceOnly: update("UPDATE new_a_push_test SET clicked_at_ms=NULL, displayed_at_ms=accepted_at_ms"),
    failedDisplay: update('UPDATE new_a_push_test SET display_failed_at_ms=accepted_at_ms'),
    unconfirmed: update("UPDATE new_a_push_test SET status='unknown', accepted_at_ms=NULL"),
    otherOwner: f => { f.env.CLOUD_OWNER_DISCORD_ID = '200000000000000001'; },
    release: publication("UPDATE new_a_member_release_policy SET mode='off'"),
    build: f => { f.env.CLOUD_VERSION_METADATA.tag = 'f'.repeat(40); },
    batch: update("UPDATE new_a_push_batches SET source_commit=printf('%040d',1)"),
    version: update("UPDATE new_a_push_batches SET worker_version='00000000-0000-4000-8000-000000000002'"),
    marker: publication("DELETE FROM private_projection_part WHERE identity LIKE '%filter=2'"),
    member: publication("UPDATE private_projection_ready SET digest=printf('%064d',0)"),
    retainedPrior: f => f.owner.exec('UPDATE new_a_active_pointer SET revision=revision+1'),
    staging: f => f.owner.exec("UPDATE new_a_private_datasets SET status='STAGING'"),
    ownerManifest: f => f.owner.exec("UPDATE new_a_private_datasets SET manifest_json='{}'"),
    wrongAudience: f => { f.env.CLOUD_PUSH_AUDIENCE = 'authenticated'; },
    scheduler: f => { f.env.CLOUD_PUSH_SCHEDULER_ENABLED = 'true'; },
    expired: f => { f.state.now += 120000; },
    future: f => { f.state.now -= 100; },
    beforeClose: f => { f.state.now = Date.parse(f.plan.source.as_of + 'T15:29:59+09:00'); },
    missingSecret: f => { delete f.env.CLOUD_VAPID_PRIVATE_KEY; },
  };
  for (const [name, change] of Object.entries(checks)) {
    const f = await fixture(t);
    f.issue([await f.device(1)]);
    change(f);
    assert.notEqual((await f.run()).status, 200, name);
    assert.equal(f.used(token), f.state.now, name);
    assert.deepEqual(f.receipts(), [], name);
    assert.deepEqual(f.state.posts, [], name);
    assert.deepEqual(f.state.roles, [], name);
  }
});

test('the plan requires a READY generation, next trading day, 12 keys, four counts and a bounded entry subset', async t => {
  for (const change of [
    f => { f.plan.source.revision++; }, f => { f.plan.source.source_version = '1'.repeat(64); },
    f => { f.plan.source.status = 'STAGING'; }, f => { f.plan.for_date = '2026-12-31'; },
    f => { f.plan.source.as_of = '2026-12-29'; f.plan.for_date = '2026-12-30'; },
    f => { f.plan.source.dataset_id = 'a-' + 'f'.repeat(24); },
    f => { f.plan.message = 'extra'; }, f => { delete f.plan.plans['medium:2']; },
    f => { f.plan.plans['medium:0'].exit = -1; }, f => { f.plan.plans['medium:0'].exit = 1.5; },
    f => { f.plan.plans['defensive:2'].entry = 1001; }, f => { f.plan.plans['defensive:1'].rights = true; },
    f => { delete f.plan.plans['medium:1'].entry_ex; }, f => { f.plan.plans['defensive:0'].entry_ex = 2; },
    f => { f.plan.plans['medium:0'].entry_ex = -1; }, f => { f.plan.plans['medium:1'].entry_ex = 0.5; },
    f => { f.plan.plans['medium:2'].entry_ex = '1'; }, f => { f.plan.plans['medium:3'].entry_ex = false; },
    f => { f.plan.exDateLabel = '1/9'; }, f => { f.plan.plans['medium:0'].ex_date = '2027-01-09'; },
    f => { f.plan.plans['return_priority:1'].earnings = '0'; }, f => { f.plan.plans['return_priority:0'].symbol = 'X'; },
    f => { f.admin.target.extra = true; }, f => { f.admin.target.revision = 0; },
  ]) {
    const f = await fixture(t);
    change(f);
    f.issue([f.admin]);
    assert.equal((await f.run()).status, 409, String(change));
    assert.deepEqual(f.state.posts, []);
    assert.deepEqual(f.receipts(), []);
  }
  const f = await fixture(t);
  f.issue([f.admin, f.admin]);
  assert.equal((await f.run()).status, 409);
  assert.deepEqual(f.state.posts, []);
});

test('after beta, unavailable, revoked and mismatched identities fail the individual lookup after reservation', async t => {
  assert.equal(campaignActive(afterBeta), false);
  const f = await fixture(t, afterBeta);
  const users = [await f.device(1), await f.device(2), await f.device(3)];
  f.issue(users);
  const observed = [];
  f.state.onRole = id => {
    observed.push(f.receipts().at(-1).status);
    if (id === users[0].subject) return new Response(null, { status: 429 });
    if (id === users[1].subject) return Response.json({ user: { id }, roles: [] });
    return Response.json({ user: { id: ownerId }, roles: [config.DISCORD_ALLOWED_ROLE_IDS] });
  };
  assert.deepEqual(await f.run(), { status: 200, body: { ...zero, suppressed: 3 } });
  assert.deepEqual(observed, ['reserved', 'reserved', 'reserved']);
  assert.deepEqual(f.state.roles, users.map(u => u.subject));
  assert.deepEqual(f.state.posts, []);
});

test('changes before and during qualification suppress the original reservation without switching account or device', async t => {
  const cases = [
    'enabled=0', "enabled=0,revoked_at_ms=updated_at_ms,sealed=''", 'revision=revision+1',
    "choices_json='{}'", "vapid_hash=printf('%064d',0)", "sealed='changed'",
    "scope=printf('%064d',0)", 'expires_at_ms=updated_at_ms', 'updated_at_ms=updated_at_ms+1',
  ];
  for (const assignment of cases) {
    const f = await fixture(t);
    const device = await f.device(1);
    f.issue([device]);
    const paid = f.state.onRole;
    f.state.onRole = id => {
      f.db.prepare('UPDATE new_a_push_devices SET ' + assignment + ' WHERE device_hash=?').run(device.hash);
      return paid(id);
    };
    assert.deepEqual(await f.run(), { status: 200, body: { ...zero, suppressed: 1 } }, assignment);
    assert.deepEqual(f.state.roles, [device.subject]);
    assert.deepEqual(f.state.posts, []);
    assert.equal(f.receipts()[0].device_revision, 1);
  }
  const f = await fixture(t);
  const rows = [await f.device(1), await f.device(2), await f.device(3)];
  f.issue(rows);
  f.db.prepare('UPDATE new_a_push_devices SET revision=revision+1 WHERE device_hash=?').run(rows[0].hash);
  f.db.prepare('UPDATE new_a_push_devices SET sealed=(SELECT sealed FROM new_a_push_devices WHERE device_hash=?) WHERE device_hash=?')
    .run(rows[2].hash, rows[1].hash);
  f.db.prepare('UPDATE new_a_push_devices SET choices_json=? WHERE device_hash=?')
    .run(JSON.stringify({ ...everyone, exit: 0 }), rows[2].hash);
  assert.deepEqual(await f.run(), { status: 200, body: { ...zero, suppressed: 3 } });
  assert.deepEqual(f.state.posts, []);
  assert.deepEqual(f.state.roles, []);
  assert.deepEqual(f.receipts().map(row => row.device_revision), [1, 1, 1]);
});

test('a changed settings revision or selection during the role check is not sent', async t => {
  for (const change of ['revision=revision+1', "view_json=json_set(view_json,'$.event_filter',2)"]) {
    const f = await fixture(t);
    const row = await f.device(1, everyone, { preset: 'medium', event_filter: 1 });
    f.issue([row]);
    const paid = f.state.onRole;
    f.state.onRole = id => { f.db.exec('UPDATE new_a_member_settings SET ' + change); return paid(id); };
    assert.deepEqual(await f.run(), { status: 200, body: { ...zero, suppressed: 1 } });
    assert.equal(f.receipts()[0].selection_revision, 7);
    assert.deepEqual(f.state.posts, []);
  }
});

test('gate, capability and publication changes during qualification halt remaining devices even after midnight', async t => {
  for (const change of [
    f => f.db.exec("UPDATE new_a_push_gate SET phase='off'"),
    f => f.db.exec('UPDATE new_a_push_test SET clicked_at_ms=NULL'),
    f => f.db.exec('UPDATE new_a_push_batches SET plan_json=json_set(plan_json,\'$.for_date\',\'2027-01-05\')'),
    f => f.db.exec('UPDATE new_a_push_deliveries SET status=\'suppressed\''),
    f => f.member.exec('DELETE FROM private_projection_ready'),
    f => f.member.exec("UPDATE new_a_member_release_policy SET mode='off'"),
    f => f.owner.exec('UPDATE new_a_active_pointer SET revision=revision+1'),
    f => f.member.exec("DELETE FROM private_projection_part WHERE identity LIKE '%filter=3'"),
    f => { f.state.now += 120000; },
  ]) {
    const f = await fixture(t);
    f.state.now = Date.parse('2026-12-31T00:01:00+09:00');
    const first = await f.device(1);
    f.issue([first, await f.device(2)]);
    const paid = f.state.onRole;
    f.state.onRole = id => { change(f); return paid(id); };
    assert.notEqual((await f.run()).status, 200, String(change));
    assert.deepEqual(f.state.roles, [first.subject]);
    assert.deepEqual(f.state.posts, []);
    assert.equal(f.receipts().length, 1);
  }
});

test('the source session must have closed before issue, with 15:30 JST itself allowed', async t => {
  const close = Date.parse('2026-12-30T15:30:00+09:00');
  const f = await fixture(t, close);
  f.issue([f.admin], token, close - 1);
  assert.equal((await f.run()).status, 409);
  assert.deepEqual(f.receipts(), []);
  assert.deepEqual(f.state.roles, []);
  f.issue([f.admin], nextToken, close);
  assert.deepEqual(await f.run(nextToken), { status: 200, body: { ...zero, accepted: 1 } });
  assert.equal(f.state.posts.length, 1);
});

test('a fresh batch for the latest publication keeps its source and trading dates across JST midnights', async t => {
  for (const date of ['2026-12-31T00:00:01+09:00', '2027-01-01T12:00:00+09:00',
    '2027-01-04T09:00:00+09:00', '2027-01-04T15:30:00+09:00', '2027-01-04T23:59:59.999+09:00']) {
    const f = await fixture(t);
    f.state.now = Date.parse(date);
    const device = await f.device(1, { ...none, rights: true });
    f.plan.plans['return_priority:0'].rights = 1;
    f.issue([device]);
    assert.deepEqual(await f.run(), { status: 200, body: { ...zero, accepted: 1 } }, date);
    assert.equal(f.state.messages[0].tag, 'cloud-daily-2027-01-04');
    assert.equal(f.state.messages[0].body, '1/4（月）\n権利付最終日 1件（権利落ち 1/5）');
    assert.deepEqual(f.receipts().map(r => [r.as_of, r.status]), [['2026-12-30', 'accepted']]);
    assert.equal((await f.run()).status, 409);
    assert.equal(f.state.posts.length, 1);
  }
});

test('a fresh token cannot send plans past the end of the displayed trading day in Japan', async t => {
  for (const date of ['2027-01-05T00:00:00+09:00', '2027-01-06T16:00:00+09:00']) {
    const f = await fixture(t);
    f.state.now = Date.parse(date);
    f.issue([f.admin]);
    assert.equal((await f.run()).status, 409, date);
    assert.equal(f.used(token), f.state.now);
    assert.deepEqual(f.receipts(), []);
    assert.deepEqual(f.state.roles, []);
    assert.deepEqual(f.state.posts, []);
  }
});

test('crossing the displayed date cutoff during qualification stops the reserved and subsequent devices', async t => {
  const cutoff = Date.parse('2027-01-05T00:00:00+09:00');
  for (const duringRole of [true, false]) {
    const f = await fixture(t);
    const first = await f.device(1);
    f.state.now = cutoff - 1;
    f.issue([first, await f.device(2)]);
    const paid = f.state.onRole;
    f.state.onRole = id => {
      if (duringRole) f.state.now = cutoff;
      else f.state.afterDeviceRead = () => { f.state.now = cutoff; };
      return paid(id);
    };
    assert.equal((await f.run()).status, 409);
    assert.equal(f.state.now, cutoff);
    assert.deepEqual(f.receipts().map(r => [r.as_of, r.status]), [['2026-12-30', 'suppressed']]);
    assert.deepEqual(f.state.roles, [first.subject]);
    assert.deepEqual(f.state.posts, []);
  }
});

test('crossing midnight during qualification permits each device once and preserves the original source key', async t => {
  const f = await fixture(t);
  const devices = [await f.device(1), await f.device(2)];
  f.state.now = Date.parse('2026-12-30T23:59:59+09:00');
  f.issue(devices);
  const paid = f.state.onRole;
  f.state.onRole = id => { f.state.now = Date.parse('2026-12-31T00:00:00+09:00'); return paid(id); };
  assert.deepEqual(await f.run(), { status: 200, body: { ...zero, accepted: 2 } });
  f.issue(devices, nextToken);
  assert.equal((await f.run(nextToken)).status, 409);
  assert.deepEqual(f.state.roles, devices.map(d => d.subject));
  assert.deepEqual(f.state.posts.map(p => p.url), devices.map(d => d.url));
  assert.deepEqual(f.receipts().map(r => r.as_of), ['2026-12-30', '2026-12-30']);
});

test('midnight neither extends the three-minute capability nor permits an older publication', async t => {
  for (const changed of ['expired', 'owner', 'member', 'target']) {
    const f = await fixture(t);
    f.state.now = Date.parse('2026-12-31T00:01:00+09:00');
    if (changed === 'owner') f.owner.exec('UPDATE new_a_active_pointer SET revision=revision+1');
    if (changed === 'member') f.member.exec('DELETE FROM private_projection_ready');
    if (changed === 'target') f.plan.for_date = '2027-01-05';
    f.issue([f.admin], token, f.state.now - (changed === 'expired' ? 180000 : 50));
    if (changed === 'expired') f.db.exec('UPDATE new_a_push_batches SET expires_at_ms=created_at_ms+180000');
    assert.equal((await f.run()).status, 409, changed);
    assert.equal(f.used(token), f.state.now);
    assert.deepEqual(f.receipts(), []);
    assert.deepEqual(f.state.roles, []);
    assert.deepEqual(f.state.posts, []);
  }
});

test('simultaneous replays and overlapping devices never send twice, even with a new capability', { timeout: 12000 }, async t => {
  const f = await fixture(t);
  const device = await f.device(1);
  const other = await f.device(2);
  const transportEntered = Promise.withResolvers();
  const transportRelease = Promise.withResolvers();
  f.state.onPost = async () => {
    transportEntered.resolve();
    await transportRelease.promise;
    return new Response(null, { status: 201 });
  };
  f.issue([device]);
  f.issue([device], nextToken);
  const pending = f.run();
  try {
    await transportEntered.promise;
    assert.equal(f.receipts()[0].status, 'reserved');
    assert.equal((await f.run()).status, 409);
    assert.equal((await f.run(nextToken)).status, 409);
    assert.equal(f.state.posts.length, 1);
  } finally { transportRelease.resolve(); }
  assert.equal((await pending).body.accepted, 1);
  f.state.now = Date.parse('2026-12-31T00:01:00+09:00');
  const another = sha('do not partially process duplicate lists');
  f.issue([other, device], another);
  assert.equal((await f.run(another)).status, 409);
  assert.equal(f.state.posts.length, 1);
  assert.deepEqual(f.receipts().map(r => r.status), ['accepted']);
});

test('unknown provider outcome or missing receipt write blocks later batches for the source date across midnight', async t => {
  for (const receiptFailure of [false, true]) {
    const f = await fixture(t);
    f.issue([await f.device(1), await f.device(2)]);
    if (receiptFailure) {
      f.db.exec("CREATE TRIGGER fail_receipt BEFORE UPDATE ON new_a_push_deliveries BEGIN SELECT RAISE(ABORT,'internal'); END");
      assert.equal((await f.run()).status, 503);
    } else {
      f.state.onPost = () => { throw new Error('ambiguous result'); };
      assert.deepEqual(await f.run(), { status: 200, body: { ...zero, unknown: 1 } });
    }
    assert.deepEqual(f.receipts().map(r => r.status), [receiptFailure ? 'reserved' : 'unknown']);
    f.state.now = Date.parse('2026-12-31T00:01:00+09:00');
    f.issue([await f.device(3)], nextToken);
    assert.equal((await f.run(nextToken)).status, 409);
    assert.equal(f.state.posts.length, 1);
    assert.equal(f.state.roles.length, 1);
  }
});

test('explicit provider outcomes revoke only still-matching expired device revisions', async t => {
  const f = await fixture(t);
  const devices = [await f.device(1), await f.device(2), await f.device(3)];
  f.issue(devices);
  f.state.onPost = url => {
    const index = devices.findIndex(d => d.url === url);
    if (index === 1) f.db.prepare('UPDATE new_a_push_devices SET revision=2 WHERE device_hash=?').run(devices[index].hash);
    return new Response(null, { status: [410, 404, 403][index] });
  };
  assert.deepEqual(await f.run(), { status: 200, body: { ...zero, expired: 2, rejected: 1 } });
  assert.deepEqual(f.receipts().map(r => r.status), ['expired', 'expired', 'rejected']);
  const readDevice = f.db.prepare('SELECT enabled,revision,expires_at_ms FROM new_a_push_devices WHERE device_hash=?');
  assert.deepEqual(devices.map(d => ({ ...readDevice.get(d.hash) })), [
    { enabled: 0, revision: 2, expires_at_ms: time }, { enabled: 1, revision: 2, expires_at_ms: null },
    { enabled: 1, revision: 1, expires_at_ms: null },
  ]);
});

test('the real Worker route accepts only the publishing host across midnight and returns aggregate counts', async t => {
  const f = await fixture(t, Date.parse('2026-12-29T23:59:59+09:00'));
  const worker = load('index').default;
  const active = load('operational-build.generated').operationalBuild;
  f.env.CLOUD_VERSION_METADATA.tag = active.source_commit;
  f.member.prepare('UPDATE new_a_member_release_policy SET source_commit=?').run(active.source_commit);
  const target = await f.device(1);
  f.issue([target]);
  f.state.now = Date.parse('2026-12-30T00:00:01+09:00');
  f.db.prepare('UPDATE new_a_push_batches SET source_commit=?').run(active.source_commit);
  const invoke = headers => context.run(f.state, () => worker.fetch(new Request(endpoint, {
    method: 'POST', headers: { 'content-type': 'application/json', accept: 'application/json', ...headers },
    body: JSON.stringify({ token }),
  }), f.env));
  for (const headers of [{ Cookie: 'test' }, { Referer: endpoint }, { Origin: new URL(endpoint).origin }]) {
    assert.notEqual((await invoke(headers)).status, 200);
    assert.equal(f.used(token), null);
  }
  const response = await invoke({ Host: new URL(endpoint).host });
  assert.equal(response.status, 200);
  assert.deepEqual(await response.json(), { ...zero, accepted: 1 });
  assert.deepEqual(f.state.posts, [{ url: target.url, encrypted: true }]);
  assert.equal(f.receipts()[0].as_of, '2026-12-29');
  assert.equal(f.state.messages[0].tag, 'cloud-daily-2026-12-30');
});

test('a revoked pilot preserves proof, while a device predating the proof is never eligible', async t => {
  const f = await fixture(t);
  const after = await f.device(1);
  const before = await f.device(2);
  f.db.prepare("UPDATE new_a_push_devices SET enabled=0,revoked_at_ms=?,sealed='' WHERE test_device=1").run(time - 2000);
  f.db.prepare('UPDATE new_a_push_devices SET enrolled_at_ms=? WHERE device_hash=?').run(time - 50000, before.hash);
  f.issue([after, before]);
  assert.deepEqual(await f.run(), { status: 200, body: { ...zero, accepted: 1, suppressed: 1 } });
  assert.deepEqual(f.state.roles, [after.subject]);
  assert.deepEqual(f.state.posts, [{ url: after.url, encrypted: true }]);
});

test('the enrollment API and a later signed display preference write feed the same account into dispatch', async t => {
  const f = await fixture(t);
  const id = '100000000000000031';
  const { memberPushPreferences } = load('new-a-member-push');
  const { createMemberSettings } = load('new-a-member-storage');
  const display = createMemberSettings(f.env.CLOUD_MEMBER_STATE_DB.withSession('first-primary'), f.env.SESSION_SECRET);
  const subscription = { endpoint: origin + '/enrolled', keys: {
    p256dh: createECDH('prime256v1').generateKeys().toString('base64url'), auth: randomBytes(16).toString('base64url') } };
  const app = new URL(endpoint).origin;
  const request = (header, body) => new Request(app + '/api/cloud/new-a-view/preferences', {
    method: body ? 'PUT' : 'GET', headers: { origin: app, 'content-type': 'application/json',
      'x-cloud-member-session': sha('synthetic session'), [header]: 'v1' },
    body: body ? JSON.stringify(body) : undefined,
  });
  await context.run(f.state, async () => {
    const registered = await memberPushPreferences(request('x-cloud-member-push', {
      action: 'enroll', subscription, choices: { ...none, entry: true }, revision: 0,
    }), f.env, id, 'premium');
    assert.equal(registered.status, 200);
    const { revision } = await registered.json();
    assert.equal(revision, 1);
    f.state.now += 1000;
    f.issue([{ target: { device_hash: sha(subscription.endpoint), revision } }]);
    const header = 'x-cloud-member-selection';
    const old = await (await display(request(header), id, 'premium')).json();
    const saved = await display(request(header, {
      expected_revision: old.revision, save_binding: old.save_binding, selection: { preset: 'medium', event_filter: 2 },
    }), id, 'premium');
    assert.equal(saved.status, 200);
  });
  assert.deepEqual(await f.run(), { status: 200, body: { ...zero, accepted: 1 } });
  assert.deepEqual(f.state.roles, [id, id]);
  assert.deepEqual(f.state.posts, [{ url: subscription.endpoint, encrypted: true }]);
  assert.equal(f.state.messages[0].body, '1/4（月）\n仮想保有開始候補 7件');
  assert.equal(f.receipts()[0].selection_revision, 1);
});

test('only an identified Discord member gets beta access, even when mixed with Premium and a former member', async t => {
  const f = await fixture(t, campaignEnd - 15950);
  const premium = await f.device(2, { ...none, exit: true });
  const former = await f.device(3);
  const id = '100000000000000031';
  const subscription = { endpoint: origin + '/beta-member', keys: {
    p256dh: createECDH('prime256v1').generateKeys().toString('base64url'), auth: randomBytes(16).toString('base64url') } };
  const paid = f.state.onRole;
  f.state.onRole = subject => subject === id ? freeMember(id) : subject === premium.subject ? paid(subject)
    : new Response(null, { status: 404 });
  const { memberPushPreferences } = load('new-a-member-push');
  const app = new URL(endpoint).origin;
  const request = new Request(app + '/api/cloud/new-a-view/preferences', {
    method: 'PUT', headers: { origin: app, 'content-type': 'application/json',
      'x-cloud-member-session': sha('synthetic beta session'), 'x-cloud-member-push': 'v1' },
    body: JSON.stringify({ action: 'enroll', subscription, choices: { ...none, earnings: true }, revision: 0 }),
  });
  const enrolled = await context.run(f.state, () => memberPushPreferences(request, f.env, id, 'free'));
  assert.equal(enrolled.status, 200);
  const registration = await enrolled.json();
  assert.equal(registration.beta_until_ms, campaignEnd);
  const beta = { target: { device_hash: sha(subscription.endpoint), revision: registration.revision } };
  f.state.now += 500;
  f.issue([beta, former, premium]);
  assert.deepEqual(await f.run(), { status: 200, body: { ...zero, accepted: 2, suppressed: 1 } });
  assert.deepEqual(f.state.roles, [id, id, former.subject, premium.subject]);
  assert.deepEqual(f.state.posts.map(p => p.url), [subscription.endpoint, premium.url]);
  assert.deepEqual(f.state.ttls, [7, 300]);
  assert.deepEqual(f.state.messages.filter(m => m.body.includes('決算発表予定') && !m.body.includes('開始候補'))
    .map(m => m.body), ['1/20（水）\n決算発表予定 4件']);
  assert.deepEqual(f.receipts().map(r => r.status), ['accepted', 'suppressed', 'accepted']);
  assert.equal((await f.run()).status, 409);
  assert.equal(f.state.posts.length, 2);
});

test('beta never substitutes for an unavailable Discord lookup, invalid role list or mismatched subject', async t => {
  const f = await fixture(t);
  assert.equal(campaignActive(f.state.now), true);
  const users = [await f.device(1), await f.device(2), await f.device(3)];
  f.issue(users);
  f.state.onRole = id => {
    if (id === users[0].subject) return new Response(null, { status: 429 });
    if (id === users[1].subject) return Response.json({ user: { id }, roles: null });
    return freeMember(ownerId);
  };
  assert.deepEqual(await f.run(), { status: 200, body: { ...zero, suppressed: 3 } });
  assert.deepEqual(f.state.posts, []);
  assert.deepEqual(f.state.roles, users.map(u => u.subject));
});

test('a saved free device has no grandfathered access outside beta. Other Premium devices still receive their notices', async t => {
  // The campaign opens on a Sunday. Exercise the adjacent Friday and the first post-campaign session.
  for (const now of [campaignStart - 52 * 3_600_000, afterBeta]) {
    const f = await fixture(t, now);
    assert.equal(campaignActive(now), false);
    const free = await f.device(1);
    const premium = await f.device(2);
    const paid = f.state.onRole;
    f.state.onRole = id => id === free.subject ? freeMember(id) : paid(id);
    f.issue([free, premium]);
    assert.deepEqual(await f.run(), { status: 200, body: { ...zero, accepted: 1, suppressed: 1 } });
    assert.deepEqual(f.state.roles, [free.subject, premium.subject]);
    assert.deepEqual(f.state.posts.map(p => p.url), [premium.url]);
    assert.deepEqual(f.state.ttls, [300]);
    assert.deepEqual(f.receipts().map(r => r.status), ['suppressed', 'accepted']);
    f.issue([free], nextToken);
    assert.equal((await f.run(nextToken)).status, 409);
    assert.equal(f.state.posts.length, 1);
  }
});

test('beta expiry during qualification suppresses the free device while Premium can proceed after midnight', async t => {
  for (const duringRole of [true, false]) {
    const f = await fixture(t, campaignEnd - 1000);
    const device = await f.device(1);
    const premium = await f.device(2);
    f.issue([device, premium]);
    const paid = f.state.onRole;
    f.state.onRole = id => {
      if (id === premium.subject) return paid(id);
      if (duringRole) f.state.now = campaignEnd;
      else f.state.afterDeviceRead = () => { f.state.now = campaignEnd; };
      return freeMember(id);
    };
    const result = await f.run();
    assert.equal(f.state.now, campaignEnd);
    assert.deepEqual(result, { status: 200, body: { ...zero, suppressed: 1, accepted: 1 } });
    assert.deepEqual(f.receipts().map(r => r.status), ['suppressed', 'accepted']);
    assert.equal((await f.run()).status, 409);
    assert.deepEqual(f.state.roles, [device.subject, premium.subject]);
    assert.deepEqual(f.state.posts.map(p => p.url), [premium.url]);
  }
});

test('entry warnings belong to the candidate line independently of the holding rights switch', async t => {
  const f = await fixture(t);
  const entry = await f.device(1, { ...none, entry: true });
  const rights = await f.device(2, { ...none, rights: true });
  const both = await f.device(3);
  f.plan.plans['return_priority:0'] = { entry: 2, entry_ex: 1, exit: 3, rights: 1, earnings: 4 };
  f.issue([entry, rights, both]);
  const warning = '仮想保有開始候補 2件（開始日は権利落ち日 1件）';
  const alert = '権利付最終日 1件（権利落ち 1/5）';
  assert.deepEqual(await f.run(), { status: 200, body: { ...zero, accepted: 3 } });
  assert.deepEqual(f.state.messages.map(m => m.body), [
    '1/4（月）\n' + warning,
    '1/4（月）\n' + alert,
    '1/4（月）\n' + warning + '\n仮想保有終了予定 3件\n' + alert + '\n決算発表予定 4件',
  ]);
  assert.deepEqual(f.state.posts.map(p => p.url), [entry.url, rights.url, both.url]);
  assert.equal((await f.run()).status, 409);
  assert.equal(f.state.posts.length, 3);
});

test('an ex-date entry on its own triggers no second holding alert and no warning for excluded candidates', async t => {
  const f = await fixture(t);
  const holdingOnly = await f.device(1, { ...none, rights: true });
  const entryOnly = await f.device(2, { ...none, entry: true });
  const filtered = await f.device(3, everyone, { preset: 'return_priority', event_filter: 1 });
  f.plan.plans['return_priority:0'] = { entry: 1, entry_ex: 1, exit: 0, rights: 0, earnings: 0 };
  f.plan.plans['return_priority:1'] = { entry: 0, entry_ex: 0, exit: 0, rights: 0, earnings: 0 };
  f.issue([holdingOnly, entryOnly, filtered]);
  assert.deepEqual(await f.run(), { status: 200, body: { ...zero, accepted: 1, suppressed: 2 } });
  assert.deepEqual(f.state.posts.map(p => p.url), [entryOnly.url]);
  assert.equal(f.state.messages[0].body, '1/4（月）\n仮想保有開始候補 1件（開始日は権利落ち日 1件）');
});

test('the last cum-rights session and its ex-date skip weekends, exchange holidays and the year boundary', async t => {
  for (const [asOf, last, label, ex] of [
    ['2026-12-29', '2026-12-30', '12/30（水）', '1/4'],
    ['2027-01-07', '2027-01-08', '1/8（金）', '1/12'],
    ['2027-01-14', '2027-01-15', '1/15（金）', '1/18'],
    ['2027-04-28', '2027-04-30', '4/30（金）', '5/6'],
  ]) {
    const f = await fixture(t, Date.parse(asOf + 'T16:00:00+09:00'));
    f.plan.plans['return_priority:0'] = { entry: 0, entry_ex: 0, exit: 0, rights: 2, earnings: 0 };
    f.issue([await f.device(1)]);
    assert.deepEqual(await f.run(), { status: 200, body: { ...zero, accepted: 1 } }, asOf);
    assert.equal(f.state.messages[0].tag, 'cloud-daily-' + last);
    assert.equal(f.state.messages[0].body, label + '\n権利付最終日 2件（権利落ち ' + ex + '）');
  }
});

test('old plans or a rights alert without a verified next trading day are rejected before any transport', async t => {
  for (const old of [true, false]) {
    const f = await fixture(t, old ? time : Date.parse('2027-12-29T16:00:00+09:00'));
    if (old) for (const counts of Object.values(f.plan.plans)) delete counts.entry_ex;
    f.plan.plans['return_priority:0'].rights = 1;
    f.issue([await f.device(1)]);
    assert.equal((await f.run()).status, 409);
    assert.equal(f.used(token), f.state.now);
    assert.deepEqual(f.receipts(), []);
    assert.deepEqual(f.state.roles, []);
    assert.deepEqual(f.state.posts, []);
  }
});
