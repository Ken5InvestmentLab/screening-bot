"""Read-only preparation and one-shot Web delivery at a genuine publication boundary.

No COMPLETE result is fabricated. The owning runner preserves the immutable
pre-notification boundary while Discord and Web transports run independently.
"""
import argparse
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import re

from . import fundamental_unpublished_delivery as unpublished
from . import member_push_host as host, member_push_origin as origin
from . import member_push_recovery as recovery
from . import notification_fundamentals as fundamentals
from . import late_notifications
from .continuing_transition import same_normal_deployment
from .files import digest, encode, file_sha, private_root, read
from .fundamental_backlog import SCHEMA as LEASE, owned, validate_origin
from .fundamental_mixed_origin import _detect, _publication
from .fundamental_unpublished_origin import KIND
from .planned_notice_delivery import JST, _clock, _day, _hash, _instant, _require

DAILY = 'NEW_A_DAILY_NOTICE_BOUNDARY_V1'
RETAINED = 'NEW_A_UNPUBLISHED_NOTICE_BOUNDARY_V1'
JOURNAL = 'CLOUD_MEMBER_PUSH_BOUNDARY_DISPATCH_V1'
class CommonBoundaryInvalid(ValueError):
    code = 'NOTICE_COMMON_BOUNDARY_INVALID'

_KEYS = tuple(host._OUTCOMES)
_TALLIES = ','.join("COALESCE(SUM(CASE WHEN status='%s' THEN 1 ELSE 0 END),0) AS %s" % (k, k)
                    for k in (*_KEYS, 'reserved'))
_LEDGER = f'''SELECT COUNT(*) AS total,{_TALLIES},
 (SELECT COUNT(*) FROM new_a_push_batches WHERE json_extract(plan_json,'$.source.as_of')=?) AS batches,
 (SELECT COUNT(*) FROM new_a_push_batches WHERE json_extract(plan_json,'$.source.as_of')=?
   AND (worker_version<>? OR source_commit<>? OR plan_json<>?)) AS foreign_batches
 FROM new_a_push_deliveries WHERE as_of=?'''


def _checked_file(path, limit=4 * 1024 * 1024):
    path = Path(path)
    _require(path.is_absolute() and path.resolve(strict=True) == path and path.is_file()
             and not path.is_symlink() and path.stat().st_size <= limit, 'invalid notification boundary path')
    return owned(path, limit=limit)


def _state(repo):
    cfg = read(repo / '.cache/weak_early_beta/daily-runner.config.json')
    return host.WranglerD1(repo, private_root(repo) / 'sql', execute=True,
                          node=cfg['nodePath'], binding='CLOUD_MEMBER_STATE_DB', require_primary=True)


