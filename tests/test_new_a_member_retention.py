"""Synthetic SQLite only. No credentials, production data or external calls."""
from contextlib import ExitStack
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest
from unittest.mock import patch

from weak_early_beta.new_a import member_retention as rt, member_reference_publication as ref
from weak_early_beta.new_a.member_publisher import _FUNDAMENTAL_FIELDS, _PRESETS, _identity
from weak_early_beta.new_a import publisher

GATE = Path(publisher.__file__).resolve().parents[2] / "weak-early-beta-gate"
DDL = GATE / "member-live-migrations" / "0001_history.sql"


def source(n, day=None):
    return {"status": "READY", "dataset_id": "a-" + f"{n:020x}", "revision": n,
            "as_of": day or f"2024-07-{n:02}", "source_version": f"{n:064x}"}


def core(s, extra=False):
    day = s["as_of"]
    report = ref.encode({"date": day, "symbol": "1234", "company_name": "確認・'  株",
                         "analysis_cutoff": day+"T15:00:00+09:00",
                         "fields": [{"label": key, "text": "対象"} for key in _FUNDAMENTAL_FIELDS]})
    pin = ref.describe(report)["sha256"]
    history = {"date": day, "symbol": "1234", "state": "TRIGGERED", "fundamental_sha256": pin}
    if extra:
        history["discord_id"] = "synthetic"
    slots = [("analytics", 0, [{"preset": p, "from": day, "through": day, "resolved": False,
                                "metrics": None} for p in _PRESETS]),
             ("history", 0, [history]), ("history", 1, [])]
    slots += [("chart", i, [{"date": day, "equity_yen": 1000000, "holding_count": 0}]) for i in range(3)]
    parts, descriptors = [], []
    for kind, idx, data in slots:
        text = ref.encode({"kind": kind, "index": idx, "rows": data})
        parts.append((kind, idx, text))
        descriptors.append({"kind": kind, "index": idx, "rows": len(data), **ref.describe(text)})
    manifest = ref.encode({"schema": "NEW_A_SHARED_READONLY_VIEW_V3",
                           "audience": "AUTHENTICATED_TIERED_DISCORD_VIEW",
                           "basis": "SHARED_SIMULATION_DEFAULTS_NOT_OWNER_SETTINGS", "source": s,
                           "history_layout": {"premium_pages": 1, "completed_pages": 0},
                           "fundamental_reports": 1, "parts": descriptors})
    return manifest, parts, (pin, report)


def reference(s, mask, private=False):
    data = {item: "<p>確認</p>" for item in ref.VARIANTS}
    data.update({item: "[]" for item in ref.DATA_VARIANTS})
    data["data.analytics"] = '[{"session":"synthetic"},{},{}]' if private else "[{},{},{}]"
    for prefix in ["history.", *(f"history.closed.{preset}." for preset in _PRESETS)]:
        data[prefix+"1"] = '{"page":1,"rows":[]}'
        data[prefix+"index"] = '{"names":[],"rows":[]}'
    return ref.validated_display({"source": s, "filter": mask, "variants": data}, s)


