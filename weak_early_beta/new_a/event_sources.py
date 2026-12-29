"""Best-effort, same-day facts from previously reviewed issuer IR pages.

The input is private. Neither a candidate list nor the issuer's prose is
sent elsewhere. Missing evidence is NOT an assertion of an empty schedule.
"""
from calendar import monthrange
from collections import defaultdict
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from http.client import HTTPSConnection, HTTPException
from ipaddress import ip_address
from itertools import islice
from pathlib import Path
from queue import Empty, Queue
import re
import socket
import ssl
from threading import Thread
import time
import unicodedata
from urllib.parse import urljoin, urlsplit

from .files import digest, read


_JST = timezone(timedelta(hours=9))
_PAGE_BYTES = 1024 * 1024
_MAX_PAGES = 6
_MAX_ISSUERS = 64
_HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}")
_PATH = re.compile(r"/[a-zA-Z0-9_./~-]{0,512}")
_LINK_TYPES = (
    ("calendar", r"IRカレンダー|決算カレンダー|IRスケジュール|calendar|schedule"),
    ("dividend", r"配当|株主還元|dividend|/return[/\.]"),
    ("benefit", r"株主優待|yutai|benefit|complimentary"),
    ("stock", r"株式情報|株式の概要|株式事務|株式概要|/stock[s]?/"),
    ("news", r"IRニュース|決算短信|決算情報|適時開示|/news/|/earnings/"),
)


def _today():
    return datetime.now(_JST).date()


def _host(url):
    if not isinstance(url, str) or not url.isascii() or not url.startswith("https://") or len(url) > 800:
        return None
    try:
        parts = urlsplit(url)
        host = parts.hostname
    except ValueError:
        return None
    if (not host or len(host) > 253 or not _HOST.fullmatch(host)
            or not _PATH.fullmatch(parts.path or "/") or ".." in parts.path
            or url != "https://" + host + parts.path):
        return None
    return host


def _reviewed_links(root):
    """Optional navigation hints for IR sites with script-only menus.

    A hint cannot select a host. It only replaces a public navigation link
    on the origin already checked by the issuer's forward research report.
    """
    path = root / "member-events" / "issuer-links.json"
    try:
        if path.resolve(strict=True) == path and path.is_file() and path.stat().st_size <= _PAGE_BYTES:
            value = read(path)
            if isinstance(value, dict):
                return value
    except (OSError, ValueError, RecursionError):
        pass
    return {}


def _html_link(url, host):
    return (bool(host) and _host(url) == host
            and not re.search(r"\.(?!html?$|php$|aspx?$)[^/]+$", urlsplit(url).path, re.I))


def _roots(root, candidates, day):
    """Use the canonical signal's reviewed official IR URL, never a supplied URL."""
    days = defaultdict(set)
    for symbol, signal in candidates.items():
        if (isinstance(symbol, str) and re.fullmatch("[0-9A-Z]{4}", symbol)
                and isinstance(signal, str) and re.fullmatch(r"\d{4}-\d\d-\d\d", signal)
                and signal <= day):
            days[signal].add(symbol)
    for signal, wanted in sorted(days.items(), reverse=True):
        path = root / "fundamentals" / "verified" / (signal + ".json")
        try:
            if path.resolve(strict=True) != path or not path.is_file() or path.stat().st_size > 16 * 1024 * 1024:
                continue
            saved = read(path)
            expected = saved.pop("sha256")
            if (saved.get("schema") != "NEW_A_FORWARD_FUNDAMENTAL_RECEIPT_V1"
                    or saved.get("day") != signal or expected != digest(saved)
                    or saved["claim"]["snapshotSha256"] != saved["snapshotSha256"]):
                continue
            for symbol in sorted(wanted):
                reports = [r for r in saved["reports"] if r["symbolCode"] == symbol and r["signalDate"] == signal]
                if len(reports) != 1 or reports[0]["auditStatus"] != "pass":
                    continue
                report = reports[0]
                if not any(a["alertId"] == report["alertId"] and a["symbolCode"] == symbol
                           and a["signalDate"] == signal for a in saved["claim"]["alerts"]):
                    continue
                urls = [x["url"] for x in report["sourceChecks"] if x["role"] == "official_ir"
                        and x.get("checked") is True and _html_link(x["url"], _host(x["url"]))]
                if len({_host(url) for url in urls}) == 1:
                    yield symbol, urls[0]
        except (OSError, ValueError, KeyError, AttributeError, TypeError, RecursionError):
            continue


