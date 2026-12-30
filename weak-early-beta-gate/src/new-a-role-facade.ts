import type { MemberResponseObserver } from './new-a-member-observation';
import type { MemberReleaseScope } from './new-a-member-release';
import { isMemberFreeReference } from './new-a-member-reference';

export type RoleEnv = {
  CLOUD_OWNER_ONLY_ENABLED?: string;
  CLOUD_MEMBER_VIEW_ENABLED?: string;
  CLOUD_MEMBER_AUDIENCE?: string;
  CLOUD_MEMBER_STAGE_ORIGIN?: string;
  PUBLIC_BASE_URL?: string;
  DISCORD_GUILD_ID?: string;
  DISCORD_ALLOWED_ROLE_IDS?: string;
  SESSION_SECRET?: string;
};

export type RoleIdentity = {
  subject?: string;
  reason?: string;
  discord_authorized?: boolean;
  campaignViewerOnly?: true;
};

export type MemberTier = 'premium' | 'free';
export type MemberAudience = 'tiered' | 'role_only';

export type RoleServices = {
  identity: (request: Request) => Promise<RoleIdentity>;
  document: (request: Request, subject: string, tier: MemberTier) => Promise<Response>;
  aggregate: (request: Request, subject: string, tier: MemberTier) => Promise<Response>;
  preferences: (request: Request, subject: string, tier: MemberTier) => Promise<Response>;
  asset: (request: Request) => Promise<Response>;
};

const productionOrigin = 'https://tentei-kyokuchi-cloud.ipo-ken5-5489.workers.dev';
const isolatedStageOrigin = 'https://tentei-kyokuchi-cloud-member-stage.ipo-ken5-5489.workers.dev';
const documents = new Set([
  '/', '/report', '/index.html',
  '/weak_early_beta_latest.html', '/weak_early_beta_analytics.html', '/weak_early_beta_settings.html',
]);
const historyPath = '/api/cloud/new-a-view/history.json';
const fundamentalPath = '/api/cloud/new-a-view/fundamental.json';
const referencePath = '/api/cloud/new-a-view/reference.json';
const personalPath = '/api/cloud/new-a-view/personal.json';
const aggregates = new Map([
  [historyPath, 'page'],
  [fundamentalPath, 'item'],
  [referencePath, 'item'],
  ['/api/cloud/new-a-view/dashboard.json', null],
  ['/api/cloud/new-a-view/analytics.json', null],
  ['/api/cloud/new-a-view/chart.json', 'preset'],
  [personalPath, null],
]);
const preferencesPath = '/api/cloud/new-a-view/preferences';
const sessionPath = '/api/cloud/new-a-view/session';
const memberSessionHeader = 'x-cloud-member-session';
const memberAccessHeader = 'x-cloud-member-access';
export const campaignStart = Date.parse('2026-12-20T20:00:00+09:00');
export const campaignEnd = Date.parse('2027-01-20T00:00:00+09:00');

export function campaignActive(now = Date.now()): boolean {
  return now >= campaignStart && now < campaignEnd;
}

export function campaignExitPath(path: string): boolean {
  return Date.now() >= campaignEnd && (documents.has(path) || path === sessionPath);
}

const assets = new Set([
  '/new-a-assets/member-loader.js',
  '/new-a-assets/member-presentation.js',
  '/new-a-assets/member-settings.js',
  '/new-a-assets/reference-analytics.js',
  '/new-a-assets/report-assets/cloud-logo-light.png',
  '/new-a-assets/report-assets/cloud-logo-dark.png',
]);
for (const brand of ['discord', 'coconala', 'x']) {
  for (const shade of ['dark', 'light']) assets.add('/new-a-assets/report-assets/' + brand + '-' + shade + '.png');
}

export function isMemberViewPath(path: string): boolean {
  return documents.has(path) || aggregates.has(path) || assets.has(path)
    || path === preferencesPath || path === sessionPath;
}

const privateHeaders = {
  'cache-control': 'private, no-store',
  vary: 'Cookie',
  'x-content-type-options': 'nosniff',
  'cross-origin-resource-policy': 'same-origin',
};

