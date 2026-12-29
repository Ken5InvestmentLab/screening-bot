"""Private corporate-event facts frozen per owner generation.

The baseline is explicitly retrospective. From the first live cut, pick
orders with the facts available at that cut, and update open cards with
today's version. Only markup and the four simulations leave this directory.
"""
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import re
from urllib.parse import urlsplit

from ..bank_calendar import is_bank_business_day
from .files import atomic_write, digest, file_sha, private_root, read

HISTORY_THROUGH = '2026-12-29'
HISTORY_SHA256 = '08acfe71196cecb898105c75724dbc449e2f6e14020385e02471df825eb022fe'
GENERATION_SCHEMA = 'CLOUD_MEMBER_EVENTS_V1'
KINDS = ('rights', 'earnings')
JST = timezone(timedelta(hours=9))
MAX_INPUT = 16 * 1024 * 1024


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _day(value):
    parsed = date.fromisoformat(value)
    _require(parsed.isoformat() == value, 'Noncanonical corporate event date')
    return parsed


def ex_date(record):
    """JPX cash market T+2. A closed record day rolls back to the prior settlement day."""
    cursor = _day(record)
    while not is_bank_business_day(cursor):
        cursor -= timedelta(days=1)
    cursor -= timedelta(days=1)
    while not is_bank_business_day(cursor):
        cursor -= timedelta(days=1)
    return cursor.isoformat()


def _safe_read(path):
    _require(path.resolve(strict=True) == path and path.is_file() and path.stat().st_size <= MAX_INPUT,
             'Invalid private event input')
    return read(path)


def _read_pinned(path):
    obj = _safe_read(path)
    _require(set(obj) == {'body', 'sha256'} and digest(obj['body']) == obj['sha256'],
             'Event snapshot checksum mismatch')
    return obj['body']


def _store(path, body):
    if not path.exists():
        atomic_write(path, {'body': body, 'sha256': digest(body)})
    _require(_read_pinned(path) == body, 'Cannot replace an existing daily event observation')


def _candidates(bundle, manifest):
    # Include standby and ultimately unfilled orders. Removal must happen
    # *before* slot allocation, separately for each operating level.
    dates = manifest['input_header']['calendar']
    _require(dates[-1] == manifest['as_of'] and len(set(dates)) == len(dates)
             and dates == sorted(dates), 'Invalid event calendar sessions')
    current = set(dates[-8:])
    issuers = {}
    for part in manifest['collections']['intents']:
        path = (bundle / part['name']).resolve(strict=True)
        _require(path.is_relative_to(bundle) and path.stat().st_size == part['bytes']
                 and file_sha(path) == part['sha256'], 'Event order source mismatch')
        rows = _safe_read(path)
        _require(len(rows) == part['rows'], 'Invalid event order count')
        for order in rows:
            if order['trigger_date'] not in current:
                continue
            symbol, start = order['symbol'], order['candidate_date']
            _require(re.fullmatch(r'[0-9A-Z]{4}', symbol) and _day(start) <= _day(order['trigger_date']),
                     'Invalid reviewed issuer')
            issuers[symbol] = max(issuers.get(symbol, ''), start)
    return issuers


def _normalized(raw, observed):
    """Keep issuer evidence private. Only checked date, type and status reach rendering."""
    events = {}
    for row in raw:
        if row['kind'] == 'rights':
            _require(set(row) == {'kind', 'record', 'benefit'} and
                     row['benefit'] in ('dividend', 'benefit', 'both'), 'Invalid entitlement')
            on = ex_date(row['record'])
            key = ('rights', on)
            benefit = row['benefit']
            if key in events and events[key]['benefit'] != benefit:
                benefit = 'both'
            events[key] = {'kind': 'rights', 'date': on, 'benefit': benefit}
        else:
            _require(row['kind'] == 'earnings' and set(row) <= {'kind', 'date', 'time', 'released'},
                     'Invalid earnings schedule')
            on = row['date']
            _day(on)
            if 'time' in row:
                _require(re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d(?::[0-5]\d)?', row['time']),
                         'Invalid scheduled release time')
            if 'released' in row:
                _require(row['released'] is True and on <= observed, 'Unconfirmed earnings release')
            key = ('earnings', on)
            _require(key not in events or events[key] == row, 'Contradictory release dates')
            events[key] = dict(row)
    return list(events.values())


