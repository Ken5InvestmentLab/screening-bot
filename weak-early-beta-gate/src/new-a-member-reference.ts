import { completedHistoryRequest, completedFundamentalRequest, isCompletedReference } from './new-a-completed-history';
import type { ReadyPointer } from './new-a-member-services';
import { plannedHoldingExit } from './new-a-market-calendar';

type SessionDatabase = Pick<D1Database, 'withSession'>;
type Part = { index: number; bytes: number; sha256: string };
type Variant = { item: string; bytes: number; sha256: string; parts: Part[] };
type Index = { schema: string; source: ReadyPointer; variants: Variant[]; filter?: number };
type ReferenceMarker = { identity: string; digest: string; json: string | null; ready: string | null };

export const currentReferenceSchema = 'NEW_A_MEMBER_REFERENCE_V12';
const monthlySchema = 'NEW_A_MEMBER_REFERENCE_V11';
const dividendCountSchema = 'NEW_A_MEMBER_REFERENCE_V10';
const dividendLabelSchema = 'NEW_A_MEMBER_REFERENCE_V9';
const dividendSchema = 'NEW_A_MEMBER_REFERENCE_V8';
const defensiveSchema = 'NEW_A_MEMBER_REFERENCE_V7';
export const sharedCapSchema = 'NEW_A_MEMBER_REFERENCE_V6';
const fixedDefensiveSchemas = [dividendCountSchema, dividendLabelSchema, dividendSchema, defensiveSchema];
const previousSchemas = [monthlySchema, ...fixedDefensiveSchemas, sharedCapSchema, 'NEW_A_MEMBER_REFERENCE_V5', 'NEW_A_MEMBER_REFERENCE_V4', 'NEW_A_MEMBER_REFERENCE_V3'];
export const defensiveRule = Object.freeze({ exit_sessions: 6, max_positions: 4 });
export function usesMonthlySizing(schema: string): boolean {
  return schema === currentReferenceSchema || schema === monthlySchema;
}
// Both fixed-size and monthly orders retain V7's holding period and position cap.
export function usesDefensiveRule(schema: string): boolean {
  return usesMonthlySizing(schema) || fixedDefensiveSchemas.includes(schema);
}

const legacySchema = 'NEW_A_MEMBER_REFERENCE_V2';
const dataItems = new Set(['data.dashboard', 'data.analytics', ...[
  'defensive', 'medium', 'return_priority',
].map(preset => 'data.chart.' + preset)]);
const hash = /^[a-f0-9]{64}$/;
const maxMarker = 64 * 1024;
const maxVariant = 512 * 1024;
const maxHistoryIndex = 1024 * 1024;
const maxPart = 48 * 1024;
const readyIndex = 10_000;
const maxHistoryPages = 200;
const historyIndex = 'history.index';
const historyItem = /^history\.([1-9]\d{0,2})$/;
const encoder = new TextEncoder();
const permitted = new Set(['dashboard', 'analytics'].flatMap(page =>
  ['defensive', 'medium', 'return_priority'].map(preset => page + '.' + preset)));
// Keep the published dashboard presets aligned with the finite simulation.
const holdingSessions = new Map([
  ['dashboard.defensive', 5],
  ['dashboard.medium', 5],
  ['dashboard.return_priority', 8],
]);
const holdingsTable = '<table class="scenario-table" data-finite-table="holdings">';
const holdingDates = /(<td data-label="仮想買付日">)(\d{4}-\d{2}-\d{2})(<\/td><td data-label="仮想決済予定日">)未確認(?=<\/td><\/tr>)/g;

