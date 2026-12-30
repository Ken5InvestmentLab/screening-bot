import { plannedHoldingExit } from './new-a-market-calendar';
import { createNewAMemberCurrentReader } from './new-a-member-current';
import { memberStateBinding, memberStateSession } from './new-a-member-storage';
import { parseChoices, pushConfigured, pushScope, sendMemberPush,
  type NoticeChoices, type PushEnv, type PushPayload } from './new-a-member-push-core';
import { createMemberReferenceReader } from './new-a-member-reference';
import { memberReleaseScope } from './new-a-member-release';
import type { ReadyPointer } from './new-a-member-services';
import { DATASET_ID, digest } from './new-a-private';
import { memberAudience, memberOrigin } from './new-a-role-facade';
import type { OperationalBuild } from './operational-readback';

type Environment = PushEnv & { CLOUD_VERSION_METADATA?: { id?: string; tag?: string } };
type Batch = {
  created_at_ms: number; expires_at_ms: number; used_at_ms: number; worker_version: string;
  source_commit: string; gate_revision: number; plan_json: string; devices_json: string;
};
type Target = { device_hash: string; revision: number };
type Device = Target & {
  scope: string; sealed: string; vapid_hash: string; enabled: number; choices_json: string;
  enrolled_at_ms: number; updated_at_ms: number; expires_at_ms: number | null; revoked_at_ms: number | null;
  selection_revision: number; selection_json: string | null; test_device: number; owner_device: string; proven_at_ms: number;
};
type Counts = Record<keyof NoticeChoices | 'entry_ex', number>;
type Plan = { source: ReadyPointer; for_date: string; plans: Record<string, Counts>; exDateLabel: string };
type Status = 'accepted' | 'suppressed' | 'rejected' | 'expired' | 'unknown';
const presets = ['defensive', 'medium', 'return_priority'];
const combinations = presets.flatMap(preset => [0, 1, 2, 3].map(mask => preset + ':' + mask));
const labels = { entry: '仮想保有開始候補', exit: '仮想保有終了予定', rights: '権利付最終日', earnings: '決算発表予定' };
const items = Object.keys(labels) as (keyof NoticeChoices)[];
const hex = /^[a-f0-9]{64}$/;
const headers = { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'private, no-store',
  'x-content-type-options': 'nosniff', 'cross-origin-resource-policy': 'same-origin' };
const reply = (status: number, result: object = { error: 'dispatch_unavailable' }) =>
  new Response(JSON.stringify(result), { status, headers });

function exact(value: unknown, keys: string[]): value is Record<string, unknown> {
  return !!value && typeof value === 'object' && !Array.isArray(value)
    && Object.keys(value).length === keys.length && keys.every(key => Object.hasOwn(value, key));
}
function positive(value: unknown): value is number {
  return typeof value === 'number' && Number.isSafeInteger(value) && value > 0;
}

// Only the publishing host has the original capability. Never accept a plan,
// subscription, user identifier or message from an HTTP caller.
async function tokenFrom(request: Request, env: Environment): Promise<string | null> {
  const url = new URL(request.url);
  if (memberOrigin(url, env) !== 'production' || memberAudience(env, 'production') !== 'tiered'
    || url.href !== url.origin + '/cloud-app/notify-dispatch' || request.method !== 'POST'
    || (request.headers.has('host') && request.headers.get('host') !== url.host)
    || ['origin', 'referer', 'sec-fetch-site', 'cookie', 'content-encoding'].some(name => request.headers.has(name))
    || !/^application\/json(?:\s*;\s*charset=utf-8)?$/i.test(request.headers.get('content-type') ?? '')
    || Number(request.headers.get('content-length')) > 256 || !request.body) return null;
  const reader = request.body.getReader();
  const bytes = new Uint8Array(256);
  let offset = 0;
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    if (offset + value.byteLength > bytes.length) { await reader.cancel(); return null; }
    bytes.set(value, offset);
    offset += value.byteLength;
  }
  const raw = new TextDecoder().decode(bytes.subarray(0, offset));
  return /^[\t\r\n ]*\{[\t\r\n ]*"token"[\t\r\n ]*:[\t\r\n ]*"([0-9a-f]{64})"[\t\r\n ]*\}[\t\r\n ]*$/.exec(raw)?.[1] ?? null;
}

