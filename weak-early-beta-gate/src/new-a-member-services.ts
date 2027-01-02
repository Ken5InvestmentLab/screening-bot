import { completedHistoryRequest, completedFundamentalRequest, closedAtPreset } from './new-a-completed-history';
import type { MemberTier, RoleIdentity, RoleServices } from './new-a-role-facade';
import { type createMemberReferenceReader, usesMonthlySizing, usesDefensiveRule, defensiveRule, sharedCapSchema,
  memberReferenceMarkup, parseMemberReferenceRequest, withAnalyticsComparison } from './new-a-member-reference';
import { SHARED_TRIAL_DEFAULTS } from './new-a-preferences';
import { validateRows } from './new-a-member-projection';
import { memberFrame } from './new-a-member-frame.generated';

export type ReadyPointer = {
  status: 'READY';
  dataset_id: string;
  revision: number;
  as_of: string;
  source_version: string;
};
type Part = { source: ReadyPointer; history_pages: number; rows: unknown[] };
type MemberPart = 'history' | 'completed-history' | 'analytics' | 'chart' | 'dashboard' | 'fundamental';
export type FundamentalSelector = { date: string; symbol: string };
export type MemberAdapters = {
  identity: (request: Request) => Promise<RoleIdentity>;
  current: () => Promise<ReadyPointer | null>;
  reference?: ReturnType<typeof createMemberReferenceReader>;
  common: (source: ReadyPointer, kind: MemberPart, index: number, fundamental?: FundamentalSelector) => Promise<Part | null>;
  personal: (subject: string, source: ReadyPointer) => Promise<unknown | null>;
  preferences: RoleServices['preferences'];
  asset: RoleServices['asset'];
};

const json = (value: unknown, status = 200) => Response.json(value, { status });
const same = (a: ReadyPointer, b: ReadyPointer | null) => !!b
  && a.status === 'READY' && b.status === 'READY'
  && a.dataset_id === b.dataset_id
  && a.revision === b.revision
  && a.as_of === b.as_of
  && a.source_version === b.source_version;
const encoder = new TextEncoder();
const generationHeader = 'x-cloud-generation';
const filterHeader = 'x-cloud-event-filter';
const selectorPattern = /^([1-9]\d{0,2})\.(\d{4}-\d\d-\d\d)\.([0-9A-Z]{4})$/;

function fundamentalSelector(url: URL) {
  const parts = selectorPattern.exec(url.searchParams.get('item') ?? '');
  if (!parts || Number(parts[1]) > 200) return null;
  const instant = new Date(parts[2] + 'T00:00:00Z');
  if (!Number.isFinite(instant.valueOf()) || instant.toISOString().slice(0, 10) !== parts[2]) return null;
  return { page: parts[1], selection: { date: parts[2], symbol: parts[3] } };
}

