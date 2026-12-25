"""Match a held ex-date to an issued Japanese earnings summary on JPX.

The discovery index is not a source of amounts or actual payment dates.
Only carry a match if the issuer's non-forecast dividend cell agrees with
the amount at the original share scale. Unresolved data is never a zero.
"""
from datetime import date, timedelta
from decimal import Decimal
import hashlib
import io
import json
import math
from pathlib import Path
import re
import time
import unicodedata

from .files import atomic_write, digest, read


class DividendLookupError(RuntimeError):
    """Unverified payment. Keep the entitlement pending and retry or review."""


_PERIOD = re.compile(r"(令和)?([0-9]{1,4})年([0-9]{1,2})月期(?:第([123])四半期)?(?:\(中間期\))?決算短信")
_PAY = re.compile(r"配当(?:金)?支払開始(?:予定)?日[:(予定)]*(令和)?([0-9]{1,4})年([0-9]{1,2})月([0-9]{1,2})日")
_SUMMARY = re.compile(r"^((?:令和)?[0-9]{1,4}年[0-9]{1,2}月期)(?:第[123]四半期)?(?:\(中間期\))?決算短信")
_PDF = re.compile(r"https://www\.release\.tdnet\.info/inbs/([0-9]{18}\.pdf)")
_MAX_REPORT_DAYS = 120


def _text(value):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", value)).replace("―", "-")


def _year(match):
    return int(match[2]) + (2018 if match[1] else 0)


def _get(url, limit):
    import requests

    deadline = time.monotonic() + 25
    with requests.get(url, stream=True, timeout=(4, 10), allow_redirects=False) as response:
        if response.status_code != 200:
            raise DividendLookupError("dividend source unavailable")
        data = bytearray()
        for chunk in response.iter_content(chunk_size=65536):
            if len(data) + len(chunk) > limit or time.monotonic() > deadline:
                raise DividendLookupError("dividend response outside limits")
            data.extend(chunk)
        return bytes(data)


def _cached(path, key, build):
    if path.is_file():
        item = read(path)
        if item["key"] == key and item["digest"] == digest([key, item["data"]]):
            return item["data"]
    data = build()
    atomic_write(path, {"key": key, "digest": digest([key, data]), "data": data})
    return data


def _index(symbol, as_of, cache):
    url = f"https://webapi.yanoshin.jp/webapi/tdnet/list/{symbol}.json2?limit=200"

    def build():
        body = json.loads(_get(url, 4 * 1024 * 1024))
        rows = body["items"]
        if not rows or int(body["total_count"]) != len(rows):
            raise DividendLookupError("empty or incomplete dividend index")
        out = []
        for row in rows:
            if str(row["company_code"]) not in (symbol, symbol + "0"):
                raise DividendLookupError("dividend issuer mismatch")
            pub = date.fromisoformat(row["pubdate"][:10]).isoformat()
            out.append([pub, row["title"], row["document_url"], row["company_name"],
                        bool(row.get("update_history"))])
        return out

    # One daily listing per issuer, including days with no matching announcement.
    return _cached(cache / f"index-{symbol}.json", [url, as_of], build)


