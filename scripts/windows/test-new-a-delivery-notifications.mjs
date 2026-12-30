import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { dispatchPreparedNotifications } from './new-a-delivery-notifications.mjs';

function fixture(t) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'cloud-concurrent-notice-'));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  return { file: path.join(root, 'dispatch.json'), boundarySha256: 'a'.repeat(64), verifyCommon: async () => {} };
}
const ready = async () => ({ status: 'pending', receipt: { verified: true } });
const done = async () => ({ status: 'complete', receipt: { sent: 1 } });

test('both independently prepared sends start before either finishes', async t => {
  const f = fixture(t), starts = [];
  let release; const barrier = new Promise(resolve => { release = resolve; });
  const channel = name => ({ prepare: ready, send: async () => { starts.push(name); if (starts.length === 2) release(); await barrier; return done(); } });
  const result = await dispatchPreparedNotifications({ ...f, channels: { discord: channel('discord'), web_push: channel('web_push') } });
  assert.deepEqual(starts.sort(), ['discord', 'web_push']);
  assert.equal(result.status, 'COMPLETE'); assert(Number.isFinite(result.start_spread_ms));
  for (const value of Object.values(result.channels)) assert(value.started_at <= value.completed_at);
  assert.deepEqual(JSON.parse(fs.readFileSync(f.file)), result);
});

test('one preparation failure cannot suppress a ready peer', async t => {
  for (const failed of ['discord', 'web_push']) {
    const f = fixture(t); let sent = 0;
    const broken = { prepare: async () => { throw Error('isolated failure'); }, send: async () => assert.fail('not prepared') };
    const good = { prepare: ready, send: async () => { sent++; return done(); } };
    const record = await dispatchPreparedNotifications({ ...f, channels: failed === 'discord' ? { discord: broken, web_push: good } : { discord: good, web_push: broken } });
    assert.equal(sent, 1); assert.equal(record.status, 'RECONCILE_REQUIRED'); assert.equal(record.channels[failed].status, 'failed');
  }
});

test('transport failure stays unknown while its independently sending peer completes', async t => {
  const f = fixture(t); let peer = false;
  const record = await dispatchPreparedNotifications({ ...f, channels: {
    discord: { prepare: ready, send: async () => { throw Error('ambiguous delivery'); } },
    web_push: { prepare: ready, send: async () => { await new Promise(resolve => setTimeout(resolve, 5)); peer = true; return done(); } },
  } });
  assert(peer); assert.equal(record.channels.discord.status, 'unknown'); assert.equal(record.channels.web_push.status, 'complete');
});

test('complete, unknown and disabled histories never start another send', async t => {
  for (const status of ['complete', 'unknown', 'disabled']) {
    const f = fixture(t); let sent = 0;
    const idle = { prepare: async () => ({ status }), send: async () => { sent++; return done(); } };
    const record = await dispatchPreparedNotifications({ ...f, channels: { discord: idle, web_push: idle } });
    assert.equal(sent, 0); assert.equal(record.channels.discord.started_at, null);
    await assert.rejects(dispatchPreparedNotifications({ ...f, channels: { discord: idle, web_push: idle } }), /EEXIST/);
    assert.equal(sent, 0);
  }
});

test('shared publication/readiness/boundary failures block both ready transports', async t => {
  for (const source of ['verify', 'prepare']) {
    const f = fixture(t); let sent = 0;
    const error = Object.assign(Error('shared publication unavailable'), { commonBlocked: true });
    const channel = { prepare: ready, send: async () => { sent++; return done(); } };
    const record = await dispatchPreparedNotifications({ ...f,
      channels: { discord: channel, web_push: source === 'prepare' ? { ...channel, prepare: async () => { throw error; } } : channel },
      verifyCommon: async () => { if (source === 'verify') throw error; },
    });
    assert.equal(sent, 0); assert.equal(record.status, 'COMMON_BLOCKED'); assert.equal(record.go_at, null);
  }
});

test('verified zero recipients completes without a send while unknown requires reconciliation', async t => {
  for (const status of ['complete', 'unknown']) {
    const f=fixture(t); let webSent=0,discordSent=0;
    const result=await dispatchPreparedNotifications({...f,channels:{
      discord:{prepare:ready,send:async()=>{discordSent++;return done();}},
      web_push:{prepare:async()=>({status,receipt:status==='complete'?{eligible:0,verified:true}:{unknown:true}}),send:async()=>{webSent++;return done();}},
    }});
    assert.equal(discordSent,1);assert.equal(webSent,0);
    assert.equal(result.status,status==='complete'?'COMPLETE':'RECONCILE_REQUIRED');
  }
});
