const test = require('node:test');
const assert = require('node:assert/strict');
const http = require('node:http');
const path = require('node:path');
const { Miniflare, convertV4MiniflareOptions } = require('../weak-early-beta-gate/node_modules/miniflare');
const { buildSync, build } = require('../weak-early-beta-gate/node_modules/esbuild');
const { legacyCloudPlugin } = require('./helpers/legacy-cloud-features.cjs');

// Exercise workerd's Request implementation, which a Node fetch mock cannot
// reproduce. All credentials, owners, roles and upstream responses are synthetic.
test('Cloud role lookup works in the isolated workerd runtime', { timeout: 30000 }, async t => {
  const requests = [];
  const upstream = http.createServer((request, response) => {
    requests.push({ method: request.method, path: request.url });
    if (request.headers.authorization === 'Bearer synthetic-redirect') {
      response.writeHead(302, { location: '/followed' });
      response.end(JSON.stringify({ roles: ['synthetic-allowed'] }));
      return;
    }
    response.writeHead(200, { 'content-type': 'application/json' });
    response.end(JSON.stringify({ roles: ['synthetic-allowed'] }));
  });
  await new Promise(resolve => upstream.listen(0, '127.0.0.1', resolve));
  t.after(() => new Promise(resolve => upstream.close(resolve)));

  const authoritySource = path.resolve(__dirname, '../weak-early-beta-gate/src/cloud-role-authority.ts').replace(/\\/g, '/');
  const script = buildSync({
    stdin: {
      contents: `
        import { cloudReportRole } from ${JSON.stringify(authoritySource)};
        export { CloudRoleAuthority } from ${JSON.stringify(authoritySource)};
        export default {
          async fetch(request, env) {
            const mode = new URL(request.url).searchParams.get('mode');
            if (mode === 'unsupported') {
              try {
                await fetch(env.DISCORD_API_BASE + '/probe', {
                  cache: 'no-store', redirect: 'error',
                  signal: AbortSignal.timeout(10000),
                });
                return Response.json({ unexpectedSuccess: true });
              } catch (error) {
                return Response.json({ errorName: error.name });
              }
            }
            return Response.json(await cloudReportRole(
              env, 'synthetic-owner-' + mode, 'synthetic-' + mode, '/auth/check',
            ));
          }
        };
      `,
      sourcefile: 'synthetic-cloud-role-runtime.ts',
      loader: 'ts',
      resolveDir: __dirname,
    },
    bundle: true,
    format: 'esm',
    platform: 'neutral',
    external: ['cloudflare:workers'],
    write: false,
  }).outputFiles[0].text;

  const runtime = new Miniflare(convertV4MiniflareOptions({
    modules: true,
    script,
    compatibilityDate: '2026-06-07',
    bindings: {
      DISCORD_API_BASE: `http://127.0.0.1:${upstream.address().port}`,
      DISCORD_CLIENT_ID: 'synthetic-client',
      DISCORD_GUILD_ID: 'synthetic-guild',
      DISCORD_ALLOWED_ROLE_IDS: 'synthetic-allowed',
      SESSION_SECRET: 'synthetic-session-encryption-secret',
    },
    durableObjects: { CLOUD_ROLE_AUTHORITY: { className: 'CloudRoleAuthority', useSQLite: true } },
    durableObjectsPersist: false,
    cf: false,
  }));
  t.after(() => runtime.dispose());
  const check = async mode => {
    const response = await runtime.dispatchFetch(`https://synthetic-worker.invalid/?mode=${mode}`);
    assert.equal(response.status, 200);
    return response.json();
  };

  await t.test('unsupported redirect:error fails before any upstream request', async () => {
    assert.deepEqual(await check('unsupported'), { errorName: 'TypeError' });
    assert.equal(requests.length, 0);
  });

  await t.test('the real authority accepts a permitted role from a manual GET', async () => {
    const result = await check('paid');
    assert.equal(result.status, 'paid');
    assert.equal(result.source, 'upstream');
    assert.equal(result.validUntil, result.checkedAt + 90000);
    assert.deepEqual(requests, [{ method: 'GET', path: '/users/@me/guilds/synthetic-guild/member' }]);
  });

  await t.test('the real authority rejects a redirect without following or trusting its roles', async () => {
    const before = requests.length;
    const result = await check('redirect');
    assert.equal(result.status, 'unavailable');
    assert.equal(result.reason, 'discord_role_lookup_302');
    assert.equal(result.retryAfterSeconds, 5);
    assert.equal(requests.length, before + 1);
    assert.equal(requests.some(request => request.path === '/followed'), false);
    assert.equal((await check('redirect')).status, 'unavailable');
    assert.equal(requests.length, before + 1);
  });
});