function reject(request: Request, status: number, error: string): Response {
  return new Response(request.method === 'HEAD' ? null : JSON.stringify({ error }), {
    status,
    headers: { ...privateHeaders, 'content-type': 'application/json; charset=utf-8' },
  });
}

function roleRequiredPage(request: Request, invite = false): Response {
  const heading = invite ? 'オープンβテストは終了しました' : 'プレミアム会員限定';
  const invitation = invite
    ? '<section><p>天底極致サーバーの参加者が<wbr>無料で見られるのは<wbr>過去の成績と<wbr>決済済みの取引履歴のみです</p>'
      + '<a href="https://discord.gg/PX3cCQTxAz" target="_blank" rel="noopener noreferrer">天底極致サーバーに参加</a>'
      + '<a href="/">参加済みの方は再読み込み</a></section>' : '';
  const document = `<!doctype html><html lang="ja"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>天底極致 Cloud 2.0 | ${heading}</title>
<style>
:root{color-scheme:dark;background:#121b2d;color:#edf1fa;font:16px system-ui,sans-serif}
main{max-width:480px;margin:clamp(20px,8vh,80px) auto;padding:clamp(14px,5vw,24px);line-height:1.65}
h1{font-size:clamp(19px,5.7vw,28px);text-wrap:balance;margin:6px 0 16px}
strong{color:#9bb9ff}p{word-break:keep-all;text-wrap:balance;overflow-wrap:anywhere}li{word-break:auto-phrase;overflow-wrap:anywhere}section{padding-bottom:12px;border-bottom:1px solid #374864}
a,summary{display:block;padding:10px 0;color:#b6ccff;text-underline-offset:4px;text-align:center;cursor:pointer}
section a+a,summary{font-size:14px;color:#c3cfe4;padding:11px 0}
main>a{padding:12px 14px;border:1px solid #7a93d4;border-radius:10px;background:#284779;color:#fff;text-decoration:none;font-weight:700}
details{margin-top:6px;font-size:15px}summary{display:list-item;list-style-position:inside}
ol{margin:0;padding-left:1.5em}li a{text-align:left}li+li{margin-top:4px}
</style></head><body><main><strong>天底極致 Cloud 2.0</strong><h1>${heading}</h1>${invitation}<p>対象日の動きや監視銘柄、<wbr>仮想保有は<wbr>プレミアム会員限定です</p>
<a href="/purchase">Premiumアクセス権を購入する</a>
<details><summary>購入済みの方へ</summary><ol>
<li><a href="https://whop.com/scoring-bot/exp_OLR9SbHutHXoVd/app/" target="_blank" rel="noopener noreferrer">WhopのDiscord連携画面を開く</a></li>
<li>Cloudと同じDiscordアカウントを選び「Claim Access」を押す<br>一覧にない場合は「Add Account」で追加できます</li>
<li>Cloudに戻ってページを再読み込みする</li>
</ol></details></main></body></html>`;
  return new Response(request.method === 'HEAD' ? null : document, {
    status: 403,
    headers: { ...privateHeaders, 'content-type': 'text/html; charset=utf-8',
      'content-security-policy': "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'" },
  });
}

export function memberOrigin(url: URL, env: RoleEnv): 'production' | 'stage' | null {
  const stage = env.CLOUD_MEMBER_STAGE_ORIGIN;
  if (stage === undefined) return url.origin === productionOrigin ? 'production' : null;
  return stage === isolatedStageOrigin && url.origin === isolatedStageOrigin && env.PUBLIC_BASE_URL === isolatedStageOrigin
    ? 'stage' : null;
}

export function memberAudience(env: RoleEnv, origin: 'production' | 'stage'): MemberAudience | null {
  const audience = env.CLOUD_MEMBER_AUDIENCE;
  if (audience === 'role_only' || audience === 'tiered') return audience;
  if (origin === 'stage' && audience === undefined) return 'tiered';
  return null;
}

export function hasMemberRoleConfiguration(env: RoleEnv): boolean {
  return env.CLOUD_OWNER_ONLY_ENABLED === 'true' && env.DISCORD_GUILD_ID === '1479418833352785944'
    && env.DISCORD_ALLOWED_ROLE_IDS === '1487089073385373828';
}

