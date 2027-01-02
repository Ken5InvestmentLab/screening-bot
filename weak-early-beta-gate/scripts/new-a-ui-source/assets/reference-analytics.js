/* Controls for verified shared analytics. Only aggregate simulation values are supplied. */
(function (global) {
  'use strict';

  const pageSize = 50;
  const number = value => value === null ? '未確定' : value.toLocaleString('ja-JP', { maximumFractionDigits: 2 });
  const status = unresolved => unresolved ? '保留' : '確定';
  // Retained overview markup carries already-formatted amounts. Round its
  // yen text and numeric equity ticks without changing data or graph geometry.
  const fractionalAmount = /[+-]?[\d,]+\.\d+/;
  const currency = new RegExp(fractionalAmount.source + '(?=円)', 'g');
  const axisAmount = new RegExp('^' + fractionalAmount.source + '$');
  const date = /^\d{4}-\d{2}-\d{2}$/;

  function isDailyRow(row) {
    return Array.isArray(row) && row.length === 6 && typeof row[0] === 'string' && date.test(row[0])
      && row.slice(1, 4).every(value => value === null || Number.isFinite(value))
      && (row[4] === null || (Number.isSafeInteger(row[4]) && row[4] >= 0))
      && typeof row[5] === 'boolean';
  }

  function dailyValues(text) {
    const { daily } = JSON.parse(text);
    if (!Array.isArray(daily) || !daily.every(isDailyRow)) {
      throw Error('invalid_reference_analytics');
    }
    return daily;
  }

  function roundYenText(root, wholeYen) {
    const round = text => wholeYen(Number(text.replaceAll(',', '')));
    for (const label of root.querySelectorAll('.kpi b, .scenario-stats dd, .cloud-annual-bars strong, td')) {
      if (!label.childElementCount) {
        const display = label.textContent.replace(currency, round);
        if (display !== label.textContent) label.textContent = display;
      }
    }
    for (const tick of root.querySelectorAll('svg.cloud-equity-chart text.axis-label')) {
      if (axisAmount.test(tick.textContent)) tick.textContent = round(tick.textContent);
    }
  }

  // Read the terms published with this overview, including older order limits.
  // Keep the original values if a retained layout cannot be split safely.
  function showPriceLimits(summary) {
    const fields = new Map(Array.from(summary.querySelectorAll('dt'), dt => [dt.textContent, dt]));
    const watch = fields.get('株価上限');
    const limits = fields.get('保有・注文上限');
    if (watch) watch.textContent = '監視開始日の終値';
    if (!watch || !limits) return;
    const lot = fields.get('株数・手数料');
    const shares = lot?.nextElementSibling?.textContent.match(/^([\d,]+)株・/);
    const caps = limits.nextElementSibling?.textContent.match(/^([\d,]+銘柄)・([\d,]+)円$/);
    if (!shares || !caps) return;
    const quantity = Number(shares[1].replaceAll(',', ''));
    const amount = Number(caps[2].replaceAll(',', ''));
    if (!Number.isSafeInteger(quantity) || quantity <= 0 || !Number.isSafeInteger(amount)
        || amount <= 0 || amount % quantity !== 0) return;

    function field(label, value) {
      const group = document.createElement('div');
      const dt = document.createElement('dt');
      const dd = document.createElement('dd');
      dt.textContent = label;
      dd.textContent = value;
      group.append(dt, dd);
      return group;
    }
    limits.textContent = '同時保有上限';
    limits.nextElementSibling.textContent = caps[1];
    summary.prepend(
      watch.parentElement, field('仮想買付日の始値', number(amount / quantity) + '円以下'),
      lot.parentElement, field('1注文の上限', caps[2] + '円'),
    );
  }

  function showEventResults(root, eventFilter) {
    for (const panel of root.querySelectorAll('[aria-labelledby="analytics-overview"], [aria-labelledby="analytics-latest-year"]')) {
      panel.classList.add('member-event-analytics');
      for (const label of panel.querySelectorAll('.kpi small')) {
        if (label.textContent === '株価のみの勝率') {
          label.title = '株価のみで判定　損益0円の引き分けを除外';
        } else if (label.textContent === '配当込み勝率' || label.textContent === '勝率') {
          label.title = '受取配当を含めて判定　損益0円の引き分けを除外';
        }
      }
    }
    const badge = document.createElement('span');
    badge.className = 'badge';
    badge.textContent = ['除外なし', '権利落ち日を除外', '決算跨ぎを除外', '権利落ち日・決算跨ぎを除外'][eventFilter];
    return badge;
  }

  // The Worker supplies only same-generation aggregate values. The baseline
  // is always the unfiltered result for the selected operating level.
  const yenFormat = value => Math.round(value).toLocaleString('ja-JP') + '円';
  const pctFormat = value => value.toLocaleString('ja-JP', { maximumFractionDigits: 2 }) + '%';
  const signed = (value, format) => (value > 0 ? '+' : value < 0 ? '−' : '') + format(Math.abs(value));
  const metricSpec = [
    ['純損益', 'yen', 1], ['年率換算損益率', 'pct', 1], ['配当込み勝率', 'pct', 1],
    ['株価のみの勝率', 'pct', 1], ['勝率', 'pct', 1], ['最大下落率', 'drawdown', -1],
    ['決済済み', 'count', 0], ['元本', 'yen', 0], ['期末純資産', 'yen', 1],
    ['確定損益', 'yen', 1], ['評価損益', 'yen', 1], ['受取配当', 'yen', 1],
    ['必要資金', 'yen', -1], ['仮想買付', 'count', 0], ['仮想保有', 'count', 0],
    ['監視開始', 'count', 0], ['支持反発', 'count', 0], ['平均騰落率', 'pct', 1], ['中央値', 'pct', 1],
    ['平均利益', 'yen', 1], ['平均損失', 'yen', 1], ['利益合計', 'yen', 1], ['損失合計', 'yen', 1],
    ['未解決', 'count', -1],
  ];

  function comparisonRows(selected, baseline) {
    const a = new Map(selected.metrics), b = new Map(baseline.metrics);
    const yearRate = (view, metrics) => {
      const initial = metrics.get('元本'), end = metrics.get('期末純資産');
      const days = (Date.parse(view.to + 'T00:00:00Z') - Date.parse(view.from + 'T00:00:00Z')) / 86400000;
      if (!view.resolved || !Number.isFinite(initial) || !Number.isFinite(end)
        || !(initial > 0) || !(end >= 0) || !(days > 0)) return null;
      return (end - initial) / initial * (365.2425 / days) * 100;
    };
    const rows = [];
    for (const [label, unit, direction] of metricSpec) {
      const key = label + (unit === 'pct' || unit === 'drawdown' ? '（%）' : '');
      const otherKey = label === '勝率' ? '配当込み勝率（%）' : key;
      if (label !== '年率換算損益率' && !a.has(key) && !(label === '受取配当' && b.has(key))) continue;
      let x = label === '年率換算損益率' ? yearRate(selected, a) : a.get(key);
      let y = label === '年率換算損益率' ? yearRate(baseline, b) : b.get(key);
      if (label === '勝率' && !b.has(key)) y = b.get(otherKey);
      if (label === '受取配当') {
        if (x === undefined && selected.resolved) x = 0;
        if (y === undefined && baseline.resolved) y = 0;
      }
      const valid = value => typeof value === 'number' && Number.isFinite(value);
      x = valid(x) ? (unit === 'drawdown' ? Math.abs(x) : x) : null;
      y = valid(y) ? (unit === 'drawdown' ? Math.abs(y) : y) : null;
      const delta = selected.resolved && baseline.resolved && x !== null && y !== null ? x - y : null;
      const quality = delta === null || Math.abs(delta) < 1e-9 || !direction ? 'neutral'
        : delta * direction > 0 ? 'positive' : 'negative';
      rows.push({ label, unit, selected: x, baseline: y, delta, quality });
    }
    return rows;
  }

  function comparisonChart(selected, baseline) {
    const a = new Map(selected.daily), b = new Map(baseline.daily);
    const dates = [...new Set([...a.keys(), ...b.keys()])].sort();
    const values = [...a.values(), ...b.values()].filter(Number.isFinite);
    if (!dates.length || !values.length) return null;
    const low = Math.min(...values), high = Math.max(...values);
    const x = i => 132 + i / Math.max(1, dates.length - 1) * 694;
    const y = n => high === low ? 145 : 240 - (n - low) / (high - low) * 190;
    const path = map => {
      let active = false;
      return dates.map((day, i) => {
        const value = map.get(day);
        if (!Number.isFinite(value)) { active = false; return ''; }
        const command = active ? 'L' : 'M';
        active = true;
        return command + x(i).toFixed(2) + ' ' + y(value).toFixed(2);
      }).join(' ');
    };
    const precision = high === low ? 0 : Math.min(4, Math.max(0, Math.ceil(-Math.log10((high - low) / 10000)) + 1));
    const axis = (n, pos) => '<text x="122" y="' + pos + '" text-anchor="end" class="axis-label">'
      + (n / 10000).toLocaleString('ja-JP', { maximumFractionDigits: precision }) + '</text>';
    const validDate = day => /^\d{4}-\d{2}-\d{2}$/.test(day) ? day : '';
    return '<svg class="scenario-chart cloud-equity-chart" viewBox="0 0 870 308" role="img" aria-label="選択条件と除外なしの純資産の日次推移">'
      + '<title>選択条件と除外なしの純資産の日次推移</title><text x="132" y="25" class="axis-label">純資産（万円）</text>'
      + '<path d="M132 49H826M132 242H826" fill="none" stroke="var(--line)"/>'
      + (high === low ? axis(high, 151) : axis(high, 55) + axis(low, 246))
      + '<path class="comparison-baseline" d="' + path(b) + '" fill="none" stroke="var(--muted)" stroke-width="2" stroke-dasharray="7 5"/>'
      + '<path class="equity-line" d="' + path(a) + '" fill="none" stroke="var(--blue)" stroke-width="2.4"/>'
      + '<text x="132" y="284" class="axis-label">' + validDate(dates[0]) + '</text>'
      + '<text x="826" y="284" text-anchor="end" class="axis-label">' + validDate(dates.at(-1)) + '</text></svg>';
  }

  function showComparison(root, eventFilter) {
    const source = root.querySelector('#new-a-reference-comparison');
    if (!source) return;
    let payload;
    try { payload = JSON.parse(source.content.textContent); } catch { source.remove(); return; }
    source.remove();
    const { selected, baseline } = payload;
    if (!selected || !baseline || selected.level !== baseline.level || selected.from !== baseline.from || selected.to !== baseline.to
      || ![selected, baseline].every(view => typeof view.resolved === 'boolean' && Array.isArray(view.metrics)
        && view.metrics.every(row => Array.isArray(row) && typeof row[0] === 'string'
          && (row[1] === null || Number.isFinite(row[1])))
        && Array.isArray(view.daily) && view.daily.length <= 20000
        && view.daily.every(row => Array.isArray(row) && /^\d{4}-\d{2}-\d{2}$/.test(row[0])
          && (row[1] === null || Number.isFinite(row[1]))))) return;
    const rows = comparisonRows(selected, baseline);
    const format = (unit, value) => value === null ? '未確定' : unit === 'yen' ? yenFormat(value)
      : unit === 'count' ? value.toLocaleString('ja-JP') + '件' : pctFormat(value);
    const deltaFormat = (unit, value) => value === null ? '未確定' : signed(value, n => unit === 'pct' || unit === 'drawdown'
      ? n.toLocaleString('ja-JP', { maximumFractionDigits: 2 }) + 'pt' : format(unit, n));
    const make = (tag, text, className) => {
      const element = document.createElement(tag);
      if (text !== undefined) element.textContent = text;
      if (className) element.className = className;
      return element;
    };
    const color = (element, quality) => {
      if (quality === 'positive') element.style.color = 'var(--good)';
      if (quality === 'negative') element.style.color = 'light-dark(#bc4253, #ff98a7)';
      return element;
    };
    const overview = root.querySelector('[aria-labelledby="analytics-overview"]');
    if (overview) {
      for (const card of overview.querySelectorAll('.kpi')) {
        const row = rows.find(r => r.label === card.querySelector('small')?.textContent);
        if (!row) continue;
        const prefix = row.unit === 'drawdown' ? '下落幅の差 ' : '除外なし比 ';
        const note = color(make('small', prefix, row.quality === 'neutral' ? '' : row.quality), row.quality);
        const value = make('span', deltaFormat(row.unit, row.delta));
        value.style.whiteSpace = 'nowrap';
        note.append(value); card.append(note);
      }
      const panel = make('section', undefined, 'panel');
      panel.setAttribute('aria-label', '除外なしとの比較');
      panel.append(make('h2', '除外なしとの比較'));
      panel.append(make('p', '同じ運用レベルの除外なしを基準にした差です。最大下落率は下落幅で比較します。内訳の差は表示値から計算します。', 'note'));
      const makeTable = list => {
        const wrap = make('div', undefined, 'table-wrap'), table = make('table', undefined, 'scenario-table');
        const head = make('thead'), header = make('tr');
        for (const title of ['項目', '選択条件', '除外なし', '差']) header.append(make('th', title));
        head.append(header); table.append(head);
        const body = make('tbody');
        for (const row of list) {
          const tr = make('tr');
          for (const [label, text, cls] of [
            ['項目', row.label, ''], ['選択条件', format(row.unit, row.selected), ''],
            ['除外なし', format(row.unit, row.baseline), ''],
            ['差', deltaFormat(row.unit, row.delta), row.quality === 'neutral' ? '' : row.quality],
          ]) {
            const cell = color(make('td', text, cls), cls); cell.dataset.label = label; tr.append(cell);
          }
          body.append(tr);
        }
        table.append(body); wrap.append(table);
        return wrap;
      };
      const primary = rows.filter(row => ['純損益', '年率換算損益率', '配当込み勝率', '株価のみの勝率',
        '勝率', '最大下落率', '決済済み'].includes(row.label));
      const detailRows = rows.filter(row => !primary.includes(row));
      panel.append(makeTable(primary));
      if (detailRows.length) {
        const details = make('details', undefined, 'cloud-kpi-detail');
        details.append(make('summary', '成績の内訳の差'), makeTable(detailRows));
        panel.append(details);
      }
      const chartPanel = root.querySelector('[aria-labelledby="analytics-equity"]');
      (chartPanel || overview).after(panel);
    }
    const chart = root.querySelector('#new-a-daily-chart');
    const chartPanel = root.querySelector('[aria-labelledby="analytics-equity"]');
    if (chart && chartPanel) {
      const graphic = comparisonChart(selected, baseline);
      if (graphic) chart.innerHTML = graphic;
      const legend = make('div', undefined, 'cloud-meta');
      legend.setAttribute('aria-label', 'グラフの凡例');
      const selectedLabel = ['除外なし', '権利落ち日を除外', '決算跨ぎを除外', '権利落ち日・決算跨ぎを除外'][eventFilter] || '選択条件';
      for (const [label, style] of [[selectedLabel, 'solid'], ['除外なし', 'dashed']]) {
        const item = make('span');
        const swatch = make('span');
        swatch.setAttribute('aria-hidden', 'true');
        swatch.style.cssText = 'display:inline-block;width:22px;margin-right:6px;border-top:3px ' + style + ' '
          + (style === 'solid' ? 'var(--blue)' : 'var(--muted)');
        item.append(swatch, document.createTextNode(label)); legend.append(item);
      }
      chart.before(legend);
    }
  }

  function mount(root, loadDaily, eventFilter = null, showFilter = true) {
    root.querySelector('section[aria-labelledby="analytics-export"]')?.remove();
    showComparison(root, eventFilter);
    // The retained overview predates display-only account settings. Update the
    // member presentation without changing the published simulation or Free view.
    const badge = eventFilter === null ? null : showEventResults(root, eventFilter);
    const summary = root.querySelector('#cloud-applied-summary');
    const conditions = summary?.closest('details');
    const heading = conditions?.querySelector('summary');
    if (heading) {
      heading.textContent = '成績の試算条件';
      showPriceLimits(summary);
      conditions.querySelector('a[href="./weak_early_beta_settings.html"]')?.remove();
      if (badge) {
        if (showFilter) heading.after(badge);
        const split = root.querySelector('#new-a-trial-summary')?.querySelector('br');
        const line = split?.nextSibling;
        if (line?.nodeType === 3 && line.textContent.startsWith('新規買付は前月末')) {
          const note = document.createElement('p');
          note.className = 'note';
          note.append(line);
          split.remove();
          (showFilter ? badge : heading).after(note);
        }
      } else {
        const explanation = document.createElement('p');
        explanation.className = 'note';
        explanation.textContent = 'この成績は全会員共通の条件で試算しています。表示設定を変更しても成績は変わりません。';
        heading.after(explanation);
      }
    }
    const { wholeYen } = global.NewAMemberPresentation;
    roundYenText(root, wholeYen);
    const yen = value => value === null ? '未確定' : wholeYen(value) + '円';
    const format = [value => value, yen, yen, yen, number, status];
    const source = root.querySelector('#new-a-reference-daily-values');
    const table = root.querySelector('#new-a-daily-table table');
    const more = root.querySelector('#new-a-daily-more');
    if (!table?.tBodies[0] || !more) return;
    const labels = Array.from(table.tHead?.rows[0]?.cells ?? [], cell => cell.textContent);
    if (labels.length !== format.length) return;

    const body = table.tBodies[0];
    let daily = source?.content ? dailyValues(source.content.textContent) : null;
    source?.remove();
    function appendPage() {
      if (!daily) return;
      const shown = body.rows.length;
      const fragment = document.createDocumentFragment();
      for (const row of daily.slice(shown, shown + pageSize)) {
        const entry = document.createElement('tr');
        format.forEach((transform, index) => {
          const cell = document.createElement('td');
          cell.dataset.label = labels[index];
          cell.textContent = transform(row[index]);
          entry.append(cell);
        });
        fragment.append(entry);
      }
      body.append(fragment);
      more.hidden = body.rows.length >= daily.length;
    }
    more.addEventListener('click', appendPage);
    if (daily || !loadDaily) return;

    const details = table.closest('details');
    if (!details) return;
    more.hidden = true;
    const message = document.createElement('p');
    message.setAttribute('role', 'status');
    const retry = document.createElement('button');
    retry.type = 'button';
    retry.className = 'settings-secondary';
    retry.textContent = '再試行';
    retry.hidden = true;
    details.append(message, retry);

    let pending = false;
    async function openDaily() {
      if (!details.open || pending || daily) return;
      pending = true;
      message.textContent = '日次表を読み込み中…';
      retry.hidden = true;
      try {
        const text = await loadDaily();
        if (text === null) return;
        daily = dailyValues(text);
        appendPage();
        message.remove();
        retry.remove();
      } catch {
        message.textContent = '日次表を読み込めませんでした。';
        retry.hidden = false;
      } finally {
        pending = false;
      }
    }
    details.addEventListener('toggle', openDaily);
    retry.addEventListener('click', openDaily);
    if (details.open) void openDaily();
  }

  global.NewAReferenceAnalytics = { mount, comparisonRows, comparisonChart };
})(globalThis);