def _summary(symbol, ex, title, text):
    """Read the actual quarter, never a forecast in the same fiscal year."""
    body = _text(text)
    if not re.search(r"コード番号" + symbol + r"(?=URL|[^0-9A-Z]|$)", body):
        raise DividendLookupError("missing issuer code in dividend summary")
    # Some issuers use faux bold in the heading, duplicating each glyph.
    period = _PERIOD.search(body[:320]) or _PERIOD.search(title)
    if not period:
        raise DividendLookupError("missing dividend period")
    year, month, quarter = _year(period), int(period[3]), int(period[4] or 4)
    if year * 12 + month - (4 - quarter) * 3 != ex.year * 12 + ex.month:
        return None
    match = _PAY.search(body)
    if not match:
        raise DividendLookupError("dividend payment date missing")
    pay = date(_year(match), int(match[3]), int(match[4]))
    table = body.partition("年間配当金")[2][:550]
    if not re.search(r"第1四半期末第2四半期末第3四半期末期末", table):
        raise DividendLookupError("unsupported dividend table")
    prefix = rf"(?:{year}|令和{year-2018})年0?{month}月期"
    if period[1]:
        prefix = rf"(?:令和)?{year-2018}年0?{month}月期"
    # Exactly two decimals per cell in a standard TDnet summary (yen / sen).
    # Matching immediately after 月期 excludes the similarly named (予想) row.
    amounts = re.findall(prefix + r"(-|[0-9,]+\.[0-9]{2})" * quarter, table)
    if len(amounts) != 1:
        raise DividendLookupError("ambiguous dividend quarter")
    cell = amounts[0] if quarter == 1 else amounts[0][-1]
    if cell == "-":
        raise DividendLookupError("no confirmed dividend amount")
    return {"pay": pay.isoformat(), "yen": float(Decimal(cell.replace(",", "")))}


def _document(cache, symbol, ex, title, filename):
    url = f"https://www2.jpx.co.jp/disc/{symbol}0/{filename}"

    def build():
        raw = _get(url, 20 * 1024 * 1024)
        if not raw.startswith(b"%PDF-"):
            raise DividendLookupError("invalid dividend document")
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(raw))
        text = "\n".join(reader.pages[i].extract_text() for i in range(min(2, len(reader.pages))))
        row = _summary(symbol, ex, title, text)
        return {"payment": row, "sha256": hashlib.sha256(raw).hexdigest()}

    key = ["summary-v1", url, ex.isoformat(), title]
    item = _cached(cache / f"{symbol}-{ex}-{filename[:-4]}.json", key, build)
    return item["payment"], url


def lookup_payment(symbol: str, ex: str, yen: float, as_of: str, cache: Path) -> dict | None:
    """Return a matched schedule, None before disclosure, or raise on unverified data."""
    if (not re.fullmatch("[0-9][0-9A-Z]{3}", symbol) or type(yen) not in (float, int)
            or not math.isfinite(yen) or yen <= 0):
        raise DividendLookupError("invalid dividend entitlement")
    try:
        start, end = date.fromisoformat(ex), date.fromisoformat(as_of)
        if start.isoformat() != ex or end.isoformat() != as_of:
            raise DividendLookupError("invalid dividend dates")
        if end <= start:
            return None
        cache = Path(cache)
        rows = _index(symbol, as_of, cache)
        if len(rows) >= 200 and min(row[0] for row in rows) > ex:
            raise DividendLookupError("dividend index truncated")
        result = None
        until = min(end, start + timedelta(days=_MAX_REPORT_DAYS)).isoformat()
        for pub, title, url, name, updated in sorted(rows, key=lambda row: row[0]):
            if not ex < pub <= until:
                continue
            title = _text(title)
            if (re.search(r"訂正|取消|取下|変更", title)
                    and re.search(r"決算短信|配当(?:金)?の?支払|剰余金の配当", title)):
                raise DividendLookupError("dividend correction requires review")
            if not _SUMMARY.match(title):
                continue
            link = _PDF.fullmatch(url)
            if not link or updated or not name.strip():
                raise DividendLookupError("unverified dividend document link")
            info, source = _document(cache, symbol, start, title, link[1])
            if info is None:
                continue
            if (result or not pub <= info["pay"] <= (start + timedelta(days=180)).isoformat()
                    or abs(yen - info["yen"]) >= 0.005):
                raise DividendLookupError("conflicting dividend amount or date")
            result = dict(symbol=symbol, ex=ex, name=name.strip(), source=source, pub=pub, **info)
        if result is None and end >= start + timedelta(days=_MAX_REPORT_DAYS):
            raise DividendLookupError("dividend disclosure overdue")
        return result
    except DividendLookupError:
        raise
    except Exception as exc:
        # Parse/transport failures are distinct from a legitimate pending record.
        raise DividendLookupError("dividend lookup failed") from exc
