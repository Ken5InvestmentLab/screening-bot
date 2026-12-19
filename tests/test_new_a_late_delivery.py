"""Actual notification/CLI entry and SQLite outbox; synthetic Discord only."""
import json
from datetime import datetime as ActualDateTime, timedelta
from unittest import TestCase
from unittest.mock import patch
from tests import test_new_a_connection as fixtures
from weak_early_beta.new_a import cli,notifications
from weak_early_beta.new_a.files import read


class LateDelivery(TestCase):
    def setUp(self):
        self.b=fixtures.BatchedDiscord(methodName='runTest')
        self.b.setUp()
        self.addCleanup(self.b.doCleanups)
        def context(root,*,date,run,snapshot,publication):
            return {'mode':'LATE_PUBLISHED_DAY','target_date':date,
                'snapshot_sha256':snapshot['payload_sha256'],
                'delivery_started_at':'2026-06-02T00:00:00+00:00'}
        self.context=self.enterContext(patch('weak_early_beta.new_a.late_notifications.late_context',side_effect=context))
        self.live=self.enterContext(patch('weak_early_beta.new_a.late_notifications.verify_late_release'))
        original=self.b.call
        self.b.call=lambda **kw:original(late=True,**kw)

    def test_one_batch_and_idempotent_repeat(self):
        self.b.test_eight_symbols_and_summary_in_one_post_then_no_pending()
        self.assertIn('遅延配信',self.b.posts[0][0]['embeds'][0]['title'])
        self.assertTrue(self.context.called)

    def test_lost_response_requires_exact_get_without_repost(self):
        self.b.test_lost_result_reconciles_only_exact_webhook_message_with_get()

    def test_competing_delivery_claims_only_once(self):
        self.b.test_concurrent_claim_allows_one_post()

    def test_cli_late_mode_keeps_default_date_gate(self):
        b=self.b;b.events(4)
        with patch.object(cli,'private_root',return_value=b.root),patch.object(cli,'require_activation'),patch(
                'weak_early_beta.new_a.operational_admission.action_context'),patch(
                'weak_early_beta.new_a.late_notifications.verify_late_release') as live:
            with self.assertRaisesRegex(ValueError,'same actual JST day'):
                cli.main(['notify','--date',b.day,'--report-url',b.report])
            live.assert_not_called()
            result=cli.main(['notify','--date',b.day,'--late','--report-url',b.report])
            self.assertEqual(result['external_sends'],1)
            live.assert_called_with(b.root)
            self.assertEqual(cli.main(['notify','--date',b.day,'--late','--report-url',b.report])['external_sends'],0)
        self.assertEqual(b.post.call_count,1)

    def test_late_notice_retains_frozen_next_session_exits(self):
        b=self.b;b.events(4);b.prepare_next_session(symbols=())
        exits={'session':'2026-06-03','symbols':['9733'],'snapshot_sha256':b.snapshot['payload_sha256']}
        with patch.object(notifications,'_summary_details',return_value={'next_session_exits':exits}) as build:
            self.assertEqual(b.call(dry_run=True)['pending_discord_messages'],1)
            build.assert_called_once()
        with patch.object(notifications,'_summary_details',side_effect=AssertionError('staged summary must stay frozen')):
            self.assertEqual(b.call()['external_sends'],1)
        embed=b.posts[0][0]['embeds'][0]
        field=next(f for f in embed['fields'] if '仮想保有終了予定' in f['name'])
        self.assertIn('2026-06-03',field['name']);self.assertIn('9733',field['value'])
        self.assertIn('遅延配信',embed['title'])

    def test_invalid_origin_or_unpublished_research_never_posts(self):
        b=self.b;b.events(4)
        with patch('weak_early_beta.new_a.late_notifications.late_context',side_effect=ValueError('origin changed')):
            with self.assertRaisesRegex(ValueError,'origin changed'):b.call()
        self.assertFalse((b.root/'notification-outbox.sqlite').exists());b.post.assert_not_called()
        with patch.object(notifications,'notification_readiness',return_value={'ready':False,'status':'WAITING_FOR_FUNDAMENTALS'}):
            self.assertEqual(b.call()['status'],'WAITING_FOR_FUNDAMENTALS')
        self.assertFalse((b.root/'notification-outbox.sqlite').exists());b.post.assert_not_called()

    def test_actual_clock_crosses_midnight_during_readiness(self):
        b=self.b;b.events(4)
        same=ActualDateTime.fromisoformat(b.day+'T23:59:59+09:00')
        times=iter([same,same+timedelta(seconds=2)])
        class Clock(ActualDateTime):
            @classmethod
            def now(cls,tz=None):return next(times).astimezone(tz)
        with patch.object(notifications.datetime,'datetime',Clock):
            result=notifications.notify_day(b.root,date=b.day,dry_run=False,report_url=b.report,allow_late=True)
        self.assertEqual(result['external_sends'],1)
        self.assertIn('遅延配信',b.posts[0][0]['embeds'][0]['title'])
        self.live.assert_called_once_with(b.root)
        self.context.assert_called_once()
