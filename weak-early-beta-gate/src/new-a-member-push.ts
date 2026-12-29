import { allowedEndpoint } from './cloud-web-push';
import { digest } from './new-a-private';
import { memberStateSession } from './new-a-member-storage';
import {
  campaignActive, campaignEnd, campaignStart, hasMemberRoleConfiguration, memberOrigin, type MemberTier,
} from './new-a-role-facade';
import {
  freshPaid, freshPushEligibility, openDevice, parseChoices, pushConfigured, pushScope, randomProof, sealDevice, sendMemberPush,
  type NoticeChoices, type PushEnv,
} from './new-a-member-push-core';

type Db = D1DatabaseSession;
type Body = Record<string, unknown>;
type Gate = { phase: 'off' | 'owner_test' | 'paid'; revision: number; locked: number };
type Device = {
  device_hash: string; scope: string; sealed: string; vapid_hash: string; revision: number; enabled: number;
  choices_json: string; expires_at_ms: number | null; revoked_at_ms: number | null; test_device: number;
};
type Trial = {
  status: 'reserved' | 'accepted' | 'held' | 'expired' | 'unknown' | 'rejected';
  reserved_at_ms: number; received_at_ms: number | null; displayed_at_ms: number | null;
  display_failed_at_ms: number | null; clicked_at_ms: number | null;
};
const defaults: NoticeChoices = { entry: true, exit: true, rights: true, earnings: true };
const hash = (v: unknown): v is string => typeof v === 'string' && /^[a-f0-9]{64}$/.test(v);
const fields = (v: Body, expected: string) => Object.keys(v).sort().join(',') === expected;
const isOwnerId = (v: unknown): v is string => typeof v === 'string' && /^\d{17,20}$/.test(v);

function reply(request: Request, status: number, data?: unknown): Response {
  return new Response(status === 204 || request.method === 'HEAD' ? null : JSON.stringify(data), {
    status, headers: {
      'cache-control': 'private, no-store', 'content-type': 'application/json; charset=utf-8',
      'x-content-type-options': 'nosniff', 'cross-origin-resource-policy': 'same-origin',
      vary: 'Cookie, x-cloud-member-session, x-cloud-device-hash',
    },
  });
}

function validOrigin(request: Request, env: PushEnv, path: string): boolean {
  const url = new URL(request.url);
  const host = request.headers.get('host');
  const site = request.headers.get('sec-fetch-site');
  const origin = request.headers.get('origin');
  const reading = request.method === 'GET' || request.method === 'HEAD';
  return memberOrigin(url, env) === 'production' && (!host || host === url.host)
    && url.pathname === path && !url.search && !url.hash
    && (!site || site === 'same-origin') && ((reading && origin === null) || origin === url.origin);
}

async function database(env: PushEnv): Promise<Db> {
  if (!hasMemberRoleConfiguration(env)
    || env.CLOUD_MEMBER_VIEW_ENABLED !== 'true' || env.CLOUD_MEMBER_AUDIENCE !== 'tiered') {
    throw new Error('member_db_unavailable');
  }
  return memberStateSession(env);
}

async function readJson(request: Request, max: number): Promise<Body | Response> {
  const fail = (status: number, error: string) => reply(request, status, { error });
  if (!/^application\/json(?:\s*;\s*charset=utf-8)?$/i.test(request.headers.get('content-type') || '')
    || request.headers.has('content-encoding')) return fail(415, 'json_required');
  if (Number(request.headers.get('content-length')) > max) return fail(413, 'request_too_large');
  if (!request.body) return fail(400, 'invalid_json');
  const reader = request.body.getReader();
  const bytes = new Uint8Array(max);
  let size = 0;
  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      if (size + value.length > max) {
        await reader.cancel();
        return fail(413, 'request_too_large');
      }
      bytes.set(value, size);
      size += value.length;
    }
    const obj = JSON.parse(new TextDecoder('utf-8', { fatal: true, ignoreBOM: false }).decode(bytes.subarray(0, size)));
    if (obj && typeof obj === 'object' && !Array.isArray(obj)) return obj;
  } catch { /* Never echo an invalid subscription or an untrusted proof. */ }
  return fail(400, 'invalid_json');
}

