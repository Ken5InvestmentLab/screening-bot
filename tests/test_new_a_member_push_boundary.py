"""Synthetic pre-notification boundary tests. No provider, external D1 or release."""
from datetime import datetime
import inspect
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from tests import test_new_a_member_push_host as fixture
from weak_early_beta.new_a import member_push_boundary as boundary
from weak_early_beta.new_a.files import atomic_write, digest, file_sha, read


class BoundaryStateTests(unittest.TestCase):
    def setUp(self):
        case = fixture.MemberPushHostTest()
        case.setUp()
        self.addCleanup(case.doCleanups)
        self.case = case
        self.attempt = case.repo / 'attempt'
        self.path = self.attempt / 'notification-boundary.json'
        atomic_write(self.path, {'schema': boundary.DAILY, 'status': 'READY_TO_NOTIFY'})
        self.current = Mock()
        self.prepared = boundary.PreparedMemberPush(case.repo, case.repo / 'runtime', self.attempt,
            self.path, case.doc, '6' * 64, self.current)
        self.enterContext(patch.object(boundary, '_clock', return_value=fixture.NOW))
        self.state = SimpleNamespace(query=case.db.query, close=lambda: None)
        self.factory = self.enterContext(patch.object(boundary, '_state', return_value=self.state))
        self.transport = self.enterContext(patch.object(boundary.host, '_deliver', side_effect=self.deliver))

    def deliver(self, repo, runtime, doc, snapshot, current):
        return boundary.host._run_batches(self.case.db, doc, member=self.case.member,
            clock=lambda: fixture.NOW, post=self.case.send, current=current)

    def test_inspect_is_read_only_then_one_send_and_durable_reconcile(self):
        first = self.prepared.reconcile()
        self.assertEqual((first['status'], first['common_ready'], first['receipt']['eligible']), ('pending', True, 5))
        self.assertFalse(list(self.attempt.glob('member-push-*')))
        self.assertEqual(self.case.db.query('SELECT COUNT(*) AS n FROM new_a_push_batches'), [{'n': 0}])
        sent = self.prepared.send()
        self.assertEqual((sent['status'], sent['receipt']['counts']['accepted']), ('complete', 5))
        self.assertEqual(self.prepared.reconcile(), sent)
        self.assertEqual(self.prepared.send(), sent)
        self.assertEqual(len(self.case.tokens), 2)
        self.transport.assert_called_once()

    def test_no_eligible_devices_is_successful_empty_inspection_without_reservation(self):
        self.case.db.query('UPDATE new_a_push_devices SET enabled=0')
        result = self.prepared.reconcile()
        self.assertEqual((result['status'], result['receipt']['eligible']), ('complete', 0))
        self.assertEqual(sum(result['receipt']['counts'].values()), 0)
        self.assertFalse(list(self.attempt.glob('member-push-*')))
        self.transport.assert_not_called()

    def test_disabled_gate_is_not_a_common_failure(self):
        self.case.db.query("UPDATE new_a_push_gate SET phase='off'")
        result = self.prepared.reconcile()
        self.assertEqual((result['status'], result['common_ready']), ('disabled', True))
        self.assertFalse(list(self.attempt.glob('member-push-*')))

    def test_state_timeout_does_not_claim_or_invalidate_shared_publication(self):
        self.factory.side_effect = TimeoutError('synthetic channel failure')
        result = self.prepared.reconcile()
        self.assertEqual((result['status'], result['common_ready']), ('unknown', True))
        self.assertFalse(list(self.attempt.glob('member-push-*')))

    def test_shared_owner_loss_is_a_common_failure_before_any_state_or_transport(self):
        self.current.side_effect = ValueError('synthetic owner loss')
        with self.assertRaises(boundary.CommonBoundaryInvalid):
            self.prepared.reconcile()
        self.factory.assert_not_called()
        self.transport.assert_not_called()

    def test_existing_partial_attempt_is_never_replayed(self):
        self.prepared.claimed.write_text('partial fixture', encoding='utf-8')
        result = self.prepared.send()
        self.assertEqual(result['status'], 'unknown')
        self.transport.assert_not_called()
        self.assertEqual(self.prepared.claimed.read_text(), 'partial fixture')

    def test_existing_legacy_dispatch_is_not_owned_or_overwritten_by_new_api(self):
        atomic_write(self.prepared.dispatch, {'identity': 'CLOUD_MEMBER_PUSH_DISPATCH_V1',
            'date': fixture.DAY, 'status': 'pending', 'resultSha256': 'a' * 64})
        previous = self.prepared.dispatch.read_bytes()
        self.assertEqual(self.prepared.reconcile()['status'], 'unknown')
        self.assertEqual(self.prepared.send()['status'], 'unknown')
        self.assertEqual(self.prepared.dispatch.read_bytes(), previous)
        self.assertFalse(self.prepared.claimed.exists())
        self.assertFalse(self.prepared.outcome.exists())
        self.transport.assert_not_called()

    def test_other_attempt_journal_blocks_even_when_no_d1_token_was_issued(self):
        other = self.prepared.runtime / 'fundamental-backlog' / ('1' * 32) / 'delivery' / ('2' * 32)
        old = other / 'member-push-claimed.json'
        atomic_write(old, {'date': fixture.DAY, 'status': 'unknown'})
        previous = old.read_bytes()
        self.assertEqual(self.prepared.send()['status'], 'unknown')
        self.assertEqual(old.read_bytes(), previous)
        self.assertFalse(self.prepared.dispatch.exists())
        self.factory.assert_called_once()
        self.transport.assert_not_called()

    def test_another_attempt_claim_after_preparation_cannot_use_cached_pending(self):
        self.assertEqual(self.prepared.reconcile()['status'], 'pending')
        old = self.prepared.runtime / 'daily-other' / 'member-push-dispatch.json'
        atomic_write(old, {'date': fixture.DAY, 'status': 'pending'})
        self.assertEqual(self.prepared.send()['status'], 'unknown')
        self.assertFalse(self.prepared.dispatch.exists())
        self.transport.assert_not_called()

    def test_real_preflight_logs_waiting_archive_and_boundary_are_not_send_claims(self):
        earlier = self.prepared.runtime / 'daily-original'
        atomic_write(earlier / 'result.json', {'date': fixture.DAY, 'ok': False,
            'status': 'WAITING_FOR_FUNDAMENTALS', 'new_a': {'owner_publication_verified': False}})
        atomic_write(earlier / 'notification-boundary.json', {'date': fixture.DAY, 'status': 'READY_TO_NOTIFY'})
        atomic_write(earlier / 'member-push-dispatch-compat.json', {'date': fixture.DAY, 'status': 'pending'})
        (earlier / 'member-push-inspect.stdout').write_text('read-only wrapper fixture', encoding='utf-8')
        result = self.prepared.reconcile()
        self.assertEqual((result['status'], result['common_ready']), ('pending', True))
        self.assertFalse(self.prepared.dispatch.exists())
        self.transport.assert_not_called()

    def test_known_previous_day_attempt_does_not_block_a_new_source_day(self):
        earlier = self.prepared.runtime / 'daily-previous-day'
        atomic_write(earlier / 'result.json', {'date': '2026-12-29', 'ok': False})
        old = earlier / 'member-push-claimed.json'
        old.write_text('previous-day partial claim', encoding='utf-8')
        before = old.read_bytes()
        self.assertEqual(self.prepared.reconcile()['status'], 'pending')
        self.assertEqual(old.read_bytes(), before)

    def test_interrupted_transport_preserves_unknown_and_never_retries(self):
        def interrupted(*args):
            raise TimeoutError('synthetic lost reply')
        self.transport.side_effect = interrupted
        self.assertEqual(self.prepared.send()['status'], 'unknown')
        self.assertEqual(self.prepared.send()['status'], 'unknown')
        self.transport.assert_called_once()
        self.assertEqual(read(self.prepared.outcome)['status'], 'unknown')
        self.assertNotIn('lost reply', self.prepared.outcome.read_text())

    def test_partial_accepted_batch_stays_unknown_after_reconstruction(self):
        def partial(*args):
            def post(token):
                self.case.send(token)
                raise TimeoutError('after acceptance')
            return boundary.host._run_batches(self.case.db, self.case.doc, member=self.case.member,
                clock=lambda: fixture.NOW, post=post, current=args[-1])
        self.transport.side_effect = partial
        self.assertEqual(self.prepared.send()['status'], 'unknown')
        other = boundary.PreparedMemberPush(self.case.repo, self.case.repo / 'runtime', self.attempt,
            self.path, self.case.doc, '6' * 64, self.current)
        self.assertEqual(other.reconcile()['status'], 'unknown')
        self.assertEqual(other.send()['status'], 'unknown')
        self.assertEqual(len(self.case.tokens), 1)

    def test_other_batch_or_delivery_blocks_new_attempt(self):
        self.deliver(None, None, self.case.doc, None, lambda: None)
        self.assertEqual(self.prepared.send()['status'], 'unknown')
        self.transport.assert_not_called()

    def test_shared_go_reuses_only_inspection_and_keeps_host_prior_cas(self):
        self.assertEqual(self.prepared.reconcile()['status'], 'pending')
        self.assertEqual(self.factory.call_count, 1)
        # An independently completed batch races after preparation. The host
        # fresh prior check must stop this prepared object without new POSTs.
        self.deliver(None, None, self.case.doc, None, lambda: None)
        before = len(self.case.tokens)
        self.assertEqual(self.prepared.send()['status'], 'unknown')
        self.assertEqual(len(self.case.tokens), before)
        self.assertEqual(self.factory.call_count, 1)

    def test_gate_changed_after_read_only_inspection_is_freshly_suppressed(self):
        self.assertEqual(self.prepared.reconcile()['status'], 'pending')
        self.case.db.query("UPDATE new_a_push_gate SET phase='off'")
        self.assertEqual(self.prepared.send()['status'], 'disabled')
        self.assertFalse(self.case.tokens)

    def test_later_unknown_inspection_invalidates_an_earlier_pending_result(self):
        self.assertEqual(self.prepared.reconcile()['status'], 'pending')
        self.factory.side_effect = TimeoutError('later state read unavailable')
        self.assertEqual(self.prepared.reconcile()['status'], 'unknown')
        self.assertEqual(self.prepared.send()['status'], 'unknown')
        self.transport.assert_not_called()
        self.assertFalse(list(self.attempt.glob('member-push-*')))


