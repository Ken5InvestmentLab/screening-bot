import { createHash } from 'node:crypto';

// Repair hints only. Never treat a filing clock, a mirror or this lookup as
// approval to edit a draft. The ordinary research and full validation still run.
const check = ok => { if (!ok) throw new Error('Incomplete filing evidence'); };
const one = rows => { check(rows.length === 1); return rows[0]; };
const irbank = /^https:\/\/f\.irbank\.net\/pdf\/(E\d{5})\/etc\/(S[A-Z0-9]{7})\.pdf$/;
const validDay = day => typeof day === 'string' && /^20\d\d-\d\d-\d\d$/.test(day)
  && Number.isFinite(Date.parse(day)) && new Date(day).toISOString().startsWith(day);
const norm = value => value.normalize('NFKC').replace(/\s+/g, '');
const text = raw => norm(raw.replace(/<[^>]*>/g, '').replace(/&#(x[\da-f]+|\d+);/gi,
  (_, n) => String.fromCodePoint(Number(n[0].toLowerCase() === 'x' ? '0' + n : n))).replace(/&amp;/g, '&'));
// Only flat, closed table/list fields are usable. Do not rescan the entire
// remainder for every opening tag in a malformed or truncated source.
function tags(body, tag) {
  const pattern = new RegExp('<(/?)' + tag + '(?=\\s|>)([^<>]*)>', 'gi');
  const rows = [];
  let start;
  for (const part of body.matchAll(pattern)) {
    if (!part[1]) { check(!start); start = part; }
    else {
      check(start);
      rows.push({ attrs: start[2], body: body.slice(start.index + start[0].length, part.index) });
      start = null;
    }
  }
  check(!start);
  return rows;
}
const attr = (tag, key) => {
  const matches = [...tag.attrs.matchAll(new RegExp('\\s' + key + '\\s*=\\s*(["\\x27])([^"\\x27]*)\\1', 'gi'))];
  return matches.length ? one(matches)[2] : '';
};

