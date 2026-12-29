'use strict';

// Only the private renderer sees the calendar. Never ship a list of issuers,
// dates or excluded orders to the browser or the shared projection.
const assert = require('node:assert/strict');
const { plannedHoldingExit } = require('../src/new-a-market-calendar.ts');
const { createDatasetRuntime } = require('./new-a-ui-source/engine/dataset-runtime.cjs');

const validDay = value => typeof value === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(value)
  && Number.isFinite(Date.parse(value)) && new Date(value + 'T00:00:00Z').toISOString().slice(0,10) === value;
const validSymbol = value => typeof value === 'string' && /^[0-9A-Z]{4}$/.test(value);
const validTime = value => typeof value === 'string' && /^(?:[01]\d|2[0-3]):[0-5]\d(?::[0-5]\d)?$/.test(value);
const kinds = ['rights', 'earnings'];
const isoTime = value => value.length === 5 ? value + ':00' : value;

function validateEvent(event) {
  assert(event && kinds.includes(event.kind) && validDay(event.date), 'Invalid corporate event');
  if (event.kind === 'rights') {
    assert(['dividend','benefit','both'].includes(event.benefit), 'Invalid rights type');
  } else {
    assert(event.time === undefined || validTime(event.time), 'Invalid scheduled earnings time');
    assert(event.released === undefined || typeof event.released === 'boolean', 'Invalid release status');
  }
}

// Positions start and end at the open. The ex date is a separate risk at
// both boundaries, even though a purchase on that day earns no entitlement.
function classify(event, entry, exit) {
  validateEvent(event);
  assert(validDay(entry) && validDay(exit) && entry < exit, 'Invalid holding window');
  const day = event.date;
  if (day < entry || day > exit) return null;
  if (event.kind === 'rights') return { ...event, bit:1, purchaseDay:day === entry };
  if (event.released) return null;
  if (event.time) {
    const time = isoTime(event.time);
    if (day === entry && time <= '09:00:00' || day === exit && time >= '09:00:00') return null;
  }
  // With only a date, warn on the exit day but do not assume a pre-open release.
  return { ...event, bit:day === exit && !event.time ? 0 : 2 };
}

function dayLabel(value) {
  assert(validDay(value));
  return Number(value.slice(5,7)) + '/' + Number(value.slice(8)) + '（'
    + '日月火水木金土'[new Date(value + 'T00:00:00Z').getUTCDay()] + '）';
}

function badge(event, previous, asOf) {
  const day = dayLabel(event.date);
  if (event.kind === 'earnings') {
    const clock = event.time ? ' ' + event.time.slice(0,5) : '';
    const note = event.date <= asOf ? '　発表待ち' : event.bit === 0 ? '　終了日・時刻未定' : '';
    return '<div class="member-schedule member-schedule-earnings"><b>決算発表　' + day + clock + note + '</b></div>';
  }
  const type = { dividend:'配当', benefit:'優待', both:'配当・優待' }[event.benefit];
  const last = previous.get(event.date);
  const finalLabel = '権利付最終日　' + dayLabel(last);
  const exLabel = '権利落ち日　' + day;
  // After the close on the final cum-rights day, the next open is already ex.
  const lead = event.purchaseDay ? '開始日は権利落ち　' + day : last > asOf ? finalLabel : exLabel;
  const label = event.purchaseDay ? type + '対象外'
    : event.benefit === 'dividend' ? '保有中・配当対象' : '保有中・' + type;
  return '<div class="member-schedule member-schedule-rights"><b>' + lead + '</b><span>' + label
    + '</span><small>' + (lead === finalLabel ? exLabel : finalLabel) + '</small></div>';
}

