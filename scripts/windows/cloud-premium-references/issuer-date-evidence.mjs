// Host-reviewed individual publication facts, not a report's self-attestation.
// The dated-row adapter is the small record/field/anchor portion of the existing
// disclosure-audit htmlRows / issuer-ir-record-v1 parser. No corpus audit, TDnet
// absence claim, HTTP exception or invented publication clock is introduced.
import fs from 'node:fs';
import path from 'node:path';
import { createHash, randomUUID } from 'node:crypto';
import { isDeepStrictEqual } from 'node:util';
import { ISSUER_HTML_FORMAT, supportsIssuerHtml, issuerHtmlLocator, verifyIssuerHtml } from './issuer-html-evidence.mjs';

const hash = bytes => createHash('sha256').update(bytes).digest('hex');
const hex = value => typeof value === 'string' && /^[a-f0-9]{64}$/.test(value);
const check = (ok, reason) => { if (!ok) throw new Error('individual issuer date evidence: ' + reason); };
const norm = text => String(text || '').normalize('NFKC').replace(/\s+/g, ' ').trim();
const plain = text => norm(String(text).replace(/<!--[\s\S]*?-->/g, '')
  .replace(/<br\b[^>]*>|<\/(?:p|div|dt|dd|li|tr|article|section|h[1-6])>/gi, ' ')
  .replace(/<[^>]*>/g, '').replace(/&(?:nbsp|#160);/g, ' ')
  .replace(/&(amp|lt|gt|quot|apos|reg|copy|trade);/g,
    (_, name) => ({ amp: '&', lt: '<', gt: '>', quot: '"', apos: "'", reg: '®', copy: '©', trade: '™' })[name])
  .replace(/&#(?:x([0-9a-f]+)|(\d+));/gi, (_, hexadecimal, decimal) => String.fromCodePoint(parseInt(hexadecimal || decimal, hexadecimal ? 16 : 10))));
const MAX_AGE = 24 * 60 * 60 * 1000;

function https(value) {
  const u = new URL(value);
  check(u.href === value && u.protocol === 'https:' && !u.username && !u.password && !u.hash && !u.port
    && u.hostname.includes('.') && !u.hostname.includes(':') && !/^(?:\d{1,3}\.){3}\d{1,3}$/.test(u.hostname)
    && !/(?:^|\.)(?:localhost|local|internal)$/.test(u.hostname),
  'an exact public HTTPS original URL is required');
  return u;
}
function instant(value) {
  const match = typeof value === 'string' && value.match(/^(20\d{2}-\d{2}-\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.\d+)?(Z|[+-](\d{2}):(\d{2}))$/);
  check(match && Number(match[2]) < 24 && Number(match[3]) < 60 && Number(match[4]) < 60
    && (match[5] === 'Z' || Number(match[6]) < 24 && Number(match[7]) < 60)
    && Number.isFinite(Date.parse(value)), 'a timezone-bearing analysis or observation timestamp is required');
  date(match[1]);
  return Date.parse(value);
}
function date(value) {
  check(/^20\d{2}-\d{2}-\d{2}$/.test(value) && new Date(value + 'T00:00:00Z').toISOString().slice(0, 10) === value,
    'invalid publication calendar date');
  return value;
}
function bytes(file, limit, workspace) {
  check(typeof file === 'string' && path.isAbsolute(file) && !/^(?:\\\\|\/\/)/.test(file), 'an absolute local host artifact is required');
  const resolved = path.resolve(file);
  check(fs.realpathSync(resolved) === resolved && resolved !== workspace && !resolved.startsWith(workspace + path.sep),
    'host evidence must be outside the private report workspace');
  const before = fs.lstatSync(resolved);
  check(before.isFile() && !before.isSymbolicLink() && before.size > 0 && before.size <= limit, 'artifact is not a bounded regular file');
  const raw = fs.readFileSync(resolved), after = fs.lstatSync(resolved);
  check(raw.length === before.size && after.size === before.size && after.mtimeMs === before.mtimeMs
    && after.ino === before.ino && fs.realpathSync(resolved) === resolved, 'artifact changed while being read');
  return raw;
}
function field(raw, selector) {
  check(selector && ['td', 'th', 'dt', 'dd', 'span', 'em', 'time', 'div', 'p'].includes(selector.tag)
    && (!selector.className || /^[\w-]+$/.test(selector.className)), 'unsupported reviewed publication/link field');
  const attr = selector.className ? `(?=[^>]*\\bclass=["'][^"']*\\b${selector.className}\\b[^"']*["'])` : '';
  const parts = [...raw.matchAll(new RegExp(`<${selector.tag}\\b${attr}[^>]*>[\\s\\S]*?<\\/${selector.tag}>`, 'gi'))];
  check(parts.length === 1, 'reviewed field is missing or ambiguous');
  return parts[0][0];
}
function links(raw, base) {
  return [...raw.matchAll(/<a\b[^>]*href=["']([^"']+)["'][^>]*>([\s\S]*?)<\/a>/gi)]
    .map(m => ({ url: https(new URL(m[1].replace(/&amp;/g, '&'), base).href).href, title: plain(m[2]) }));
}
// Select the exact intended anchor before validating a reviewed row. A page's
// unrelated navigation is not publication evidence; selected rows remain strict.
const publicationHtml = value => String(value).replace(/<!--[\s\S]*?-->/g, '')
  .replace(/<(script|style|template)\b[^>]*>[\s\S]*?<\/\1\s*>/gi, '');
function intendedAnchors(raw, base, expectedUrl, expectedTitle) {
  return [...raw.matchAll(/<a\b[^>]*href=["']([^"']+)["'][^>]*>([\s\S]*?)<\/a>/gi)]
    .filter(match => {
      if (expectedTitle !== undefined && plain(match[2]) !== norm(expectedTitle)) return false;
      try { return new URL(match[1].replace(/&amp;/g, '&'), base).href === expectedUrl; }
      catch { return false; }
    });
}
// A linked company-profile table may establish the unchanged formal claim name.
// No alias list, parent-company substitution or cross-origin identity is accepted.
export function verifyIssuerProfileIdentity({ sourceBody, sourceUrl, documentUrl,
  profileBody, profileUrl, formalName, symbolName, reviewedLabels = false }) {
  const source = https(sourceUrl), profile = https(profileUrl), document = https(documentUrl);
  check(source.origin === profile.origin && source.origin === document.origin && profileUrl !== sourceUrl,
    'issuer profile and original must remain on the exact official source origin');
  check(norm(symbolName) && typeof formalName === 'string'
    && [norm(symbolName), '株式会社' + norm(symbolName), norm(symbolName) + '株式会社'].includes(norm(formalName)),
    'issuer profile must retain the exact owned formal name without aliases');
  check(intendedAnchors(publicationHtml(sourceBody), sourceUrl, profileUrl).length > 0,
    'official publication page must link the exact issuer profile');
  const headers = reviewedLabels ? ['社名', '会社名', '商号'] : ['社名'];
  const rows = [...publicationHtml(profileBody).matchAll(/<tr\b[^>]*>[\s\S]*?<\/tr>/gi)]
    .map(match => match[0]).filter(raw => [...raw.matchAll(/<th\b[^>]*>[\s\S]*?<\/th>/gi)]
      .some(match => headers.includes(plain(match[0]))));
  check(rows.length === 1 && headers.includes(plain(field(rows[0], { tag: 'th' })))
    && plain(field(rows[0], { tag: 'td' })) === norm(formalName),
    'exact unique official company-name table row is missing or differs');
  return { profileUrl, formalName: norm(formalName), symbolName: norm(symbolName) };
}
async function freshOriginal(url, maximum, fetchImpl, cache) {
  https(url);
  if (cache.has(url)) {
    const raw = cache.get(url); check(raw.length <= maximum, 'cached original exceeds its bounded size'); return raw;
  }
  // A socket can close after a successful status. Discard every partial
  // byte and redo only this GET, once, within the original 30-second limit.
  const signal = AbortSignal.timeout(30000);
  for (let attempt = 0; ; attempt++) {
    try {
      const response = await fetchImpl(url, { method: 'GET', redirect: 'error', signal,
        headers: { 'Cache-Control': 'no-cache' } });
      check(!response.redirected && (!response.url || response.url === url), 'original GET failed or redirected: ' + url);
      if (!attempt && [500, 502, 503, 504].includes(response.status) && !response.headers?.has('retry-after')) {
        await response.body?.cancel?.();
        signal.throwIfAborted();
        continue;
      }
      check(response.status === 200, 'original GET failed or redirected: ' + url);
      const pieces = []; let length = 0;
      for await (const piece of response.body) {
        length += piece.length;
        check(length <= maximum, 'original GET exceeds its bounded size');
        pieces.push(Buffer.from(piece));
      }
      const raw = Buffer.concat(pieces);
      check(raw.length > 0, 'original GET is empty');
      cache.set(url, raw);
      return raw;
    } catch (error) {
      const transient = ['UND_ERR_SOCKET', 'UND_ERR_CONNECT_TIMEOUT', 'UND_ERR_HEADERS_TIMEOUT',
        'UND_ERR_BODY_TIMEOUT', 'ECONNRESET', 'ETIMEDOUT', 'EAI_AGAIN', 'EPIPE']
        .includes(error?.cause?.code ?? error?.code);
      if (attempt || signal.aborted || !transient) throw error;
    }
  }
}
function libraryAnchor(body, listing, url) {
  check(typeof listing.identityMarker === 'string' && listing.identityMarker.trim() && body.includes(listing.identityMarker)
    && typeof listing.scopeStart === 'string' && listing.scopeStart && typeof listing.scopeEnd === 'string' && listing.scopeEnd
    && body.split(listing.scopeStart).length === 2 && body.split(listing.scopeEnd).length === 2,
    'individual library scope or issuer identity is missing/ambiguous');
  const start = body.indexOf(listing.scopeStart) + listing.scopeStart.length, end = body.indexOf(listing.scopeEnd);
  check(end > start, 'invalid individual document scope');
  check(links(body.slice(start, end), listing.sourceUrl).filter(link => link.url === url && link.title === norm(listing.title)).length === 1,
    'exact individual PDF anchor is missing or ambiguous in its reviewed scope');
}

export function individualIssuerPublication(body, sourceUrl, record) {
  https(sourceUrl);
  check(record && ['tr', 'li', 'article', 'a', 'dt-dd', 'dl'].includes(record.tag) && record.publicationField,
    'a reviewed individual record and publication field are required');
  https(record.listedUrl);
  check(typeof record.title === 'string' && norm(record.title), 'an exact individual publication title is required');
  const re = record.tag === 'dt-dd' ? /<dt\b[^>]*>[\s\S]*?<\/dt>\s*<dd\b[^>]*>[\s\S]*?<\/dd>/gi
    : new RegExp(`<${record.tag}\\b[^>]*>[\\s\\S]*?<\\/${record.tag}>`, 'gi');
  const matches = [...publicationHtml(body).matchAll(re)].map(m => m[0]).filter(raw =>
    intendedAnchors(raw, sourceUrl, record.listedUrl, record.title).length > 0);
  check(matches.length === 1, 'exact dated issuer row is missing or ambiguous');
  const selected = record.linkField ? field(matches[0], record.linkField) : matches[0];
  check(links(selected, sourceUrl).filter(link => link.url === record.listedUrl
    && link.title === norm(record.title)).length === 1, 'exact individual publication anchor is missing or duplicated');
  const metadata = field(matches[0], record.publicationField), text = plain(metadata);
  const values = [...text.matchAll(/(20\d{2})[年/.-]\s*(\d{1,2})[月/.-]\s*(\d{1,2})日?/g)]
    .map(m => date(`${m[1]}-${m[2].padStart(2, '0')}-${m[3].padStart(2, '0')}`));
  const datetimes = [...metadata.matchAll(/<time\b[^>]*datetime=["']([^"']+)["']/gi)].map(m => m[1]);
  check(!/(?:\b(?:[01]?\d|2[0-3]):[0-5]\d\b|(?:[01]?\d|2[0-3])時(?:[0-5]?\d分)?)/.test(text)
    && datetimes.every(value => /^20\d{2}-\d{2}-\d{2}$/.test(value)),
    'a known publication clock must be preserved, never downgraded to date-only');
  const dates = [...new Set([...values, ...datetimes.map(date)])];
  check(dates.length === 1, 'individual publication date is missing or ambiguous');
  return { publicationDate: dates[0], title: norm(record.title), listedUrl: record.listedUrl, publicationFieldEvidence: text };
}

// This issuer publishes its official dated rows as XML through a linked script.
// Interpret the exact observed literal chain, never execute fetched JavaScript.
export function verifyIssuerXmlChain({ issuerHtml, issuerUrl, loaderBody, loaderUrl, sourceUrl, symbolCode, symbolName }) {
  check(symbolCode === '7222' && norm(symbolName) === '日産車体'
    && issuerUrl === 'https://www.nissan-shatai.co.jp/NEWS/index.html'
    && loaderUrl === 'https://www.nissan-shatai.co.jp/SHARED/JS/news.js'
    && sourceUrl === 'https://www.nissan-shatai.co.jp/NEWS/XML/news.xml', 'unsupported owned XML issuer chain');
  const html = publicationHtml(issuerHtml);
  const descriptions = [...html.matchAll(/<meta\b[^>]*\bname=["']description["'][^>]*\bcontent=["']([^"']*)["'][^>]*>/gi)];
  const keywords = [...html.matchAll(/<meta\b[^>]*\bname=["']keywords["'][^>]*\bcontent=["']([^"']*)["'][^>]*>/gi)];
  check(descriptions.length === 1 && descriptions[0][1] === '日産車体株式会社のニュースページです。'
    && keywords.length === 1 && keywords[0][1].split(',')[0] === '日産車体株式会社', 'XML issuer formal-name metadata differs');
  check(scriptUrls(issuerHtml, issuerUrl).filter(url => url === loaderUrl).length === 1,
    'official issuer must link the exact unique XML loader');
  const literal = noComments(loaderBody);
  const sources = [...literal.matchAll(/\burl\s*:\s*["']([^"']+)["']\s*\+\s*Math\.random\(\)/g)];
  check(sources.length === 1 && sources[0][1] === '/NEWS/XML/news.xml?'
    && /\bdataType\s*:\s*["']xml["']/.test(literal), 'XML loader must request the exact official feed');
  return true;
}

export function individualIssuerXmlPublication(body, sourceUrl, record) {
  check(record?.format === 'issuer-xml-article-v1' && record.tag === 'article'
    && record.publicationField?.tag === 'date' && !record.linkField
    && typeof record.title === 'string' && norm(record.title), 'reviewed XML article locator required');
  const source = https(sourceUrl), target = https(record.listedUrl);
  check(source.origin === target.origin && /^\/NEWS\/PDF\/20\d{6}_news\.pdf$/.test(target.pathname)
    && !target.search, 'XML original must remain on the exact official source origin');
  const xml = String(body).replace(/<!--[\s\S]*?-->/g, '');
  check(!/<!DOCTYPE|<!ENTITY/i.test(xml) && /^\s*<NEWS>[\s\S]*<\/NEWS>\s*$/.test(xml), 'unsupported XML document');
  const value = (raw, tag) => {
    const fields = [...raw.matchAll(new RegExp('<' + tag + '>([\\s\\S]*?)<\\/' + tag + '>', 'g'))];
    check(fields.length === 1, 'XML publication field is missing or ambiguous');
    const inner = fields[0][1].replace(/^<!\[CDATA\[([\s\S]*)\]\]>$/, '$1');
    check(!/[<>]/.test(inner), 'nested XML publication field is unsupported');
    return plain(inner);
  };
  const rows = [...xml.matchAll(/<article>[\s\S]*?<\/article>/g)].map(match => match[0]);
  const matches = rows.filter(raw => {
    const paths = [...raw.matchAll(/<path>([^<>]*)<\/path>/g)];
    return paths.some(match => { try { return new URL(match[1], sourceUrl).href === target.href; } catch { return false; } });
  });
  check(matches.length === 1, 'exact XML publication row is missing or ambiguous');
  const raw = matches[0];
  check(['NEWS','ALL'].includes(value(raw, 'area')) && value(raw, 'description') === norm(record.title)
    && https(new URL(value(raw, 'path'), sourceUrl).href).href === target.href, 'XML publication title, area or original differs');
  const day = value(raw, 'date').match(/^(20\d{2})年(\d{1,2})月(\d{1,2})日$/);
  check(day, 'XML publication must retain its date-only precision');
  return { publicationDate: date(`${day[1]}-${day[2].padStart(2,'0')}-${day[3].padStart(2,'0')}`),
    title: norm(record.title), listedUrl: target.href, publicationFieldEvidence: value(raw, 'date') };
}

const integratedTitle = value => /統合報告書/.test(norm(value));
const activeHtml = body => String(body).replace(/<!--[\s\S]*?-->/g, '');
const scriptUrls = (body, base) => [...activeHtml(body).matchAll(/<script\b[^>]*\bsrc=["']([^"']+)["']/gi)]
  .map(match => https(new URL(match[1].replace(/&amp;/g, '&'), base).href).href);
const noComments = value => String(value).replace(/("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')|\/\*[\s\S]*?\*\/|\/\/[^\r\n]*/g,
  (whole, quoted) => quoted || '');

// Interpret only the provider's literal configuration and JSONP data. Never
// evaluate downloaded scripts or accept a model's asserted issuer/clock flag.
export function verifyIrpocketIssuerChain({ issuerHtml, issuerUrl, loaderBody, loaderUrl,
  configBody, configUrl, feedUrl, symbolCode, symbolName }) {
  check(/^[0-9A-Z]{4}$/.test(symbolCode) && norm(symbolName)
    && plain(issuerHtml).includes(norm(symbolName)), 'official page does not identify the owned issuer');
  const feed = https(feedUrl), loader = https(loaderUrl), config = https(configUrl);
  check(feed.hostname === 'xml.irpocket.com' && !feed.search
    && loader.hostname === 'irpocket.com' && !loader.search && config.hostname === 'irpocket.com' && !config.search,
    'unsupported issuer publication provider');
  const prefix = '/' + symbolCode + '/irpocket/';
  const loaders = scriptUrls(issuerHtml, issuerUrl).filter(url => {
    const parsed = new URL(url); return parsed.hostname === 'irpocket.com'
      && parsed.pathname.startsWith(prefix) && /^loader[\w.-]*\.js$/.test(parsed.pathname.slice(prefix.length));
  });
  check(loaders.length === 1 && loaders[0] === loaderUrl, 'official issuer page must reference the exact unique loader');
  const configs = scriptUrls(noComments(loaderBody), loaderUrl).filter(url => {
    const parsed = new URL(url); return parsed.hostname === 'irpocket.com'
      && parsed.pathname.startsWith(prefix) && /^config[\w.-]*\.js$/.test(parsed.pathname.slice(prefix.length));
  });
  check(configs.length === 1 && configs[0] === configUrl, 'issuer loader must reference the exact unique configuration');
  const literal = noComments(configBody);
  check(/\bvar\s+irpocket\s*=\s*\{/.test(literal), 'unsupported provider configuration syntax');
  const codes = [...literal.matchAll(/(?:^|\n)\s*code\s*:\s*['"]([^'"]+)['"]\s*,?/g)].map(match => match[1]);
  const bases = [...literal.matchAll(/(?:^|\n)\s*base\s*:\s*['"]([^'"]+)['"]\s*,?/g)].map(match => match[1]);
  check(codes.length === 1 && codes[0] === symbolCode && bases.length === 1
    && https(new URL(bases[0], issuerUrl).href).href === 'https://xml.irpocket.com/',
    'provider configuration issuer or feed origin differs');
  const rules = [...literal.matchAll(/(?:^|\n)\s*['"]([\w-]+)['"]\s*:\s*\[\s*['"]([\w-]+)['"]\s*,\s*['"]release['"]/g)]
    .filter(match => 'https://xml.irpocket.com/' + symbolCode + '/JS/' + match[2] + '.js' === feedUrl);
  check(rules.length === 1 && [...activeHtml(issuerHtml).matchAll(/\bid\s*=\s*['"]([^'"]+)['"]/g)]
    .filter(match => match[1] === rules[0][1]).length === 1,
    'exact publication feed rule must have one matching official-page element');
  return { symbolCode, feedUrl, ruleId: rules[0][1], sourceTimeZone: 'Asia/Tokyo',
    timeZoneBasis: 'JAPANESE_ISSUER_IRPOCKET_PUBLISHED_FIELD' };
}

export function individualIrpocketPublication(body, sourceUrl, record, documentUrl, documentTitle) {
  https(sourceUrl); https(documentUrl);
  const wrapper = noComments(body).trim().match(/^(?:window\.ir20handler|irpocket\.handlerRelease)\s*\(([\s\S]*)\)\s*;?$/);
  check(wrapper && record && typeof record.id === 'string' && record.id
    && record.field === 'published' && record.documentField === 'content'
    && typeof record.title === 'string' && typeof record.anchorText === 'string'
    && integratedTitle(documentTitle), 'an exact integrated-report publication record is required');
  const parsed = JSON.parse(wrapper[1]);
  check(Array.isArray(parsed.item) && parsed.item.length <= 10000, 'unsupported or unbounded publication records');
  const records = parsed.item.filter(item => item.id === record.id);
  check(records.length === 1 && norm(records[0].title) === norm(record.title)
    && records[0].published === record.value && typeof records[0].content === 'string',
    'individual publication record is missing, duplicated or differs');
  const value = records[0].published;
  check(/^20\d{2}-\d{2}-\d{2} [0-2]\d:[0-5]\d:[0-5]\d$/.test(value), 'official publication clock is missing');
  const publicationAt = value.replace(' ', 'T') + '+09:00'; instant(publicationAt);
  const anchors = links(records[0].content, sourceUrl).filter(link => link.url === documentUrl
    && link.title === norm(record.anchorText));
  check(anchors.length === 1 && norm(record.anchorText).replace(/^[▶►▸]+\s*/u, '') === norm(documentTitle),
    'publication record must link the exact titled original PDF');
  return { publicationDate: value.slice(0, 10), publicationAt, sourcePublishedValue: value,
    sourceTimeZone: 'Asia/Tokyo', timeZoneBasis: 'JAPANESE_ISSUER_IRPOCKET_PUBLISHED_FIELD',
    title: norm(documentTitle), listedUrl: documentUrl, publicationFieldEvidence: value, recordId: record.id };
}

// EIR's annual-report record is a calendar date, never a midnight clock.
// Follow the issuer's Japanese V4/V5 installation. Only fetch public HTTPS
// assets. Neither loader, configuration nor JSONP is ever executed.
const EIR = 'https://ssl4.eir-parts.net';
const EIR_FORMAT = 'eir-annual-v1';
const EIR_LOCATORS = new Set([EIR_FORMAT, 'eir_jsonp', 'eir_announcement_jsonp']);
function eirIssuer(report, disclosure) {
  const pages = [...new Set((report.sourceChecks || [])
    .filter(check => check.role === 'official_ir' && check.checked === true).map(check => check.url))];
  const page = disclosure.publicationIssuerUrl || (pages.length === 1 && pages[0]);
  check(typeof page === 'string' && pages.some(url => https(url).origin === https(page).origin)
    && https(page).origin !== EIR && !https(page).search, 'EIR requires a checked official IR page on the issuer origin');
  return page;
}
// Collect literal script elements only. Inert markup and script-looking
// strings inside other script bodies are not installation declarations.
function eirScripts(html) {
  return [...activeHtml(html).replace(/<(template|noscript|style)\b[^>]*>[\s\S]*?<\/\1\s*>/gi, '')
    .matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script\s*>/gi)]
    .filter(([, attributes]) => !/\stype\s*=/i.test(attributes)
      || /\stype\s*=\s*["'](?:application|text)\/javascript["']/i.test(attributes));
}
function eirLoader(html, issuerUrl, symbolName) {
  const titles = [...publicationHtml(html).matchAll(/<title\b[^>]*>([\s\S]*?)<\/title>/gi)];
  const name = norm(symbolName);
  const page = publicationHtml(html);
  const metadata = [...page.matchAll(/<meta\b[^>]*>/gi)];
  const meta = key => metadata.filter(([tag]) => new RegExp('\\bname=[\"\']' + key + '[\"\']', 'i').test(tag))
    .flatMap(([tag]) => [...tag.matchAll(/\bcontent=["']([^"']*)["']/gi)].map(m => plain(m[1])));
  const descriptions = meta('description'), keywords = meta('keywords');
  // Promotional titles require two independent exact formal-name metadata fields.
  const formal = '株式会社' + name;
  const promotional = titles.length === 1 && plain(titles[0][1]).split('|').some(part => part.trim() === '総合ITソリューションの' + name)
    && descriptions.length === 1 && descriptions[0].startsWith(formal + 'のオフィシャルサイトです。')
    && keywords.length === 1 && keywords[0].split(',')[0] === formal;
  check(name && titles.length === 1 && (promotional || plain(titles[0][1]).split('|').some(part => {
    const firm = part.trim().replace(/\([^()]+\)$/, '').trim();
    return firm === '株式会社' + name || firm === name + '株式会社' || firm === name;
  })), 'the EIR page title must identify the exact owned issuer');
  const loaders = eirScripts(html).flatMap(([, attributes]) => {
    const sources = [...attributes.matchAll(/\ssrc\s*=\s*["']([^"']+)["']/gi)];
    check(sources.length <= 1, 'ambiguous script source');
    return sources.filter(match => /\/eir\/eir(?:_v5)?\.js(?:\?|$)/.test(match[1]));
  });
  check(loaders.length === 1, 'the official IR page must have one EIR loader');
  const loader = https(new URL(loaders[0][1].replace(/&(?:amp|#0*38);/g, '&'), issuerUrl).href);
  check(loader.origin === https(issuerUrl).origin && /\/eir\/eir(?:_v5)?\.js$/.test(loader.pathname),
    'EIR loader is outside the issuer origin');
  return loader.href;
}
function eirConfig(html, loader, symbolCode) {
  const script = noComments(loader);
  const declarations = [...script.matchAll(/^\s*(?:var|const)\s+(eirCode|uniCodeEir|eirLanguage|language)\s*=\s*['"]([\w-]+)['"]\s*;/gm)];
  const one = key => {
    const values = declarations.filter(match => match[1] === key);
    check(values.length === 1, 'missing or ambiguous EIR loader identity');
    return values[0][2];
  };
  check(/^[0-9A-Z]{4}$/.test(symbolCode) && one('eirCode') === symbolCode, 'EIR loader issuer differs');
  const unique = one('uniCodeEir');
  const inline = eirScripts(html).filter(([, attributes]) => !/\ssrc\s*=/i.test(attributes))
    .map(([, , body]) => noComments(body)).join('\n');
  const parts = [...inline.matchAll(/\bsetParts\(\s*['"]([\w-]+)['"]\s*\)/g)];
  check(parts.length === 1, 'one official EIR page component is required');
  const modern = declarations.some(match => match[1] === 'eirLanguage');
  const legacyV5 = !modern && declarations.some(match => match[1] === 'language')
    && /scriptLoader\.setSrc\(\s*eirPassCore\s*\+\s*['"]eir_common\.js['"]\s*\)/.test(inline);
  const v5 = modern || legacyV5;
  const definitions = (v5 ? script : inline).split(/\r?\n/).map(line => line.trim());
  const hasOne = statement => definitions.filter(line => line === statement).length === 1;
  check(definitions.filter(line => /\beirUrl\s*=/.test(line)).length === 1
    && hasOne((modern ? 'const' : 'var') + " eirUrl = ('https:' == document.location.protocol ? 'https://ssl4' : 'http://v4') + '.eir-parts.net';"),
    'official EIR HTTPS origin differs');
  if (v5) {
    check(one(modern ? 'eirLanguage' : 'language') === 'jp'
      && !(modern && declarations.some(match => match[1] === 'language'))
      && hasOne("var eirPass = eirUrl + '/Custom/' + eirLevel + '/v5parts/' + eirCode + '/' + " + (modern ? "eirLanguage" : "language") + " + '/' + uniCodeEir + '/';")
      && /scriptLoader\.setSrc\(\s*eirPassCore\s*\+\s*['"]eir_common\.js['"]\s*\)/.test(inline), 'unsupported Japanese EIR v5 installation');
    return EIR + '/Custom/public/v5parts/' + symbolCode + '/jp/' + unique + '/app/conf/common_conf.js';
  }
  check(hasOne("var eirPass = eirUrl + '/Custom/public/parts/' + eirCode + '/' + uniCodeEir + '/parts/';")
    && /\beirPass\s*\+\s*['"]junction\.js/.test(inline), 'unsupported Japanese EIR v4 installation');
  return EIR + '/Custom/public/parts/' + symbolCode + '/' + unique + '/parts/conf/' + parts[0][1] + '.js';
}
function verifyEirChain(source, symbolCode, symbolName, issuer, loader, config) {
  const html = issuer.toString('utf8');
  check(eirLoader(html, source.issuerUrl, symbolName) === source.loaderUrl
    && eirConfig(html, loader.toString('utf8'), symbolCode) === source.configUrl, 'official EIR loader or configuration differs');
  const code = noComments(config.toString('utf8'));
  const v5 = source.configUrl.includes('/v5parts/');
  const entries = [...code.matchAll(/^\s*(var\s+json|_e\.json)\s*=\s*['"]([^'"]+)['"]\s*;\s*$/gm)];
  const modes = [...code.matchAll(/(?:_e\.env\.testMode|\btestFlg)\s*=\s*([^;]+);/g)];
  check(entries.length === 1 && modes.length === 1 && modes[0][1].trim() === 'false'
    && (v5 ? entries[0][1] === '_e.json' && modes[0][0].startsWith('_e.env.testMode')
      : entries[0][1] === 'var json' && modes[0][0].startsWith('testFlg')), 'missing or ambiguous EIR production feed');
  // Both Japanese installation generations declare v4 for HTTP and ssl4 for HTTPS.
  check(entries[0][2].replace(/^http:\/\/v4\.eir-parts\.net\//, EIR + '/') === source.sourceUrl,
    'EIR announcement feed differs from the issuer configuration');
  return { issuerUrl: source.issuerUrl, issuerSha256: hash(issuer), loaderUrl: source.loaderUrl,
    loaderSha256: hash(loader), configUrl: source.configUrl, configSha256: hash(config), symbolCode };
}

// JSON.parse validates the grammar but otherwise silently takes the last
// duplicate key. Reject duplicate keys, including escaped spellings.
function uniqueJson(json, provider) {
  const data = JSON.parse(json), objects = [];
  for (const match of json.matchAll(/"(?:\\.|[^"\\])*"(\s*:)?|[{}]/g)) {
    if (match[0] === '{') objects.push(new Set());
    else if (match[0] === '}') objects.pop();
    else if (match[1]) {
      const key = JSON.parse(match[0].slice(0, -match[1].length));
      check(!objects.at(-1).has(key), 'duplicate ' + provider + ' JSON field');
      objects.at(-1).add(key);
    }
  }
  return data;
}

function eirAnnualPublication(body, source, symbolCode, disclosure) {
  const { record, sourceUrl, url, label } = source;
  check(disclosure.publicationSourceUrl === sourceUrl && isDeepStrictEqual(disclosure.publicationRecord, record)
    && disclosure.contentReviewed === true && disclosure.readComplete !== false && disclosure.contentSha256 === source.documentSha256
    && disclosure.totalPageCount === source.totalPages && disclosure.reviewedPageCount === source.totalPages
    && disclosure.publishedAtPrecision === 'date_only' && disclosure.publishedAt === source.publicationDate
    && disclosure.publicationTimeKnown !== true && !disclosure.publicationAt,
    'EIR annual locator, time precision, PDF hash or full page review differs');
  const feed = https(sourceUrl);
  const pathMatch = feed.pathname.match(/^\/V4Public\/(?:EIR|eir)\/([0-9A-Z]{4})\/ja\/announcement\/announcement_(\d+)\.js$/);
  check(feed.origin === EIR && !feed.search && pathMatch?.[1] === symbolCode, 'unsupported EIR announcement feed');
  const parts = pathMatch[2], callback = 'eolparts_announcement_' + parts;
  const wrapper = body.trim().match(/^(eolparts_announcement_\d+)\s*\(([\s\S]*)\)\s*;?$/);
  check(wrapper?.[1] === callback, 'EIR callback differs');
  const data = uniqueJson(wrapper[2], 'EIR'), header = data?.header?.[0];
  check(header && Array.isArray(data.header) && data.header.length === 1 && header.customer_code === symbolCode
    && header.parts_id === parts && header.category === 'announcement' && header.language === 'ja'
    && header.callback === callback && header.yuho_display === 'True' && header.pdf_type === 'True'
    && Array.isArray(data.item) && data.item.length <= 10000 && data.item_count === String(data.item.length),
    'EIR header, issuer or item count differs');
  check(EIR_LOCATORS.has(record.format) && typeof record.guid === 'string' && /^yuho_\d+$/.test(record.guid) && record.listedUrl === url
    && typeof record.title === 'string' && typeof disclosure.title === 'string' && norm(record.title) === norm(disclosure.title)
    && (record.format !== EIR_FORMAT || Object.keys(record).every(key => ['format', 'guid', 'title', 'listedUrl'].includes(key))),
    'invalid EIR annual locator');
  const hits = data.item.filter(item => item.guid === record.guid || item.link === url
    || (item.news_type === 'yuho' && item.sub_type === 'Annual' && norm(item.title) === norm(record.title)));
  const [row] = hits;
  check(hits.length === 1 && row.guid === record.guid && row.link === url && row.type === 'pdf'
    && row.news_type === 'yuho' && row.sub_type === 'Annual' && row.parent_tray_code === ''
    && typeof row.tray_code === 'string' && /^S[0-9A-Z]{7}$/.test(row.tray_code)
    && url === EIR + '/doc/' + symbolCode + '/yuho_pdf/' + row.tray_code + '/00.pdf'
    && row.page_num === String(source.totalPages) && typeof row.title === 'string' && norm(row.title) === norm(record.title)
    && typeof row.fiscal_ym === 'string' && /^20\d{2}(?:0[1-9]|1[0-2])$/.test(row.fiscal_ym)
    && norm(row.title) === row.fiscal_ym.slice(0, 4) + '年' + Number(row.fiscal_ym.slice(4)) + '月期 有価証券報告書',
    'EIR annual record missing, ambiguous or inconsistent with the reviewed original');
  const publicationDate = date(source.publicationDate);
  const [year, month, day] = publicationDate.split('-');
  check(row.date === publicationDate.replaceAll('-', '/') + ' 00:00:00' && row.display_date === ''
    && ((header.date_format === '52' && row.format_date === [year, month, day].join('.'))
      || (header.date_format === '60' && row.format_date === year + '年' + month + '月' + day + '日'))
    && !Object.keys(row).some(key => /time|clock|published|timestamp/i.test(key))
    && norm(label) === publicationDate + ' ' + norm(row.title) + '(時刻記載なし)', 'EIR calendar day, title or time precision differs');
  // Verify retained locators from pre-adapter drafts against the same source.
  if (record.format === 'eir_jsonp') check(record.callback === callback && record.publicationField === 'date'
    && record.rawPublicationValue === row.date && record.displayDateField === 'format_date'
    && record.displayDateValue === row.format_date && record.pageCountField === 'page_num'
    && record.pageCountValue === row.page_num, 'retained EIR calendar locator differs');
  if (record.format === 'eir_announcement_jsonp') check(record.field === 'format_date' && record.value === row.format_date
    && record.rawDateField === 'date' && record.rawDateValue === row.date && record.documentField === 'link',
    'retained EIR announcement locator differs');
  return { publicationDate, title: norm(row.title), listedUrl: url, publicationFieldEvidence: row.format_date,
    recordId: row.guid, recordSha256: hash(Buffer.from(JSON.stringify(row))), publicationTimeKnown: false };
}

// A clocked issuer news page is an individual original, never an allowance
// for a domain or URL pattern. Resolve the same five public sources from the
// owned metadata on the initial GET, local proof load and independent recheck.
const WP_NEWS = 'wordpress-news-jst-v1';
const WP_LIMIT = 4 * 1024 * 1024;
function wpNewsLocator(report, url) {
  const candidates = report.disclosures?.filter(item => item.url === url);
  check(candidates?.length === 1, 'one WordPress original is required');
  const [item] = candidates, record = item.publicationRecord, clock = item.publicationClockEvidence;
  const { origin } = https(url);
  const pages = [...new Set((report.sourceChecks || []).filter(source => source.role === 'official_ir'
    && source.checked === true && https(source.url).origin === origin).map(source => source.url))];
  check(record?.format === 'wordpress_rest' && Number.isSafeInteger(record.id) && record.id > 0
    && url === origin + '/news/' + record.id + '/' && record.listedUrl === url
    && pages.length === 1 && pages[0] === origin + '/ir/news/'
    && item.publicationSourceUrl === origin + '/wp-json/wp/v2/news/' + record.id
    && clock?.rssUrl === origin + '/news/feed/', 'issuer, listing, REST and RSS must share one exact official origin and news ID');
  check(item.contentReviewed === true && item.contentFormat === 'html' && hex(item.contentSha256)
    && hex(clock.restResponseSha256) && hex(clock.rssSha256) && item.publishedAtPrecision !== 'date_only'
    && !integratedTitle(item.title), 'retain the actual WordPress HTML, REST and RSS hashes and publication clock');
  return { item, locations: { issuer: pages[0], listing: origin + '/news/', document: url,
    rest: item.publicationSourceUrl, rss: clock.rssUrl } };
}

function wpOne(body, pattern) {
  const hits = [...body.matchAll(pattern)];
  check(hits.length === 1, 'missing or ambiguous WordPress news field');
  return hits[0][1];
}
function verifyWpNews({ report, claim, source, bodies, cutoff }) {
  const { item, locations } = wpNewsLocator(report, source.url);
  const { publicationRecord: record, publicationClockEvidence: clock } = item;
  check(isDeepStrictEqual(source.locations, locations) && source.sourceUrl === locations.rest
    && source.documentSha256 === item.contentSha256 && hash(bodies.document) === item.contentSha256
    && hash(bodies.rest) === clock.restResponseSha256 && hash(bodies.rss) === clock.rssSha256,
    'reviewed WordPress publication originals changed');
  const pageHtml = bytes => publicationHtml(bytes.toString('utf8')).replace(/<noscript\b[^>]*>[\s\S]*?<\/noscript\s*>/gi, '');
  const issuer = pageHtml(bodies.issuer), listing = pageHtml(bodies.listing), html = pageHtml(bodies.document);
  const name = norm(claim.symbolName), title = norm(item.title);
  check(name && title && report.symbolCode === claim.symbolCode
    && (!report.symbolName || norm(report.symbolName) === name)
    && [issuer, listing, html].every(page => {
      const firm = plain(wpOne(page, /<title\b[^>]*>([\s\S]*?)<\/title>/gi)).split('|').at(-1).trim();
      return firm === name + '株式会社' || firm === '株式会社' + name;
    }), 'the WordPress issuer title must match the exact owned issuer');
  const quotes = [...issuer.matchAll(/<a\b[^>]*\shref=["']https:\/\/finance\.yahoo\.co\.jp\/quote\/([0-9A-Z]{4})\.T["']/gi)];
  check(quotes.length === 1 && quotes[0][1] === claim.symbolCode
    && intendedAnchors(issuer, locations.issuer, locations.listing).length > 0,
    'issuer IR page must identify the exact security code and link its news archive');
  const rows = [...listing.matchAll(/<li\b[^>]*>[\s\S]*?<\/li>/gi)]
    .filter(row => intendedAnchors(row[0], locations.listing, source.url).length);
  check(rows.length === 1 && intendedAnchors(listing, locations.listing, source.url).length === 1
    && intendedAnchors(rows[0][0], locations.listing, source.url, title).length === 1,
    'one exact issuer news listing and title are required');
  check([...html.matchAll(/<link\b[^>]*\srel=["']canonical["'][^>]*>/gi)].length === 1
    && wpOne(html, /<link\b[^>]*\srel=["']canonical["'][^>]*\shref=["']([^"']+)["'][^>]*>/gi) === source.url
    && plain(wpOne(html, /<h1\b[^>]*>([\s\S]*?)<\/h1>/gi)) === title,
    'WordPress canonical URL or article title differs');
  const rest = uniqueJson(bodies.rest.toString('utf8'), 'WordPress');
  check(rest.id === record.id && rest.type === 'news' && rest.status === 'publish' && record.status === rest.status
    && rest.link === source.url && rest._links?.self?.length === 1 && rest._links.self[0].href === locations.rest
    && typeof rest.title?.rendered === 'string' && plain(rest.title.rendered) === title && norm(record.title) === title
    && rest.content?.protected === false && typeof rest.content.rendered === 'string' && plain(rest.content.rendered)
    && html.split(rest.content.rendered.trim()).length === 2,
    'WordPress public status, identity, REST title or article body differs');
  const published = instant(rest.date_gmt + 'Z'), publicationAt = rest.date + '+09:00';
  check(/^20\d\d-\d\d-\d\dT\d\d:\d\d:\d\d$/.test(rest.date_gmt)
    && /^20\d\d-\d\d-\d\dT\d\d:\d\d:\d\d$/.test(rest.date)
    && record.field === 'date_gmt' && record.value === rest.date_gmt
    && record.localDateField === 'date' && record.localDateValue === rest.date
    && published === instant(publicationAt) && instant(item.publishedAt) === published && published <= cutoff
    && instant(rest.modified_gmt + 'Z') === instant(rest.modified + '+09:00')
    && instant(rest.modified_gmt + 'Z') >= published && instant(rest.modified_gmt + 'Z') <= cutoff
    && clockedLabel(publicationAt, title, source.label),
    'WordPress publication clock, exact label or cutoff differs');
  const publicationDate = rest.date.slice(0, 10);
  check([rows[0][0], html].every(page => plain(wpOne(page, /<time\b[^>]*>([\s\S]*?)<\/time>/gi))
    === publicationDate.replaceAll('-', '.')), 'WordPress listing or article date differs');
  // The feed is corroboration of the release instant, not a modification time.
  const rss = bodies.rss.toString('utf8').replace(/<!--[\s\S]*?-->|<!\[CDATA\[[\s\S]*?\]\]>/g, '');
  const entries = [...rss.matchAll(/<item>([\s\S]*?)<\/item>/g)]
    .filter(match => match[1].includes('<link>' + source.url + '</link>'));
  check(entries.length === 1 && wpOne(entries[0][1], /<link>([^<]+)<\/link>/g) === source.url
    && plain(wpOne(entries[0][1], /<title>([^<]+)<\/title>/g)) === title
    && wpOne(entries[0][1], /<pubDate>([^<]+)<\/pubDate>/g) === clock.rssPubDate
    && new Date(published).toUTCString().replace(/ GMT$/, ' +0000') === clock.rssPubDate,
    'unique matching WordPress RSS item and explicit UTC publication time are required');
  return { publicationAt, publicationDate, title, listedUrl: source.url, recordId: record.id, sourceTimeZone: 'Asia/Tokyo',
    sourcePublishedValue: rest.date_gmt, timeZoneBasis: 'WORDPRESS_REST_GMT_JST_AND_RSS_UTC' };
}

// This issuer uses a static year archive and an independent, dated article
// instead of a time-bearing WordPress feed. Keep this contract origin-specific.
const FUJI = 'https://www.fujicco.co.jp';
const FUJI_NEWS = 'fujicco-static-news-v1';
const FUJI_PROFILE = FUJI + '/corp/company/about.html';
function fujiccoLocator(report, claim, url, label) {
  const rows = report.disclosures.filter(item => item.url === url);
  check(rows.length === 1, 'Fujicco disclosure is missing or duplicated');
  const item = rows[0], day = date(item.publishedAt), year = day.slice(0, 4);
  const title = norm(item.title);
  const detail = /^\/newsrelease\/archive\/detail_[1-9]\d*\.html$/.test(https(url).pathname);
  const listing = FUJI + '/corp/newsrelease/' + (detail ? year : 'ir') + '/';
  const record = { tag: 'div', className: 'p-news__content',
    publicationField: { tag: 'div', className: 'p-news__date' },
    linkField: { tag: 'div', className: 'p-news__article' }, title: item.title, listedUrl: url };
  check(report.symbolCode === '2908' && claim.symbolCode === '2908' && claim.symbolName === 'フジッコ'
    && report.symbolName === claim.symbolName && claim.analysisCutoff === report.analysisCutoff
    && day < new Date(instant(claim.analysisCutoff) + 9 * 3600000).toISOString().slice(0, 10)
    && !item.publicationClockEvidence && !item.documentListing && https(url).origin === FUJI && !url.includes('?')
    && item.publicationSourceUrl === listing && isDeepStrictEqual(item.publicationRecord, record)
    && item.contentReviewed === true && item.publishedAtPrecision === 'date_only' && hex(item.contentSha256)
    && Number.isSafeInteger(item.reviewedPageCount) && item.reviewedPageCount > 0 && item.reviewedPageCount === item.totalPageCount
    && title && !integratedTitle(title) && norm(label) === day + ' ' + title + '(時刻記載なし)'
    && (detail ? item.contentFormat === 'html' && item.totalPageCount === 1 && !item.issuerIdentityProfile
      : /^\/corp\/(?:ir\/)?upload\/[a-zA-Z0-9_-]+\.pdf$/.test(https(url).pathname)
        && isDeepStrictEqual(item.issuerIdentityProfile, { url: FUJI_PROFILE, formalName: 'フジッコ株式会社' })),
  'Fujicco issuer, official locator, prior-day label or complete review differs');
  return { item, detail, title, day, locations: { listing, document: url, ...(!detail ? { profile: FUJI_PROFILE } : {}) } };
}

function verifyFujicco({ report, claim, source, bodies }) {
  const { item, detail, title, day, locations } = fujiccoLocator(report, claim, source.url, source.label);
  check(source.sourceUrl === locations.listing && isDeepStrictEqual(source.locations, locations)
    && source.publicationTimeKnown === false && source.documentSha256 === item.contentSha256
    && source.kind === (detail ? 'issuer-detail' : 'issuer-file') && hash(bodies.document) === item.contentSha256,
  'Fujicco original bytes or source differ');
  const html = raw => {
    const input = new TextDecoder('utf8', { fatal: true }).decode(raw);
    check(!/<base\b|<time\b|\bdatetime\s*=|datePublished|published_time|article:published/i.test(input),
      'Fujicco clock or base requires separate review');
    return publicationHtml(input);
  };
  const one = (body, pattern) => {
    const hits = [...body.matchAll(pattern)];
    check(hits.length === 1, 'Fujicco field missing or ambiguous');
    return hits[0][1];
  };
  const listing = html(bodies.listing), [year, month, d] = day.split('-');
  const pageTitle = page => plain(one(page, /<title\b[^>]*>([\s\S]*?)<\/title>/gi));
  check(pageTitle(listing) === norm((detail ? year + '年' : 'IR') + '｜新着情報｜企業・IR｜フジッコ株式会社'),
    'Fujicco official archive title differs');
  const dateText = year + '年' + Number(month) + '月' + Number(d) + '日';
  const panels = listing.split(/<div class="p-tab__panelArea(?: active)?">/);
  const selected = [];
  // The year page repeats the same item under All and Company. Every
  // anchor to this URL must be accounted for, even on a conflicting row.
  const row = /<div class="p-news__content">\s*<div class="p-news__date">([^<]+)<\/div>\s*<div class="p-news__category u-news-icon">([^<]+)<\/div>\s*<div class="p-news__article">\s*<a href="([^"]+)" target="_blank">([^<]+)<\/a>\s*<\/div>\s*<\/div>/g;
  for (const [index, panel] of panels.entries()) {
    for (const m of panel.matchAll(row)) {
      if (m[3] !== source.url) continue;
      check(plain(m[1]) === dateText && plain(m[2]) === (detail ? '企業情報' : 'IR')
        && plain(m[4]) === title, 'Fujicco official date, category or title differs');
      selected.push(index);
    }
  }
  check(panels.length === (detail ? 6 : 2) && isDeepStrictEqual(selected, detail ? [1, 3] : [1])
    && intendedAnchors(listing, source.sourceUrl, source.url).length === selected.length,
  'Fujicco official rows are incomplete, conflicting or duplicated');
  if (detail) {
    const article = html(bodies.document);
    const heading = one(article, /<div class="d-flex mb-1">\s*<div class="u-text-14 mr-1">([^<]+)<\/div>\s*<div class="p-news__category u-news-icon">お知らせ<\/div>\s*<\/div>\s*<h2 class="p-title-02">/g);
    check(heading === day.replaceAll('-', '.') && pageTitle(article) === norm(title + '｜新着情報｜フジッコ株式会社')
      && one(article, /<meta property="og:url" content="([^"]+)"\s*\/?>/gi) === source.url
      && plain(one(article, /<h2 class="p-title-02">([^<]+)<\/h2>/g)) === title
      && one(article, /<div class="u-text-14 mr-1">([^<]+)<\/div>/g) === day.replaceAll('-', '.')
      && /<h2 class="p-title-02">[^<]+<\/h2>\s*<p>[^<]*\S[^<]*<\/p>/.test(article),
    'Fujicco dated article URL, title, date or body differs');
  } else {
    const profile = publicationHtml(new TextDecoder('utf8', { fatal: true }).decode(bodies.profile));
    const names = [...profile.matchAll(/<tr\b[^>]*>[\s\S]*?<\/tr>/gi)]
      .filter(m => [...m[0].matchAll(/<t[dh]\b[^>]*>([\s\S]*?)<\/t[dh]>/gi)].some(c => plain(c[1]) === '社名'));
    check(intendedAnchors(listing, source.sourceUrl, FUJI_PROFILE).length > 0 && names.length === 1
      && /^<tr>\s*<td class="width01">社名<\/td>\s*<td>フジッコ株式会社<\/td>\s*<\/tr>$/.test(names[0][0])
      && bodies.document.subarray(0, 5).toString() === '%PDF-', 'Fujicco linked company name or PDF differs');
  }
  return { publicationDate: day, publicationTimeKnown: false, title, listedUrl: source.url };
}

// Park24 publishes date-only static HTML. This is deliberately not a generic
// permission for HTML: issuer, URL, archive row and original all stay bound.
const PARK = 'https://www.park24.co.jp';
const PARK_NEWS = 'park24-static-news-v1';
function park24Locator(report, claim, url, label) {
  const rows = report.disclosures.filter(item => item.url === url);
  check(rows.length === 1, 'Park24 disclosure is missing or duplicated');
  const item = rows[0], day = date(item.publishedAt), title = norm(item.title);
  const u = https(url), match = u.pathname.match(/^\/news\/(20\d{2})\/(\d{2})\/(20\d{6})-[1-9]\d*\.html$/);
  const record = { tag: 'li', publicationField: { tag: 'p', className: 'date' },
    title: day.slice(0, 4) + '年' + Number(day.slice(5, 7)) + '月' + Number(day.slice(8)) + '日 お知らせ ' + item.title,
    listedUrl: url };
  check(report.symbolCode === '4666' && claim.symbolCode === '4666' && claim.symbolName === 'パーク２４'
    && report.symbolName === claim.symbolName && claim.analysisCutoff === report.analysisCutoff
    && day < new Date(instant(claim.analysisCutoff) + 9 * 3600000).toISOString().slice(0, 10)
    && u.origin === PARK && !u.search && match && match[1] === day.slice(0, 4)
    && match[2] === day.slice(5, 7) && match[3] === day.replaceAll('-', '')
    && !item.publicationClockEvidence && !item.documentListing && !item.issuerIdentityProfile
    && item.publicationSourceUrl === PARK + '/news/' && isDeepStrictEqual(item.publicationRecord, record)
    && hex(item.publicationSourceSha256) && hex(item.contentSha256)
    && item.contentReviewed === true && item.contentFormat === 'html' && item.publishedAtPrecision === 'date_only'
    && item.reviewedPageCount === 1 && item.totalPageCount === 1
    && title && !integratedTitle(title) && norm(label) === day + ' ' + title + '(時刻記載なし)',
  'Park24 issuer, exact locator, prior-day precision or complete original review differs');
  return { item, detail: true, title, day, locations: { listing: PARK + '/news/', document: url } };
}
function verifyPark24({ report, claim, source, bodies }) {
  const { item, title, day, locations } = park24Locator(report, claim, source.url, source.label);
  check(source.sourceUrl === locations.listing && isDeepStrictEqual(source.locations, locations)
    && source.kind === 'issuer-detail' && source.publicationTimeKnown === false
    && source.documentSha256 === item.contentSha256 && hash(bodies.document) === item.contentSha256
    && hash(bodies.listing) === item.publicationSourceSha256, 'Park24 original or archive bytes differ');
  const html = raw => {
    const value = new TextDecoder('utf8', { fatal: true }).decode(raw);
    check(!/<base\b|<time\b|\bdatetime\s*=|datePublished|published_time|article:published/i.test(value),
      'Park24 clock or base requires separate review');
    return publicationHtml(value);
  };
  const one = (value, pattern) => {
    const matches = [...value.matchAll(pattern)];
    check(matches.length === 1, 'Park24 field missing or ambiguous');
    return matches[0][1];
  };
  const listing = html(bodies.listing), article = html(bodies.document);
  const dayText = day.slice(0, 4) + '年' + Number(day.slice(5, 7)) + '月' + Number(day.slice(8)) + '日';
  check(plain(one(listing, /<title\b[^>]*>([\s\S]*?)<\/title>/gi)) === norm('ニュースリリース｜パーク２４株式会社'),
    'Park24 archive identity differs');
  const rows = [...listing.matchAll(/<li\b[^>]*>[\s\S]*?<\/li>/gi)].filter(m =>
    intendedAnchors(m[0], locations.listing, source.url).length > 0);
  check(rows.length === 1 && intendedAnchors(listing, locations.listing, source.url).length === 1,
    'Park24 official article row must be unique and complete');
  const row = rows[0][0], anchor = one(row, /<a\b[^>]*href="([^"]+)"[^>]*>/gi);
  check(new URL(anchor, locations.listing).href === source.url
    && plain(one(row, /<p class="date">([\s\S]*?)<\/p>/g)) === dayText
    && plain(one(row, /<span class="mod-category_inner">([\s\S]*?)<\/span>/g)) === 'お知らせ'
    && plain(one(row, /<div class="mod-news-list_body">\s*<p>([\s\S]*?)<\/p>\s*<\/div>/g)) === title,
    'Park24 official dated row, category or title differs');
  check(plain(one(article, /<title\b[^>]*>([\s\S]*?)<\/title>/gi)) === norm(title + '｜パーク２４株式会社')
    && plain(one(article, /<h1 class="header_logo"[^>]*>([\s\S]*?)<\/h1>/g)) === norm('パーク２４株式会社')
    && plain(one(article, /<div class="mod-section-title">\s*<h2>([\s\S]*?)<\/h2>\s*<\/div>/g)) === title
    && plain(one(article, /<p class="align-right">([\s\S]*?)<\/p>/g)) === dayText
    && /<p class="align-right">[^<]+<\/p>\s*<p>([\s\S]*?)<\/p>/g.test(article)
    && plain(one(article, /<p class="align-right">[^<]+<\/p>\s*<p>([\s\S]*?)<\/p>/g)).length > 0,
    'Park24 independent article identity, title, date or body differs');
  return { publicationDate: day, publicationTimeKnown: false, title, listedUrl: source.url };
}

function clockedLabel(publication, title, label) {
  const jst = new Date(instant(publication) + 9 * 3600 * 1000).toISOString();
  const prefix = jst.slice(0, 10) + ' ' + norm(title) + '(' + jst.slice(11, 16);
  return norm(label) === prefix + ')' || norm(label) === prefix + ' JST)';
}

// A public-by bound is not a publication timestamp. Only a source-reviewed
// original + independent, complete, earlier capture can use this route. The
// fixed hashes below are review inputs, not values accepted from a report.
// The third-party original and our extraction stay in the private host packet.
const BY_FORMAT = 'issuer-reviewed-public-by-v1';
const BY = Object.freeze({
  symbol: '8029', name: 'ルックホールディングス', title: '月次売上概況（11月度）',
  listing: 'https://www.look-holdings.jp/irinfo/monthly/',
  profile: 'https://www.look-holdings.jp/company/profile.html',
  url: 'https://www.look-holdings.jp/irinfo/monthly/pdf/261210.pdf',
  documentDate: '2026-12-10', acquiredUtcDay: '2026-12-25', lastCutoffJstDay: '2027-01-24',
  label: '2026-12-10付 月次売上概況（11月度）〔12月26日までに公開確認・掲載日不明〕(時刻記載なし)',
  extractId: 'extract_208249537671870f4c8aeb07abfd2138',
  captureSha256: '4e2cb8c1be88933609a8aa268434239e5ba976b1d32cd6ff02130532aa94d4bd',
  extractionSha256: 'c9a6c1caf38ca63dd72716200b7db932f17bc94c2b8d68ed5f0306a5e39e8caa',
  materialSha256: 'bfccd72fc100b672c1c591d180ecc42842983721d6bfe1d3e378b134498c0618',
  pdfSha256: 'e5e88daa31917f720d675c34b269dc742d49ce8d76585b30cc8bce1a9dffe5ae',
  listingSha256: '3f9441bb4548d66bce79ac8712280a7f8c725f08a0384e0aa049bb8e610222a6',
});
const byLocations = Object.freeze({ listing: BY.listing, profile: BY.profile, document: BY.url });
export function requiresVisibleByProof(report, url) {
  return url === BY.url || Array.isArray(report?.disclosures) && report.disclosures.some(d =>
    d?.url === url && Object.hasOwn(d, 'verifiedVisibleBy'));
}

// Pure comparison only. Neither this helper nor a declaration by the author
// can grant admission. Both host files and the live original have separate pins.
export function compareArchivedText({ archived, extracted, acquiredUtcDay, documentDate, cutoff, lastCutoffJstDay }) {
  check(typeof archived === 'string' && typeof extracted === 'string' && archived.trim() && extracted.trim(),
    'a complete archived body and current page text are required');
  const compact = s => s.replace(/\s/gu, '');
  const material = compact(extracted);
  check(material && material === compact(archived.replaceAll('\\*', '*')),
    'the archived text, tables or their order differ from the original');
  const lower = instant(date(acquiredUtcDay) + 'T00:00:00Z'), exclusive = lower + 86400000;
  const jst = ms => new Date(ms + 9 * 3600000).toISOString().slice(0, 10);
  const latestDayJst = jst(exclusive - 1), cutoffMs = instant(cutoff);
  check(date(documentDate) <= jst(lower) && exclusive <= cutoffMs && latestDayJst < jst(cutoffMs)
    && jst(cutoffMs) <= date(lastCutoffJstDay),
    'the complete UTC acquisition day must predate the immutable JST cutoff day within the review window');
  return { acquiredUtcDay, exclusiveUpperBoundUtc: new Date(exclusive).toISOString(),
    latestDayJst, materialSha256: hash(Buffer.from(material)) };
}

function visibleByLocator(report, claim, url, label) {
  const found = report.disclosures?.filter(row => row?.url === url) || [];
  const item = found[0];
  const expected = {
    title: BY.title, url: BY.url, contentReviewed: true, contentSha256: BY.pdfSha256,
    reviewedPageCount: 1, totalPageCount: 1, publicationSourceUrl: BY.listing,
    issuerIdentityProfile: { url: BY.profile, formalName: '株式会社' + BY.name },
    documentDate: BY.documentDate, publicationDateKnown: false, publicationTimeKnown: false,
    verifiedVisibleBy: { format: BY_FORMAT, acquiredUtcDay: BY.acquiredUtcDay,
      exclusiveUpperBoundUtc: '2026-12-26T00:00:00.000Z', latestDayJst: '2026-12-26',
      materialSha256: BY.materialSha256, historicalPdfSha256: null, captureSha256: BY.captureSha256 },
  };
  check(claim?.analysisCutoff && report.analysisCutoff === claim.analysisCutoff && claim.symbolCode === BY.symbol
    && report.symbolCode === BY.symbol && claim.symbolName === BY.name && report.symbolName === BY.name
    && found.length === 1 && url === BY.url && norm(label) === norm(BY.label) && isDeepStrictEqual(item, expected),
    'reviewed availability requires the exact original, issuer, displayed bound, unknown publication and full-page evidence');
  const ir = report.sourceChecks?.filter(row => row.role === 'official_ir' && row.checked === true);
  check(ir?.length === 1 && Array.isArray(ir[0].checkedUrls) && Object.values(byLocations).every(u => ir[0].checkedUrls.includes(u)),
    'the official monthly listing, original and issuer profile must all be checked');
  return item;
}

function verifyVisibleBy({ report, claim, source, bodies, capture, extraction }) {
  const item = visibleByLocator(report, claim, source.url, source.label);
  check(source.kind === 'issuer-file' && source.format === BY_FORMAT && source.sourceUrl === BY.listing
    && source.publicationTimeKnown === false && source.publicationDateKnown === false
    && !['publicationAt', 'publicationDate', 'publishedAt', 'publishedAtPrecision', 'publicationTime'].some(k => Object.hasOwn(source, k))
    && isDeepStrictEqual(source.locations, byLocations) && source.documentSha256 === BY.pdfSha256
    && hash(bodies.document) === BY.pdfSha256 && bodies.document.subarray(0, 5).toString() === '%PDF-'
    && hash(capture) === BY.captureSha256 && hash(extraction) === BY.extractionSha256,
    'the reviewed archive packet, current file or unknown publication precision differs');
  const listing = bodies.listing.toString('utf8');
  verifyIssuerProfileIdentity({ sourceBody: listing, sourceUrl: BY.listing, documentUrl: BY.url,
    profileBody: bodies.profile.toString('utf8'), profileUrl: BY.profile,
    formalName: item.issuerIdentityProfile.formalName, symbolName: claim.symbolName });
  // Fail closed if the library changes (including a new dated row or clock).
  const html = publicationHtml(listing);
  const section = [...html.matchAll(/<section\b[^>]*>([\s\S]*?)<\/section>/gi)]
    .filter(m => /<h2 class="sysHeadline02">2026年度12月期<\/h2>/.test(m[1]));
  const row = section[0]?.[1].match(/<tr\b[^>]*>[\s\S]*?<\/tr>/i)?.[0] || '';
  check(hash(bodies.listing) === BY.listingSha256 && section.length === 1
    && intendedAnchors(html, BY.listing, BY.url).length === 1
    && intendedAnchors(row, BY.listing, BY.url, BY.title + '(139KB)').length === 1,
    'the original monthly row, title, fiscal year or reviewed issuer library differs');
  const archived = JSON.parse(capture.toString('utf8'));
  const r = archived.result;
  check(archived.extract_id === BY.extractId && r?.url === BY.url && !r.final_url
    && r.acquired_at === BY.acquiredUtcDay + 'T00:00:00Z' && typeof r.full_content === 'string',
    'the external acquisition day, full capture or exact URL differs');
  // The provider's publish_date is an estimate, never a source fact.
  const text = extraction.toString('utf8');
  check(/^PAGE 1\r?\n/.test(text) && !/\nPAGE \d/.test(text)
    && text.includes('2026年12月10日') && text.includes('2026年11月期') && text.includes('（11月の概況）'),
    'the dated, complete, reviewed page is missing');
  const compared = compareArchivedText({ archived: r.full_content, extracted: text.replace(/^PAGE 1\r?\n/, ''),
    acquiredUtcDay: BY.acquiredUtcDay, documentDate: item.documentDate, cutoff: claim.analysisCutoff,
    lastCutoffJstDay: BY.lastCutoffJstDay });
  check(Object.entries(compared).every(([key, value]) => item.verifiedVisibleBy[key] === value),
    'the exact page material or conservative public-by bound differs');
  return { publicationDateKnown: false, publicationTimeKnown: false, documentDate: BY.documentDate,
    verifiedVisibleBy: { ...item.verifiedVisibleBy }, extractionSha256: BY.extractionSha256,
    originalTextComparison: 'COMPLETE_PAGE_ALL_TABLES_WHITESPACE_AND_MARKDOWN_ASTERISK_ONLY',
    historicalPdfSha256: null };
}


// The host selects this file by path AND digest. No report field, hostname,
// issuer code or local directory is an authority for admitting a new record.
const DATA_FORMAT = 'host-reviewed-issuer-row-v1';
const PRIOR_FORMAT = 'issuer-reviewed-public-by-v2';
const dataKey = (alert, url) => alert + '\n' + url;
const jstDay = ms => new Date(ms + 9 * 3600000).toISOString().slice(0, 10);
function readReviews(pin, read, claimId) {
  const raw = read(pin.path, pin.sha256, 1024 * 1024);
  const packet = uniqueJson(new TextDecoder('utf-8', { fatal: true }).decode(raw), 'issuer review');
  check(packet.schema === 'CLOUD_OFFICIAL_DISCLOSURE_DATA_V1' && packet.claimId === claimId
    && isDeepStrictEqual(Object.keys(packet).sort(), ['claimId', 'records', 'schema'])
    && hex(claimId) && Array.isArray(packet.records) && packet.records.length && packet.records.length <= 128,
    'the individual review file must belong to this exact Cloud claim');
  const records = new Map();
  for (const row of packet.records) {
    const base = ['alertId','symbolCode','symbolName','analysisCutoff','kind','title','url','pages','listing','profile',
      'formalName','listingSha256','profileSha256','documentSha256'];
    const allowed = [...base, ...(row.feed ? ['feed','feedSha256'] : ['row']),
      ...(row.feed && row.loader ? ['loader','loaderSha256'] : []), row.prior ? 'prior' : 'publishedAt'];
    check(isDeepStrictEqual(Object.keys(row).sort(), allowed.sort()) && (!row.prior
      || isDeepStrictEqual(Object.keys(row.prior).sort(), ['acquiredUtcDay','capture','documentDate','extractId','extraction','periodText'])),
      'unexpected or incomplete issuer review data');
    const key = dataKey(row.alertId, https(row.url).href);
    check(typeof row.alertId === 'string' && row.alertId && !records.has(key),
      'missing or duplicate reviewed issuer record');
    records.set(key, row);
  }
  return records;
}

function reviewLocations(row, report, claim) {
  const locations = { listing: row.listing, profile: row.profile, document: row.url };
  if (row.feed) locations.feed = row.feed;
  if (row.loader) locations.loader = row.loader;
  const urls = Object.values(locations), origin = https(row.listing).origin;
  check(row.alertId === report.alertId && row.analysisCutoff === claim.analysisCutoff
    && row.analysisCutoff === report.analysisCutoff && row.symbolCode === claim.symbolCode
    && row.symbolCode === report.symbolCode && row.symbolName === claim.symbolName && row.symbolName === report.symbolName
    && ['html', 'pdf'].includes(row.kind) && typeof row.title === 'string' && norm(row.title) && !integratedTitle(row.title)
    && !/[\[\]\r\n]/.test(row.title)
    && new Set(urls).size === urls.length && urls.every(url => https(url).origin === origin)
    && !/(?:^|[.])(?:edinet-fsa[.]go[.]jp|irbank[.]net)$/.test(https(row.listing).hostname)
    && Object.keys(locations).every(key => hex(row[key + 'Sha256'])),
    'reviewed identity, cutoff, complete original or exact issuer origin differs');
  // A reviewed row never replaces a failed specialised provider or a frozen legacy proof.
  check(row.url !== BY.url && !supportsIssuerHtml(report, row.url)
    && ![PARK, FUJI, EIR, 'https://www.nissan-shatai.co.jp'].includes(origin)
    && !report.disclosures?.some(d => d?.url === row.url && (d.publicationRecord?.format === 'wordpress_rest'
      || EIR_LOCATORS.has(d.publicationRecord?.format) || d.publicationRecord?.format === 'issuer-xml-article-v1')),
    'retain the existing dedicated issuer verification');
  const ir = report.sourceChecks?.filter(f => f.role === 'official_ir' && f.checked === true);
  check(ir?.length === 1 && Array.isArray(ir[0].checkedUrls) && urls.every(url => ir[0].checkedUrls.includes(url))
    && https(ir[0].url).origin === origin, 'the official IR check must include every reviewed location');
  return locations;
}

const calendarValues = text => [...norm(text).matchAll(/(20\d{2})[年/.-]\s*(\d{1,2})[月/.-]\s*(\d{1,2})日?/gu)]
  .map(m => date(m[1] + '-' + m[2].padStart(2,'0') + '-' + m[3].padStart(2,'0')));
function checkRowTime(text, row, cutoff) {
  const when = row.publishedAt, times = [...norm(text).replaceAll('+09:00', '').matchAll(/(?<!\d)([01]?\d|2[0-3])(?:時|:)([0-5]\d)(?:分|:([0-5]\d))?/gu)];
  const days = [...new Set(calendarValues(text))];
  if (row.prior) {
    check(!Object.hasOwn(row, 'publishedAt') && !days.length && !times.length
      && !/(?:\d{1,2}時|\d{1,2}[月./-]\d{1,2}|令和[元\d]+年|\b20\d{6}\b)/.test(norm(text)),
      'a known date or clock cannot be replaced by a prior capture');
    return;
  }
  const clocked = typeof when === 'string' && when.includes('T');
  const day = clocked ? jstDay(instant(when)) : date(when);
  check(days.length === 1 && days[0] === day, 'reviewed publication day differs or is ambiguous');
  if (clocked) {
    check(/T\d\d:\d\d:\d\d\+09:00$/.test(when) && instant(when) <= cutoff
      && times.length && times.every(m => m[1].padStart(2, '0') + ':' + m[2] + ':' + (m[3] || '00') === when.slice(11,19))
      && !/(?:UTC|GMT|[+-]\d\d:\d\d|\dZ\b)/i.test(norm(text).replaceAll(when, ''))
      && (text.includes(when) || /JST|日本時間/.test(text)), 'preserve the exact official clock and its JST basis');
  } else check(day < jstDay(cutoff) && !times.length && !/\d{1,2}時/.test(text),
    'date-only publication must predate the cutoff JST day and retain every known clock');
}

// A whole official row, never a free-form success flag, executable selector
// or arbitrary regular expression. The original must be the row's only target.
function reviewedListing(row, listing, feed, loader) {
  const html = publicationHtml(listing);
  const target = (block, url) => intendedAnchors(block, row.listing, url).length === 1;
  if (row.feed) {
    check(!row.prior && !/<!DOCTYPE|<!ENTITY/i.test(feed), 'unsupported archive or XML document');
    if (row.loader) {
      const refs = [...noComments(loader).matchAll(/\burl\s*:\s*["']([^"']+)["']\s*(?:\+\s*Math\.random\(\)\s*)?(?=[,}])/g)];
      check(scriptUrls(listing, row.listing).filter(url => url === row.loader).length === 1 && refs.length === 1
        && /\bdataType\s*:\s*["']xml["']/.test(noComments(loader))
        && new URL(refs[0][1].replace(/\?$/, ''), row.listing).href === row.feed,
        'the official page, same-origin loader and exact literal XML reference must agree');
    } else {
      const alternates = [...html.matchAll(/<link\b[^>]*>/gi)].map(m => m[0]).filter(tag =>
        /\brel=["']alternate["']/i.test(tag) && /\btype=["']application\/(?:rss\+|atom\+)?xml["']/i.test(tag)
        && new URL(tag.match(/\bhref=["']([^"']+)["']/i)?.[1] || '', row.listing).href === row.feed);
      check(target(html, row.feed) || alternates.length === 1, 'the official listing must link the reviewed XML feed');
    }
    const xml = feed.replace(/<!--[\s\S]*?-->/g, '');
    const value = (raw, names) => {
      const found = [...raw.matchAll(new RegExp('<(' + names + ')>([\\s\\S]*?)<\\/\\1>', 'g'))];
      check(found.length === 1, 'XML original, title or date is missing or ambiguous');
      const text = found[0][2].replace(/^<!\[CDATA\[([\s\S]*)\]\]>$/, '$1');
      check(!/[<>]/.test(text), 'nested XML fields cannot identify a reviewed original');
      return plain(text);
    };
    const entries = [...xml.matchAll(/<(item|article|entry)(?:\s[^>]*)?>([\s\S]*?)<\/\1>/g)]
      .map(m => m[2]).filter(raw => new URL(value(raw, 'link|path|url'), row.feed).href === row.url);
    check(entries.length === 1 && value(entries[0], /<title>/.test(entries[0]) ? 'title' : 'description') === norm(row.title),
      'one XML entry must identify the exact title and original');
    return value(entries[0], 'date|published|pubDate|publishDate|dc:date');
  }
  const raw = row.row;
  check(typeof raw === 'string' && raw.length > 0 && raw.length <= 32768 && !/<!--|<(?:script|template|style|base)\b/i.test(raw)
    && html.split(raw).length === 2 && target(html, row.url) && target(raw, row.url)
    && (raw.match(/<a\b/gi) || []).length === 1, 'the complete, unique visible issuer row and direct link are required');
  const outer = raw.match(/^<(tr|li|article|div|p|section|dl|a)\b[^>]*>[\s\S]*<\/\1>$/i);
  check(outer && (!row.prior || outer[1].toLowerCase() !== 'a'), 'one whole issuer row is required');
  let depth = 0;
  for (const tag of raw.matchAll(new RegExp('</?' + outer[1] + '\\b[^>]*>', 'gi'))) {
    depth += tag[0][1] === '/' ? -1 : 1;
    check(depth > 0 || (depth === 0 && tag.index + tag[0].length === raw.length), 'multiple issuer rows');
  }
  check(depth === 0, 'unbalanced issuer row');
  if (row.prior) {
    const before = html.slice(0, html.indexOf(raw));
    const surrounding = [...before.matchAll(/<\/?(?:tr|li|dd|article)\b[^>]*>/gi)].at(-1)?.[0];
    check(!surrounding || surrounding.startsWith('</'), 'include the full dated row, not a nested fragment');
  }
  const link = intendedAnchors(raw, row.listing, row.url)[0];
  check(plain(link[2]).replace(/\s*[(（]?(?:PDF[：: ]*)?[\d,.]+\s*[KM]B[)）]?$/i, '').trim() === norm(row.title),
    'the exact reviewed document title is missing');
  const extra = [...raw.matchAll(/\b(?:datetime|data-date|data-time)=["']([^"']+)["']/gi)].map(m => m[1]).join(' ');
  return plain(raw.replace(link[0], ' ')) + ' ' + extra;
}

function priorPublication(row, item, label, capture, extraction, cutoff) {
  const p = row.prior, archived = uniqueJson(new TextDecoder('utf-8',{fatal:true}).decode(capture), 'public capture');
  const r = archived.result, pages = new TextDecoder('utf-8',{fatal:true}).decode(extraction).split(/^PAGE (\d+)\r?\n/gm);
  check(row.kind === 'pdf' && /^extract_[0-9a-f]{32}$/.test(p.extractId)
    && archived.extract_id === p.extractId && r?.url === row.url && !r.final_url
    && r.acquired_at === date(p.acquiredUtcDay) + 'T00:00:00Z' && pages[0] === ''
    && pages.length === 1 + 2 * row.pages && pages.slice(1).every((part, i) =>
      i % 2 ? Boolean(part.trim()) : part === String(1 + i / 2)), 'independent acquisition, exact URL or full page count differs');
  const text = pages.filter((_, i) => i && i % 2 === 0).join('\n');
  check(calendarValues(text).includes(date(p.documentDate)) && typeof p.periodText === 'string'
    && p.periodText.trim().length >= 3 && text.includes(p.periodText), 'the PDF document date or the reviewed period is missing');
  const compared = compareArchivedText({ archived: r.full_content, extracted: text, acquiredUtcDay: p.acquiredUtcDay,
    documentDate: p.documentDate, cutoff, lastCutoffJstDay: jstDay(instant(cutoff)) });
  const verifiedVisibleBy = { format: PRIOR_FORMAT, ...compared, historicalPdfSha256: null, captureSha256: p.capture.sha256 };
  const expected = { title: row.title, url: row.url, contentReviewed: true, contentSha256: row.documentSha256,
    reviewedPageCount: row.pages, totalPageCount: row.pages, publicationSourceUrl: row.listing,
    issuerIdentityProfile: { url: row.profile, formalName: row.formalName }, documentDate: p.documentDate,
    publicationDateKnown: false, publicationTimeKnown: false, verifiedVisibleBy };
  check(isDeepStrictEqual(item, expected) && label === p.documentDate + '付 ' + row.title +
    '〔' + compared.latestDayJst + 'までに公開確認・掲載日不明〕(時刻記載なし)',
    'retain the exact original, public-by bound, all pages and unknown publication precision');
  return { publicationDateKnown: false, publicationTimeKnown: false, documentDate: p.documentDate,
    verifiedVisibleBy, extractionSha256: p.extraction.sha256, historicalPdfSha256: null };
}

function verifyReviewedData({ row, report, claim, source, bodies, capture, extraction }) {
  const locations = reviewLocations(row, report, claim);
  check(isDeepStrictEqual(source.locations, locations) && source.url === row.url && source.sourceUrl === row.listing
    && source.documentSha256 === row.documentSha256 && source.kind === (row.kind === 'html' ? 'issuer-detail' : 'issuer-file')
    && Object.keys(locations).every(k => hash(bodies[k]) === row[k + 'Sha256']),
    'host-reviewed listing, profile, feed or original bytes differ');
  const selected = report.disclosures?.filter(d => d.url === row.url), item = selected?.[0];
  check(selected?.length === 1 && item.title === row.title && item.contentSha256 === row.documentSha256
    && item.contentReviewed === true && Number.isSafeInteger(row.pages) && row.pages > 0
    && item.totalPageCount === row.pages && item.reviewedPageCount === row.pages
    && item.publicationSourceUrl === (row.feed || row.listing)
    && isDeepStrictEqual(item.issuerIdentityProfile, { url: row.profile, formalName: row.formalName }),
    'the complete disclosure, page count or linked profile differs');
  const text = key => new TextDecoder('utf-8', { fatal: true }).decode(bodies[key]);
  const listing = text('listing');
  check(!/<base\b/i.test(publicationHtml(listing)), 'a base override cannot establish the reviewed target');
  verifyIssuerProfileIdentity({ sourceBody: listing, sourceUrl: row.listing, documentUrl: row.url,
    profileBody: text('profile'), profileUrl: row.profile, formalName: row.formalName, symbolName: claim.symbolName, reviewedLabels: true });
  const when = reviewedListing(row, listing, row.feed && text('feed'), row.loader && text('loader')), cutoff = instant(claim.analysisCutoff);
  checkRowTime(when, row, cutoff);
  if (row.kind === 'pdf') {
    check(bodies.document.subarray(0, 5).toString() === '%PDF-' && (!item.contentFormat || item.contentFormat === 'pdf'),
      'reviewed original is not the exact PDF');
  } else {
    const html = publicationHtml(text('document'));
    const articles = [...html.matchAll(/<(article|main)\b[^>]*>([\s\S]*?)<\/\1>/gi)];
    const article = articles[0]?.[2] || '', headers = [...article.matchAll(/<h[12]\b[^>]*>([\s\S]*?)<\/h[12]>/gi)];
    check(!row.prior && item.contentFormat === 'html' && row.pages === 1 && articles.length === 1
      && headers.filter(h => plain(h[1]) === norm(row.title)).length === 1
      && plain(article.replace(/<h[12]\b[^>]*>[\s\S]*?<\/h[12]>/gi, '').replace(/<time\b[^>]*>[\s\S]*?<\/time>/gi, '')).length >= 20,
      'the official HTML original must contain one complete article, exact title and actual body');
    const dates = [...article.matchAll(/<time\b([^>]*)>([\s\S]*?)<\/time>/gi)];
    check(dates.length === 1, 'the exact publication time of the original HTML is missing or ambiguous');
    checkRowTime(plain(dates[0][2]) + ' ' + (dates[0][1].match(/\bdatetime=["']([^"']+)["']/i)?.[1] || ''), row, cutoff);
  }
  const common = { reviewSha256: source.review.sha256, listingSha256: row.listingSha256, profileSha256: row.profileSha256,
    ...(row.feed ? { feedSha256: row.feedSha256 } : {}), ...(row.loader ? { loaderSha256: row.loaderSha256 } : {}) };
  if (row.prior) return { ...common, ...priorPublication(row, item, source.label, capture, extraction, claim.analysisCutoff) };
  const clock = row.publishedAt.includes('T');
  check(!requiresVisibleByProof(report, source.url) && item.publishedAt === row.publishedAt
    && item.publicationDateKnown !== false && (clock
      ? item.publishedAtPrecision !== 'date_only' && item.publicationTimeKnown !== false && clockedLabel(row.publishedAt, row.title, source.label)
      : item.publishedAtPrecision === 'date_only' && !item.publicationClockEvidence && !item.publicationTimeKnown
        && norm(source.label) === row.publishedAt + ' ' + norm(row.title) + '(時刻記載なし)'),
    'the reviewed publication precision, time, source or exact displayed label differs');
  return { ...common, publicationDate: row.publishedAt.slice(0, 10), publicationTimeKnown: clock,
    ...(clock ? { publicationAt: row.publishedAt } : {}) };
}


export function loadIssuerDateEvidence({ file, sha256, privateWorkspace, reports, state, allowCloudReview = false, now = () => Date.now() }) {
  check(hex(sha256) && path.isAbsolute(privateWorkspace), 'host path/SHA and private workspace are required');
  const workspace = fs.realpathSync(privateWorkspace), artifacts = new Map();
  const read = (file, expected, maximum) => {
    check(hex(expected), 'every original must have an exact SHA256');
    const raw = bytes(file, maximum, workspace);
    check(hash(raw) === expected, 'original bytes differ from the host-reviewed SHA256');
    artifacts.set(file, { sha256: expected, maximum });
    return raw;
  };
  const raw = read(file, sha256, 1024 * 1024), proof = uniqueJson(raw.toString('utf8').replace(/^\uFEFF/, ''), 'host proof');
  check(proof.schema === 'PREMIUM_INDIVIDUAL_ISSUER_DATE_EVIDENCE_V1' && proof.synthetic === false
    && proof.platform_signature_claimed === false && typeof proof.claimId === 'string' && proof.claimId,
    'unsupported host evidence/provenance');
  const recordedAt = instant(proof.recordedAt);
  const assertAge = () => check(now() >= recordedAt && now() - recordedAt <= MAX_AGE, 'host review is future-dated or older than one day');
  assertAge();
  check(Array.isArray(reports) && reports.length && Array.isArray(proof.alerts) && proof.alerts.length,
    'an exact owned batch is required');
  const owned = new Map(reports.map(report => [report.alertId, report])), documents = new Map(), originals = [], seen = new Set();
  const freshlyVerified = new Set();
  const verifiedDetails = new Map(), staticNews = new Map(), reviewedFiles = new Map();
  check(owned.size === reports.length, 'duplicate report identity');
  for (const alert of proof.alerts) {
    const report = owned.get(alert.alertId), claim = state?.claims?.[alert.alertId];
    check(report && claim?.claimId === proof.claimId && !state.posted?.[alert.alertId] && !seen.has(alert.alertId)
      && /^[0-9A-Z]{4}$/.test(alert.symbolCode) && report.symbolCode === alert.symbolCode && claim.symbolCode === alert.symbolCode
      && (claim.analysisCutoff ? report.analysisCutoff === claim.analysisCutoff && alert.analysisCutoff === claim.analysisCutoff
        : alert.analysisCutoff === proof.recordedAt),
      'claim, alert, issuer or immutable analysis cutoff differs');
    const cutoff = instant(alert.analysisCutoff);
    check(cutoff <= now() && (!claim.claimedAt || instant(claim.claimedAt) <= cutoff), 'analysis cutoff is future-dated or predates ownership');
    const cutoffDay = new Date(cutoff + 9 * 3600 * 1000).toISOString().slice(0, 10);
    seen.add(alert.alertId);
    check(Array.isArray(alert.sources) && alert.sources.length > 0 && alert.sources.length <= 64, 'bounded individual sources are required');
    const rendered = report.fields?.find(f => f.name === '開示リンク')?.value || '';
    const labels = [...String(rendered).matchAll(/\[([^\]\n]+)\]\((https:\/\/[^)]+)\)/g)];
    for (const source of alert.sources) {
      // The reviewed Koike CMS has a meaningful exact fragment in its retained
      // link. Its dedicated locator validates that fixed route and GETs the
      // fragment-free canonical; all general evidence keeps the strict parser.
      const url = source.format === ISSUER_HTML_FORMAT ? new URL(source.url) : https(source.url);
      const origin = https(source.sourceUrl);
      if (source.format === DATA_FORMAT) {
        check(allowCloudReview === true && claim.analysisCutoff, 'individual review data requires the owned Cloud HTML-only dry-run');
        const key = dataKey(alert.alertId, source.url);
        const reviewKey = JSON.stringify([source.review.path, source.review.sha256]);
        if (!reviewedFiles.has(reviewKey)) reviewedFiles.set(reviewKey, readReviews(source.review, read, proof.claimId));
        const row = reviewedFiles.get(reviewKey).get(key);
        check(row && !documents.has(key) && labels.filter(m => m[2] === source.url).length === 1
          && labels.some(m => m[2] === source.url && m[1] === source.label)
          && !report.fields.some(f => f.name === 'Sources' && String(f.value).includes(source.url)),
          'outside review, duplicated link or incorrect displayed label');
        const locations = reviewLocations(row, report, claim);
        const bodies = Object.fromEntries(Object.keys(locations).map(k => [k, read(source.files[k].path,
          source.files[k].sha256, k === 'document' ? 16 * 1024 * 1024 : WP_LIMIT)]));
        const readPrior = file => read(file.path, file.sha256, WP_LIMIT);
        const capture = row.prior && readPrior(row.prior.capture);
        const extraction = row.prior && readPrior(row.prior.extraction);
        const publication = verifyReviewedData({ row, report, claim, source, bodies, capture, extraction });
        documents.set(key, { alertId: alert.alertId, symbolCode: alert.symbolCode, analysisCutoff: alert.analysisCutoff,
          cutoffSource: 'IMMUTABLE_CLAIM', url: source.url, label: source.label,
          documentSha256: row.documentSha256, publication, integratedOriginal: false,
          ...(row.prior ? { symbolName: claim.symbolName,
            disclosure: structuredClone(report.disclosures.find(d => d.url === source.url)) } : {}),
          verificationMethod: 'HOST_REVIEWED_ISSUER_DATA' });
        staticNews.set(key, { item: structuredClone(report.disclosures.find(d => d.url === source.url)),
          detail: row.kind === 'html', name: claim.symbolName });
        originals.push({ source, alert, row, capture, extraction });
        continue;
      }
      if (source.format === BY_FORMAT || requiresVisibleByProof(report, source.url)) {
        const key = alert.alertId + '\n' + source.url;
        const item = visibleByLocator(report, claim, source.url, source.label);
        check(!documents.has(key) && labels.filter(m => m[2] === source.url).length === 1
          && labels.some(m => m[2] === source.url && norm(m[1]) === norm(source.label))
          && !report.fields.some(f => f.name === 'Sources' && String(f.value).includes(source.url)),
          'the reviewed public-by original must be a unique, exactly labeled direct disclosure');
        const bodies = Object.fromEntries(Object.keys(byLocations).map(k =>
          [k, read(source.files[k].path, source.files[k].sha256, k === 'document' ? 16 * 1024 * 1024 : 4 * 1024 * 1024)]));
        const capture = read(source.capturePath, BY.captureSha256, 1024 * 1024);
        const extraction = read(source.extractionPath, BY.extractionSha256, 1024 * 1024);
        const publication = verifyVisibleBy({ report, claim, source, bodies, capture, extraction });
        documents.set(key, { alertId: alert.alertId, symbolCode: alert.symbolCode, analysisCutoff: alert.analysisCutoff,
          cutoffSource: 'IMMUTABLE_CLAIM', url: source.url, label: norm(source.label),
          documentSha256: source.documentSha256, publication, integratedOriginal: false,
          verificationMethod: 'HOST_REVIEWED_COMPLETE_PRIOR_PUBLIC_CAPTURE' });
        staticNews.set(key, { item: structuredClone(item), detail: false, name: claim.symbolName });
        originals.push({ source, alert, capture, extraction });
        continue;
      }
      if (source.format === ISSUER_HTML_FORMAT) {
        const key = alert.alertId + '\n' + source.url;
        const { item, locations } = issuerHtmlLocator(report, claim, source.url, source.label);
        check(!documents.has(key) && labels.filter(m => m[2] === source.url).length === 1
          && labels.some(m => m[2] === source.url && norm(m[1]) === norm(source.label))
          && !report.fields.some(f => f.name === 'Sources' && String(f.value).includes(source.url)),
          'reviewed HTML original must be unique, exactly labeled and used as a direct original');
        const bodies = Object.fromEntries(Object.keys(locations).map(k =>
          [k, read(source.files[k].path, source.files[k].sha256, 16 * 1024 * 1024)]));
        const publication = verifyIssuerHtml({ report, claim, source, bodies, cutoff });
        check(publication.materialSha256 === source.materialSha256,
          'reviewed HTML article material differs from the host acquisition');
        documents.set(key, { alertId: alert.alertId, symbolCode: alert.symbolCode, analysisCutoff: alert.analysisCutoff,
          cutoffSource: 'IMMUTABLE_CLAIM', url: source.url, label: norm(source.label),
          documentSha256: source.documentSha256, publication, integratedOriginal: false,
          verificationMethod: 'HOST_INDEPENDENT_REVIEWED_ISSUER_HTML' });
        staticNews.set(key, { item: structuredClone(item), detail: true, name: claim.symbolName });
        originals.push({ source, alert });
        continue;
      }
      if (source.format === FUJI_NEWS || source.format === PARK_NEWS) {
        const key = alert.alertId + '\n' + source.url;
        const park = source.format === PARK_NEWS;
        const { item, detail, locations } = (park ? park24Locator : fujiccoLocator)(report, claim, source.url, source.label);
        check(!documents.has(key) && labels.filter(m => m[2] === source.url).length === 1
          && labels.some(m => m[2] === source.url && norm(m[1]) === norm(source.label))
          && !report.fields.some(f => f.name === 'Sources' && String(f.value).includes(source.url)),
          'Fujicco original must be unique, exactly labeled and used only as a disclosure');
        const bodies = Object.fromEntries(Object.keys(locations).map(k =>
          [k, read(source.files[k].path, source.files[k].sha256, k === 'document' ? 16 * 1024 * 1024 : WP_LIMIT)]));
        const publication = (park ? verifyPark24 : verifyFujicco)({ report, claim, source, bodies });
        documents.set(key, { alertId: alert.alertId, symbolCode: alert.symbolCode, analysisCutoff: alert.analysisCutoff,
          cutoffSource: 'IMMUTABLE_CLAIM', url: source.url, label: norm(source.label), documentSha256: source.documentSha256,
          publication, integratedOriginal: false, verificationMethod: park ? 'HOST_INDEPENDENT_PARK24_DATED_ORIGINAL' : 'HOST_INDEPENDENT_FUJICCO_DATED_ORIGINAL' });
        staticNews.set(key, { item: structuredClone(item), detail, name: claim.symbolName });
        originals.push({ source, alert });
        continue;
      }
      if (source.format === WP_NEWS) {
        const key = alert.alertId + '\n' + source.url;
        const { item, locations } = wpNewsLocator(report, source.url);
        check(!documents.has(key) && source.kind === 'issuer-detail' && source.publicationTimeKnown === true
          && labels.filter(m => m[2] === source.url).length === 1
          && labels.some(m => m[2] === source.url && norm(m[1]) === norm(source.label))
          && !report.fields.some(field => field.name === 'Sources' && String(field.value).includes(source.url)),
          'WordPress detail must be unique, exactly labeled and used only as a direct original');
        const bodies = Object.fromEntries(Object.keys(locations).map(key =>
          [key, read(source.files[key].path, source.files[key].sha256, WP_LIMIT)]));
        const publication = verifyWpNews({ report, claim, source, bodies, cutoff });
        documents.set(key, { alertId: alert.alertId, symbolCode: alert.symbolCode, analysisCutoff: alert.analysisCutoff,
          cutoffSource: claim.analysisCutoff ? 'IMMUTABLE_CLAIM' : 'HOST_RESOLUTION_OBSERVATION',
          url: source.url, label: norm(source.label), documentSha256: source.documentSha256, publication,
          integratedOriginal: false, verificationMethod: 'HOST_INDEPENDENT_WORDPRESS_REST_RSS_AND_HTML' });
        verifiedDetails.set(key, { item: structuredClone(item), name: norm(claim.symbolName) });
        originals.push({ source, alert });
        continue;
      }
      const clocked = source.format === 'irpocket-release-jst-v1';
      const eir = source.format === EIR_FORMAT;
      const xml = source.record?.format === 'issuer-xml-article-v1';
      if (origin.origin === EIR && /\/announcement\/announcement_\d+\.js$/.test(origin.pathname)) {
        check(eir, 'EIR JSONP must use the verified annual adapter');
      }
      check(source.kind === 'issuer-file' && (clocked ? source.publicationTimeKnown === true
        : (eir || source.format === 'issuer-ir-record-v1') && source.publicationTimeKnown === false)
        && source.readComplete === true && Number.isSafeInteger(source.pagesRead) && source.pagesRead > 0
        && source.pagesRead === source.totalPages && typeof source.issuerIdentityMarker === 'string' && source.issuerIdentityMarker.trim(),
        'individual issuer original must be fully reviewed with its actual publication precision');
      const publicationDate = date(source.publicationDate);
      check(labels.some(m => m[2] === source.url && norm(m[1]) === norm(source.label)), 'individual label or URL differs');
      const metadata = report.disclosures?.filter(item => item.url === source.url) || [];
      check(metadata.length === 1 && metadata[0].contentReviewed === true, 'reviewed individual disclosure differs');
      if (clocked) {
        const published = instant(source.publicationAt);
        check(source.sourceTimeZone === 'Asia/Tokyo' && source.issuerIdentityMarker === norm(claim.symbolName)
          && integratedTitle(metadata[0].title) && metadata[0].publishedAtPrecision !== 'date_only'
          && instant(metadata[0].publishedAt) === published && metadata[0].contentSha256 === source.documentSha256
          && metadata[0].reviewedPageCount === source.totalPages && metadata[0].totalPageCount === source.totalPages && published <= cutoff
          && cutoff - published <= 45 * 86400000 && clockedLabel(source.publicationAt, metadata[0].title, source.label),
          'current integrated original clock, title, read pages, hash or cutoff differs');
      } else {
        check(publicationDate < cutoffDay && norm(source.label).startsWith(publicationDate + ' ')
          && /^20\d{2}-\d{2}-\d{2} .+\(時刻記載なし\)$/.test(norm(source.label))
          && metadata[0].publishedAt === publicationDate && metadata[0].publishedAtPrecision === 'date_only',
          'date-only metadata or exact prior-day label differs');
      }
      const body = read(source.sourcePath, source.sourceSha256, 4 * 1024 * 1024).toString('utf8');
      if (eir) {
        const disclosure = metadata[0];
        check(!source.issuerIdentityProfile && !source.documentListing && !source.publicationAt
          && source.issuerIdentityMarker === norm(claim.symbolName) && source.issuerUrl === eirIssuer(report, disclosure)
          && labels.filter(m => m[2] === source.url).length === 1,
          'EIR reviewed issuer or label differs');
        verifyEirChain(source, alert.symbolCode, claim.symbolName,
          read(source.issuerPath, source.issuerSha256, 4 * 1024 * 1024),
          read(source.loaderPath, source.loaderSha256, 1024 * 1024),
          read(source.configPath, source.configSha256, 1024 * 1024));
      } else if (xml) {
        check(!clocked && !source.issuerIdentityProfile && !source.documentListing
          && source.issuerIdentityMarker === norm(claim.symbolName), 'XML issuer precision/identity differs');
        check(norm(source.record.title) === norm(metadata[0].title)
          && norm(source.label) === publicationDate + ' ' + norm(metadata[0].title) + '(時刻記載なし)',
          'XML original title and displayed label must match the exact reviewed record');
        verifyIssuerXmlChain({ issuerHtml: read(source.issuerPath, source.issuerSha256, 4 * 1024 * 1024).toString('utf8'),
          issuerUrl: source.issuerUrl, loaderBody: read(source.loaderPath, source.loaderSha256, 1024 * 1024).toString('utf8'),
          loaderUrl: source.loaderUrl, sourceUrl: source.sourceUrl, symbolCode: alert.symbolCode, symbolName: claim.symbolName });
      } else if (source.issuerIdentityProfile) {
        const profile = source.issuerIdentityProfile;
        check(!clocked && source.issuerIdentityMarker === norm(claim.symbolName),
          'linked profile must preserve the owned date-only issuer identity');
        verifyIssuerProfileIdentity({ sourceBody: body, sourceUrl: source.sourceUrl, documentUrl: source.url,
          profileBody: read(profile.sourcePath, profile.sourceSha256, 4 * 1024 * 1024).toString('utf8'),
          profileUrl: profile.url, formalName: profile.formalName, symbolName: claim.symbolName });
      } else check(body.includes(source.issuerIdentityMarker), 'official issuer identity marker is missing');
      if (clocked) check(https(source.issuerUrl).origin === url.origin,
        'the integrated PDF must remain on its linked official issuer origin');
      if (clocked) verifyIrpocketIssuerChain({
        issuerHtml: read(source.issuerPath, source.issuerSha256, 4 * 1024 * 1024).toString('utf8'), issuerUrl: source.issuerUrl,
        loaderBody: read(source.loaderPath, source.loaderSha256, 1024 * 1024).toString('utf8'), loaderUrl: source.loaderUrl,
        configBody: read(source.configPath, source.configSha256, 1024 * 1024).toString('utf8'), configUrl: source.configUrl,
        feedUrl: source.sourceUrl, symbolCode: alert.symbolCode, symbolName: claim.symbolName,
      });
      const publication = clocked ? individualIrpocketPublication(body, source.sourceUrl, source.record, source.url, metadata[0].title)
        : eir ? eirAnnualPublication(body, source, alert.symbolCode, metadata[0])
        : xml ? individualIssuerXmlPublication(body, source.sourceUrl, source.record)
        : individualIssuerPublication(body, source.sourceUrl, source.record);
      check(publication.publicationDate === publicationDate, 'official publication day differs');
      if (clocked) check(instant(publication.publicationAt) === instant(source.publicationAt), 'official publication clock differs');
      if (publication.listedUrl !== source.url) {
        const listing = source.documentListing;
        check(listing && https(publication.listedUrl).origin === origin.origin && listing.sourceUrl === publication.listedUrl,
          'individual row must link the exact reviewed document listing');
        libraryAnchor(read(listing.sourcePath, listing.sourceSha256, 4 * 1024 * 1024).toString('utf8'), listing, url.href);
      }
      const original = read(source.documentPath, source.documentSha256, 16 * 1024 * 1024);
      check(original.subarray(0, 5).toString() === '%PDF-', 'individual source is not original PDF bytes');
      const key = alert.alertId + '\n' + source.url;
      check(!documents.has(key), 'duplicate individual source');
      const dateOnlyIntegrated = !clocked && integratedTitle(metadata[0].title)
        && origin.origin === url.origin
        && metadata[0].contentSha256 === source.documentSha256
        && metadata[0].reviewedPageCount === source.totalPages
        && metadata[0].totalPageCount === source.totalPages
        && norm(source.label) === publicationDate + ' ' + norm(metadata[0].title) + '(時刻記載なし)'
        && norm(source.documentListing?.title || source.record.title).replace(/^[▶►▸]+\s*/u, '') === norm(metadata[0].title)
        && publicationDate >= new Date(cutoff + 9 * 3600000 - 45 * 86400000).toISOString().slice(0, 10);
      documents.set(key, { alertId: alert.alertId, symbolCode: alert.symbolCode, analysisCutoff: alert.analysisCutoff,
        cutoffSource: claim.analysisCutoff ? 'IMMUTABLE_CLAIM' : 'HOST_RESOLUTION_OBSERVATION',
        url: source.url, label: norm(source.label), documentSha256: source.documentSha256, publication,
        integratedOriginal: clocked || dateOnlyIntegrated,
        verificationMethod: source.verificationMethod || 'EXPLICIT_HOST_INDIVIDUAL_ORIGINAL_REVIEW',
        contentReviewBasis: source.contentReviewBasis || 'EXPLICIT_HOST_REVIEW_PACKET' });
      originals.push({ source, alert, reviewedRecordHash: publication.recordSha256 });
    }
  }
  const assertUnchanged = () => {
    assertAge();
    for (const [file, item] of artifacts) check(hash(bytes(file, item.maximum, workspace)) === item.sha256, 'reviewed evidence changed during validation');
  };
  const evidence = Object.freeze({ schema: proof.schema, path: path.resolve(file), sha256, claimId: proof.claimId, documents: [...documents.values()] });
  const freshObservations = [];
  function permitsStaticNews(report, key, label, url) {
    const item = documents.get(key);
    return freshlyVerified.has(key) && item.symbolCode === report.symbolCode
      && report.symbolName === staticNews.get(key).name && item.analysisCutoff === report.analysisCutoff
      && norm(item.label) === norm(label)
      && isDeepStrictEqual(report.disclosures?.filter(row => row.url === url), [staticNews.get(key).item]);
  }
  return { fingerprint: evidence, assertUnchanged, freshObservations,
    async reverify({ fetchImpl = fetch, cache = new Map() } = {}) {
      assertUnchanged();
      freshlyVerified.clear();
      const failures = [];
      for (const { source, alert, reviewedRecordHash, row, capture, extraction } of originals) {
        try {
          if (source.format === DATA_FORMAT) {
            const bodies = {};
            for (const [key, location] of Object.entries(source.locations)) {
              bodies[key] = await freshOriginal(location, key === 'document' ? 16 * 1024 * 1024 : WP_LIMIT, fetchImpl, cache);
            }
            const publication = verifyReviewedData({ row, report: owned.get(alert.alertId), claim: state.claims[alert.alertId],
              source, bodies, capture, extraction });
            freshlyVerified.add(dataKey(alert.alertId, source.url));
            freshObservations.push({ alertId: alert.alertId, url: source.url, sourceUrl: source.sourceUrl,
              observedAt: new Date(now()).toISOString(), publication, documentSha256: hash(bodies.document),
              sourceHtmlSha256: hash(bodies.listing), issuerProfileSha256: hash(bodies.profile),
              verificationMethod: 'FRESH_REVIEWED_ISSUER_DATA' });
            continue;
          }
          if (source.format === BY_FORMAT) {
            const bodies = {};
            for (const [key, location] of Object.entries(byLocations)) {
              bodies[key] = await freshOriginal(location, key === 'document' ? 16 * 1024 * 1024 : 4 * 1024 * 1024, fetchImpl, cache);
            }
            const publication = verifyVisibleBy({ report: owned.get(alert.alertId), claim: state.claims[alert.alertId],
              source, bodies, capture, extraction });
            freshlyVerified.add(alert.alertId + '\n' + source.url);
            freshObservations.push({ alertId: alert.alertId, url: source.url, sourceUrl: source.sourceUrl,
              observedAt: new Date(now()).toISOString(), ...publication, documentSha256: hash(bodies.document),
              sourceHtmlSha256: hash(bodies.listing), issuerProfileSha256: hash(bodies.profile),
              verificationMethod: 'FRESH_CURRENT_PDF_AND_REVIEWED_PRIOR_PUBLIC_CAPTURE' });
            continue;
          }
          if (source.format === ISSUER_HTML_FORMAT) {
            const bodies = {};
            for (const [key, location] of Object.entries(source.locations)) {
              bodies[key] = await freshOriginal(location, 16 * 1024 * 1024, fetchImpl, cache);
            }
            const publication = verifyIssuerHtml({ report: owned.get(alert.alertId), claim: state.claims[alert.alertId],
              source, bodies, cutoff: instant(alert.analysisCutoff), expectedMaterialSha256: source.materialSha256 });
            freshlyVerified.add(alert.alertId + '\n' + source.url);
            freshObservations.push({ alertId: alert.alertId, url: source.url, sourceUrl: source.sourceUrl,
              observedAt: new Date(now()).toISOString(), ...publication,
              reviewedDocumentSha256: source.documentSha256, documentSha256: hash(bodies.document),
              sourceHtmlSha256: hash(bodies.listing || bodies.rest || bodies.document),
              verificationMethod: 'FRESH_REVIEWED_ISSUER_HTML_AND_EXACT_ARTICLE_MATERIAL' });
            continue;
          }
          if (source.format === FUJI_NEWS || source.format === PARK_NEWS) {
            const bodies = {};
            for (const [key, location] of Object.entries(source.locations)) {
              bodies[key] = await freshOriginal(location, key === 'document' ? 16 * 1024 * 1024 : WP_LIMIT, fetchImpl, cache);
            }
            const publication = (source.format === PARK_NEWS ? verifyPark24 : verifyFujicco)({ report: owned.get(alert.alertId), claim: state.claims[alert.alertId], source, bodies });
            freshlyVerified.add(alert.alertId + '\n' + source.url);
            freshObservations.push({ alertId: alert.alertId, url: source.url, sourceUrl: source.sourceUrl,
              observedAt: new Date(now()).toISOString(), ...publication, documentSha256: hash(bodies.document),
              sourceHtmlSha256: hash(bodies.listing), ...(bodies.profile ? { issuerProfileSha256: hash(bodies.profile) } : {}),
              verificationMethod: 'FRESH_ISSUER_ROW_ANCHOR_AND_ORIGINAL_HASH' });
            continue;
          }
          if (source.format === WP_NEWS) {
            const bodies = {};
            for (const [key, location] of Object.entries(source.locations)) {
              bodies[key] = await freshOriginal(location, WP_LIMIT, fetchImpl, cache);
            }
            const publication = verifyWpNews({ report: owned.get(alert.alertId), claim: state.claims[alert.alertId],
              source, bodies, cutoff: instant(alert.analysisCutoff) });
            freshlyVerified.add(alert.alertId + '\n' + source.url);
            freshObservations.push({ alertId: alert.alertId, url: source.url, sourceUrl: source.sourceUrl,
              observedAt: new Date(now()).toISOString(), ...publication, documentSha256: hash(bodies.document),
              sourceHtmlSha256: hash(bodies.listing), issuerSha256: hash(bodies.issuer),
              restResponseSha256: hash(bodies.rest), rssSha256: hash(bodies.rss),
              verificationMethod: 'FRESH_ISSUER_ROW_ANCHOR_AND_ORIGINAL_HASH' });
            continue;
          }
          const body = (await freshOriginal(source.sourceUrl, 4 * 1024 * 1024, fetchImpl, cache)).toString('utf8');
          const clocked = source.format === 'irpocket-release-jst-v1';
          const eir = source.format === EIR_FORMAT;
      const xml = source.record?.format === 'issuer-xml-article-v1';
          let chainObservation = null;
          let profileObservation = null;
          if (eir) {
            chainObservation = verifyEirChain(source, alert.symbolCode, state.claims[alert.alertId].symbolName,
              await freshOriginal(source.issuerUrl, 4 * 1024 * 1024, fetchImpl, cache),
              await freshOriginal(source.loaderUrl, 1024 * 1024, fetchImpl, cache),
              await freshOriginal(source.configUrl, 1024 * 1024, fetchImpl, cache));
          } else if (xml) {
            const issuer = await freshOriginal(source.issuerUrl, 4 * 1024 * 1024, fetchImpl, cache);
            const loader = await freshOriginal(source.loaderUrl, 1024 * 1024, fetchImpl, cache);
            verifyIssuerXmlChain({ issuerHtml: issuer.toString('utf8'), issuerUrl: source.issuerUrl,
              loaderBody: loader.toString('utf8'), loaderUrl: source.loaderUrl, sourceUrl: source.sourceUrl,
              symbolCode: alert.symbolCode, symbolName: state.claims[alert.alertId].symbolName });
            chainObservation = { issuerUrl: source.issuerUrl, issuerSha256: hash(issuer), loaderUrl: source.loaderUrl, loaderSha256: hash(loader) };
          } else if (source.issuerIdentityProfile) {
            const profile = source.issuerIdentityProfile;
            check(!clocked && source.issuerIdentityMarker === norm(state.claims[alert.alertId].symbolName),
              'fresh linked profile must retain the owned date-only issuer identity');
            const original = await freshOriginal(profile.url, 4 * 1024 * 1024, fetchImpl, cache);
            // The reviewed local artifact stays byte-pinned. A live company page may
            // change asset cache keys while still proving the exact owned name.
            // Revalidate that name and its issuer link against the fresh page.
            const identity = verifyIssuerProfileIdentity({ sourceBody: body, sourceUrl: source.sourceUrl,
              documentUrl: source.url, profileBody: original.toString('utf8'), profileUrl: profile.url,
              formalName: profile.formalName, symbolName: state.claims[alert.alertId].symbolName });
            profileObservation = { ...identity, sourceSha256: hash(original), reviewedSourceSha256: profile.sourceSha256 };
          } else check(body.includes(source.issuerIdentityMarker), 'fresh official issuer identity differs');
          if (clocked) {
            const issuer = await freshOriginal(source.issuerUrl, 4 * 1024 * 1024, fetchImpl, cache);
            const loader = await freshOriginal(source.loaderUrl, 1024 * 1024, fetchImpl, cache);
            const config = await freshOriginal(source.configUrl, 1024 * 1024, fetchImpl, cache);
            const chain = verifyIrpocketIssuerChain({ issuerHtml: issuer.toString('utf8'), issuerUrl: source.issuerUrl,
              loaderBody: loader.toString('utf8'), loaderUrl: source.loaderUrl,
              configBody: config.toString('utf8'), configUrl: source.configUrl,
              feedUrl: source.sourceUrl, symbolCode: alert.symbolCode, symbolName: state.claims[alert.alertId].symbolName });
            chainObservation = { ...chain, issuerUrl: source.issuerUrl, issuerSha256: hash(issuer),
              loaderUrl: source.loaderUrl, loaderSha256: hash(loader), configUrl: source.configUrl, configSha256: hash(config) };
          }
          const disclosure = reports.find(report => report.alertId === alert.alertId).disclosures.find(item => item.url === source.url);
          const publication = clocked ? individualIrpocketPublication(body, source.sourceUrl, source.record, source.url, disclosure.title)
            : eir ? eirAnnualPublication(body, source, alert.symbolCode, disclosure)
            : xml ? individualIssuerXmlPublication(body, source.sourceUrl, source.record)
        : individualIssuerPublication(body, source.sourceUrl, source.record);
          if (eir) check(reviewedRecordHash === publication.recordSha256, 'fresh EIR annual record changed');
          check(publication.publicationDate === source.publicationDate, 'fresh individual publication date differs');
          if (clocked) check(instant(publication.publicationAt) === instant(source.publicationAt), 'fresh official publication clock differs');
          if (source.documentListing) libraryAnchor((await freshOriginal(source.documentListing.sourceUrl,
            4 * 1024 * 1024, fetchImpl, cache)).toString('utf8'), source.documentListing, source.url);
          const pdf = await freshOriginal(source.url, 16 * 1024 * 1024, fetchImpl, cache);
          check(pdf.subarray(0, 5).toString() === '%PDF-' && hash(pdf) === source.documentSha256,
            'fresh original PDF differs from the individually read and pinned original');
          freshlyVerified.add(alert.alertId + '\n' + source.url);
          freshObservations.push({ alertId: alert.alertId, url: source.url, sourceUrl: source.sourceUrl,
            observedAt: new Date(now()).toISOString(), publicationDate: source.publicationDate,
            ...(clocked ? { publicationAt: publication.publicationAt, sourcePublishedValue: publication.sourcePublishedValue,
              sourceTimeZone: publication.sourceTimeZone, timeZoneBasis: publication.timeZoneBasis, issuerChain: chainObservation } : {}),
            sourceHtmlSha256: hash(Buffer.from(body)), documentSha256: hash(pdf),
            ...(eir ? { issuerChain: chainObservation, recordId: publication.recordId,
              recordSha256: publication.recordSha256, publicationTimeKnown: false } : {}),
            ...(profileObservation ? { issuerIdentityProfile: profileObservation } : {}),
            ...(xml ? { issuerChain: chainObservation } : {}),
            verificationMethod: 'FRESH_ISSUER_ROW_ANCHOR_AND_ORIGINAL_HASH' });
        } catch (error) {
          failures.push({ alertId: alert.alertId, symbolCode: alert.symbolCode,
            issues: [{ rule: 'freshIndividualIssuerPublication', message: error.message, url: source.url }] });
        }
      }
      if (failures.length) {
        const error = new Error('fresh individual issuer original verification requires targeted repair');
        error.repairTargets = failures; throw error;
      }
      assertUnchanged(); return freshObservations;
    },
    allows(report, label, url) {
      const key = report.alertId + '\n' + url, item = documents.get(key);
      if (staticNews.has(key)) return permitsStaticNews(report, key, label, url);
      return Boolean(item && !verifiedDetails.has(key) && item.symbolCode === report.symbolCode
        && (!item.publication.recordSha256 || freshlyVerified.has(key))
        && (item.cutoffSource !== 'IMMUTABLE_CLAIM' || item.analysisCutoff === report.analysisCutoff) && item.label === norm(label));
    },
    allowsDetail(report, label, url) {
      const key = report.alertId + '\n' + url, item = documents.get(key), detail = verifiedDetails.get(key);
      if (staticNews.get(key)?.detail) return permitsStaticNews(report, key, label, url);
      return Boolean(detail && freshlyVerified.has(key) && item.symbolCode === report.symbolCode
        && norm(report.symbolName) === detail.name && item.label === norm(label)
        && (item.cutoffSource !== 'IMMUTABLE_CLAIM' || item.analysisCutoff === report.analysisCutoff)
        && isDeepStrictEqual(report.disclosures?.filter(row => row.url === url), [detail.item]));
    },
    allowsCurrentIntegrated(report, label, url) {
      const key = report.alertId + '\n' + url, item = documents.get(key);
      return Boolean(item?.integratedOriginal && freshlyVerified.has(key) && item.symbolCode === report.symbolCode
        && (item.cutoffSource !== 'IMMUTABLE_CLAIM' || item.analysisCutoff === report.analysisCutoff) && item.label === norm(label));
    } };
}

// The model supplies only a locator into the already-read individual source.
// This host operation independently retrieves and parses the original bytes;
// neither a report's "verified" flag nor its claimed hash grants an exception.
export async function resolveIssuerDateEvidence({ reports, state, privateWorkspace, outputDirectory,
  reviewedPublicCapture = null, reviewedIssuerRecords = null, skipVerified = () => false, fetchImpl = fetch, now = () => Date.now() }) {
  let reviews = new Map();
  if (reviewedIssuerRecords) {
    const dir = fs.realpathSync(privateWorkspace), ids = new Set(reports.map(r => state.claims?.[r.alertId]?.claimId));
    check(ids.size === 1, 'review records cannot span owners');
    reviews = readReviews(reviewedIssuerRecords, (file, expected, limit) => {
      const raw = bytes(file, limit, dir);
      check(hex(expected) && hash(raw) === expected, 'the individual review file differs from its host pin');
      return raw;
    }, [...ids][0]);
    for (const row of reviews.values()) {
      const owned = reports.filter(r => r.alertId === row.alertId && !state.posted?.[r.alertId]);
      check(owned.length === 1 && owned[0].fields?.some(f => f.name === '開示リンク'
        && String(f.value).includes('](' + row.url + ')')), 'unreferenced or unowned host review record');
    }
  }
  const needs = report => state.posted?.[report.alertId] ? [] : [...String(report.fields?.find(f => f.name === '開示リンク')?.value || '')
    .matchAll(/\[([^\]\n]+)\]\((https:\/\/[^)]+)\)/g)]
    .filter(m => reviews.has(dataKey(report.alertId, m[2])) || requiresVisibleByProof(report, m[2]) || supportsIssuerHtml(report, m[2]) || integratedTitle(m[1]) || (/\(時刻記載なし\)$/.test(norm(m[1])) && !skipVerified(report, m[1], m[2]))
      || (/^https:\/\/[^/?#]+\/news\/[1-9]\d*\/$/.test(m[2]) && Array.isArray(report.disclosures)
        && report.disclosures.some(row => row?.url === m[2] && row.publicationRecord?.format === 'wordpress_rest')));
  if (!reports.some(report => needs(report).length)) return null;
  const workspace = fs.realpathSync(privateWorkspace), output = path.resolve(outputDirectory);
  check(path.isAbsolute(outputDirectory) && output !== workspace && !output.startsWith(workspace + path.sep),
    'resolver output must be host-owned outside the private report workspace');
  fs.mkdirSync(output, { recursive: true });
  check(fs.realpathSync(output) === output && !fs.lstatSync(output).isSymbolicLink(), 'resolver output must be a real local directory');
  const run = path.join(output, randomUUID()); fs.mkdirSync(run, { mode: 0o700 });
  const observed = new Date(now()).toISOString(), cache = new Map(), alerts = [], repairTargets = [];
  const retrieve = async (url, maximum) => {
    const raw = await freshOriginal(url, maximum, fetchImpl, cache);
    const sha256 = hash(raw), file = path.join(run, sha256 + '.original');
    if (!fs.existsSync(file)) fs.writeFileSync(file, raw, { flag: 'wx', mode: 0o600 });
    return { raw, path: file, sha256 };
  };
  for (const report of reports) {
    const claim = state?.claims?.[report.alertId], sources = [];
    const selected = needs(report);
    for (const [, label, url] of selected) {
      try {
        check(claim?.claimId && claim.symbolCode === report.symbolCode && claim.symbolName,
          'individual date resolver requires the owned issuer identity');
        check(!claim.analysisCutoff || claim.analysisCutoff === report.analysisCutoff,
          'report.analysisCutoff must equal the immutable host ledger cutoff: ' + claim.analysisCutoff);
        const candidates = report.disclosures?.filter(item => item.url === url) || [];
        check(candidates.length === 1, 'individual disclosure metadata is missing or duplicated');
        const disclosure = candidates[0];
        const row = reviews.get(dataKey(report.alertId, url));
        if (row) {
          const locations = reviewLocations(row, report, claim);
          const source = { kind: row.kind === 'html' ? 'issuer-detail' : 'issuer-file', format: DATA_FORMAT, url, label,
            locations, files: {}, documentSha256: row.documentSha256, sourceUrl: row.listing,
            review: { path: reviewedIssuerRecords.path, sha256: reviewedIssuerRecords.sha256 } };
          for (const [key, location] of Object.entries(locations)) {
            const got = await retrieve(location, key === 'document' ? 16 * 1024 * 1024 : WP_LIMIT);
            check(got.sha256 === row[key + 'Sha256'], 'reviewed ' + key + ' has changed');
            source.files[key] = { path: got.path, sha256: got.sha256 };
          }
          sources.push(source);
          continue;
        }
        if (requiresVisibleByProof(report, url)) {
          visibleByLocator(report, claim, url, label);
          check(reviewedPublicCapture && Object.hasOwn(reviewedPublicCapture, 'capturePath')
            && Object.hasOwn(reviewedPublicCapture, 'extractionPath'), 'reviewed external host packet required for the public-by bound');
          const { capturePath, extractionPath } = reviewedPublicCapture;
          const capture = bytes(capturePath, 1024 * 1024, workspace);
          const extraction = bytes(extractionPath, 1024 * 1024, workspace);
          check(hash(capture) === BY.captureSha256 && hash(extraction) === BY.extractionSha256,
            'the independently reviewed public capture or current-page extraction differs');
          const source = { kind: 'issuer-file', format: BY_FORMAT, url, label, locations: byLocations, files: {},
            sourceUrl: BY.listing, documentSha256: BY.pdfSha256, publicationDateKnown: false,
            publicationTimeKnown: false, capturePath, extractionPath };
          const bodies = {};
          for (const [key, location] of Object.entries(byLocations)) {
            const { raw, path, sha256 } = await retrieve(location, key === 'document' ? 16 * 1024 * 1024 : 4 * 1024 * 1024);
            source.files[key] = { path, sha256 };
            bodies[key] = raw;
          }
          verifyVisibleBy({ report, claim, source, bodies, capture, extraction });
          sources.push(source);
          continue;
        }
        if (supportsIssuerHtml(report, url)) {
          const { item, locations } = issuerHtmlLocator(report, claim, url, label);
          const source = { kind: 'issuer-detail', format: ISSUER_HTML_FORMAT, url, label, locations, files: {},
            sourceUrl: locations.listing || locations.rest || locations.document,
            documentSha256: item.contentSha256, publicationTimeKnown: item.publishedAtPrecision !== 'date_only' };
          const bodies = {};
          for (const [key, location] of Object.entries(locations)) {
            const original = await retrieve(location, 16 * 1024 * 1024);
            source.files[key] = { path: original.path, sha256: original.sha256 };
            bodies[key] = original.raw;
          }
          if (report.symbolCode === '6137') {
            source.documentSha256 = source.files.document.sha256;
            source.reviewedContentSha256 = item.contentSha256;
            source.contentDigestFormat = item.contentDigestFormat;
          }
          source.materialSha256 = verifyIssuerHtml({ report, claim, source, bodies }).materialSha256;
          sources.push(source);
          continue;
        }
        const park = report.symbolCode === '4666' && https(url).origin === PARK
          && /^\/news\/20\d{2}\/\d{2}\/20\d{6}-[1-9]\d*\.html$/.test(https(url).pathname);
        if (park || report.symbolCode === '2908' && disclosure.publicationRecord?.tag === 'div' && https(url).origin === FUJI) {
          const { item, detail, locations } = (park ? park24Locator : fujiccoLocator)(report, claim, url, label);
          const source = { kind: detail ? 'issuer-detail' : 'issuer-file', format: park ? PARK_NEWS : FUJI_NEWS, url, label, locations, files: {},
            sourceUrl: locations.listing, documentSha256: item.contentSha256, publicationTimeKnown: false };
          const bodies = {};
          for (const [key, location] of Object.entries(locations)) {
            const { raw, path, sha256 } = await retrieve(location, key === 'document' ? 16 * 1024 * 1024 : WP_LIMIT);
            source.files[key] = { path, sha256 };
            bodies[key] = raw;
          }
          (park ? verifyPark24 : verifyFujicco)({ report, claim, source, bodies });
          sources.push(source);
          continue;
        }
        if (disclosure.publicationRecord?.format === 'wordpress_rest') {
          const { locations } = wpNewsLocator(report, url);
          const source = { kind: 'issuer-detail', format: WP_NEWS, url, label, locations, files: {},
            sourceUrl: locations.rest, documentSha256: disclosure.contentSha256, publicationTimeKnown: true };
          const bodies = {};
          for (const [key, location] of Object.entries(locations)) {
            const { raw, path, sha256 } = await retrieve(location, WP_LIMIT);
            source.files[key] = { path, sha256 };
            bodies[key] = raw;
          }
          verifyWpNews({ report, claim, source, bodies, cutoff: instant(claim.analysisCutoff || observed) });
          sources.push(source);
          continue;
        }
        const clocked = integratedTitle(disclosure.title) && !/\(時刻記載なし\)$/.test(norm(label));
        check(disclosure.contentReviewed === true
          && Number.isSafeInteger(disclosure.reviewedPageCount) && disclosure.reviewedPageCount > 0,
          'retain the individually read PDF with its real publication precision and reviewedPageCount');
        if (clocked) {
          instant(disclosure.publishedAt);
          check(disclosure.publishedAtPrecision !== 'date_only' && integratedTitle(label)
            && Number.isSafeInteger(disclosure.totalPageCount) && disclosure.totalPageCount === disclosure.reviewedPageCount,
            'the timestamped integrated original must preserve its known clock and complete actual page review');
        } else {
          check(disclosure.publishedAtPrecision === 'date_only', 'retain date_only precision for the individual untimed original');
          date(disclosure.publishedAt);
        }
        const record = disclosure.publicationRecord;
        check(disclosure.publicationSourceUrl && record, 'individual publicationSourceUrl and publicationRecord locator are required');
        const eir = EIR_LOCATORS.has(record.format);
        const xml = record.format === 'issuer-xml-article-v1';
        if (xml) check(!clocked && !disclosure.issuerIdentityProfile && !disclosure.documentListing
          && disclosure.totalPageCount === disclosure.reviewedPageCount, 'XML requires a complete date-only original');
        if (xml) check(norm(record.title) === norm(disclosure.title)
          && norm(label) === disclosure.publishedAt + ' ' + norm(disclosure.title) + '(時刻記載なし)',
          'XML original title and displayed label must match the exact reviewed record');
        if (eir) check(!clocked && !disclosure.issuerIdentityProfile && !disclosure.documentListing
          && https(disclosure.publicationSourceUrl).origin === EIR && https(url).origin === EIR
          && disclosure.totalPageCount === disclosure.reviewedPageCount,
          'EIR requires a reviewed date-only annual filing from the configured provider');
        const source = await retrieve(disclosure.publicationSourceUrl, 4 * 1024 * 1024);
        const issuerIdentityMarker = norm(claim.symbolName);
        let eirChain = null;
        let xmlChain = null;
        let issuerIdentityProfile = null;
        if (eir) {
          const issuerUrl = eirIssuer(report, disclosure);
          const issuer = await retrieve(issuerUrl, 4 * 1024 * 1024);
          const html = issuer.raw.toString('utf8');
          const loaderUrl = eirLoader(html, issuerUrl, claim.symbolName);
          const loader = await retrieve(loaderUrl, 1024 * 1024);
          const configUrl = eirConfig(html, loader.raw.toString('utf8'), claim.symbolCode);
          const config = await retrieve(configUrl, 1024 * 1024);
          eirChain = { issuerUrl, issuerPath: issuer.path, issuerSha256: issuer.sha256,
            loaderUrl, loaderPath: loader.path, loaderSha256: loader.sha256,
            configUrl, configPath: config.path, configSha256: config.sha256 };
        } else if (xml) {
          const issuerUrl = disclosure.publicationIssuerUrl;
          const loaderUrl = 'https://www.nissan-shatai.co.jp/SHARED/JS/news.js';
          const issuer = await retrieve(issuerUrl, 4 * 1024 * 1024), loader = await retrieve(loaderUrl, 1024 * 1024);
          verifyIssuerXmlChain({ issuerHtml: issuer.raw.toString('utf8'), issuerUrl,
            loaderBody: loader.raw.toString('utf8'), loaderUrl, sourceUrl: disclosure.publicationSourceUrl,
            symbolCode: claim.symbolCode, symbolName: claim.symbolName });
          individualIssuerXmlPublication(source.raw.toString('utf8'), disclosure.publicationSourceUrl, record);
          xmlChain = { issuerUrl, issuerPath: issuer.path, issuerSha256: issuer.sha256,
            loaderUrl, loaderPath: loader.path, loaderSha256: loader.sha256 };
        } else if (disclosure.issuerIdentityProfile) {
          const locator = disclosure.issuerIdentityProfile;
          check(!clocked, 'linked issuer profiles are only supported for individually dated HTML records');
          check(https(locator.url).origin === https(disclosure.publicationSourceUrl).origin
            && https(url).origin === https(disclosure.publicationSourceUrl).origin,
            'issuer profile and original must remain on the exact official source origin');
          const original = await retrieve(locator.url, 4 * 1024 * 1024);
          verifyIssuerProfileIdentity({ sourceBody: source.raw.toString('utf8'), sourceUrl: disclosure.publicationSourceUrl,
            documentUrl: url, profileBody: original.raw.toString('utf8'), profileUrl: locator.url,
            formalName: locator.formalName, symbolName: claim.symbolName });
          issuerIdentityProfile = { url: locator.url, formalName: norm(locator.formalName),
            sourcePath: original.path, sourceSha256: original.sha256 };
        } else check(plain(source.raw.toString('utf8')).includes(issuerIdentityMarker), 'retrieved official source does not identify the owned issuer');
        const original = await retrieve(url, 16 * 1024 * 1024);
        check(original.raw.subarray(0, 5).toString() === '%PDF-' && hex(disclosure.contentSha256)
          && original.sha256 === disclosure.contentSha256, 'retrieved PDF differs from the individually read original hash');
        const entry = { kind: 'issuer-file', format: clocked ? 'irpocket-release-jst-v1' : 'issuer-ir-record-v1', url, label,
          publicationDate: clocked ? new Date(instant(disclosure.publishedAt) + 9 * 3600000).toISOString().slice(0, 10) : disclosure.publishedAt,
          publicationTimeKnown: clocked,
          sourceUrl: disclosure.publicationSourceUrl, sourcePath: source.path, sourceSha256: source.sha256,
          issuerIdentityMarker, record, documentPath: original.path, documentSha256: original.sha256,
          readComplete: true, pagesRead: disclosure.reviewedPageCount, totalPages: disclosure.reviewedPageCount,
          verificationMethod: 'HOST_INDEPENDENT_ISSUER_ROW_AND_ORIGINAL_HASH',
          contentReviewBasis: 'RETAINED_REPORT_CONTENT_REVIEW_WITH_MATCHED_ORIGINAL_HASH' };
        if (issuerIdentityProfile) entry.issuerIdentityProfile = issuerIdentityProfile;
        if (xmlChain) Object.assign(entry, xmlChain);
        if (eir) {
          Object.assign(entry, eirChain, { format: EIR_FORMAT });
          verifyEirChain(entry, claim.symbolCode, claim.symbolName, cache.get(entry.issuerUrl),
            cache.get(entry.loaderUrl), cache.get(entry.configUrl));
          eirAnnualPublication(source.raw.toString('utf8'), entry, claim.symbolCode, disclosure);
        } else if (clocked) {
          const issuerUrls = [...new Set([disclosure.publicationIssuerUrl || report.sourceChecks?.find(item => item.role === 'official_ir' && item.checked === true)?.url].filter(Boolean))];
          check(issuerUrls.length === 1, 'the owned official issuer publication page is required');
          const issuer = await retrieve(issuerUrls[0], 4 * 1024 * 1024);
          const providerPrefix = '/' + report.symbolCode + '/irpocket/';
          const loaders = scriptUrls(issuer.raw.toString('utf8'), issuerUrls[0]).filter(value => {
            const parsed = new URL(value); return parsed.hostname === 'irpocket.com'
              && parsed.pathname.startsWith(providerPrefix) && /^loader[\w.-]*\.js$/.test(parsed.pathname.slice(providerPrefix.length));
          });
          check(loaders.length === 1, 'one issuer-linked publication loader is required');
          const loader = await retrieve(loaders[0], 1024 * 1024);
          const configs = scriptUrls(noComments(loader.raw.toString('utf8')), loaders[0]).filter(value => {
            const parsed = new URL(value); return parsed.hostname === 'irpocket.com'
              && parsed.pathname.startsWith(providerPrefix) && /^config[\w.-]*\.js$/.test(parsed.pathname.slice(providerPrefix.length));
          });
          check(configs.length === 1, 'one issuer-linked publication configuration is required');
          const config = await retrieve(configs[0], 1024 * 1024);
          verifyIrpocketIssuerChain({ issuerHtml: issuer.raw.toString('utf8'), issuerUrl: issuerUrls[0],
            loaderBody: loader.raw.toString('utf8'), loaderUrl: loaders[0], configBody: config.raw.toString('utf8'), configUrl: configs[0],
            feedUrl: disclosure.publicationSourceUrl, symbolCode: report.symbolCode, symbolName: claim.symbolName });
          const publication = individualIrpocketPublication(source.raw.toString('utf8'), disclosure.publicationSourceUrl, record, url, disclosure.title);
          check(instant(publication.publicationAt) === instant(disclosure.publishedAt), 'official individual publication clock differs from the retained report');
          Object.assign(entry, { publicationAt: publication.publicationAt, sourceTimeZone: publication.sourceTimeZone,
            issuerUrl: issuerUrls[0], issuerPath: issuer.path, issuerSha256: issuer.sha256,
            loaderUrl: loaders[0], loaderPath: loader.path, loaderSha256: loader.sha256,
            configUrl: configs[0], configPath: config.path, configSha256: config.sha256 });
        } else if (record.listedUrl !== url) {
          const locator = disclosure.documentListing;
          check(locator && locator.sourceUrl === record.listedUrl, 'individual document library locator is required');
          const library = await retrieve(locator.sourceUrl, 4 * 1024 * 1024);
          entry.documentListing = { ...locator, sourcePath: library.path, sourceSha256: library.sha256,
            identityMarker: issuerIdentityMarker };
        }
        sources.push(entry);
      } catch (error) {
        repairTargets.push({ alertId: report.alertId, symbolCode: report.symbolCode,
          issues: [{ rule: 'individualIssuerPublicationDate', message: error.message, url }] });
      }
    }
    if (sources.length) {
      const alert = { alertId: report.alertId, symbolCode: report.symbolCode, analysisCutoff: claim.analysisCutoff || observed, sources };
      const individual = { schema: 'PREMIUM_INDIVIDUAL_ISSUER_DATE_EVIDENCE_V1', claimId: claim.claimId,
        recordedAt: observed, synthetic: false, platform_signature_claimed: false, alerts: [alert] };
      const file = path.join(run, hash(Buffer.from(report.alertId)) + '.json');
      fs.writeFileSync(file, JSON.stringify(individual) + '\n', { flag: 'wx', mode: 0o600 });
      try {
        loadIssuerDateEvidence({ file, sha256: hash(fs.readFileSync(file)), privateWorkspace, reports: [report], state, allowCloudReview: !!reviewedIssuerRecords, now });
        alerts.push(alert);
      } catch (error) {
        repairTargets.push({ alertId: report.alertId, symbolCode: report.symbolCode,
          issues: [{ rule: 'individualIssuerPublicationDate', message: error.message,
            ...(sources.length === 1 ? { url: sources[0].url } : {}) }] });
      }
    }
  }
  function pinVerified(complete, filename) {
    if (!complete.length) return null;
    const claimIds = new Set(complete.map(alert => state.claims[alert.alertId].claimId));
    check(claimIds.size === 1, 'individual date evidence cannot span different owners');
    const proof = { schema: 'PREMIUM_INDIVIDUAL_ISSUER_DATE_EVIDENCE_V1', claimId: [...claimIds][0],
      recordedAt: observed, synthetic: false, platform_signature_claimed: false, alerts: complete };
    const file = path.join(run, filename);
    fs.writeFileSync(file, JSON.stringify(proof, null, 2) + '\n', { flag: 'wx', mode: 0o600 });
    const sha256 = hash(fs.readFileSync(file));
    // A diagnostic subset must satisfy the same proof and ownership checks.
    const verified = loadIssuerDateEvidence({ file, sha256, privateWorkspace, reports, state, allowCloudReview: !!reviewedIssuerRecords, now });
    return { path: file, sha256, ...verified };
  }
  if (repairTargets.length) {
    const error = new Error('individual issuer publication verification requires targeted repair');
    error.repairTargets = repairTargets;
    // A failed alert may still have valid individual sources. Never lend any
    // of them to the next validation pass; retain only wholly verified peers.
    const failed = new Set(repairTargets.map(target => target.alertId));
    error.verifiedSubset = null;
    try {
      error.verifiedSubset = pinVerified(alerts.filter(alert => !failed.has(alert.alertId)), 'issuer-date-verified-subset.json');
    } catch (cause) {
      error.cause = cause;
    }
    throw error;
  }
  return pinVerified(alerts, 'issuer-date-evidence.json');
}
