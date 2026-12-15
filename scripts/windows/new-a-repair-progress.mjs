// A draft can grow on every attempt while the same document is rejected.
// Only validator results can clear a blocker. Never authorize an import here.
const LABEL_RULES = new Set([
  'assertDisclosureLinksAreDirectDisclosures',
  'assertNoStaleDisclosureProxyLabels',
]);
const SOURCE_RULES = new Set([
  'individualIssuerPublicationDate',
  'freshIndividualIssuerPublication',
  'directUrls',
  ...LABEL_RULES,
]);
const normalize = value => String(value ?? '').normalize('NFKC').replace(/\s+/g, ' ').trim();

// The stage joins premiumFormatIssues with "。". Compare the size of each
// field against its best result, not against a changing diagnostic string.
function formatIssues(reason) {
  const parsed = [];
  for (const message of normalize(reason).split('。')) {
    const match = message.match(/^(?:(.+)は整形後|全体は予備を含め)(\d+)字で上限(?:1,024|6,000)字を超えています$/);
    if (!match) continue;
    const field = (match[1] ?? '全体').replace(/^開示リンク\(続き\d+\)$/, '開示リンク');
    parsed.push({ rule: 'premiumFormattedLength', message, field, size: Number(match[2]) });
  }
  return parsed.length ? parsed : [{ rule: 'report', message: reason }];
}

function renderedLinks(report) {
  const field = Array.isArray(report?.fields) && report.fields.find(row => row?.name === '開示リンク');
  return String(field?.value ?? '').matchAll(/\[([^\]\n]+)\]\((https:\/\/[^)]+)\)/g);
}

function rejectedUrl(issue, report) {
  if (issue.url) return issue.url;
  const label = normalize(issue.message);
  for (const match of renderedLinks(report)) {
    if (label.endsWith(normalize(match[1]))) return match[2];
  }
  return null;
}

// Retain separate histories for each alert. A full pass can have multiple
// diagnostics for one document, and one layer can temporarily mask another.
export function trackRepairProgress(claim) {
  const owners = new Map(claim.alerts.map(alert => [alert.alertId, alert]));
  const history = new Map();
  const originalUrls = new Map();
  return (pass, failures, reports) => {
    const rejected = new Map();
    const sourceFailures = new Set();
    const withheld = new Map();
    for (const { alertId, issues } of failures) {
      for (const issue of issues ?? []) {
        if (SOURCE_RULES.has(issue.rule)) sourceFailures.add(alertId);
        if (issue.rule !== 'individualIssuerPublicationDate') continue;
        if (!withheld.has(alertId)) withheld.set(alertId, new Set());
        if (issue.url) withheld.get(alertId).add(issue.url);
      }
    }
    for (const failure of failures) {
      const alert = owners.get(failure.alertId);
      if (!alert || alert.symbolCode !== failure.symbolCode) throw new Error('Repair target differs from the owned claim');
      const report = reports.get(alert.alertId);
      if (!originalUrls.has(alert.alertId)) {
        const original = new Set((Array.isArray(report?.disclosures) ? report.disclosures : [])
          .map(item => item?.url).filter(url => typeof url === 'string' && url));
        // URL validation reads the rendered links even if metadata is missing.
        for (const [, , url] of renderedLinks(report)) original.add(url);
        originalUrls.set(alert.alertId, original);
      }
      const issues = failure.issues?.length ? failure.issues : formatIssues(failure.reason);
      for (const issue of issues) {
        const source = SOURCE_RULES.has(issue.rule);
        const url = source ? rejectedUrl(issue, report) : null;
        // The host withholds the entire issuer's proof when one original
        // fails. Sibling labels still block validation but cannot exhaust
        // their own repair allowance solely because that proof is absent.
        const blocked = withheld.get(alert.alertId);
        if (blocked && LABEL_RULES.has(issue.rule) && !blocked.has(url)) continue;
        // An audit that is pending because of a source failure is not a
        // second independent reason to halt a genuinely improving repair.
        if (!source && /requires auditStatus='pass'/.test(issue.message) && sourceFailures.has(alert.alertId)) continue;
        // Some validators report only the first offending link. Let distinct
        // originals progress independently. A stream of newly invented URLs
        // must not keep creating fresh retry allowances.
        const original = originalUrls.get(alert.alertId).has(url) ? url : null;
        const formatted = issue.rule === 'premiumFormattedLength';
        const key = JSON.stringify([alert.alertId, issue.rule, source ? original : formatted ? issue.field : normalize(issue.message)]);
        // Collapse duplicate reports and continuation chunks once per pass.
        if (!rejected.has(key) || (formatted && issue.size > rejected.get(key).issue.size)) {
          rejected.set(key, { alert, issue, urls: new Set() });
        }
        if (url) rejected.get(key).urls.add(url);
      }
    }
    const conflicts = [];
    for (const [key, { alert, issue, urls }] of rejected) {
      const prior = history.get(key);
      const formatted = issue.rule === 'premiumFormattedLength';
      const remaining = formatted ? issue.size : Math.max(1, urls.size);
      const observations = !prior || remaining < prior.minimum ? [] : prior.observations;
      observations.push({ pass, urls: [...urls].sort(), ...(formatted ? { size: remaining } : {}) });
      history.set(key, { minimum: Math.min(prior?.minimum ?? Infinity, remaining), observations });
      // Initial failure + two unsuccessful targeted repairs, not a cap on
      // independent repairs. Changing a label/URL or alternating rules alone
      // cannot indefinitely restart the budget.
      if (observations.length >= 3) conflicts.push({
        alertId: alert.alertId, symbolCode: alert.symbolCode, analysisCutoff: alert.analysisCutoff,
        rule: issue.rule, message: issue.message, observations,
      });
    }
    return conflicts;
  };
}