function prepareCalendar(input, source, dates, nextSession, filter) {
  assert(Number.isInteger(filter) && filter >= 0 && filter <= 3, 'Invalid event selection');
  assert(input?.schema === 'CLOUD_MEMBER_EVENTS_V1' && validDay(input.historyThrough)
    && input.historyThrough <= source.as_of && dates.at(-1) === source.as_of, 'Invalid event calendar date');
  assert.deepEqual(input.source, source, 'Event calendar generation differs');
  const history = new Map();
  const snapshots = new Map();
  const asOf = source.as_of;
  for (const fact of input.historical) {
    validateEvent(fact);
    assert(validSymbol(fact.symbol) && fact.date <= input.historyThrough
      && fact.released === undefined, 'Invalid retrospective event');
    if (!history.has(fact.symbol)) history.set(fact.symbol, []);
    history.get(fact.symbol).push(fact);
  }
  for (const row of input.observations) {
    assert(validSymbol(row.symbol) && validDay(row.observed) && row.observed <= asOf
      && Array.isArray(row.events) && Array.isArray(row.coverage)
      && row.coverage.every(kind => kinds.includes(kind)), 'Invalid event observation');
    for (const event of row.events) {
      validateEvent(event);
      assert(!event.symbol && (!event.released || event.date <= row.observed), 'Inconsistent event observation');
    }
    if (!snapshots.has(row.symbol)) snapshots.set(row.symbol, new Map());
    const daily = snapshots.get(row.symbol);
    assert(!daily.has(row.observed), 'Duplicate event observation');
    daily.set(row.observed, row);
  }
  const calendar = dates.slice();
  // Continue the verified session calendar, never add a calendar-day offset.
  if (nextSession) {
    assert(validDay(nextSession) && nextSession > asOf);
    calendar.push(nextSession);
    for (let i = 2; i <= 8; ++i) {
      const day = plannedHoldingExit(nextSession, nextSession, i);
      if (!day) break;
      calendar.push(day);
    }
  }
  const index = new Map(calendar.map((date,i) => [date,i]));
  const previous = new Map(calendar.map((date,i) => [date,calendar[i-1]]));
  const eventsOn = (symbol, day) => snapshots.get(symbol)?.get(day);
  return function forLevel(data, sessions) {
    assert(Number.isInteger(sessions) && sessions >= 2 && sessions <= 8);
    function windowFor(entry) {
      const i = index.get(entry);
      assert(i !== undefined, 'Unknown event entry session');
      return calendar[i + sessions - 1];
    }
    function allowed(symbol, entry, day) {
      if (!filter) return true;
      const exit = windowFor(entry);
      if (!exit) return true;
      // The historical comparison uses actual events through the transition.
      // Later days always use the captured decision, never tomorrow's update.
      const historical = day < input.historyThrough ? history.get(symbol) ?? [] : [];
      const known = eventsOn(symbol, day)?.events ?? [];
      return ![...historical, ...known].some(event => (classify(event, entry, exit)?.bit ?? 0) & filter);
    }
    const active = { ...data };
    if (filter) {
      const intents = data.runtime.input.intents.filter(intent => {
        const trigger = index.get(intent.trigger_date);
        assert(trigger !== undefined, 'Missing trigger session');
        const entry = calendar[trigger + 1];
        return !entry || allowed(intent.symbol, entry, intent.trigger_date);
      });
      active.runtime = createDatasetRuntime({ ...data.runtime.input, intents }, data.runtime.quotes);
      active.current = { ...data.current, events:data.current.events.filter(event =>
        event.kind !== 'ENTRY_CANDIDATE' || event.session !== asOf
        || allowed(event.symbol, event.reference_entry_date, asOf)) };
    }
    active.upcoming = (symbol, entry) => {
      const exit = windowFor(entry);
      const latest = eventsOn(symbol, asOf);
      return exit && latest ? latest.events
        .map(event => classify(event, entry, exit))
        .filter(event => event && (event.kind !== 'rights' || event.date > asOf))
        .sort((a,b) => a.date.localeCompare(b.date) || a.kind.localeCompare(b.kind)) : [];
    };
    active.schedule = (symbol, entry) => {
      const exit = windowFor(entry);
      const latest = eventsOn(symbol, asOf);
      const badges = active.upcoming(symbol, entry).map(event => badge(event, previous, asOf)).join('');
      const unknown = kinds.filter(kind => !exit || !latest?.coverage.includes(kind));
      const label = unknown.length === 2 ? '日程' : unknown[0] === 'rights' ? '権利日' : '決算日';
      return badges + (unknown.length ? '<small class="member-schedule-pending">' + label + '未確認</small>' : '');
    };
    return active;
  };
}