async function signGeneration(secret: string, subject: string, tier: MemberTier, source: ReadyPointer,
  filter: number, displayDigest: string | null): Promise<string> {
  const key = await crypto.subtle.importKey('raw', encoder.encode(secret), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
  // The member can compare responses without learning private source identifiers.
  const fields = [subject, tier, source.dataset_id, source.revision, source.as_of, source.source_version];
  const content = JSON.stringify(displayDigest
    ? ['new-a-member-generation-v4', ...fields, filter, displayDigest]
    : ['new-a-member-generation-v3', ...fields]);
  const signature = await crypto.subtle.sign('HMAC', key, encoder.encode(content));
  return Array.from(new Uint8Array(signature), value => value.toString(16).padStart(2, '0')).join('');
}

export function memberServices(d: MemberAdapters, generationSecret: string | undefined): RoleServices {
  return {
    identity: d.identity,
    preferences: d.preferences,
    asset: d.asset,
    document: async (request, _subject, tier) => new Response(memberFrame(new URL(request.url).pathname, tier), {
      headers: {
        'content-type': 'text/html; charset=utf-8',
        'content-security-policy': "default-src 'none'; script-src 'self'; connect-src 'self'; style-src 'unsafe-inline'; img-src 'self'; manifest-src 'self'; worker-src 'self'; base-uri 'none'; frame-ancestors 'none'",
      },
    }),
    aggregate: async (request, subject, tier = 'premium') => {
      const url = new URL(request.url);
      const history = url.pathname.endsWith('/history.json');
      const chart = url.pathname.endsWith('/chart.json');
      const personal = url.pathname.endsWith('/personal.json');
      const dashboard = url.pathname.endsWith('/dashboard.json');
      const fundamental = url.pathname.endsWith('/fundamental.json');
      const reference = url.pathname.endsWith('/reference.json');
      const referenceRequest = reference ? parseMemberReferenceRequest(url.searchParams.get('item') ?? '') : null;
      if (tier === 'free' && !history && (!referenceRequest || referenceRequest.view === 'full')) {
        return json({ error: 'role_required' }, 403);
      }
      if (reference && !referenceRequest) return json({ error: 'invalid_query' }, 400);
      const requestedFilter = request.headers.get(filterHeader) ?? '0';
      if (!/^[0-3]$/.test(requestedFilter)) return json({ error: 'invalid_event_filter' }, 400);
      const filter = Number(requestedFilter);
      const item = fundamental ? fundamentalSelector(url) : null;
      const raw = item?.page ?? url.searchParams.get('page') ?? '1';
      const preset = url.searchParams.get('preset');
      const index = chart ? ['defensive', 'medium', 'return_priority'].indexOf(preset ?? '') : history || fundamental ? Number(raw) - 1 : 0;
      if (index < 0 || (!chart && !/^[1-9]\d{0,5}$/.test(raw))
        || (!history && !chart && !fundamental && !reference && url.search) || (fundamental && !item)) {
        return json({ error: 'invalid_query' }, 400);
      }
      const current = await d.current();
      if (!generationSecret || !current || current.status !== 'READY') {
        return json({ error: 'source_unavailable' }, 503);
      }
      const source = { ...current };
      const expected = request.headers.get(generationHeader);
      if ((fundamental || referenceRequest?.view === 'daily' || referenceRequest?.view === 'completed' || referenceRequest?.view === 'completed-fundamental') && expected === null) {
        return json({ error: 'generation_required' }, 403);
      }
      // The role facade has already verified the subject, tier and session tag.
      // Probe only the fully published member pointer, never the private owner date.
      const probe = history && raw === '1' && request.method === 'HEAD'
        && request.headers.get('x-cloud-publication') === 'check' && request.headers.has('x-cloud-member-session');
      const display = await d.reference?.capture?.(source, filter, probe);
      const displayDigest = display?.digest ?? null;
      if (filter !== 0 && (!displayDigest || personal)) return json({ error: 'event_filter_unavailable' }, 503);
      const generation = await signGeneration(generationSecret, subject, tier, source, filter, displayDigest);
      if (expected !== null && expected !== generation) return json({ error: 'source_changed' }, 409);
      const headers: Record<string, string> = displayDigest ? { [filterHeader]: requestedFilter } : {};
      if (probe) {
        return new Response(null, { status: 204, headers: {
          ...headers, 'x-cloud-published-as-of': source.as_of, [generationHeader]: generation,
        } });
      }
      const capture = { as_of: source.as_of, generation };
      const data = (fields: object) => Response.json({ ...capture, ...fields }, { headers });
      const verifiedSchemas = new Set<string>();
      const readReference = (key: string) => display
        ? display.read(key, verifiedSchemas) : d.reference?.(source, key, verifiedSchemas);
      // Completed views are paged independently. Authorize only the selector
      // from the original history page in the very same filtered simulation.
      const reportVisible = async (page: number, date: string, symbol: string, level?: string) => {
        const text = await readReference('history.' + page);
        const original = text ? JSON.parse(text) : null;
        return original?.page === page && Array.isArray(original.rows)
          && original.rows.some((row: Record<string, unknown>) => row?.date === date && row?.symbol === symbol
            && row.item === [page, date, symbol].join('.') && row.chartAllowed === true
            && (level === undefined || closedAtPreset(row, level, source.as_of)));
      };
      if (referenceRequest) {
        const selectedReport = completedFundamentalRequest(referenceRequest.item);
        if (selectedReport) {
          if (!await reportVisible(selectedReport.page, selectedReport.date, selectedReport.symbol, selectedReport.preset))
            return json({error:'role_required'},403);
          const reportPart = await d.common(source,'fundamental',selectedReport.page-1,
            {date:selectedReport.date,symbol:selectedReport.symbol});
          if (!same(source,await d.current())) return json({error:'source_changed'},409);
          const report = reportPart?.rows[0] as Record<string,unknown> | undefined;
          if (!reportPart || !same(source,reportPart.source) || !report
            || report.date !== selectedReport.date || report.symbol !== selectedReport.symbol) {
            return json({error:'fundamental_unavailable'},404);
          }
          const {date,symbol,company_name,analysis_cutoff,fields}=report;
          return data({markup:JSON.stringify({date,symbol,company_name,analysis_cutoff,fields})});
        }
        const published = await readReference(referenceRequest.item);
        const completed = completedHistoryRequest(referenceRequest.item);
        if (published && completed && completed.page !== null) {
          const page = JSON.parse(published);
          if (page?.page !== completed.page || !Array.isArray(page.rows)
            || !page.rows.every((row:unknown)=>closedAtPreset(row,completed.preset,source.as_of))) {
            return json({error:'source_unavailable'},503);
          }
        }
        if (!same(source, await d.current())) return json({ error: 'source_changed' }, 409);
        let markup = published && memberReferenceMarkup(published, referenceRequest.view, tier === 'free');
        if (!markup) return json({ error: 'reference_unavailable' }, 404);
        if (filter && referenceRequest.view === 'overview') {
          const baseline = await display?.readBaseline(referenceRequest.item, verifiedSchemas);
          if (!baseline || !published) return json({ error: 'source_unavailable' }, 503);
          markup = withAnalyticsComparison(markup, published, baseline);
          if (!markup || verifiedSchemas.size > 1) return json({ error: 'source_unavailable' }, 503);
          if (!same(source, await d.current())) return json({ error: 'source_changed' }, 409);
        }
        return data({ markup });
      }
      if (personal) {
        const result = await d.personal(subject, source);
        if (!same(source, await d.current())) return json({ error: 'source_changed' }, 409);
        return data({ metrics: result, status: result ? 'ready' : 'pending_or_unresolved' });
      }
      if (history) {
        const level = ['defensive','medium','return_priority'].includes(preset ?? '') ? preset : 'return_priority';
        const prefix = 'history.closed.' + level + '.';
        // A display revision can change independently of the owner generation.
        const [indexText, pageText] = await Promise.all([
          readReference(prefix + 'index'),
          readReference(prefix + raw),
        ]);
        if (verifiedSchemas.size > 1 || !same(source, await d.current())) return json({error:'source_changed'},409);
        if (indexText && !pageText) return json({error:'page_not_found'},404);
        if (indexText && pageText) {
          const index = JSON.parse(indexText), page = JSON.parse(pageText);
          if (!Array.isArray(index?.rows) || page?.page !== Number(raw) || !Array.isArray(page.rows)
            || !page.rows.every((row: unknown) => closedAtPreset(row, level!, source.as_of))) {
            return json({ error: 'source_unavailable' }, 503);
          }
          const pages = Math.max(1, Math.ceil(index.rows.length / 100));
          if (Number(raw) > pages) return json({ error: 'page_not_found' }, 404);
          // A V6 fallback already uses 340,000 yen but still settles on day five.
          // Both tiers need the rules of the exact settled-history snapshot.
          const { base_shares, per_order_cap_yen } = SHARED_TRIAL_DEFAULTS;
          const schemas = Array.from(verifiedSchemas);
          // V11+ describes the unit, never a live holding or the next order's actual size.
          const orderUnit = { base_shares, per_order_cap_yen,
            ...(schemas.some(usesMonthlySizing) ? { monthly_sizing: true } : {}) };
          const currentDisplay = schemas.some(usesDefensiveRule);
          const entry_rule = currentDisplay && level === 'defensive'
            ? { ...orderUnit, ...defensiveRule }
            : tier === 'free' && (currentDisplay || verifiedSchemas.has(sharedCapSchema))
              ? orderUnit : undefined;
          return data({ entry_rule, page: Number(raw), pages, rows: page.rows.map((row: Record<string, unknown>) =>
            ({ date: row.date, symbol: row.symbol, state: 'HOLD_ENDED' })) });
        }
        if (displayDigest) return json({error:'source_unavailable'},503);
      }
      const historyKind = tier === 'free' ? 'completed-history' : 'history';
      const kind = history ? historyKind : fundamental ? 'fundamental' : dashboard ? 'dashboard' : chart ? 'chart' : 'analytics';
      const dataItem = dashboard ? 'data.dashboard' : chart ? 'data.chart.' + preset : kind === 'analytics' ? 'data.analytics' : null;
      const projected = dataItem ? await readReference(dataItem) : null;
      if (displayDigest && dataItem && projected == null) return json({error:'source_unavailable'},503);
      if (displayDigest && item && !await reportVisible(Number(item.page), item.selection.date, item.selection.symbol))
        return json({error:'fundamental_unavailable'},404);
      const part = projected == null ? await d.common(source, kind, index, item?.selection) : null;
      if (!same(source, await d.current())) return json({ error: 'source_changed' }, 409);
      if (projected == null && (!part || !same(source, part.source))) return json({ error: 'source_unavailable' }, 503);
      const rows: unknown = projected == null ? part?.rows : JSON.parse(projected);
      if (!Array.isArray(rows)) return json({ error: 'source_unavailable' }, 503);
      if (projected != null) validateRows(kind, rows, source.as_of, false, displayDigest !== null);
      if (history && part) {
        if (Number(raw) > part.history_pages) return json({ error: 'page_not_found' }, 404);
        const historyRows = rows as Record<string, unknown>[];
        // Existing retained parts also contain terminal monitoring rows. Expose only settled holdings to Free.
        const visible = tier === 'free' ? historyRows.filter(row => row.state === 'HOLD_ENDED') : historyRows;
        const publicRows = visible.map(({ date, symbol, state, fundamental_sha256 }) => ({
          date, symbol, state,
          ...(tier === 'premium' && typeof fundamental_sha256 === 'string' ? { has_fundamental: true } : {}),
        }));
        return data({ page: Number(raw), pages: part.history_pages, rows: publicRows });
      }
      if (fundamental) {
        const report = rows[0] as Record<string, unknown> | undefined;
        if (!report || !item || report.date !== item.selection.date || report.symbol !== item.selection.symbol) {
          return json({ error: 'fundamental_unavailable' }, 404);
        }
        const { date, symbol, company_name, analysis_cutoff, fields } = report;
        return data({ date, symbol, company_name, analysis_cutoff, fields });
      }
      if (dashboard) {
        const today = [], watching = [];
        for (const item of rows) {
          if (!item || typeof item !== 'object') return json({ error: 'source_unavailable' }, 503);
          const { date, symbol, state, lane } = item as Record<string, unknown>;
          if (typeof date !== 'string' || typeof symbol !== 'string' || typeof state !== 'string') {
            return json({ error: 'source_unavailable' }, 503);
          }
          if (lane === 'today') today.push({ date, symbol, state });
          else if (lane === 'watching') watching.push({ date, symbol, state });
          else return json({ error: 'source_unavailable' }, 503);
        }
        return data({ today, watching });
      }
      if (chart) return data({ preset, rows });
      return data({ presets: rows });
    },
  };
}
