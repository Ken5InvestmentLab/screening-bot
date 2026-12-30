import { campaignActive, campaignExitPath, hasMemberRoleConfiguration, isMemberViewPath, memberAudience, memberOrigin, roleFacade, type RoleEnv } from './new-a-role-facade';
import { memberServices, type MemberAdapters } from './new-a-member-services';
import { reportIdentity, reportSessionIdentity, reportVerifiedSessionSubject } from './shared-report-gate';
import { cloudReportRole } from './cloud-role-authority';
import type { CloudEnv } from './cloud-api';
import { createMemberReferenceReader } from './new-a-member-reference';
import { createNewAMemberCurrentReader } from './new-a-member-current';
import { createNewAMemberProjectionReader } from './new-a-member-projection';
import { createMemberPersonalReader, createMemberSettings, memberStateBinding, memberStateSession, type MemberDatabases } from './new-a-member-storage';
import { memberReleaseScope } from './new-a-member-release';
import { memberResponseObserver, OBSERVED_OWNER_MANIFEST } from './new-a-member-observation';
import type { OperationalBuild } from './operational-readback';
import { protectedReply, type TrustedOwnerContext } from './new-a-cloud';
import { FRAME_PATHS } from './research-a/frame.generated';
import { memberPushPreferences, memberPushReceipt } from './new-a-member-push';
import { dispatchMemberPush } from './new-a-member-push-dispatch';

type MemberEnv = CloudEnv & RoleEnv & MemberDatabases;

// A home-screen install fetches its manifest without the Discord cookie.
// These five fixed files contain only branding. Launching the app still
// navigates through the normal member authentication and release checks.
const manifestPath = '/cloud-app/app.webmanifest';
const appIcons = new Map([
  ['/cloud-app/cloud-180.png', 'cloud-180.png'],
  ['/cloud-app/cloud-192.png', 'cloud-192.png'],
  ['/cloud-app/cloud-512.png', 'cloud-512.png'],
  ['/cloud-app/cloud-maskable-512.png', 'cloud-maskable-512.png'],
]);
const appManifest = JSON.stringify({
  name: '天底極致 Cloud 2.0', short_name: '天底極致', lang: 'ja',
  id: '/weak_early_beta_latest.html', start_url: '/weak_early_beta_latest.html', scope: '/',
  display: 'standalone', theme_color: '#0c1424', background_color: '#0c1424',
  icons: [
    { src: '/cloud-app/cloud-192.png', sizes: '192x192', type: 'image/png', purpose: 'any' },
    { src: '/cloud-app/cloud-512.png', sizes: '512x512', type: 'image/png', purpose: 'any' },
    { src: '/cloud-app/cloud-maskable-512.png', sizes: '512x512', type: 'image/png', purpose: 'maskable' },
  ],
});