// Client hints narrow the pilot when present. Authorization is the authenticated
// owner, the enrolled endpoint, the fresh role and a single durable reservation.
function androidChrome(request: Request): boolean {
  const ua = request.headers.get('user-agent') || '';
  const platform = request.headers.get('sec-ch-ua-platform');
  const brands = request.headers.get('sec-ch-ua');
  return /\bAndroid\b/i.test(ua) && /\bChrome\/[\d.]+ (?:Mobile )?Safari\/[\d.]+$/i.test(ua)
    && !/\b(?:wv|EdgA|OPR|SamsungBrowser|DuckDuckGo|YaBrowser|Vivaldi|UCBrowser|MiuiBrowser|CriOS)\b/i.test(ua)
    && (!platform || platform === '"Android"') && (!brands || brands.includes('"Google Chrome"'));
}

// The paid switch is a separate operator action. An HTTP acceptance or an
// automatically displayed notification alone cannot open registration.
const paidEvidence = `EXISTS (
  SELECT 1 FROM new_a_push_test t JOIN new_a_push_devices pilot
    ON pilot.device_hash=t.device_hash AND pilot.scope=t.scope AND pilot.test_device=1
    WHERE t.singleton=1 AND t.scope=? AND t.status='accepted' AND pilot.enrolled_at_ms<=t.reserved_at_ms
    AND t.accepted_at_ms BETWEEN t.reserved_at_ms AND g.updated_at_ms
    AND t.clicked_at_ms BETWEEN t.reserved_at_ms AND g.updated_at_ms AND t.display_failed_at_ms IS NULL)`;
const sameGate = `EXISTS (SELECT 1 FROM new_a_push_gate g WHERE g.singleton=1
  AND g.phase=? AND g.revision=? AND (g.phase='owner_test' OR (g.phase='paid' AND ` + paidEvidence + ')))';
// D1 evaluates both sides at the same instant. The shared campaign boundaries
// are whole seconds and the upper bound is exclusive, even for a queued write.
const withinWindow = '(?=0 OR (unixepoch()*1000 >= ? AND unixepoch()*1000 < ?))';

async function readGate(db: Db, ownerScope: string, deviceHash: string): Promise<Gate> {
  const gate = await db.prepare(`SELECT CASE WHEN g.phase='paid' AND NOT ` + paidEvidence + ` THEN 'off'
      ELSE g.phase END AS phase, g.revision,
      EXISTS (SELECT 1 FROM new_a_push_devices WHERE test_device=1
        AND (device_hash<>? OR revoked_at_ms IS NOT NULL)) AS locked
    FROM new_a_push_gate g WHERE g.singleton=1`).bind(ownerScope, deviceHash).first<Gate>();
  if (!gate) throw new Error('missing_gate');
  return gate;
}

async function readDevice(db: Db, deviceHash: string): Promise<Device | null> {
  return deviceHash ? db.prepare(`SELECT device_hash,scope,sealed,vapid_hash,revision,enabled,choices_json,
      expires_at_ms,revoked_at_ms,test_device FROM new_a_push_devices WHERE device_hash=?`)
    .bind(deviceHash).first<Device>() : null;
}

async function testState(db: Db, device: Device) {
  const test = await db.prepare(`SELECT status,reserved_at_ms,received_at_ms,displayed_at_ms,
    display_failed_at_ms,clicked_at_ms FROM new_a_push_test WHERE singleton=1 AND device_hash=? AND scope=?`)
    .bind(device.device_hash, device.scope).first<Trial>();
  if (!test) return 'none';
  if (test.status === 'held') return 'rejected';
  if (test.status === 'expired' || test.status === 'rejected') return test.status;
  if (test.display_failed_at_ms !== null) return 'display_failed';
  if (test.clicked_at_ms !== null) return 'clicked';
  if (test.displayed_at_ms !== null) return 'displayed';
  if (test.received_at_ms !== null) return 'received';
  if (test.status === 'reserved' && Date.now() - test.reserved_at_ms > 60000) return 'unknown';
  return test.status;
}

