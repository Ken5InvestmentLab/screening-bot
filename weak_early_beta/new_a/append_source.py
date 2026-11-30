"""Append one observed session; provider restatements never replace saved quotes.

Only declared new share actions may change the continuous feature-price units.
The original actual OHLCV, observations and completed trade amounts stay fixed.
"""
from __future__ import annotations

import json
import numpy as np
import pandas as pd

from ..corporate_actions import (
    ACTUAL_COLUMNS, ACTION_SOURCE, OHLC, CorporateActionError,
    _dates, _historical_actions, _off_session_events, normalize_daily,
)


def canonicalize_append_basis(frame):
    """Use one date dtype when frozen and new symbol vintages share a CSV."""
    result = frame.copy(deep=False)
    result["basis_asof"] = _dates(pd.to_datetime(frame["basis_asof"], format="mixed", errors="raise"))
    return result


def append_session(previous, incoming, target, *, archive=None):
    target = _dates([target])[0]
    if previous is None or previous.empty:
        raise CorporateActionError("append-only source requires an established previous corpus")
    if not previous.attrs.get("source_sha256"):
        raise CorporateActionError("append-only source requires a verified previous source identity")
    if _dates(previous.date).max() >= target:
        raise CorporateActionError("append-only target must follow the frozen source")
    raw = incoming.copy(deep=False)
    raw.attrs = {}
    raw = raw.copy()
    raw["date"] = _dates(raw.date)
    if raw.date.max() > target:
        raise CorporateActionError("append-only provider has rows after the target session")
    incoming_groups = {str(s): g for s, g in raw.groupby("symbol", sort=False)}
    output, skipped, actions, seeds = [], {}, [], []
    added = 0
    archive_info = None
    for symbol, old in previous.groupby("symbol", sort=False):
        old = old.sort_values("date", kind="mergesort").reset_index(drop=True).copy()
        old.attrs = {}
        # Validate saved evidence even if today's vendor response is missing.
        normalize_daily(old)
        current = incoming_groups.pop(str(symbol), None)
        if current is None:
            output.append(old)
            skipped[str(symbol)] = "MISSING_TARGET_QUOTE"
            continue
        basis = _dates(old.basis_asof).max()
        try:
            current_actions = _historical_actions(current, target)
            old_actions = _historical_actions(old, basis)
            # A truncated/relisted code cannot prove continuity. Historical
            # numeric changes are ignored, but an action/identity conflict isn't.
            if current.date.min() > old.date.max():
                raise CorporateActionError("SECURITY_CONTINUITY_UNCONFIRMED")
            coverage = current.date.min()
            visible_old = [e for e in old_actions if pd.Timestamp(e["effective_date"]) >= coverage]
            visible_current = [e for e in current_actions if coverage <= pd.Timestamp(e["effective_date"]) <= basis]
            if visible_old != visible_current:
                raise CorporateActionError("HISTORICAL_ACTION_JOURNAL_CHANGED")
            new_actions = [e for e in current_actions if basis < pd.Timestamp(e["effective_date"]) <= target]
            today = current.loc[current.date.eq(target)].copy()
            if len(today) > 1:
                raise CorporateActionError("DUPLICATE_TARGET_QUOTE")
            # Preserve existing quarantine and its hash-bound whole-symbol
            # evidence, rather than silently releasing it through a new quote.
            from ..jpx_holds import verify as verify_hold, apply as apply_hold
            hold = verify_hold(old)
            if not old.source_usable.astype(str).str.lower().eq("true").any() and not hold:
                raise CorporateActionError("PRIOR_SOURCE_QUARANTINE")
            if hold:
                lineage = previous.attrs.get("jpx_hold_lineage", {})
                if (archive is None or lineage.get("dailySha256") != previous.attrs["source_sha256"]
                        or hold not in lineage.get("holds", [])):
                    raise CorporateActionError("PRIOR_QUARANTINE_LINEAGE_UNCONFIRMED")
                # Whole-symbol hold digests bind the price units as well. A new
                # action needs separate review for that uncertain security.
                if new_actions:
                    raise CorporateActionError("QUARANTINED_NEW_ACTION_REQUIRES_REVIEW")
            if today.empty and not new_actions:
                raise CorporateActionError("MISSING_TARGET_QUOTE")
            changed = old.copy()
            for event in new_actions:
                date, ratio = pd.Timestamp(event["effective_date"]), float(event["ratio"])
                if not np.isfinite(ratio) or ratio <= 0:
                    raise CorporateActionError("INVALID_NEW_ACTION")
                mask = changed.date.lt(date)
                for name in OHLC:
                    changed.loc[mask, name] /= ratio
                changed.loc[mask, "volume"] *= ratio
                changed.loc[mask, "split_factor"] *= ratio
            changed["basis_asof"] = target
            # Retain every prior off-session action, and add only genuinely new
            # declarations. No missing price session is fabricated.
            detached = _off_session_events(old)
            detached += [dict(e, source=ACTION_SOURCE) for e in new_actions
                         if today.empty or pd.Timestamp(e["effective_date"]) != target]
            changed["off_session_actions"] = ""
            if not today.empty:
                today["off_session_actions"] = ""
                today = normalize_daily(today, basis_asof=target)
                changed = pd.concat([changed, today], ignore_index=True)
            if detached:
                changed.at[changed.index[-1], "off_session_actions"] = json.dumps([
                    {"effective_date": str(pd.Timestamp(e["effective_date"]).date()),
                     "ratio": float(e["ratio"]), "source": ACTION_SOURCE}
                    for e in detached
                ], separators=(",", ":"))
            if hold:
                if archive_info is None:
                    archive_info = archive.verified_revision_info()
                changed = apply_hold(changed, str(symbol), [],
                    previous_source_sha256=previous.attrs["source_sha256"],
                    acquisition_manifest_sha256=archive_info["manifestSha256"],
                    acquisition_inventory_sha256=archive_info["responseInventorySha256"], carried=hold)
            checked = normalize_daily(changed)
            # Validation may reconstruct floats. Saved contemporaneous values
            # remain the exact originals, including on a later share action.
            for name in ACTUAL_COLUMNS:
                checked.loc[checked.date.lt(target), name] = old[name].to_numpy()
            output.append(checked)
            added += len(today)
            actions.extend(dict(e, symbol=str(symbol)) for e in new_actions)
        except CorporateActionError as exc:
            # No retrospective judgment or fabricated price for an uncertain
            # security. Keep the old group and omit only today's new observation.
            output.append(old)
            skipped[str(symbol)] = str(exc)
    # Start a new security with today's observed row only. Past vendor history
    # isn't backfilled, so it cannot produce a retrospective signal or bypass
    # the existing minimum feature history. Future observed days form its seed.
    for symbol, current in incoming_groups.items():
        today = current.loc[current.date.eq(target)].copy()
        if len(today) != 1:
            skipped[symbol] = "MISSING_OR_DUPLICATE_TARGET_QUOTE"
            continue
        today["off_session_actions"] = ""
        try:
            today = normalize_daily(today, basis_asof=target)
        except CorporateActionError as exc:
            skipped[symbol] = str(exc)
            continue
        output.append(today)
        added += 1
        seeds.append(symbol)
    result = canonicalize_append_basis(pd.concat(output, ignore_index=True))
    result.attrs["source_revision_receipt"] = {
        "identity": "CLOUD_APPEND_ONLY_SOURCE_V1", "targetSession": str(target.date()),
        "previousSourceSha256": previous.attrs["source_sha256"],
        "previousRows": len(previous), "appendedRows": added,
        "frozenActualOHLCV": True, "newShareActions": actions,
        "newSecuritySeeds": seeds,
        "skippedTargetSymbols": skipped,
    }
    return result
