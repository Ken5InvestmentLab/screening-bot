"""Append the already-reviewed JPX 2027 schedule without rewriting the bootstrap.

The published schedule is shared with the existing Worker display. Its exact
source bytes are pinned here; no calculated holidays or vendor sessions enter
the decision calendar. An exhausted schedule fails before price acquisition.
"""
from datetime import date, timedelta
import hashlib
import json
from pathlib import Path
import re
from html.parser import HTMLParser

from .files import encode

PUBLISHED_SHA256 = '0da0236f4a92ce330a106cb25c74186f2d302c094a1881b93f8176b3901f2898'
FIRST = date(2026, 1, 1)
END = date(2028, 1, 1)
EXTEND_FROM = '2026-12-30'
SOURCE_URL = 'https://www.jpx.co.jp/corporate/about-jpx/calendar/index.html'


def published_sessions():
    path = Path(__file__).resolve().parents[2] / 'weak-early-beta-gate/src/new-a-market-calendar.ts'
    raw = path.read_bytes()
    # Git stores LF. Windows checkout presentation may use CRLF.
    canonical = raw.replace(b'\r\n', b'\n')
    if hashlib.sha256(canonical).hexdigest() != PUBLISHED_SHA256:
        raise ValueError('reviewed JPX published schedule bytes changed')
    block = canonical.decode().split('const closures = new Set([', 1)[1].split(']);', 1)[0]
    closures = set(re.findall(r"'(\d{4}-\d{2}-\d{2})'", block))
    days = []
    cursor = FIRST
    while cursor < END:
        if cursor.weekday() < 5 and cursor.isoformat() not in closures:
            days.append(cursor.isoformat())
        cursor += timedelta(days=1)
    return days


def extend_verified_calendar(values):
    if not isinstance(values, list) or not values or values != sorted(set(values)):
        raise ValueError('sorted unique verified market calendar required')
    if any(not isinstance(day, str) or date.fromisoformat(day).isoformat() != day for day in values):
        raise ValueError('verified market calendar dates required')
    # Earlier finite fixtures and historical calendars retain their exact scope.
    if values[-1] < EXTEND_FROM:
        return list(values)
    if values[-1] >= END.isoformat():
        raise ValueError('JPX published market calendar coverage exhausted')
    schedule = published_sessions()
    overlap = [day for day in values if day >= FIRST.isoformat()]
    expected = [day for day in schedule if max(values[0], FIRST.isoformat()) <= day <= values[-1]]
    if overlap != expected:
        raise ValueError('verified market calendar differs from published JPX overlap')
    return values + [day for day in schedule if day > values[-1]]


def calendar_input(raw, expected_sha256):
    if len(raw) > 256 * 1024 or hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise ValueError('bootstrap calendar changed during read')
    values = json.loads(raw)
    expanded = extend_verified_calendar(values)
    # Keep old identities byte-for-byte when no extension was necessary.
    result = raw.decode('utf-8') if expanded == values else encode(expanded) + '\n'
    return {'raw': result, 'sha256': hashlib.sha256(result.encode()).hexdigest()}


def verified_calendar(path):
    raw = Path(path).read_bytes()
    if len(raw) > 256 * 1024:
        raise ValueError('bootstrap calendar exceeds input limit')
    return extend_verified_calendar(json.loads(raw))


def require_next_session(calendar, as_of):
    if as_of not in calendar or not any(day > as_of for day in calendar):
        raise ValueError('next verified JPX market session unavailable; review published calendar before acquisition')


class _HolidayTables(HTMLParser):
    def __init__(self):
        super().__init__()
        self.heading = self.current = ''
        self.in_heading = self.in_table = self.in_cell = False
        self.tables = []
        self.cells = []
        self.cell = ''

    def handle_starttag(self, tag, attrs):
        if tag == 'h3':
            self.in_heading = True
            self.heading = ''
        if tag == 'table':
            if self.in_table:
                raise ValueError('nested JPX calendar table')
            self.in_table = True
            self.cells = []
        if tag in ('td', 'th') and self.in_table:
            self.in_cell = True
            self.cell = ''

    def handle_data(self, data):
        if self.in_heading:
            self.heading += data
        if self.in_cell:
            self.cell += data

    def handle_endtag(self, tag):
        if tag == 'h3':
            self.current = self.heading.strip()
            self.in_heading = False
        if tag in ('td', 'th') and self.in_cell:
            self.cells.append(self.cell.strip())
            self.in_cell = False
        if tag == 'table' and self.in_table:
            self.tables.append((self.current, self.cells))
            self.in_table = False


def prepare_published_year(raw, year):
    """Prepare every date from one complete official table; never activate it."""
    if not 2026 <= year <= 2100 or len(raw) > 2 * 1024 * 1024:
        raise ValueError('bounded official JPX annual calendar required')
    parser = _HolidayTables()
    parser.feed(raw.decode('utf-8'))
    tables = [cells for heading, cells in parser.tables if heading == f'{year}年']
    if not tables:
        previous = any(heading == f'{year - 1}年' for heading, _ in parser.tables)
        if not previous or prepare_published_year(raw, year - 1) is None:
            raise ValueError('official JPX calendar content is incomplete')
        return None
    if len(tables) != 1 or tables[0][:2] != ['日付', '名称']:
        raise ValueError('one complete official JPX holiday table required')
    cells = tables[0][2:]
    if len(cells) % 2 or not 19 <= len(cells) // 2 <= 30:
        raise ValueError('incomplete official JPX holiday rows')
    closures = []
    weekdays = '月火水木金土日'
    for value, name in zip(cells[::2], cells[1::2]):
        match = re.fullmatch(r'(\d{4})/(\d{2})/(\d{2})（([月火水木金土日])）', value)
        if not match or not name:
            raise ValueError('official JPX holiday date format changed')
        day = date(*map(int, match.group(1, 2, 3)))
        if day.year != year or weekdays[day.weekday()] != match[4]:
            raise ValueError('official JPX holiday year or weekday differs')
        closures.append(day.isoformat())
    if closures != sorted(set(closures)) or not {f'{year}-01-01', f'{year}-01-02', f'{year}-01-03', f'{year}-12-31'} <= set(closures):
        raise ValueError('official JPX annual boundary is incomplete')
    days, sessions = [], []
    cursor = date(year, 1, 1)
    while cursor.year == year:
        iso = cursor.isoformat()
        trading = cursor.weekday() < 5 and iso not in closures
        days.append({'date': iso, 'session': trading})
        if trading:
            sessions.append(iso)
        cursor += timedelta(days=1)
    return {'year': year, 'closures': closures, 'sessions': sessions, 'days': days}