function parsePlan(raw: string): Plan | null {
  const plan = JSON.parse(raw);
  if (!exact(plan, ['source', 'for_date', 'plans']) || !exact(plan.plans, combinations)
    || !exact(plan.source, ['status', 'dataset_id', 'revision', 'as_of', 'source_version'])) return null;
  const source = plan.source;
  if (source.status !== 'READY' || typeof source.dataset_id !== 'string' || !DATASET_ID.test(source.dataset_id)
    || !positive(source.revision) || typeof source.as_of !== 'string' || typeof source.source_version !== 'string'
    || !hex.test(source.source_version) || typeof plan.for_date !== 'string'
    || plannedHoldingExit(source.as_of, source.as_of, 2) !== plan.for_date) return null;
  // The holding alert is for the last cum-rights session. Its ex-date is the
  // next trading day, including across holidays. Never trust a supplied label.
  const exDate = plannedHoldingExit(plan.for_date, plan.for_date, 2);
  const plans: Record<string, Counts> = {};
  for (const [key, counts] of Object.entries(plan.plans)) {
    if (!exact(counts, [...items, 'entry_ex'])
      || !Object.values(counts).every(value => value === 0 || (positive(value) && value <= 1000))
      || typeof counts.entry_ex !== 'number' || typeof counts.entry !== 'number' || counts.entry_ex > counts.entry
      || (counts.rights !== 0 && !exDate)) return null;
    plans[key] = counts as Counts;
  }
  const exDateLabel = exDate ? Number(exDate.slice(5, 7)) + '/' + Number(exDate.slice(8)) : '';
  return { source: source as ReadyPointer, for_date: plan.for_date, plans, exDateLabel };
}
function targets(raw: string): Target[] | null {
  const devices = JSON.parse(raw);
  if (!Array.isArray(devices) || devices.length < 1 || devices.length > 3
    || devices.some(item => !exact(item, ['device_hash', 'revision'])
      || typeof item.device_hash !== 'string' || !hex.test(item.device_hash) || !positive(item.revision))
    || new Set(devices.map(item => item.device_hash)).size !== devices.length) return null;
  return devices;
}
function current(batch: Batch, plan: Plan): boolean {
  const now = Date.now();
  // A delayed publication remains relevant through the trading date shown
  // in the notice. parsePlan verifies that date against the JPX calendar.
  const close = Date.parse(plan.source.as_of + 'T15:30:00+09:00');
  const endExclusive = Date.parse(plan.for_date + 'T00:00:00+09:00') + 86_400_000;
  return positive(batch.created_at_ms) && positive(batch.expires_at_ms) && positive(batch.used_at_ms)
    && close <= batch.created_at_ms && batch.created_at_ms <= batch.used_at_ms && batch.used_at_ms <= now
    && now < endExclusive
    && now < batch.expires_at_ms && batch.expires_at_ms <= batch.created_at_ms + 180_000;
}
function matches(source: ReadyPointer, active: ReadyPointer | null): boolean {
  return !!active && source.dataset_id === active.dataset_id && source.status === active.status
    && source.revision === active.revision && source.as_of === active.as_of && source.source_version === active.source_version;
}
async function published(env: Environment, build: OperationalBuild, source: ReadyPointer, subject: string): Promise<boolean> {
  // Member pages can serve a previous fully published generation during a
  // rollout. Daily messages require the current owner AND member generation.
  const [owner, member, release, reference] = await Promise.all([
    createNewAMemberCurrentReader(env.CLOUD_DB)(),
    createNewAMemberCurrentReader(env.CLOUD_DB, env.CLOUD_MEMBER_DB)(),
    memberReleaseScope(env.CLOUD_MEMBER_DB, build, env.CLOUD_VERSION_METADATA, subject, 'premium'),
    createMemberReferenceReader(env.CLOUD_MEMBER_DB).capture(source, 0, true),
  ]);
  // capture probes the READY markers for all four event-filter projections.
  return release === 'enabled' && !!reference.digest && matches(source, member) && matches(source, owner);
}

function selection(row: Device): string | null {
  if (row.selection_revision === 0 && row.selection_json === null) return 'return_priority:0';
  if (!positive(row.selection_revision) || !row.selection_json) return null;
  const value = JSON.parse(row.selection_json);
  if (!exact(value, ['preset', 'event_filter']) || typeof value.preset !== 'string' || !presets.includes(value.preset)
    || typeof value.event_filter !== 'number' || !Number.isInteger(value.event_filter)
    || value.event_filter < 0 || value.event_filter > 3) return null;
  return value.preset + ':' + value.event_filter;
}
function notice(plan: Plan, device: Device): PushPayload | null {
  const key = selection(device);
  const choices = parseChoices(JSON.parse(device.choices_json));
  if (!key || !choices) return null;
  const counts = plan.plans[key];
  const lines = items.filter(item => choices[item] && counts[item] > 0).map(item => {
    const line = labels[item] + ' ' + counts[item] + '件';
    // A candidate first published at the cum-rights close must carry its own
    // warning even when the separate alert for existing holdings is disabled.
    if (item === 'entry' && counts.entry_ex > 0) return line + '（開始日は権利落ち日 ' + counts.entry_ex + '件）';
    if (item === 'rights') return line + '（権利落ち ' + plan.exDateLabel + '）';
    return line;
  });
  if (!lines.length) return null;
  const day = new Date(plan.for_date + 'T00:00:00Z');
  const label = (day.getUTCMonth() + 1) + '/' + day.getUTCDate() + '（' + '日月火水木金土'[day.getUTCDay()] + '）';
  return { v: 1, kind: 'daily', title: '天底極致 Cloud 2.0', body: [label, ...lines].join('\n'), tag: 'cloud-daily-' + plan.for_date };
}

