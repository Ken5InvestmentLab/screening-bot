/* The Worker grants the dashboard view and checks every data request. */
(function (g) {
  'use strict';
  const base = '/api/cloud/new-a-view/';
  const accessDenied = 'アクセス権を確認してください';
  const unavailable = '現在読み込めません';
  const changed = 'データが更新されました。再試行してください。';
  const presets = new Set(['defensive', 'medium', 'return_priority']);
  const defaultPreset = 'return_priority';
  const historyPartSize = 100;
  // The account's operating choices are independent of push enrollment.
  const notificationControlsEnabled = false;
  const eventExclusionControlsEnabled = false;
  const filterHeader = 'x-cloud-event-filter';
  const filterKey = ':exclude-events-v1';
  // Capability is established by the Worker response, never by the JSON body.
  const eventSources = new WeakSet();
  const defaultDisplay = { theme: 'dark', font_size: null, page_size: null };
  const isToken = value => typeof value === 'string' && /^[a-f0-9]{64}$/.test(value);
  const requiresLogin = response => response.type === 'opaqueredirect' || response.status === 401;
  const denied = response => requiresLogin(response) || response.status === 403;
  async function request(path, options = {}, consume = response => response) {
    const { signal: parent, timeout = 12000, ...init } = options;
    const controller = new AbortController();
    const fallback = typeof g.AbortSignal?.timeout === 'function' ? null : new AbortController();
    const deadline = fallback ? fallback.signal : g.AbortSignal.timeout(timeout);
    const timer = fallback ? g.setTimeout(() => fallback.abort(Error(unavailable)), timeout) : null;
    const abort = () => controller.abort(parent?.aborted ? parent.reason : deadline.reason);
    let rejectAborted;
    const aborted = new Promise((_, reject) => {
      rejectAborted = () => reject(controller.signal.reason ?? Error(unavailable));
    });
    controller.signal.addEventListener('abort', rejectAborted, { once: true });
    parent?.addEventListener('abort', abort, { once: true });
    deadline.addEventListener('abort', abort, { once: true });
    if (parent?.aborted) abort();
    try {
      // Keep the deadline active through the response body, not just its headers.
      return await Promise.race([
        fetch(base + path, { credentials: 'same-origin', cache: 'no-store', redirect: 'manual', ...init,
          signal: controller.signal }).then(consume),
        aborted,
      ]);
    } catch (error) {
      // Older browsers may reject an expired fetch with a generic AbortError.
      if (deadline.aborted && !parent?.aborted) throw Object.assign(Error(unavailable), { name:'TimeoutError' });
      throw error;
    } finally {
      if (timer !== null) g.clearTimeout(timer);
      parent?.removeEventListener('abort', abort);
      deadline.removeEventListener('abort', abort);
      controller.signal.removeEventListener('abort', rejectAborted);
    }
  }
  function matchesFilter(response, { eventFilter = 0, eventFiltersReady = false }) {
    const echoed = response.headers?.get(filterHeader) ?? null;
    return echoed === null ? !eventFiltersReady && eventFilter === 0 : echoed === String(eventFilter);
  }

  async function read(path, options = {}) {
    const { signal, generation, session, eventFilter = 0 } = options;
    const headers = {};
    const market = path !== 'preferences';
    if (market) {
      if (!Number.isInteger(eventFilter) || eventFilter < 0 || eventFilter > 3) throw Error(unavailable);
      headers[filterHeader] = String(eventFilter);
    }
    if (session) headers['x-cloud-member-session'] = session;
    if (generation) headers['x-cloud-generation'] = generation;
    return request(path, { signal, headers }, async response => {
      if (response.status === 409) throw Error(changed);
      if (denied(response)) {
        const error = Error(accessDenied);
        error.requiresLogin = requiresLogin(response);
        throw error;
      }
      if (!response.ok) {
        const error = Error(unavailable);
        error.missing = response.status === 404;
        error.status = response.status;
        throw error;
      }
      if (market && !matchesFilter(response, options)) throw Error(changed);
      const payload = await response.json();
      if (market && response.headers?.has(filterHeader) && payload && typeof payload === 'object') {
        eventSources.add(payload);
      }
      return payload;
    });
  }
  g.NewAMemberTransport = {
    history: (page, options) => read('history.json?page=' + page + (options?.preset ? '&preset=' + encodeURIComponent(options.preset) : ''), options),
    fundamental: (item, options) => read('fundamental.json?item=' + encodeURIComponent(item), options),
    reference: (item, options) => read('reference.json?item=' + encodeURIComponent(item), options),
    dashboard: options => read('dashboard.json', options),
    analytics: options => read('analytics.json', options),
    chart: (preset, options) => read('chart.json?preset=' + encodeURIComponent(preset), options),
    personal: options => read('personal.json', options),
    preferences: options => read('preferences', options),
  };
  if (typeof document === 'undefined') return;

  const status = document.getElementById('member-state');
  const retry = document.getElementById('member-retry');
  const out = document.getElementById('member-content');
  const invite = document.getElementById('member-invite');
  const finalWeekMs = 7 * 24 * 60 * 60 * 1000;
  function showInvite(phase = '') {
    if (!invite || invite.dataset.phase === phase) return;
    invite.dataset.phase = phase;
    invite.hidden = !phase;
    if (!phase) return invite.replaceChildren();
    const ended = phase === 'ended';
    const free = phase === 'free';
    const title = free ? '無料会員の閲覧範囲' : ended ? 'オープンβテストは終了しました'
      : 'オープンβテストは<wbr>1月19日 23:59まで';
    const scope = free || ended ? '無料で見られるのは' : 'テスト終了後に無料で見られるのは';
    const notice = phase === 'guest' || ended ? '<wbr>（天底極致サーバーへの<wbr>参加が必要です）' : '';
    const discord = free ? '' : phase === 'member'
      ? '<a href="https://discord.com/channels/1479418833352785944/1495976453869670430" target="_blank" rel="noopener noreferrer">Discordで使い方を見る</a>'
      : '<a href="https://discord.gg/PX3cCQTxAz" target="_blank" rel="noopener noreferrer">'
        + (ended ? '天底極致サーバーに参加' : 'Discordで最新情報をチェック') + '</a>';
    const purchase = free ? '' : '<a class="member-purchase" href="/purchase" target="_blank" rel="noopener noreferrer">Premiumの内容を見る</a>';
    invite.innerHTML = '<div class="member-scope"><strong>' + title + '</strong>'
      + '<span>' + scope + '<wbr>過去の成績と<wbr>決済済みの取引履歴のみです' + notice + '</span>'
      + '<span>監視銘柄や仮想保有は<wbr>プレミアム会員限定' + (ended || free ? 'です' : 'になります') + '</span></div>'
      + purchase + '<div class="member-links">' + discord
      + '<details><summary>購入済みの方へ</summary>'
      + '<ol><li><a href="https://whop.com/scoring-bot/exp_OLR9SbHutHXoVd/app/" target="_blank" rel="noopener noreferrer">WhopのDiscord連携画面を開く</a></li>'
      + '<li>Cloudと同じDiscordアカウントを選び「Claim Access」を押す<br>一覧にない場合は「Add Account」で追加できます</li>'
      + '<li>Cloudに戻ってページを再読み込みする</li></ol></details></div>';
  }
  let selected = defaultPreset;
  let excludedEvents = 0;
  let accountChoice = null;
  let legacyPreferences = false;
  let resumingChoice = null;
  let presetStorageKey = null;
  let page = 1;
  let historyOffset = 0;
  let display = defaultDisplay;
  let displayRevision = -1;
  let updateHistorySize;
  const systemTheme = g.matchMedia?.('(prefers-color-scheme: dark)');
  let snapshot = null;
  let publicationCheck = null;
  let lastPublicationCheck = 0;
  let newerPublication = false;
  let pendingSearch = null;
  let memberSession = null;
  let memberAccess = null;
  let attempt;
  let accessCheck;
  let accessController;
  let campaign = null;
  let pendingBoundary = null;
  let fundamentalPage = null;
  let openFundamental = null;
  let historySearch = null;
  let historyObserver = null;
  let historyAttempt = null;
  const initialHistoryQuery = { symbol: '', from: '', through: '', order: 'newest' };
  let historyQuery = { ...initialHistoryQuery };
  const referenceTags = new Set(('article section div h2 h3 h4 h5 p span small strong b em abbr details summary '
    + 'dl dt dd ol ul li table thead tbody tfoot caption tr th td colgroup col time button a br '
    + 'svg g line polyline path rect text title desc defs clippath circle polygon ellipse lineargradient stop template').split(' '));

  // Session tags identify the real account and role. A temporary view can change
  // without changing that identity. Only /session can grant the next view.
  function campaignWindow(headers, access, requestedAt) {
    const start = headers.get('x-cloud-campaign-start');
    const end = headers.get('x-cloud-campaign-end');
    const now = headers.get('x-cloud-campaign-now');
    const guest = headers.get('x-cloud-campaign-view-only');
    if ([start, end, now, guest].every(value => value === null)) return null;
    const active = Number(now) >= Number(start);
    if (![start, end, now].every(value => /^\d{13}$/.test(value)) || Number(start) >= Number(end)
      || Number(now) >= Number(end) || active !== (access === 'premium')
      || (guest !== null && (guest !== 'true' || !active))) throw Error(unavailable);
    // Exclude the full round trip from the remaining grant. Never use the
    // device's wall clock to decide whether the campaign is active.
    const elapsed = Math.max(0, clock() - requestedAt);
    const remaining = active ? Number(end) - Number(now) - elapsed : Number(start) - Number(now);
    if (remaining <= 0) throw Error(unavailable);
    const finalWeek = active && Number(end) - Number(now) <= finalWeekMs;
    return { active, finalWeek, viewOnly: guest === 'true', remaining, latency: active ? elapsed : 0 };
  }

  function clock() {
    return g.performance?.now() ?? Date.now();
  }

  function watchCampaign(next) {
    if (campaign?.timer !== undefined) g.clearTimeout(campaign.timer);
    campaign = next;
    if (!next) return;
    // One month exceeds the maximum delay of a browser timer. A long wait
    // is split locally; there is no extra polling or client-side upgrade.
    function schedule(remaining) {
      const delay = Math.min(remaining, 0x7fffffff);
      next.timer = g.setTimeout(() => {
        if (campaign !== next) return;
        if (remaining > delay) return schedule(remaining - delay);
        renewView(next.latency);
      }, Math.ceil(delay));
    }
    schedule(next.remaining);
  }

  function renewView(latency = 0) {
    const previous = { session: memberSession, active: Boolean(campaign?.active) };
    clearDisplay(unavailable);
    pendingBoundary = previous;
    // Clear early, but ask for the new view only after the server has crossed
    // the boundary, even if the previous session request was slow.
    if (document.visibilityState !== 'visible') return;
    if (latency <= 0) { void load(); return; }
    g.setTimeout(() => {
      if (pendingBoundary === previous && document.visibilityState === 'visible' && !attempt) void load();
    }, Math.ceil(latency));
  }

  async function optionalReference(item, options) {
    let result;
    try {
      result = await g.NewAMemberTransport.reference(item, options);
    } catch (error) {
      if (error.missing) return null;
      throw error;
    }
    if (!g.NewAMemberPresentation.referencePayload(result, item)) throw Error(unavailable);
    return result;
  }

  function referenceLink(href) {
    if (href === './weak_early_beta_settings.html' || /^#[a-z][a-z0-9_-]*$/i.test(href)) return true;
    return /^https:\/\/jp\.tradingview\.com\/chart\/\?symbol=TSE(?:%3A|:)[0-9A-Z]{4}$/.test(href);
  }

  function verifiedReference(markup, asOf, { aggregatesOnly = false } = {}) {
    const template = document.createElement('template');
    template.innerHTML = markup;
    const items = new Map();
    const ids = new Set();
    for (const element of template.content.querySelectorAll('*')) {
      const tag = element.localName.toLowerCase();
      const id = element.id;
      if (!referenceTags.has(tag) || (id && (ids.has(id) || /^(?:member-|cloud-settings-|cloud-help-)/.test(id)
        || id === 'history' || id === 'detection-table'))) throw Error(unavailable);
      if (id) ids.add(id);
      if (tag === 'template' && (id !== 'new-a-reference-daily-values' || element.content.children.length)) {
        throw Error(unavailable);
      }
      for (const { name, value } of element.attributes) {
        if (/^(?:on|src)|^(?:action|form|formaction|ping|xlink:href|background|autofocus|is)$/i.test(name)
          || (name === 'href' && (tag !== 'a' || !referenceLink(value)
            || (aggregatesOnly && !value.startsWith('#'))))
          || (name === 'target' && (tag !== 'a' || value !== '_blank'))
          || (/@import|url\s*\(/i.test(value) && !/^url\(#[a-z][a-z0-9_-]*\)$/i.test(value))) throw Error(unavailable);
      }
      if (element.hasAttribute('data-member-fundamental')) {
        const item = element.dataset.memberFundamental;
        const row = g.NewAMemberPresentation.fundamentalSelector(item);
        if (aggregatesOnly || tag !== 'button' || !row || row.date > asOf) throw Error(unavailable);
        items.set(item, row);
      }
    }
    if (!aggregatesOnly) expandStockDetails(template.content);
    if (!aggregatesOnly && markup.includes('data-reference-cards')) expandStockCards(template.content);
    if (!aggregatesOnly) {
      addHoldingProfitTotal(template.content);
      acknowledgeSourceHolds(template.content,asOf);
      normalizeCurrentStockLayout(template.content);
    }
    return { fragment: template.content, items };
  }

  function expandStockDetails(fragment) {
    for (const detail of fragment.querySelectorAll('details.cloud-stock-detail')) {
      if (!detail.matches?.('details.cloud-stock-detail')) continue;
      const panel = document.createElement('div');
      panel.className = 'cloud-stock-detail';
      panel.append(...Array.from(detail.childNodes).filter(node => node.localName !== 'summary'));
      detail.replaceWith(panel);
    }
  }

  // Arrange verified retained markup in the browser without rewriting its source data.
  function normalizeCurrentStockLayout(fragment) {
    const doc = fragment.ownerDocument || document;
    const labelOf = stat => stat.querySelector(':scope > dt')?.textContent.trim();
    const fields = { '対象日終値':'current', '仮想開始価格':'entry', '開始価格（参考）':'entry',
      '仮想買付日':'entry-date', '仮想保有株数':'shares', '仮想決済株数':'shares', '仮想決済予定日':'planned', '検出日終値':'signal',
      '仮想保有 評価損益':'outcome', '仮想決済 成績':'outcome', '個別成績':'outcome' };
    const order = ['current','signal','entry','entry-date','shares','planned','settled','outcome'];
    const compact = value => value.replace(/[+\s,（）()]/g, '').replace(/−/g, '-');
    const statFrom = (label, nodes, field) => {
      const stat=doc.createElement('div'),dt=doc.createElement('dt'),dd=doc.createElement('dd');
      dt.textContent=label;
      dd.append(...nodes);
      stat.dataset.stockField=field;
      stat.append(dt,dd);
      return stat;
    };
    const arrange = (detail, authoritative, kind) => {
      const tradeCard = ['HOLD_STARTED','HOLD_SKIPPED','HOLD_ENDED','FORCED_EXIT'].includes(kind);
      const stats=detail.querySelector(':scope > dl.scenario-stats');
      if (!stats) return;
      for (const stat of Array.from(stats.children)) {
        const label=labelOf(stat),dd=stat.querySelector(':scope > dd');
        if (fields[label]) stat.dataset.stockField=fields[label];
        // Daily trade cards pair the target close with the actual or reference entry.
        // Current holdings and watch tables keep their full set of dates and prices.
        if (tradeCard && (label==='検出日終値' || label==='仮想決済日')) {
          stat.remove();
          continue;
        }
        if (label==='個別成績' && (dd?.textContent.trim()==='未確定'
            || (tradeCard && dd?.textContent.trim()==='仮想保有中・評価未確認'
              && authoritative?.textContent.trim()==='未確認'))) {
          stat.remove();
          continue;
        }
        if (!authoritative || !dd || !['仮想保有 評価損益','仮想決済 成績'].includes(label)) continue;
        const dates=Array.from(dd.children).filter(node=>node.localName==='small' && /^\d{4}-\d{2}-\d{2}$/.test(node.textContent.trim()));
        const value=Array.from(dd.childNodes).filter(node=>!dates.includes(node)).map(node=>node.textContent).join('');
        if (!value.includes('円') || compact(value)!==compact(authoritative.textContent)) continue;
        if (dates.length && !tradeCard) {
          stat.querySelector(':scope > dt').textContent='仮想決済日';
          dd.replaceChildren(...dates.flatMap(node=>Array.from(node.childNodes)));
          stat.dataset.stockField='settled';
        } else stat.remove();
      }
      const children=Array.from(stats.children);
      children.sort((a,b)=>{
        const rank=node=>order.includes(node.dataset.stockField)?order.indexOf(node.dataset.stockField):order.length;
        return rank(a)-rank(b);
      });
      stats.append(...children);
    };
    const normalizeRow = (row, holding) => {
      if (row.localName!=='tr' || !row.cells || row.classList.contains('cloud-current-row')) return;
      const cells=Array.from(row.cells);
      if (cells.length!==(holding?4:3)) return;
      const first=cells[0],stock=doc.createElement('div');
      stock.className='cloud-current-stock';
      const detail=row.querySelector('.cloud-stock-detail') || doc.createElement('div');
      detail.classList.add('cloud-stock-detail');
      stock.append(...Array.from(first.childNodes).filter(node=>node!==detail));
      first.replaceChildren(stock);
      first.setAttribute('colspan',String(cells.length));
      let stats=detail.querySelector(':scope > dl.scenario-stats');
      if (!stats) {
        stats=doc.createElement('dl');
        stats.className='scenario-stats';
        detail.prepend(stats);
      }
      let authoritative=null;
      if (holding) {
        const result=doc.createElement('div'),label=doc.createElement('small');
        result.className='cloud-current-result';
        label.textContent=cells[1].getAttribute('data-label') || '評価損益';
        result.append(label,...Array.from(cells[1].childNodes));
        first.append(result);
        authoritative=result.querySelector('.cloud-pnl');
        const entry=Array.from(stats.children).find(stat=>fields[labelOf(stat)]==='entry');
        const sameEntryDate=Array.from(entry?.querySelectorAll('small') || []).some(node=>node.textContent.trim()===cells[2].textContent.trim());
        if (!sameEntryDate) stats.append(statFrom('仮想買付日',Array.from(cells[2].childNodes),'entry-date'));
        stats.append(statFrom('仮想決済予定日',Array.from(cells[3].childNodes),'planned'));
      } else {
        const meta=doc.createElement('dl');
        meta.className='cloud-current-meta';
        meta.append(statFrom('監視開始日',Array.from(cells[1].childNodes),'watch-start'));
        first.append(meta);
        // Preserve any non-detail status metadata from the former third cell.
        first.append(...Array.from(cells[2].childNodes).filter(node=>node!==detail));
      }
      first.append(detail);
      for (const cell of cells.slice(1)) cell.remove();
      row.classList.add('cloud-current-row');
      arrange(detail,authoritative);
    };
    for (const row of fragment.querySelectorAll('#new-a-model-holdings [data-finite-table="holdings"] tbody > tr')) normalizeRow(row,true);
    for (const row of fragment.querySelectorAll('[aria-labelledby="new-a-watch-heading"] tr[data-current-watch]')) normalizeRow(row,false);
    for (const card of fragment.querySelectorAll('.cloud-stock-grid > article')) {
      if (card.localName!=='article') continue;
      card.querySelector(':scope > .cloud-stock')?.classList.add('cloud-current-stock');
      const result=card.querySelector(':scope > .cloud-card-pnl');
      result?.classList.add('cloud-current-result');
      const detail=card.querySelector(':scope > .cloud-stock-detail');
      if (detail) arrange(detail,result?.querySelector('.cloud-pnl'),card.getAttribute('data-reference-kind'));
    }
  }

  function acknowledgeSourceHolds(fragment) {
    const watch=fragment.querySelector('[aria-labelledby="new-a-watch-heading"]');
    const details=watch?.querySelector(':scope > details.cloud-table-details');
    const excluded=new Set();
    const codeOf=row=>Array.from(row.cells[0]?.querySelectorAll('small')??[],e=>e.textContent.trim()).find(v=>/^[0-9A-Z]{4}$/.test(v))??(/^[0-9A-Z]{4}$/.test(row.cells[0]?.textContent.trim()??'')?row.cells[0].textContent.trim():null);
    for(const row of details?.querySelectorAll('tbody tr')??[]){
      if(/上場廃止|取引制限/.test(row.cells[1]?.textContent??'')){const code=codeOf(row);if(code)excluded.add(code);}
    }
    // Acknowledging a hold never promotes an excluded security into monitoring.
    for(const row of watch?.querySelectorAll('tr[data-current-watch]')??[]){
      if(excluded.has(codeOf(row)))row.remove();
    }
    if(details?.querySelector('summary')?.textContent?.startsWith('データ保留 '))details.remove();
    for(const badge of fragment.querySelectorAll('#new-a-current .badge')){
      if((badge.textContent??'').startsWith('データ保留 '))badge.remove();
    }
    for(const badge of watch?.querySelectorAll('.cloud-status-held')??[])badge.remove();
  }

  function addHoldingProfitTotal(fragment) {
    const section=fragment.querySelector('#new-a-model-holdings');
    const table=section?.querySelector('[data-finite-table="holdings"]');
    const note=section?.querySelector(':scope > p.note');
    if(!table || !note || section.querySelector('[data-member-holdings-total]'))return;
    const values=Array.from(table.querySelectorAll('tbody td[data-label="評価損益"]'),cell=>cell.textContent);
    const amount=g.NewAMemberPresentation.holdingProfitTotal(values);
    const row=document.createElement('div');
    row.className='cloud-section-head';
    note.replaceWith(row);
    const total=document.createElement('p');
    total.className='cloud-meta';
    total.setAttribute('data-member-holdings-total','');
    total.append('合計含み損益 ');
    const value=document.createElement('strong');
    value.className=amount>0?'positive':amount<0?'negative':'';
    value.textContent=amount===null?'未確認':(amount>0?'+':'')+amount.toLocaleString('ja-JP')+'円';
    total.append(value);
    row.append(note,total);
  }

  // Saved and future canonical references share this member presentation.
  // MONITOR_RESET closes a detector episode, not necessarily a live watch.
  // Keep the actual WATCH_TERMINAL card and omit that internal bookkeeping.
  function expandStockCards(fragment) {
    for (const label of fragment.querySelectorAll('.cloud-transition--watch-end')) {
      const text = Array.from(label.childNodes).filter(node => node.nodeType === 3).map(node => node.textContent).join('').trim();
      if (text === '仮想保有開始見送り') label.classList.replace('cloud-transition--watch-end', 'cloud-transition--entry-skipped');
    }
    for (const card of fragment.querySelectorAll('.cloud-stock-grid > article')) {
      if (card.dataset.referenceKind === 'MONITOR_RESET') {
        card.remove();
        continue;
      }
      if (card.dataset.referenceKind === 'ENTRY_CANDIDATE') {
        let state = card.querySelector(':scope > .cloud-entry-state');
        const label = card.querySelector(':scope > .badge') || state?.querySelector('.badge');
        if (label) label.classList.add('cloud-transition', 'cloud-transition--entry-candidate');
        let note = card.querySelector(':scope > [data-entry-plan]') || state?.querySelector('[data-entry-plan]');
        if (!note) {
          note = document.createElement('p');
          note.className = 'note';
          note.dataset.entryPlan = 'UNCONFIRMED';
          card.insertBefore(note, card.querySelector(':scope > .cloud-stock-detail'));
        }
        const message = g.NewAMemberPresentation.entryPlanMessage(note.dataset.entryPlan);
        note.classList.add('cloud-entry-plan');
        note.replaceChildren(document.createTextNode(message.title + (message.reason ? '：' + message.reason : '')));
        if (!state) {
          state = document.createElement('div');
          state.className = 'cloud-entry-state';
          card.insertBefore(state, label || note);
        }
        if (label) state.append(label);
        state.append(note);
        for (const common of card.querySelectorAll(':scope > p.note')) {
          if (common !== note && common.textContent.trim().startsWith('開始条件：')) common.remove();
        }
      }
      if (card.dataset.referenceKind === 'OTHER') {
        const labels = Array.from(card.querySelectorAll('.cloud-transition')).map(label => label.textContent.trim());
        const known = [['FORCED_EXIT','強制決済'],['HOLD_ENDED','仮想保有終了'],['HOLD_STARTED','仮想保有開始'],
          ['WATCH_STARTED','監視開始'],['WATCH_TERMINAL','監視終了']];
        card.dataset.referenceKind = known.find(([, label]) => labels.includes(label))?.[0] ?? 'OTHER';
      }
      for (const detail of card.querySelectorAll('details.cloud-stock-detail')) {
        const panel = document.createElement('div');
        panel.className = detail.className;
        panel.append(...Array.from(detail.childNodes).filter(node => node.localName !== 'summary'));
        detail.replaceWith(panel);
      }
    }
    for (const group of fragment.querySelectorAll('.cloud-reference-events')) {
      const grids = Array.from(group.querySelectorAll('[data-reference-cards]'));
      if (!grids.length) continue;
      const cards = grids.flatMap(grid => Array.from(grid.children).filter(card => card.localName === 'article'));
      const grid = grids[0];
      grid.replaceChildren(...g.NewAMemberPresentation.sortReferenceCards(cards, 'kind'));
      if (!cards.length) {
        const empty = document.createElement('p');
        empty.className = 'cloud-empty';
        empty.textContent = '対象の銘柄はありません';
        grid.append(empty);
      }
      for (const extra of grids.slice(1)) extra.remove();
      for (const other of group.querySelectorAll('.cloud-other-events')) other.remove();
      const heading = group.querySelector(':scope > h3');
      if (heading) heading.textContent = '銘柄一覧';
      group.querySelector(':scope > [data-common-entry-rules]')?.remove();
      // Read the rule from this exact dashboard. Before V6 both attributes are absent.
      const { baseShares, orderCapYen, maxPositions, exitSessions, monthlySizing } = group.dataset ?? {};
      if (monthlySizing !== undefined && monthlySizing !== 'true') throw Error('entry_rule_invalid');
      const pending = monthlySizing === 'true' && baseShares === undefined && orderCapYen === undefined;
      const entryRule = [baseShares,orderCapYen,maxPositions,exitSessions,monthlySizing].every(value => value === undefined) ? null
        : { base_shares: pending ? null : Number(baseShares), per_order_cap_yen: pending ? null : Number(orderCapYen),
            monthly_sizing: monthlySizing === 'true',
            ...(maxPositions !== undefined || exitSessions !== undefined
              ? {max_positions:Number(maxPositions),exit_sessions:Number(exitSessions)} : {}) };
      group.insertAdjacentHTML('afterbegin', g.NewAMemberPresentation.entryRulesMarkup(selected, entryRule));
      // Use this group's published next order. Existing positions and historical
      // fallback amounts are not the planned size of a candidate.
      for (const card of cards) {
        if (card.dataset.referenceKind !== 'ENTRY_CANDIDATE') continue;
        const stats = card.querySelector(':scope > .cloud-stock-detail > dl.scenario-stats');
        if (!stats) continue;
        stats.querySelector(':scope > [data-planned-shares]')?.remove();
        const plan = card.querySelector(':scope > .cloud-entry-state > [data-entry-plan]')?.dataset.entryPlan;
        if (!['PLANNED_CONDITIONAL', 'DAILY_CAP_STANDBY', 'UNCONFIRMED'].includes(plan)) continue;
        const shares = plan === 'UNCONFIRMED' ? null : entryRule?.base_shares;
        const amount = Number.isSafeInteger(shares) && shares > 0 ? shares.toLocaleString('ja-JP') + '株' : '未定';
        const field = document.createElement('div');
        field.dataset.stockField = 'shares';
        field.dataset.plannedShares = '';
        const label = document.createElement('dt');
        label.textContent = plan === 'DAILY_CAP_STANDBY' ? '補欠採用時の株数' : '保有予定株数';
        const value = document.createElement('dd');
        value.textContent = amount;
        field.append(label, value);
        stats.append(field);
      }
      const labelOrder = group.querySelector('[data-reference-sort="kind"]');
      if (labelOrder) labelOrder.textContent = 'ラベル順';
    }
    for (const section of fragment.querySelectorAll('[aria-labelledby="new-a-events-heading"]')) {
      const summary = section.querySelector(':scope > .cloud-transition-summary');
      if (!summary || !section.querySelector('[data-reference-cards]') || summary.querySelector('.cloud-transition--entry-candidate')) continue;
      const count = section.querySelectorAll('[data-reference-cards] > article[data-reference-kind="ENTRY_CANDIDATE"]').length;
      const item = section.ownerDocument.createElement('li');
      const label = section.ownerDocument.createElement('span');
      const total = section.ownerDocument.createElement('b');
      label.className = 'cloud-transition cloud-transition--entry-candidate';
      label.append('仮想保有開始候補 ');
      total.textContent = count + '件';
      label.append(total);
      item.append(label);
      summary.insertBefore(item, summary.querySelector('.cloud-transition--hold-start')?.closest('li') || null);
    }
  }

  async function analyticsOverview(preset, options, allowLegacy) {
    try {
      return await optionalReference('analytics.overview.' + preset, options);
    } catch (error) {
      // A tab may encounter an earlier Worker version while the UI is being deployed.
      if (!allowLegacy || error.status !== 400) throw error;
      return optionalReference('analytics.' + preset, options);
    }
  }

  async function analyticsDaily(item, options, source, active) {
    try {
      const response = await g.NewAMemberTransport.reference(item, { ...options, generation: source.generation });
      if (!active()) return null;
      if (!g.NewAMemberPresentation.referencePayload(response, item)) throw Error(unavailable);
      if (response.generation !== source.generation || response.as_of !== source.as_of) throw Error(changed);
      const { fragment } = verifiedReference(response.markup, source.as_of);
      const template = fragment.querySelector('#new-a-reference-daily-values');
      if (!template || fragment.children.length !== 1) throw Error(unavailable);
      const current = await verifyAccess();
      return current && active() ? template.content.textContent : null;
    } catch (error) {
      if (!active()) return null;
      if (error.message !== changed && error.message !== accessDenied) throw error;
      clearDisplay(error.message, error.requiresLogin);
      return null;
    }
  }

  async function legacyProjection(options, analytics) {
    const transport = g.NewAMemberTransport;
    const [summary, chart, personal, dashboard] = await Promise.all([
      transport.analytics(options),
      transport.chart(selected, options),
      analytics && !campaign?.active ? transport.personal(options) : null,
      analytics ? null : transport.dashboard(options),
    ]);
    return { summary, chart, personal, dashboard };
  }

  // The server owns these three choices for authenticated members. Legacy
  // shells and view-only guests keep the existing, isolated in-tab behavior.
  function useAccountChoices() {
    return document.body.dataset.memberSelection === 'v1' && document.body.dataset.page !== 'settings'
      && !campaign?.viewOnly && !legacyPreferences;
  }

  function sameChoices(a, b) {
    return a.preset === b.preset && a.event_filter === b.event_filter;
  }

  function changeChoices(current, edit) {
    if (edit.preset) return { ...current, preset:edit.preset };
    if (edit.clear) return { ...current, event_filter:0 };
    return { ...current, event_filter:edit.enabled ? current.event_filter | edit.bit : current.event_filter & ~edit.bit };
  }

  function scopedEdit(edit) {
    return { session:memberSession, access:memberAccess, revision:accountChoice.revision, edit };
  }

  // Never echo server payloads, browser exception strings or account tokens.
  class ChoiceFailure extends Error {
    constructor(label, denied = false, login = false) {
      super(denied ? accessDenied : unavailable);
      this.label = label;
      this.requiresLogin = login;
    }
  }

  function choiceLabel(error) {
    if (error instanceof ChoiceFailure) return error.label;
    return error?.name === 'TimeoutError' ? '時間切れ' : '通信エラー';
  }

  async function choiceHttpFailure(response, saving) {
    const status = response.status;
    if (requiresLogin(response)) return new ChoiceFailure(status === 401 ? '401・認証期限切れ' : '再ログイン', true, true);
    if (status === 403) return new ChoiceFailure('403・アクセス権', true);
    if (status === 409) return new ChoiceFailure('409・更新競合');
    if (status === 429) return new ChoiceFailure('429・混雑');
    if (status === 503 && saving) {
      // Only the fixed support codes below can reach the notice.
      let issue;
      try { issue = (await response.json())?.error; } catch { /* An empty or non-JSON 503 is still a failed save. */ }
      if (issue === 'selection_insert_unavailable') return new ChoiceFailure('保存エラー503-1');
      if (issue === 'selection_update_unavailable') return new ChoiceFailure('保存エラー503-2');
      if (issue === 'authentication_unavailable') return new ChoiceFailure('保存エラー503-3');
      if (issue === 'member_service_unavailable') return new ChoiceFailure('保存エラー503-4');
    }
    return new ChoiceFailure(Number.isInteger(status) && status >= 400 && status <= 599
      ? (saving ? '保存エラー' : 'HTTP ') + status : '応答エラー');
  }

  async function selectionRequest(signal, session, access, update) {
    const headers = { 'x-cloud-member-session':session, 'x-cloud-member-selection':'v1' };
    if (update) headers['Content-Type'] = 'application/json';
    return request('preferences', { headers, signal, timeout:update ? 12000 : 8000,
      ...(update ? { method:'PUT', body:JSON.stringify(update) } : {}) }, async response => {
      if (response.status !== 200) throw await choiceHttpFailure(response, !!update);
      let saved;
      try { saved = await response.json(); }
      catch (error) {
        if (error?.name !== 'SyntaxError') throw error;
        throw new ChoiceFailure('応答エラー');
      }
      if (!saved || !Number.isSafeInteger(saved.revision) || saved.revision < 0 || !isToken(saved.save_binding)) {
        throw new ChoiceFailure('応答エラー');
      }
      // An earlier Worker ignores the selection header and returns the display
      // preferences. Only a valid legacy read permits the in-tab fallback.
      if (!update && !accountChoice && !Object.hasOwn(saved, 'selection')
          && Number.isSafeInteger(saved.preferences?.initial_cash_yen) && saved.preferences.initial_cash_yen > 0
          && validDisplay(saved)) {
        return { legacy:true, display:saved };
      }
      const { revision, selection, save_binding } = saved;
      if (!presets.has(selection?.preset) || Object.keys(selection).length !== 2
          || !Number.isInteger(selection.event_filter) || selection.event_filter < 0 || selection.event_filter > 3) {
        throw new ChoiceFailure('応答エラー');
      }
      if (update && (revision !== update.expected_revision + 1 || !sameChoices(selection, update.selection))) {
        throw new ChoiceFailure('応答エラー');
      }
      return { revision, selection, save_binding, session, access, display:saved.display };
    });
  }

  function acceptAccountChoice(saved) {
    if (!useAccountChoices() || saved.session !== memberSession || saved.access !== memberAccess
        || (accountChoice && (saved.revision < accountChoice.revision
          || (saved.revision === accountChoice.revision && !sameChoices(saved.selection, accountChoice.selection))))) {
      throw Error(unavailable);
    }
    accountChoice = saved;
    selected = saved.selection.preset;
    // Keep the server's saved selection intact for subsequent preset writes.
    // The visible portfolio always uses the unfiltered projection.
    excludedEvents = eventExclusionControlsEnabled ? saved.selection.event_filter : 0;
    if (saved.display) applyDisplaySettings(saved.display, saved.session);
  }

  async function confirmChoices(signal, change, fresh) {
    const session = memberSession, access = memberAccess;
    const current = () => !signal.aborted && memberSession === session && memberAccess === access && useAccountChoices();
    const edit = change?.session === session && change.access === access ? change.edit : null;
    const reuse = accountChoice && accountChoice.session === session && accountChoice.access === access
      && (edit || fresh === accountChoice);
    let saved = reuse ? accountChoice : await selectionRequest(signal, session, access);
    if (!current()) throw Error(unavailable);
    if (saved.legacy) {
      legacyPreferences = true;
      applyDisplaySettings(saved.display, session);
      await restorePreset(session, access);
      return;
    }
    let label = '更新競合';
    if (edit && change.revision !== saved.revision) {
      // A second tab may already have moved to a newer revision.
      saved = await selectionRequest(signal, session, access);
    } else if (edit) {
      const selection = changeChoices(saved.selection, edit);
      if (!sameChoices(selection, saved.selection)) {
        try {
          saved = await selectionRequest(signal, session, access, {
            expected_revision:saved.revision, selection, save_binding:saved.save_binding,
          });
        } catch (error) {
          // A timeout, lost receipt or conflict may follow a committed write.
          // Reconcile with a single read. Only the user may request another PUT.
          if (error instanceof ChoiceFailure && error.message === accessDenied || !current()) throw error;
          label = choiceLabel(error);
          if (!await verifyAccess() || !current()) throw Error(unavailable);
          saved = await selectionRequest(signal, session, access);
        }
      }
    }
    if (!current()) throw Error(unavailable);
    acceptAccountChoice(saved);
    // Compare only the edited field. An explicit retry merges into the latest
    // state above, preserving a concurrent change to either of the other fields.
    if (edit && !sameChoices(changeChoices(saved.selection, edit), saved.selection)) return { edit, label };
  }

  function changeSelection(scope, edit, options = {}) {
    if (!scopeCurrent(scope) || out.hidden) return;
    if (useAccountChoices()) {
      if (!accountChoice) return;
      return reloadChoices({ ...options, change:scopedEdit(edit) });
    }
    const next = changeChoices({ preset:selected, event_filter:excludedEvents }, edit);
    selected = next.preset;
    excludedEvents = eventExclusionControlsEnabled ? next.event_filter : 0;
    if (edit.preset) saveChoice('', selected);
    else saveChoice(filterKey, excludedEvents);
    return reloadChoices(options);
  }

  function offerSelectionRetry(fieldset, scope, failure) {
    if (!fieldset || !failure) return;
    const { edit, label } = failure;
    const notice = document.createElement('div');
    notice.className = 'member-selection-retry';
    notice.setAttribute('role', 'status');
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'settings-secondary';
    button.textContent = '再試行';
    button.addEventListener('click', () => changeSelection(scope, edit));
    notice.append(label, button);
    fieldset.append(notice);
  }

  function saveChoice(suffix, value) {
    if (!presetStorageKey) return;
    try {
      g.sessionStorage.setItem(presetStorageKey + suffix, String(value));
    } catch {
      // Keep the in-page choice even if the next visibility check cannot read it.
      presetStorageKey = null;
    }
  }

  function readChoices() {
    if (!presetStorageKey) return false;
    try {
      const level = g.sessionStorage.getItem(presetStorageKey);
      const nextLevel = presets.has(level) ? level : defaultPreset;
      // Leave the old filter stored while displaying the unfiltered projection.
      const mask = eventExclusionControlsEnabled ? g.sessionStorage.getItem(presetStorageKey + filterKey) : null;
      const nextFilter = /^[0-3]$/.test(mask) ? Number(mask) : 0;
      if (nextLevel === selected && nextFilter === excludedEvents) return false;
      selected = nextLevel;
      excludedEvents = nextFilter;
      return true;
    } catch {
      return false;
    }
  }

  async function restorePreset(session, access) {
    try {
      const storage = g.sessionStorage;
      if (!storage) return;
      // Scope the in-tab display choice without storing the authenticated session tag.
      const digest = new Uint8Array(await g.crypto.subtle.digest('SHA-256', new TextEncoder().encode((campaign?.active ? 'free' : access) + ':' + session)));
      if (memberSession !== session || memberAccess !== access) return;
      const scope = Array.from(digest, byte => byte.toString(16).padStart(2, '0')).join('');
      presetStorageKey = 'cloud-operating-level:' + scope;
      readChoices();
    } catch {
      // The picker still works on the current page when storage is unavailable.
    }
  }

  function paintTheme() {
    document.documentElement.dataset.theme = display.theme === 'system'
      ? systemTheme?.matches ? 'dark' : 'light' : display.theme;
  }
  systemTheme?.addEventListener?.('change', paintTheme);

  function validDisplay(saved) {
    const { revision, view_preferences:view } = saved ?? {};
    return Number.isSafeInteger(revision) && revision >= 0 && ['dark', 'light', 'system'].includes(view?.theme)
      && ['x-small', 'small', 'standard', 'large', 'x-large'].includes(view.font_size) && [20, 50, 100].includes(view.page_size);
  }

  function applyDisplaySettings(saved, session) {
    if (memberSession !== session || memberAccess === null || !validDisplay(saved) || saved.revision < displayRevision) return;
    const { revision, view_preferences:view } = saved;
    const sizeChanged = display.page_size !== view.page_size;
    display = view;
    displayRevision = revision;
    paintTheme();
    document.documentElement.dataset.fontSize = view.font_size;
    if (sizeChanged) updateHistorySize?.();
  }

  function clearDisplay(message, reauthenticate = false, guide = '') {
    showInvite(guide);
    watchCampaign(null);
    pendingBoundary = null;
    accessController?.abort();
    accessController = undefined;
    accessCheck = undefined;
    g.CloudSettingsDialog?.close(true);
    stopHistory();
    // Keep just the user's controls on a generation conflict, never rows or credentials on disk.
    pendingSearch = message === changed && memberSession
      ? { session:memberSession, access:memberAccess, query:historyQuery, selected, excludedEvents } : null;
    newerPublication = false;
    retry.textContent = '再試行';
    historyQuery = { ...initialHistoryQuery };
    clearFundamentalPage();
    attempt?.abort();
    attempt = undefined;
    snapshot = null;
    memberSession = null;
    memberAccess = null;
    selected = defaultPreset;
    excludedEvents = 0;
    accountChoice = null;
    resumingChoice = null;
    legacyPreferences = false;
    presetStorageKey = null;
    display = defaultDisplay;
    displayRevision = -1;
    paintTheme();
    delete document.documentElement.dataset.fontSize;
    page = 1;
    historyOffset = 0;
    updateHistorySize = undefined;
    out.replaceChildren();
    releaseSuspendedLayout();
    status.textContent = message;
    if (reauthenticate) {
      const link = document.createElement('a');
      link.href = '/auth/login?return_to=' + encodeURIComponent(g.location.pathname);
      link.textContent = 'Discordでログインし直す';
      status.append(' ', link);
    }
    retry.hidden = false;
  }

  let suspendedLayout = null;
  function releaseSuspendedLayout() {
    if (!suspendedLayout) return;
    suspendedLayout.main.style.minHeight = suspendedLayout.minHeight;
    suspendedLayout = null;
  }

  function suspendDisplay() {
    // Keep the page tall while protected content is hidden for the session
    // recheck. Removing it from layout otherwise clamps a scrolled tab to top.
    const main = document.getElementById('main-content');
    if (!suspendedLayout && !out.hidden && main) {
      suspendedLayout = { main, minHeight: main.style.minHeight };
      main.style.minHeight = main.getBoundingClientRect().height + 'px';
    }
    dismissFundamental();
    g.CloudSettingsDialog?.close(true);
    out.hidden = true;
  }

  async function verifyAccess(hideUntilChecked = false) {
    if (hideUntilChecked) suspendDisplay();
    if (accessCheck) return accessCheck;
    const controller = new AbortController();
    accessController = controller;
    const check = (async () => {
      try {
        const requestedAt = clock();
        const response = await request('session', { signal: controller.signal, timeout: 8000 });
        if (controller.signal.aborted) return false;
        const session = response.headers.get('x-cloud-member-session');
        let access = response.headers.get('x-cloud-member-access');
        if (response.status !== 204 || !isToken(session) || (access !== 'premium' && access !== 'free')) {
          if (response.status === 503 && response.headers.get('x-cloud-campaign-ended') === 'true') {
            // Preserve an open disclosure during the next access recheck.
            clearDisplay('参加や連携がお済みの方は「再試行」を押してください。', false, 'ended');
          } else clearDisplay(denied(response) ? accessDenied : unavailable, requiresLogin(response));
          return false;
        }
        const nextCampaign = campaignWindow(response.headers, access, requestedAt);
        // A dedicated Settings page needs no temporary privilege or refresh.
        const settingsOnly = document.body.dataset.page === 'settings' && !nextCampaign?.viewOnly;
        if (settingsOnly && nextCampaign) access = 'free';
        if ((pendingBoundary && pendingBoundary.session !== session) || (memberSession && memberSession !== session)) {
          clearDisplay('アクセス権が変わりました。「再試行」で表示を更新してください。');
          return false;
        }
        // Never loop on a stale session response at the boundary, or silently
        // convert an expiring grant into indefinite Premium access.
        if ((pendingBoundary && nextCampaign && pendingBoundary.active === nextCampaign.active)
          || ((pendingBoundary?.active || campaign?.active) && !nextCampaign && access === 'premium')) {
          throw Error(unavailable);
        }
        pendingBoundary = null;
        if (memberSession !== null && memberAccess !== access) {
          // A background tab may have slept through the scheduled timeout.
          if (attempt && (nextCampaign?.active || campaign?.active)) {
            renewView();
            return false;
          }
          clearDisplay(accessDenied);
          return false;
        }
        if (attempt) watchCampaign(settingsOnly ? null : nextCampaign);
        const newSession = memberSession === null;
        memberSession = session;
        memberAccess = access;
        if (newSession && document.body.dataset.page !== 'settings') {
          if (!useAccountChoices()) await restorePreset(session, access);
          if (pendingSearch?.session === session && pendingSearch.access === access) {
            historyQuery = pendingSearch.query;
            if (!useAccountChoices()) {
              selected = pendingSearch.selected;
              excludedEvents = eventExclusionControlsEnabled ? pendingSearch.excludedEvents : 0;
            }
          }
          pendingSearch = null;
        }
        if (controller.signal.aborted || memberSession !== session) return false;
        // Use the existing session recheck, including returns from a sleeping tab.
        // The reminder is cosmetic and never grants or extends campaign access.
        if (attempt && campaign?.active) {
          showInvite(campaign.finalWeek ? (campaign.viewOnly ? 'guest' : 'member') : '');
        }
        return true;
      } catch {
        if (!controller.signal.aborted) clearDisplay(unavailable);
        return false;
      }
    })();
    accessCheck = check.finally(() => {
      if (accessController !== controller) return;
      accessController = undefined;
      restoreVisibility();
      accessCheck = undefined;
    });
    return accessCheck;
  }

  function restoreVisibility() {
    out.hidden = document.visibilityState !== 'visible' || resumingChoice !== null;
    if (!out.hidden) releaseSuspendedLayout();
  }

  function scopeCurrent(scope) {
    return fundamentalPage === scope && memberSession === scope.session && memberAccess === scope.access
      && snapshot === scope.generation && selected === scope.preset && excludedEvents === scope.eventFilter;
  }

  function scopedOptions(scope, signal) {
    const { generation, session, preset, eventFilter, eventFiltersReady } = scope;
    return { signal, generation, session, preset, eventFilter, eventFiltersReady };
  }

  async function refreshVisibleAccess(hideUntilChecked = false) {
    const recover = snapshot === null && attempt === undefined && status.textContent === unavailable;
    // A restored page can predate an edit from another tab, login or device.
    // Keep it hidden until both the current identity and saved choices agree.
    const restoring = hideUntilChecked && useAccountChoices() && accountChoice && fundamentalPage;
    if (restoring) {
      if (resumingChoice === restoring) return;
      resumingChoice = restoring;
      try {
        if (!await verifyAccess(true) || !scopeCurrent(restoring)) return;
        const saved = await selectionRequest(attempt.signal, restoring.session, restoring.access);
        if (!scopeCurrent(restoring)) return;
        acceptAccountChoice(saved);
        if (restoring.preset !== selected || restoring.eventFilter !== excludedEvents) {
          return reloadChoices({ fresh:saved });
        }
      } catch (error) {
        if (fundamentalPage === restoring) {
          clearDisplay(error.message === accessDenied ? accessDenied : '運用条件を確認できませんでした', error.requiresLogin);
        }
        return;
      } finally {
        if (resumingChoice === restoring) {
          resumingChoice = null;
          restoreVisibility();
        }
      }
    } else {
      if (!await verifyAccess(hideUntilChecked)) return;
      if (hideUntilChecked && attempt && !useAccountChoices() && readChoices()) return reloadChoices();
    }
    if (recover && snapshot === null && attempt === undefined && status.textContent === unavailable) return load();
    const scope = fundamentalPage;
    if (!scope || publicationCheck || document.visibilityState !== 'visible'
      || Date.now() - lastPublicationCheck < (hideUntilChecked ? 30000 : 180000)) return;
    // Keep the 30-second access check independent of this infrequent, body-free request.
    lastPublicationCheck = Date.now();
    publicationCheck = scope;
    const current = () => scopeCurrent(scope);
    try {
      const response = await request('history.json?page=1', { method:'HEAD', signal:attempt.signal, timeout:8000,
        headers:{ 'x-cloud-member-session':scope.session, 'x-cloud-publication':'check',
          [filterHeader]:String(scope.eventFilter) } });
      if (!current()) return;
      if (denied(response)) return clearDisplay(accessDenied, requiresLogin(response));
      if (!matchesFilter(response, scope)) return;
      const generation = response.headers.get('x-cloud-generation');
      const asOf = response.headers.get('x-cloud-published-as-of');
      if (response.status !== 204 || !isToken(generation) || !/^\d{4}-\d{2}-\d{2}$/.test(asOf)) return;
      const label = document.getElementById('member-date-label');
      if (generation !== scope.generation && asOf >= scope.asOf) {
        newerPublication = true;
        if (label) label.textContent = '表示中の対象日';
        status.textContent = '新しい結果があります。最終公開分の対象日 ' + asOf;
        retry.textContent = '最新の結果に更新';
        retry.hidden = false;
      } else if (newerPublication && generation === scope.generation) {
        newerPublication = false;
        if (label) label.textContent = '最終公開分の対象日';
        status.textContent = '';
        retry.hidden = true;
      }
    } catch {
      // No change is inferred from failed metadata. The verified view is still labelled with its date.
    } finally {
      if (publicationCheck === scope) publicationCheck = null;
    }
  }

  function historyNavigation(label, previous, next, step) {
    if (!previous && !next) return null;
    const nav = document.createElement('nav');
    nav.setAttribute('class', 'history-pagination');
    nav.setAttribute('aria-label', '検出履歴のページ');
    const position = document.createElement('span');
    position.textContent = label;
    for (const [text, available, direction] of [['前へ', previous, -1], ['次へ', next, 1]]) {
      const button = document.createElement('button');
      button.textContent = text;
      button.disabled = !available;
      button.addEventListener('click', () => step(direction));
      nav.append(button);
      if (direction < 0) nav.append(position);
    }
    return nav;
  }

  function historyPagination(current, pages, onPage, exact = true) {
    const label = exact ? current + ' / ' + pages + 'ページ' : current + 'ページ';
    return historyNavigation(label, current > 1, current < pages, direction => onPage(current + direction));
  }

  function mountFreeHistory(history, active) {
    const region = document.getElementById('member-free-history');
    const rows = history.rows.filter(row => row.state === 'HOLD_ENDED');

    function render() {
      const size = display.page_size ?? historyPartSize;
      const chunks = Math.max(1, Math.ceil(rows.length / size));
      const current = Math.min(Math.floor(historyOffset / size) + 1, chunks);
      historyOffset = (current - 1) * size;
      region.replaceChildren();
      region.innerHTML = g.NewAMemberPresentation.freeHistoryRows(rows.slice(historyOffset, historyOffset + size));
      const label = page + ' / ' + history.pages + 'ページ'
        + (chunks > 1 ? '（' + current + ' / ' + chunks + '）' : '');
      const nav = historyNavigation(label, current > 1 || page > 1, current < chunks || page < history.pages,
        async direction => {
          const next = current + direction;
          if (next >= 1 && next <= chunks) {
            if (!await verifyAccess() || !active()) return;
            historyOffset = (next - 1) * size;
            render();
          } else {
            page += direction;
            historyOffset = direction > 0 ? 0 : historyPartSize;
            load();
          }
        });
      if (nav) region.append(nav);
    }
    updateHistorySize = render;
    render();
  }

  function stopHistorySearch() {
    if (!historySearch) return;
    clearTimeout(historySearch.timer);
    historySearch.controller?.abort();
    historySearch = null;
  }

  function stopHistory() {
    historyObserver?.disconnect();
    historyObserver = null;
    historyAttempt?.abort();
    historyAttempt = null;
    stopHistorySearch();
  }

  function mountHistorySearch(native, scope, dashboardItems, resetPage) {
    const controls = document.getElementById('member-history-filters');
    const target = document.getElementById('member-history-results');
    const notice = document.getElementById('member-history-filter-status');
    if (!controls || !target || !notice) return;
    const state = { index: null, controller: null, timer: undefined, pages: new Map([[native.page,native.rows]]) };
    historySearch = state;
    const ui = g.NewAMemberPresentation;
    const keys = Object.keys(initialHistoryQuery);
    const inputs = Object.fromEntries(keys.map(key => [key, controls.querySelector('[data-history-filter="' + key + '"]')]));
    const current = () => historySearch === state && scopeCurrent(scope);
    const updateScope = rows => {
      const entries = new Map(dashboardItems);
      for (const row of rows) if (row.item && !entries.has(row.item)) entries.set(row.item, row);
      scope.rows = entries;
    };
    async function readReference(item, options) {
      const result = await g.NewAMemberTransport.reference(item, options);
      if (!ui.referencePayload(result,item)) throw Error(unavailable);
      if (result.generation !== scope.generation || result.as_of !== scope.asOf) throw Error(changed);
      return result.markup;
    }
    async function apply(resultPage = 1) {
      if (!current()) return;
      state.controller?.abort();
      const controller = new AbortController();
      state.controller = controller;
      const active = () => current() && state.controller === controller;
      dismissFundamental();
      updateScope([]);
      target.replaceChildren();
      const { from, through } = historyQuery;
      if (from && through && from > through) {
        notice.textContent = '開始日と終了日を確認してください。';
        target.removeAttribute('aria-busy');
        return;
      }
      notice.textContent = '検出履歴を検索しています。';
      target.setAttribute('aria-busy', 'true');
      try {
        if (!await verifyAccess() || !active()) return;
        const options = scopedOptions(scope, controller.signal);
        if (state.index === null) {
          const markup = await readReference(historyReference(scope,'index'), options);
          if (!active()) return;
          const index = ui.referenceHistoryIndex(markup, scope.asOf, native.pages);
          if (!index) throw Error(unavailable);
          const first = (native.page - 1) * historyPartSize;
          if (native.rows.some((row,offset) => {
            const item = index.rows[first + offset];
            return !item || row.date !== item[0] || row.symbol !== item[1] || row.companyName !== (index.names[item[2]] ?? null);
          })) throw Error(unavailable);
          state.index = index;
        }
        const matches = ui.matchingHistory(state.index, historyQuery);
        const size = display.page_size ?? 20;
        const result = await ui.settledHistoryPage(matches, async offset => {
          if (!active()) throw Error(changed);
          const number=Math.floor(offset / historyPartSize) + 1;
          if(state.pages.has(number))return state.pages.get(number)[offset % historyPartSize];
          const first = (number - 1) * historyPartSize;
          const expected = state.index.rows.slice(first,first + historyPartSize).map(([date,symbol,name]) => ({
            date, symbol, companyName: state.index.names[name] ?? null,
          }));
          const markup = await readReference(historyReference(scope,number), options);
          const rows = ui.referenceHistory(markup, number, scope.asOf, expected, true,true);
          if (!rows) throw Error(unavailable);
          if(!active())throw Error(changed);
          state.pages.set(number,rows);
          return rows[offset % historyPartSize];
        }, selected, (resultPage - 1) * size, size);
        if (!active() || !await verifyAccess() || !active()) return;
        const rows = result.rows;
        updateScope(rows);
        target.innerHTML = ui.referenceHistoryTable(rows, selected, native.entryRule);
        notice.textContent = '損益確定済み ' + (result.total ?? resultPage * size).toLocaleString('ja-JP')
          + (result.hasMore ? '件以上' : '件');
        const nav = historyPagination(resultPage, resultPage + (result.hasMore ? 1 : 0), number => {
          notice.setAttribute('tabindex','-1');
          notice.focus();
          apply(number);
        }, false);
        if (nav) target.append(nav);
      } catch (error) {
        if (!active()) return;
        if (error.message === changed || error.message === accessDenied) {
          clearDisplay(error.message, error.requiresLogin);
          return;
        }
        notice.textContent = '検出履歴の検索結果を読み込めませんでした。';
        const retrySearch = document.createElement('button');
        retrySearch.type = 'button';
        retrySearch.textContent = '再試行';
        retrySearch.addEventListener('click', () => apply(resultPage));
        target.append(retrySearch);
      } finally {
        if (active()) target.removeAttribute('aria-busy');
      }
    }
    for (const key of keys) inputs[key].value = historyQuery[key];
    controls.addEventListener('input', event => {
      if (event.target !== inputs.symbol) return;
      historyQuery.symbol = inputs.symbol.value;
      state.controller?.abort();
      clearTimeout(state.timer);
      state.timer = setTimeout(apply, 240);
    });
    controls.addEventListener('change', event => {
      const key = event.target.dataset.historyFilter;
      if (!['from','through','order'].includes(key) || event.target !== inputs[key]) return;
      historyQuery[key] = event.target.value;
      clearTimeout(state.timer);
      apply();
    });
    controls.querySelector('[data-history-clear]').addEventListener('click', () => {
      clearTimeout(state.timer);
      historyQuery = { ...initialHistoryQuery };
      for (const key of keys) inputs[key].value = historyQuery[key];
      apply();
      inputs.symbol.focus();
    });
    apply();
  }

  function dismissFundamental(restoreFocus = false) {
    const current = openFundamental;
    if (!current) return;
    openFundamental = null;
    current.controller.abort();
    current.button.removeAttribute('aria-busy');
    current.button.setAttribute('aria-expanded', 'false');
    if (current.dialog?.open) current.dialog.close();
    current.dialog?.remove();
    if (restoreFocus && current.button.isConnected) current.button.focus();
  }

  function clearFundamentalPage() {
    fundamentalPage = null;
    dismissFundamental();
  }

  async function showFundamental(button) {
    const scope = fundamentalPage;
    const item = button.dataset.memberFundamental;
    const row = scope?.rows.get(item);
    if (!row || memberAccess !== scope.access || out.hidden || openFundamental?.button === button) return;
    dismissFundamental();
    const controller = new AbortController();
    const current = { controller, button, dialog: null };
    openFundamental = current;
    const active = () => openFundamental === current && scopeCurrent(scope)
      && button.isConnected && scope.rows.get(item) === row;
    button.setAttribute('aria-busy', 'true');
    try {
      const options = scopedOptions(scope, controller.signal);
      const response = scope.access === 'free'
        ? await g.NewAMemberTransport.reference('history.fundamental.'+scope.preset+'.'+item,options)
        : await g.NewAMemberTransport.fundamental(item,options);
      const report = scope.access === 'free'
        ? {...JSON.parse(response.markup),as_of:response.as_of,generation:response.generation} : response;
      if (!active()) return;
      if (report?.generation !== scope.generation || report?.as_of !== scope.asOf) throw Error(changed);
      const markup = g.NewAMemberPresentation.fundamentalMarkup(report, {
        date: row.date, symbol: row.symbol, asOf: scope.asOf, generation: scope.generation,
      });
      if (!markup) throw Error(unavailable);
      if (!await verifyAccess() || !active()) return;
      const dialog = document.createElement('dialog');
      current.dialog = dialog;
      dialog.className = 'fundamental-detail';
      dialog.setAttribute('aria-label', 'ファンダ分析の詳細');
      dialog.innerHTML = markup;
      dialog.querySelector('.fundamental-close').addEventListener('click', () => dialog.close());
      dialog.addEventListener('click', event => {
        if (event.target === dialog) dialog.close();
      });
      dialog.addEventListener('close', () => {
        if (openFundamental === current) dismissFundamental(true);
      });
      out.append(dialog);
      dialog.showModal();
      button.removeAttribute('aria-busy');
      button.setAttribute('aria-expanded', 'true');
    } catch (error) {
      if (!active()) return;
      if (error.message === changed || error.message === accessDenied) {
        clearDisplay(error.message, error.requiresLogin);
        return;
      }
      dismissFundamental();
      if (error.missing) {
        scope.rows.delete(item);
        button.remove();
      } else {
        status.textContent = unavailable;
      }
    }
  }

  let settingsScript;
  function prepareSettings() {
    if (typeof g.mountMemberSettings === 'function') return;
    settingsScript ??= new Promise((resolve, reject) => {
      const script = document.createElement('script');
      script.src = '/new-a-assets/member-settings.js';
      script.onload = resolve;
      script.onerror = () => { settingsScript = undefined; script.remove(); reject(Error(unavailable)); };
      document.head.append(script);
    });
    return settingsScript;
  }

  async function openSettings(target, message, context) {
    const session = memberSession;
    const access = memberAccess;
    const active = () => context.active() && memberSession === session && memberAccess === access && access !== null;
    if (campaign?.viewOnly) {
      if (active()) message.textContent = 'オープンβテストの閲覧専用です。設定を保存するにはDiscordサーバーへの参加が必要です。';
      return;
    }
    await prepareSettings();
    if (!active()) return;
    await g.mountMemberSettings(target, message, {
      ...context, active, session, verifyAccess,
      readSelection: notificationControlsEnabled && document.body.dataset.memberSelection === 'v1' ? async () => {
        try {
          const saved = await selectionRequest(context.signal, session, access);
          return active() ? saved.selection : null;
        } catch (error) {
          if (active() && error.message === accessDenied) clearDisplay(accessDenied, error.requiresLogin);
          throw error;
        }
      } : null,
      accessDenied: reauthenticate => clearDisplay(accessDenied, reauthenticate),
      onLoaded: saved => applyDisplaySettings(saved, session),
      onSaved: saved => applyDisplaySettings(saved, session),
    });
  }

  g.CloudSettingsDialog?.connect(openSettings, () => memberAccess !== null && !out.hidden);

  function historyReference(scope,suffix) {
    return 'history.closed.'+scope.preset+'.'+suffix;
  }

  function mountDeferredHistory(scope, dashboardItems, isDashboardActive, initialHistory = null) {
    const panel = document.getElementById('history');
    const region = document.getElementById('member-history-content');
    const notice = document.getElementById('member-history-state');
    const button = document.getElementById('member-history-open');
    const ui = g.NewAMemberPresentation;
    let requestedPage = page;
    let requestedOffset = historyOffset;
    let loaded;
    let knownPageCount;
    const active = () => isDashboardActive() && scopeCurrent(scope);

    function renderHistory(number, offset, { history, referenceRows }, restoreFocus = false) {
      stopHistorySearch();
      if (openFundamental && region.contains(openFundamental.button)) dismissFundamental();
      if (restoreFocus) panel.focus();
      const size = display.page_size ?? historyPartSize;
      const pagesPerPart = historyPartSize / size;
      page = number;
      historyOffset = Math.floor(offset / size) * size;
      const basic = history.rows.slice(historyOffset, historyOffset + size);
      const detailed = referenceRows && referenceRows.slice(historyOffset, historyOffset + size);
      const rows = new Map(dashboardItems);
      if (detailed) {
        for (const row of detailed) if (row.item && !rows.has(row.item)) rows.set(row.item, row);
      } else {
        for (const row of basic) {
          if (row.has_fundamental !== true) continue;
          const item = ui.fundamentalItem(number, row);
          if (item && !rows.has(item)) rows.set(item, row);
        }
      }
      scope.rows = rows;
      region.innerHTML = ui.historyContent(basic, number, detailed, selected, history.entry_rule ?? null);
      notice.textContent = detailed ? '' : '検出履歴の詳細を読み込めませんでした。';
      button.textContent = '再試行';
      button.hidden = !!detailed;
      if (number === history.pages) knownPageCount = (history.pages - 1) * historyPartSize + history.rows.length;
      const current = (number - 1) * pagesPerPart + historyOffset / size + 1;
      const total = knownPageCount === undefined ? history.pages * pagesPerPart : Math.ceil(knownPageCount / size);
      const go = next => readHistory(Math.ceil(next / pagesPerPart), true, (next - 1) % pagesPerPart * size);
      const nav = historyPagination(current, total, go, pagesPerPart === 1 || knownPageCount !== undefined);
      if (nav && (!referenceRows || !document.getElementById('member-history-filters'))) (document.getElementById('member-history-results') ?? region).append(nav);
      if (referenceRows) mountHistorySearch({ rows: referenceRows, page: number, pages: history.pages, visible: detailed, nav, entryRule: history.entry_rule ?? null },
        scope, dashboardItems, () => readHistory(1));
    }

    updateHistorySize = () => {
      if (active() && loaded && !historyAttempt) renderHistory(page, historyOffset, loaded);
    };

    async function readHistory(number, restoreFocus = false, offset = 0, force = false) {
      if (!active() || historyAttempt) return;
      requestedPage = number;
      requestedOffset = offset;
      if (loaded?.history.page === number && !force) {
        if (!await verifyAccess() || !active() || historyAttempt || requestedPage !== number || requestedOffset !== offset) return;
        renderHistory(number, offset, loaded, restoreFocus);
        return;
      }
      stopHistory();
      if (openFundamental && region.contains(openFundamental.button)) dismissFundamental();
      scope.rows = new Map(dashboardItems);
      const controller = new AbortController();
      historyAttempt = controller;
      const current = () => active() && historyAttempt === controller;
      const options = scopedOptions(scope, controller.signal);
      if (restoreFocus) panel.focus();
      region.replaceChildren();
      region.setAttribute('aria-busy', 'true');
      button.hidden = true;
      notice.textContent = '検出履歴を読み込んでいます。';

      try {
        if (!await verifyAccess() || !current()) return;
        const [history, reference] = await Promise.all([
          initialHistory?.page===number ? Promise.resolve(initialHistory) : g.NewAMemberTransport.history(number, options),
          optionalReference(historyReference(scope,number), options),
        ]);
        if (!current()) return;
        if (history.generation !== scope.generation || history.as_of !== scope.asOf
          || reference && (reference.generation !== scope.generation || reference.as_of !== scope.asOf)) {
          throw Error(changed);
        }
        if (!Array.isArray(history.rows) || history.page !== number || !Number.isSafeInteger(history.pages)
          || history.pages < number || history.pages > 200) throw Error(unavailable);
        const referenceRows = reference && ui.referenceHistory(reference.markup, number, scope.asOf, history.rows,false,true);
        if (reference && !referenceRows) throw Error(unavailable);
        if (!await verifyAccess() || !current()) return;

        initialHistory=null;
        loaded = { history, referenceRows };
        renderHistory(number, offset, loaded);
      } catch (error) {
        if (!current()) return;
        if (error.message === changed || error.message === accessDenied) {
          clearDisplay(error.message, error.requiresLogin);
          return;
        }
        notice.textContent = '検出履歴を読み込めませんでした。';
        button.textContent = '再試行';
        button.hidden = false;
      } finally {
        if (current()) {
          historyAttempt = null;
          region.removeAttribute('aria-busy');
        }
      }
    }

    button.addEventListener('click', () => readHistory(requestedPage, true, requestedOffset, true));
    if (g.location.hash === '#history') {
      readHistory(page, false, historyOffset);
    } else if (typeof g.IntersectionObserver === 'function') {
      historyObserver = new g.IntersectionObserver(entries => {
        if (entries.some(entry => entry.isIntersecting)) readHistory(page, false, historyOffset);
      }, { rootMargin: '200px 0px' });
      historyObserver.observe(panel);
    }
  }

  function reloadChoices(options) {
    page = 1;
    historyOffset = 0;
    snapshot = null;
    return load(options);
  }

  function mountEventFilters(fieldset, scope, focused) {
    if (!fieldset || !scope.eventFiltersReady) return;
    const wrap = document.createElement('div');
    wrap.setAttribute('role', 'group');
    wrap.setAttribute('aria-label', '除外条件');
    wrap.className = 'member-event-filters';
    let restore;
    for (const [bit, label] of [[1, '権利落ち日を除外'], [2, '決算跨ぎを除外']]) {
      const control = document.createElement('button');
      control.type = 'button';
      control.dataset.excludeEvent = String(bit);
      control.setAttribute('role', 'switch');
      control.setAttribute('aria-checked', String(Boolean(scope.eventFilter & bit)));
      control.setAttribute('aria-label', label);
      const knob = document.createElement('span');
      knob.setAttribute('aria-hidden', 'true');
      control.append(knob, label);
      control.addEventListener('click', () => {
        if (!control.isConnected) return;
        return changeSelection(scope, { bit, enabled:!(scope.eventFilter & bit) },
          { restoreEventFocus:document.activeElement === control ? bit : null });
      });
      if (focused === bit) restore = control;
      wrap.append(control);
    }
    fieldset.append(wrap);
    if (document.activeElement === document.body) restore?.focus({ preventScroll:true });
  }

  // After rollback or an unavailable filtered publication the user can explicitly
  // return to the default. Never substitute its results for a filtered request.
  function offerDefaultFilter(options) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'settings-secondary';
    button.textContent = '除外なしで表示';
    button.addEventListener('click', () => {
      if (button.isConnected) return reloadChoices(options);
    });
    status.append(' ', button);
  }

  function arrangeEventFlags(fragment) {
    // Do not put unknown dates or an unconfirmed exit-morning release on a card.
    for (const label of fragment.querySelectorAll('.member-schedule-pending')) label.remove();
    for (const badge of fragment.querySelectorAll('.member-schedule-earnings')) {
      if (badge.textContent.includes('終了日・時刻未定')) badge.remove();
    }
    // A start on the ex date is already explained by the dated heading.
    for (const label of fragment.querySelectorAll('.member-schedule-rights > span')) {
      if (['配当対象外', '優待対象外', '配当・優待対象外'].includes(label.textContent.trim())) label.remove();
    }
    // Read in trading order even when the next open is already ex-rights.
    for (const badge of fragment.querySelectorAll('.member-schedule-rights')) {
      const other = badge.querySelector(':scope > small');
      const lead = badge.querySelector(':scope > b');
      if (lead) lead.textContent = lead.textContent.replace(/^開始日は権利落ち日?(?=\s)/u,'権利落ち日');
      const finalDay = [lead,other].find(node => node?.textContent.trim().startsWith('権利付最終日'));
      if (!finalDay) continue;
      if (lead && finalDay === other) badge.insertBefore(other,lead);
      finalDay.textContent = finalDay.textContent.replace('権利付最終日','権利付け日');
    }
    // Keep each weekday attached to its date, even with wider mobile fonts.
    for (const label of fragment.querySelectorAll('.member-schedule > b, .member-schedule > small')) {
      const text = label.textContent;
      const day = /(\d{1,2}\/\d{1,2})\s*([（(][日月火水木金土][）)])/u.exec(text);
      if (!day || label.childElementCount) continue;
      const date = document.createElement('span');
      date.className = 'member-schedule-date';
      date.textContent = day[1] + day[2];
      label.replaceChildren(text.slice(0,day.index).replace(/\s+$/u,' '), date, text.slice(day.index + day[0].length));
    }
    for (const box of fragment.querySelectorAll('[data-common-entry-rules]')) {
      const order = box.querySelector(':scope > .cloud-entry-next-order');
      const list = box.querySelector(':scope > ul');
      if (!order || !list) continue;
      const detail = document.createElement('details');
      detail.className = 'event-rule-detail';
      const summary = document.createElement('summary');
      summary.textContent = '判定条件を見る';
      list.before(detail);
      detail.append(summary, list);
      const note = box.querySelector(':scope > p.note');
      if (note) detail.append(note);
    }
    const targets = fragment.querySelectorAll('article[data-reference-kind="ENTRY_CANDIDATE"], #new-a-model-holdings tbody tr.cloud-current-row > td');
    for (const card of targets) {
      const detail = card.querySelector(':scope > .cloud-stock-detail');
      const badges = Array.from(card.querySelectorAll('.member-schedule'));
      if (!badges.length) continue;
      // Use the empty second cell beside the final value. Keep both events together.
      const field = card.localName === 'td' ? '[data-stock-field="planned"]' : '[data-planned-shares]';
      const anchor = detail?.querySelector(':scope > .scenario-stats > ' + field + ':nth-child(odd):last-child');
      if (!anchor) {
        for (const badge of badges) card.insertBefore(badge,detail);
        continue;
      }
      const slot = document.createElement('div');
      slot.className = 'member-calendar-slot';
      const title = document.createElement('dt');
      title.textContent = '関連日程';
      const dates = document.createElement('dd');
      dates.append(...badges);
      slot.append(title,dates);
      anchor.after(slot);
    }
  }

  async function load({ restorePresetFocus = false, restoreEventFocus, resetFilterKey, change, fresh } = {}) {
    stopHistory();
    updateHistorySize = undefined;
    clearFundamentalPage();
    attempt?.abort();
    lastPublicationCheck = 0;
    newerPublication = false;
    retry.textContent = '再試行';
    const controller = new AbortController();
    attempt = controller;
    const active = () => attempt === controller;
    const signal = controller.signal;
    out.replaceChildren();
    retry.hidden = true;
    showInvite();
    status.textContent = change ? '運用条件を保存中' : '読込中';
    if (!await verifyAccess() || !active()) return;

    if (!useAccountChoices() && resetFilterKey === presetStorageKey) {
      excludedEvents = 0;
      saveChoice(filterKey, 0);
    }
    const mode = document.body.dataset.page;
    const free = memberAccess === 'free';
    if (free && !campaign && mode !== 'settings') showInvite('free');
    const analytics = mode === 'analytics';
    const freeHome = free && mode === 'home';
    let retryEdit;
    if (useAccountChoices()) {
      try {
        retryEdit = await confirmChoices(signal, change, fresh);
        if (!active()) return;
        status.textContent = '読込中';
      } catch (error) {
        const message = error instanceof ChoiceFailure && error.message === accessDenied ? accessDenied
          : change ? '保存結果を確認できませんでした' : '運用条件を確認できませんでした';
        if (active()) clearDisplay(message + '（' + choiceLabel(error) + '）', error?.requiresLogin === true);
        return;
      }
    }
    try {
      if (mode === 'settings') {
        await openSettings(out, status, { signal, active });
        return;
      }
      if (displayRevision < 0 && !campaign?.viewOnly && !useAccountChoices()) {
        const session = memberSession;
        // Preferences are independent of market data and must not delay the cards.
        void g.NewAMemberTransport.preferences({ signal, session })
          .then(saved => { if (active()) applyDisplaySettings(saved, session); })
          .catch(error => {
            if (active() && error.message === accessDenied) clearDisplay(accessDenied, error.requiresLogin);
          });
      }

      const options = { signal, generation:snapshot, session:memberSession, preset:selected, eventFilter:excludedEvents };
      const [reference, history] = await Promise.all([
        analytics ? analyticsOverview(selected, options, !free && !options.eventFilter)
          : freeHome ? null : optionalReference('dashboard.' + selected, options),
        freeHome ? g.NewAMemberTransport.history(page, options) : null,
      ]);
      if (!active()) return;
      if (!reference && !freeHome && (free || options.eventFilter)) throw Error(unavailable);
      const legacyDashboard = !free && reference === null;
      const projection = legacyDashboard ? await legacyProjection(options, analytics) : {};
      if (!active()) return;
      const { summary, chart, personal, dashboard } = projection;
      const source = reference ?? summary ?? history;
      if (!source || !isToken(source.generation) || (snapshot !== null && snapshot !== source.generation)
        || [history, chart, personal, dashboard].some(result => result && result.generation !== source.generation)
        || [history, dashboard].some(result => result && result.as_of !== source.as_of)) {
        throw Error(changed);
      }
      if (history && (!Array.isArray(history.rows) || history.page !== page || !Number.isSafeInteger(history.pages)
        || history.pages < page || history.pages > 200)) {
        throw Error(unavailable);
      }
      const display = reference && verifiedReference(reference.markup, reference.as_of, { aggregatesOnly: free });
      if (!await verifyAccess() || !active()) return;

      snapshot = source.generation;
      const dashboardAnalyses = display?.items ?? new Map();
      const scope = { asOf:source.as_of, generation:snapshot, session:memberSession, rows:dashboardAnalyses,
        access:memberAccess, preset:selected, eventFilter:options.eventFilter,
        eventFiltersReady:!legacyDashboard && eventSources.has(source) };
      fundamentalPage = scope;
      out.innerHTML = g.NewAMemberPresentation.view({
        mode,
        access: memberAccess,
        asOf: source.as_of,
        presets: summary?.presets,
        selected,
        rows: history?.rows ?? [],
        entryRule: history?.entry_rule ?? null,
        deferHistory: !analytics,
        chartRows: chart?.rows,
        personal: personal?.metrics,
        dashboard,
        reference: display !== null,
      });
      if (display) {
        const target = document.getElementById('member-reference-content');
        if (mode === 'home' && scope.eventFiltersReady) arrangeEventFlags(display.fragment);
        target.append(display.fragment);
        if (analytics) {
          const item = 'analytics.daily.' + selected;
          g.NewAReferenceAnalytics.mount(target, () => analyticsDaily(item, scopedOptions(scope, signal), source, active),
            scope.eventFiltersReady ? scope.eventFilter : null, eventExclusionControlsEnabled);
        }
      }
      status.textContent = legacyDashboard ? '一部の表示を読み込めませんでした。' : '';
      retry.hidden = !legacyDashboard;
      const preset = document.getElementById('member-preset');
      if (eventExclusionControlsEnabled) mountEventFilters(preset, scope, restoreEventFocus);
      offerSelectionRetry(preset, scope, retryEdit);
      preset?.addEventListener('change', event => {
        const { value } = event.target;
        if (!presets.has(value) || value === selected) return;
        return changeSelection(scope, { preset:value }, { restorePresetFocus:event.target === document.activeElement });
      });
      if (restorePresetFocus && document.activeElement === document.body) {
        preset?.querySelector('input:checked')?.focus();
      }
      if (!analytics) mountDeferredHistory(scope, dashboardAnalyses, active, history);

    } catch (error) {
      if (!active()) return;
      const allowDefault = excludedEvents !== 0 && error.message !== accessDenied;
      const resetOptions = useAccountChoices() && accountChoice
        ? { change:scopedEdit({ clear:true }) } : { resetFilterKey:presetStorageKey };
      if (freeHome && error.message !== accessDenied
        && await verifyAccess() && active() && memberAccess === 'free') {
        snapshot = null;
        page = 1;
        historyOffset = 0;
        out.innerHTML = g.NewAMemberPresentation.freeHome();
        status.textContent = error.message === changed ? changed : '終了済みの検出履歴を読み込めませんでした。';
        retry.hidden = false;
      } else {
        if (!active()) return;
        clearDisplay([changed, accessDenied].includes(error.message) ? error.message : unavailable, error.requiresLogin);
      }
      if (allowDefault) offerDefaultFilter(resetOptions);
    }
  }

  out.addEventListener('click', event => {
    const button = event.target.closest?.('[data-member-fundamental]');
    if (button && out.contains(button)) {
      showFundamental(button);
      return;
    }
    const historyButton = event.target.closest?.('[data-member-history-details]');
    if (memberAccess !== null && !out.hidden && historyButton && out.contains(historyButton)) {
      const record = historyButton.closest('#detection-table .history-record');
      if (!record) return;
      const open = historyButton.getAttribute('aria-expanded') !== 'true';
      record.classList.toggle('history-details-open', open);
      historyButton.setAttribute('aria-expanded', String(open));
      historyButton.textContent = open ? '詳細を閉じる' : '詳細を見る';
      return;
    }
    const reference = document.getElementById('member-reference-content');
    if (memberAccess !== 'premium' || out.hidden || !reference?.contains(event.target)) return;
    const sortButton = event.target.closest?.('[data-reference-sort]');
    if (sortButton) {
      const group = sortButton.closest('.cloud-reference-events');
      const grids = group?.querySelectorAll('[data-reference-cards]');
      const order = sortButton.dataset.referenceSort;
      if (!grids?.length || !['kind','symbol','name'].includes(order)) return;
      for (const grid of grids) {
        const cards=Array.from(grid.children).filter(card=>card.hasAttribute('data-reference-kind'));
        grid.append(...g.NewAMemberPresentation.sortReferenceCards(cards,order));
      }
      for (const option of group.querySelectorAll('[data-reference-sort]')) {
        option.setAttribute('aria-pressed',String(option===sortButton));
      }
      return;
    }
    const moreWatches = event.target.closest?.('#new-a-current-more');
    if (moreWatches) {
      const hidden = reference.querySelectorAll('[data-current-watch][hidden]');
      for (const row of hidden) row.hidden = false;
      moreWatches.hidden = true;
      hidden[0]?.querySelector('summary,td')?.focus();
      return;
    }
  });
  retry.addEventListener('click', () => {
    if (newerPublication) {
      snapshot = null;
      page = 1;
      historyOffset = 0;
    }
    return load();
  });
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible') refreshVisibleAccess(true);
    else suspendDisplay();
  });
  g.addEventListener('pagehide', suspendDisplay);
  g.addEventListener('pageshow', event => {
    if (event.persisted) refreshVisibleAccess(true);
  });
  g.setInterval(() => {
    if (document.visibilityState === 'visible') refreshVisibleAccess();
  }, 30000);
  load();
})(globalThis);