// Static, unprivileged worker. It never intercepts page requests or caches reports.
// The only receipt secret is inside one encrypted test notification.
const notifyScriptPath = '/cloud-app/notify-sw.js';
const notifyScript = String.raw`
'use strict';
const testTag = 'cloud-member-device-test';
const validProof = proof => typeof proof === 'string' && /^[a-f0-9]{64}$/.test(proof);
function payload(value) {
  if (!value || value.v !== 1 || value.title !== '天底極致 Cloud 2.0' || typeof value.body !== 'string'
    || typeof value.tag !== 'string') return false;
  const keys = Object.keys(value).sort().join(',');
  if (value.kind === 'test') {
    return keys === 'body,kind,proof,tag,title,v' && value.tag === testTag && validProof(value.proof)
      && value.body === 'テスト通知です。タップして受信を確認してください';
  }
  if (value.kind !== 'daily' || keys !== 'body,kind,tag,title,v' || !/^cloud-daily-\d{4}-\d{2}-\d{2}$/.test(value.tag)
    || value.body.length > 160) return false;
  const day = value.tag.slice('cloud-daily-'.length);
  const date = new Date(day + 'T00:00:00Z');
  if (!Number.isFinite(date.getTime()) || date.toISOString().slice(0,10) !== day) return false;
  const [heading, ...lines] = value.body.split('\n');
  if (heading !== (date.getUTCMonth() + 1) + '/' + date.getUTCDate() + '（' + '日月火水木金土'[date.getUTCDay()] + '）'
    || lines.length < 1 || lines.length > 4) return false;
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
      // The sender checks the exact JPX session. Compare canonical dates
      // here too, allowing for weekends, longer closures and a year change.
      if (date.getUTCDay() === 0 || date.getUTCDay() === 6) return false;
      const next = new Date(date.getTime());
      let match = false;
      for (let i = 0; i < 7; i++) {
        next.setUTCDate(next.getUTCDate() + 1);
        if (next.getUTCDay() === 0 || next.getUTCDay() === 6) continue;
        if (suffix === '（権利落ち ' + (next.getUTCMonth() + 1) + '/' + next.getUTCDate() + '）') {
          match = true;
          break;
        }
      }
      if (!match) return false;
    } else if (suffix) return false;
  }
  return true;
}
async function receipt(proof, stage) {
  if (!validProof(proof)) return;
  try {
    await fetch('/cloud-app/notify-receipt', {
      method: 'POST', mode: 'same-origin', credentials: 'omit', redirect: 'error',
      cache: 'no-store', referrerPolicy: 'origin',
      headers: { 'content-type': 'application/json' }, body: JSON.stringify({ proof, stage })
    });
  } catch { /* A missing receipt must never prevent display or cause another notification. */ }
}
async function display(value) {
  const test = value.kind === 'test';
  const received = test && receipt(value.proof, 'received');
  let stage = 'displayed';
  try {
    await self.registration.showNotification(value.title, {
      lang: 'ja', body: value.body, tag: value.tag, icon: '/cloud-app/cloud-192.png',
      data: test ? { kind: 'test', proof: value.proof } : { kind: 'daily' }
    });
  } catch { stage = 'display_failed'; }
  if (test) await Promise.allSettled([received, receipt(value.proof, stage)]);
}
self.addEventListener('install', event => event.waitUntil(self.skipWaiting()));
self.addEventListener('push', event => {
  let value;
  try { value = event.data && event.data.json(); } catch { return; }
  if (payload(value)) event.waitUntil(display(value));
});
self.addEventListener('notificationclick', event => {
  const { tag, data } = event.notification;
  event.notification.close();
  const test = data && data.kind === 'test' && tag === testTag && validProof(data.proof);
  if (!test && !(data && data.kind === 'daily' && /^cloud-daily-\d{4}-\d{2}-\d{2}$/.test(tag))) return;
  const path = test ? '/weak_early_beta_settings.html#notifications' : '/weak_early_beta_latest.html';
  event.waitUntil(Promise.allSettled([
    test && receipt(data.proof, 'clicked'),
    self.clients.openWindow(new URL(path, self.location.origin).href)
  ]));
});
`;

function isInstallResource(path: string): boolean {
  return path === manifestPath || appIcons.has(path) || path === notifyScriptPath;
}