{
  const { readFileSync } = require('node:fs');
  const { resolve } = require('node:path');
  const { createECDH, createDecipheriv, createHash, hkdfSync, randomBytes } = require('node:crypto');
  const gate = resolve(__dirname, '../weak-early-beta-gate');
  const read = file => readFileSync(resolve(gate, file), 'utf8');
  const config = JSON.parse(read('wrangler.jsonc'));
  const site = 'https://tentei-kyokuchi-cloud.ipo-ken5-5489.workers.dev';
  const owner = '100000000000000001', endpoint = 'https://push.example.invalid/send/synthetic';
  const header = 'x-cloud-member-session';
  const sha = s => createHash('sha256').update(s).digest('hex');

  // Substitute only the already-authenticated principal. Keep the real session tag,
  // owner route, D1, crypto and workerd Fetch request validation (before any mock).
  const entry = `import { sharedOwnerPage, memberRouteCandidate } from './src/new-a-role-integration';
    export default { fetch(input, env) {
      const url = new URL(new URL(input.url).pathname, '` + site + `');
      const headers = new Headers(input.headers); headers.set('host', url.host);
      const req = new Request(url, {method:input.method, headers, body:input.body});
      return url.pathname.startsWith('/cloud-app/')
        ? memberRouteCandidate(req, env, new Response(null, {status:401}), {})
        : sharedOwnerPage(req, env, {subject:env.CLOUD_OWNER_DISCORD_ID, ownerAuthorized:true,
            roleAuthorized:true, current:true}, {});
    }}`;
  const bundle = build({ stdin:{contents:entry, resolveDir:gate}, bundle:true,
    write:false, format:'esm', target:'es2022', external:['cloudflare:workers'], plugins:[legacyCloudPlugin()] });

  for (const scenario of ['accepted', 'enrollment redirect', 'role redirect', 'provider redirect']) {
    test('workerd Android registration and owner test: ' + scenario, { timeout:60000 }, async t => {
      const signing = createECDH('prime256v1'), phone = createECDH('prime256v1'), auth = randomBytes(16);
      const subscription = { endpoint, expirationTime:null, keys:{ auth:auth.toString('base64url'),
        p256dh:phone.generateKeys().toString('base64url') } };
      const vars = { ...config.vars, CLOUD_OWNER_ONLY_ENABLED:'true', CLOUD_OWNER_DISCORD_ID:owner,
        CLOUD_DISCORD_BOT_TOKEN:'synthetic', SESSION_SECRET:randomBytes(32).toString('hex'),
        CLOUD_PUSH_ALLOWED_ORIGINS:new URL(endpoint).origin, CLOUD_VAPID_SUBJECT:'https://cloud.example.invalid/',
        CLOUD_VAPID_PUBLIC_KEY:signing.generateKeys().toString('base64url'),
        CLOUD_VAPID_PRIVATE_KEY:Buffer.from(signing.getPrivateKey('hex').padStart(64,'0'),'hex').toString('base64url') };
      let roleCalls = 0, postCalls = 0, unexpected = 0, encrypted;
      const redirect = () => Response.redirect('https://blocked.example.invalid/', 307);
      const mf = new Miniflare(convertV4MiniflareOptions({
        modules:true, script:(await bundle).outputFiles[0].text, compatibilityDate:config.compatibility_date, bindings:vars,
        d1Databases:['CLOUD_DB','CLOUD_MEMBER_DB','CLOUD_MEMBER_STATE_DB'], d1Persist:false, cf:false,
        // No live credentials, fetch passthrough, metadata requests or remote bindings.
        outboundService:async req => {
          if (req.method === 'GET' && req.url === 'https://discord.com/api/v10/guilds/'+vars.DISCORD_GUILD_ID+'/members/'+owner) {
            roleCalls++;
            if (scenario === 'enrollment redirect' || (roleCalls > 1 && scenario === 'role redirect')) return redirect();
            return Response.json({ user:{id:owner}, roles:[vars.DISCORD_ALLOWED_ROLE_IDS] });
          }
          if (req.method === 'POST' && req.url === endpoint && req.headers.get('content-encoding') === 'aes128gcm') {
            postCalls++;
            encrypted = Buffer.from(await req.arrayBuffer());
            return scenario === 'provider redirect' ? redirect() : new Response(null,{status:201});
          }
          unexpected++;
          return new Response(null,{status:403});
        },
      }));
      t.after(async () => { await mf.dispose(); assert.equal(unexpected, 0); });
      const db = await mf.getD1Database('CLOUD_MEMBER_STATE_DB');
      for (const sql of read('member-state-migrations/0001_member_state.sql').replace(/^--.*$/gm,'').split(';')) {
        if (sql.trim()) await db.prepare(sql).run();
      }
      await db.prepare("UPDATE new_a_push_gate SET phase='owner_test',revision=1,updated_at_ms=?").bind(Date.now()-5000).run();
      const local = (path, init) => mf.dispatchFetch('http://127.0.0.1'+path, init);
      const root = '/api/cloud/new-a-view/';
      const session = await local(root+'session');
      assert.equal(session.status, 204);
      const hash = sha(endpoint);
      const settings = async (body, status=200) => {
        const headers = { [header]:session.headers.get(header), 'x-cloud-member-push':'v1',
          'user-agent':'Mozilla/5.0 (Linux; Android 10; K) Chrome/151.0.0.0 Mobile Safari/537.36',
          'sec-fetch-site':'same-origin', ...(body ? {origin:site,'content-type':'application/json'} : {'x-cloud-device-hash':hash}) };
        const res = await local(root+'preferences',{method:body?'PUT':'GET', headers, body:body && JSON.stringify(body)});
        const result = await res.json();
        assert.equal(res.status, status, result.error);
        return result;
      };
      assert.equal((await settings()).available, true);
      const enrollment = { action:'enroll', subscription, revision:0, choices:{entry:true,exit:true,rights:true,earnings:true} };
      if (scenario === 'enrollment redirect') {
        await settings(enrollment, 503);
        assert.equal((await settings()).device, 'absent');
        assert.equal(roleCalls, 1);
        assert.equal(postCalls, 0);
        for (const table of ['new_a_push_devices', 'new_a_push_test']) {
          assert.equal((await db.prepare('SELECT count(*) AS n FROM ' + table).first()).n, 0);
        }
        return;
      }
      await settings(enrollment);
      const device = await settings();
      assert.equal(device.device, 'active');
      assert.equal(device.test, 'none');
      assert.equal(roleCalls, 1);
      const send = { action:'test', device_hash:hash, revision:device.revision };
      await settings(send, scenario === 'accepted' ? 200 : 503);
      await settings(send, 409);
      assert.equal(roleCalls, 2);
      assert.equal(postCalls, scenario === 'role redirect' ? 0 : 1);
      const row = await db.prepare('SELECT status,proof_hash FROM new_a_push_test WHERE singleton=1').first();
      assert.equal(row.status, scenario === 'role redirect' ? 'held' : scenario === 'provider redirect' ? 'rejected' : 'accepted');
      if (scenario !== 'accepted') return;

      // Only the temporary recipient key can recover the proof used by the real SW.
      const sender = encrypted.subarray(21,86);
      const info = Buffer.concat([Buffer.from('WebPush: info\0'),phone.getPublicKey(),sender]);
      const material = hkdfSync('sha256',phone.computeSecret(sender),auth,info,32);
      const expand = (type,n) => hkdfSync('sha256',material,encrypted.subarray(0,16),'Content-Encoding: '+type+'\0',n);
      const decipher = createDecipheriv('aes-128-gcm',expand('aes128gcm',16),expand('nonce',12));
      decipher.setAuthTag(encrypted.subarray(-16));
      const payload = JSON.parse(Buffer.concat([decipher.update(encrypted.subarray(86,-16)),decipher.final()]).subarray(0,-1));
      assert.equal(sha(payload.proof), row.proof_hash);
      const hooks = {}, opened = [], receipts = [], shown = [];
      const self = { location:{origin:site}, addEventListener:(event,fn)=>{hooks[event]=fn;},
        registration:{showNotification:async (title,options)=>shown.push({...options,close(){}})},
        clients:{openWindow:async url=>opened.push(url)} };
      const sw = await local('/cloud-app/notify-sw.js');
      assert.equal(sw.status, 200);
      require('node:vm').runInNewContext(await sw.text(), { self,URL,fetch:async (path,init)=>{
        if (path !== '/cloud-app/notify-receipt' || init.credentials !== 'omit') throw Error('invalid_receipt');
        const res = await local(path,{...init,headers:{...init.headers,origin:site,'sec-fetch-site':'same-origin'}});
        if (res.status === 204) receipts.push(JSON.parse(init.body).stage);
        return res;
      }});
      const wait = async (event,fields) => {
        const tasks=[]; hooks[event]({...fields, waitUntil:p=>tasks.push(p)}); await Promise.all(tasks);
      };
      await wait('push',{data:{json:()=>payload}});
      assert.equal(shown.length,1);
      assert.equal(shown[0].body, 'テスト通知です。タップして受信を確認してください');
      assert.equal((await settings()).test,'displayed');
      await wait('notificationclick',{notification:shown[0]});
      assert.equal((await settings()).test,'clicked');
      assert.deepEqual(receipts.sort(),['clicked','displayed','received']);
      assert.deepEqual(opened,[site+'/weak_early_beta_settings.html#notifications']);
      assert.equal((await db.prepare('SELECT phase FROM new_a_push_gate').first()).phase,'owner_test');

      // Move only the in-memory fixture to the second phase. The device button
      // must use its own sequence and cannot overwrite the original pilot.
      await db.prepare("UPDATE new_a_push_gate SET phase='paid',revision=2,updated_at_ms=?").bind(Date.now()).run();
      const registered = await settings();
      assert.equal(registered.test_seq, 0);
      const button = { action:'self_test', device_hash:hash, revision:registered.revision, test_seq:0 };
      assert.equal((await settings(button)).self_test, 'accepted');
      await settings(button, 409);
      await settings({ ...button, test_seq:1 }, 429);
      assert.equal(roleCalls, 3);
      assert.equal(postCalls, 2);
      assert.equal((await db.prepare('SELECT proof_hash FROM new_a_push_test').first()).proof_hash, row.proof_hash);
      assert.equal((await db.prepare('SELECT COUNT(*) AS n FROM new_a_push_self_tests').first()).n, 1);
      assert.equal((await db.prepare('SELECT COUNT(*) AS n FROM new_a_push_deliveries').first()).n, 0);
    });
  }
}