class PreparedMemberPush:
    def __init__(self, repo, runtime, attempt, boundary_path, document, snapshot, current):
        self.repo, self.runtime, self.attempt = repo, runtime, attempt
        self.document, self.snapshot, self._current = document, snapshot, current
        self.day = document['plan']['source']['as_of']
        self.body = {'identity': JOURNAL, 'date': self.day, 'boundary_sha256': file_sha(boundary_path),
                     'plan_sha256': digest(document), 'status': 'pending'}
        self.dispatch = attempt / 'member-push-dispatch.json'
        self.claimed = attempt / 'member-push-claimed.json'
        self.outcome = attempt / 'member-push-result.json'
        self._pending = None

    def current(self):
        try:
            self._current()
            _require(digest(self.document) == self.body['plan_sha256'] and _hash(self.snapshot),
                     'prepared member notice changed')
        except Exception as error:
            raise CommonBoundaryInvalid('notification common boundary changed') from error

    def _receipt(self, counts=None):
        result = {k: self.body[k] for k in ('date', 'boundary_sha256', 'plan_sha256')}
        if counts is not None:
            result['counts'] = counts
        return result

    def _answer(self, status, counts=None, eligible=None):
        receipt = self._receipt(counts)
        if eligible is not None:
            receipt['eligible'] = eligible
        return {'status': status, 'common_ready': True, 'receipt': receipt}

    def _other_attempt(self):
        # A process can stop after its exclusive file claim but before any D1
        # token exists. Empty D1 alone must not erase that ambiguous attempt.
        folders = [*self.runtime.glob('daily-*'), *self.runtime.glob('fundamental-backlog/*/delivery/*')]
        for folder in folders:
            if folder == self.attempt or not folder.is_dir():
                continue
            # Inspection logs, timing probes and compat summaries are not a
            # durable send claim. Only the three actual handoff files qualify.
            markers = [folder / name for name in ('member-push-dispatch.json', 'member-push-claimed.json',
                                                  'member-push-result.json') if (folder / name).exists()]
            if not markers:
                continue
            dates = []
            recorded_day = None
            for path in [folder / 'result.json', *(p for p in markers if p.suffix == '.json')]:
                if not path.exists():
                    continue
                try:
                    value = _checked_file(path)
                    date = value.get('date')
                    _day(date)
                    dates.append(date)
                    if path.name == 'result.json':
                        recorded_day = date
                except Exception:
                    if path.name != 'result.json' and recorded_day is not None and recorded_day != self.day:
                        continue
                    return True
            if not dates or self.day in dates:
                return True
        return False

    def reconcile(self):
        """Aggregate-only primary read. Never reserve a capability or device."""
        self._pending = None
        self.current()
        other_attempt = self._other_attempt()
        at = host._timestamp(_clock, self.day)
        try:
            with closing(_state(self.repo)) as db:
                start = host._one(db, host._START, (self.day, at, at, at, self.day))
                ledger = host._one(db, _LEDGER, (self.day, self.day, self.document['worker_version'],
                    self.document['source_commit'], encode(self.document['plan']), self.day))
        except Exception:
            return self._answer('unknown')
        _require(all(type(v) is int and v >= 0 for v in ledger.values()), 'invalid member ledger')
        if other_attempt:
            result = self._answer('unknown', {k: ledger[k] for k in _KEYS})
            result['receipt'].update(prior_batches=ledger['batches'], prior_reserved=ledger['reserved'])
            return result
        if self.outcome.exists():
            saved = _checked_file(self.outcome, 16384)
            counts = saved.get('counts')
            valid = saved.get('status') == 'complete' and all(saved.get(k) == v for k, v in self.body.items() if k != 'status')
            valid = valid and isinstance(counts, dict) and set(counts) == set(_KEYS)
            valid = valid and all(type(counts[k]) is int and counts[k] >= 0 and counts[k] == ledger[k] for k in _KEYS)
            valid = valid and counts['unknown'] == ledger['unknown'] == ledger['reserved'] == ledger['foreign_batches'] == 0
            valid = valid and sum(counts.values()) == ledger['total']
            if valid:
                _require(_checked_file(self.dispatch, 16384) == _checked_file(self.claimed, 16384) == self.body,
                         'completed member journal differs')
                return self._answer('complete', counts)
            if saved.get('status') == 'disabled' and all(saved.get(k) == v for k, v in self.body.items() if k != 'status'):
                return self._answer('disabled')
            return self._answer('unknown')
        if any(p.exists() for p in (self.dispatch, self.claimed)) or ledger['batches'] or ledger['total']:
            return self._answer('unknown')
        if start['phase'] in ('off', 'owner_test'):
            return self._answer('disabled')
        _require(start['phase'] == 'paid' and start['proven'] == 1 and start['revision'] > 0
                 and start['prior'] == 0, 'member notification gate unavailable')
        self.current()
        if start['remaining'] == 0:
            return self._answer('complete', dict.fromkeys(_KEYS, 0), eligible=0)
        self._pending = self._answer('pending', eligible=start['remaining'])
        return self._pending

    def send(self):
        """Call only after the common go event. No implicit or transport retries."""
        # The coordinator has just reconciled this exact object before its
        # shared go. The host's fresh _START and INSERT gate/prior CAS still
        # run below; repeating the aggregate-only inspection adds no authority.
        if self._pending is not None and not any(p.exists() for p in (self.dispatch, self.claimed, self.outcome)):
            self.current()
            if self._other_attempt():
                self._pending = None
                return self.reconcile()
            state = self._pending
        else:
            state = self.reconcile()
        self._pending = None
        if state['status'] != 'pending':
            return state
        try:
            recovery._create(self.dispatch, self.body)
            recovery._create(self.claimed, self.body)
        except (FileExistsError, OSError):
            return self._answer('unknown')

        def current():
            self.current()
            _require(not self.outcome.exists()
                     and _checked_file(self.dispatch, 16384) == _checked_file(self.claimed, 16384) == self.body,
                     'member notification reservation changed')

        outcome = {'status': 'unknown'}
        interrupted = None
        try:
            current()
            summary = recovery._summary(host._deliver(self.repo, self.runtime, self.document, self.snapshot, current))
            current()
            outcome = {'status': 'disabled'} if summary['status'] == 'disabled' else {'status': 'complete', 'counts': summary['counts']}
        except BaseException as error:
            if not isinstance(error, Exception):
                interrupted = error
        try:
            recovery._create(self.outcome, {**self.body, **outcome, 'observedAt': _clock().isoformat()})
        except (FileExistsError, OSError):
            outcome = {'status': 'unknown'}
        if interrupted is not None:
            raise interrupted
        return self._answer(outcome['status'], outcome.get('counts'))