function withHoldingExitDates(markup: string, item: string, asOf: string, schema: string): string {
  const sessions = item === 'dashboard.defensive' && usesDefensiveRule(schema)
    ? defensiveRule.exit_sessions : holdingSessions.get(item);
  if (sessions === undefined) return markup;
  const start = markup.indexOf(holdingsTable);
  if (start === -1 || markup.lastIndexOf(holdingsTable) !== start) return markup;
  const end = markup.indexOf('</tbody></table>', start + holdingsTable.length);
  if (end === -1) return markup;
  const table = markup.slice(start, end).replace(holdingDates, (original, open, entry, nextCell) => {
    const planned = plannedHoldingExit(entry, asOf, sessions);
    return planned === null ? original : open + entry + nextCell + planned;
  });
  return markup.slice(0, start) + table + markup.slice(end);
}

export function isMemberReferenceItem(value: string): boolean {
  const page = historyItem.exec(value);
  return completedHistoryRequest(value) !== null || permitted.has(value) || value === historyIndex || (page !== null && Number(page[1]) <= maxHistoryPages);
}

type ReferenceView = 'full' | 'overview' | 'daily' | 'completed' | 'completed-fundamental';
const analyticsPart = /^analytics\.(overview|daily)\.(defensive|medium|return_priority)$/;
const dailyTable = '<table class="scenario-table" data-finite-table="daily">';
const dailyBodyStart = '</thead><tbody>';
const dailyBodyEnd = '</tbody></table></div></div><button id="new-a-daily-more"';
const dailyTemplate = '<template id="new-a-reference-daily-values">';
const equityChart = /<div class="cloud-chart" id="new-a-daily-chart"><svg class="scenario-chart cloud-equity-chart"[^>]*>[\s\S]*?<\/svg>/;
const equityDates = /<text x="132" y="284" class="axis-label">(\d{4}-\d{2}-\d{2})<\/text><text x="826" y="284" text-anchor="end" class="axis-label">(\d{4}-\d{2}-\d{2})<\/text>(?=<\/svg>)/;
const tradingDay = /^\d{4}-\d{2}-\d{2}$/;

function withEquityDates(overview: string, dailyJson: string): string {
  return overview.replace(equityChart, chart => {
    const endpoints = equityDates.exec(chart);
    if (!endpoints) return chart;
    let daily;
    try {
      ({ daily } = JSON.parse(dailyJson));
    } catch {
      return chart;
    }
    if (!Array.isArray(daily)) return chart;
    // The saved SVG spaces only the finite equity points. Use those same trading days.
    const dates = daily.filter(row => Array.isArray(row) && Number.isFinite(row[3])).map(row => row[0]);
    if (dates[0] !== endpoints[1] || dates.at(-1) !== endpoints[2]
      || !dates.every((day, index) => typeof day === 'string' && tradingDay.test(day)
        && (index === 0 || day > dates[index - 1]))) return chart;
    const last = dates.length - 1;
    const positions = new Set([0, 1, 2, 3, 4].map(quarter => Math.round(last * quarter / 4)));
    const labels = Array.from(positions, index => {
      const x = (132 + index / Math.max(1, last) * 694).toFixed(2);
      return '<line x1="' + x + '" x2="' + x + '" y1="242" y2="248" stroke="var(--line)"/>'
        + '<text x="' + x + '" y="284" text-anchor="middle" class="axis-label" data-equity-date'
        + ' style="font-size:calc(clamp(16px,calc(34px - 1.4vw),27px) * var(--text-scale))">'
        + dates[index] + '</text>';
    }).join('');
    return chart.replace(equityDates, labels);
  });
}

export function parseMemberReferenceRequest(item: string): { item: string; view: ReferenceView } | null {
  if (completedHistoryRequest(item)) return { item, view: 'completed' };
  if (completedFundamentalRequest(item)) return { item, view: 'completed-fundamental' };
  const part = analyticsPart.exec(item);
  if (part && part[0] === item) {
    return { item: 'analytics.' + part[2], view: part[1] === 'daily' ? 'daily' : 'overview' };
  }
  return isMemberReferenceItem(item) ? { item, view: 'full' } : null;
}

export function isMemberAnalyticsReference(item: string): boolean {
  return analyticsPart.exec(item)?.[0] === item;
}