class CommonResearchTests(unittest.TestCase):
    def setUp(self):
        self.source = fixture.READY
        self.run = {'source_sha256': '1' * 64}
        self.snapshot = {'payload_sha256': '2' * 64}
        self.proof = {'schema': boundary.fundamentals.SCHEMA, 'date': fixture.DAY, 'status': 'READY',
            'ready': True, 'required': 7, 'verified': 7, 'publication_verified': 7,
            'owner_source': self.source, 'member_projection_sha256': fixture.PROJECTION}
        self.readiness = self.enterContext(patch.object(boundary.fundamentals, 'notification_readiness', return_value=self.proof))

    def verify(self, preview=None, error=None):
        return boundary._research(Path('.'), fixture.DAY, self.run, self.snapshot, {}, self.source,
            fixture.PROJECTION, preview, error, required=7)

    def test_independent_ready_allows_discord_only_preparation_failure(self):
        self.assertEqual(self.verify(error={'code': 'discord-api-unavailable'}), self.proof)
        self.readiness.assert_called_once()

    def test_no_preview_and_no_explicit_failure_is_rejected(self):
        with self.assertRaises(ValueError):
            self.verify()

    def test_common_unfinished_analysis_stops_both_even_when_discord_failed(self):
        self.readiness.return_value = {**self.proof, 'ready': False, 'status': 'WAITING_FOR_FUNDAMENTALS'}
        with self.assertRaises(ValueError):
            self.verify(error='discord-unavailable')

    def test_successful_preview_must_match_the_independent_current_proof(self):
        preview = {'date': fixture.DAY, 'dry_run': True, 'pending_discord_messages': 1,
            'snapshot_sha256': '2' * 64, 'source_sha256': '1' * 64, 'fundamental_readiness': self.proof}
        self.assertEqual(self.verify(preview), self.proof)
        for changed in ({'pending_discord_messages': True}, {'dry_run': False},
                        {'fundamental_readiness': {**self.proof, 'publication_verified': 6}}):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                self.verify({**preview, **changed})


