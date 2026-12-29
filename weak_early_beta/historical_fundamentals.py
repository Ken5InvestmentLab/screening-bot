"""As-of historical fundamental backfill isolated from the live beta queue."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Iterable
from urllib.parse import urlparse

import pandas as pd

from .ledger import DEFAULT_LEDGER, read_ledger
from .impact import normalize_report_material_impact


ROOT = Path(__file__).resolve().parents[1]
WORKER_OUT = ROOT / "weak_early_beta" / "fundamental_worker" / "out"
DEFAULT_RECEIPTS = WORKER_OUT / "historical_backfill_receipts.json"
DEFAULT_MANIFEST = WORKER_OUT / "historical_backfill_manifest.json"
DEFAULT_BATCH = WORKER_OUT / "historical_backfill_batch.json"
DEFAULT_BATCH_REPORTS = WORKER_OUT / "historical_backfill_reports.json"
FIELD_ORDER = (
    "材料インパクト",
    "事業概要",
    "足元材料",
    "ファンダ要点",
    "注意点",
    "開示リンク",
    "Sources",
)
MATERIAL_IMPACT_LABELS = (
    "ポジティブ材料",
    "ネガティブ材料",
    "様子見",
    "混在/要確認",
)
DETECTION_TIME = "16:15:00+09:00"


def _read_json(path: Path, default):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    temporary.replace(path)


def _iso_date(value) -> str:
    return pd.Timestamp(value).strftime("%Y-%m-%d")


def detection_cutoff(signal_date) -> str:
    """Use the beta runner's 16:15 JST scheduled scan as a fixed historical proxy."""
    return f"{_iso_date(signal_date)}T{DETECTION_TIME}"


def identity(signal_date, symbol: str) -> str:
    return f"{_iso_date(signal_date)}|{str(symbol).strip()}"


def _receipt_map(receipts: Iterable[dict]) -> dict[str, dict]:
    return {
        identity(
            item.get("signal_date", item.get("signalDate")),
            item.get("symbol", item.get("symbolCode", "")),
        ): item
        for item in receipts
    }


def _fields(report: dict) -> dict[str, str]:
    entries = report.get("fields", [])
    values = {
        str(field.get("name", "")).strip(): str(field.get("value", "")).strip()
        for field in entries
        if isinstance(field, dict)
    }
    return values


