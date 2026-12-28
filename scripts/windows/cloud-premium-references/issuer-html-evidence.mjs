// Pure, individually reviewed issuer HTML adapters. No I/O or URL allowlist.
// The host retains original bytes and separately repeats these checks on fresh
// GETs. A material digest is an immutable article/identity/date binding, never
// a substitute for retaining the actually read original and its real raw hash.
import { createHash } from 'node:crypto';
import { isDeepStrictEqual } from 'node:util';

export const ISSUER_HTML_FORMAT = 'reviewed-issuer-html-v1';
export const ISSUER_ARTICLE_DIGEST_FORMAT = 'exact-issuer-article-div-v1';
const check = (ok, text) => { if (!ok) throw new Error('individual issuer HTML evidence: ' + text); };
const hash = value => createHash('sha256').update(value).digest('hex');
const hex = value => typeof value === 'string' && /^[a-f0-9]{64}$/.test(value);
const norm = value => String(value || '').normalize('NFKC').replace(/\s+/g, ' ').trim();
const decode = value => String(value).replace(/&(amp|lt|gt|quot|apos|nbsp);/g,
  (_, key) => ({ amp: '&', lt: '<', gt: '>', quot: '"', apos: "'", nbsp: ' ' })[key])
  .replace(/&#(?:x([a-f0-9]+)|(\d+));/gi, (_, x, d) => String.fromCodePoint(parseInt(x || d, x ? 16 : 10)));
const clean = value => String(value).replace(/<!--[\s\S]*?-->/g, '')
  .replace(/<(script|style|template)\b[^>]*>[\s\S]*?<\/\1\s*>/gi, '');
const plain = value => norm(decode(clean(value).replace(/<br\b[^>]*>|<\/(?:p|div|li|h[1-6]|tr|dd|dt)>/gi, ' ').replace(/<[^>]*>/g, '')));
const text = raw => new TextDecoder('utf8', { fatal: true }).decode(raw);
const one = (body, regex, reason = 'missing or ambiguous field') => {
  const hits = [...String(body).matchAll(regex)]; check(hits.length === 1, reason); return hits[0][1];
};
function date(value) {
  check(/^20\d{2}-\d{2}-\d{2}$/.test(value) && new Date(value + 'T00:00:00Z').toISOString().slice(0, 10) === value, 'invalid calendar date');
  return value;
}
function instant(value) {
  check(typeof value === 'string' && /^20\d{2}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$/.test(value)
    && Number.isFinite(Date.parse(value)), 'timezone-bearing publication/cutoff required');
  date(value.slice(0, 10)); return Date.parse(value);
}
const jst = value => new Date(instant(value) + 9 * 3600000).toISOString();
function href(value) {
  const u = new URL(value);
  check(u.href === value && u.protocol === 'https:' && !u.username && !u.password && !u.port, 'exact public HTTPS URL required');
  return u;
}
function attributes(tag) {
  const result = {};
  for (const m of tag.matchAll(/\b([\w:-]+)\s*=\s*(["'])([\s\S]*?)\2/g)) {
    const name = m[1].toLowerCase(); check(!(name in result), 'duplicate HTML attribute'); result[name] = decode(m[3]);
  }
  return result;
}
function meta(body, property) {
  const tags = [...body.matchAll(/<meta\b[^>]*>/gi)].map(m => attributes(m[0])).filter(a => a.property === property);
  check(tags.length === 1 && typeof tags[0].content === 'string', 'metadata missing or ambiguous: ' + property); return tags[0].content;
}
function canonical(body) {
  const tags = [...body.matchAll(/<link\b[^>]*>/gi)].map(m => attributes(m[0])).filter(a => a.rel === 'canonical');
  check(tags.length === 1 && tags[0].href, 'canonical URL missing or ambiguous'); return tags[0].href;
}
function anchors(body, base, url) {
  return [...clean(body).matchAll(/<a\b[^>]*href=(["'])([^"']+)\1[^>]*>([\s\S]*?)<\/a>/gi)]
    .filter(m => { try { return new URL(decode(m[2]), base).href === url; } catch { return false; } })
    .map(m => ({ raw: m[0], title: plain(m[3]) }));
}
function exactDivById(body, id) {
  const starts = [...clean(body).matchAll(/<div\b[^>]*>/gi)].filter(m => attributes(m[0]).id === id);
  check(starts.length === 1, 'exact article/listing subtree missing or ambiguous');
  const html = clean(body), start = starts[0].index, tags = /<\/?div\b[^>]*>/gi;
  tags.lastIndex = start; let depth = 0;
  for (let m; (m = tags.exec(html));) {
    depth += /^<\/div/i.test(m[0]) ? -1 : 1;
    if (!depth) return html.slice(start, tags.lastIndex);
  }
  check(false, 'article subtree is unbalanced');
}
function jsonLd(body) {
  const result = [];
  function visit(value) { if (Array.isArray(value)) value.forEach(visit); else if (value && typeof value === 'object') {
    result.push(value); for (const [key, child] of Object.entries(value)) if (key === '@graph') visit(child);
  } }
  for (const m of body.matchAll(/<script\b[^>]*type=["']application\/ld\+json["'][^>]*>([\s\S]*?)<\/script>/gi)) visit(uniqueJson(m[1]));
  return result;
}
function uniqueJson(json) {
  const result = JSON.parse(json), objects = [];
  for (const m of json.matchAll(/"(?:\\.|[^"\\])*"(\s*:)?|[{}]/g)) {
    if (m[0] === '{') objects.push(new Set());
    else if (m[0] === '}') objects.pop();
    else if (m[1]) {
      const key = JSON.parse(m[0].slice(0, -m[1].length));
      check(!objects.at(-1).has(key), 'duplicate publication JSON field'); objects.at(-1).add(key);
    }
  }
  return result;
}
function type(row, expected) { return row['@type'] === expected || Array.isArray(row['@type']) && row['@type'].includes(expected); }
function rssPublication(raw, url, title, expectedAt) {
  const rss = text(raw), rows = [...rss.matchAll(/<item\b[^>]*>([\s\S]*?)<\/item>/g)].map(m => m[1])
    .filter(row => decode(one(row, /<link>([^<]+)<\/link>/g)) === url);
  check(rows.length === 1, 'exact RSS item missing or ambiguous');
  const row = rows[0], published = one(row, /<pubDate>([^<]+)<\/pubDate>/g);
  const rssTitle = one(row, /<title>([\s\S]*?)<\/title>/g).replace(/^<!\[CDATA\[([\s\S]*)\]\]>$/, '$1');
  check(plain(rssTitle) === title && Number.isFinite(Date.parse(published)) && Date.parse(published) === instant(expectedAt), 'RSS title/publication instant differs');
  return published;
}
function uniqueItem(report, url) {
  const hits = report.disclosures?.filter(row => row.url === url); check(hits?.length === 1, 'one retained HTML original required'); return hits[0];
}
function expectedLabel(item, label) {
  const title = norm(item.title);
  if (item.publishedAtPrecision === 'date_only') return norm(label) === date(item.publishedAt) + ' ' + title + '(時刻記載なし)';
  const value = jst(item.publishedAt), prefix = value.slice(0, 10) + ' ' + title + '(' + value.slice(11, 16);
  return [prefix + ')', prefix + ' JST)'].includes(norm(label));
}
export function supportsIssuerHtml(report, url) {
  if (report?.symbolCode === '3001') return /^https:\/\/www\.katakura\.co\.jp\/news\/20\d{2}\/\d{6}\.html$/.test(url);
  if (report?.symbolCode === '6137') return /^https:\/\/koike-japan\.com\/pages\/1\?detail=1&b_id=206&r_id=[1-9]\d*#block206$/.test(url);
  if (report?.symbolCode === '4075') return /^https:\/\/www\.brains-tech\.co\.jp\/news\/20\d{6}\/$/.test(url);
  if (report?.symbolCode === '7191') return /^https:\/\/www\.entrust-inc\.jp\/press\/20\d{2}\/[1-9]\d*\/$/.test(url);
  return false;
}
export function issuerHtmlLocator(report, claim, url, label) {
  check(supportsIssuerHtml(report, url), 'unsupported owned issuer original');
  const item = uniqueItem(report, url), name = norm(claim.symbolName), cutoff = instant(claim.analysisCutoff);
  check(claim.claimId && report.symbolCode === claim.symbolCode && norm(report.symbolName) === name
    && report.analysisCutoff === claim.analysisCutoff && item.contentFormat === 'html' && item.contentReviewed === true
    && item.reviewedPageCount === 1 && item.totalPageCount === 1 && hex(item.contentSha256)
    && norm(item.title) && expectedLabel(item, label), 'owned identity, complete HTML review or exact label differs');
  const rendered = report.fields?.find(row => row.name === '開示リンク')?.value ?? report.disclosureLinks?.join('\n');
  const matching = [...String(rendered || '').matchAll(/\[([^\]\n]+)\]\((https:\/\/[^)]+)\)/g)].filter(m => m[2] === url);
  check(matching.length === 1 && norm(matching[0][1]) === norm(label), 'source must bind the one immutable rendered disclosure URL and label');
  const code = report.symbolCode;
  if (['3001', '6137'].includes(code)) check(item.publishedAtPrecision === 'date_only'
    && !item.publicationClockEvidence && date(item.publishedAt) < jst(claim.analysisCutoff).slice(0, 10), 'prior-day date-only original required');
  else check(item.publishedAtPrecision !== 'date_only' && instant(item.publishedAt) <= cutoff, 'known clock must be preserved before cutoff');
  let locations;
  if (code === '3001') {
    check(name === '片倉工業' && item.publicationSourceUrl === 'https://www.katakura.co.jp/news/'
      && item.publicationRecord?.tag === 'li' && item.publicationRecord.listedUrl === url
      && norm(item.publicationRecord.title) === norm(item.title), 'Katakura listing differs');
    locations = { listing: item.publicationSourceUrl, document: url };
  } else if (code === '6137') {
    const parsed = href(url), id = parsed.searchParams.get('r_id'); parsed.hash = '';
    check(name === '小池酸素工業' && item.publicationSourceUrl === 'https://koike-japan.com/'
      && item.publicationRecord?.tag === 'div' && item.publicationRecord.id === 'block206-' + id
      && item.publicationRecord.listedUrl === url && norm(item.publicationRecord.title) === norm(item.title)
      && item.contentDigestFormat === ISSUER_ARTICLE_DIGEST_FORMAT && hex(item.retainedPreviousContentSha256)
      && hex(item.reviewedHtmlRawSha256), 'Koike exact CMS record or explicit reviewed article-digest provenance differs');
    locations = { listing: item.publicationSourceUrl, document: parsed.href };
  } else if (code === '4075') {
    check(name === 'ブレインズテクノロジー' && item.publicationSourceUrl === 'https://www.brains-tech.co.jp/news/'
      && item.publicationClockEvidence?.rssUrl === 'https://www.brains-tech.co.jp/feed/', 'Brains official listing/feed differs');
    locations = { listing: item.publicationSourceUrl, document: url, rss: item.publicationClockEvidence.rssUrl };
  } else {
    const id = href(url).pathname.split('/')[3], root = 'https://www.entrust-inc.jp';
    check(name === 'イントラスト' && item.publicationSourceUrl === root + '/wp-json/wp/v2/press/' + id
      && item.publicationClockEvidence?.restUrl === item.publicationSourceUrl
      && item.publicationClockEvidence?.rssUrl === root + '/feed/?post_type=press', 'Entrust exact REST/feed differs');
    locations = { document: url, rest: item.publicationSourceUrl, rss: item.publicationClockEvidence.rssUrl };
  }
  return { item, title: norm(item.title), name, detail: true, format: ISSUER_HTML_FORMAT,
    day: item.publishedAtPrecision === 'date_only' ? item.publishedAt : jst(item.publishedAt).slice(0, 10), locations };
}

function katakura({ item, title, day, locations, bodies }) {
  const listing = text(bodies.listing), html = text(bodies.document);
  check(plain(one(listing, /<title\b[^>]*>([\s\S]*?)<\/title>/gi)) === 'ニュース - 片倉工業株式会社'
    && plain(one(html, /<title\b[^>]*>([\s\S]*?)<\/title>/gi)) === title + ' - ニュース - 片倉工業株式会社'
    && plain(one(html, /<h2\b[^>]*>([\s\S]*?)<\/h2>/gi)) === title, 'Katakura issuer or article title differs');
  const rows = [...clean(listing).matchAll(/<li\b[^>]*>[\s\S]*?<\/li>/gi)].map(m => m[0]).filter(row => anchors(row, locations.listing, item.url).length);
  check(rows.length === 2 && anchors(listing, locations.listing, item.url).length === 2, 'Katakura repeated topic/all rows differ');
  for (const row of rows) check(anchors(row, locations.listing, item.url).length === 1
    && anchors(row, locations.listing, item.url)[0].title === title
    && plain(one(row, /<span class="date">([\s\S]*?)<\/span>/g)) === day.replaceAll('-', '/'), 'Katakura duplicate rows disagree');
  check(plain(one(html, /<div class="text">\s*<p>([^<]+)<\/p>\s*<\/div>/g)) === day.replaceAll('-', '/'), 'Katakura independent article date differs');
  check(!/datePublished|article:published_time|<time\b/i.test(html), 'Katakura known clock requires separate review');
  return one(html, /<div class="text section newsbody">([\s\S]*?)<\/div>/g);
}
function koike({ item, title, day, locations, bodies }) {
  const listing = text(bodies.listing), html = text(bodies.document), id = href(item.url).searchParams.get('r_id');
  check(canonical(html) === locations.document && meta(html, 'og:url') === locations.document
    && plain(one(html, /<h3\b[^>]*class=["'][^"']*record-title[^"']*["'][^>]*>([\s\S]*?)<\/h3>/gi)) === title,
    'Koike canonical or article heading differs');
  const articles = jsonLd(html).filter(row => type(row, 'Article'));
  check(articles.length === 1, 'Koike unique Article JSON-LD required'); const a = articles[0];
  check(norm(a.headline) === title && a.datePublished === day && decode(a.url) === locations.document
    && a.author?.name === '小池酸素工業株式会社' && a.publisher?.name === '小池酸素工業株式会社'
    && decode(a.mainEntityOfPage?.['@id']) === locations.document, 'Koike official JSON-LD date/title/identity differs');
  const selected = exactDivById(listing, 'block206-' + id);
  check(anchors(selected, locations.listing, item.url).length === 1 && anchors(selected, locations.listing, item.url)[0].title === title
    && plain(one(selected, /<div\b[^>]*data-switch=["']date["'][^>]*>([\s\S]*?)<\/div>/g)) === day, 'Koike exact dated CMS listing differs');
  const article = exactDivById(html, 'block206-' + id);
  check(plain(one(article, /<div\b[^>]*data-switch=["']date["'][^>]*>([\s\S]*?)<\/div>/g)) === day, 'Koike independent article day differs');
  check(!/article:published_time/i.test(html), 'Koike known publication clock requires separate review');
  return article;
}
function brains({ item, title, day, locations, bodies }) {
  const listing = text(bodies.listing), html = text(bodies.document);
  check(canonical(html) === item.url && meta(html, 'og:url') === item.url && norm(meta(html, 'og:title')) === title
    && plain(one(html, /<h1\b[^>]*>([\s\S]*?)<\/h1>/gi)) === title
    && meta(html, 'article:published_time') === item.publishedAt, 'Brains HTML original clock/title/canonical differs');
  const objects = jsonLd(html), articles = objects.filter(row => type(row, 'Article'));
  const org = objects.filter(row => type(row, 'Organization') && row['@id'] === 'https://www.brains-tech.co.jp/#organization');
  check(articles.length === 1 && org.length === 1 && org[0].name === 'ブレインズテクノロジー株式会社'
    && articles[0].publisher?.['@id'] === org[0]['@id'] && norm(articles[0].headline) === title
    && articles[0].datePublished === item.publishedAt, 'Brains independent JSON-LD issuer/title/publication differs');
  const rows = [...clean(listing).matchAll(/<li\b[^>]*>([\s\S]*?)(?=<li\b|<\/ul>)/gi)].map(m => m[0]).filter(row => anchors(row, locations.listing, item.url).length);
  check(rows.length === 1 && anchors(rows[0], locations.listing, item.url).length === 1
    && anchors(rows[0], locations.listing, item.url)[0].title === title
    && plain(one(rows[0], /<p class="date">([^<]+)<\/p>/g)) === day.replaceAll('-', '/'), 'Brains dated official listing differs');
  rssPublication(bodies.rss, item.url, title, item.publishedAt);
  return one(html, /<section id="news_contents" class="section">([\s\S]*?)<\/section>/g);
}
function entrust({ item, title, day, locations, bodies, cutoff }) {
  const html = text(bodies.document), rest = uniqueJson(text(bodies.rest)), clock = item.publicationClockEvidence;
  const id = Number(href(item.url).pathname.split('/')[3]);
  check(canonical(html) === item.url && meta(html, 'og:url') === item.url
    && plain(one(html, /<h1\b[^>]*>([\s\S]*?)<\/h1>/gi)) === title
    && plain(one(html, /<p class="c-news-item-date">([^<]+)<\/p>/g)) === day.replaceAll('-', '/')
    && plain(one(html, /<title\b[^>]*>([\s\S]*?)<\/title>/gi)).endsWith('株式会社イントラスト'), 'Entrust HTML identity/title/date/canonical differs');
  check(rest.id === id && rest.type === 'press' && rest.status === 'publish' && rest.link === item.url
    && rest._links?.self?.length === 1 && rest._links.self[0].href === locations.rest
    && plain(rest.title?.rendered) === title && rest.date === clock.localDateValue && rest.date_gmt === clock.value
    && instant(rest.date + '+09:00') === instant(rest.date_gmt + 'Z') && instant(rest.date_gmt + 'Z') === instant(item.publishedAt)
    && instant(rest.modified + '+09:00') === instant(rest.modified_gmt + 'Z')
    && instant(rest.modified_gmt + 'Z') >= instant(item.publishedAt) && instant(rest.modified_gmt + 'Z') <= cutoff,
    'Entrust REST public identity/title/publication/modified clock differs');
  check(hash(bodies.rest) === clock.restResponseSha256 && hash(bodies.rss) === clock.rssSha256, 'Entrust read REST/RSS originals differ');
  rssPublication(bodies.rss, item.url, title, item.publishedAt);
  return one(html, /<!-- \.p-contents -->([\s\S]*?)<!-- \/\.p-contents -->/g);
}

export function verifyIssuerHtml({ report, claim, source, bodies, cutoff = instant(claim.analysisCutoff), expectedMaterialSha256 = null }) {
  check(cutoff === instant(claim.analysisCutoff), 'host verification cutoff must equal the immutable claim');
  const located = issuerHtmlLocator(report, claim, source.url, source.label), { item, title, day, name, locations } = located;
  check(source.format === ISSUER_HTML_FORMAT && source.kind === 'issuer-detail'
    && source.sourceUrl === (locations.listing || locations.rest || locations.document)
    && source.publicationTimeKnown === (item.publishedAtPrecision !== 'date_only'), 'host HTML source differs');
  const articleDigest = report.symbolCode === '6137';
  check(isDeepStrictEqual(source.locations, locations) && hex(source.documentSha256)
    && (articleDigest ? source.contentDigestFormat === ISSUER_ARTICLE_DIGEST_FORMAT && source.reviewedContentSha256 === item.contentSha256
      : !item.contentDigestFormat && source.documentSha256 === item.contentSha256)
    && Object.keys(bodies).length === Object.keys(locations).length && Object.keys(locations).every(key => Buffer.isBuffer(bodies[key])), 'host original/source locations differ');
  if (!expectedMaterialSha256) check(hash(bodies.document) === source.documentSha256
    && (articleDigest || hash(bodies.document) === item.contentSha256), 'actual individually reviewed HTML raw hash differs');
  else check(hex(expectedMaterialSha256), 'invalid retained material digest');
  const code = report.symbolCode, args = { ...located, bodies, cutoff };
  const body = code === '3001' ? katakura(args) : code === '6137' ? koike(args) : code === '4075' ? brains(args) : entrust(args);
  if (articleDigest) check(hash(body) === item.contentSha256, 'exact individually reviewed article subtree digest differs');
  const bodyText = plain(body); check(bodyText.length > 50, 'complete actual article body required');
  const material = { symbolCode: code, symbolName: name, title, url: source.url, canonicalUrl: locations.document,
    publication: item.publishedAt, articleHtmlSha256: hash(body), body: bodyText };
  const materialSha256 = hash(JSON.stringify(material));
  if (expectedMaterialSha256) check(materialSha256 === expectedMaterialSha256, 'fresh article body/publication/identity differs from reviewed material');
  return { publicationDate: day, ...(item.publishedAtPrecision === 'date_only' ? { publicationTimeKnown: false }
    : { publicationAt: item.publishedAt, publicationTimeKnown: true, sourceTimeZone: 'Asia/Tokyo', timeZoneBasis: code === '7191' ? 'OFFICIAL_REST_GMT_JST_RSS' : 'OFFICIAL_HTML_META_JSONLD_RSS' }),
    title, listedUrl: source.url, materialSha256, documentSha256: hash(bodies.document),
    contentSha256: item.contentSha256, articleHtmlSha256: hash(body), articleTextLength: bodyText.length };
}