export function isMemberFreeReference(item: string): boolean {
  return isMemberAnalyticsReference(item) || isCompletedReference(item);
}

function freeDailyValues(text: string): string | null {
  let daily: unknown;
  try {
    daily = JSON.parse(text)?.daily;
  } catch {
    return null;
  }
  if (!Array.isArray(daily) || !daily.every(row => Array.isArray(row) && row.length === 6
    && typeof row[0] === 'string' && tradingDay.test(row[0])
    && row.slice(1, 4).every(value => value === null || Number.isFinite(value))
    && (row[4] === null || Number.isSafeInteger(row[4]) && row[4] >= 0)
    && typeof row[5] === 'boolean')) return null;
  return JSON.stringify({ daily });
}

// Compare only aggregate data already present in verified V12 analytics.
// No stock, account, trade, or notification data is added to either tier.
const comparisonTemplate = '<template id="new-a-reference-comparison">';
const summaryLabels = new Set(['元本', '期末純資産', '純損益', '確定損益', '評価損益', '受取配当',
  '決済済み', '配当込み勝率（%）', '株価のみの勝率（%）', '勝率（%）', '最大下落率（%）']);

function comparisonValues(markup: string) {
  const start = markup.lastIndexOf(dailyTemplate);
  if (start < 0 || !markup.endsWith('</template>')) return null;
  const text = markup.slice(start + dailyTemplate.length, -'</template>'.length)
    .replaceAll('&lt;', '<').replaceAll('&gt;', '>').replaceAll('&amp;', '&');
  let data;
  try { data = JSON.parse(text); } catch { return null; }
  if (!Array.isArray(data?.summary) || data.summary.length > 32 || !Array.isArray(data.daily)
      || data.daily.length > 20000) return null;
  const fields = new Map<string, unknown>();
  for (const row of data.summary) {
    if (!Array.isArray(row) || row.length !== 2 || typeof row[0] !== 'string' || fields.has(row[0])) return null;
    fields.set(row[0], row[1]);
  }
  const level = fields.get('運用レベル'), from = fields.get('開始日'), to = fields.get('終了日');
  const status = fields.get('状態');
  if (typeof level !== 'string' || !level || level.length > 40 || typeof from !== 'string' || !tradingDay.test(from)
      || typeof to !== 'string' || !tradingDay.test(to) || from > to || (status !== '確定' && status !== '保留')) return null;
  const metrics: [string, number | null][] = [];
  for (const [label, value] of fields) {
    if (!summaryLabels.has(label)) continue;
    if (value !== null && (typeof value !== 'number' || !Number.isFinite(value))) return null;
    metrics.push([label, value as number | null]);
  }
  // V12's detail panel retains formatted aggregate values. Include its
  // additional metrics at the precision displayed in that panel.
  const detailUnits = new Map([
    ['必要資金', '円'], ['仮想買付', '件'], ['仮想保有', '件'], ['監視開始', '件'], ['支持反発', '件'],
    ['平均騰落率', '%'], ['中央値', '%'], ['平均利益', '円'], ['平均損失', '円'],
    ['利益合計', '円'], ['損失合計', '円'], ['未解決', '件'],
  ]);
  const detail = /<dl class="scenario-stats">([\s\S]*?)<\/dl>/.exec(markup)?.[1] ?? '';
  for (const match of detail.matchAll(/<div><dt>([^<]+)<\/dt><dd>([^<]+)<\/dd><\/div>/g)) {
    const unit = detailUnits.get(match[1]);
    if (!unit) continue;
    const value = match[2];
    const key = match[1] + (unit === '%' ? '（%）' : '');
    const number = value === '未確定' ? null
      : value.endsWith(unit) && /^-?[\d,]+(?:\.\d+)?$/.test(value.slice(0, -unit.length))
        ? Number(value.slice(0, -unit.length).replaceAll(',', '')) : NaN;
    if (number !== null && !Number.isFinite(number)) return null;
    metrics.push([key, number]);
  }
  const daily: [string, number | null][] = [];
  for (const row of data.daily) {
    if (!Array.isArray(row) || row.length !== 6 || typeof row[0] !== 'string' || !tradingDay.test(row[0])
        || row[0] < from || row[0] > to || typeof row[5] !== 'boolean' || (row[3] !== null && !Number.isFinite(row[3]))
        || (daily.length > 0 && row[0] <= daily.at(-1)![0])) return null;
    daily.push([row[0], row[5] ? null : row[3]]);
  }
  return { level, from, to, resolved: status === '確定', metrics, daily };
}