def analysis_timestamp(value: str) -> pd.Timestamp:
    """Require an explicit analysis instant, including seconds and timezone."""
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?(?:Z|[+-]\d{2}:\d{2})", value):
        raise ValueError("analysisCutoff must be an ISO timestamp with seconds and timezone")
    try:
        timestamp = pd.Timestamp(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("analysisCutoff must be a valid ISO timestamp") from exc
    if pd.isna(timestamp) or timestamp.tzinfo is None:
        raise ValueError("analysisCutoff must be a valid timezone-aware timestamp")
    return timestamp


def validate_historical_report(report: dict) -> str:
    """Keep historical evidence fixed to the scheduled signal-date proxy."""
    return _validate_report(report, detection_cutoff(report["signalDate"]), forward=False)


def validate_forward_report(report: dict, claim: dict, *, html_only: bool = False, issuer_review=None) -> str:
    """Validate live evidence against its immutable analysis-start claim stamp."""
    if report.get("auditStatus") != "pass":
        raise ValueError("forward report requires auditStatus='pass'")
    if claim.get("signalType") != "WEAK_EARLY_BETA":
        raise ValueError("forward validation requires a WEAK_EARLY_BETA claim")
    if str(report.get("symbolCode", "")) != str(claim.get("symbolCode", "")):
        raise ValueError("report/claim symbol mismatch")
    if _iso_date(report["signalDate"]) != _iso_date(claim["signalDate"]):
        raise ValueError("report/claim signal date mismatch")
    if claim.get("alertId") and report.get("alertId") != claim["alertId"]:
        raise ValueError("report/claim alert mismatch")
    cutoff = str(claim.get("analysisCutoff", claim.get("receivedAt", ""))).strip()
    analysis_timestamp(cutoff)
    if issuer_review is not None and report.get("symbolName") != claim.get("symbolName"):
        raise ValueError("reviewed issuer and immutable claim name differ")
    return _validate_report(report, cutoff, forward=True, html_only=html_only, issuer_review=issuer_review)


def validate_forward_reports(claim: dict, reports: list[dict], *, html_only: bool = False, issuer_review=None) -> list[str]:
    """Require exactly one audited snapshot for every alert in the owned batch."""
    alerts = claim.get("alerts", [])
    if not isinstance(alerts, list) or any(not isinstance(alert, dict) for alert in alerts):
        raise ValueError("forward claim alerts must be a list of objects")
    if not isinstance(reports, list) or any(not isinstance(report, dict) for report in reports):
        raise ValueError("forward reports must be a list of objects")
    claim_ids = [str(alert.get("alertId", "")).strip() for alert in alerts]
    report_ids = [str(report.get("alertId", "")).strip() for report in reports]
    if any(not value for value in (*claim_ids, *report_ids)) or len(set(claim_ids)) != len(claim_ids) or len(set(report_ids)) != len(report_ids):
        raise ValueError("forward claim/report alert IDs must be non-empty and unique")
    if set(claim_ids) != set(report_ids) or claim.get("claimedCount", len(alerts)) != len(alerts):
        raise ValueError("forward reports must exactly match the claimed alert batch")
    lookup = dict(zip(claim_ids, alerts))
    if issuer_review is not None:
        documents = issuer_review.get("documents", []) if isinstance(issuer_review, dict) else []
        expected = [(r["alertId"], d.get("url")) for r in reports for d in r.get("disclosures", [])
                    if isinstance(d, dict) and isinstance(d.get("verifiedVisibleBy"), dict)
                    and d["verifiedVisibleBy"].get("format") == "issuer-reviewed-public-by-v2"]
        if (not html_only or not documents or not isinstance(documents, list)
                or issuer_review.get("claimId") != claim.get("claimId")
                or not re.fullmatch("[0-9a-f]{64}", str(claim.get("claimId", "")))
                or len(documents) != len(expected) or len(set(expected)) != len(expected)
                or any(not isinstance(d, dict) or (d.get("alertId"), d.get("url")) not in expected for d in documents)):
            raise ValueError("reviewed publications differ from the exact Cloud batch")
    return [validate_forward_report(report, lookup[report_id], html_only=html_only, issuer_review=issuer_review)
            for report, report_id in zip(reports, report_ids)]


_VISIBLE_BY_ORIGINAL = "https://www.look-holdings.jp/irinfo/monthly/pdf/261210.pdf"


def _check_reviewed_visibility(item: dict, report: dict, cutoff: pd.Timestamp, links: str) -> None:
    """Check the forward-only projection. Host revalidation of the actual packet is separately mandatory."""
    expected = {
        "title": "月次売上概況（11月度）",
        "url": _VISIBLE_BY_ORIGINAL,
        "contentReviewed": True,
        "contentSha256": "e5e88daa31917f720d675c34b269dc742d49ce8d76585b30cc8bce1a9dffe5ae",
        "reviewedPageCount": 1,
        "totalPageCount": 1,
        "publicationSourceUrl": "https://www.look-holdings.jp/irinfo/monthly/",
        "issuerIdentityProfile": {
            "url": "https://www.look-holdings.jp/company/profile.html",
            "formalName": "株式会社ルックホールディングス",
        },
        "documentDate": "2026-12-10",
        "publicationDateKnown": False,
        "publicationTimeKnown": False,
        "verifiedVisibleBy": {
            "format": "issuer-reviewed-public-by-v1",
            "acquiredUtcDay": "2026-12-25",
            "exclusiveUpperBoundUtc": "2026-12-26T00:00:00.000Z",
            "latestDayJst": "2026-12-26",
            "materialSha256": "bfccd72fc100b672c1c591d180ecc42842983721d6bfe1d3e378b134498c0618",
            "historicalPdfSha256": None,
            "captureSha256": "4e2cb8c1be88933609a8aa268434239e5ba976b1d32cd6ff02130532aa94d4bd",
        },
    }
    label = "2026-12-10付 月次売上概況（11月度）〔12月26日までに公開確認・掲載日不明〕(時刻記載なし)"
    # Compare the serialized types too: Python otherwise equates True with 1.
    if (json.dumps(item, sort_keys=True) != json.dumps(expected, sort_keys=True)
            or report.get("symbolCode") != "8029" or report.get("symbolName") != "ルックホールディングス"
            or links.count(_VISIBLE_BY_ORIGINAL) != 1
            or f"[{label}]({_VISIBLE_BY_ORIGINAL})" not in links.splitlines()
            or sum(isinstance(d, dict) and d.get("url") == _VISIBLE_BY_ORIGINAL
                   for d in report["disclosures"]) != 1):
        raise ValueError("unreviewed public availability, issuer, original, precision or label")
    bound = item["verifiedVisibleBy"]
    upper = pd.Timestamp(bound["acquiredUtcDay"], tz="UTC") + pd.Timedelta(days=1)
    last_day = (upper - pd.Timedelta(nanoseconds=1)).tz_convert("Asia/Tokyo").date()
    cutoff_day = cutoff.tz_convert("Asia/Tokyo").date()
    if (upper != pd.Timestamp(bound["exclusiveUpperBoundUtc"]) or upper > cutoff
            or last_day.isoformat() != bound["latestDayJst"] or last_day >= cutoff_day
            or cutoff_day.isoformat() > "2027-01-24"):
        raise ValueError("the full UTC observation window must predate the JST cutoff day within review validity")


def _check_host_visibility(item, report, cutoff, links, review):
    """Only project the separately validated host observation, never an author-supplied assertion."""
    url, bound = item.get("url"), item.get("verifiedVisibleBy")
    if not isinstance(review, dict) or not isinstance(bound, dict) or not isinstance(url, str):
        raise ValueError("a separate host verification is required")
    matches = [d for d in review.get("documents", []) if isinstance(d, dict)
               and d.get("alertId") == report.get("alertId") and d.get("url") == url]
    if len(matches) != 1:
        raise ValueError("one exact host observation is required")
    doc = matches[0]
    fact = doc.get("publication")
    if not isinstance(fact, dict) or not isinstance(item.get("title"), str) or not item["title"].strip():
        raise ValueError("missing individual host publication proof")
    label = f'{item.get("documentDate")}付 {item["title"]}〔{bound.get("latestDayJst")}までに公開確認・掲載日不明〕(時刻記載なし)'
    hashes = [review.get("proofSha256"), item.get("contentSha256"), bound.get("materialSha256"),
              bound.get("captureSha256"), fact.get("extractionSha256"), fact.get("reviewSha256"),
              fact.get("profileSha256"), fact.get("listingSha256")]
    if (doc.get("verificationMethod") != "HOST_REVIEWED_ISSUER_DATA" or doc.get("cutoffSource") != "IMMUTABLE_CLAIM"
            or doc.get("symbolCode") != report["symbolCode"] or doc.get("symbolName") != report.get("symbolName")
            or doc.get("analysisCutoff") != report.get("analysisCutoff")
            or doc.get("label") != label or not url.startswith("https://") or links.count(url) != 1
            or f"[{label}]({url})" not in links.splitlines()
            or any(not isinstance(v, str) or not re.fullmatch("[0-9a-f]{64}", v) for v in hashes)
            or doc.get("documentSha256") != item.get("contentSha256")
            or json.dumps(doc.get("disclosure"), sort_keys=True) != json.dumps(item, sort_keys=True)
            or fact.get("verifiedVisibleBy") != bound or fact.get("documentDate") != item.get("documentDate")
            or item.get("contentReviewed") is not True or type(item.get("totalPageCount")) is not int
            or type(item.get("reviewedPageCount")) is not int or item["totalPageCount"] <= 0
            or item["reviewedPageCount"] != item["totalPageCount"]
            or any(m.get("publicationDateKnown") is not False or m.get("publicationTimeKnown") is not False
                   or {"publishedAt", "publishedAtPrecision", "publicationClockEvidence", "publicationAt", "publicationDate"} & m.keys()
                   for m in (item, fact))
            or any(m.get("historicalPdfSha256", False) is not None for m in (bound, fact))):
        raise ValueError("the individual host review, disclosure, material or public-by label differs")
    acquired, document = bound.get("acquiredUtcDay"), item.get("documentDate")
    if any(not isinstance(d, str) or not re.fullmatch(r"20\d\d-\d\d-\d\d", d) for d in (acquired, document)):
        raise ValueError("a calendar day is required for the archive and document")
    day = pd.Timestamp(acquired, tz="UTC")
    upper = day + pd.Timedelta(days=1)
    last = (upper - pd.Timedelta(nanoseconds=1)).tz_convert("Asia/Tokyo").date()
    if (pd.Timestamp(document).date() > day.tz_convert("Asia/Tokyo").date() or upper > cutoff
            or bound.get("exclusiveUpperBoundUtc") != upper.strftime("%Y-%m-%dT00:00:00.000Z")
            or last.isoformat() != bound.get("latestDayJst") or last >= cutoff.tz_convert("Asia/Tokyo").date()):
        raise ValueError("the full archive window must precede the immutable JST cutoff day")


def _validate_report(report: dict, expected_cutoff: str, *, forward: bool, html_only: bool = False, issuer_review=None) -> str:
    """Share field/evidence checks without widening the historical entry point."""
    signal_date = _iso_date(report["signalDate"])
    symbol = str(report["symbolCode"]).strip()
    if not symbol:
        raise ValueError("symbolCode is required")
    expected_identity = identity(signal_date, symbol)
    declared_identity = str(report.get("identity", "")).strip()
    if declared_identity and declared_identity != expected_identity:
        raise ValueError(
            f"report identity must match signalDate and symbolCode: {expected_identity}"
        )
    if str(report.get("analysisCutoff", "")) != expected_cutoff:
        if forward:
            raise ValueError("analysisCutoff must match claim.analysisCutoff or legacy claim.receivedAt")
        raise ValueError(
            f"analysisCutoff must equal the scheduled detection cutoff {expected_cutoff}"
        )

    fields = _fields(report)
    missing = [name for name in FIELD_ORDER if not fields.get(name)]
    if missing:
        raise ValueError(f"historical report is missing non-empty fields: {missing}")

    # Discord keeps Premium's 1,000-character budget. Explicit forward HTML-only
    # validation retains all evidence links; the remaining evidence checks apply
    # identically, including exact publication receipts and URL correspondence.
    disclosure_links = fields["開示リンク"]
    if not (forward and html_only) and len(disclosure_links) > 1000:
        raise ValueError("開示リンク must stay within the Premium 1,000-character safety limit")
    source_urls = re.findall(r"https?://[^\s)>\]]+", fields["Sources"])
    if not 2 <= len(set(source_urls)) <= 4:
        raise ValueError("Sources must contain 2-4 distinct reference-page URLs")

    source_checks = report.get("sourceChecks", [])
    roles = {str(row.get("role", "")) for row in source_checks if isinstance(row, dict)}
    required_roles = {"official_ir", "irbank_or_tdnet"}
    if not required_roles.issubset(roles):
        raise ValueError("sourceChecks must cover official_ir and irbank_or_tdnet")
    for row in source_checks:
        if not isinstance(row, dict) or not str(row.get("url", "")).startswith("https://"):
            raise ValueError("every sourceChecks item must have an https URL")

    disclosures = report.get("disclosures", [])
    if not disclosures and not report.get("noMaterialDisclosureReason"):
        raise ValueError("a report with no selected disclosures must explain the verified absence")
    cutoff = pd.Timestamp(expected_cutoff)
    for disclosure in disclosures:
        if not isinstance(disclosure, dict):
            raise ValueError("disclosures must contain objects")
        if "verifiedVisibleBy" in disclosure or disclosure.get("url") == _VISIBLE_BY_ORIGINAL:
            if not forward or not html_only:
                raise ValueError("the reviewed public availability bound is restricted to the forward HTML workflow")
            if (disclosure.get("url") != _VISIBLE_BY_ORIGINAL and isinstance(disclosure.get("verifiedVisibleBy"), dict)
                    and disclosure["verifiedVisibleBy"].get("format") == "issuer-reviewed-public-by-v2"):
                _check_host_visibility(disclosure, report, cutoff, disclosure_links, issuer_review)
            else:
                _check_reviewed_visibility(disclosure, report, cutoff, disclosure_links)
            continue
        required = ("title", "publishedAt", "url")
        if any(not str(disclosure.get(key, "")).strip() for key in required):
            raise ValueError(f"disclosure requires title, publishedAt, and url: {disclosure}")
        if not str(disclosure["url"]).startswith("https://"):
            raise ValueError("disclosure links must use https")
        disclosure_host = (urlparse(str(disclosure["url"])).hostname or "").lower()
        if disclosure_host == "edinet-fsa.go.jp" or disclosure_host.endswith(".edinet-fsa.go.jp"):
            raise ValueError(
                "EDINET filings are not accepted as historical fundamental evidence; "
                "use official company IR or TDnet/JPX disclosures"
            )
        published_at = pd.Timestamp(disclosure["publishedAt"])
        date_only_forward = forward and disclosure.get("publishedAtPrecision") == "date_only"
        if date_only_forward:
            if pd.isna(published_at) or (published_at.tzinfo is None and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(disclosure["publishedAt"]))):
                raise ValueError("date-only disclosure requires a JST publication date or timezone-aware timestamp")
            publication_day = published_at.tz_convert("Asia/Tokyo").date() if published_at.tzinfo else published_at.date()
            if publication_day >= cutoff.tz_convert("Asia/Tokyo").date():
                raise ValueError("date-only disclosure must predate the analysis-start JST date")
        elif published_at.tzinfo is None:
            raise ValueError("disclosure publishedAt must include a timezone")
        if not date_only_forward and published_at > cutoff:
            if forward:
                raise ValueError(
                    f"post-analysis-start disclosure rejected: {disclosure['publishedAt']} > {expected_cutoff}"
                )
            raise ValueError(
                f"post-detection disclosure rejected: {disclosure['publishedAt']} > {expected_cutoff}"
            )
        if disclosure.get("contentReviewed") is not True:
            raise ValueError("each selected primary disclosure must be marked contentReviewed")

    declared_disclosure_urls = {
        str(disclosure.get("url", "")).strip()
        for disclosure in disclosures
        if isinstance(disclosure, dict)
    }
    linked_disclosure_urls = set(re.findall(r"https?://[^\s)>\]]+", disclosure_links))
    if linked_disclosure_urls != declared_disclosure_urls:
        raise ValueError("開示リンク URLs must exactly match the selected disclosure receipts")

    return identity(signal_date, symbol)