async function testOnce(db: Db, env: PushEnv, owner: string, gate: Gate, device: Device) {
  const proof = randomProof();
  const proofHash = await digest(proof);
  const now = Date.now();
  const match = `d.device_hash=? AND d.scope=? AND d.revision=? AND d.vapid_hash=? AND d.test_device=1
    AND d.enabled=1 AND d.revoked_at_ms IS NULL AND (d.expires_at_ms IS NULL OR d.expires_at_ms>?)
    AND g.singleton=1 AND g.phase='owner_test' AND g.revision=? AND d.enrolled_at_ms>=g.updated_at_ms`;
  const params = (time: number) => [device.device_hash, device.scope, device.revision, device.vapid_hash, time, gate.revision];
  // Reserve before role lookup or transport. A lost HTTP response, a racing tab
  // or a crashed handler must never cause a second send.
  const claim = await db.prepare(`INSERT INTO new_a_push_test
      (singleton,device_hash,scope,proof_hash,status,reason,reserved_at_ms)
      SELECT 1,d.device_hash,d.scope,?,'reserved','reserved',? FROM new_a_push_devices d
      CROSS JOIN new_a_push_gate g WHERE ` + match + `
      ON CONFLICT(singleton) DO NOTHING RETURNING singleton`)
    .bind(proofHash, now, ...params(now)).first();
  if (!claim) return 'conflict';
  const result = await sendMemberPush(env, device, {
    v: 1, kind: 'test', title: '天底極致 Cloud 2.0', body: 'テスト通知です。タップして受信を確認してください',
    tag: 'cloud-member-device-test', proof,
  }, async subject => {
    if (subject !== owner || subject !== env.CLOUD_OWNER_DISCORD_ID) return false;
    // Start a new primary session to see concurrent revocations after the claim.
    const current = await database(env);
    return !!await current.prepare(`SELECT t.singleton FROM new_a_push_test t
        JOIN new_a_push_devices d ON d.device_hash=t.device_hash AND d.scope=t.scope
        CROSS JOIN new_a_push_gate g WHERE ` + match + ` AND d.sealed=? AND t.singleton=1
        AND t.proof_hash=? AND t.status='reserved' AND t.reserved_at_ms=?`)
      .bind(...params(Date.now()), device.sealed, proofHash, now).first();
  }).catch(() => ({ status: 'unknown' as const, reason: 'delivery_outcome_unknown_no_auto_retry' }));
  const reason = /^[a-z0-9_]{1,100}$/.test(result.reason) ? result.reason : 'unknown';
  const saved = await db.prepare(`UPDATE new_a_push_test SET status=?,reason=?,accepted_at_ms=?
      WHERE singleton=1 AND status='reserved' AND proof_hash=? RETURNING singleton`)
    .bind(result.status, reason, result.status === 'accepted' ? Math.max(now, Date.now()) : null, proofHash).first();
  if (!saved) throw new Error('missing_reservation');
  return result.status;
}