export function withAnalyticsComparison(overview: string, selectedMarkup: string, baselineMarkup: string): string | null {
  const selected = comparisonValues(selectedMarkup), baseline = comparisonValues(baselineMarkup);
  if (!selected || !baseline || selected.level !== baseline.level || selected.from !== baseline.from
      || selected.to !== baseline.to) return null;
  const payload = JSON.stringify({ selected, baseline }).replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;');
  const markup = overview + comparisonTemplate + payload + '</template>';
  return encoder.encode(markup).byteLength <= maxVariant ? markup : null;
}

export function memberReferenceMarkup(markup: string, view: ReferenceView, free = false): string | null {
  if (view === 'completed') return markup;
  if (view === 'completed-fundamental') return null;
  if (view === 'full') return free ? null : markup;
  // Read from the already verified canonical markup so earlier generations work without a republish.
  const table = markup.indexOf(dailyTable);
  const start = table === -1 ? -1 : markup.indexOf(dailyBodyStart, table + dailyTable.length);
  const end = start === -1 ? -1 : markup.indexOf(dailyBodyEnd, start + dailyBodyStart.length);
  const template = markup.lastIndexOf(dailyTemplate);
  const hasDaily = end !== -1 && template >= end + dailyBodyEnd.length && markup.endsWith('</template>');
  if (!hasDaily) return !free && view === 'overview' ? markup : null;
  const dailyJson = markup.slice(template + dailyTemplate.length, -'</template>'.length);
  if (!free && view === 'daily') return markup.slice(template);
  const overview = markup.slice(0, start + dailyBodyStart.length) + markup.slice(end, template);
  if (!free) return withEquityDates(overview, dailyJson);
  const checkedDaily = freeDailyValues(dailyJson);
  if (checkedDaily === null) return null;
  if (view === 'daily') return dailyTemplate + checkedDaily + '</template>';
  // The aggregate view shares its canonical renderer with Premium. The Free
  // response has no settings/export actions, or other embedded data templates.
  if (/<(?:template|script)\b|data-finite-table="holdings"|data-member-fundamental\b|data-symbol\s*=/i.test(overview)) return null;
  return withEquityDates(overview
    .replace(/<details class="cloud-kpi-detail"><summary>適用中の設定<\/summary>[\s\S]*?<\/details>/, '')
    .replace(/<section class="panel" aria-labelledby="analytics-export">[\s\S]*?<\/section>/, ''), checkedDaily);
}

function identity(source: ReadyPointer) {
  return JSON.stringify({
    status: source.status, dataset_id: source.dataset_id, revision: source.revision,
    as_of: source.as_of, source_version: source.source_version,
  });
}

async function sha256(bytes: Uint8Array): Promise<string> {
  const digest = await crypto.subtle.digest('SHA-256', bytes);
  return Array.from(new Uint8Array(digest), value => value.toString(16).padStart(2, '0')).join('');
}

function valid(condition: unknown): asserts condition {
  if (!condition) throw Error('invalid_member_reference');
}

function validDescriptor(input: Pick<Part, 'bytes' | 'sha256'>, limit: number): boolean {
  return Number.isInteger(input.bytes) && input.bytes > 0 && input.bytes <= limit && hash.test(input.sha256);
}

async function checkBytes(value: string, descriptor: Pick<Part, 'bytes' | 'sha256'>, limit: number) {
  valid(typeof value === 'string' && validDescriptor(descriptor, limit));
  const bytes = encoder.encode(value);
  valid(bytes.byteLength === descriptor.bytes && await sha256(bytes) === descriptor.sha256);
}