def validate_material_impact_contract(report: dict) -> None:
    """Require Premium's exact concise impact format for newly imported reports."""
    impact = _fields(report).get("材料インパクト", "")
    label = next((item for item in MATERIAL_IMPACT_LABELS if impact.startswith(item + "：")), "")
    if not label:
        raise ValueError(
            "材料インパクト must start with one canonical Premium label and a fullwidth colon"
        )
    summary = impact[len(label) + 1:].strip()
    if not summary:
        raise ValueError("材料インパクト must include a source-grounded summary after the label")
    if len(summary) > 90:
        raise ValueError("材料インパクト summary must be no more than 90 characters")
    top_level = str(report.get("materialImpact", "")).strip()
    if top_level and top_level != impact:
        raise ValueError("materialImpact must match the 材料インパクト field exactly")


def build_manifest(
    ledger: pd.DataFrame,
    receipts: Iterable[dict] = (),
    generated_at: str | None = None,
) -> dict:
    """Build a resumable one-snapshot-per-date/symbol manifest."""
    if ledger.empty:
        records = []
    else:
        grouped = ledger.groupby(["signal_date", "symbol"], sort=True)
        receipt_lookup = _receipt_map(receipts)
        records = []
        for (signal_date, symbol), group in grouped:
            row_id = identity(signal_date, symbol)
            company_name = next(
                (
                    str(value).strip()
                    for value in group["company_name"]
                    if pd.notna(value) and str(value).strip() and str(value).lower() != "nan"
                ),
                "",
            )
            selectors = sorted(set(group["selector_name"].dropna().astype(str)))
            prior = receipt_lookup.get(row_id)
            if prior:
                try:
                    validate_historical_report(prior)
                    status = "complete"
                    receipt_hash = hashlib.sha256(
                        json.dumps(prior, ensure_ascii=False, sort_keys=True).encode("utf-8")
                    ).hexdigest()
                except (KeyError, TypeError, ValueError):
                    status = "needs_receipt_repair"
                    receipt_hash = ""
            elif group["fundamental_status"].astype(str).eq("complete").any():
                status = "legacy_needs_asof_audit"
                receipt_hash = ""
            else:
                status = "pending"
                receipt_hash = ""
            records.append({
                "identity": row_id,
                "signal_date": _iso_date(signal_date),
                "symbol": str(symbol),
                "company_name": company_name,
                "selector_names": selectors,
                "analysis_cutoff": detection_cutoff(signal_date),
                "status": status,
                "receipt_sha256": receipt_hash,
            })

    counts: dict[str, int] = {}
    for record in records:
        counts[record["status"]] = counts.get(record["status"], 0) + 1
    now = generated_at or pd.Timestamp.now(tz="Asia/Tokyo").isoformat()
    return {
        "identity": "WEAK_EARLY_HISTORICAL_FUNDAMENTALS_V1",
        "generated_at": now,
        "source_ledger": "weak_early_beta/state/detections.csv",
        "detection_time_basis": "scheduled daily beta scan at 16:15 JST; deterministic historical proxy",
        "as_of_rule": "only disclosures published at or before analysis_cutoff may be cited or used",
        "discord_policy": "historical analyses are not reposted to Discord",
        "total_identities": len(records),
        "status_counts": counts,
        "records": records,
    }


