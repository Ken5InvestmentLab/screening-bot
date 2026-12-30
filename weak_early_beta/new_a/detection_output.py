"""Decode the archived daily detection receipt without discarding its progress.

Old single-JSON receipts and the reviewed annual-calendar progress envelope are
supported. Unknown, duplicate or mismatched messages are never skipped. Source,
claim, process, publication and delivery provenance remain the callers' guards.
"""
import datetime
import json

CALENDAR_STATUSES = frozenset({
    'READY_ACCEPTED', 'NEXT_YEAR_NOT_PUBLISHED', 'PREPARED_REQUIRES_ACCEPTANCE',
    'OFFICIAL_SCHEDULE_CHANGED', 'PREPARATION_UNAVAILABLE',
    'NOT_ANNUAL_PREPARATION_WINDOW',
})


def _unique(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError('duplicate detection output key')
        value[key] = item
    return value


def _constant(value):
    raise ValueError('non-finite detection output value')


def _loads(text):
    return json.loads(text, object_pairs_hook=_unique, parse_constant=_constant)


def _receipt(value):
    if not isinstance(value, dict) or value.get('identity') != 'NEW_A_CLOUD_DAILY_V1':
        raise ValueError('one typed detection receipt required')
    return value


def parse_detection_stdout(raw):
    """Preserve old JSON; accept only one known, terminal-bound progress record."""
    if not isinstance(raw, bytes) or not 0 < len(raw) <= 32 * 1024 * 1024:
        raise ValueError('bounded original detection bytes required')
    text = raw.decode('utf-8-sig')
    try:
        return _receipt(_loads(text))
    except json.JSONDecodeError:
        lines = [line for line in text.splitlines() if line.strip()]
        if len(lines) != 2:
            raise ValueError('unknown or ambiguous detection progress') from None
        progress, receipt = _loads(lines[0]), _receipt(_loads(lines[1]))
    if not isinstance(progress, dict) or set(progress) != {'calendarPreparation'}:
        raise ValueError('unknown detection progress record')
    calendar = progress['calendarPreparation']
    if not isinstance(calendar, dict) or set(calendar) != {'status', 'date', 'year'}:
        raise ValueError('exact annual progress fields required')
    day = calendar['date']
    try:
        date = datetime.date.fromisoformat(day)
    except (TypeError, ValueError):
        raise ValueError('annual progress date is invalid') from None
    if day != date.isoformat() or day != receipt.get('latest_session'):
        raise ValueError('annual progress day differs from detection')
    status, year = calendar['status'], calendar['year']
    if not isinstance(status, str) or status not in CALENDAR_STATUSES:
        raise ValueError('unknown annual progress status')
    if status == 'NOT_ANNUAL_PREPARATION_WINDOW':
        if year is not None or date.month >= 11:
            raise ValueError('annual progress window differs')
    elif type(year) is not int or year != date.year + 1 or date.month < 11:
        raise ValueError('annual preparation year differs')
    final = receipt.get('calendar_preparation')
    if (not isinstance(final, dict) or not set(calendar).issubset(final)
            or any(type(final[key]) is not type(value) or final[key] != value
                   for key, value in calendar.items())):
        raise ValueError('annual progress differs from the final receipt')
    return receipt