// The publisher writes the default READY last. Until then only the previous
// unfiltered display is eligible, even if an individual filtered copy is ready.
async function eventMarker(db: SessionDatabase, source: ReadyPointer, filter: number, probe: boolean) {
  valid(Number.isInteger(filter) && filter >= 0 && filter <= 3);
  const base = identity(source) + '\n' + currentReferenceSchema;
  const identities = [base, ...[1, 2, 3].map(value => base + '\nfilter=' + value)];
  const { results } = await db.withSession('first-primary').prepare(`
    SELECT m.identity, m.digest,
      CASE WHEN m.identity=? AND length(CAST(m.json AS BLOB)) <= ? THEN m.json END AS json,
      CASE WHEN length(CAST(ready.json AS BLOB)) <= 128 THEN ready.json END AS ready
    FROM private_projection_manifest m
    JOIN private_projection_part ready ON ready.identity=m.identity AND ready.kind='analytics' AND ready.idx=?
    JOIN private_projection_ready published ON published.singleton=1 AND published.identity=?
    WHERE m.identity IN (?,?,?,?)
  `).bind(probe ? '' : identities[filter], maxMarker, readyIndex, identity(source), ...identities).all<ReferenceMarker>();
  if (!results.some(row => row.identity === base)) return null;
  valid(results.length === identities.length && results.every(row =>
    hash.test(row.digest) && row.ready === JSON.stringify({ digest: row.digest })));
  const selected = results.find(row => row.identity === identities[filter]);
  valid(selected);
  const baseline = results.find(row => row.identity === base);
  valid(baseline);
  return { selected, baseline };
}

