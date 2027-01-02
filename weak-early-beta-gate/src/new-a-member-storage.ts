import { SHARED_TRIAL_DEFAULTS, validateTrial, validateView, type TrialPreferences, type ViewPreferences } from './new-a-preferences';
import { digest, type NewADatabase } from './new-a-private';
import type { MemberAdapters, ReadyPointer } from './new-a-member-services';
import type { MemberTier } from './new-a-role-facade';

export type MemberDatabases = {
  CLOUD_DB?: D1Database;
  CLOUD_MEMBER_DB?: D1Database;
  CLOUD_MEMBER_STATE_DB?: D1Database;
};

// The publication DB retains historical settings during cutover. Never fall
// back to those rows, including when a binding is absent or points at an alias.
export function memberStateBinding(env: MemberDatabases): D1Database | undefined {
  const { CLOUD_DB: owner, CLOUD_MEMBER_DB: published, CLOUD_MEMBER_STATE_DB: state } = env;
  return owner && published && state && owner !== published && state !== owner && state !== published
    && typeof state.withSession === 'function' ? state : undefined;
}

export async function memberStateSession(env: MemberDatabases): Promise<D1DatabaseSession> {
  const state = memberStateBinding(env);
  if (!state) throw new Error('member_state_unavailable');
  const session = state.withSession('first-primary');
  // Two different binding objects can refer to one physical database. Reject
  // both existing schemas before reading personal data or attempting a write.
  const schema = await session.prepare(
    "SELECT count(*) AS matched FROM sqlite_master WHERE type=? AND name IN ('new_a_member_settings','new_a_member_results') "
    + "AND NOT EXISTS (SELECT 1 FROM sqlite_master WHERE type='table' AND name IN "
    + "('private_projection_manifest','new_a_member_release_policy','new_a_private_datasets','cloud_member_links'))"
  ).bind('table').first<{ matched: number }>();
  if (schema?.matched !== 2) throw new Error('member_state_unavailable');
  return session;
}

type Settings = { revision: number; preferences: TrialPreferences; view_preferences: ViewPreferences };
type SettingsRow = { revision: number; trial_json: string; view_json: string };
type Selection = { preset: 'defensive' | 'medium' | 'return_priority'; event_filter: 0 | 1 | 2 | 3 };
type SelectionRow = {
  revision: number | null; selection_json: string | null;
  display_revision: number | null; display_json: string | null;
};
const defaultSelection: Selection = { preset: 'return_priority', event_filter: 0 };
const defaultView: ViewPreferences = { trial_preset: null, theme: 'dark', font_size: 'standard', page_size: 20 };
const encoder = new TextEncoder();
const maxBodySize = 8192;
const readSettingsSql = 'SELECT revision, trial_json, view_json FROM new_a_member_settings WHERE scope = ?';
// Load the two private rows in a single primary read. The selection uses its own
// revision so a change of level cannot invalidate a trial or overwrite the theme.
const readSelectionSql = 'SELECT s.revision, s.view_json AS selection_json, '
  + 'd.revision AS display_revision, d.view_json AS display_json FROM (SELECT 1) '
  + 'LEFT JOIN new_a_member_settings s ON s.scope = ? LEFT JOIN new_a_member_settings d ON d.scope = ?';
// Only a signed revision zero can insert. Never recreate a row from a stale update.
// Keep each compare-and-set to a single D1 write, with no RETURNING result set.
const insertSelectionSql = `INSERT INTO new_a_member_settings (scope, revision, trial_json, view_json, requested_at)
  VALUES (?, 1, ?, ?, ?) ON CONFLICT(scope) DO NOTHING`;
const updateSelectionSql = `UPDATE new_a_member_settings SET revision = revision + 1, view_json = ?, requested_at = ?
  WHERE scope = ? AND revision = ?`;