class OrdinaryBoundaryTests(unittest.TestCase):
    def setUp(self):
        case = fixture.MemberPushHostTest()
        case.setUp()
        self.addCleanup(case.doCleanups)
        self.case = case
        self.progress_path = case.handoff()
        # The reused legacy fixture creates its post-COMPLETE reservation.
        # This fixture models the earlier, genuinely unreserved boundary.
        (self.progress_path.parent / 'member-push-dispatch.json').unlink()
        self.runtime = self.progress_path.parent.parent
        self.path = self.progress_path.parent / 'notification-boundary.json'
        self.progress = read(self.progress_path)
        self.progress.update(ok=False, stage='notification', businessDay=True, pid=1234)
        self.progress.pop('completedAt')
        self.snapshot = {'as_of': fixture.DAY, 'strategy': 'A_BASE', 'observation_kind': 'LIVE_OBSERVATION', 'events': []}
        self.snapshot['payload_sha256'] = digest(self.snapshot)
        self.snapshot_path = case.root / 'snapshot.json'
        atomic_write(self.snapshot_path, self.snapshot)
        self.progress['new_a']['snapshot_sha256'] = self.snapshot['payload_sha256']
        self.run = {'strategy': 'A_BASE', 'entry': 'new-a-verified-daily-v1', 'detection_executed': True,
            'dry_run': False, 'latest_session': fixture.DAY, 'source_version': fixture.READY['source_version'],
            'snapshot_file': str(self.snapshot_path), 'snapshot_sha256': self.snapshot['payload_sha256'], 'source_sha256': '1' * 64}
        atomic_write(case.root / 'latest-run.json', self.run)
        atomic_write(case.root / 'latest-publication.json', {'snapshot_sha256': self.snapshot['payload_sha256']})
        self.proof = {'schema': boundary.fundamentals.SCHEMA, 'date': fixture.DAY, 'status': 'READY',
            'ready': True, 'required': 0, 'verified': 0, 'publication_verified': 0,
            'owner_source': fixture.READY, 'member_projection_sha256': fixture.PROJECTION}
        self.progress['notificationPreview'] = {'date': fixture.DAY, 'dry_run': True, 'pending_discord_messages': 1,
            'snapshot_sha256': self.snapshot['payload_sha256'], 'source_sha256': '1' * 64, 'fundamental_readiness': self.proof}
        invoked = {'identity': 'CLOUD_RUNNER_INVOKED_V1', 'startedAt': self.progress['startedAt'],
            'pid': 1234, 'date': fixture.DAY, 'ok': False}
        atomic_write(self.progress_path.parent / 'invoked.json', invoked)
        self.enterContext(patch.object(boundary, '__file__', str(case.repo / 'weak_early_beta/new_a/member_push_boundary.py')))
        self.enterContext(patch.object(boundary, '_clock', return_value=fixture.NOW))
        self.readiness = self.enterContext(patch.object(boundary.fundamentals, 'notification_readiness', return_value=self.proof))
        self.live = self.enterContext(patch.object(boundary.late_notifications, 'verify_late_release', return_value={
            'source_commit': fixture.RELEASE['source_commit'], 'worker_version_id': fixture.RELEASE['version_id']}))
        started_ms = int(datetime.fromisoformat(self.progress['startedAt'].replace('Z', '+00:00')).timestamp() * 10_000_000)
        self.pid = self.enterContext(patch('weak_early_beta.new_a.delayed_recovery.process_identity',
            return_value={'alive': True, 'created_filetime': started_ms + 116444736000000000 - 10000000}))
        self.save()

    def save(self):
        atomic_write(self.progress_path, self.progress)
        atomic_write(self.runtime / 'daily-latest.json', self.progress)
        self.boundary = {'schema': boundary.DAILY, 'date': fixture.DAY, 'started_at': self.progress['startedAt'],
            'source_commit': fixture.RELEASE['source_commit'], 'runtime': str(self.runtime),
            'run_directory': str(self.progress_path.parent), 'runner_pid': 1234,
            'invoked_sha256': file_sha(self.progress_path.parent / 'invoked.json'),
            'lock_sha256': file_sha(self.runtime / 'daily.lock'), 'progress_sha256': file_sha(self.progress_path),
            'result': self.progress}
        atomic_write(self.path, self.boundary)

    def prepare(self):
        return boundary.prepare_daily_push(self.case.repo, self.path)

    def test_actual_running_record_is_accepted_without_fabricating_complete(self):
        prepared = self.prepare()
        prepared.current()
        self.assertFalse(read(self.progress_path)['ok'])
        self.assertNotIn('completedAt', read(self.progress_path))
        self.assertFalse(list(self.path.parent.glob('member-push-claimed*')))

    def test_actual_web_journals_and_final_runner_receipt_coexist_without_second_claim(self):
        prepared = self.prepare()
        state = SimpleNamespace(query=self.case.db.query, close=lambda: None)
        def deliver(repo, runtime, doc, snapshot, current):
            return boundary.host._run_batches(self.case.db, doc, member=self.case.member,
                clock=lambda: fixture.NOW, post=self.case.send, current=current)
        with patch.object(boundary, '_state', return_value=state), \
             patch.object(boundary.host, '_deliver', side_effect=deliver) as send:
            self.assertEqual(prepared.reconcile()['status'], 'pending')
            self.assertEqual(prepared.send()['status'], 'complete')
            owned = {p: p.read_bytes() for p in self.path.parent.glob('member-push-*.json')}
            self.assertEqual(len(owned), 3)
            final = {**self.progress, 'ok': True, 'completedAt': fixture.NOW.isoformat(),
                     'notificationDispatch': {'web_push': {'status': 'complete'}}}
            atomic_write(self.progress_path, final)
            atomic_write(self.runtime / 'daily-latest.json', final)
            self.assertTrue(read(self.progress_path)['ok'])
            with self.assertRaises(boundary.CommonBoundaryInvalid):
                self.prepare()
            self.assertEqual(owned, {p: p.read_bytes() for p in owned})
            send.assert_called_once()

    def test_discord_only_preparation_failure_keeps_independent_web_prepare(self):
        self.progress.pop('notificationPreview')
        self.progress['notificationPreparationError'] = {'code': 'discord-preview-unavailable'}
        self.save()
        self.prepare().current()
        self.readiness.assert_called_once()

    def test_shared_progress_publication_plan_and_owner_cannot_change(self):
        prepared = self.prepare()
        for path in (self.progress_path, self.runtime / 'daily-latest.json', self.runtime / 'daily.lock',
                     self.progress_path.parent / 'invoked.json', self.case.root / boundary.host._PLAN,
                     self.case.root / 'latest-member-publication.json', self.snapshot_path):
            raw = path.read_bytes()
            path.write_text('{}', encoding='utf-8')
            with self.subTest(path=path.name), self.assertRaises(boundary.CommonBoundaryInvalid):
                prepared.current()
            path.write_bytes(raw)
        self.pid.return_value['alive'] = False
        with self.assertRaises(boundary.CommonBoundaryInvalid):
            prepared.current()

    def test_common_unfinished_stale_replay_and_changed_release_are_rejected(self):
        for kind in ('research', 'replay', 'release', 'finished', 'delayed'):
            with self.subTest(kind=kind):
                original = read(self.progress_path)
                if kind == 'research':
                    self.readiness.return_value = {**self.proof, 'ready': False}
                elif kind == 'replay':
                    self.progress['memberPublication']['same_generation_replay'] = True
                elif kind == 'release':
                    self.live.return_value['source_commit'] = '0' * 40
                elif kind == 'finished':
                    self.progress['ok'] = True
                else:
                    self.progress['delayedClaim'] = None
                self.save()
                with self.assertRaises(boundary.CommonBoundaryInvalid):
                    self.prepare()
                self.progress = original
                self.readiness.return_value = self.proof
                self.live.return_value = {'source_commit': fixture.RELEASE['source_commit'], 'worker_version_id': fixture.RELEASE['version_id']}
                atomic_write(self.case.root / 'latest-member-publication.json', self.progress['memberPublication'])
                self.save()