export function createMemberReferenceReader(db: SessionDatabase | undefined) {
  const read = async (source: ReadyPointer, item: string, verifiedSchemas: Set<string> | undefined,
    filter: number, marker: ReferenceMarker | null): Promise<string | null> => {
    if (!db || (!isMemberReferenceItem(item) && !dataItems.has(item)) || (!marker && filter !== 0)) return null;
    let selectedSchema = currentReferenceSchema;
    let boundIdentity = marker?.identity ?? '';
    const session = db.withSession('first-primary');
    const select = (bound: string) => session.prepare(`
      SELECT m.identity, m.digest, CASE WHEN length(CAST(m.json AS BLOB)) <= ? THEN m.json END AS json,
      CASE WHEN length(CAST(ready.json AS BLOB)) <= 128 THEN ready.json END AS ready
      FROM private_projection_manifest m
      JOIN private_projection_part ready ON ready.identity=m.identity AND ready.kind='analytics' AND ready.idx=?
      JOIN private_projection_ready published ON published.singleton=1 AND published.identity=?
      WHERE m.identity=?
    `).bind(maxMarker, readyIndex, identity(source), bound).first<ReferenceMarker>();
    let selected = marker;
    if (marker && marker.json === null) {
      selected = await select(marker.identity);
      valid(selected && selected.digest === marker.digest && selected.ready === marker.ready);
    }
    // A namespace without its READY marker is still staging. Once READY exists,
    // invalid bytes must fail closed instead of selecting an older display.
    // V2 has no completed-only history. Never use it for those requests.
    const fallbacks = completedHistoryRequest(item) ? previousSchemas : [...previousSchemas, legacySchema];
    for (const fallback of fallbacks) {
      if (selected) break;
      selectedSchema = fallback; boundIdentity = identity(source) + '\n' + selectedSchema;
      selected = await select(boundIdentity);
    }
    if (!selected) return null;
    valid(typeof selected.json === 'string' && typeof selected.ready === 'string');
    valid(hash.test(selected.digest) && selected.ready === JSON.stringify({ digest: selected.digest }));
    valid(await sha256(encoder.encode(selected.json)) === selected.digest);
    const manifest = JSON.parse(selected.json) as Index;
    const fixedItems = [...permitted, ...dataItems];
    valid(manifest.schema === selectedSchema && identity(manifest.source) === identity(source)
      && (marker ? manifest.filter === filter : manifest.filter === undefined)
      && Array.isArray(manifest.variants) && manifest.variants.length >= fixedItems.length
      && manifest.variants.length <= fixedItems.length + maxHistoryPages * 4 + 4);
    const keys = new Set(manifest.variants.map(value => value.item));
    valid(keys.size === manifest.variants.length && fixedItems.every(key => keys.has(key))
      && [...keys].every(key => isMemberReferenceItem(key) || dataItems.has(key)));
    const historyPages = [...keys].filter(key => historyItem.test(key)).length;
    valid(historyPages <= maxHistoryPages && (!marker || historyPages > 0 && keys.has(historyIndex)));
    for (const preset of ['defensive','medium','return_priority']) {
      const prefix = 'history.closed.' + preset + '.';
      const count = [...keys].filter(key => key.startsWith(prefix) && key !== prefix + 'index').length;
      valid(count <= maxHistoryPages && (!marker || count > 0) && (!count || keys.has(prefix + 'index')));
      for(let page=1;page<=count;page++) valid(keys.has(prefix + page));
    }
    for (let page = 1; page <= historyPages; page++) valid(keys.has('history.' + page));
    const variant = manifest.variants.find(value => value.item === item);
    const variantLimit = item.endsWith('.index') ? maxHistoryIndex : maxVariant;
    valid(variant && validDescriptor(variant, variantLimit) && Array.isArray(variant.parts)
      && variant.parts.length > 0 && variant.parts.length <= 96);
    const first = variant.parts[0].index;
    valid(Number.isInteger(first) && first >= 0 && first + variant.parts.length <= readyIndex
      && variant.parts.every((part, offset) => part.index === first + offset && validDescriptor(part, maxPart)));
    const { results } = await session.prepare(`
      SELECT idx, json FROM private_projection_part WHERE identity=? AND kind='analytics'
      AND idx BETWEEN ? AND ? AND length(CAST(json AS BLOB)) <= ? ORDER BY idx
    `).bind(boundIdentity, first, first + variant.parts.length - 1, maxPart).all<{ idx: number; json: string }>();
    valid(results.length === variant.parts.length);
    const chunks = await Promise.all(results.map(async (row, offset) => {
      const part = variant.parts[offset];
      valid(row.idx === part.index);
      await checkBytes(row.json, part, maxPart);
      const chunk = JSON.parse(row.json) as { markup: string };
      valid(typeof chunk.markup === 'string');
      return chunk.markup;
    }));
    const markup = chunks.join('');
    await checkBytes(markup, variant, variantLimit);
    verifiedSchemas?.add(selectedSchema);
    return withHoldingExitDates(markup, item, source.as_of, selectedSchema);
  };
  // Pin one verified namespace across the response, including index + page reads.
  // HEAD probes never load a manifest body or any history/analytics chunks.
  const capture = async (source: ReadyPointer, filter: number, probe = false) => {
    const markers = db ? await eventMarker(db, source, filter, probe) : null;
    const marker = markers?.selected ?? null;
    return {
      // A filtered view also depends on the unfiltered reference. Bind both
      // immutable manifests to the same member-generation token.
      digest: marker ? (filter ? marker.digest + ':' + markers!.baseline.digest : marker.digest) : null,
      read: (item: string, verifiedSchemas?: Set<string>) => read(source, item, verifiedSchemas, filter, marker),
      readBaseline: (item: string, verifiedSchemas?: Set<string>) => markers && filter
        ? read(source, item, verifiedSchemas, 0, markers.baseline) : Promise.resolve(null),
    };
  };
  return Object.assign(async (source: ReadyPointer, item: string, verifiedSchemas?: Set<string>, filter = 0) =>
    (await capture(source, filter)).read(item, verifiedSchemas), { capture });
}