def _preview(preview, source, projection, snapshot, run, day, required=None):
    proof = preview['fundamental_readiness']
    count = proof['required']
    _require(preview['date'] == proof['date'] == day and preview['dry_run'] is True
             and type(preview['pending_discord_messages']) is int and 0 <= preview['pending_discord_messages'] <= 1
             and preview['snapshot_sha256'] == snapshot and preview['source_sha256'] == run['source_sha256']
             and proof['schema'] == fundamentals.SCHEMA and proof['ready'] is True and proof['status'] == 'READY'
             and type(count) is int and count >= 0 and (required is None or count == required)
             and proof['verified'] == proof['publication_verified'] == count
             and proof['owner_source'] == source and proof['member_projection_sha256'] == projection,
             'unverified pre-notification publication')
    return proof


def _research(root, day, run, snapshot, publication, source, projection, preview, error, required=None, **dbs):
    proof = fundamentals.notification_readiness(root, date=day, run=run, snapshot=snapshot,
                                              publication=publication, **dbs)
    count = proof.get('required')
    _require(proof.get('schema') == fundamentals.SCHEMA and proof.get('date') == day
             and proof.get('ready') is True and proof.get('status') == 'READY'
             and type(count) is int and count >= 0 and (required is None or count == required)
             and proof.get('verified') == proof.get('publication_verified') == count
             and proof.get('owner_source') == source and proof.get('member_projection_sha256') == projection,
             'current research publication differs')
    if preview is not None:
        _require(_preview(preview, source, projection, snapshot['payload_sha256'], run, day, required) == proof,
                 'Discord preview and current publication differ')
    else:
        _require(isinstance(error, (str, dict)) and bool(error), 'missing notification preparation evidence')
    return proof


