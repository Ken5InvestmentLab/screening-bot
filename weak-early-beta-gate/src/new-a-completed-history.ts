const presets = ['defensive', 'medium', 'return_priority'] as const;
const page = '[1-9]\\d{0,2}';
const history = new RegExp('^history\\.closed\\.(defensive|medium|return_priority)\\.(index|' + page + ')$');
const fundamental = new RegExp('^history\\.fundamental\\.(defensive|medium|return_priority)\\.(' + page + ')\\.(\\d{4}-\\d\\d-\\d\\d)\\.([0-9A-Z]{4})$');

export function completedHistoryRequest(item: string) {
  const match = history.exec(item);
  return match && match[0] === item && (match[2] === 'index' || Number(match[2]) <= 200)
    ? { item, preset: match[1], page: match[2] === 'index' ? null : Number(match[2]) } : null;
}

export function completedFundamentalRequest(item: string) {
  const match = fundamental.exec(item);
  if (!match || match[0] !== item || Number(match[2]) > 200) return null;
  const date = new Date(match[3] + 'T00:00:00Z');
  if (!Number.isFinite(date.valueOf()) || date.toISOString().slice(0, 10) !== match[3]) return null;
  return { preset: match[1], page: Number(match[2]), date: match[3], symbol: match[4],
    original: [match[2], match[3], match[4]].join('.') };
}

export function closedAtPreset(value: unknown, preset: string, asOf: string): boolean {
  if (!value || typeof value !== 'object') return false;
  const row = value as Record<string, unknown>;
  const level = presets.indexOf(preset as typeof presets[number]);
  if (level < 0 || !Array.isArray(row.levels)) return false;
  const trade = row.levels[level];
  if (!Array.isArray(trade) || trade.length !== 4) return false;
  const entry = trade[2], exit = trade[3];
  return Array.isArray(entry) && entry.length === 4 && Array.isArray(exit) && exit.length === 4
    && typeof entry[0] === 'string' && typeof exit[0] === 'string' && entry[0] <= exit[0] && exit[0] <= asOf
    && Number.isFinite(entry[1]) && entry[1] > 0 && Number.isFinite(exit[1]) && exit[1] > 0
    && Number.isFinite(exit[2]) && Number.isFinite(exit[3]);
}

export function isCompletedReference(item: string): boolean {
  return completedHistoryRequest(item) !== null || completedFundamentalRequest(item) !== null;
}
