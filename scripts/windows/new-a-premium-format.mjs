// Match the delivery budget of Premium's buildEmbed on the already formatted
// HTML-only result. Keep the saved HTML, full links and research evidence intact.
const DISCLOSURES = '開示リンク';
const NAMES = ['材料インパクト', '事業概要', '足元材料', 'ファンダ要点', '注意点', DISCLOSURES, 'Sources'];
const FIELD_LIMIT = 1024;
const FIELD_COUNT_LIMIT = 25;
const EMBED_LIMIT = 6000;
const RESERVED = 64;

export const PREMIUM_FORMAT_GUIDE = [
  'Premiumと同じ簡潔な7項目で執筆します。材料インパクトは判定に続けて根拠を1文24〜90字（目安45〜80字）で説明します。',
  '本文は各欄とも短い2文程度にします。事業概要は約80字、足元材料は約140字、ファンダ要点は約130字、注意点は約150字が目安です。これらは上限ではありません。事業と収益源、直近の変化、業績の数字と背景、具体的な下振れ要因を書き分け、同じ説明や数値の繰り返しを省きます。',
  'Sourcesは実際に参照した異なる一覧・参照ページを2〜4本に絞ります。開示リンクは採用した原本への直リンクを1行1本とし、本数の固定上限は設けません。見出し・URL・記号・改行込みで合計1,000字未満を目指し、重複を整理します。短い直リンクに替える場合は同一原本を確認し、必須の根拠や重要開示は残します。',
  '整形後は各欄1,024字以内です。開示リンクだけは行単位で続きの欄に分けて計算し、続きも含め25項目以内です。タイトル・欄名・続きの欄・本文と予備64字を含め合計6,000字以内に収めます。超過時は説明やラベルを簡潔に書き直し、原本のURLや根拠を途中で切らないでください。',
].join('\n');

function budgetFields({ name, value }) {
  if (name !== DISCLOSURES || value.length <= FIELD_LIMIT) return [{ name, value }];
  const chunks = [];
  let chunk = '';
  for (const line of value.split(/\r?\n/)) {
    if (chunk && chunk.length + 1 + line.length > FIELD_LIMIT) {
      chunks.push(chunk);
      chunk = '';
    }
    chunk += (chunk ? '\n' : '') + line;
  }
  if (chunk) chunks.push(chunk);
  return chunks.map((value, i) => ({ name: i ? name + '（続き' + (i + 1) + '）' : name, value }));
}

export function premiumFormatIssues(payload) {
  const embeds = payload?.embeds;
  const embed = embeds?.[0];
  if (!Array.isArray(embeds) || embeds.length !== 1 || typeof embed?.title !== 'string' || !embed.title.trim()
      || !Array.isArray(embed.fields) || embed.fields.length !== NAMES.length
      || NAMES.some((name, i) => embed.fields[i]?.name !== name
        || typeof embed.fields[i].value !== 'string' || !embed.fields[i].value.trim())) {
    throw new Error('Expected one formatted Premium embed with the seven validated fields');
  }
  // JS string length counts UTF-16 code units, as it does in Premium.
  const issues = [];
  let size = embed.title.length + RESERVED;
  const fields = embed.fields.flatMap(budgetFields);
  if (fields.length > FIELD_COUNT_LIMIT) issues.push('続きの欄を含め' + fields.length + '項目で上限25項目を超えています');
  for (const { name, value } of fields) {
    size += name.length + value.length;
    if (value.length > FIELD_LIMIT) issues.push(name + 'は整形後' + value.length + '字で上限1,024字を超えています');
  }
  if (size > EMBED_LIMIT) issues.push('全体は予備を含め' + size + '字で上限6,000字を超えています');
  return issues;
}