const saveSettingsSql = `INSERT INTO new_a_member_settings (scope, revision, trial_json, view_json, requested_at)
  SELECT ?, ?, ?, ?, ? WHERE COALESCE((SELECT revision FROM new_a_member_settings WHERE scope = ?), 0) = ?
  ON CONFLICT(scope) DO UPDATE SET revision = excluded.revision, view_json = excluded.view_json,
    trial_json = CASE WHEN ? THEN excluded.trial_json ELSE new_a_member_settings.trial_json END,
    requested_at = CASE WHEN ? THEN excluded.requested_at ELSE new_a_member_settings.requested_at END
  RETURNING revision`;
const readResultSql = `SELECT r.metrics_json
  FROM new_a_member_settings s JOIN new_a_member_results r ON r.scope = s.scope AND r.settings_revision = s.revision
  WHERE s.scope = ? AND r.dataset_id = ? AND r.dataset_revision = ? AND r.as_of = ? AND r.source_version = ?
    AND json_extract(s.trial_json, '$.cost_percent') = 0`;

function object(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

function scopeFor(subject: string, selection = false): Promise<string> {
  if (!/^\d{17,20}$/.test(subject)) throw new Error('unverified_member');
  return digest(JSON.stringify([selection ? 'new-a-member-selection-v1' : 'new-a-member-storage-v1', subject]));
}

function response(request: Request, status: number, body: unknown): Response {
  return new Response(request.method === 'HEAD' ? null : JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'private, no-store', vary: 'Cookie' },
  });
}

async function readSettings(db: NewADatabase, scope: string, tier: MemberTier): Promise<Settings> {
  const row = await db.prepare(readSettingsSql).bind(scope).first<SettingsRow>();
  if (!row) return { revision: 0, preferences: SHARED_TRIAL_DEFAULTS, view_preferences: defaultView };
  if (!Number.isSafeInteger(row.revision) || row.revision < 1) throw new Error('invalid_member_revision');
  return {
    revision: row.revision,
    preferences: tier === 'free' ? SHARED_TRIAL_DEFAULTS : validateTrial(JSON.parse(row.trial_json)),
    view_preferences: validateView(JSON.parse(row.view_json)),
  };
}

function parseSelection(value: unknown): Selection | null {
  if (!object(value) || Object.keys(value).sort().join(',') !== 'event_filter,preset') return null;
  const { preset, event_filter } = value;
  if (preset !== 'defensive' && preset !== 'medium' && preset !== 'return_priority') return null;
  if (event_filter !== 0 && event_filter !== 1 && event_filter !== 2 && event_filter !== 3) return null;
  return { preset, event_filter };
}

async function readSelection(db: NewADatabase, scope: string, displayScope: string) {
  const row = await db.prepare(readSelectionSql).bind(scope, displayScope).first<SelectionRow>();
  if (!row) throw new Error('missing_selection_readback');
  let selection = defaultSelection;
  if (row.revision !== null) {
    const stored = row.selection_json && parseSelection(JSON.parse(row.selection_json));
    if (!Number.isSafeInteger(row.revision) || row.revision < 1 || !stored) throw new Error('invalid_member_selection');
    selection = stored;
  }
  let display: Pick<Settings, 'revision' | 'view_preferences'> | null = null;
  if (row.display_revision === null) {
    display = { revision: 0, view_preferences: defaultView };
  } else if (Number.isSafeInteger(row.display_revision) && row.display_revision > 0 && row.display_json) {
    // A corrupt display preference must not erase a valid investment selection.
    try { display = { revision: row.display_revision, view_preferences: validateView(JSON.parse(row.display_json)) }; }
    catch { display = null; }
  }
  return { revision: row.revision ?? 0, selection, display };
}

function bindingInput(scope: string, revision: number, tier: MemberTier): Uint8Array<ArrayBuffer> {
  const domain = tier === 'free' ? 'new-a-member-display-settings-v1' : 'new-a-member-settings-v1';
  return new Uint8Array(encoder.encode(JSON.stringify([domain, scope, revision])));
}