def _timeout(deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError("Issuer read expired")
    return min(remaining, 4)


class _IssuerConnection(HTTPSConnection):
    """Resolve once, and open TLS to the checked address with issuer SNI."""

    def connect(self):
        addresses = socket.getaddrinfo(self.host, 443, type=socket.SOCK_STREAM)
        if not addresses:
            raise OSError("Issuer host unavailable")
        for *_, endpoint in addresses:
            addr = ip_address(endpoint[0])
            if (not addr.is_global or addr.is_multicast or addr.is_reserved
                    or getattr(addr, "ipv4_mapped", None) or getattr(addr, "sixtofour", None)):
                raise OSError("Non-public issuer address")
        family, kind, proto, _, endpoint = min(addresses, key=lambda a: a[0] != socket.AF_INET)
        with socket.socket(family, kind, proto) as sock:
            sock.settimeout(_timeout(self.deadline))
            sock.connect(endpoint)
            sock.settimeout(_timeout(self.deadline))
            self.sock = self._context.wrap_socket(sock, server_hostname=self.host)


def _fetch(url, host, deadline):
    if not host or _host(url) != host:
        raise ValueError("Issuer origin mismatch")
    deadline = min(deadline, time.monotonic() + 8)
    with closing(_IssuerConnection(host, timeout=_timeout(deadline), context=ssl.create_default_context())) as conn:
        conn.deadline = deadline
        conn.request("GET", urlsplit(url).path or "/", headers={"Accept": "text/html", "Connection": "close"})
        with conn.getresponse() as response:
            if (response.status != 200 or response.headers.get_content_type() != "text/html"
                    or response.headers.get("Content-Encoding", "identity").lower() != "identity"
                    or (response.length is not None and response.length > _PAGE_BYTES)):
                raise ValueError("No usable issuer HTML")
            data = bytearray()
            expected = response.length
            while len(data) <= _PAGE_BYTES:
                _timeout(deadline)
                chunk = response.read1(65536)
                if not chunk:
                    break
                data.extend(chunk)
            if len(data) > _PAGE_BYTES or (expected is not None and len(data) != expected):
                raise ValueError("Incomplete or oversized issuer HTML")
            declared = re.search(rb"""\bcharset\s*=\s*['"]?([a-zA-Z0-9_-]+)""", data[:2048], re.I)
            charset = response.headers.get_content_charset() or (declared[1].decode().lower() if declared else "utf-8")
            if charset not in {"utf-8", "utf8", "shift_jis", "shift-jis", "cp932", "euc-jp"}:
                raise ValueError("Unsupported issuer charset")
            return data.decode(charset)


def _compact(text):
    # Keep the date, the clock and a fiscal year distinct in plaintext news.
    text = " ".join(unicodedata.normalize("NFKC", text).split())
    return re.sub(r"(?<!\d) | (?!\d)", "", text)


class _Page(HTMLParser):
    """Preserve date/headline pairs and individual cells, never flatten a whole page."""

    def __init__(self, url, html):
        super().__init__()
        self.url = url
        self.links = {}
        self.rows = []
        self.heading = self.term = self.block = self.skip = ""
        self.anchor = None
        self.table = 0
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        if self.skip:
            return
        if tag in ("style", "script", "template", "svg", "noscript"):
            self.skip = tag
            return
        if tag == "table":
            self.table += 1
        if tag == "a":
            self.anchor = (dict(attrs).get("href") or "", [])
            if self.block and re.search(r"\.pdf(?:[?#]|$)", self.anchor[0], flags=re.I):
                self.pdf = True
        if tag in {"h1", "h2", "h3", "h4", "dt", "dd", "li", "p", "tr"} and not self.block:
            self.block, self.cells, self.pdf = tag, [[]], False
        if self.block == "tr" and tag in {"td", "th"}:
            self.cells.append([])

    def handle_data(self, data):
        if not self.skip:
            if self.block:
                self.cells[-1].append(data)
            if self.anchor:
                self.anchor[1].append(data)

    def handle_endtag(self, tag):
        if self.skip:
            if self.skip == tag:
                self.skip = ""
            return
        if tag == "a" and self.anchor:
            href, pieces = self.anchor
            self.anchor = None
            if href and len(href) < 512 and not re.search(r"[\x00-\x20\\]", href):
                try:
                    url = urljoin(self.url, href.split("#")[0])
                except ValueError:
                    return
                if url != self.url and _html_link(url, _host(self.url)):
                    for kind, pattern in _LINK_TYPES:
                        if re.search(pattern, _compact("".join(pieces)) + urlsplit(url).path, re.I):
                            self.links.setdefault(kind, url)
                            break
        if tag in {"table", "dl"}:
            self.term = ""
        if tag != self.block:
            return
        self.block = ""
        cells = [_compact(" ".join(c)) for c in (self.cells[1:] if tag == "tr" else self.cells)]
        if not cells:
            return
        if tag.startswith("h"):
            self.heading = cells[0][:60]
        elif tag == "dt":
            self.term = cells[0]
        else:
            if tag == "dd" and self.term:
                cells.insert(0, self.term)
                self.term = ""
            if 0 < sum(map(len, cells)) <= 340:
                self.rows.append((self.table if tag == "tr" else 0, self.heading, cells, self.pdf))


_DAY = re.compile(r"(?<!\d)(?:(20\d\d)(?:年|[-./]))?(\d{1,2})(?:月|[-./])(\d{1,2}|末)(?:日|(?!\d))")
_CLOCK = re.compile(r"(?<!\d)([01]?\d|2[0-3])(?::|時)([0-5]\d)(?:分|(?!\d))")
_EXCLUDE = re.compile(r"中止|延期|未定|訂正|修正|変更|取り?消|見送り|再掲|再発表|レビュー|公認会計士|監査|追加開示|補足|廃止|休止|参考例")
_EARNINGS = re.compile(r"決算(?:発表|短信|の発表|の公表)|業績発表")
_EARNINGS_EXCLUDE = re.compile(
    r"説明会|会見|セミナー|資料|配信|動画|質疑|発表会|英文|月次|開示済|基準移行|移行に伴|配当予想|業績予想"
)
_RECORD = re.compile(r"基準日|権利確定日|株主確定日|株主名簿|権利が確定")
_MONEY = re.compile(r"(?<![0-9.,-])(\d+(?:\.\d+)?)円")


def _date(match, year):
    if not year:
        return None
    try:
        month = int(match[2])
        day = monthrange(year, month)[1] if match[3] == "末" else int(match[3])
        return date(year, month, day)
    except ValueError:
        return None


def _earnings(text, when, pdf, today):
    if not _EARNINGS.search(text) or _EARNINGS_EXCLUDE.search(text):
        return None
    released = ("決算短信" in text and "予定" not in text
                and (pdf or re.search(r"(?:開示|公表|発表|公開|掲載)しました", text)))
    row = {"kind": "earnings", "date": when.isoformat()}
    if released and when <= today:
        return {**row, "released": True}
    if when < today or "しました" in text or "決算短信" in text and not re.search(r"予定|発表|開示|公表", text):
        return None
    hits = _CLOCK.findall(text)
    if len(hits) == 1 and not re.search(r"午[前後]|以[降前]|ごろ|頃|[~〜]|UTC|GMT|説明", text):
        row["time"] = "%02d:%s" % (int(hits[0][0]), hits[0][1])
    return row


def _positive(value):
    amount = _MONEY.search(value)
    return bool(amount and float(amount[1]) > 0 and not re.search(r"無配|未定|見送り|取[り]?止め", value))


def _parse(pages, today):
    # General shareholder record dates do not establish a dividend. Require
    # either a matched positive forecast or an explicitly active benefit.
    known = defaultdict(set)
    earnings = defaultdict(list)
    releases = {}
    forecasts = defaultdict(set)
    record_dates = []
    through = today + timedelta(days=210)
    for role, page in pages:
        last_day, columns = {}, {}
        for table, heading, cells, pdf in page.rows:
            text = re.sub(r"(?:時刻|時間)(?:は|が|:)?未定", "", " ".join(cells))
            if _EXCLUDE.search(text):
                continue
            matches = list(_DAY.finditer(text))
            if len(matches) == 1:
                match = matches[0]
                year = int(match[1]) if match[1] else None
                if not year and re.fullmatch(r"20\d\d年", heading):
                    year = int(heading[:4])
                prior = last_day.get(table)
                if not year and prior and abs(prior.month - int(match[2])) <= 5:
                    year = prior.year
                day = _date(match, year)
                if day and table:
                    last_day[table] = day
                if day and today - timedelta(days=21) <= day <= through:
                    event = _earnings(text, day, pdf, today)
                    if event:
                        if event.get("released"):
                            # A second accounting-basis release for the same
                            # fiscal period is not a second earnings event.
                            period = re.search(r"(20\d\d年\d{1,2}月期)\s*(第[123]四半期|中間期)?", text)
                            key = period.groups() if period else day
                            releases[key] = min(day, releases.get(key, day))
                        else:
                            earnings[day].append(event)
            active = text.split("。")[0]
            if _RECORD.search(active) and ("株主優待" in heading + active or role == "benefit"):
                if (re.search(r"進呈|贈呈|贈呈対象|対象株主|株主優待(?:の)?基準日|権利が確定", active)
                        and not re.search(r"配当|例えば|例:|発送日|申込|なく|ありません", active)):
                    for match in _DAY.finditer(active):
                        dt = _date(match, int(match[1]) if match[1] else today.year if "毎年" in active else None)
                        if dt and dt < today and not match[1]:
                            dt = _date(match, today.year + 1)
                        if dt and today <= dt <= through:
                            known[dt].add("benefit")
            if table and "中間" in cells and "期末" in cells:
                columns[table] = {name: cells.index(name) - len(cells) for name in ("中間", "期末")}
            period = re.fullmatch(r"(20\d\d)年(\d{1,2})月期\(予想\)", cells[0])
            if period and table in columns and role == "dividend":
                for name, index in columns[table].items():
                    if -index >= len(cells):
                        continue
                    month = int(period[1]) * 12 + int(period[2]) - 1 - (6 if name == "中間" else 0)
                    forecasts[name, month].add(_positive(cells[index]))
            if _RECORD.search(text) and "配当" in text and len(matches) == 1:
                m = matches[0]
                for term in ("期末", "中間"):
                    if term not in text:
                        continue
                    dt = _date(m, int(m[1]) if m[1] else today.year)
                    if dt and dt < today and not m[1]:
                        dt = _date(m, today.year + 1)
                    if dt and today <= dt <= through:
                        record_dates.append((term, dt))
            for cell in (cells + [text] if len(cells) > 1 and len(matches) == 1 else cells):
                if ("基準日" in cell and ("配当" in cell or "配当" in heading or role == "dividend")
                        and "予想" in cell and _positive(cell) and len(_MONEY.findall(cell)) == 1
                        and len(list(_DAY.finditer(cell))) == 1):
                    m = _DAY.search(cell)
                    dt = _date(m, int(m[1]) if m[1] else None)
                    if dt and today <= dt <= through:
                        known[dt].add("dividend")

    for term, dt in record_dates:
        if forecasts[term, dt.year * 12 + dt.month - 1] == {True}:
            known[dt].add("dividend")
    released_days = set(releases.values())
    events = [{"kind": "earnings", "date": day.isoformat(), "released": True} for day in sorted(released_days)]
    coverage = []
    dates = sorted(set(earnings) - released_days)
    if dates and (len(dates) == 1 or (dates[1] - dates[0]).days > 30):
        day = dates[0]
        times = {e["time"] for e in earnings[day] if "time" in e}
        events.append({"kind": "earnings", "date": day.isoformat(),
                       **({"time": next(iter(times))} if len(times) == 1 else {})})
        coverage.append("earnings")
    if known:
        for dt, benefits in sorted(known.items()):
            events.append({"kind": "rights", "record": dt.isoformat(),
                           "benefit": "both" if len(benefits) > 1 else next(iter(benefits))})
        coverage.append("rights")
    if events:
        return {"events": events, "coverage": coverage,
                "sources": sorted(page.url for _, page in pages)}


def _observe(url, today, deadline, hints):
    host = _host(url)
    links = hints.get(host, {})
    if not isinstance(links, dict):
        links = {}
    pages = []
    queue = [("home", url)]
    for role, link in queue:
        if time.monotonic() >= deadline:
            break
        try:
            page = _Page(link, _fetch(link, host, deadline))
        except (OSError, ValueError, HTTPException, AssertionError, RecursionError):
            page = None
        if page:
            pages.append((role, page))
        if role == "home":
            for kind, _ in _LINK_TYPES:
                other = links.get(kind)
                if not _html_link(other, host):
                    other = page.links.get(kind) if page else None
                if other and other not in {u for _, u in queue} and len(queue) < _MAX_PAGES:
                    queue.append((kind, other))
    return _parse(pages, today)


def collect_observations(root, candidates, as_of):
    """Do not backfill an older decision from today's web. Keep failures local."""
    today = _today()
    if today.isoformat() != as_of or not candidates:
        return {}
    deadline = time.monotonic() + 78
    tasks, completed = Queue(), Queue()
    root = Path(root).resolve()
    hints = _reviewed_links(root)
    for symbol, url in islice(_roots(root, candidates, as_of), _MAX_ISSUERS):
        tasks.put((symbol, url))

    def worker():
        while time.monotonic() < deadline:
            try:
                key, issuer = tasks.get_nowait()
            except Empty:
                return
            value = _observe(issuer, today, deadline, hints)
            if value and time.monotonic() < deadline and _today() == today:
                completed.put((key, value))

    # A stalled system DNS resolver must not hold the member publication open.
    threads = [Thread(target=worker, daemon=True) for _ in range(min(4, tasks.qsize()))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(max(0, deadline - time.monotonic()))
    observed = {}
    while True:
        try:
            key, result = completed.get_nowait()
        except Empty:
            return dict(sorted(observed.items()))
        observed[key] = result