export const DISCLOSURE_REVIEW_GUIDE = [
  '公表日時は公式IRと開示一覧の該当行で照合します。臨時報告書・訂正報告書や有報に時刻がない場合は、有報キャッチャーの「発表日時」や開示日別一覧も確認します。銘柄・書類ID・対象期・原本を突き合わせ、同名の別書類と区別して参照先と時刻の出所を残します。提出時刻だけから公表時刻を推定せず、配信元の午前0時の初期値も転用しません。',
  '発表日時が確定した場合は日本時間の見出し「YYYY-MM-DD 正式な資料名(HH:mm)」とし、publishedAtはタイムゾーン付きで記録します。訂正と原報はそれぞれの発表行・原本・日時を確認します。発表時刻が不明な場合は推定で補いません。',
  '有報を新株予約権の根拠に使う場合は最新の重要開示を併記し、注意点に商品名・対象回・観測日・数値と、分析時点の残高を区別して書きます。必須原本は保持します。',
  '新株予約権は「第○回新株予約権は○年○月○日時点で○株分」のように観測日の直後に数量を記載します。合算を実際に照合した場合は対象回を列挙し「合計は○年○月○日時点で○株分」とします。現残高を確認できない場合だけ分析基準日と対象を明記します。',
  '会社の公式IRから辿れるEIRの時刻なし有報は、publicationIssuerUrlに発行会社の掲載ページ、publicationSourceUrlに実際のannouncement_N.js、publicationRecordにformat="eir-annual-v1"と実際のguid・title・listedUrlを記録します。公式IRのsourceChecks、原本URL・title、実日付のpublishedAt、publishedAtPrecision="date_only"、contentReviewed、contentSha256、reviewedPageCount、totalPageCountを保持します。該当する会社・書類ID・原本を必ず照合します。',
  '同じ公式サイトの /ir/news/ から /news/ に掲載されたWordPress個別記事 /news/数字/ は、記事本体とREST、RSSの公開時刻を照合します。該当時だけcontentFormat="html"、記事のcontentSha256、publicationSourceUrl、publicationRecord（format="wordpress_rest"、id、status、field="date_gmt"、value、localDateField="date"、localDateValue、title、listedUrl）、publicationClockEvidence（restResponseSha256、rssUrl、rssSha256、rssPubDate）に実測値を記録します。',
  '修正では指摘された資料の該当行や原本を再確認し、既存の確認記録を重複して追記しません。正しい根拠を提示できない場合は未確認の理由と不足資料を具体的に残してください。確認済みと偽ったり原本を消したりしません。',
].join('\n');