async function withBinding<T extends { revision: number }>(key: CryptoKey, scope: string, state: T, tier: MemberTier) {
  const bytes = await crypto.subtle.sign('HMAC', key, bindingInput(scope, state.revision, tier));
  const save_binding = Array.from(new Uint8Array(bytes), byte => byte.toString(16).padStart(2, '0')).join('');
  return { ...state, save_binding };
}

function requestState(value: unknown, selection: boolean): { revision: number; binding: string } | null {
  const fields = selection ? 'expected_revision,save_binding,selection' : 'expected_revision,preferences,save_binding,view_preferences';
  if (!object(value) || Object.keys(value).sort().join(',') !== fields
    || typeof value.expected_revision !== 'number' || !Number.isSafeInteger(value.expected_revision)
    || value.expected_revision < 0 || value.expected_revision >= Number.MAX_SAFE_INTEGER
    || typeof value.save_binding !== 'string' || !/^[a-f0-9]{64}$/.test(value.save_binding)) return null;
  return { revision: value.expected_revision, binding: value.save_binding };
}

export function createMemberSettings(db: Pick<D1DatabaseSession, 'prepare'>, secret: string): MemberAdapters['preferences'] {
  return async (request, subject, tier) => {
    const reply = (status: number, value: unknown) => response(request, status, value);
    const fail = (status: number, error: string) => reply(status, { error });
    if (new URL(request.url).search) return fail(404, 'not_found');
    if (!['GET', 'HEAD', 'PUT'].includes(request.method)) return fail(405, 'method_not_allowed');
    if (!/^\d{17,20}$/.test(subject)) return fail(401, 'login_required');
    if (!secret.trim()) return fail(503, 'settings_unavailable');
    const version = request.headers.get('x-cloud-member-selection');
    if (version !== null && version !== 'v1') return fail(400, 'invalid_member_selection_version');
    const selecting = version !== null;
    // The role facade authenticates this tag for the current Discord account.
    if (selecting && !request.headers.get('x-cloud-member-session')) return fail(403, 'member_session_required');
    const scope = await scopeFor(subject, selecting);
    const key = await crypto.subtle.importKey('raw', encoder.encode(secret),
      { name: 'HMAC', hash: 'SHA-256' }, false, ['sign', 'verify']);
    if (request.method !== 'PUT') {
      if (selecting) {
        const state = await readSelection(db, scope, await scopeFor(subject));
        // Keep any historical exclusion setting in storage without applying it.
        return reply(200, await withBinding(key, scope, {
          ...state, selection: { ...state.selection, event_filter: 0 },
        }, tier));
      }
      const state = await readSettings(db, scope, tier);
      return reply(200, await withBinding(key, scope, state, tier));
    }

    if (request.headers.get('origin') !== new URL(request.url).origin || request.headers.get('sec-fetch-site') === 'cross-site') {
      return fail(403, 'origin_required');
    }
    if (!/^application\/json(?:\s*;|$)/i.test(request.headers.get('content-type') ?? '')) return fail(415, 'json_required');
    if (Number(request.headers.get('content-length')) > maxBodySize) return fail(413, 'request_too_large');
    const raw = await request.text();
    if (encoder.encode(raw).byteLength > maxBodySize) return fail(413, 'request_too_large');
    let body: unknown;
    try { body = JSON.parse(raw); } catch { return fail(400, 'invalid_json'); }
    const state = requestState(body, selecting);
    if (!state || !object(body)) return fail(400, 'request_fields');
    const signature = Uint8Array.from({ length: 32 }, (_, index) => parseInt(state.binding.slice(index * 2, index * 2 + 2), 16));
    if (!await crypto.subtle.verify('HMAC', key, signature, bindingInput(scope, state.revision, tier))) {
      return fail(409, 'settings_session_changed');
    }
    if (selecting) {
      const selection = parseSelection(body.selection);
      if (!selection || selection.event_filter !== 0) return fail(400, 'invalid_member_selection');
      const previous = await readSelection(db, scope, await scopeFor(subject));
      if (previous.revision !== state.revision) return fail(409, 'revision_conflict');
      const revision = state.revision + 1;
      const payload = await withBinding(key, scope, { revision, selection }, tier);
      const inserting = state.revision === 0;
      const failure = inserting ? 'selection_insert_unavailable' : 'selection_update_unavailable';
      try {
        // Preserve the legacy value when updating the preset.
        const view = JSON.stringify({ ...selection, event_filter: previous.selection.event_filter }), time = new Date().toISOString();
        const statement = inserting
          ? db.prepare(insertSelectionSql).bind(scope, JSON.stringify(SHARED_TRIAL_DEFAULTS), view, time)
          : db.prepare(updateSelectionSql).bind(view, time, scope, state.revision);
        const saved = await statement.run();
        if (!saved.success) return fail(503, failure);
        if (saved.meta.changes === 0) return fail(409, 'revision_conflict');
        if (saved.meta.changes !== 1) return fail(503, failure);
      } catch {
        // Never disclose D1 messages, query parameters or the account scope.
        return fail(503, failure);
      }
      return reply(200, payload);
    }
    const trialEditable = tier === 'premium';
    let next: Settings;
    try {
      const preferences = validateTrial(body.preferences);
      if (!trialEditable && object(body.preferences) && Object.entries(body.preferences).some(([key, value]) =>
        SHARED_TRIAL_DEFAULTS[key as keyof TrialPreferences] !== value)) return fail(400, 'invalid_preferences');
      next = {
        revision: state.revision + 1,
        preferences: trialEditable ? preferences : SHARED_TRIAL_DEFAULTS,
        view_preferences: validateView(body.view_preferences),
      };
    } catch {
      return fail(400, 'invalid_preferences');
    }
    // Only Premium saves may update a stored trial request. Free saves share the display revision.
    // Preparing the receipt first avoids hiding a successful write behind a signing error.
    const payload = await withBinding(key, scope, next, tier);
    const saved = await db.prepare(saveSettingsSql).bind(scope, next.revision, JSON.stringify(next.preferences),
      JSON.stringify(next.view_preferences), new Date().toISOString(), scope, state.revision,
      Number(trialEditable), Number(trialEditable)).first<{ revision: number }>();
    if (!saved) return fail(409, 'revision_conflict');
    if (saved.revision !== next.revision) throw new Error('member_save_revision');
    return reply(200, payload);
  };
}