class Synthetic:
    binding, external, require_primary = "CLOUD_MEMBER_DB", True, True

    def __init__(self, root):
        self.repo = root
        self.lock = threading.Lock()
        self.db = sqlite3.connect(":memory:", isolation_level=None, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        for file in (GATE / "member-migrations" / "0001_new_a_member_storage.sql",
                     GATE / "member-migrations" / "0005_new_a_member_fundamental_reports.sql", DDL):
            self.db.executescript(file.read_text(encoding="utf8"))
        self.writes, self.failure, self.prewrite, self.read = [], "", None, set()

    def query(self, sql, args=()):
        assert publisher.is_read_only_select(sql)
        with self.lock:
            if " LIMIT " in sql:
                self.read.add(args[0])
            return [dict(row) for row in self.db.execute(sql, args)]

    def batch(self, statements):
        if all(publisher.is_read_only_select(s) for s, _ in statements):
            if self.failure == "lost_readback" and self.writes:
                raise TimeoutError()
            return [self.query(s, v) for s, v in statements]
        self.writes.append(statements)
        if self.prewrite:
            self.prewrite()
        if self.failure == "before":
            raise TimeoutError()
        self.db.execute("BEGIN")
        try:
            for i, (sql, args) in enumerate(statements):
                assert publisher._import_statement_allowed(sql) and len(args) < 100
                assert sql.count("?") == len(args)
                assert len(sql.encode()) + sum(len(publisher.literal(x).encode()) for x in args) < 90_000
                self.db.execute(sql, args)
                if self.failure == "partial" and i == 2:
                    raise TimeoutError()
                if self.failure == "post_guard" and i == 3:
                    self.db.execute("UPDATE private_projection_clock SET epoch=epoch+1")
            self.db.execute("COMMIT")
        except Exception:
            self.db.execute("ROLLBACK")
            raise
        if self.failure in ("lost", "lost_readback"):
            raise TimeoutError()
        return [[] for _ in statements]

    def activate(self, s):
        self.db.execute("""INSERT INTO private_projection_ready(singleton,identity,digest)
            SELECT 1,identity,digest FROM private_projection_manifest WHERE identity=?
            ON CONFLICT(singleton) DO UPDATE SET identity=excluded.identity,digest=excluded.digest""",
                        (_identity(s),))

    def family(self, s, *, published=True, legacy=False, extra=False, private=False):
        key = _identity(s)
        manifest, parts, report = core(s, extra)
        self.db.execute("INSERT INTO private_projection_manifest VALUES(?,?,?)",
                        (key, ref.describe(manifest)["sha256"], manifest))
        self.db.executemany("INSERT INTO private_projection_part VALUES(?,?,?,?)",
                            [(key, *part) for part in parts])
        self.db.execute("INSERT INTO private_projection_fundamental VALUES(?,?,?)", (key, *report))
        for mask in range(4):
            ident = ref.reference_identity(s, mask)
            manifest, chunks = reference(s, mask, private)
            pin = ref.describe(manifest)["sha256"]
            self.db.execute("INSERT INTO private_projection_manifest VALUES(?,?,?)", (ident, pin, manifest))
            self.db.executemany("INSERT INTO private_projection_part VALUES(?,?,?,?)",
                                [(ident, "analytics", idx, text) for idx, text in enumerate(chunks)])
            self.db.execute("INSERT INTO private_projection_part VALUES(?,?,?,?)",
                            (ident, "analytics", 10000, ref.encode({"digest": pin})))
        if legacy:
            self.db.execute("INSERT INTO private_projection_manifest VALUES(?,?,?)",
                            (key+"\nNEW_A_MEMBER_REFERENCE_V11", "f"*64, "{}"))
        if published:
            self.activate(s)

    def populate(self, count=4):
        for i in range(1, count+1):
            self.family(source(i))

    def state(self):
        return tuple(tuple(tuple(r) for r in self.db.execute(f"SELECT * FROM private_projection_{table} ORDER BY rowid"))
                     for table in ("manifest", "part", "fundamental", "ready", "published", "clock"))


class RetentionTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.root = Path(self.stack.enter_context(tempfile.TemporaryDirectory())).resolve()
        self.store = Synthetic(self.root)
        self.stack.callback(self.store.db.close)
        self.config = self.root / "wrangler.jsonc"
        self.write_config()
        for obj, key, value in ((publisher, "WranglerD1", Synthetic),
                                (publisher, "_MEMBER_DATABASE_ID", rt._LIVE_ID),
                                (publisher, "_canonical_member_config", lambda repo, binding: self.config),
                                (rt, "_ROOT", self.root)):
            self.stack.enter_context(patch.object(obj, key, value))

    def write_config(self, name=rt._LIVE_NAME, ident=rt._LIVE_ID):
        self.config.write_text(json.dumps({"d1_databases": [{"binding": "CLOUD_MEMBER_DB", "remote": False,
                                                           "database_name": name, "database_id": ident}]}),
                               encoding="utf8")

    def run_retention(self, n=12, **kw):
        return rt.retain_member_history(self.store, self.root, source(n), lambda: source(n), **kw)

    def test_three_complete_days_kept_and_five_archives_verified(self):
        self.store.populate()
        before = self.store.state()
        result = self.run_retention()
        self.assertEqual((result["generations"], result["projections"], result["reconciled"]), (1, 5, 0))
        self.assertEqual(result["days"], ["2024-07-01"])
        self.assertEqual(len(self.store.writes), 1)
        self.assertEqual(len(self.store.writes[0]), 5)
        archives = list(self.root.glob("*.naarc"))
        self.assertEqual(len(archives), 5)
        self.assertEqual(len(self.store.read), 5)
        for path in archives:
            m, parts, reports = rt.member_archive.load_projection(path)
            key = m["identity"]
            self.assertTrue(key.startswith(_identity(source(1))))
            self.assertIn(tuple(m[k] for k in ("identity", "digest", "json")), before[0])
            self.assertEqual([tuple(r[k] for k in ("identity", "kind", "idx", "json")) for r in parts],
                             sorted(t for t in before[1] if t[0] == key))
            self.assertEqual([tuple(r[k] for k in ("identity", "sha256", "json")) for r in reports],
                             sorted(t for t in before[2] if t[0] == key))
        after = self.store.state()
        self.assertEqual(before[3:5], after[3:5])
        self.assertEqual(after[-1][0][1], before[-1][0][1]+1)
        self.assertEqual([len(tbl) for tbl in after[:3]], [15, 3*len(before[1])//4, 3])
        self.assertEqual(self.run_retention()["generations"], 0)
        self.assertEqual(len(self.store.writes), 1)

    def test_nonpublished_missing_marker_unknown_legacy_future_and_protected(self):
        self.store.family(source(1), published=False)
        self.store.family(source(2))
        self.store.db.execute("DELETE FROM private_projection_part WHERE identity=? AND idx=10000",
                              (ref.reference_identity(source(2), 3),))
        self.store.family(source(3), legacy=True)
        self.store.family(source(4))
        self.store.db.execute("INSERT INTO private_projection_manifest VALUES(?,?,?)",
                              (_identity(source(4))+"\nunknown", "a"*64, "{}"))
        for i in range(5, 10):
            self.store.family(source(i))
        self.store.family(source(11, "2099-01-01"))
        self.store.activate(source(9))
        self.assertEqual(self.run_retention(protected=[source(5)])["days"], ["2024-07-06"])
        self.assertTrue(all(k.startswith(_identity(source(6))) for k in self.store.read))

    def test_partial_days_do_not_count_as_three_calendar_dates(self):
        self.store.populate(3)
        self.store.family(source(4, "2024-07-03"))
        self.store.family(source(5), published=False)
        self.store.family(source(6), published=False)
        before = self.store.state()
        self.assertEqual(self.run_retention()["days"], [])
        self.assertEqual(before, self.store.state())
        self.assertEqual(self.store.read, set())

    def test_empty_and_staged_only(self):
        self.assertEqual(self.run_retention()["status"], "retained")
        self.store.family(source(1), published=False)
        self.assertEqual(self.run_retention()["status"], "retained")
        self.assertFalse(self.store.writes)

    def test_missing_trigger_refuses_operation(self):
        self.store.populate()
        self.store.db.execute("DROP TRIGGER retention_part_update")
        with self.assertRaisesRegex(ValueError, "trigger"):
            self.run_retention()
        self.assertFalse(self.store.writes)

    def test_old_store_state_store_replica_and_wrong_config_refused(self):
        for binding in ("CLOUD_DB", "CLOUD_MEMBER_STATE_DB", "other"):
            with patch.object(self.store, "binding", binding), self.assertRaises(ValueError):
                self.run_retention()
        with patch.object(self.store, "require_primary", False), self.assertRaises(ValueError):
            self.run_retention()
        with patch.object(publisher, "_MEMBER_DATABASE_ID", "old"), self.assertRaises(ValueError):
            self.run_retention()
        for name, ident in (("tentei-cloud-member-view", rt._LIVE_ID), (rt._LIVE_NAME, "old")):
            self.write_config(name, ident)
            with self.assertRaises(ValueError):
                self.run_retention()
        self.assertFalse(self.store.writes)

    def test_lost_response_reconciled_without_resubmission(self):
        self.store.populate()
        self.store.failure = "lost"
        self.assertEqual(self.run_retention()["reconciled"], 1)
        self.assertEqual(len(self.store.writes), 1)

    def test_unknown_write_never_retried(self):
        self.store.populate()
        self.store.failure = "lost_readback"
        with self.assertRaisesRegex(RuntimeError, "reconcile_before_retry"):
            self.run_retention()
        self.assertEqual(len(self.store.writes), 1)

    def test_batch_rollback_on_guard_and_transport_failures(self):
        self.store.populate()
        before = self.store.state()
        for failure in ("partial", "before", "post_guard"):
            self.store.failure = failure
            with self.subTest(failure=failure), self.assertRaises(RuntimeError):
                self.run_retention()
            self.assertEqual(self.store.state(), before)
        self.assertEqual(len(self.store.writes), 3)

    def test_same_size_replacement_between_read_and_batch(self):
        self.store.populate()
        def edit():
            self.store.db.execute("""INSERT OR REPLACE INTO private_projection_fundamental
                SELECT identity,sha256,replace(json,'対象','変更') FROM private_projection_fundamental
                WHERE identity=?""", (_identity(source(1)),))
        self.store.prewrite = edit
        before = self.store.state()
        with self.assertRaises(RuntimeError):
            self.run_retention()
        after = self.store.state()
        self.assertEqual(before[:2], after[:2])
        self.assertEqual(len(after[2]), len(before[2]))
        self.assertEqual(before[3:5], after[3:5])

    def test_ready_move_and_revert_before_batch(self):
        self.store.populate()
        def move():
            self.store.activate(source(1))
            self.store.activate(source(4))
        self.store.prewrite = move
        before = self.store.state()
        with self.assertRaises(RuntimeError):
            self.run_retention()
        self.assertEqual(before[:-1], self.store.state()[:-1])

    def test_owner_and_member_changes_after_archive(self):
        self.store.populate()
        responses = iter((source(12), source(13)))
        with self.assertRaisesRegex(ValueError, "owner_changed"):
            rt.retain_member_history(self.store, self.root, source(12), lambda: next(responses))
        original = rt._backup
        def stage(root, rows):
            original(root, rows)
            self.store.family(source(7), published=False)
        with patch.object(rt, "_backup", stage), self.assertRaisesRegex(ValueError, "changed"):
            self.run_retention()
        self.assertFalse(self.store.writes)

    def test_corrupt_archive_or_unavailable_disk(self):
        self.store.populate()
        before = self.store.state()
        with patch.object(rt.member_archive, "load_projection", return_value=({}, [], [])), self.assertRaises(ValueError):
            self.run_retention()
        with patch.object(rt.member_archive, "archive_projection", side_effect=OSError()), self.assertRaises(OSError):
            self.run_retention()
        self.assertFalse(self.store.writes)
        self.assertEqual(before, self.store.state())

    def test_private_data_in_validly_hashed_core_denied(self):
        self.store.family(source(1), extra=True)
        for i in range(2, 5):
            self.store.family(source(i))
        with self.assertRaises(ValueError):
            self.run_retention()
        self.assertFalse(self.store.writes)
        self.assertFalse(list(self.root.glob("*.naarc")))

    def test_private_data_in_validly_hashed_reference_denied(self):
        self.store.family(source(1), private=True)
        for i in range(2, 5):
            self.store.family(source(i))
        with self.assertRaisesRegex(ValueError, "private_data"):
            self.run_retention()
        self.assertFalse(self.store.writes)
        self.assertFalse(list(self.root.glob("*.naarc")))

    def test_ack_counts_statements_not_trigger_writes(self):
        self.store.family(source(1), published=False)
        epoch = self.store.state()[-1][0][1]
        self.assertEqual(epoch, 5)  # once per manifest, no extra child insert writes
        before = self.store.db.total_changes
        self.store.activate(source(1))
        rows = self.store.db.total_changes - before
        self.assertEqual(rows, 3)  # pointer and two trigger writes
        response = json.dumps([{"success": True, "finalBookmark": "synthetic",
                               "meta": {"rows_read": 2, "rows_written": rows},
                               "results": [{"Total queries executed": 1, "Rows read": 2, "Rows written": rows}]}])
        self.assertEqual(publisher.parse_wrangler_import_ack(response, 1), [[]])


class PublicationIntegrationTests(unittest.TestCase):
    def test_only_new_remote_generations_run_maintenance(self):
        from weak_early_beta.new_a import member_publication as pub
        repo = Path.cwd()
        member, owner = (object.__new__(publisher.WranglerD1) for _ in range(2))
        owner.repo = member.repo = repo
        owner.binding = "CLOUD_DB"
        owner.external = owner.require_primary = True
        member.external = False
        previous = {"identity": _identity(source(4)), "digest": "1" * 64}
        current = source(5)
        ready = lambda: current
        with patch.object(rt, "retain_member_history") as rotate, patch.object(
                pub, "read_member_marker", return_value=previous) as marker:
            pub._maintain_before_staging(owner, member, current, ready)
            marker.assert_not_called()
            member.external = True
            pub._maintain_before_staging(owner, member, source(4), ready)
            marker.return_value = None
            pub._maintain_before_staging(owner, member, current, ready)
            marker.return_value = previous
            owner.require_primary = False
            with self.assertRaises(ValueError):
                pub._maintain_before_staging(owner, member, current, ready)
            rotate.assert_not_called()
            owner.require_primary = True
            pub._maintain_before_staging(owner, member, current, ready)
            rotate.assert_called_once_with(member, rt._ROOT, current, ready)
            rotate.side_effect = OSError("archive offline")
            with self.assertRaises(OSError):
                pub._maintain_before_staging(owner, member, current, ready)
            rotate.side_effect = None
            marker.side_effect = [previous, None]
            with self.assertRaises(ValueError):
                pub._maintain_before_staging(owner, member, current, ready)
            marker.side_effect = None
            with self.assertRaises(ValueError):
                pub._maintain_before_staging(owner, member, current, lambda: None)


if __name__ == "__main__":
    unittest.main()