def _prepare_member_push(value, owner, member, attempt, boundary, *, still_owned, current_boundary):
    """Retained unpublished path. Its owner supplies the genuine immutable boundary."""
    repo, root, runtime, lease, ctx = (value[k] for k in ('repo', 'root', 'runtime', 'lease', 'ctx'))
    attempt = Path(attempt)
    path = Path(current_boundary())
    pin = file_sha(path)
    _require(_checked_file(path) == boundary and boundary.get('schema', boundary.get('identity')) == RETAINED
             and boundary['status'] == 'READY_TO_NOTIFY' and boundary['date'] == ctx['day']
             and boundary.get('ok') is not True and 'completedAt' not in boundary
             and _instant(boundary['startedAt']) <= _instant(boundary['boundaryAt']) <= _clock()
             and path.parent == attempt and attempt.parent == Path(lease['work']) / 'delivery'
             and attempt.resolve(strict=True) == attempt and re.fullmatch('[a-f0-9]{32}', attempt.name),
             'genuine retained notification boundary required')
    still_owned()
    admitted = Path(lease['work']) / 'admitted-unpublished-lease.json'
    _require(lease['schema'] == LEASE and lease['unpublished'] is True and lease['origin_kind'] == KIND
             and file_sha(admitted) == value['lease_sha256'] and owned(admitted, limit=262144) == lease
             and Path(lease['claim_path']) == ctx['claim_path'] and lease['day'] == ctx['day']
             and lease['preserved']['files'][str(runtime / 'daily-latest.json')] == lease['origin_sha256'],
             'retained admission differs')
    original = validate_origin(repo, runtime, ctx, lease['origin_file'], lease['origin_sha256'])
    _require(original['kind'] == KIND and original['unpublished'] is True
             and boundary['originalDailyStartedAt'] == original['started_at']
             and boundary['origin_file'] == lease['origin_file'] and boundary['origin_sha256'] == lease['origin_sha256']
             and boundary['claim_sha256'] == lease['claim_sha256'] and boundary['source_commit'] == lease['source_commit'],
             'retained notification origin differs')
    unpublished.verified_research(repo, root, Path(lease['work']), lease, value['lease_sha256'], ctx)
    run = owned(root / 'latest-run.json')
    _detect(run, ctx)
    publication, receipt, worker = (boundary[k] for k in ('ownerPublication', 'memberPublication', 'workerBeforeNotification'))
    _require(run.get('delayed_recovery') is None and owned(root / 'latest-publication.json') == publication
             and owned(root / 'latest-member-publication.json') == receipt and receipt['same_generation_replay'] is False,
             'first member activation required')
    source = _publication(publication, receipt, ctx, worker['version_id'])
    snapshot = ctx['snapshot']['payload_sha256']
    _research(root, ctx['day'], run, ctx['snapshot'], publication, source, receipt['projection_sha256'],
              boundary.get('notificationPreview'), boundary.get('notificationPreparationError'),
              ctx['claim']['claimedCount'], owner_db=owner, member_db=member)
    _require(boundary['new_a'] == {'strategy': 'A_BASE', 'entry': 'new-a-verified-daily-v1',
             'owner_publication_verified': True, 'snapshot_sha256': snapshot,
             'source_version': source['source_version'], 'dataset_id': source['dataset_id']}, 'retained snapshot differs')
    _require(unpublished.verify_primaries(value, owner, member, require_current=True) == source, 'current member generation differs')
    live = unpublished.verify_live_worker(value, owner)
    _require(same_normal_deployment(worker, live) and live['source_commit'] == lease['source_commit']
             and live['active_owner_sha256'] == worker['active_owner_sha256'], 'current member Worker differs')
    document = host._load_plan(root, receipt, {'worker': live['target']['service'], 'headSha': live['source_commit'], 'versionId': live['version_id']})
    pins = {root / name: file_sha(root / name) for name in ('latest-run.json', 'latest-publication.json', 'latest-member-publication.json', host._PLAN)}
    pins[admitted] = value['lease_sha256']
    pins[ctx['claim_path']] = lease['claim_sha256']
    pins[ctx['snapshot_file']] = lease['snapshot_sha256']
    pins[Path(lease['origin_file'])] = lease['origin_sha256']

    def current():
        still_owned()
        _require(Path(current_boundary()) == path and file_sha(path) == pin and _checked_file(path) == boundary
                 and all(file_sha(p) == h for p, h in pins.items()), 'retained notification boundary changed')

    current()
    return PreparedMemberPush(repo, runtime, attempt, path, document, snapshot, current)


