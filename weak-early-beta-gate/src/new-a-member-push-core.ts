import { currentMembership } from './cloud-api';
import { readBackgroundDiscordRole, type BackgroundPushEnv } from './cloud-push-dispatch';
import {
  NEW_A_OWNER_REGISTRATION_MODE, allowedEndpoint, decode, encode, encryptPushPayload,
  registrationConfigured, validateSubscription, vapidAuthorization, type PushSubscription,
} from './cloud-web-push';
import { digest } from './new-a-private';
import { memberStateBinding, type MemberDatabases } from './new-a-member-storage';
import { plannedHoldingExit } from './new-a-market-calendar';
import { campaignActive, campaignEnd, hasMemberRoleConfiguration, type RoleEnv } from './new-a-role-facade';

export type PushEnv = BackgroundPushEnv & RoleEnv & MemberDatabases;
export type NoticeChoices = { entry: boolean; exit: boolean; rights: boolean; earnings: boolean };
export type PushPayload = { v: 1; title: string; body: string; tag: string } &
  ({ kind: 'test'; proof: string } | { kind: 'daily' });
type Device = { scope: string; device_hash: string; sealed: string };
type OpenDevice = { subject: string; subscription: PushSubscription; expires_at: number | null };
type PushResult = { status: 'accepted' | 'expired' | 'held' | 'rejected' | 'unknown'; reason: string };
type ReservedNotice = { source: 'dispatch'; payload: PushPayload } | { source: 'self_test'; proof: string };

const testTemplate = {
  v: 1, kind: 'test', title: '天底極致 Cloud 2.0',
  body: 'テスト通知です。タップして受信を確認してください', tag: 'cloud-member-device-test',
} as const;

const hash = /^[a-f0-9]{64}$/;
const validSubject = (value: unknown): value is string => typeof value === 'string' && /^\d{17,20}$/.test(value);
const utf8 = (value: string) => Uint8Array.from(new TextEncoder().encode(value));
const deviceDomain = 'new-a-member-push-device-v1';
class ExpiredDevice extends Error {
  constructor() { super('expired_subscription'); }
}

export function randomProof(): string {
  return Array.from(crypto.getRandomValues(new Uint8Array(32)), b => b.toString(16).padStart(2, '0')).join('');
}

export function parseChoices(value: unknown): NoticeChoices | null {
  if (!value || typeof value !== 'object' || Array.isArray(value)
    || Object.keys(value).sort().join(',') !== 'earnings,entry,exit,rights') return null;
  const { entry, exit, rights, earnings } = value as Record<string, unknown>;
  return typeof entry === 'boolean' && typeof exit === 'boolean' && typeof rights === 'boolean'
    && typeof earnings === 'boolean' ? { entry, exit, rights, earnings } : null;
}

export async function pushScope(subject: string): Promise<string> {
  if (!validSubject(subject)) throw new Error('invalid_subject');
  return digest(JSON.stringify(['new-a-member-selection-v1', subject]));
}

// Keep the production paid policy intact, including for legacy senders. Only
// freshPushEligibility below allows the time-limited member campaign exception.
function configured(env: PushEnv): boolean {
  if (!memberStateBinding(env)
    || env.CLOUD_MEMBER_STAGE_ORIGIN !== undefined || !hasMemberRoleConfiguration(env)
    || env.CLOUD_MEMBER_VIEW_ENABLED !== 'true' || env.CLOUD_MEMBER_AUDIENCE !== 'tiered'
    || env.CLOUD_PUSH_MODE !== NEW_A_OWNER_REGISTRATION_MODE || env.CLOUD_NEW_A_OWNER_PUSH_ENABLED !== 'false'
    || env.CLOUD_PUSH_SCHEDULER_ENABLED !== 'false' || env.CLOUD_PUSH_AUDIENCE !== 'paid'
    || env.CLOUD_PUSH_MEMBERSHIP_POLICY !== 'whop_managed_discord_role'
    || !validSubject(env.CLOUD_OWNER_DISCORD_ID) || !env.CLOUD_DISCORD_BOT_TOKEN?.trim()
    || !env.SESSION_SECRET?.trim() || !env.CLOUD_VAPID_PRIVATE_KEY || !registrationConfigured(env)) return false;
  return env.CLOUD_PUSH_ALLOWED_ORIGINS!.split(',').every(item => {
    const origin = item.trim();
    if (!/^https:\/\/[a-z0-9.-]+$/.test(origin)) return false;
    const url = new URL(origin);
    const labels = url.hostname.split('.');
    return url.origin === origin && labels.length >= 2 && /^[a-z]+$/.test(labels[labels.length - 1])
      && labels.every(label => /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(label));
  });
}