async function installResource(request: Request, env: MemberEnv, url: URL): Promise<Response> {
  const reject = (status: number) => new Response(null, { status, headers: { 'cache-control': 'no-store' } });
  if (request.method !== 'GET' && request.method !== 'HEAD') return reject(405);
  if (url.search) return reject(404);
  const host = request.headers.get('host'), origin = request.headers.get('origin');
  if ((host && host !== url.host) || (origin && origin !== url.origin)
    || request.headers.get('sec-fetch-site') === 'cross-site') return reject(403);
  const headers = {
    'content-type': 'application/manifest+json; charset=utf-8',
    'cache-control': 'public, max-age=3600',
    'x-content-type-options': 'nosniff',
    'cross-origin-resource-policy': 'same-origin',
  };
  if (url.pathname === notifyScriptPath) {
    return new Response(request.method === 'HEAD' ? null : notifyScript, { headers: {
      ...headers, 'content-type': 'application/javascript; charset=utf-8', 'cache-control': 'no-store',
      'service-worker-allowed': '/cloud-app/',
      'content-security-policy': "default-src 'none'; connect-src 'self'; img-src 'self'",
    } });
  }
  if (url.pathname === manifestPath) {
    return new Response(request.method === 'HEAD' ? null : appManifest, { headers });
  }
  const name = appIcons.get(url.pathname);
  if (!name) return reject(404);
  try {
    const asset = await env.ASSETS.fetch('https://assets.local/new-a-assets/report-assets/' + name);
    if (asset.status !== 200 || !asset.body || asset.headers.get('content-type')?.split(';')[0] !== 'image/png') return reject(404);
    return new Response(request.method === 'HEAD' ? null : asset.body, {
      headers: { ...headers, 'content-type': 'image/png' },
    });
  } catch { return reject(503); }
}

function memberAdapters(env: MemberEnv): Omit<MemberAdapters, 'identity'> | undefined {
  const owner = env.CLOUD_DB;
  const member = env.CLOUD_MEMBER_DB;
  const secret = env.SESSION_SECRET;
  if (!owner || !member || owner === member || !secret
    || typeof owner.withSession !== 'function' || typeof member.withSession !== 'function') return undefined;
  const current = createNewAMemberCurrentReader(owner, member);
  return {
    current,
    reference: createMemberReferenceReader(member),
    common: createNewAMemberProjectionReader(member, current),
    preferences: async (request, subject, tier) => request.headers.has('x-cloud-member-push')
      ? memberPushPreferences(request, env, subject, tier)
      : createMemberSettings(await memberStateSession(env), secret)(request, subject, tier),
    personal: async (subject, source) => createMemberPersonalReader(await memberStateSession(env))(subject, source),
    asset: async request => {
      const pathname = new URL(request.url).pathname;
      const asset = await env.ASSETS.fetch(new URL(pathname, 'https://assets.local').toString());
      if (!asset.ok) return new Response(null, { status: 404 });
      return new Response(asset.body, { headers: {
        'content-type': pathname.endsWith('.png') ? 'image/png' : 'application/javascript; charset=utf-8',
      } });
    },
  };
}

export function isSharedOwnerPage(path: string): boolean {
  return isMemberViewPath(path) || FRAME_PATHS.includes(path) || isInstallResource(path);
}

export async function sharedOwnerPage(request: Request, env: MemberEnv, ownerContext: TrustedOwnerContext,
  build: OperationalBuild): Promise<Response> {
  const { subject } = ownerContext;
  if (!ownerContext.ownerAuthorized || !subject || subject !== env.CLOUD_OWNER_DISCORD_ID?.trim())
    return protectedReply(request, 401, { error: 'owner_required' });
  if (!ownerContext.current) return protectedReply(request, 503, { error: 'authentication_unavailable' });
  if (!ownerContext.roleAuthorized) return protectedReply(request, 403, { error: 'role_required' });
  const url = new URL(request.url);
  if (!isMemberViewPath(url.pathname) && FRAME_PATHS.includes(url.pathname)) {
    const response = protectedReply(request, 302, '', false);
    response.headers.set('location', url.pathname === '/weak_early_beta_analytics_free.html'
      ? '/weak_early_beta_analytics.html' : '/weak_early_beta_latest.html');
    return response;
  }
  const denial = protectedReply(request, 403, { error: 'role_required' });
  return await routeMemberView(request, env, denial, build, undefined, subject) ?? denial;
}

export function memberRouteCandidate(
  request: Request,
  env: MemberEnv,
  denial: Response,
  build: OperationalBuild,
  ctx?: ExecutionContext,
): Promise<Response | null> {
  return routeMemberView(request, env, denial, build, ctx);
}