def _running_resume(runtime, progress):
    if 'originalRunId' not in progress:
        return
    prior_id = progress['originalRunId']
    start, resumed = origin._utc(prior_id), origin._utc(progress['startedAt'])
    day = _day(progress['date'])
    _require(start.astimezone(JST).date() == resumed.astimezone(JST).date() == day and start < resumed,
             'same-session detection resume required')
    key = re.sub('[^0-9TZ-]', '', prior_id)
    claim = origin._record(runtime / ('recovery-' + key + '.json'))[1]
    match = origin._INVOCATION.fullmatch(claim.get('invocation', ''))
    _require(match is not None and claim.get('priorStartedAt') == prior_id, 'detection recovery reservation differs')
    claimed = origin._utc(match.expand(r'\1:\2:\3.\4Z'))
    raw, prior = origin._record(runtime / ('recovery-input-' + key + '.json'), 4 * 1024 * 1024)
    _require(prior.keys() <= origin._DETECTION_FIELDS and prior.get('identity') == progress['identity']
             and prior.get('date') == progress['date'] and prior.get('startedAt') == prior_id
             and start <= origin._utc(prior.get('completedAt')) <= claimed <= resumed
             and prior.get('businessDay') is True and prior.get('ok') is False
             and prior.get('stage') == 'detection' and prior.get('privateSourceCacheRetained') is True
             and prior.get('new_a') == {'strategy': 'A_BASE', 'entry': 'new-a-verified-daily-v1', 'owner_publication_verified': False}
             and prior.get('fundamentals') == [] and isinstance(prior.get('fundamental'), dict)
             and all(type(prior['fundamental'].get(k)) is int and prior['fundamental'][k] == 0 for k in ('imported', 'posted')),
             'unpublished original detection required')
    for field in ('systemLogEvents', 'systemLogErrors'):
        if field in prior:
            _require(isinstance(prior[field], list)
                     and all(item in ('started', 'error') for item in prior[field]),
                     'detection-only original events required')
    folder = origin._check_invocation(runtime, prior)
    _require(origin._record(folder / 'result.json', 4 * 1024 * 1024)[0] == raw
             and not any(p.name.lower().startswith(origin._DOWNSTREAM) for p in folder.iterdir()), 'original detection changed')
    expected = {'invocation': claim['invocation'], 'priorStartedAt': prior_id}
    if 'preProviderCacheFailure' in prior:
        proof = prior['preProviderCacheFailure']
        _require(isinstance(proof, dict) and proof.get('schema') == 'CLOUD_ORDINARY_PRE_PROVIDER_FAILURE_V1'
                 and all(_hash(proof.get(k)) for k in ('sourceSha256', 'childReceiptSha256', 'stderrSha256'))
                 and progress.get('preProviderRecovery') == proof and 'recoveryCache' not in progress, 'pre-provider recovery differs')
        expected['preProviderSourceSha256'] = proof['sourceSha256']
    else:
        cache = progress.get('recoveryCache')
        _require(isinstance(cache, dict) and cache.get('date') == progress['date'] and _hash(cache.get('sha256'))
                 and 'preProviderRecovery' not in progress, 'verified detection cache required')
    _require(claim == expected, 'unexpected detection recovery reservation')