export async function pushConfigured(env: PushEnv): Promise<boolean> {
  try {
    if (!configured(env)) return false;
    // Check the actual signing pair locally, before requesting browser permission.
    await vapidAuthorization(new URL(env.CLOUD_PUSH_ALLOWED_ORIGINS!.split(',')[0].trim()), env);
    return true;
  } catch { return false; }
}

export async function freshPaid(env: PushEnv, subject: string): Promise<boolean> {
  try {
    if (!configured(env) || !validSubject(subject)) throw new Error('invalid_configuration');
    const identity = await readBackgroundDiscordRole(env, subject);
    // The existing helper omits the subject when Discord could not be checked.
    // Only a verified member with an explicit role list can be classified free.
    if (identity.subject !== subject || typeof identity.discord_authorized !== 'boolean')
      throw new Error('role_unavailable');
    const membership = await currentMembership(env, subject, identity.discord_authorized);
    if (membership.status === 'free' && !identity.discord_authorized) return false;
    if (membership.status === 'paid' && identity.discord_authorized) return true;
  } catch { /* Never disclose a provider response, token, or account in an error. */ }
  throw new Error('fresh_membership_unavailable');
}

export async function freshPushEligibility(
  env: PushEnv, subject: string,
): Promise<'premium' | 'beta' | 'ineligible'> {
  const started = Date.now();
  // freshPaid only returns false for a verified guild member. Lookup failures,
  // guests and mismatched identities must not be downgraded to free members.
  if (await freshPaid(env, subject)) return 'premium';
  const checked = Date.now();
  return checked >= started && campaignActive(started) && campaignActive(checked) ? 'beta' : 'ineligible';
}

// Derive a purpose-specific key for each envelope. The account, endpoint hash
// and VAPID key are authenticated, preventing a copied row from changing owner.
async function deviceCipher(env: PushEnv, scope: string, deviceHash: string, iv: Uint8Array<ArrayBuffer>) {
  if (!hash.test(scope) || !hash.test(deviceHash) || !env.SESSION_SECRET?.trim() || !env.CLOUD_VAPID_PUBLIC_KEY)
    throw new Error('invalid_device');
  const root = await crypto.subtle.importKey('raw', utf8(env.SESSION_SECRET), 'HKDF', false, ['deriveBits']);
  const bits = await crypto.subtle.deriveBits({ name: 'HKDF', hash: 'SHA-256', salt: iv, info: utf8(deviceDomain) }, root, 256);
  const key = await crypto.subtle.importKey('raw', bits, 'AES-GCM', false, ['encrypt', 'decrypt']);
  const additionalData = utf8(JSON.stringify([deviceDomain, scope, deviceHash, env.CLOUD_VAPID_PUBLIC_KEY]));
  return { key, algorithm: { name: 'AES-GCM', iv, additionalData, tagLength: 128 } };
}

async function checkedSubscription(env: PushEnv, value: unknown) {
  const subscription = await validateSubscription(value, env);
  const url = allowedEndpoint(subscription.endpoint, env);
  const expires_at = (value as { expirationTime?: number | null }).expirationTime ?? null;
  if (url.href !== subscription.endpoint || url.pathname.length < 2 || subscription.endpoint.includes('#')
    || (expires_at !== null && !Number.isSafeInteger(expires_at))) throw new Error('invalid_device');
  return { subscription, expires_at };
}

export async function sealDevice(env: PushEnv, subject: string, value: unknown): Promise<Device & { expires_at: number | null }> {
  try {
    if (!configured(env)) throw new Error('invalid_configuration');
    const scope = await pushScope(subject);
    const { subscription, expires_at } = await checkedSubscription(env, value);
    const device_hash = await digest(subscription.endpoint);
    const iv = crypto.getRandomValues(new Uint8Array(12));
    const { key, algorithm } = await deviceCipher(env, scope, device_hash, iv);
    const plaintext = utf8(JSON.stringify({ subject, subscription, expires_at }));
    const sealed = '1.' + encode(iv) + '.' + encode(new Uint8Array(await crypto.subtle.encrypt(algorithm, key, plaintext)));
    return { scope, device_hash, sealed, expires_at };
  } catch { throw new Error('invalid_device'); }
}