def _snapshot(symbol, day, incoming, prior, *, reviewed=False):
    """A missing document is neither a cancellation nor a successful confirmation."""
    available = incoming.get('coverage', [])
    _require(isinstance(available, list) and set(available).issubset(KINDS), 'Unknown calendar coverage')
    events = _normalized(incoming.get('events', []), day)
    if available or events:
        sources = incoming.get('sources')
        _require(sources and all(urlsplit(url).scheme == 'https' and urlsplit(url).hostname
                                 and urlsplit(url).username is None for url in sources), 'Issuer evidence required')
    # Retain a published date through page outages. Only an explicit review,
    # a revision for the same quarter or a release supersedes it. Automatic
    # coverage of a different quarter is not a withdrawal of the earlier date.
    reported = tuple(events)
    for event in prior.get('events', []):
        kind = event['kind']
        if event.get('released') or (reviewed and kind in available):
            continue
        if kind == 'rights' and event['date'] <= day:
            continue
        if any(e['kind'] == kind and (
            e['date'] == event['date'] or
            (kind == 'earnings' and abs((_day(e['date']) - _day(event['date'])).days) <= 30)
        ) for e in reported):
            continue
        events.append(event)
    return {'symbol': symbol, 'observed': day, 'coverage': sorted(set(available)),
            'events': sorted(events, key=lambda event: (event['date'], event['kind']))}


def _observe(root, directory, candidates, source, prior):
    day = source['as_of']
    path = directory / 'observations' / (day + '.json')
    if not path.exists():
        reviews = directory / 'reviews' / (day + '.json')
        verified = _read_pinned(reviews) if reviews.exists() else {'day': day, 'issuers': {}}
        _require(verified['day'] == day and set(verified['issuers']).issubset(candidates),
                 'Review is outside the active event window')
        manual = verified['issuers']
        missing = {symbol: signal for symbol, signal in candidates.items() if symbol not in manual}
        live = {}
        if missing and datetime.now(JST).date().isoformat() == day:
            from .event_sources import collect_observations
            live = collect_observations(root, missing, day)
            _require(set(live).issubset(missing), 'Unrequested issuer schedule')
        # A retry on a later day must not use information acquired after the
        # original candidate date. Empty coverage is displayed as unconfirmed.
        observations = {**live, **manual}
        rows = [_snapshot(symbol, day, observations.get(symbol, {}), prior.get(symbol, {}), reviewed=symbol in manual)
                for symbol in sorted(candidates)]
        _store(path, {'as_of': day, 'candidates': candidates, 'rows': rows, 'evidence': observations})
    frozen = _read_pinned(path)
    _require(frozen['as_of'] == day and frozen['candidates'] == candidates
             and [row['symbol'] for row in frozen['rows']] == sorted(candidates),
             'Frozen event observation differs from the retained session')
    return frozen['rows']


def prepare_event_calendar(repo, bundle, root, original):
    root, bundle = Path(root), Path(bundle).resolve(strict=True)
    _require(root == private_root(repo) and original['status'] == 'READY'
             and re.fullmatch('[a-f0-9]{64}', original['source_version']), 'Invalid event calendar generation')
    day = original['as_of']
    _require(_day(day) >= _day(HISTORY_THROUGH), 'Event date predates the reviewed baseline')
    directory = root / 'member-events'
    history = directory / 'history.json'
    _require(file_sha(history) == HISTORY_SHA256, 'Private historical events differ from reviewed facts')
    target = directory / 'generations' / (original['source_version'] + '.json')
    if not target.exists():
        manifest = _safe_read(bundle / 'manifest.json')
        _require(manifest['as_of'] == day and manifest['source_version'] == original['source_version'],
                 'Event calendar and owner report differ')
        candidates = _candidates(bundle, manifest)
        # Any already published live decisions must remain identical.
        prior = {}
        rows = []
        previous = root / 'latest-member-publication.json'
        if previous.exists():
            prior_source = _safe_read(previous)['source']
            if HISTORY_THROUGH <= prior_source['as_of'] < day:
                _require(re.fullmatch('[a-f0-9]{64}', prior_source['source_version']),
                         'Invalid previous generation')
                old = _checked_generation(directory / 'generations' /
                                          (prior_source['source_version'] + '.json'), prior_source)
                rows = list(old['observations'])
                prior = {row['symbol']: row for row in rows if row['observed'] == prior_source['as_of']}
            else:
                _require(day == HISTORY_THROUGH, 'Previous event generation unavailable')
        else:
            _require(day == HISTORY_THROUGH, 'Prior member receipt is required')
        rows += _observe(root, directory, candidates, original, prior)
        result = {'schema': GENERATION_SCHEMA, 'source': original, 'historyThrough': HISTORY_THROUGH,
                  'historical': _safe_read(history), 'observations': rows}
        result['sha256'] = digest(result)
        atomic_write(target, result)
    result = _checked_generation(target, original)
    _require(result['historical'] == _safe_read(history), 'Event history differs from the pinned baseline')
    return target


def _checked_generation(target, source):
    result = _safe_read(target)
    checksum = result.pop('sha256', None)
    _require(result['schema'] == GENERATION_SCHEMA and result['source'] == source
             and result['historyThrough'] == HISTORY_THROUGH and checksum == digest(result),
             'Event calendar generation mismatch')
    return result