class RetainedBoundaryTests(unittest.TestCase):
    def test_original_unpublished_boundary_needs_no_discord_complete_receipt(self):
        from tests import test_new_a_member_push_recovery as retained_fixture
        case = retained_fixture.RecoveryPushTests()
        case.setUp()
        self.addCleanup(case.doCleanups)

        def publish(name, receipt):
            atomic_write(case.root / name, receipt)
            return receipt

        options = {}
        if 'prepare_push' in inspect.signature(boundary.unpublished.continue_delivery).parameters:
            disabled = SimpleNamespace(reconcile=lambda: {'status': 'disabled', 'common_ready': True, 'receipt': {}},
                send=lambda: self.fail('disabled fixture cannot send'))
            options['prepare_push'] = lambda *a, **kw: disabled
        with patch.object(boundary.recovery, 'after_continuation', return_value=None):
            result = boundary.unpublished.continue_delivery(case.value, object(), object(), notify=case.notify,
                publish_owner=lambda **_: publish('latest-publication.json', case.owner),
                publish_member=lambda: publish('latest-member-publication.json', case.member), **options)
        attempt = next(case.work.glob('delivery/*/result.json')).parent
        checkpoint = {k: v for k, v in result.items() if k not in ('completedAt', 'ok', 'notifications', 'notificationReconciliation')}
        checkpoint.update(identity=boundary.RETAINED, status='READY_TO_NOTIFY', boundaryAt=result['startedAt'])
        path = attempt / 'notification-boundary.json'
        atomic_write(path, checkpoint)
        with patch.object(boundary.fundamentals, 'notification_readiness', return_value=case.proof):
            prepared = boundary.prepare_member_push(case.value, object(), object(), attempt, checkpoint,
                still_owned=lambda: None, current_boundary=lambda: path)
        self.assertEqual(prepared.document, case.plan)
        self.assertNotIn('completedAt', read(path))
        self.assertFalse(list(attempt.glob('member-push-*')))
        path.write_text('{}', encoding='utf-8')
        with self.assertRaises(boundary.CommonBoundaryInvalid):
            prepared.current()


class RunningOriginTests(unittest.TestCase):
    def test_running_retry_uses_real_detection_archive_and_never_a_complete_record(self):
        from tests import test_new_a_member_push_origin as original_fixture
        case = original_fixture.MemberPushOriginTests()
        case.setUp()
        self.addCleanup(case.doCleanups)
        progress = {k: v for k, v in case.terminal.items() if k != 'completedAt'}
        progress['ok'] = False
        boundary._running_resume(case.runtime, progress)
        self.assertFalse(progress['ok'])
        self.assertNotIn('completedAt', progress)
        for changed in ({'systemLogEvents': ['detected']}, {'systemLogErrors': 'error'},
                        {'memberPublication': {}}, {'notificationPreview': {}},
                        {'fundamental': {'imported': 1, 'posted': 0}}):
            with self.subTest(changed=changed):
                case.write_prior({**case.prior, **changed})
                with self.assertRaises(ValueError):
                    boundary._running_resume(case.runtime, progress)


if __name__ == '__main__':
    unittest.main()