export async function openDevice(env: PushEnv, scope: string, deviceHash: string, sealed: string): Promise<OpenDevice> {
  try {
    if (!configured(env) || typeof sealed !== 'string' || sealed.length > 4096) throw new Error('invalid_device');
    const match = /^1\.([A-Za-z0-9_-]{16})\.([A-Za-z0-9_-]+)$/.exec(sealed);
    if (!match) throw new Error('invalid_device');
    const { key, algorithm } = await deviceCipher(env, scope, deviceHash, decode(match[1], 12));
    // The subscription can be longer than the public-key decoder's 512 byte limit.
    const ciphertext = Uint8Array.from(atob(match[2].replace(/-/g, '+').replace(/_/g, '/')), c => c.charCodeAt(0));
    if (encode(ciphertext) !== match[2]) throw new Error('invalid_device');
    const raw = await crypto.subtle.decrypt(algorithm, key, ciphertext);
    const { subject, subscription, expires_at } = JSON.parse(new TextDecoder().decode(raw)) as OpenDevice;
    if (await pushScope(subject) !== scope || await digest(subscription.endpoint) !== deviceHash) throw new Error('invalid_device');
    if (expires_at !== null && expires_at <= Date.now()) throw new ExpiredDevice();
    const { endpoint, auth, p256dh } = subscription;
    const restored = await checkedSubscription(env, { endpoint, expirationTime: expires_at, keys: { auth, p256dh } });
    return { subject, ...restored };
  } catch (error) {
    if (error instanceof ExpiredDevice) throw error;
    throw new Error('invalid_device');
  }
}

// Never allow user-supplied content or destinations to travel with a notification.
// Daily messages contain only a date and the ordered, non-zero category counts.
function validPayload(value: PushPayload): boolean {
  if (!value || value.v !== 1 || value.title !== testTemplate.title
    || typeof value.body !== 'string' || typeof value.tag !== 'string') return false;
  const keys = Object.keys(value).sort().join(',');
  if (value.kind === 'test') {
    return keys === 'body,kind,proof,tag,title,v' && value.tag === testTemplate.tag
      && value.body === testTemplate.body
      && typeof value.proof === 'string' && hash.test(value.proof);
  }
  if (value.kind !== 'daily' || keys !== 'body,kind,tag,title,v'
    || !/^cloud-daily-\d{4}-\d{2}-\d{2}$/.test(value.tag) || value.body.length > 160) return false;
  const day = value.tag.slice('cloud-daily-'.length);
  const date = new Date(day + 'T00:00:00Z');
  if (!Number.isFinite(date.getTime()) || date.toISOString().slice(0, 10) !== day) return false;
  const [header, ...lines] = value.body.split('\n');
  const label = (date.getUTCMonth() + 1) + '/' + date.getUTCDate() + '（' + '日月火水木金土'[date.getUTCDay()] + '）';
  if (header !== label || lines.length < 1 || lines.length > 4) return false;
  const categories = ['仮想保有開始候補', '仮想保有終了予定', '権利付最終日', '決算発表予定'];
  let last = -1;
  for (const line of lines) {
    const fields = /^(\S+) ([1-9]\d{0,2}|1000)件(.*)$/.exec(line);
    if (!fields || categories.indexOf(fields[1]) <= last) return false;
    last = categories.indexOf(fields[1]);
    const suffix = fields[3];
    if (fields[1] === '仮想保有開始候補' && suffix) {
      const warning = /^（開始日は権利落ち日 ([1-9]\d{0,2}|1000)件）$/.exec(suffix);
      if (!warning || Number(warning[1]) > Number(fields[2])) return false;
    } else if (fields[1] === '権利付最終日') {
      const next = plannedHoldingExit(day, day, 2);
      if (!next || suffix !== '（権利落ち ' + Number(next.slice(5, 7)) + '/' + Number(next.slice(8)) + '）') return false;
    } else if (suffix) return false;
  }
  return true;
}

// A test passed to the original dispatcher is always the paid owner's pilot.
export async function sendMemberPush(
  env: PushEnv, device: Device, payload: PushPayload, recheck: (subject: string) => Promise<boolean>,
): Promise<PushResult> {
  return sendReservedNotice(env, device, { source: 'dispatch', payload }, recheck);
}

// The separate member action takes only a server-generated proof. Its caller
// must verify the signed session, current browser and matching reservation.
export async function sendMemberSelfTest(
  env: PushEnv, device: Device, proof: string, recheck: (subject: string) => Promise<boolean>,
): Promise<PushResult> {
  return sendReservedNotice(env, device, { source: 'self_test', proof }, recheck);
}