def select_batch(manifest: dict, limit: int = 4) -> list[dict]:
    if limit < 1:
        raise ValueError("limit must be positive")
    status_priority = {
        "legacy_needs_asof_audit": 0,
        "needs_receipt_repair": 1,
        "pending": 2,
    }
    pending = [
        record
        for record in manifest.get("records", [])
        if record["status"] in status_priority
    ]
    pending.sort(
        key=lambda record: (
            status_priority[record["status"]],
            record["signal_date"],
            record["symbol"],
        )
    )
    return pending[:limit]


def import_historical_reports(
    ledger: pd.DataFrame,
    reports: Iterable[dict],
) -> tuple[pd.DataFrame, list[dict]]:
    """Attach validated historical content without creating Discord receipts."""
    result = ledger.copy()
    for column in ("fundamental_status", "fundamental_html", "updated_at"):
        result[column] = result[column].astype("object")
    accepted = []
    for report in reports:
        row_id = validate_historical_report(report)
        validate_material_impact_contract(report)
        signal_date = _iso_date(report["signalDate"])
        symbol = str(report["symbolCode"]).strip()
        mask = (
            pd.to_datetime(result["signal_date"]).dt.strftime("%Y-%m-%d").eq(signal_date)
            & result["symbol"].astype(str).eq(symbol)
        )
        if not mask.any():
            raise ValueError(f"historical report has no matching detection: {row_id}")
        fields = _fields(report)
        html = "\n\n".join(f"{name}\n{fields[name]}" for name in FIELD_ORDER)
        result.loc[mask, "fundamental_status"] = "complete_historical"
        result.loc[mask, "fundamental_html"] = html
        result.loc[mask, "updated_at"] = pd.Timestamp.now(tz="Asia/Tokyo").isoformat()
        accepted.append(report)
    return result, accepted


