"""Real journals, simultaneous transport invocations, and safe partial recovery."""
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, current_thread, main_thread
import json
import unittest
from unittest.mock import patch

from weak_early_beta.new_a.files import atomic_write, file_sha
from weak_early_beta.new_a.delivery_notifications import deliver_parallel


class Adapter:
    def __init__(self, status="pending", send=None):
        self.status, self.action, self.calls = status, send, []

    def reconcile(self):
        self.calls.append("reconcile")
        return {"status": self.status, "common_ready": True, "receipt": {"verified": self.status}}

    def send(self):
        self.calls.append("send")
        if self.action:
            self.action()
        self.status = "complete"
        return {"status": "complete", "common_ready": True, "receipt": {"confirmed": True}}


class ParallelNotificationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.boundary = self.root / "notification-boundary.json"
        atomic_write(self.boundary, {"identity": "synthetic-real-boundary"})
        self.sha = file_sha(self.boundary)

    def run_pair(self, first, second):
        return deliver_parallel(self.root, self.boundary, self.sha,
                                {"discord": first, "web_push": second},
                                current_boundary=lambda: self.boundary)

    def test_both_transports_overlap_and_each_actual_start_is_preserved(self):
        first, second = Event(), Event()
        def action(own, peer):
            own.set()
            if not peer.wait(2):
                raise AssertionError("peer was run sequentially")
        a = Adapter(send=lambda: action(first, second))
        b = Adapter(send=lambda: action(second, first))
        result = self.run_pair(a, b)
        self.assertTrue(result["ok"])
        self.assertIsNotNone(result["go_at"])
        self.assertGreaterEqual(result["start_spread_ms"], 0)
        self.assertEqual(a.calls, ["reconcile", "send"])
        self.assertEqual(b.calls, ["reconcile", "send"])
        self.assertEqual(len(list(self.root.glob("notifications/*/*/attempt.json"))), 2)
        self.assertEqual(len(list(self.root.glob("notifications/*/*/result.json"))), 2)
        self.assertEqual(file_sha(self.boundary), self.sha)

    def test_one_failure_does_not_cancel_the_other_or_leak_provider_error(self):
        def fail():
            raise RuntimeError("secret endpoint token must never enter the journal")
        a, b = Adapter(send=fail), Adapter()
        result = self.run_pair(a, b)
        self.assertFalse(result["ok"])
        self.assertEqual(result["channels"]["discord"]["status"], "unknown")
        self.assertEqual(result["channels"]["web_push"]["status"], "complete")
        all_text = "".join(p.read_text(encoding="utf-8") for p in self.root.rglob("*.json"))
        self.assertNotIn("secret endpoint", all_text)

    def test_unknown_side_is_never_resent_but_pending_peer_can_finish(self):
        a, b = Adapter("unknown"), Adapter()
        result = self.run_pair(a, b)
        self.assertFalse(result["ok"])
        self.assertEqual(a.calls, ["reconcile"])
        self.assertEqual(b.calls, ["reconcile", "send"])

    def test_resume_only_calls_the_still_unsent_side(self):
        a, b = Adapter("complete"), Adapter()
        first = self.run_pair(a, b)
        second = self.run_pair(a, b)
        self.assertTrue(first["ok"] and second["ok"])
        self.assertEqual(a.calls, ["reconcile", "reconcile"])
        self.assertEqual(b.calls, ["reconcile", "send", "reconcile"])
        self.assertIsNone(second["go_at"])

    def test_common_invalid_blocks_both_even_when_peer_is_pending(self):
        class Bad(Adapter):
            def reconcile(self):
                return {"status": "unknown", "common_ready": False, "receipt": {}}
        a, b = Adapter(), Bad()
        with self.assertRaisesRegex(ValueError, "COMMON_BOUNDARY_INVALID"):
            self.run_pair(a, b)
        self.assertNotIn("send", a.calls + b.calls)

    def test_common_invalid_exception_code_blocks_both(self):
        class Invalid(ValueError):
            code = "NOTICE_COMMON_BOUNDARY_INVALID"
        class Bad(Adapter):
            def reconcile(self):
                raise Invalid("private details")
        a, b = Adapter(), Bad()
        with self.assertRaisesRegex(ValueError, "COMMON_BOUNDARY_INVALID"):
            self.run_pair(a, b)
        self.assertNotIn("send", a.calls + b.calls)

    def test_disabled_transport_is_explicit_and_not_forced_on(self):
        a, b = Adapter(), Adapter("disabled")
        result = self.run_pair(a, b)
        self.assertTrue(result["ok"])
        self.assertEqual(result["channels"]["web_push"]["status"], "disabled")
        self.assertEqual(b.calls, ["reconcile"])

    def test_changed_boundary_blocks_every_transport_before_prepare(self):
        a, b = Adapter(), Adapter()
        atomic_write(self.boundary, {"changed": True})
        with self.assertRaisesRegex(ValueError, "boundary changed"):
            self.run_pair(a, b)
        self.assertEqual(a.calls + b.calls, [])

    def test_invalid_adapter_receipt_never_authorizes_a_send(self):
        class Bad(Adapter):
            def reconcile(self):
                return {"status": "pending", "receipt": {}}
        a, b = Adapter(), Bad()
        with self.assertRaisesRegex(ValueError, "COMMON_BOUNDARY_INVALID"):
            self.run_pair(a, b)
        self.assertNotIn("send", a.calls + b.calls)

    def test_missing_go_journal_never_deadlocks_or_starts_a_transport(self):
        from weak_early_beta.new_a import delivery_notifications as module
        original = module._save
        def save(path, data):
            if Path(path).name == "go.json":
                raise OSError("isolated disk failure")
            original(path, data)
        a, b = Adapter(), Adapter()
        with patch.object(module, "_save", side_effect=save):
            with self.assertRaises(OSError):
                self.run_pair(a, b)
        self.assertNotIn("send", a.calls + b.calls)

    def test_common_remote_read_finishes_once_on_owner_thread_before_both_sends(self):
        reads = []
        def before():
            self.assertIs(current_thread(), main_thread())
            reads.append("fresh generation")
            return {"path": "synthetic-primary-readback", "sha256": "a" * 64}
        def send():
            self.assertEqual(reads, ["fresh generation"])
        a, b = Adapter(send=send), Adapter(send=send)
        result = deliver_parallel(self.root, self.boundary, self.sha,
                                  {"discord": a, "web_push": b},
                                  current_boundary=lambda: self.boundary, before_go=before)
        self.assertTrue(result["ok"])
        self.assertEqual(reads, ["fresh generation"])
        self.assertEqual(result["common_readback"]["sha256"], "a" * 64)


if __name__ == "__main__":
    unittest.main()