def _prepare_daily_push(repo, path):
    repo, path = Path(repo).resolve(strict=True), Path(path)
    _require(repo == Path(__file__).resolve().parents[2], 'canonical daily checkout required')
    root = private_root(repo)
    runtime = repo / '.cache/weak_early_beta/daily_runtime'
    boundary = _checked_file(path)
    pin = file_sha(path)
    result = boundary['result']
    day, started, pid = boundary['date'], boundary['started_at'], boundary['runner_pid']
    _require(boundary['schema'] == DAILY and path.name == 'notification-boundary.json'
             and path.parent.parent == runtime and boundary['runtime'] == str(runtime)
             and boundary['run_directory'] == str(path.parent) and type(pid) is int and pid > 0
             and boundary['source_commit'] == result['deployment']['headSha']
             and result['identity'] == 'WEAK_EARLY_CLOUD_DAILY_V1' and result['ok'] is False
             and result['stage'] == 'notification' and result['businessDay'] is True
             and result['date'] == result['latestSession'] == day and result['startedAt'] == started
             and result['pid'] == pid and result['new_a']['owner_publication_verified'] is True
             and result['deployment']['reusedApprovedCodeOnly'] is True and 'completedAt' not in result
             and not {'delayedClaim', 'delayedRecovery', 'observationKind', 'nativeAdmissionContinuation',
                      'preflightReconciliation', 'skippedAlreadyCompleted', 'skippedAlreadyPublished'} & result.keys()
             and _instant(started).astimezone(JST).date() == _day(day), 'genuine running daily publication required')
    _require(origin._check_invocation(runtime, result) == path.parent, 'daily invocation differs')
    _running_resume(runtime, result)
    host._timestamp(_clock, day)
    receipt = result['memberPublication']
    _require(read(root / 'latest-member-publication.json') == receipt, 'initial member publication differs')
    document = host._load_plan(root, receipt, result['deployment'])
    publication, run = read(root / 'latest-publication.json'), read(root / 'latest-run.json')
    snapshot_path = Path(run['snapshot_file'])
    snapshot = read(snapshot_path)
    _require(run.get('delayed_recovery') is None and run['strategy'] == 'A_BASE' and run['entry'] == 'new-a-verified-daily-v1'
             and run['detection_executed'] is True and run['dry_run'] is False and run['latest_session'] == day
             and snapshot['payload_sha256'] == run['snapshot_sha256'] == result['new_a']['snapshot_sha256']
             and digest({k: v for k, v in snapshot.items() if k != 'payload_sha256'}) == snapshot['payload_sha256']
             and publication['snapshot_sha256'] == snapshot['payload_sha256']
             and receipt['source']['as_of'] == day and receipt['source']['dataset_id'] == result['new_a']['dataset_id']
             and receipt['source']['source_version'] == result['new_a']['source_version'] == run['source_version'], 'daily published snapshot differs')
    _research(root, day, run, snapshot, publication, receipt['source'], receipt['projection_sha256'],
              result.get('notificationPreview'), result.get('notificationPreparationError'))
    live = late_notifications.verify_late_release(root)
    _require(live['source_commit'] == document['source_commit'] and live['worker_version_id'] == document['worker_version'], 'current ordinary release differs')
    pins = {root / name: file_sha(root / name) for name in ('latest-run.json', 'latest-publication.json', 'latest-member-publication.json', host._PLAN)}
    pins[snapshot_path] = file_sha(snapshot_path)
    from .delayed_recovery import process_identity
    born = None

    def current():
        nonlocal born
        meta = process_identity(pid)
        _require(meta['alive'] is True and type(meta['created_filetime']) is int and meta['created_filetime'] > 0,
                 'daily owner is no longer alive')
        if born is None:
            born = meta['created_filetime']
        _require(meta['created_filetime'] == born
                 and born <= int(_instant(started).timestamp() * 10_000_000) + 116444736000000000 + 9999
                 and _checked_file(path) == boundary and file_sha(path) == pin
                 and (runtime / 'daily.lock').read_text(encoding='utf-8') == started
                 and file_sha(runtime / 'daily.lock') == boundary['lock_sha256']
                 and file_sha(path.parent / 'invoked.json') == boundary['invoked_sha256']
                 and file_sha(path.parent / 'result.json') == file_sha(runtime / 'daily-latest.json') == boundary['progress_sha256']
                 and read(path.parent / 'result.json') == result and all(file_sha(p) == h for p, h in pins.items()),
                 'ordinary notification boundary changed')
        _running_resume(runtime, result)

    current()
    return PreparedMemberPush(repo, runtime, path.parent, path, document, snapshot['payload_sha256'], current)


def prepare_member_push(*args, **kwargs):
    try:
        return _prepare_member_push(*args, **kwargs)
    except Exception as error:
        raise CommonBoundaryInvalid('notification common boundary unavailable') from error


def prepare_daily_push(*args, **kwargs):
    try:
        return _prepare_daily_push(*args, **kwargs)
    except Exception as error:
        raise CommonBoundaryInvalid('notification common boundary unavailable') from error


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument('--before-notification', required=True, type=Path)
    parser.add_argument('--inspect', action='store_true')
    args = parser.parse_args()
    try:
        prepared = prepare_daily_push(Path.cwd(), args.before_notification)
    except Exception:
        print(encode({'status': 'unknown', 'common_ready': False,
                      'receipt': {'code': CommonBoundaryInvalid.code}}))
        return
    try:
        result = prepared.reconcile() if args.inspect else prepared.send()
    except CommonBoundaryInvalid:
        result = {'status': 'unknown', 'common_ready': False, 'receipt': {'code': CommonBoundaryInvalid.code}}
    except Exception:
        result = {'status': 'unknown', 'common_ready': True, 'receipt': {'code': 'MEMBER_CHANNEL_UNAVAILABLE'}}
    print(encode(result))


if __name__ == '__main__':
    main()
