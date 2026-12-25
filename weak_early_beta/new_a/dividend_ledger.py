"""Corporate-action observations and immutable per-generation virtual dividend payments."""
from datetime import date
from decimal import Decimal
from pathlib import Path
import re
import sys

from .files import atomic_write, digest, file_sha, read

HISTORY_END = "2026-12-25"
_LOOKBACK = 185


def observe(ticker, source, dates, as_of):
    """Undo only splits after the ex date. The ledger uses nominal shares at the prior close."""
    symbol = str(ticker).removesuffix(".T")
    if not re.fullmatch("[0-9A-Z]{4}", symbol):
        return []
    payments = source["dividends"].fillna(0)
    rows = []
    for pos in payments.to_numpy().nonzero()[0]:
        ex = dates[pos].date().isoformat()
        if not HISTORY_END < ex <= as_of:
            continue
        if (date.fromisoformat(as_of) - date.fromisoformat(ex)).days > _LOOKBACK:
            continue
        value = Decimal(str(payments.iloc[pos]))
        for ratio in source["stock_splits"].iloc[pos + 1:].dropna():
            if ratio:
                value *= Decimal(str(ratio))
        if value.is_finite() and value > 0:
            rows.append([symbol, ex, float(round(value, 5))])
    return rows


def _root(repo):
    return Path(repo) / ".cache" / "weak_early_beta" / "dividends"


def save_observations(repo, as_of, observations):
    if date.fromisoformat(as_of).isoformat() != as_of:
        raise ValueError("invalid dividend session")
    values = sorted(observations)
    atomic_write(_root(repo) / "observations" / (as_of + ".json"),
                 {"as_of": as_of, "rows": values, "sha256": digest(values)})


def _windows(bundle, manifest):
    dates = manifest["input_header"]["calendar"]
    days = {day: i for i, day in enumerate(dates)}
    windows = set()
    for part in manifest["collections"]["intents"]:
        path = (bundle / part["name"]).resolve(strict=True)
        if not path.is_relative_to(bundle) or path.stat().st_size != part["bytes"] or file_sha(path) != part["sha256"]:
            raise ValueError("dividend candidate source mismatch")
        rows = read(path)
        if len(rows) != part["rows"]:
            raise ValueError("invalid dividend candidate count")
        for intent in rows:
            # The longest existing mode spans eight sessions including entry.
            first = days[intent["trigger_date"]] + 1
            for ex in dates[first + 1:first + 8]:
                if ex > HISTORY_END:
                    windows.add((intent["symbol"], ex))
    return windows


def prepare_payments(repo, bundle):
    """Use the same verified payment snapshot for member rendering and the next-entry plan."""
    bundle = Path(bundle).resolve(strict=True)
    manifest = read(bundle / "manifest.json")
    as_of = manifest["as_of"]
    if as_of <= HISTORY_END:
        return
    version = manifest["source_version"]
    if not re.fullmatch("[a-f0-9]{64}", version) or date.fromisoformat(as_of).isoformat() != as_of:
        raise ValueError("invalid dividend generation")
    root = _root(repo)
    target = root / "generations" / (version + ".json")
    if target.exists():
        checked = read(target)
        if (checked["source"] != version or checked["as_of"] != as_of
                or digest(checked["payments"]) != checked["sha256"]):
            raise ValueError("inconsistent dividend generation")
        return
    from .dividend_updates import lookup_payment, DividendLookupError
    snapshot = read(root / "observations" / (as_of + ".json"))
    if snapshot["as_of"] != as_of or digest(snapshot["rows"]) != snapshot["sha256"]:
        raise ValueError("inconsistent dividend observations")
    eligible = _windows(bundle, manifest)
    # Carry pending entitlements through a temporary gap in provider coverage.
    observed = {}
    snapshots = sorted(p for p in (root / "observations").glob("????-??-??.json")
                       if p.stem <= as_of)
    for path in snapshots:
        data = read(path)
        if data["as_of"] != path.stem or digest(data["rows"]) != data["sha256"]:
            raise ValueError("inconsistent retained dividend observations")
        for symbol, ex, yen in data["rows"]:
            if (symbol, ex) in eligible and ex <= path.stem:
                observed[symbol, ex] = yen
    booked = []
    pending = []
    for (symbol, ex), yen in sorted(observed.items()):
        frozen = root / "paid" / f"{symbol}-{ex}.json"
        if frozen.exists():
            prior = read(frozen)
            event = prior["payment"]
            if (digest(event) != prior["sha256"] or (event["symbol"], event["ex"]) != (symbol, ex)):
                raise ValueError("inconsistent retained dividend receipt")
            if event["pay"] <= as_of and event["pub"] <= as_of:
                booked.append(event)
            continue
        try:
            event = lookup_payment(symbol, ex, yen, as_of, root / "disclosures")
        except DividendLookupError as exc:
            pending.append([symbol, ex, str(exc)])
            print(f"Cloud dividend pending verification: {symbol} {ex}", file=sys.stderr)
            continue
        if event and event["pub"] <= as_of and event["pay"] <= as_of:
            atomic_write(frozen, {"payment": event, "sha256": digest(event)})
            booked.append(event)
        else:
            pending.append([symbol, ex, event["pay"] if event else None])
    content = digest([[e["symbol"], e["ex"], e["pub"], e["pay"], e["name"], round(e["yen"] * 10000),
                       e["source"]] for e in booked])
    atomic_write(target, {"source": version, "as_of": as_of, "payments": booked, "content": content,
                          "sha256": digest(booked), "pending": pending})