def normalize_historical_material_impacts(
    ledger: pd.DataFrame,
    reports: Iterable[dict],
) -> tuple[pd.DataFrame, list[dict], list[dict]]:
    """Persist Premium-style impact text without changing any other report field."""
    result = ledger.copy()
    for column in ("fundamental_status", "fundamental_html", "updated_at"):
        result[column] = result[column].astype("object")
    normalized_reports: list[dict] = []
    audit_rows: list[dict] = []
    updated_at = pd.Timestamp.now(tz="Asia/Tokyo").isoformat()
    for report in reports:
        row_id = validate_historical_report(report)
        normalized_report, audit_row = normalize_report_material_impact(report)
        if audit_row:
            fields = _fields(normalized_report)
            signal_date = _iso_date(normalized_report["signalDate"])
            symbol = str(normalized_report["symbolCode"]).strip()
            mask = (
                pd.to_datetime(result["signal_date"]).dt.strftime("%Y-%m-%d").eq(signal_date)
                & result["symbol"].astype(str).eq(symbol)
            )
            if not mask.any():
                raise ValueError(f"historical report has no matching detection: {row_id}")
            result.loc[mask, "fundamental_html"] = "\n\n".join(
                f"{name}\n{fields[name]}" for name in FIELD_ORDER
            )
            result.loc[mask, "fundamental_status"] = "complete_historical"
            result.loc[mask, "updated_at"] = updated_at
            audit_row["label"] = fields["材料インパクト"].split("：", 1)[0]
            audit_rows.append(audit_row)
        normalized_reports.append(normalized_report)
    return result, normalized_reports, audit_rows


def merge_receipts(existing: dict, reports: Iterable[dict]) -> dict:
    """Upsert current snapshots while keeping a durable receipt audit log."""
    saved = {
        identity(item["signalDate"], item["symbolCode"]): item
        for item in existing.get("reports", [])
    }
    audit_log = list(existing.get("audit_log", []))
    imported_at = pd.Timestamp.now(tz="Asia/Tokyo").isoformat()
    for report in reports:
        row_id = validate_historical_report(report)
        previous = saved.get(row_id)
        previous_hash = (
            hashlib.sha256(
                json.dumps(previous, ensure_ascii=False, sort_keys=True).encode("utf-8")
            ).hexdigest()
            if previous
            else ""
        )
        current_hash = hashlib.sha256(
            json.dumps(report, ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest()
        audit_log.append({
            "identity": row_id,
            "imported_at": imported_at,
            "previous_receipt_sha256": previous_hash,
            "receipt_sha256": current_hash,
        })
        saved[row_id] = report
    return {
        "identity": "WEAK_EARLY_HISTORICAL_FUNDAMENTALS_RECEIPTS_V1",
        "updated_at": imported_at,
        "reports": [saved[key] for key in sorted(saved)],
        "audit_log": audit_log,
    }