async function memberSessionTag(secret: string, subject: string, tier: MemberTier | 'guest'): Promise<string> {
  const encoder = new TextEncoder();
  const key = await crypto.subtle.importKey('raw', encoder.encode(secret),
    { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
  const message = encoder.encode(JSON.stringify(['new-a-member-session-v2', subject, tier]));
  const tag = await crypto.subtle.sign('HMAC', key, message);
  return Array.from(new Uint8Array(tag), value => value.toString(16).padStart(2, '0')).join('');
}

export async function roleFacade(
  request: Request, env: RoleEnv, ownerDenial: Response | null, services: RoleServices | undefined,
  productionAccess?: (subject: string, tier: MemberTier) => Promise<MemberReleaseScope>,
  observe?: MemberResponseObserver,
): Promise<Response | null> {
  if (!ownerDenial || env.CLOUD_MEMBER_VIEW_ENABLED !== 'true') return ownerDenial;
  const url = new URL(request.url);
  const { pathname } = url;
  const document = documents.has(pathname);
  const aggregate = aggregates.has(pathname);
  const preferences = pathname === preferencesPath;
  const session = pathname === sessionPath;
  const asset = assets.has(pathname);
  if (!document && !aggregate && !preferences && !session && !asset) return ownerDenial;
  if (ownerDenial.status !== 403) return ownerDenial;

  if (!hasMemberRoleConfiguration(env) || !services) {
    return reject(request, 503, 'member_service_unavailable');
  }
  const methods = preferences ? ['GET', 'HEAD', 'PUT'] : ['GET', 'HEAD'];
  if (!methods.includes(request.method)) return reject(request, 405, 'method_not_allowed');
  const releaseOrigin = memberOrigin(url, env);
  const host = request.headers.get('host');
  if (!releaseOrigin || (host && host !== url.host)) return reject(request, 403, 'origin_not_allowed');
  const audience = memberAudience(env, releaseOrigin);
  if (!audience) return ownerDenial;

  const origin = request.headers.get('origin');
  const topLevelDocument = document && request.headers.get('sec-fetch-mode') === 'navigate'
    && request.headers.get('sec-fetch-dest') === 'document';
  if ((origin && origin !== url.origin) || (request.headers.get('sec-fetch-site') === 'cross-site' && !topLevelDocument)) {
    return reject(request, 403, 'cross_site');
  }
  if (!aggregate && url.search) return reject(request, 404, 'query_not_allowed');
  if (aggregate) {
    const key = aggregates.get(pathname);
    const keys = [...url.searchParams.keys()];
    const allowed = pathname === historyPath ? ['page', 'preset'] : key ? [key] : [];
    if (keys.length > allowed.length || new Set(keys).size !== keys.length || keys.some(value => !allowed.includes(value))
      || (pathname === historyPath && url.searchParams.has('preset')
        && !['defensive', 'medium', 'return_priority'].includes(url.searchParams.get('preset')!))) {
      return reject(request, 400, 'query_not_allowed');
    }
  }

  try {
    const identity = await services.identity(request);
    if (!identity.subject || identity.reason) {
      const loginRequired = identity.reason === 'login_required' || identity.reason === 'refresh_required';
      if (loginRequired && topLevelDocument && request.method === 'GET') {
        const location = '/auth/login?return_to=' + encodeURIComponent(pathname);
        return new Response(null, { status: 302, headers: { ...privateHeaders, location } });
      }
      return reject(request, loginRequired ? 401 : 503, 'authentication_unavailable');
    }
    const subject = identity.subject;
    if (typeof subject !== 'string' || !/^\d{17,20}$/.test(subject) || typeof identity.discord_authorized !== 'boolean') {
      return reject(request, 503, 'authentication_unavailable');
    }
    const tier: MemberTier = identity.discord_authorized ? 'premium' : 'free';
    const role = tier === 'premium' ? 'allowed' : 'denied';
    const release = releaseOrigin === 'production' ? await productionAccess?.(subject, tier) : 'stage';
    if (release === 'continuity' && request.headers.has('x-cloud-member-push')
      && !['GET','HEAD'].includes(request.method)) return reject(request, 503, 'member_service_unavailable');
    if (releaseOrigin === 'production' && release !== 'enabled' && release !== 'canary' && release !== 'continuity') return ownerDenial;
    // Only public, tiered Cloud views receive the temporary presentation tier.
    // Session bindings, settings and release policy always use the real identity.
    const eligible = (release === 'enabled' || release === 'continuity') && audience === 'tiered' && tier === 'free';
    const guest = identity.campaignViewerOnly === true;
    const preview = eligible && campaignActive();
    const access = preview ? 'premium' : tier;
    if (guest && !preview) {
      // Keep all data denied. Only the document and an already-open tab need
      // navigation guidance after expiry, never a member session or a tier.
      const guide = eligible && campaignExitPath(pathname);
      if (guide && document) return roleRequiredPage(request, true);
      const denial = reject(request, 503, 'authentication_unavailable');
      if (guide && session) denial.headers.set('x-cloud-campaign-ended', 'true');
      return denial;
    }
    if (guest && preferences) return reject(request, 403, 'campaign_view_only');
    const freeAggregate = pathname === historyPath || (pathname === referencePath
      && isMemberFreeReference(url.searchParams.get('item') ?? ''));
    if (tier === 'free' && (audience === 'role_only' || pathname === personalPath || (aggregate && !freeAggregate && !preview))) {
      const response = document ? roleRequiredPage(request) : reject(request, 403, 'role_required');
      observe?.(response, subject, role);
      return response;
    }
    const expectedSession = aggregate || preferences ? request.headers.get(memberSessionHeader) : null;
    if ((pathname === fundamentalPath || pathname === referencePath || (preferences && tier === 'free'))
      && expectedSession === null) return reject(request, 403, 'member_session_required');
    if (session || expectedSession !== null) {
      if (!env.SESSION_SECRET) return reject(request, 503, 'member_service_unavailable');
      const tag = await memberSessionTag(env.SESSION_SECRET, subject, guest ? 'guest' : tier);
      if (session) {
        const now = Date.now();
        if (guest && !campaignActive(now)) return reject(request, 403, 'campaign_expired');
        const headers = new Headers({ ...privateHeaders, [memberSessionHeader]: tag,
          [memberAccessHeader]: eligible && campaignActive(now) ? 'premium' : tier });
        if (eligible && now < campaignEnd) {
          headers.set('x-cloud-campaign-start', String(campaignStart));
          headers.set('x-cloud-campaign-end', String(campaignEnd));
          headers.set('x-cloud-campaign-now', String(now));
          if (guest) headers.set('x-cloud-campaign-view-only', 'true');
        }
        return new Response(null, { status: 204, headers });
      }
      if (expectedSession !== tag) return reject(request, 403, 'member_session_changed');
    }
    const handler = document ? services.document : preferences ? services.preferences
      : aggregate ? services.aggregate : services.asset;
    const response = await handler(request, subject, preferences ? tier : access);
    // Drop results that were still being prepared at the exclusive end.
    if (preview && !preferences && !campaignActive()) return reject(request, 403, 'campaign_expired');
    const headers = new Headers(response.headers);
    if (release === 'continuity' && preferences && request.headers.has('x-cloud-member-push')) {
      headers.set('x-cloud-member-read-only','true');
    }
    for (const [key, value] of Object.entries(privateHeaders)) headers.set(key, value);
    headers.set(memberAccessHeader, preferences && !campaignActive() ? tier : access);
    // Preserve the original notification choices and identity. The existing
    // frontend already understands available=false and cannot start enrollment
    // or a self-test. No new frontend asset or visible maintenance copy is used.
    const body = release === 'continuity' && preferences && request.headers.has('x-cloud-member-push')
      && request.method === 'GET' && response.status === 200
      ? JSON.stringify({ ...await response.json() as Record<string, unknown>, available: false, public_key: null })
      : response.body;
    const finalResponse = new Response(request.method === 'HEAD' ? null : body, { status: response.status, headers });
    observe?.(finalResponse, subject, role);
    return finalResponse;
  } catch {
    return reject(request, 503, 'member_service_unavailable');
  }
}