// Called only for a pre-reserved device. The fresh role check and caller's
// authoritative re-read must both succeed immediately before the single POST.
async function sendReservedNotice(
  env: PushEnv, device: Device, notice: ReservedNotice, recheck: (subject: string) => Promise<boolean>,
): Promise<PushResult> {
  const expired: PushResult = { status: 'expired', reason: 'subscription_expired' };
  let endpoint: URL, authorization: string, body: Uint8Array<ArrayBuffer>, test: boolean;
  let ttl = notice.source === 'self_test' ? 60 : 300, timeout = 8000;
  try {
    const payload = notice.source === 'self_test' ? { ...testTemplate, proof: notice.proof } : notice.payload;
    if (!configured(env) || typeof recheck !== 'function' || !validPayload(payload))
      return { status: 'held', reason: 'invalid_dispatch' };
    const message = JSON.stringify(payload);
    test = payload.kind === 'test';
    const pilot = test && notice.source === 'dispatch';
    const { subject, subscription, expires_at } = await openDevice(env, device.scope, device.device_hash, device.sealed);
    if (pilot && subject !== env.CLOUD_OWNER_DISCORD_ID) return { status: 'held', reason: 'owner_required' };
    endpoint = allowedEndpoint(subscription.endpoint, env);
    authorization = await vapidAuthorization(endpoint, env);
    body = await encryptPushPayload(subscription, message);
    const started = Date.now();
    const eligibility = await freshPushEligibility(env, subject);
    if (pilot && eligibility !== 'premium') return { status: 'held', reason: 'fresh_paid_membership_required' };
    if (eligibility === 'ineligible' || (eligibility === 'beta' && !campaignActive(started)))
      return { status: 'held', reason: 'fresh_membership_required' };
    if (await recheck(subject) !== true || !configured(env))
      return { status: 'held', reason: 'final_recheck_required' };
    allowedEndpoint(endpoint.href, env);
    const now = Date.now();
    if (now < started || now - started > 30000) return { status: 'held', reason: 'final_recheck_required' };
    if (expires_at !== null && expires_at <= now) return expired;
    if (eligibility === 'beta') {
      if (!campaignActive(now)) return { status: 'held', reason: 'campaign_ended' };
      // RFC 8030 section 5.2: budget for transit before the provider's TTL
      // starts. Zero TTL permits an immediate attempt without offline storage.
      const remaining = campaignEnd - now;
      timeout = Math.min(timeout, remaining);
      ttl = Math.min(ttl, Math.floor((remaining - timeout) / 1000));
    }
  } catch (error) {
    if (error instanceof ExpiredDevice) return expired;
    return { status: 'held', reason: 'final_qualification_unavailable' };
  }
  try {
    const response = await fetch(endpoint.href, {
      // Do not follow a provider redirect. Only the original endpoint can accept this POST.
      method: 'POST', body, redirect: 'manual', cache: 'no-store', signal: AbortSignal.timeout(timeout),
      headers: { Authorization: authorization, TTL: String(ttl), Urgency: test ? 'high' : 'normal',
        'Content-Encoding': 'aes128gcm', 'Content-Type': 'application/octet-stream' },
    });
    // Do not retain provider response bodies or an open connection in a batch.
    await response.body?.cancel().catch(() => undefined);
    // A self-test receipt may retain only bounded, non-secret provider signals.
    // WNS "received" means processed by WNS, not delivered to the browser.
    const wns = response.headers.get('X-WNS-Status')?.toLowerCase();
    const wnsStatus = wns && ['received', 'dropped', 'channelthrottled'].includes(wns) ? wns : 'unspecified';
    const diagnostic = `provider_http_${response.status}_wns_${wnsStatus}`;
    if (notice.source === 'self_test') {
      if (response.status === 404 || response.status === 410) return { status: 'expired', reason: diagnostic };
      if (wnsStatus === 'dropped' || wnsStatus === 'channelthrottled') return { status: 'rejected', reason: diagnostic };
      return { status: response.ok ? 'accepted' : 'rejected', reason: diagnostic };
    }
    if (response.ok) return { status: 'accepted', reason: 'provider_accepted_not_arrival' };
    if (response.status === 404 || response.status === 410) return expired;
    return { status: 'rejected', reason: 'provider_rejected' };
  } catch { return { status: 'unknown', reason: 'delivery_outcome_unknown_no_auto_retry' }; }
}