// The role facade authenticates the real account, tier and session tag, and
// excludes guests. The temporary report presentation tier grants no access.
export async function memberPushPreferences(
  request: Request, env: PushEnv, subject: string, tier: MemberTier,
): Promise<Response> {
  const enteredAt = Date.now();
  const fail = (status: number, error: string) => reply(request, status, { error });
  try {
    if (!['GET', 'HEAD', 'PUT'].includes(request.method)) return fail(405, 'method_not_allowed');
    if (!validOrigin(request, env, '/api/cloud/new-a-view/preferences')) return fail(403, 'origin_required');
    if (!isOwnerId(subject) || !hash(request.headers.get('x-cloud-member-session'))) return fail(403, 'member_session_required');
    if (request.headers.get('x-cloud-member-push') !== 'v1' || request.headers.has('x-cloud-member-selection')) {
      return fail(400, 'invalid_push_version');
    }
    const headerHash = request.headers.get('x-cloud-device-hash');
    if (headerHash !== null && !hash(headerHash)) return fail(400, 'invalid_device');
    const db = await database(env);
    const ownerId = env.CLOUD_OWNER_DISCORD_ID;
    const owner = subject === ownerId;
    const premium = tier === 'premium';
    const beta = (gate: Gate, now: number) => tier === 'free' && gate.phase === 'paid'
      && now >= enteredAt && campaignActive(enteredAt) && campaignActive(now);
    const eligibleAt = (gate: Gate, now: number) => premium || beta(gate, now);
    const windowBindings = [Number(!premium), campaignStart, campaignEnd];
    const scope = await pushScope(subject);
    const ownerScope = isOwnerId(ownerId) ? await pushScope(ownerId) : '';
    const vapid = env.CLOUD_VAPID_PUBLIC_KEY ? await digest(env.CLOUD_VAPID_PUBLIC_KEY) : '';
    const canUse = async (gate: Gate) => eligibleAt(gate, Date.now()) && !!ownerScope && !!vapid
      && (gate.phase === 'paid' || (gate.phase === 'owner_test' && owner && premium && !gate.locked && androidChrome(request)))
      && await pushConfigured(env) && eligibleAt(gate, Date.now());
    const fresh = async (gate: Gate) => {
      if (!eligibleAt(gate, Date.now())) return false;
      if (gate.phase === 'owner_test') return owner && premium && await freshPaid(env, subject);
      if (gate.phase !== 'paid') return false;
      // Reject a change of tier until the page reads a new session.
      const grant = await freshPushEligibility(env, subject);
      return premium ? grant === 'premium' : grant === 'beta' && beta(gate, Date.now());
    };
    const stale = async (device: Device, configured: boolean) => {
      if ((vapid && device.vapid_hash !== vapid)
        || (device.expires_at_ms !== null && device.expires_at_ms <= Date.now())) return true;
      if (!configured) return false;
      // A changed signing or session key can invalidate an otherwise live row.
      // Never display it as usable or consume its single test reservation.
      const opened = await openDevice(env, scope, device.device_hash, device.sealed).catch(() => null);
      return !opened || opened.subject !== subject || opened.expires_at !== device.expires_at_ms;
    };
    const state = async (deviceHash: string) => {
      const gate = await readGate(db, ownerScope, deviceHash);
      const row = await readDevice(db, deviceHash);
      const other = !!row && row.scope !== scope;
      const current = row && !other && row.revoked_at_ms === null ? row : null;
      const choices = current ? parseChoices(JSON.parse(current.choices_json)) : defaults;
      if (!choices) throw new Error('invalid_choices');
      const test = owner && current?.test_device === 1 ? await testState(db, current) : 'none';
      const configured = !other && await canUse(gate);
      const device = other ? 'other' : !current ? 'absent'
        : await stale(current, configured) || test === 'expired' ? 'expired' : current.enabled ? 'active' : 'paused';
      const now = Date.now();
      const temporary = beta(gate, now);
      const eligible = premium || temporary;
      const available = configured && eligible;
      return reply(request, 200, {
        phase: gate.phase === 'owner_test' && !owner ? 'off' : gate.phase, owner, eligible, available,
        beta_until_ms: temporary ? campaignEnd : null, beta_now_ms: temporary ? now : null,
        public_key: available ? env.CLOUD_VAPID_PUBLIC_KEY : null, revision: current?.revision ?? 0,
        device, choices, test,
      });
    };
    if (request.method !== 'PUT') return await state(headerHash || '');
    const body = await readJson(request, 8192);
    if (body instanceof Response) return body;
    const { action, revision } = body;
    if (typeof revision !== 'number' || !Number.isSafeInteger(revision) || revision < 0) return fail(400, 'invalid_revision');
    const conflict = () => fail(409, 'device_conflict');

    if (action === 'enroll') {
      const choices = parseChoices(body.choices);
      if (!fields(body, 'action,choices,revision,subscription') || !choices || revision !== 0) return fail(400, 'invalid_enrollment');
      const gate = await readGate(db, ownerScope, headerHash || '');
      if (!await canUse(gate)) return fail(403, 'registration_unavailable');
      const sealed = await sealDevice(env, subject, body.subscription).catch(() => null);
      if (!sealed) {
        const endpoint = (body.subscription as { endpoint?: unknown } | null)?.endpoint;
        if (typeof endpoint === 'string') {
          try { allowedEndpoint(endpoint, env); }
          catch (error) {
            if ((error as Error).message === 'endpoint_not_allowed') return fail(400, 'provider_not_allowed');
          }
        }
        return fail(400, 'invalid_subscription');
      }
      if (sealed.scope !== scope || (headerHash && sealed.device_hash !== headerHash)) return fail(400, 'invalid_subscription');
      const existing = await readDevice(db, sealed.device_hash);
      if (existing) return existing.scope === scope && existing.revoked_at_ms !== null ? fail(409, 'device_revoked') : conflict();
      if (!await fresh(gate)) return fail(403, 'notification_eligibility_required');
      const pilot = Number(gate.phase === 'owner_test');
      const now = Date.now();
      if (!eligibleAt(gate, now)) return fail(403, 'registration_unavailable');
      if (sealed.expires_at !== null && sealed.expires_at <= now) return fail(400, 'expired_subscription');
      // The partial unique index is a second line of defense for racing owners.
      // Tombstones prevent a late enrollment retry from reversing a revocation.
      const inserted = await db.prepare(`INSERT INTO new_a_push_devices
          (device_hash,scope,sealed,vapid_hash,revision,enabled,choices_json,enrolled_at_ms,updated_at_ms,expires_at_ms,test_device)
          SELECT ?,?,?,?,1,1,?,?,?,?,? WHERE ` + sameGate + ' AND ' + withinWindow + ` AND (?=0 OR (
            NOT EXISTS (SELECT 1 FROM new_a_push_devices WHERE test_device=1)
            AND NOT EXISTS (SELECT 1 FROM new_a_push_test)))
          ON CONFLICT DO NOTHING RETURNING revision`)
        .bind(sealed.device_hash, scope, sealed.sealed, vapid, JSON.stringify(choices), now, now, sealed.expires_at,
          pilot, gate.phase, gate.revision, ownerScope, ...windowBindings, pilot).first();
      return inserted ? await state(sealed.device_hash) : conflict();
    }

    const deviceHash = body.device_hash;
    if (!hash(deviceHash) || (headerHash && deviceHash !== headerHash) || revision === 0) return fail(400, 'invalid_device');
    const matches = 'device_hash=? AND scope=? AND revision=? AND revoked_at_ms IS NULL';
    const ids = [deviceHash, scope, revision];
    if (action === 'revoke' && fields(body, 'action,device_hash,revision')) {
      const now = Date.now();
      const removed = await db.prepare(`UPDATE new_a_push_devices SET enabled=0,sealed='',revoked_at_ms=?,
          updated_at_ms=?,revision=revision+1 WHERE ` + matches + ' RETURNING revision')
        .bind(now, now, ...ids).first();
      return removed ? await state(deviceHash) : conflict();
    }
    if (action === 'settings' && fields(body, 'action,choices,device_hash,enabled,revision')) {
      const choices = parseChoices(body.choices);
      const enabled = body.enabled;
      if (!choices || typeof enabled !== 'boolean') return fail(400, 'invalid_settings');
      // Stopping or revoking one's own device never needs an additional role lookup.
      const gate = await readGate(db, ownerScope, deviceHash);
      if (enabled) {
        if (!await canUse(gate)) return fail(403, 'registration_unavailable');
        const device = await readDevice(db, deviceHash);
        if (!device || device.scope !== scope || device.revision !== revision || device.revoked_at_ms !== null
          || await stale(device, true)) return conflict();
        if (!await fresh(gate)) return fail(403, 'notification_eligibility_required');
      }
      const now = Date.now();
      if (enabled && !eligibleAt(gate, now)) return fail(403, 'registration_unavailable');
      // A pause can always turn delivery off, but cannot edit notification
      // categories through a request that bypasses the eligibility check.
      const saved = await db.prepare(`UPDATE new_a_push_devices SET enabled=?,
          choices_json=CASE WHEN ? THEN ? ELSE choices_json END,updated_at_ms=?,
          revision=revision+1 WHERE ` + matches + ` AND (?=0 OR (vapid_hash=? AND (expires_at_ms IS NULL OR expires_at_ms>?)
          AND ` + sameGate + ' AND ' + withinWindow + ')) RETURNING revision')
        .bind(Number(enabled), Number(enabled), JSON.stringify(choices), now, ...ids, Number(enabled), vapid, now,
          gate.phase, gate.revision, ownerScope, ...windowBindings).first();
      return saved ? await state(deviceHash) : conflict();
    }
    if (action === 'test' && fields(body, 'action,device_hash,revision')) {
      const gate = await readGate(db, ownerScope, deviceHash);
      if (!owner || gate.phase !== 'owner_test' || !await canUse(gate)) return fail(403, 'test_unavailable');
      const device = await readDevice(db, deviceHash);
      if (!device || device.scope !== scope || device.revision !== revision || device.revoked_at_ms !== null
        || !device.test_device || !device.enabled || await stale(device, true)) return conflict();
      const result = await testOnce(db, env, subject, gate, device);
      if (result === 'conflict') return fail(409, 'test_already_reserved');
      if (result !== 'accepted') return fail(503, 'test_' + result);
      return await state(deviceHash);
    }
    return fail(400, 'invalid_action');
  } catch { return fail(503, 'push_unavailable'); }
}