function routeMemberView(
  request: Request,
  env: MemberEnv,
  denial: Response,
  build: OperationalBuild,
  ctx?: ExecutionContext,
  verifiedOwner?: string,
): Promise<Response | null> {
  if (env.CLOUD_MEMBER_VIEW_ENABLED !== 'true') return Promise.resolve(denial);
  const url = new URL(request.url);
  const scope = memberOrigin(url, env);
  const audience = scope && memberAudience(env, scope);
  if (isInstallResource(url.pathname) && scope && audience && hasMemberRoleConfiguration(env)
    && [302, 401, 403].includes(denial.status)) return installResource(request, env, url);
  // These POSTs have no login cookie. The payload can only prove receipt of a
  // reserved test or consume an already authorized, single-use publishing batch.
  const receipt = url.pathname === '/cloud-app/notify-receipt';
  if (receipt || url.pathname === '/cloud-app/notify-dispatch') {
    const h = request.headers;
    if (scope !== 'production' || audience !== 'tiered' || denial.status !== 401 || verifiedOwner
      || request.method !== 'POST' || url.href !== url.origin + url.pathname || h.has('cookie')
      || env.CLOUD_OWNER_ONLY_ENABLED !== 'true' || !hasMemberRoleConfiguration(env)
      || !memberStateBinding(env)
      || (h.has('host') && h.get('host') !== url.host)
      || (receipt ? h.get('origin') !== url.origin : h.has('origin') || h.has('referer') || h.has('sec-fetch-site'))) {
      return Promise.resolve(denial);
    }
    return receipt ? memberPushReceipt(request, env) : dispatchMemberPush(request, env, build);
  }
  const adapters = memberAdapters(env);
  const observe = !verifiedOwner && adapters && scope && audience && hasMemberRoleConfiguration(env) && denial.status === 403
    ? memberResponseObserver(request, build, {
      db: env.CLOUD_MEMBER_DB, ctx, version: env.CLOUD_VERSION_METADATA, owner: env.CLOUD_OWNER_DISCORD_ID, scope, audience,
    }) : undefined;
  if (observe && url.pathname === OBSERVED_OWNER_MANIFEST) {
    observe(denial, () => reportVerifiedSessionSubject(request, env), 'not_checked');
  }
  const services = adapters && memberServices({
    ...adapters,
    identity: async memberRequest => {
      if (verifiedOwner) return { subject: verifiedOwner, discord_authorized: true };
      const identity = await reportIdentity(memberRequest, {
        ...env,
        REPORT_ROLE_LOOKUP: (subject, token) => cloudReportRole(env, subject, token, new URL(memberRequest.url).pathname),
      }, true);
      // A missing guild membership is not a Free role. Require a valid Discord
      // session independently, and allow only the time-limited public view.
      if (scope === 'production' && audience === 'tiered' && identity.reason === 'discord_role_lookup_404'
        && (campaignActive() || campaignExitPath(url.pathname))) {
        const session = await reportSessionIdentity(memberRequest, env);
        if (session.subject && !session.reason) return { ...session, campaignViewerOnly: true as const };
      }
      return identity;
    },
  }, env.SESSION_SECRET);
  return roleFacade(request, env, denial, services,
    async (subject, tier) => {
      // A freshly verified owner retains access during a public release cutover.
      if (verifiedOwner === subject && tier === 'premium') {
        // Preserve the pre-existing fresh-owner capability independently of
        // public policy. A live overlap only narrows its push UI to read-only.
        if (request.headers.has('x-cloud-member-push')
          && await memberReleaseScope(env.CLOUD_MEMBER_DB, build, env.CLOUD_VERSION_METADATA, subject, tier, true) === 'continuity') {
          return 'continuity' as const;
        }
        return 'enabled' as const;
      }
      return memberReleaseScope(env.CLOUD_MEMBER_DB, build, env.CLOUD_VERSION_METADATA, subject, tier, true);
    }, observe);
}