// The check inside sendMemberPush is a new primary read, after the role lookup.
// A changed gate, plan, rollout or reservation invalidates the whole request.
const deviceSql = `
  SELECT d.device_hash, d.scope, d.sealed, d.vapid_hash, d.revision, d.enabled, d.choices_json,
    d.enrolled_at_ms, d.updated_at_ms, d.expires_at_ms, d.revoked_at_ms, d.test_device,
    COALESCE(s.revision,0) AS selection_revision, s.view_json AS selection_json,
    t.device_hash AS owner_device, max(t.accepted_at_ms,t.clicked_at_ms) AS proven_at_ms
  FROM new_a_push_devices d
  LEFT JOIN new_a_member_settings s ON s.scope=d.scope
  JOIN new_a_push_batches b ON b.token_hash=?
  JOIN new_a_push_gate g ON g.singleton=1 AND g.phase='paid' AND g.revision=b.gate_revision
  JOIN new_a_push_test t ON t.singleton=1 AND t.status='accepted' AND t.scope=?
  JOIN new_a_push_devices pilot ON pilot.device_hash=t.device_hash AND pilot.scope=t.scope AND pilot.test_device=1
  WHERE d.device_hash=? AND t.display_failed_at_ms IS NULL AND pilot.enrolled_at_ms<=t.reserved_at_ms
    AND t.accepted_at_ms BETWEEN t.reserved_at_ms AND g.updated_at_ms
    AND t.clicked_at_ms BETWEEN t.reserved_at_ms AND g.updated_at_ms
    AND g.updated_at_ms<=b.created_at_ms AND b.used_at_ms=? AND b.created_at_ms=? AND b.expires_at_ms=?
    AND b.gate_revision=? AND b.worker_version=? AND b.source_commit=? AND b.plan_json=? AND b.devices_json=?
    AND (?=0 OR EXISTS (
      SELECT 1 FROM new_a_push_deliveries r
      WHERE r.device_hash=d.device_hash AND r.as_of=? AND r.token_hash=b.token_hash
        AND r.device_revision=? AND r.selection_revision=? AND r.status='reserved'
    ))`;

function eligible(row: Device, target: Target, batch: Batch, ownerScope: string, vapidHash: string): boolean {
  return row.enabled === 1 && row.revoked_at_ms === null && row.device_hash === target.device_hash
    && row.revision === target.revision && row.vapid_hash === vapidHash && hex.test(row.scope)
    && positive(row.enrolled_at_ms) && positive(row.updated_at_ms)
    && row.enrolled_at_ms <= row.updated_at_ms && row.updated_at_ms <= batch.created_at_ms
    && (row.expires_at_ms === null || (positive(row.expires_at_ms) && row.expires_at_ms > Date.now()))
    && ((row.test_device === 0 && row.enrolled_at_ms >= row.proven_at_ms)
      || (row.test_device === 1 && row.scope === ownerScope && row.device_hash === row.owner_device));
}

