// A draft can grow on every attempt while the same document is rejected.
// Only validator results can clear a blocker. Never authorize an import here.
const SOURCE_RULES = new Set([
  'individualIssuerPublicationDate',
  'assertDisclosureLinksAreDirectDisclosures',
  'assertNoStaleDisclosureProxyLabels',
]);
const normalize = value => String(value ?? '').normalize('NFKC').replace(/\s+/g, ' ').trim();

function rejectedUrl(issue, report) {
  if (issue.url) return issue.url;
  const field = Array.isArray(report?.fields) && report.fields.find(row => row?.name === '開示リンク');
  const label = normalize(issue.message);
  for (const match of String(field?.value ?? '').matchAll(/\[([^\]\n]+)\]\((https:\/\/[^)]+)\)/g)) {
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
    for (const failure of failures) {
      const alert = owners.get(failure.alertId);
      if (!alert || alert.symbolCode !== failure.symbolCode) throw new Error('Repair target differs from the owned claim');
      const report = reports.get(alert.alertId);
      if (!originalUrls.has(alert.alertId)) {
        originalUrls.set(alert.alertId, new Set((Array.isArray(report?.disclosures) ? report.disclosures : [])
          .map(item => item?.url).filter(url => typeof url === 'string' && url)));
      }
      const issues = failure.issues?.length ? failure.issues : [{ rule: 'report', message: failure.reason }];
      for (const issue of issues) {
        const source = SOURCE_RULES.has(issue.rule);
        const url = source ? rejectedUrl(issue, report) : null;
        // An audit that is pending because of a source failure is not a
        // second independent reason to halt a genuinely improving repair.
        if (!source && /requires auditStatus='pass'/.test(issue.message)
            && failures.some(f => f.alertId === alert.alertId && f.issues?.some(i => SOURCE_RULES.has(i.rule)))) continue;
        // Some validators report only the first offending link. Let distinct
        // originals progress independently. A stream of newly invented URLs
        // must not keep creating fresh retry allowances.
        const original = originalUrls.get(alert.alertId).has(url) ? url : null;
        const key = JSON.stringify([alert.alertId, issue.rule, source ? original : normalize(issue.message)]);
        if (!rejected.has(key)) rejected.set(key, { alert, issue, urls: new Set() });
        if (url) rejected.get(key).urls.add(url);
      }
    }
    const conflicts = [];
    for (const [key, { alert, issue, urls }] of rejected) {
      const prior = history.get(key);
      const remaining = Math.max(1, urls.size);
      const observations = !prior || remaining < prior.minimum ? [] : prior.observations;
      observations.push({ pass, urls: [...urls].sort() });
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
  '有報を新株予約権の根拠に使う場合は最新の重要開示を併記し、注意点に商品名・対象回・観測日・数値と、分析時点の残高を区別して書きます。必須原本は保持します。',
  '会社の公式IRから辿れるEIRの時刻なし有報は、publicationIssuerUrlに発行会社の掲載ページ、publicationSourceUrlに実際のannouncement_N.js、publicationRecordにformat="eir-annual-v1"と実際のguid・title・listedUrlを記録します。公式IRのsourceChecks、原本URL・title、実日付のpublishedAt、publishedAtPrecision="date_only"、contentReviewed、contentSha256、reviewedPageCount、totalPageCountを保持します。該当する会社・書類ID・原本を必ず照合します。',
  '修正では指摘された資料の該当行や原本を再確認し、既存の確認記録を重複して追記しません。正しい根拠を提示できない場合は未確認の理由と不足資料を具体的に残してください。確認済みと偽ったり原本を消したりしません。',
].join('\n');