// This endpoint is intentionally independent of the browser session: a service
// worker may run long after sign-out. Only the handset receives the random proof.
// A valid-shaped POST always gets the same reply, including replays and misses.
export async function memberPushReceipt(request: Request, env: PushEnv): Promise<Response> {
  const fail = (status: number, error: string) => reply(request, status, { error });
  try {
    if (request.method !== 'POST') return fail(405, 'method_not_allowed');
    if (!validOrigin(request, env, '/cloud-app/notify-receipt')) return fail(403, 'origin_required');
    const body = await readJson(request, 512);
    if (body instanceof Response) return body;
    const { proof, stage } = body;
    if (!fields(body, 'proof,stage') || !hash(proof)
      || (stage !== 'received' && stage !== 'displayed' && stage !== 'display_failed' && stage !== 'clicked')) {
      return fail(400, 'invalid_receipt');
    }
    const db = await database(env);
    const scope = await pushScope(env.CLOUD_OWNER_DISCORD_ID || '');
    const proofHash = await digest(proof);
    const now = Date.now();
    const column = stage + '_at_ms';
    // The handset can beat the sender's final UPDATE. Keep provider status
    // independent and never infer a tap from an earlier stage or vice versa.
    const compatible = stage === 'display_failed' ? 'clicked_at_ms IS NULL AND displayed_at_ms IS NULL'
      : stage === 'received' ? '1' : 'display_failed_at_ms IS NULL';
    await db.prepare('UPDATE new_a_push_test SET ' + column + '=max(?,reserved_at_ms) WHERE '
      + column + ' IS NULL AND ' + compatible + ` AND singleton=1 AND proof_hash=? AND scope=?
        AND status IN ('reserved','accepted','unknown') AND reserved_at_ms BETWEEN ? AND ?
        AND EXISTS (SELECT 1 FROM new_a_push_devices d CROSS JOIN new_a_push_gate g
          WHERE g.singleton=1 AND g.phase='owner_test' AND d.test_device=1
          AND d.scope=new_a_push_test.scope AND d.device_hash=new_a_push_test.device_hash
          AND d.enrolled_at_ms BETWEEN g.updated_at_ms AND new_a_push_test.reserved_at_ms
          AND d.enabled=1 AND d.revoked_at_ms IS NULL AND (d.expires_at_ms IS NULL OR d.expires_at_ms>?))
        RETURNING singleton`)
      .bind(now, proofHash, scope, now - 86400000, now + 1000, now).first();
    return reply(request, 204);
  } catch { return fail(503, 'receipt_unavailable'); }
}