export async function dispatchMemberPush(request: Request, env: Environment, build: OperationalBuild): Promise<Response> {
  try {
    const token = await tokenFrom(request, env);
    const db = memberStateBinding(env);
    if (!token || !db) return reply(403);
    const state = await memberStateSession(env);
    const sql = (query: string) => db.withSession('first-primary').prepare(query);
    const tokenHash = await digest(token);
    // Burn the capability before validation, even on configuration or release
    // failures. A lost HTTP response must never turn into another delivery.
    const batch = await state.prepare(`UPDATE new_a_push_batches SET used_at_ms=?
      WHERE token_hash=? AND used_at_ms IS NULL
      RETURNING created_at_ms, expires_at_ms, used_at_ms, worker_version, source_commit, gate_revision,
        CASE WHEN length(plan_json)<=8192 THEN plan_json END AS plan_json,
        CASE WHEN length(devices_json)<=1024 THEN devices_json END AS devices_json`)
      .bind(Date.now(), tokenHash).first<Batch>();
    if (!batch || !batch.plan_json || !batch.devices_json || !positive(batch.gate_revision)
      || batch.worker_version !== env.CLOUD_VERSION_METADATA?.id || batch.source_commit !== build.source_commit
      || build.target.database !== 'tentei-cloud-settings') return reply(409);
    const plan = parsePlan(batch.plan_json);
    const devices = targets(batch.devices_json);
    const owner = env.CLOUD_OWNER_DISCORD_ID;
    if (!plan || !devices || !current(batch, plan) || !owner || !env.CLOUD_VAPID_PUBLIC_KEY
      || !await pushConfigured(env) || !await published(env, build, plan.source, owner)) return reply(409);

    const ownerScope = await pushScope(owner);
    const vapidHash = await digest(env.CLOUD_VAPID_PUBLIC_KEY);
    const day = plan.source.as_of;
    const counts: Record<Status, number> = { accepted: 0, suppressed: 0, rejected: 0, expired: 0, unknown: 0 };
    for (const target of devices) {
      // The release policy belongs to the publication DB. The initial
      // published() check covers the first target. Recheck on the primary
      // before each later reservation and again before every provider call.
      if (target !== devices[0] && await memberReleaseScope(env.CLOUD_MEMBER_DB, build,
        env.CLOUD_VERSION_METADATA, owner, 'premium') !== 'enabled') return reply(409);
      const read = (prior?: Device) => sql(deviceSql).bind(tokenHash, ownerScope, target.device_hash,
        batch.used_at_ms, batch.created_at_ms, batch.expires_at_ms, batch.gate_revision, batch.worker_version,
        batch.source_commit, batch.plan_json, batch.devices_json, prior ? 1 : 0, day, target.revision,
        prior?.selection_revision ?? 0).first<Device>();
      const row = await read();
      if (!row || !current(batch, plan)) return reply(409);
      // One durable reservation per device and session. Also block overlapping
      // batches while an earlier send has an unresolved outcome, even on crash.
      const reservation = await sql(`INSERT INTO new_a_push_deliveries
        (device_hash, as_of, token_hash, device_revision, selection_revision, status, updated_at_ms)
        SELECT ?,?,?,?,?,'reserved',? WHERE NOT EXISTS (
          SELECT 1 FROM new_a_push_deliveries WHERE as_of=? AND status IN ('reserved','unknown')
        ) AND NOT EXISTS (
          SELECT 1 FROM json_each(?) e JOIN new_a_push_deliveries r
            ON r.device_hash=json_extract(e.value,'$.device_hash') AND r.as_of=? WHERE r.token_hash<>?
        ) ON CONFLICT(device_hash,as_of) DO NOTHING RETURNING status`)
        .bind(target.device_hash, day, tokenHash, target.revision, row.selection_revision, Date.now(),
          day, batch.devices_json, day, tokenHash).first<{ status: string }>();
      if (reservation?.status !== 'reserved') return reply(409);

      let status: Status = 'suppressed';
      let halted = false;
      const message = eligible(row, target, batch, ownerScope, vapidHash) ? notice(plan, row) : null;
      if (message && current(batch, plan)) {
        const result = await sendMemberPush(env, row, message, async subject => {
          halted = true;
          if (await pushScope(subject) !== row.scope || !current(batch, plan)
            || !await published(env, build, plan.source, subject)) return false;
          const fresh = await read(row);
          if (!fresh || !current(batch, plan)) return false;
          halted = false;
          return eligible(fresh, target, batch, ownerScope, vapidHash)
            && fresh.scope === row.scope && fresh.sealed === row.sealed && fresh.choices_json === row.choices_json
            && fresh.selection_revision === row.selection_revision && fresh.selection_json === row.selection_json
            && fresh.expires_at_ms === row.expires_at_ms && fresh.updated_at_ms === row.updated_at_ms
            && fresh.enrolled_at_ms === row.enrolled_at_ms && fresh.test_device === row.test_device;
        });
        status = result.status === 'held' ? 'suppressed' : result.status;
      }
      const now = Date.now();
      const saved = await sql(`UPDATE new_a_push_deliveries SET status=?, updated_at_ms=?
        WHERE device_hash=? AND as_of=? AND token_hash=? AND device_revision=?
          AND selection_revision=? AND status='reserved' RETURNING status`)
        .bind(status, now, target.device_hash, day, tokenHash, target.revision, row.selection_revision)
        .first<{ status: string }>();
      if (saved?.status !== status) return reply(503);
      counts[status]++;
      if (status === 'unknown') break;
      if (halted) return reply(409);
      if (status === 'expired') {
        // A replacement enrollment made during the provider call stays intact.
        await sql(`UPDATE new_a_push_devices SET enabled=0, expires_at_ms=?, revision=revision+1, updated_at_ms=?
          WHERE device_hash=? AND revision=? AND scope=? AND revoked_at_ms IS NULL AND enabled=1 RETURNING revision`)
          .bind(now, now, row.device_hash, target.revision, row.scope).first();
      }
    }
    return reply(200, counts);
  } catch {
    // Neither caller nor logs should receive tokens, device data or DB errors.
    return reply(503);
  }
}
