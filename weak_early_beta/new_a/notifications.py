"""Send one New A Discord result through the existing detection webhook."""

import csv
import datetime
import io
import json
import math
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urljoin, urlparse

from .files import digest, encode, read
from .outbox import ATTEMPTED, Outbox, eligible
from .notification_fundamentals import notification_readiness, WAITING


SUMMARY = "DAILY_SUMMARY"
PROFIT_MODE_LABEL = "利益優先モード（決算跨ぎ・権利落ち日を含む）"
ENTRY_DAY_RIGHTS_LABEL = "開始日は権利落ち日"
DELAYED = "DELAYED_SCHEDULED_OBSERVATION"
FOOTER_PREFIX = "A_BASE | daily batch | "
JST = datetime.timezone(datetime.timedelta(hours=9))
DISCORD_HEADERS = {"User-Agent": "DiscordBot (screening-bot, 1.0)"}


def _counts(rows):
    return {
        "signal_notifications": sum(payload.get("kind") != SUMMARY for _, payload, _ in rows),
        "completion_notifications": sum(payload.get("kind") == SUMMARY for _, payload, _ in rows),
    }


def _attachment(date, chart_links, entries=None, openings=None, exits=None):
    file = io.StringIO(newline="")
    writer = csv.writer(file)
    if entries is None and openings is None and exits is None:
        writer.writerow(["検出日", "証券コード", "TradingView"])
        writer.writerows((date, symbol, url) for symbol, url in chart_links)
    else:
        columns = ["通知種別", "対象日", "証券コード", "TradingView"]
        rows = [("監視開始", date, symbol, url) for symbol, url in chart_links]
        if entries is not None:
            label = "仮想保有開始候補" if "shared_order" in entries else "買付候補（未約定）"
            plans = {row['symbol']: row for row in entries.get('entry_plan', {}).get('rows', [])}
            flagged = set(entries.get("entry_day_rights", ()))
            rows.extend((label + (' · ' + _plan_label(plans[symbol]) if symbol in plans else '')
                         + (' · ' + ENTRY_DAY_RIGHTS_LABEL if symbol in flagged else ''),
                         entries["session"], symbol, "") for symbol in entries["symbols"])
        if exits is not None:
            rows.extend(("仮想保有終了予定（始値）", exits["session"], symbol, "")
                        for symbol in exits["symbols"])
        if openings is not None:
            writer.writerow([*columns, "日足始値（円）"])
            writer.writerows((*row, "") for row in rows)
            writer.writerows(_opening_csv_row(date, row) for row in openings["rows"])
        else:
            writer.writerow(columns)
            writer.writerows(rows)
    return {"filename": f"cloud-new-a-{date}.csv", "text": "\ufeff" + file.getvalue()}


def _opening_csv_row(date, row):
    symbol, price = row
    if price is None:
        return ("始値保留", date, symbol, "", "")
    return ("終了後に確認した始値", date, symbol, "", _format_opening_price(price))


def _fresh_ordinary_result(run, snapshot, publication):
    date = snapshot["as_of"]
    return (snapshot["observation_kind"] == "LIVE_OBSERVATION"
            and run.get("identity") == "NEW_A_CLOUD_DAILY_V1"
            and run.get("latest_session") == date and run.get("dry_run") is False
            and run.get("detection_executed") is True and run.get("same_run_replay") is False
            and "delayed_recovery" not in run
            and publication.get("schema") == "NEW_A_PRIVATE_PUBLICATION_RECEIPT_V1"
            and publication.get("as_of") == date and publication.get("same_dataset_replay") is False
            and publication.get("existing_owner_gate_verified") is True
            and publication.get("local_d1_emulation") is False
            and publication.get("operational_gate_continuity_verified") in (None, False)
            and "delayed_recovery" not in publication)