function checkedMetrics(value: unknown): unknown | null {
  if (!object(value) || Object.keys(value).sort().join(',') !== 'max_drawdown_pct,net_profit,trade_count,win_rate_pct') return null;
  const { net_profit, max_drawdown_pct, trade_count, win_rate_pct } = value;
  if (typeof net_profit !== 'number' || !Number.isFinite(net_profit) || Math.abs(net_profit) >= 1e12
    || typeof max_drawdown_pct !== 'number' || !Number.isFinite(max_drawdown_pct) || max_drawdown_pct < -100 || max_drawdown_pct > 0
    || typeof trade_count !== 'number' || !Number.isSafeInteger(trade_count) || trade_count < 0
    || (trade_count === 0 ? win_rate_pct !== null : typeof win_rate_pct !== 'number'
      || !Number.isFinite(win_rate_pct) || win_rate_pct < 0 || win_rate_pct > 100)) return null;
  return { net_profit, max_drawdown_pct, trade_count, win_rate_pct };
}

export function createMemberPersonalReader(db: NewADatabase): MemberAdapters['personal'] {
  return async (subject: string, source: ReadyPointer) => {
    if (source.status !== 'READY') return null;
    const row = await db.prepare(readResultSql).bind(await scopeFor(subject), source.dataset_id,
      source.revision, source.as_of, source.source_version).first<{ metrics_json: string }>();
    if (!row) return null;
    try { return checkedMetrics(JSON.parse(row.metrics_json)); } catch { return null; }
  };
}
