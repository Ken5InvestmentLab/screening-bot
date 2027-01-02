'use strict';
const assert = require('node:assert/strict');
const { test } = require('node:test');
const { randomBytes } = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const { modules: loadCloudModules } = require('./helpers/cloud-worker-modules.cjs');
// Historical feature contract, isolated from the deployed default.
const modules = options => loadCloudModules({ ...options, legacyCloudFeatures: true });
const { build } = require('../weak-early-beta-gate/node_modules/esbuild');
const { legacyCloudPlugin } = require('./helpers/legacy-cloud-features.cjs');
const { Miniflare, convertV4MiniflareOptions, Log, LogLevel } = require('../weak-early-beta-gate/node_modules/miniflare');

// Exercise the Worker entrypoint. All D1 tables, sessions, Discord responses
// and build identifiers are local fixtures. No real upstream is reachable.
test('selection PUT in workerd distinguishes an unavailable INSERT or UPDATE from a conflict and a failed role check',
  { timeout: 60000 }, async t => {
    const gate = path.join(__dirname, '../weak-early-beta-gate');
    const read = file => fs.readFileSync(path.join(gate, file), 'utf8');
    const config = JSON.parse(read('wrangler.jsonc'));
    const site = 'https://tentei-kyokuchi-cloud.ipo-ken5-5489.workers.dev';
    const owner = '100000000000000001', paid = '100000000000000002', free = '100000000000000003';
    const version = { id: '10000000-0000-0000-0000-000000000001', tag: 'a'.repeat(40) };
    const identity = { source_commit: version.tag, build_input_sha256: 'b'.repeat(64),
      target: { worker: 'tentei-kyokuchi-cloud', database: 'tentei-cloud-settings' } };
    const vars = { ...config.vars, CLOUD_OWNER_ONLY_ENABLED: 'true', CLOUD_OWNER_DISCORD_ID: owner,
      CLOUD_VERSION_METADATA: version, CLOUD_DISCORD_BOT_TOKEN: 'synthetic-only',
      DISCORD_CLIENT_ID: '100000000000000004', DISCORD_CLIENT_SECRET: 'synthetic-only',
      SESSION_SECRET: randomBytes(36).toString('hex') };
    const bundle = await build({ entryPoints: [path.join(gate, 'src/index.ts')], bundle: true, write: false,
      target:'es2022', format:'esm', minify: true, external:['cloudflare:workers'],
      plugins: [legacyCloudPlugin(), { name: 'synthetic-build-id', setup(b) {
        b.onResolve({filter:/operational-build\.generated$/}, () => ({path:'build', namespace:'fixture'}));
        b.onLoad({filter:/.*/, namespace:'fixture'}, () => ({contents:'export const operationalBuild=' + JSON.stringify(identity)}));
      } }] });
    const { createSession } = modules().load('shared-report-gate').__test;
    let unexpected = 0;
    const local = new Miniflare(convertV4MiniflareOptions({
      script: bundle.outputFiles[0].text, modules: true, cf: false, compatibilityDate: config.compatibility_date,
      bindings: vars, d1Databases: ['CLOUD_DB','CLOUD_MEMBER_DB','CLOUD_MEMBER_STATE_DB'], d1Persist: false, log: new Log(LogLevel.ERROR),
      durableObjects: {CLOUD_ROLE_AUTHORITY:{className:'CloudRoleAuthority',useSQLite:true}}, durableObjectsPersist: false,
      outboundService: async request => {
        const token = request.headers.get('authorization');
        if (request.method === 'GET' && request.url === 'https://discord.com/api/users/@me/guilds/' + vars.DISCORD_GUILD_ID + '/member') {
          if (token === 'Bearer synthetic-denied') return new Response(null, {status:503});
          if (token === 'Bearer synthetic-free') return Response.json({roles:[]});
          if (token === 'Bearer synthetic-paid') return Response.json({roles:[vars.DISCORD_ALLOWED_ROLE_IDS]});
        }
        unexpected++;
        return new Response(null, { status:403 });
      },
    }));
    t.after(() => local.dispose());
    const endpoint = await local.ready;
    assert.equal(endpoint.hostname,'127.0.0.1');
    const published = await local.getD1Database('CLOUD_MEMBER_DB');
    const db = await local.getD1Database('CLOUD_MEMBER_STATE_DB');
    for (const name of fs.readdirSync(path.join(gate,'member-migrations')).filter(n => /^000[1-8].*\.sql$/.test(n)).sort()) {
      for (const statement of read('member-migrations/' + name).replace(/^--.*$/gm,'').split(';')) {
        if (!statement.trim()) continue;
        await published.prepare(statement).run();
        if (/^000[78]/.test(name) || /CREATE TABLE new_a_member_(settings|results)\b/.test(statement)) {
          await db.prepare(statement).run();
        }
      }
    }
    await published.prepare("INSERT INTO new_a_member_release_policy(singleton,revision,mode,source_commit,worker_version_id) VALUES (1,1,'enabled',?,?)")
      .bind(version.tag,version.id).run();
    const tag = 'x-cloud-member-session';
    async function client(sub, role) {
      const now = Math.floor(Date.now()/1000);
      const cookie = '__Host-report_gate_session=' + await createSession({sub, roles:[], accessToken:'synthetic-' + role,
        tokenExp:now+1800, exp:now+2400, roleCheckedAt:now}, vars.SESSION_SECRET);
      // Send the public Host and origin to the local workerd without exposing
      // either the synthetic cookie or the request to an external network.
      const send = (name, headers, body) => new Promise((resolve,reject) => {
        const target = new URL('/api/cloud/new-a-view/' + name,site);
        const request = require('node:http').request({
          hostname:'127.0.0.1', port:endpoint.port, path:target.pathname, method:body ? 'PUT' : 'GET',
          headers:{cookie, host:target.host, 'MF-Original-URL':target.href, 'sec-fetch-site':'same-origin', ...headers},
        }, res => {
          const chunks = [];
          res.on('data', chunk => chunks.push(chunk));
          res.on('error',reject);
          res.on('end',() => resolve(new Response(res.statusCode === 204 ? null : Buffer.concat(chunks),
            {status:res.statusCode, headers:res.headers})));
        });
        request.on('error',reject);
        request.end(body ? JSON.stringify(body) : undefined);
      });
      const session = () => send('session');
      const prefs = (key, body) => send('preferences', {[tag]:key, 'x-cloud-member-selection':'v1',
        ...(body ? { origin:site, 'content-type':'application/json' } : {})}, body);
      return { session, prefs };
    }
    const body = (state, mask) => ({ expected_revision:state.revision, save_binding:state.save_binding,
      selection:{preset:'medium', event_filter:mask} });
    for (const sub of [owner,paid,free]) {
      const a = await client(sub, sub === free ? 'free' : 'paid');
      const b = await client(sub, sub === free ? 'free' : 'paid');
      const session = await a.session();
      if (session.status !== 204) assert.fail('session ' + session.status + ' ' + (await session.json()).error);
      const key = session.headers.get(tag);
      assert.ok(key);
      const get = async () => {
        const active = await b.session();
        assert.equal(active.status,204);
        const result = await b.prefs(active.headers.get(tag));
        assert.equal(result.status,200);
        return result.json();
      };
      let state = await get();
      assert.equal(state.revision,0);
      for (const [op,mask] of [['INSERT',1],['UPDATE',3]]) {
        const pending = body(state,mask);
        await db.prepare("CREATE TRIGGER blocked BEFORE " + op +
          " ON new_a_member_settings BEGIN SELECT RAISE(ABORT,'synthetic-secret'); END;").run();
        const failure = await a.prefs(key,pending);
        assert.equal(failure.status,503);
        assert.deepEqual(await failure.json(),{error:'selection_' + op.toLowerCase() + '_unavailable'});
        assert.deepEqual(await get(),state);
        await db.prepare('DROP TRIGGER blocked').run();
        const result = await a.prefs(key,pending);
        assert.equal(result.status,200);
        const saved = await result.json();
        assert.equal(saved.revision,state.revision+1);
        assert.deepEqual(saved.selection,pending.selection);
        assert.equal((await a.prefs(key,pending)).status,409);
        state = await get();
        assert.deepEqual(state.selection,saved.selection);
        assert.equal(state.save_binding,saved.save_binding);
      }
    }
    const denied = await client('100000000000000005','denied');
    const blocked = await denied.prefs('f'.repeat(64),{});
    assert.equal(blocked.status,503);
    assert.deepEqual(await blocked.json(),{error:'authentication_unavailable'});
    const totals = await db.prepare('SELECT count(*) AS n, sum(revision) AS revisions FROM new_a_member_settings').first();
    assert.deepEqual(totals,{n:3,revisions:6});
    assert.deepEqual(await published.prepare('SELECT count(*) AS n FROM new_a_member_settings').first(), {n:0});
    assert.equal(unexpected,0);
  });