def _episode(row):
    symbol, candidate_date, episode = (row.get(key) for key in ("symbol", "candidate_date", "episode_id"))
    if (not isinstance(symbol, str) or not re.fullmatch(r"[0-9A-Z]{4}", symbol)
            or not isinstance(candidate_date, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", candidate_date)
            or type(episode) is not int or episode <= 0):
        raise ValueError("closing opening episode identity differs")
    datetime.date.fromisoformat(candidate_date)
    return symbol, candidate_date, episode


def _closing_openings(snapshot, events, pending, index, previous_day):
    date = snapshot["as_of"]
    due = {}
    for row in pending:
        identity = _episode(row)
        if (identity in due or row.get("entry_index") != index or row.get("trigger_date") != previous_day
                or identity[1] > previous_day or row.get("execution_status") != "NOT_EXECUTED"):
            raise ValueError("closing opening does not match its preceding market-session episode")
        due[identity] = row

    results = {}
    for event in events:
        identity = _episode(event)
        row = due.pop(identity, None)
        if row is None or event.get("execution_status") != "NOT_EXECUTED":
            raise ValueError("closing opening event lacks a matching pending episode")
        price = event.get("reference_open")
        status = event.get("price_status")
        if status == "HISTORICAL_REFERENCE_ONLY":
            if (type(price) not in (int, float) or not math.isfinite(price) or price <= 0
                    or price != row.get("reference_open") or status != row.get("price_status")):
                raise ValueError("closing opening price differs from the monitor receipt")
        elif status != "UNRESOLVED_OPEN" or price is not None or status != row.get("price_status"):
            raise ValueError("closing opening hold differs from the monitor receipt")
        symbol = identity[0]
        if symbol in results and results[symbol] != price:
            raise ValueError("closing opening price differs between episodes")
        results[symbol] = price

    for (symbol, _, _), row in due.items():
        hold = snapshot.get("held_symbols", {}).get(symbol, {})
        held_day = hold.get("day")
        if (row.get("price_status") == "UNCONFIRMED_NEXT_OPEN" and isinstance(held_day, str)
                and held_day <= date):
            if symbol in results and results[symbol] is not None:
                raise ValueError("closing opening price conflicts with an unresolved episode")
            results[symbol] = None
    if results:
        return {"rows": sorted([symbol, price] for symbol, price in results.items()),
                "snapshot_sha256": snapshot["payload_sha256"]}
    return None


def _shared_trial_order_rule():
    repo = Path(__file__).resolve().parents[2]
    config = repo / ".cache/weak_early_beta/daily-runner.config.json"
    preferences = repo / "weak-early-beta-gate/src/new-a-preferences.ts"
    engine = repo / "weak-early-beta-gate/scripts/new-a-ui-source/engine/finite-engine.cjs"
    script = """
const { SHARED_TRIAL_DEFAULTS, validateTrial } = require(process.argv[1]);
const { trialTerms } = require(process.argv[2]);
const { base_shares, per_order_cap_yen, max_positions } = validateTrial(SHARED_TRIAL_DEFAULTS);
const { daily_fill_cap: profit_daily_fill_cap } = trialTerms("profit");
process.stdout.write(JSON.stringify({ base_shares, per_order_cap_yen, max_positions, profit_daily_fill_cap }));
"""
    try:
        node = read(config)["nodePath"] if config.is_file() else "node"
        if not isinstance(node, str) or not node:
            raise ValueError("existing runner Node runtime unavailable")
        result = subprocess.run(
            [node, "--input-type=commonjs", "-e", script, str(preferences), str(engine)],
            cwd=repo, check=True, capture_output=True, encoding="utf-8", timeout=15,
        )
        order = json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        raise ValueError("shared trial order rule unavailable") from None
    positive_keys = ("base_shares", "per_order_cap_yen", "max_positions")
    if (not isinstance(order, dict) or set(order) != {*positive_keys, "profit_daily_fill_cap"}
            or any(type(order[key]) is not int or order[key] <= 0 for key in positive_keys)):
        raise ValueError("invalid shared trial order rule")
    daily_cap = order["profit_daily_fill_cap"]
    if daily_cap is not None and (type(daily_cap) is not int or daily_cap <= 0):
        raise ValueError("invalid shared trial order rule")
    return order


def _entry_day_rights(root, snapshot, entries):
    """Read only the member calendar already frozen for this exact publication."""
    try:
        from .event_calendar import HISTORY_THROUGH, _checked_generation, _safe_read

        owner = _safe_read(root / "latest-publication.json")
        member = _safe_read(root / "latest-member-publication.json")
        day = snapshot["as_of"]
        version = owner["source_version"]
        source = {"status": "READY", "as_of": day, "source_version": version,
                  "dataset_id": owner["dataset_id"], "revision": owner["revision"]}
        if (day < HISTORY_THROUGH or owner["schema"] != "NEW_A_PRIVATE_PUBLICATION_RECEIPT_V1"
                or owner["as_of"] != day or owner["snapshot_sha256"] != snapshot["payload_sha256"]
                or member["schema"] != "NEW_A_MEMBER_PUBLICATION_V1" or member["source"] != source
                or not re.fullmatch("[a-f0-9]{64}", member["projection_sha256"])
                or not all(item["published"] is True and item["active_readback_verified"] is True
                           for item in (owner, member))
                or not re.fullmatch("[a-f0-9]{64}", version)
                or type(source["revision"]) is not int or source["revision"] < 1
                or not isinstance(source["dataset_id"], str) or not source["dataset_id"]):
            return []
        path = root / "member-events" / "generations" / (version + ".json")
        calendar = _checked_generation(path, source)
        # An observation includes retained, unwithdrawn issuer announcements.
        # Never infer an event from the retrospective baseline or a different day.
        candidates = set(entries["symbols"])
        seen, flagged = set(), []
        rights = [{"kind": "rights", "date": entries["session"], "benefit": benefit}
                  for benefit in ("dividend", "benefit", "both")]
        for row in calendar["observations"]:
            if row["observed"] != day or row["symbol"] not in candidates:
                continue
            if row["symbol"] in seen:
                return []
            seen.add(row["symbol"])
            if any(event in rights for event in row["events"]):
                flagged.append(row["symbol"])
        return sorted(flagged)
    except Exception:
        # A missing or invalid optional forecast never interrupts the daily notice.
        return []


def _summary_details(root, snapshot):
    from .owner_notice_producer import _verified_calendar

    date = snapshot["as_of"]
    same_observation = [
        event for event in snapshot["events"]
        if event["session"] == date and event.get("observation_kind") == "LIVE_OBSERVATION"
        and event.get("observed_at") == snapshot["observed_at"]
    ]
    candidates = [
        event for event in same_observation if event["kind"] == "ENTRY_CANDIDATE"
        and event.get("trigger_date") == date
        and event.get("execution_status") == "NOT_EXECUTED"
        and event.get("price_status") == "UNCONFIRMED_NEXT_OPEN"
    ]
    openings = [event for event in same_observation if event["kind"] == "REFERENCE_OPEN"]
    state = snapshot.get("monitor_state", {})
    pending = [row for row in state.get("pending_references", []) if row.get("reference_entry_date") == date]
    other_activity = bool(candidates or openings or pending or eligible(snapshot))
    if not other_activity:
        # A portfolio can be due to close even when no watch was added today.
        # Older receipts without a daily bundle have no portfolio to inspect.
        latest = root / "latest-run.json"
        if not latest.is_file() or "bundle_directory" not in read(latest):
            return {}
    observed = datetime.datetime.fromisoformat(snapshot["observed_at"])
    day = datetime.date.fromisoformat(date)
    close = datetime.datetime.combine(day, datetime.time(15, 30), tzinfo=JST)
    if observed.tzinfo is None or observed < close or observed.astimezone(JST).date() != day:
        raise ValueError("daily notification details require a same-session live observation after close")
    calendar = _verified_calendar(root.parents[2])
    if day not in calendar:
        raise ValueError("verified current market session required")
    index = calendar.index(day)
    details = {}
    if openings or pending:
        if (not index or state.get("schema") != "NEW_A_CURRENT_MONITOR_STATE_V1"
                or state.get("strategy") != "A_BASE" or state.get("actual_fills") is not False):
            raise ValueError("verified closing monitor state required")
        result = _closing_openings(snapshot, openings, pending, index, calendar[index - 1].isoformat())
        if result is not None:
            details["closing_openings"] = result
    next_date = calendar[index + 1].isoformat() if index + 1 < len(calendar) else ""
    if candidates:
        if index + 1 >= len(calendar):
            raise ValueError("verified next market session required for entry candidates")
        if any(event.get("reference_entry_date") != next_date
               or not re.fullmatch(r"[0-9A-Z]{4}", event["symbol"]) for event in candidates):
            raise ValueError("entry candidate differs from the verified next market session")
        details["next_session_entries"] = {
            "session": next_date,
            "symbols": sorted({event["symbol"] for event in candidates}),
            "snapshot_sha256": snapshot["payload_sha256"],
            "shared_order": _shared_trial_order_rule(),
            "fixed_zero_cost": True,
        }
        entries = details["next_session_entries"]
        flagged = _entry_day_rights(root, snapshot, entries)
        if flagged:
            entries["entry_day_rights"] = flagged
    plan = _verified_entry_plan(root, snapshot, next_date)
    if plan is not None:
        if candidates and plan.get("available") is False:
            # The unit rule is known, but a missing account cannot confirm a lot count.
            details["next_session_entries"]["monthly_sizing_pending"] = True
        if candidates and plan.get("available") is True:
            if {row['symbol'] for row in plan['rows']} != {event['symbol'] for event in candidates}:
                raise ValueError('entry plan candidates differ from the daily snapshot')
            if plan.get("monthly_sizing") is True:
                # Use the next session's terms even for rejected or standby rows.
                # Today's assets alone do not determine the lot count mid-month.
                order = details["next_session_entries"]["shared_order"]
                shares, cap = plan.get("base_shares"), plan.get("per_order_cap_yen")
                if (type(shares) is not int or shares <= 0 or shares % order["base_shares"]
                        or type(cap) is not int or cap != shares // order["base_shares"] * order["per_order_cap_yen"]):
                    raise ValueError("monthly order differs from the shared unit rule")
                order.update(base_shares=shares, per_order_cap_yen=cap)
            details["next_session_entries"]["entry_plan"] = {
                key: value for key, value in plan.items()
                if key not in {"portfolio_assets", "next_session_exits", "next_session_exits_status", "monthly_order_change"}
            }
        if "next_session_exits" in plan:
            exits = plan["next_session_exits"]
            _check_exits(exits, snapshot)
            if (plan.get("available") is not True or "next_session_exits_status" in plan
                    or exits["session"] != next_date or plan.get("next_session") != next_date
                    or plan.get("as_of") != date):
                raise ValueError("exit schedule differs from the verified next market session")
            details["next_session_exits"] = exits
        if "monthly_order_change" in plan:
            change = _verified_monthly_change(plan["monthly_order_change"], plan.get("portfolio_assets"), snapshot, next_date)
            details["monthly_order_change"] = change
        if "portfolio_assets" in plan and (other_activity or details):
            details["portfolio_assets"] = _verified_assets(plan["portfolio_assets"], snapshot)
    return details


def _verified_entry_plan(root, snapshot, next_date):
    run = read(root / 'latest-run.json')
    if 'bundle_directory' not in run:
        return None  # Legacy staged messages retain their original contract.
    repo = Path(__file__).resolve().parents[2]
    config = repo / '.cache/weak_early_beta/daily-runner.config.json'
    node = read(config)['nodePath'] if config.is_file() else 'node'
    from .dividend_ledger import prepare_payments
    prepare_payments(repo, Path(run['bundle_directory']))
    response = subprocess.run([
        node, str(repo / 'weak-early-beta-gate/scripts/prepare-new-a-entry-plan.cjs'),
        run['bundle_directory'], snapshot['as_of'], next_date, snapshot['payload_sha256'],
    ], cwd=repo, check=True, capture_output=True, encoding='utf-8', timeout=60)
    plan = json.loads(response.stdout)
    if (plan.get('source_version') != run['source_version']
            or plan.get('snapshot_sha256') != snapshot['payload_sha256']
            or type(plan.get('available')) is not bool or not isinstance(plan.get('rows'), list)):
        raise ValueError('entry plan generation differs')
    if plan["available"] and (plan.get("monthly_sizing") is not True
                              or plan.get("as_of") != snapshot["as_of"] or plan.get("next_session") != next_date):
        raise ValueError("monthly entry plan session differs")
    if plan['available'] is False and "portfolio_assets" not in plan:
        return None
    return plan


def _verified_assets(assets, snapshot):
    expected = {"schema", "as_of", "snapshot_sha256", "period", "initial_cash_yen", "resolved",
                "cash_yen", "holdings_value_yen", "total_assets_yen"}
    if (not isinstance(assets, dict) or set(assets) != expected
            or assets["schema"] != "NEW_A_PORTFOLIO_ASSETS_V1"
            or assets["as_of"] != snapshot["as_of"]
            or assets["snapshot_sha256"] != snapshot["payload_sha256"]
            or type(assets["resolved"]) is not bool):
        raise ValueError("portfolio assets differ from the verified live snapshot")
    period = assets["period"]
    if period is not None:
        if (not isinstance(period, list) or len(period) != 2
                or any(not isinstance(day, str) for day in period)):
            raise ValueError("invalid portfolio assets period")
        try:
            if any(datetime.date.fromisoformat(day).isoformat() != day for day in period) or period[0] > period[1]:
                raise ValueError("invalid portfolio assets period")
        except ValueError:
            raise ValueError("invalid portfolio assets period") from None
    def amount(value):
        return type(value) in (int, float) and math.isfinite(value) and value >= 0
    initial = assets["initial_cash_yen"]
    if initial is not None and (not amount(initial) or initial <= 0):
        raise ValueError("invalid portfolio initial capital")
    values = [assets[key] for key in ("cash_yen", "holdings_value_yen", "total_assets_yen")]
    if assets["resolved"]:
        if (period is None or period[1] != snapshot["as_of"] or initial is None
                or not all(amount(value) for value in values)):
            raise ValueError("portfolio asset totals do not reconcile")
        tolerance = sys.float_info.epsilon * max(1, *(abs(value) for value in values)) * 2 * 4
        if abs(values[0] + values[1] - values[2]) > tolerance:
            raise ValueError("portfolio asset totals do not reconcile")
    elif any(value is not None for value in values):
        raise ValueError("unresolved portfolio assets must not contain confirmed amounts")
    return assets


def _asset_field(assets):
    if assets["resolved"] is not True:
        return {"name": "合計資産", "value": "**未確定**\n価格・資産の内訳を確認できないため、資産額は未確定です。"}
    # Match Intl.NumberFormat's whole-yen half-up display without changing the totals.
    def yen(value):
        whole = math.floor(value)
        return f"{whole + (value - whole >= .5):,}円"
    return {"name": "合計資産", "value": f"**{yen(assets['total_assets_yen'])}**\n"
            f"株式資産（時価）{yen(assets['holdings_value_yen'])} · 現金資産 {yen(assets['cash_yen'])}"}


def _verified_monthly_change(change, assets, snapshot, next_date):
    keys = {"schema", "as_of", "next_session", "snapshot_sha256", "previous_base_shares",
            "previous_per_order_cap_yen", "base_shares", "per_order_cap_yen"}
    if (not isinstance(change, dict) or set(change) != keys
            or change["schema"] != "NEW_A_MONTHLY_ORDER_CHANGE_V1"
            or change["as_of"] != snapshot["as_of"] or change["snapshot_sha256"] != snapshot["payload_sha256"]
            or change["next_session"] != next_date):
        raise ValueError("monthly order change differs from the verified snapshot")
    try:
        current = datetime.date.fromisoformat(change["as_of"])
        following = datetime.date.fromisoformat(next_date)
        if (current.isoformat() != change["as_of"] or following.isoformat() != next_date
                or following <= current or (current.year, current.month) == (following.year, following.month)):
            raise ValueError("invalid month boundary")
    except (TypeError, ValueError):
        raise ValueError("monthly order change requires the next month's first session") from None
    verified = _verified_assets(assets, snapshot)
    old, new = change["previous_base_shares"], change["base_shares"]
    old_cap, new_cap = change["previous_per_order_cap_yen"], change["per_order_cap_yen"]
    if (verified["resolved"] is not True or any(type(value) is not int or value <= 0
                                                for value in (old, new, old_cap, new_cap))
            or old % 100 or new % 100 or old == new or old_cap * new != new_cap * old):
        raise ValueError("invalid monthly order change")
    return change


def _monthly_change_field(change, assets, snapshot):
    change = _verified_monthly_change(change, assets, snapshot, change["next_session"])
    old, new = change["previous_base_shares"], change["base_shares"]
    old_cap, new_cap = change["previous_per_order_cap_yen"], change["per_order_cap_yen"]
    month = datetime.date.fromisoformat(change["next_session"])
    return {"name": "仮想購入株数変更",
            "value": (f"{month.year}年{month.month}月の新規買付\n"
                      f"**{old:,}株 → {new:,}株**\n"
                      f"1注文の上限 {old_cap:,}円 → {new_cap:,}円\n"
                      "保有中の株数は変更しません。")}


def _plan_label(row):
    return {
        'PLANNED_CONDITIONAL': '開始予定（始値などの条件つき）',
        'DAILY_CAP_STANDBY': '補欠候補（先順位の判定次第）',
        'CAPACITY': '見送り予定：保有枠不足',
        'CASH_INSUFFICIENT': '見送り予定：資金不足',
        'DUPLICATE_HELD': '見送り予定：同じ銘柄を保有中',
        'PRICE_CAP': '見送り予定：株価上限超過',
        'SIGNAL_PRICE_UNVERIFIED': '見送り予定：判定用株価未確認',
        'VERIFIED_RESTRICTED': '見送り予定：取引対象外',
        'HALTED_UNRESOLVED': '開始予定未確認：先行データ未確定',
    }.get(row['status'], '開始予定未確認')


def _format_opening_price(price):
    return f"{price:,.2f}".rstrip("0").rstrip(".")


def _opening_field(openings, attached, names=None):
    rows = openings["rows"]
    lines = [
        f"{_stock_link(symbol,names or {})}　{_format_opening_price(price)}円" if price is not None
        else f"{_stock_link(symbol,names or {})}　始値保留"
        for symbol, price in (rows[:5] if attached else rows)
    ]
    if attached:
        lines.append(f"全{len(rows)}銘柄は添付CSV")
    return {"name": "本日の始値（取引終了後に確認）", "value": "\n".join(lines)}

def _stock_label(symbol, names):
    company = names.get(symbol)
    company = (company[:60] + "…") if company and len(company) > 60 else company
    return symbol + (" " + re.sub(r"([\\`*_{}\[\]()<>|])", r"\\\1", company) if company else "")


def _stock_link(symbol, names):
    from ..notify import chart_components
    label = _stock_label(symbol, names)
    url = chart_components(symbol)[0]["components"][0]["url"]
    return f"[{label}]({url})"


def _company_names(root, run, snapshot):
    # Read only the hash-verified, already published presentation; no research.
    if "bundle_directory" not in run:
        return {}
    from .fundamentals import _manifest, _rows
    base = Path(run["bundle_directory"])
    manifest, _ = _manifest(base)
    if manifest["as_of"] != snapshot["as_of"] or manifest["source_version"] != run["source_version"]:
        raise ValueError("notification company-name generation differs")
    names = {}
    for row in _rows(base, manifest):
        name = row.get("companyName")
        if (row.get("chartAllowed") is False or row.get("identityStatus") == "PRELISTING_HISTORY_MAPPING_UNVERIFIED"
                or not isinstance(name, str) or not name.strip() or len(name) > 256):
            continue
        previous = names.get(row["symbol"])
        if previous is None or previous[0] < row["signalDate"]:
            names[row["symbol"]] = (row["signalDate"], name.strip())
    return {symbol: value[1] for symbol, value in names.items()}


def _check_exits(exits, snapshot):
    if (not isinstance(exits, dict) or set(exits) != {"session", "symbols", "snapshot_sha256"}
            or exits["snapshot_sha256"] != snapshot["payload_sha256"]
            or not isinstance(exits["session"], str)
            or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", exits["session"])
            or datetime.date.fromisoformat(exits["session"]) <= datetime.date.fromisoformat(snapshot["as_of"])
            or not isinstance(exits["symbols"], list) or not exits["symbols"]
            or any(not isinstance(s, str) or not re.fullmatch(r"[0-9A-Z]{4}", s) for s in exits["symbols"])
            or exits["symbols"] != sorted(set(exits["symbols"]))):
        raise ValueError("invalid next-session virtual exit schedule")


def _exit_field(exits, attached, names=None):
    symbols = exits["symbols"]
    lines = [_stock_link(symbol, names or {}) for symbol in (symbols[:3] if attached else symbols)]
    if attached:
        lines.append(f"全{len(symbols)}銘柄は添付CSV")
    return {"name": f"🟧 仮想保有終了予定｜{exits['session']} 始値", "value": "\n".join(lines)}


def _entry_field(entries, attached, names=None):
    symbols = entries["symbols"]
    plan = entries.get('entry_plan')
    if plan:
        symbols = [row['symbol'] for row in plan['rows']]
    plans = {row['symbol']: row for row in plan['rows']} if plan else {}
    flagged = set(entries.get("entry_day_rights", ()))
    def planned_line(symbol):
        label = _stock_link(symbol, names or {})
        if symbol in flagged:
            label += "　" + ENTRY_DAY_RIGHTS_LABEL
        if symbol not in plans:
            return label
        row = plans[symbol]
        icon = ('🟢' if row['status'] == 'PLANNED_CONDITIONAL' else '🟡' if row['status'] == 'DAILY_CAP_STANDBY'
                else '⏸' if _plan_label(row).startswith('見送り予定') else '❔')
        label = '**' + label + '**\n' + icon + ' ' + _plan_label(row)
        if row['status'] == 'PLANNED_CONDITIONAL':
            label += f"／始値{_format_opening_price(row['max_opening_yen'])}円以下"
        return label
    shown = "\n\n".join(planned_line(symbol) for symbol in (symbols[:3] if attached else symbols))
    if attached:
        shown += f"（全{len(symbols)}銘柄は添付CSV）"
        hidden = [symbol for symbol in symbols[3:] if symbol in flagged]
        if hidden:
            extra = "\n" + ENTRY_DAY_RIGHTS_LABEL + "　" + "・".join(hidden)
            if _discord_units(shown + extra) > 1024:
                extra = f"\n{ENTRY_DAY_RIGHTS_LABEL}　ほか{len(hidden)}銘柄は添付CSV"
            shown += extra
    if "shared_order" in entries:
        return {"name": f"🟦 仮想保有開始候補｜{entries['session']}", "value": shown}
    # Pending entries staged before the order rule retain their original text.
    return {
        "name": f"翌営業日の買付候補（{entries['session']}）",
        "value": (f"{shown}\n"
                  "支持線付近で終値の反発条件を満たした銘柄です。"
                  "翌営業日の取引終了後に日足始値を確認し、確認できない場合は保留します。"
                  "始値×設定株数が注文上限以内で、手数料込みの資金と保有枠が足りる場合が対象です。"
                  "保有の確定には当日の値幅と出来高の確認も必要です。"
                  "現時点では買付候補（未約定）です。"),
    }


def _entry_conditions_field(entries):
    if "shared_order" in entries:
        plan = entries.get("entry_plan")
        shares = entries["shared_order"]["base_shares"]
        cap = entries["shared_order"]["per_order_cap_yen"]
        max_positions = entries["shared_order"]["max_positions"]
        scaled_limit, remainder = divmod(cap * 100, shares)
        cap_text = f"{cap // 10_000:,}万円" if cap % 10_000 == 0 else f"{cap:,}円"
        if remainder:
            # Retain the exact ratio rather than rounding a nonterminating cap up.
            limit = f"（{cap_text}÷{shares:,}株）以下"
        else:
            limit = f"{scaled_limit // 100:,}.{scaled_limit % 100:02d}".rstrip("0").rstrip(".") + "円以下"
        # Older pending entries keep the exact wording they were staged with.
        cash_rule = "残資金内" if entries.get("fixed_zero_cost") is True else "手数料込みで残資金内"
        daily_cap = entries["shared_order"]["profit_daily_fill_cap"]
        priority = (f"利益優先：優先順で1日最大{daily_cap}件" if daily_cap is not None
                    else "利益優先：候補の優先順で判定")
        monthly = plan and plan.get("monthly_sizing") is True
        terms = f"{shares:,}株・1注文{cap_text}まで"
        if entries.get("monthly_sizing_pending") is True:
            terms = f"株数・注文上限は未確定（始値{limit}）"
        elif not plan or (monthly and not any(row["status"] == "PLANNED_CONDITIONAL" for row in plan["rows"])):
            terms += f"（始値{limit}）"
        if monthly:
            terms += "\n・翌月の新規買付は月末の総資産100万円ごとに100株（最低100株）"
        return {
            "name": "開始条件",
            "value": (f"・{terms}\n"
                      f"・{cash_rule}・保有枠（最大{max_positions:,}銘柄）以内／同じ銘柄の重複なし\n"
                      "・有効な日足・正の出来高・高値と安値の差を確認\n"
                      f"{priority}"
                      + ("\n※利益優先の試算です。始値や先順位の開始後の残資金で予定が変わります。" if plan else "")),
        }
    return None


def _delivery_sha(batch):
    embed = batch["payload"]["embeds"][0]
    return digest({
        **batch, "batch_id": "",
        "payload": {**batch["payload"], "embeds": [{**embed, "footer": None}]},
    })


def _discord_units(text):
    return len(text.encode("utf-16-le")) // 2


def _batch(snapshot, rows, report_url, company_names=None, *, late_delivery=None):
    from ..notify import chart_components

    date = snapshot["as_of"]
    pending = [row for row in rows if row[2] == "PENDING"]
    counts = _counts(pending)
    symbols = sorted({payload["symbol"] for _, payload, _ in pending if payload.get("kind") != SUMMARY})
    chart_links = [(symbol, chart_components(symbol)[0]["components"][0]["url"]) for symbol in symbols]
    delayed = snapshot["observation_kind"] == DELAYED
    fields = []
    if late_delivery is not None:
        if delayed or late_delivery['target_date'] != date or late_delivery['snapshot_sha256'] != snapshot['payload_sha256']:
            raise ValueError('late notification context differs')
        actual = datetime.datetime.fromisoformat(late_delivery['delivery_started_at']).astimezone(JST)
        fields.append({'name': '遅延配信', 'value': f'{date}分の検証・公開完了後のお知らせです。\n配信開始 {actual:%Y-%m-%d %H:%M:%S} JST'})
    if delayed:
        observed = datetime.datetime.fromisoformat(snapshot["observed_at"]).astimezone(JST)
        fields.append({"name": "実際の観測日時（日本時間）", "value": observed.strftime("%Y-%m-%d %H:%M:%S")})
    embed = {
        "title": f"天底極致 Cloud 2.0｜{date}" + ("（遅延実行）" if delayed else "（遅延配信）" if late_delivery else ""),
        "url": urljoin(report_url, "weak_early_beta_latest.html"),
        "fields": fields,
        "color": 0x5B8DEF,
    }
    summary = next((payload for _, payload, _ in pending if payload.get("kind") == SUMMARY), {})
    assets = summary.get("portfolio_assets")
    # Keep the exact rendering and attachment thresholds of already staged notices.
    show_mode = summary.get("profit_including_events_v1") is True
    measure = _discord_units if show_mode else len
    description_sections = []
    if assets is not None:
        asset = _asset_field(_verified_assets(assets, snapshot))
        description_sections.append(f"**{asset['name']}**\n{asset['value']}")
    if show_mode:
        description_sections.append(f"**{PROFIT_MODE_LABEL}**")
    dashboard_updated = summary.get("dashboard_updated") is True
    if dashboard_updated:
        if summary.get("count") != 0 or symbols or summary.get("signal_date") != date:
            raise ValueError("zero-result update summary differs from daily batch")
        description_sections.append(
            f"ダッシュボードを更新しました\n新規検出：0件\n{date}分の更新が完了しました")
    if "monthly_order_change" in summary:
        if delayed:
            raise ValueError("delayed observation cannot announce a monthly order change")
        change = _monthly_change_field(summary["monthly_order_change"], assets, snapshot)
        description_sections.append(f"**{change['name']}**\n{change['value']}")
    entries = summary.get("next_session_entries")
    exits = summary.get("next_session_exits")
    if exits is not None:
        _check_exits(exits, snapshot)
        if entries is not None and entries["session"] != exits["session"]:
            raise ValueError("entry and exit sessions differ")
    openings = summary.get("closing_openings")
    attach_details = False
    for details, field_builder in ((entries, _entry_field), (exits, _exit_field), (openings, _opening_field)):
        if details is not None:
            if delayed or details["snapshot_sha256"] != snapshot["payload_sha256"]:
                raise ValueError("daily notification details differ from the verified live snapshot")
            field = field_builder(details, attached=False, names=company_names)
            if late_delivery is not None and details is openings:
                field['name'] = '対象日の始値（取引終了後に確認）'
            if measure(field["value"]) > 1024:
                field = field_builder(details, attached=True, names=company_names)
                if show_mode and measure(field["value"]) > 1024:
                    # Long escaped names can overflow even the short CSV preview.
                    field = field_builder(details, attached=True)
                attach_details = True
            fields.append(field)
    if entries is not None:
        conditions = _entry_conditions_field(entries)
        if conditions is not None:
            fields.append(conditions)
    attachment = _attachment(date, chart_links, entries, openings, exits) if attach_details else None
    if chart_links:
        lines = [_stock_link(symbol, company_names or {}) for symbol, _ in chart_links]
        heading = "🔎 **監視開始**\n"
        description = "\n\n".join([*description_sections, heading + "\n".join(lines)])
        other_chars = measure(embed["title"]) + measure(FOOTER_PREFIX) + 64 + sum(
            measure(field["name"]) + measure(field["value"]) for field in fields
        )
        if measure(description) > min(4096, 6000 - other_chars):
            attachment = attachment or _attachment(date, chart_links, entries, openings, exits)
            description = "\n\n".join([*description_sections,
                heading + "全銘柄のチャートリンクは添付CSVをご覧ください。\n" + " ・ ".join(lines[:8])])
        embed["description"] = description
    elif description_sections:
        embed["description"] = "\n\n".join(description_sections)
    payload = {"content": "", "embeds": [embed], "allowed_mentions": {"parse": []}}
    if symbols or entries or exits or openings is not None or dashboard_updated:
        payload["components"] = [{"type": 1, "components": [{
            "type": 2, "style": 5, "label": "Cloudダッシュボードで試算を確認", "url": embed["url"],
        }]}]
    if attachment is not None:
        payload["attachments"] = [{"id": 0, "filename": attachment["filename"]}]
    batch = {
        "batch_id": "", "signal_date": date, "event_ids": [event_id for event_id, _, _ in pending],
        "snapshot_sha256": snapshot["payload_sha256"], "source_sha256": snapshot["source_sha256"],
        "observation_kind": snapshot["observation_kind"], "observed_at": snapshot.get("observed_at"),
        "payload": payload, "attachment": attachment, **counts,
    }
    batch["batch_id"] = _delivery_sha(batch)
    return batch


def _signal_webhook():
    from .. import notify

    target = urlparse(os.environ.get(notify.WEBHOOK_ENV, "").strip())
    match = re.fullmatch(r"/api/(?:v\d+/)?webhooks/(\d+)/[A-Za-z0-9_.-]+/?", target.path)
    if (target.scheme != "https" or target.netloc not in {"discord.com", "discordapp.com"}
            or not match or target.query or target.fragment):
        raise RuntimeError("existing_signal_transport_unavailable")
    return target.geturl(), match[1]


def _verify_destination(url, webhook_id):
    from .. import notify

    try:
        response = notify.requests.get(
            url, headers=DISCORD_HEADERS, allow_redirects=False, timeout=30,
        )
        metadata = response.json() if response.status_code == 200 else {}
        if (str(metadata.get("id")) == webhook_id
                and str(metadata.get("guild_id")) == notify.GUILD_ID
                and str(metadata.get("channel_id")) == notify.CHANNEL_ID):
            return
    except Exception:
        pass
    raise RuntimeError("existing_signal_destination_unverified")

def _field_values(embed):
    return [(f.get("name"), f.get("value"), bool(f.get("inline"))) for f in embed.get("fields", [])]


def _matches_discord(message, batch, *, webhook_id, channel_id):
    if (not isinstance(message, dict) or not re.fullmatch(r"\d+", str(message.get("id", "")))
            or str(message.get("channel_id")) != channel_id
            or str(message.get("webhook_id")) != webhook_id
            or message.get("content") != batch["payload"]["content"]):
        return False
    embeds = message.get("embeds", [])
    if len(embeds) != 1:
        return False
    expected = batch["payload"]["embeds"][0]
    actual = embeds[0]
    if (any(actual.get(key) != expected.get(key) for key in ("title", "url", "description", "color"))
            or actual.get("footer", {}).get("text") != expected.get("footer", {}).get("text")
            or _field_values(actual) != _field_values(expected)):
        return False
    if "components" in batch["payload"]:
        rows = message.get("components")
        if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict) or rows[0].get("type") != 1:
            return False
        buttons = rows[0].get("components")
        expected = batch["payload"]["components"][0]["components"][0]
        if (not isinstance(buttons, list) or len(buttons) != 1 or not isinstance(buttons[0], dict)
                or buttons[0].get("disabled") is True
                or any(buttons[0].get(key) != value for key, value in expected.items())):
            return False
    attachments = [(file.get("filename"), file.get("size")) for file in message.get("attachments", [])]
    file = batch["attachment"]
    return attachments == ([(file["filename"], len(file["text"].encode("utf-8")))] if file else [])


def default_transport():
    from .. import notify

    url, webhook_id = _signal_webhook()
    _verify_destination(url, webhook_id)

    def send(batch):
        try:
            file = batch["attachment"]
            body = {"json": batch["payload"]}
            if file is not None:
                body = {
                    "data": {"payload_json": encode(batch["payload"])},
                    "files": {"files[0]": (file["filename"], file["text"].encode("utf-8"), "text/csv")},
                }
            response = notify.requests.post(
                url, params={"wait": "true", "with_components": "true"}, headers=DISCORD_HEADERS,
                allow_redirects=False, timeout=30, **body,
            )
            message = response.json() if response.status_code == 200 else None
            if _matches_discord(message, batch, webhook_id=webhook_id, channel_id=notify.CHANNEL_ID):
                return {"confirmed": True, "message_id": str(message["id"])}
        except Exception:
            raise RuntimeError("existing_notification_transport_failed_reconcile_before_retry") from None
        return {"confirmed": False}

    return send

def _lookup_discord(batch):
    from .. import notify

    _, webhook_id = _signal_webhook()
    token = (os.environ.get("WEAK_EARLY_BETA_DISCORD_BOT_TOKEN") or os.environ.get("DISCORD_TOKEN") or "").strip()
    if not token:
        raise ValueError("notification outcome unconfirmed; existing Discord history access required")
    try:
        response = notify.requests.get(
            f"https://discord.com/api/v10/channels/{notify.CHANNEL_ID}/messages",
            params={"limit": 100}, headers={**DISCORD_HEADERS, "authorization": f"Bot {token}"},
            allow_redirects=False, timeout=30,
        )
        if response.status_code != 200:
            raise ValueError("unexpected Discord history status")
        matches = [
            message for message in response.json()
            if _matches_discord(message, batch, webhook_id=webhook_id, channel_id=notify.CHANNEL_ID)
        ]
    except Exception:
        raise ValueError("notification outcome unconfirmed; Discord history lookup failed") from None
    if len(matches) == 1:
        return str(matches[0]["id"])
    raise ValueError("notification outcome unconfirmed; expected one exact Discord message")


def notify_day(root, *, date, dry_run, report_url, transport=None, reconcile_only=False, late=False, allow_late=False):
    if dry_run and reconcile_only:
        raise ValueError("choose either dry run or Discord reconciliation")
    root = Path(root).resolve()
    run = read(root / "latest-run.json")
    snapshot = read(run["snapshot_file"])
    publication = read(root / "latest-publication.json")
    def verify_late():
        actual = datetime.datetime.now(JST).date().isoformat()
        if allow_late and date > actual:
            raise ValueError('future notification prohibited')
        if late or allow_late and date < actual:
            from .late_notifications import late_context, verify_late_release
            verify_late_release(root)
            return late_context(root, date=date, run=run, snapshot=snapshot, publication=publication)
    late_delivery = verify_late()
    from .operational_admission import action_context, publication_gate_verified

    def verify_finite_admission():
        if publication.get("operational_gate_continuity_verified") is True:
            action_context(
                root.parents[2], date=date, run=run, snapshot=snapshot, publication=publication, required=True,
            )

    verify_finite_admission()
    if (date != snapshot["as_of"] or run["strategy"] != "A_BASE"
            or run["snapshot_sha256"] != snapshot["payload_sha256"]):
        raise ValueError("matching New A daily snapshot required")
    if (digest({k: v for k, v in snapshot.items() if k != "payload_sha256"}) != snapshot["payload_sha256"]
            or run["source_sha256"] != snapshot["source_sha256"]
            or run["source_version"] != publication.get("source_version")):
        raise ValueError("private notification source bytes changed")
    kind = snapshot["observation_kind"]
    local_historical_preview = (
        dry_run and kind == "DRY_RUN_HISTORICAL" and publication.get("local_d1_emulation") is True
    )
    if (publication.get("snapshot_sha256") != snapshot["payload_sha256"]
            or publication.get("active_readback_verified") is not True
            or (not local_historical_preview
                and (not publication_gate_verified(publication) or publication.get("published") is not True))):
        raise ValueError("verified private publication required")
    if kind == DELAYED:
        from .delayed_recovery import delivery_context
        delivery_context(root.parents[2], snapshot, publication)
    if not dry_run and kind not in {"LIVE_OBSERVATION", DELAYED}:
        raise ValueError("historical/catchup notifications prohibited")
    summary = None
    signals = eligible(snapshot)
    if kind in {"LIVE_OBSERVATION", DELAYED}:
        count_field = "delayed_scheduled_signals" if kind == DELAYED else "new_live_signals"
        if (snapshot.get("data_status") not in {"COMPLETED", "COMPLETED_WITH_HELD_SYMBOLS"}
                or snapshot.get(count_field) != len(signals)):
            raise ValueError("completed New A detection result required")
    def waiting_receipt(readiness, *, staged=False, checked=False, pending=None):
        return {
            "date": date, "dry_run": dry_run, **_counts([]), "strategy": "A_BASE",
            "source_sha256": snapshot["source_sha256"], "snapshot_sha256": snapshot["payload_sha256"],
            "status": WAITING, "fundamental_readiness": readiness,
            "notification_staged": staged, "old_ledger_written": False,
            "external_sends": 0, "pending_discord_messages": pending,
            "new_discord_messages": 0, "existing_outbox_checked": checked,
        }

    readiness = None
    if not reconcile_only and not local_historical_preview:
        readiness = notification_readiness(root, date=date, run=run, snapshot=snapshot, publication=publication)
        if readiness["ready"] is not True:
            return waiting_receipt(readiness)
    build_summary_details = None
    if _fresh_ordinary_result(run, snapshot, publication):
        build_summary_details = lambda: _summary_details(root, snapshot)
    if signals or build_summary_details is not None:
        summary = {
            "kind": SUMMARY, "event_id": digest(["A_BASE", date, SUMMARY]), "signal_date": date,
            "count": len({event["symbol"] for event in signals}), "strategy": "A_BASE",
            "signal_phase": "WATCH_STARTED", "execution_status": "NOT_EXECUTED",
        }
        if kind == "LIVE_OBSERVATION":
            # Freeze the shared (no personal exclusions) scope on new daily summaries only.
            summary["profit_including_events_v1"] = True
        if not signals and build_summary_details is not None:
            # Only a fresh completed ordinary publication gets this notice.
            # Replay, catchup and unknown research retain their original gates.
            summary["dashboard_updated"] = True
        if kind == DELAYED:
            summary.update(
                observation_kind=kind, observed_at=snapshot["observed_at"],
                delayed_recovery=snapshot["delayed_recovery"],
            )

    outbox = Outbox(root / "notification-outbox.sqlite")
    try:
        staged = []
        if not reconcile_only:
            # A fresh verified zero-result day also confirms the dashboard
            # update. Existing staged bytes and historical days stay unchanged.
            staged = outbox.stage(snapshot, publication, existing_notifications_enabled=True, summary=summary,
                                  build_summary_details=build_summary_details)
        rows = outbox.day_rows(date)
        reconciled = False
        if any(status == ATTEMPTED for _, _, status in rows):
            if not reconcile_only:
                raise ValueError("notification outcome unconfirmed; use --reconcile-only before retry")
            batch = outbox.unconfirmed_batch(date)
            if (batch["signal_date"] != date or batch["snapshot_sha256"] != snapshot["payload_sha256"]
                    or _delivery_sha(batch) != batch["batch_id"]):
                raise ValueError("notification batch differs from verified snapshot")
            verify_finite_admission()
            outbox.confirm_batch(batch, _lookup_discord(batch))
            reconciled = True
            rows = outbox.day_rows(date)
            if any(status == ATTEMPTED for _, _, status in rows):
                raise ValueError("other notification outcomes remain unconfirmed")
        counts = _counts([row for row in rows if row[2] == "PENDING"])
        sent = 0
        if not dry_run and not reconcile_only and any(counts.values()):
            target = urlparse(report_url)
            if target.scheme != "https" or not target.netloc:
                raise ValueError("existing Cloud report URL is required before send")
            send = transport or default_transport()
            verify_finite_admission()
            readiness = notification_readiness(root, date=date, run=run, snapshot=snapshot, publication=publication)
            if readiness["ready"] is not True:
                return waiting_receipt(readiness, staged=bool(staged), checked=True, pending=int(any(counts.values())))
            late_delivery = verify_late()
            batch = outbox.claim_batch(date, lambda current: _batch(snapshot, current, report_url,
                _company_names(root, run, snapshot), late_delivery=late_delivery))
            if batch is not None:
                receipt = send(batch)
                if (not isinstance(receipt, dict) or receipt.get("confirmed") is not True
                        or not isinstance(receipt.get("message_id"), str) or not receipt["message_id"].strip()):
                    raise RuntimeError("notification_unconfirmed_reconcile_before_retry")
                outbox.confirm_batch(batch, receipt["message_id"])
                counts = {name: batch[name] for name in counts}
                sent = 1
            else:
                counts = _counts([])
        result = {
            "date": date, "dry_run": dry_run, **counts, "strategy": "A_BASE",
            "source_sha256": snapshot["source_sha256"], "snapshot_sha256": snapshot["payload_sha256"],
            "old_ledger_written": False, "external_sends": sent,
            "pending_discord_messages": int((dry_run or reconcile_only) and any(counts.values())),
        }
        if reconcile_only:
            result["reconciled_batch"] = reconciled
        elif readiness is not None:
            result["fundamental_readiness"] = readiness
        return result
    finally:
        outbox.close()