function publicReader(fetchImpl) {
  const deadline = AbortSignal.timeout(25_000), cache = new Map();
  async function read(url, pdf) {
    deadline.throwIfAborted();
    const signal = AbortSignal.any([deadline, AbortSignal.timeout(8_000)]);
    const response = await fetchImpl(url, { redirect: 'error', credentials: 'omit', signal });
    const limit = (pdf ? 8 : 2) * 1024 * 1024;
    const mime = response.headers.get('content-type')?.split(';')[0].trim().toLowerCase();
    if (response.status !== 200 || response.redirected || (response.url && response.url !== url)
        || mime !== (pdf ? 'application/pdf' : 'text/html') || Number(response.headers.get('content-length')) > limit) {
      await response.body?.cancel();
      throw new Error('Unexpected filing response');
    }
    const chunks = [];
    let size = 0;
    for await (const chunk of response.body) {
      signal.throwIfAborted();
      size += chunk.length;
      check(size <= limit);
      chunks.push(chunk);
    }
    const data = Buffer.concat(chunks);
    const source = { url, sha256: createHash('sha256').update(data).digest('hex') };
    if (pdf) {
      check(data.subarray(0, 5).toString() === '%PDF-' && data.subarray(-1024).includes('%%EOF'));
      return { source };
    }
    const body = new TextDecoder('utf-8', { fatal: true }).decode(data)
      .replace(/<!--[\s\S]*?-->|<(script|style|template|textarea|noscript|iframe|svg)\b[^>]*>[\s\S]*?<\/\1\s*>/gi, '')
      .replace(/<(\w+)\b[^>]*?(?:\shidden\b|aria-hidden=["']true["']|display\s*:\s*none|visibility\s*:\s*hidden)[^>]*>[\s\S]*?<\/\1\s*>/gi, '');
    return { source, body };
  }
  return (url, pdf = false) => {
    if (!cache.has(url)) cache.set(url, read(url, pdf));
    return cache.get(url);
  };
}

// The announcement table has its own ED… identifiers, not EDINET's S… IDs.
// Require a unique issuer/day/title on both lists before joining their clocks.
function announcement(body, symbolCode, name, day, title) {
  check(text(one(tags(body, 'h1')).body) === name + '(' + symbolCode + ')の開示書類');
  const table = one(tags(body, 'table').filter(t =>
    tags(t.body, 'th').slice(0, 3).map(cell => text(cell.body)).join('|') === '発表日時|種別|表題'));
  const cells = one(tags(table.body, 'tr').map(row => tags(row.body, 'td')).filter(row =>
    row.length >= 3 && text(row[2].body) === title && text(row[0].body).startsWith(day.replaceAll('-', '/'))));
  const anchor = one(tags(cells[2].body, 'a'));
  const id = attr(anchor, 'href').match(/^\/document\/(ED\d{13})$/)?.[1];
  const clock = cells[0].body.trim().match(/^(\d{4}\/\d\d\/\d\d)\s+([01]\d|2[0-3]):[0-5]\d$/);
  check(text(anchor.body) === title && text(cells[1].body) === '臨' && id?.startsWith('ED' + day.replaceAll('-', ''))
    && clock && clock[1].replaceAll('/', '-') === day);
  return { id, time: clock[0].slice(-5) };
}

function calendar(body, symbolCode, name, day, time, title, documentId, edinetUrl) {
  const rows = tags(body, 'li').filter(row => attr(row, 'data-doc'));
  const row = one(rows.filter(item => attr(item, 'data-doc') === documentId));
  const peers = rows.filter(item => tags(item.body, 'a').some(a => attr(a, 'data-cpv') === symbolCode)
    && item.body.includes('<span class="dxtype">' + title + '</span>'));
  check(one(peers) === row && attr(row, 'class') === 'dxrow');
  check(one([...row.body.matchAll(/<span class="dxtype">([^<]*)<\/span>/g)])[1] === title);
  const company = one(tags(row.body, 'a').filter(a => attr(a, 'data-cpv')));
  const clock = one(tags(row.body, 'time'));
  check(attr(company, 'href') === '/' + symbolCode + '/' && text(company.body) === symbolCode + name
    && attr(clock, 'datetime') === day + 'T' + time && text(clock.body) === time);
  const footer = one(tags(body, 'footer').filter(item => attr(item, 'id') === 'sources'));
  const source = one(tags(footer.body, 'tr').filter(item => text(item.body).includes(documentId)));
  const columns = tags(source.body, 'td');
  check(text(one(tags(source.body, 'th')).body) === name && columns.length === 3
    && text(columns[0].body) === title + documentId && text(columns[1].body) === day
    && attr(one(tags(columns[2].body, 'a')), 'href') === edinetUrl);
}

async function resolve(read, alert, item, match) {
  const [, issuerCode, documentId] = match, { documentDate: day, title } = item;
  const { symbolCode } = alert, name = norm(alert.symbolName);
  check(validDay(day)
    && day <= new Date(Date.parse(alert.analysisCutoff) + 9 * 3600000).toISOString().slice(0, 10)
    && (!item.filingRecord || item.filingRecord.documentId === documentId));
  const index = await read('https://ufocatch.com/company/' + issuerCode + '?m=i');
  const { id, time } = announcement(index.body, symbolCode, name, day, title);
  const listedAtJst = day + 'T' + time + ':00+09:00';
  // No seconds were reported. The entire minute must precede the cutoff.
  check(Date.parse(listedAtJst) + 60_000 <= Date.parse(alert.analysisCutoff));
  const edinetUrl = 'https://disclosure2.edinet-fsa.go.jp/WZEK0040.aspx?' + documentId;
  const [list, edinet] = await Promise.all([read('https://corpolog.jp/disclosures/' + day + '/'), read(edinetUrl)]);
  calendar(list.body, symbolCode, name, day, time, title, documentId, edinetUrl);
  const header = one(tags(edinet.body, 'h1').map(h => text(h.body)).filter(s => s.startsWith(issuerCode + ':')));
  const parts = header.split(/\(法人番号\)\d{13}/);
  check(parts.length === 2 && parts[1] === documentId + ':' + title
    && [name, '株式会社' + name, name + '株式会社'].some(n => parts[0] === issuerCode + ':' + n));
  const [original, linked] = await Promise.all([
    read('https://disclosure2dl.edinet-fsa.go.jp/searchdocument/pdf/' + documentId + '.pdf', true),
    read('https://f.irbank.net/pdf/' + issuerCode + '/etc/' + documentId + '.pdf', true),
  ]);
  check(original.source.sha256 === item.contentSha256 && linked.source.sha256 === item.contentSha256);
  return { symbolCode, issuerCode, documentId, title, listedAtJst, precision: 'minute', field: '発表日時',
    listingId: id, sources: [index.source, list.source, edinet.source, original.source, linked.source] };
}

export async function filingRepairEvidence({ alert, report, fetchImpl = globalThis.fetch } = {}) {
  const hints = [];
  if (!alert?.alertId || alert.alertId !== report?.alertId || !alert.symbolName || typeof alert.symbolName !== 'string'
      || alert.symbolName !== report.symbolName || typeof alert.symbolCode !== 'string' || !/^[0-9A-Z]{4}$/.test(alert.symbolCode)
      || alert.symbolCode !== report.symbolCode || alert.analysisCutoff !== report.analysisCutoff
      || typeof alert.analysisCutoff !== 'string' || !validDay(alert.analysisCutoff.slice(0, 10))
      || !/^.{10}T(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)$/.test(alert.analysisCutoff)
      || !Number.isFinite(Date.parse(alert.analysisCutoff)) || !Array.isArray(report.disclosures)) return hints;
  const pending = report.disclosures.filter(d => d?.publishedAt == null && ['臨時報告書', '訂正臨時報告書'].includes(d?.title)
    && d.contentReviewed === true && typeof d.contentSha256 === 'string' && /^[0-9a-f]{64}$/.test(d.contentSha256)
    && typeof d.url === 'string' && irbank.test(d.url));
  if (!pending.length) return hints;
  const read = publicReader(fetchImpl);
  for (const item of pending.slice(0, 3)) {
    try {
      one(report.disclosures.filter(d => d?.url === item.url));
      hints.push(await resolve(read, alert, item, item.url.match(irbank)));
    } catch { /* A missing source excludes this hint, not the other filings. */ }
  }
  return hints;
}