// Use paid cash only. The ledger credits before an ex-day sale and excludes
// ex-day purchases. A delayed payment still belongs to the original trade.
function settledWinRate(result, includeDividends) {
  if (!result.resolved) return null;
  const bySymbol = new Map();
  for (const credit of includeDividends ? (result.dividends ?? []) : []) {
    if (!bySymbol.has(credit.symbol)) bySymbol.set(credit.symbol, []);
    bySymbol.get(credit.symbol).push(credit);
  }
  let wins = 0, losses = 0;
  for (const trade of result.trades) {
    let total = trade.profit;
    assert(Number.isFinite(total), 'Missing settled price result');
    for (const credit of bySymbol.get(trade.symbol) ?? []) {
      if (trade.entry_date < credit.ex && credit.ex <= trade.exit_date) total += credit.amount;
    }
    if (total > 1e-6) wins++;
    if (total < -1e-6) losses++;
  }
  return wins + losses ? wins / (wins + losses) : null;
}

function winRates(result, filter) {
  const percent = value => value === null ? null : Math.round(value * 10000) / 100;
  const withIncome = percent(settledWinRate(result, true));
  if (filter & 1) return [['勝率', withIncome]];
  return [['配当込み勝率', withIncome], ['株価のみの勝率', percent(settledWinRate(result, false))]];
}

// Preserve the exact candidate cards, including standby and capacity notes.
// Only a holding or an actionable candidate can have a next-session reminder.
// An entry-day ex warning belongs to the entry notice itself, including standby
// cards. It never changes the user's four topic switches or creates a second push.
function nextNoticeCounts(active, model, plan, nextSession, sessions) {
  const asOf = active.current?.as_of;
  if (!validDay(asOf) || !validDay(nextSession) || asOf >= nextSession
    || model?.resolved !== true || model.period?.at(-1) !== asOf || !model.open_positions
    || plan?.available !== true || plan.as_of !== asOf || plan.next_session !== nextSession
    || !Array.isArray(plan.rows) || !Array.isArray(active.current.events)
    || !Number.isInteger(sessions) || sessions < 2 || sessions > 8) return null;
  const exAfterNext = plannedHoldingExit(nextSession, nextSession, 2);
  if (!exAfterNext || plannedHoldingExit(asOf, asOf, 2) !== nextSession) return null;
  const counts = { entry: 0, entry_ex: 0, exit: 0 };
  const rights = new Set(), earnings = new Set(), candidates = new Set();
  function record(symbol, events) {
    for (const event of events) {
      // Send the night BEFORE the last cum-rights session. At the following
      // close the exposure can no longer be changed before the ex-date open.
      if (event.kind === 'rights' && event.date === exAfterNext) rights.add(symbol);
      // An untimed announcement on the exit date is not a confirmed pre-open event.
      if (event.kind === 'earnings' && event.date === nextSession && event.bit !== 0) earnings.add(symbol);
    }
  }
  for (const item of active.current.events) {
    if (item.kind !== 'ENTRY_CANDIDATE' || item.session !== asOf) continue;
    if (item.reference_entry_date !== nextSession || !validSymbol(item.symbol) || candidates.has(item.symbol)) return null;
    const matches = plan.rows.filter(row => row.symbol === item.symbol && row.candidate_date === item.candidate_date
      && row.episode_id === item.episode_id);
    if (matches.length !== 1 || !matches[0].status) return null;
    candidates.add(item.symbol);
    const events = active.upcoming(item.symbol, nextSession);
    if (events.some(event => event.kind === 'rights' && event.date === nextSession)) counts.entry_ex++;
    if (['PLANNED_CONDITIONAL', 'DAILY_CAP_STANDBY'].includes(matches[0].status)) record(item.symbol, events);
  }
  counts.entry = candidates.size;
  for (const [symbol, position] of Object.entries(model.open_positions)) {
    if (!validSymbol(symbol) || !validDay(position?.entry_date) || position.entry_date > asOf) return null;
    const exit = plannedHoldingExit(position.entry_date, asOf, sessions);
    if (!exit) return null;
    if (exit === nextSession) counts.exit++;
    record(symbol, active.upcoming(symbol, position.entry_date));
  }
  return { ...counts, rights:rights.size, earnings:earnings.size };
}

module.exports = { prepareCalendar, classify, settledWinRate, winRates, nextNoticeCounts };