def read_preparation(repo, as_of):
    """Reassess saved official bytes read-only against the accepted calendar."""
    from .files import read
    day = date.fromisoformat(as_of)
    root = Path(repo) / '.cache/weak_early_beta/calendar-preparation' / str(day.year + 1)
    result_path = root / (as_of + '.json')
    if result_path.is_symlink():
        raise ValueError('saved annual calendar preparation is not a regular file')
    previous = read(result_path)
    if (previous.get('schema') != 'NEW_A_JPX_ANNUAL_PREPARATION_V1' or previous.get('date') != as_of
            or previous.get('year') != day.year + 1 or previous.get('source_url') != SOURCE_URL
            or previous.get('activated') is not False or previous.get('bootstrap_written') is not False):
        raise ValueError('saved annual calendar preparation changed')
    if previous.get('official_file'):
        original = Path(previous['official_file'])
        if original != root / (previous['official_sha256'] + '.html') or original.is_symlink():
            raise ValueError('saved official calendar path differs')
        raw = original.read_bytes()
        if hashlib.sha256(raw).hexdigest() != previous['official_sha256']:
            raise ValueError('saved official calendar bytes changed')
        if previous.get('status') != 'PREPARATION_UNAVAILABLE':
            prepared = prepare_published_year(raw, day.year + 1)
            if prepared != previous.get('prepared'):
                raise ValueError('saved prepared market sessions changed')
            reviewed = [s for s in published_sessions() if s.startswith(str(day.year + 1) + '-')]
            status = ('NEXT_YEAR_NOT_PUBLISHED' if prepared is None else
                      'READY_ACCEPTED' if reviewed == prepared['sessions'] else
                      'PREPARED_REQUIRES_ACCEPTANCE' if not reviewed else 'OFFICIAL_SCHEDULE_CHANGED')
            # Assess against the currently accepted calendar. Preserve the
            # immutable acquisition receipt even after a same-day acceptance.
            if status != previous['status']:
                return {**previous, 'recorded_status': previous['status'], 'status': status}
    elif previous.get('status') != 'PREPARATION_UNAVAILABLE' or not previous.get('error_type'):
        raise ValueError('saved annual calendar original is unavailable')
    return previous


def prepare_next_year(repo, as_of, *, fetch=None):
    """November/December daily preparation, separate from source acceptance.

    Missing/new/changed schedules are recorded early. The exact accepted
    calendar continues to govern decisions; preparation never edits it.
    """
    from datetime import datetime, timezone
    from .files import atomic_write, read
    day = date.fromisoformat(as_of)
    if day.month < 11:
        return {'status': 'NOT_ANNUAL_PREPARATION_WINDOW', 'date': as_of}
    root = Path(repo) / '.cache/weak_early_beta/calendar-preparation' / str(day.year + 1)
    result_path = root / (as_of + '.json')
    if result_path.exists():
        return read_preparation(repo, as_of)
    result = {'schema': 'NEW_A_JPX_ANNUAL_PREPARATION_V1', 'date': as_of, 'year': day.year + 1,
              'source_url': SOURCE_URL, 'observed_at': datetime.now(timezone.utc).isoformat(),
              'activated': False, 'bootstrap_written': False}
    try:
        if fetch is None:
            import requests
            def fetch():
                response = requests.get(SOURCE_URL, timeout=20)
                response.raise_for_status()
                if response.url != SOURCE_URL:
                    raise ValueError('official JPX calendar redirected')
                return response.content
        raw = fetch()
        prepared = prepare_published_year(raw, day.year + 1)
        result['official_sha256'] = hashlib.sha256(raw).hexdigest()
        root.mkdir(parents=True, exist_ok=True)
        original = root / (result['official_sha256'] + '.html')
        if not original.exists():
            with original.open('xb') as stream:
                stream.write(raw)
        if original.read_bytes() != raw:
            raise ValueError('saved official JPX calendar differs')
        result['official_file'] = str(original)
        if prepared is None:
            result['status'] = 'NEXT_YEAR_NOT_PUBLISHED'
        else:
            reviewed = [s for s in published_sessions() if s.startswith(str(day.year + 1) + '-')]
            result.update(prepared=prepared, all_days_checked=len(prepared['days']))
            result['status'] = ('READY_ACCEPTED' if reviewed == prepared['sessions'] else
                                'PREPARED_REQUIRES_ACCEPTANCE' if not reviewed else 'OFFICIAL_SCHEDULE_CHANGED')
    except Exception as error:
        result.update(status='PREPARATION_UNAVAILABLE', error_type=type(error).__name__)
    atomic_write(result_path, result)
    return result
