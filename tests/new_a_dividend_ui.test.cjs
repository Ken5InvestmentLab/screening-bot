const test = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { createRequire } = require('node:module');
const path = require('node:path');
const vm = require('node:vm');
const ui = path.resolve(__dirname, '../weak-early-beta-gate/scripts/new-a-ui-source');
const { analyticsReferenceMarkup } = require(path.join(ui, 'reference-analytics.cjs'));

function browser(name) {
  const file = path.join(ui, 'assets', name + '.js');
  const context = { module: { exports: {} }, require: createRequire(file), TextEncoder, URL };
  vm.runInNewContext(readFileSync(file, 'utf8'), context);
  return context.module.exports;
}
const { currentMarkup } = browser('owner-loader');
const presentation = browser('member-presentation');
const finite = browser('finite-controller');
const date = '2026-06-01';
const snapshot = {
  schema: 'NEW_A_OWNER_DAILY_DISPLAY_V1', audience: 'EXISTING_CLOUD_OWNER_ONLY',
  as_of: date, monitor_state: { watches: {} }, events: [], held_symbols: {},
};
const payment = {
  symbol: '1234', name: '試験 & <銘柄>', ex: '2026-03-30', entitledOn: '2026-03-27', pay: '2026-05-31',
  booked: date, shares: 100, yen: 12.5, amount: 1250,
};
const model = {
  period: ['2026-01-05', date], resolved: true, orders: [], open_positions: {}, trades: [],
  dividends: [payment, { ...payment, symbol: '4321', name: '別の日', pay: '2026-05-27', booked: '2026-05-27' }],
};

test('an earlier entitlement renders only on the date cash is booked, including after exit', () => {
  const html = currentMarkup([snapshot], [], { model });
  assert.match(html, /配当入金 <b>1件<\/b>/);
  assert.equal((html.match(/data-reference-kind="DIVIDEND"/g) || []).length, 1);
  assert.match(html, /試験 &amp; &lt;銘柄&gt;<\/strong><small>1234<\/small>/);
  assert.match(html, /受取配当[\s\S]*?\+1,250円/);
  assert.match(html, /12\.5円 × 100株/);
  assert.match(html, /権利付最終日<\/dt><dd>2026-03-27/);
  assert.doesNotMatch(html, /別の日|<銘柄>|data-member-fundamental|仮想開始価格/);
  for (const item of [[], [model.dividends[1]]]) {
    const zero = currentMarkup([snapshot], [], { model: { ...model, dividends: item } });
    assert.match(zero, /配当入金 <b>0件<\/b>/);
    assert.doesNotMatch(zero, /data-reference-kind="DIVIDEND"|1,250円/);
  }
  for (const patch of [{ dividends: undefined }, { resolved: false }, { period: ['2026-01-05', '2026-05-29'] }]) {
    const incomplete = currentMarkup([snapshot], [], { model: { ...model, ...patch } });
    assert.match(incomplete, /配当入金 <b>未確定<\/b>/);
    assert.doesNotMatch(incomplete, /data-reference-kind="DIVIDEND"|1,250円/);
  }
  assert.match(currentMarkup([snapshot], [], { modelPending: true }), /配当入金 <b>計算中<\/b>/);
});

test('new holdings do not overwrite or inherit a dividend and each payment has its own card', () => {
  const entry = { symbol: '1234', episode_id: 2, candidate_date: '2026-05-29', entry_date: date };
  const html = currentMarkup([snapshot], [], { model: {
    ...model, open_positions: { '1234': entry },
    dividends: [payment, { ...payment, ex: '2026-04-28' }],
  } });
  assert.match(html, /配当入金 <b>2件<\/b>/);
  assert.match(html, /data-daily-change="dividend\|1234\|2026-03-30"/);
  assert.match(html, /data-daily-change="dividend\|1234\|2026-04-28"/);
  assert.match(html, /仮想保有開始 <b>1件<\/b>/);
  assert.equal((html.match(/<article /g) || []).length, 3);
});

test('dividend cards participate in existing label, code and company sorting', () => {
  const card = (referenceKind, referenceSymbol, referenceName) => ({
    dataset: { referenceKind, referenceSymbol, referenceName },
  });
  const a = card('DIVIDEND','1234','C'), b = card('DIVIDEND','2345','A');
  const c = card('HOLD_ENDED','3456','B');
  for (const [order, expected] of [['kind',[c,a,b]], ['symbol',[a,b,c]], ['name',[b,c,a]]]) {
    assert.deepEqual(Array.from(presentation.sortReferenceCards([b,c,a], order)), expected);
  }
});

test('free dashboard stays locked and shared analytics only expose dividend totals', () => {
  const free = presentation.view({ mode: 'home', access: 'free', asOf: date, selected: 'medium', dashboard: model });
  assert.match(free, /member-locked-activity/);
  assert.doesNotMatch(free, /1234|4321|配当入金|試験/);
  const result = {
    ...model, watches: [], counts: {}, trial_policy: { id: 'balanced', exit_sessions: 5, daily_fill_cap: null },
    daily: [{ date, cash: 1003000, holdings_value: 0, equity_diagnostic: 1003000, positions: 0, unresolved: false }],
    yearly: [{ year: 2026, markedNetProfit: 3000, dividendIncome: 2500, fills: 2 }],
    metrics: { initialCash: 1000000, endEquity: 1003000, netProfit: 3000, realizedProfit: 500, unrealizedProfit: 0,
      dividendIncome: 2500, fills: 2, closed: 2, open: 0, unresolvedCount: 0 },
  };
  const html = analyticsReferenceMarkup({ result, preferences: finite.BASE }, finite);
  assert.match(html, /受取配当<\/dt><dd>2,500円/);
  assert.match(html, /評価損益<\/dt><dd>0円/);
  assert.match(html, /うち受取配当/);
  assert.match(html, /\["受取配当",2500\]/);
  assert.doesNotMatch(html, /1234|4321|試験|別の日/);
});

test('only the resolved holdings dashboard lists already booked payments, newest first', () => {
  const snapshotModel = {
    ...model,
    dividends: [...model.dividends].reverse(),
    metrics: { initialCash: 1000000, dividendIncome: 2500 },
    daily: [{ date, cash: 1002500, holdings_value: 0, equity_diagnostic: 1002500, positions: 0, unresolved: false, stale_marks: 0 }],
  };
  const dashboard = (result, asOf = date) => finite.renderHoldings({ result, preferences: finite.BASE }, { asOf });
  const html = dashboard(snapshotModel);
  assert.match(html, /<details class="cloud-table-details cloud-dividend-history"><summary>配当入金履歴（2件） <span class="cloud-dividend-total">合計 2,500円<\/span><\/summary>/);
  assert.doesNotMatch(html, /税引前/);
  assert.match(readFileSync(path.join(ui, 'frame.html'), 'utf8'), /\.cloud-dividend-history \.cloud-dividend-total\{[^}]*white-space:nowrap/);
  assert.match(html, /試験 &amp; &lt;銘柄&gt;（1234）/);
  assert.match(html, /12\.5円 × 100株/);
  assert.ok(html.indexOf('2026-06-01</td>') < html.indexOf('2026-05-27</td>'));
  assert.match(html, /現金資産 1,002,500円/);
  assert.doesNotMatch(dashboard({ ...snapshotModel, resolved: false }), /配当入金履歴|1234|4321/);
  assert.doesNotMatch(dashboard(snapshotModel, '2026-05-27'), /配当入金履歴|1234|4321/);
  assert.doesNotMatch(dashboard({ ...snapshotModel, dividends: [] }), /配当入金履歴/);
});
