import copy
import hashlib
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from weak_early_beta.new_a import member_publication, member_publisher, member_reference_publication, publisher
from weak_early_beta.new_a.member_reference_publication import DATA_VARIANTS, SCHEMA as REFERENCE_SCHEMA, VARIANTS, READY_INDEX
from weak_early_beta.new_a.files import atomic_write, file_sha, private_root, read
from weak_early_beta.new_a.member_publisher import import_member_projection, read_member_marker
from weak_early_beta.new_a.operational_admission import read_active_metadata
from weak_early_beta.new_a.publisher import LocalD1, RemoteD1Error


REPO = Path(__file__).resolve().parents[1]
GATE = REPO / "weak-early-beta-gate"
SCHEMA = GATE / "member-migrations/0001_new_a_member_storage.sql"
OWNER_SCHEMA = GATE / "schema/new-a-private.sql"
DAY = "2026-11-19"


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def source(revision):
    return {
        "status": "READY", "dataset_id": f"a-{revision:024x}", "revision": revision,
        "as_of": DAY, "source_version": f"{revision:064x}",
    }


def reference_views(revision):
    history = {}
    for prefix in ("history.", "history.closed.defensive.", "history.closed.medium.",
                   "history.closed.return_priority."):
        history[prefix + "1"] = encode({"page": 1, "rows": []})
        history[prefix + "index"] = encode({"names": [], "rows": []})
    return {mask: {
        "source": source(revision), "filter": mask,
        "variants": {**history, **{item: "<section>reference</section>" for item in VARIANTS},
                     **{item: "[{},{},{}]" if item == "data.analytics" else "[]" for item in DATA_VARIANTS}},
    } for mask in range(4)}


def projection(
    folder, ready, *, alter=lambda parts: None,
    source_manifest_sha256="d" * 64, owner_readback_sha256="e" * 64, tiered=False, report=None,
    report_count=1, report_files=None,
):
    folder.mkdir()
    tiered = tiered or report is not None
    parts = [
        {"kind": "history", "index": 0, "rows": [{"date": DAY, "symbol": "123A", "state": "WATCHING"}]},
        {"kind": "analytics", "index": 0, "rows": [
            {"preset": preset, "from": DAY, "through": DAY, "resolved": False, "metrics": None}
            for preset in ("defensive", "medium", "return_priority")
        ]},
        *[
            {"kind": "chart", "index": index, "rows": [{"date": DAY, "equity_yen": None, "holding_count": None}]}
            for index in range(3)
        ],
    ]
    if tiered:
        parts[0]["rows"] = [{"date": "2026-11-17", "symbol": "123A", "state": "TRIGGERED"}]
        parts[1:1] = [
            {"kind": "history", "index": 1, "rows": [
                {"date": "2026-11-17", "symbol": "123A", "state": "HOLD_ENDED", "completed_on": DAY},
            ]},
            {"kind": "history", "index": 2, "rows": []},
        ]
    premium_pages = 1
    if report is not None:
        rows = []
        for index in range(report_count):
            symbol = f"{index:04d}" if index else "123A"
            body = encode({**report, "symbol": symbol} if index else report)
            report_hash = sha(body)
            path = folder / f"fundamental-{report_hash}.json"
            if report_files is None:
                path.write_bytes(body.encode())
            else:
                report_files[path] = body
            rows.append({**parts[0]["rows"][0], "symbol": symbol, "fundamental_sha256": report_hash})
        premium_pages = (report_count + 99) // 100
        parts[1]["index"], parts[2]["index"] = premium_pages, premium_pages + 1
        parts[:1] = [{"kind": "history", "index": i, "rows": rows[i * 100:i * 100 + 100]} for i in range(premium_pages)]
    alter(parts)
    descriptors = []
    for part in parts:
        text = encode(part)
        kind, index = part["kind"], part["index"]
        (folder / f"{kind}-{index}.json").write_bytes(text.encode())
        descriptors.append({
            "kind": kind, "index": index, "rows": len(part["rows"]), "bytes": len(text.encode()),
            "sha256": sha(text),
        })
    manifest = encode({
        "schema": "NEW_A_SHARED_READONLY_VIEW_V" + ("3" if report is not None else "2" if tiered else "1"),
        **({"fundamental_reports": report_count} if report is not None else {}),
        "audience": "AUTHENTICATED_TIERED_DISCORD_VIEW" if tiered else "EXISTING_DESIGNATED_DISCORD_ROLE",
        "basis": "SHARED_SIMULATION_DEFAULTS_NOT_OWNER_SETTINGS", "source": ready, "parts": descriptors,
        **({"history_layout": {"premium_pages": premium_pages, "completed_pages": 1}} if tiered else {}),
    })
    (folder / "manifest.json").write_bytes(manifest.encode())
    receipt = encode({
        "schema": "NEW_A_MEMBER_PROJECTION_OFFLINE_V" + ("3" if report is not None else "2" if tiered else "1"),
        **({"fundamental_reports": report_count} if report is not None else {}),
        "source": ready,
        "source_manifest_sha256": source_manifest_sha256, "owner_readback_sha256": owner_readback_sha256,
        "projection_manifest_sha256": sha(manifest), "history_rows": report_count, "parts": len(parts), "activated": False,
    })
    (folder / "receipt.json").write_bytes(receipt.encode())
    return sha(receipt)


class FaultableD1:
    def __init__(self, db, *, before_marker=None):
        self.db = db
        self.before_marker = before_marker
        self.marker_writes = 0

    def query(self, sql, values=()):
        if sql.lstrip().startswith(("INSERT INTO private_projection_ready", "UPDATE private_projection_ready")):
            self.marker_writes += 1
            if self.before_marker:
                self.before_marker()
        return self.db.query(sql, values)

    def batch(self, statements):
        return self.db.batch(statements)


class MemberPublisherTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="new-a-member-publisher-")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.member_path = self.root / "members.sqlite"
        self.member = LocalD1(self.member_path, SCHEMA)
        self.addCleanup(self.member.close)
        self.owner = LocalD1(self.root / "owner.sqlite", OWNER_SCHEMA)
        self.addCleanup(self.owner.close)
        self.put_owner(source(4))
        self.folder = self.root / "p4"
        self.pin = projection(self.folder, source(4))

    def put_owner(self, ready):
        manifest = encode({
            "schema": "A_BROWSER_PRIVATE_INPUT_V1", "audience": "EXISTING_CLOUD_OWNER_ONLY",
            "strategy": "A_BASE", "as_of": ready["as_of"], "source_version": ready["source_version"],
            "daily_snapshot_sha256": "a" * 64, "quotes": [],
            "collections": {key: [] for key in ("episodes", "intents", "watches", "presentation", "current_daily")},
        })
        self.owner.query(
            "INSERT INTO new_a_private_datasets VALUES (?,?,?,?,?,?)",
            (ready["dataset_id"], ready["source_version"], manifest, sha(manifest), "READY", ready["as_of"]),
        )
        self.owner.query(
            """INSERT INTO new_a_active_pointer VALUES ('owner',?,?,?)
            ON CONFLICT(pointer_key) DO UPDATE SET dataset_id=excluded.dataset_id,revision=excluded.revision""",
            (ready["dataset_id"], ready["revision"], ready["as_of"]),
        )

    def read_owner(self):
        row, = self.owner.query("""
            SELECT d.status,d.dataset_id,p.revision,d.source_version,d.manifest_json
            FROM new_a_active_pointer p JOIN new_a_private_datasets d ON p.dataset_id=d.dataset_id
            WHERE p.pointer_key='owner'
        """)
        row["as_of"] = json.loads(row.pop("manifest_json"))["as_of"]
        return row

    def ingest(self, *, db=None, prepared=None, baseline=None, activate=True, read_owner=None):
        folder, pin = prepared or (self.folder, self.pin)
        return import_member_projection(
            db or self.member, folder, read_official_ready=read_owner or self.read_owner,
            receipt_sha256=pin, expected_previous=baseline, activate=activate,
        )

    def test_stage_activate_replay_and_update_only_member_marker(self):
        staged = self.ingest(activate=False)
        self.assertEqual(staged["status"], "staged")
        self.assertIsNone(read_member_marker(self.member))
        imported = self.ingest()
        old = read_member_marker(self.member)
        self.assertEqual(old, {key: imported[key] for key in ("identity", "digest")})
        self.assertEqual(imported["status"], "activated")
        self.assertEqual(self.ingest()["status"], "already_active")
        self.assertEqual(self.read_owner(), source(4))
        self.put_owner(source(5))
        next_folder = self.root / "p5"
        next_pin = projection(next_folder, source(5))
        newer = self.ingest(prepared=(next_folder, next_pin), baseline=old)
        self.assertEqual(newer["source"], source(5))
        self.assertEqual(newer["status"], "activated")
        self.assertEqual(self.member.query("SELECT COUNT(*) AS n FROM private_projection_manifest"), [{"n": 2}])
        self.assertEqual(self.read_owner(), source(5))

    def test_reject_exact_pin_and_part_corruption_before_any_write(self):
        with self.assertRaisesRegex(ValueError, "receipt_pin"):
            self.ingest(prepared=(self.folder, "0" * 64))
        (self.folder / "history-0.json").write_text(
            (self.folder / "history-0.json").read_text(encoding="utf8").replace("123A", "123B"), encoding="utf8",
        )
        with self.assertRaisesRegex(ValueError, "part_pin"):
            self.ingest()
        self.assertEqual(self.member.query("SELECT COUNT(*) AS n FROM private_projection_manifest"), [{"n": 0}])

    def test_reject_new_private_fields_and_unsupported_remote_statement_size(self):
        private = self.root / "private"
        private_pin = projection(
            private, source(4), alter=lambda parts: parts[0]["rows"][0].update({"owner": "fixture-only"}),
        )
        with self.assertRaisesRegex(ValueError, "public_row_shape"):
            self.ingest(prepared=(private, private_pin))
        large = self.root / "large"
        large_pin = projection(
            large, source(4), alter=lambda parts: parts[2]["rows"].extend(copy.deepcopy(parts[2]["rows"]) * 1699),
        )
        self.assertGreater((large / "chart-0.json").stat().st_size, 90_000)
        with self.assertRaisesRegex(ValueError, "sql_statement_budget"):
            self.ingest(prepared=(large, large_pin))
        self.assertEqual(self.member.query("SELECT COUNT(*) AS n FROM private_projection_manifest"), [{"n": 0}])

    def test_tiered_projections_require_completed_rows_to_match_an_exact_premium_predecessor(self):
        for index, (field, value) in enumerate((
            ("symbol", "123B"), ("state", "WATCHING"), ("completed_on", "2026-11-20"),
            ("completed_on", "2026-11-16"),
        )):
            with self.subTest(field=field):
                folder = self.root / f"tiered-invalid-{index}"
                def alter(parts):
                    parts[1]["rows"][0][field] = value
                pin = projection(folder, source(4), alter=alter, tiered=True)
                with self.assertRaisesRegex(ValueError, "completed_history|public_row_shape"):
                    import_member_projection(self.member, folder, receipt_sha256=pin,
                                             read_official_ready=lambda: source(4), expected_previous=None)
                self.assertIsNone(read_member_marker(self.member))
        folder = self.root / "tiered-valid"
        pin = projection(folder, source(4), tiered=True)
        result = import_member_projection(self.member, folder, receipt_sha256=pin,
                                          read_official_ready=lambda: source(4), expected_previous=None)
        self.assertEqual(result["status"], "activated")
        self.assertEqual(result["parts"], 7)

    def report_fixture(self):
        self.member.db.executescript((GATE / "member-migrations/0005_new_a_member_fundamental_reports.sql").read_text(encoding="utf-8"))
        return {
            "date": "2026-11-17", "symbol": "123A", "company_name": "テスト会社",
            "analysis_cutoff": "2026-11-17T12:00:00+09:00",
            "fields": [{"label": label, "text": "公開済み本文"} for label in (
                "材料インパクト", "事業概要", "足元材料", "ファンダ要点", "注意点", "開示リンク", "Sources",
            )],
        }

    def test_verified_fundamentals_require_exact_premium_row_and_complete_sidecar_readback(self):
        report = self.report_fixture()
        with self.assertRaisesRegex(ValueError, "fundamental_shape"):
            folder = self.root / "other-episode"
            self.ingest(prepared=(folder, projection(folder, source(4), report={**report, "symbol": "123B"})))
        with self.assertRaisesRegex(ValueError, "public_row_shape"):
            folder = self.root / "report-in-free-history"
            self.ingest(prepared=(folder, projection(
                folder, source(4), report=report,
                alter=lambda parts: parts[1]["rows"][0].update(fundamental_sha256=sha(encode(report))),
            )))
        folder = self.root / "exact-report"
        pin = projection(folder, source(4), report=report)
        body_hash = sha(encode(report))
        sidecar = folder / f"fundamental-{body_hash}.json"
        sidecar.write_bytes(sidecar.read_bytes() + b" ")
        with self.assertRaisesRegex(ValueError, "fundamental_pin"):
            self.ingest(prepared=(folder, pin))
        self.assertEqual(self.member.query("SELECT COUNT(*) AS total FROM private_projection_manifest"), [{"total": 0}])
        sidecar.write_bytes(encode(report).encode())
        prepared = (folder, pin)
        staged = self.ingest(prepared=prepared, activate=False)
        self.assertIsNone(read_member_marker(self.member))
        self.assertEqual(self.member.query("SELECT sha256,json FROM private_projection_fundamental WHERE identity=?",
                                           (staged["identity"],)), [{"sha256": body_hash, "json": encode(report)}])
        self.assertEqual(self.ingest(prepared=prepared)["status"], "activated")
        self.assertEqual(self.ingest(prepared=prepared)["status"], "already_active")
        self.member.query("UPDATE private_projection_fundamental SET json=json || ' '")
        with self.assertRaisesRegex(ValueError, "readback_fundamental_conflict"):
            self.ingest(prepared=prepared)

    def test_fundamental_batch_size_counts_utf8_escaped_literals_and_file_separators(self):
        reports = {f"{i:064x}": "日'?" for i in range(32)}
        singles = list(member_publisher._fundamental_inserts("id", reports))
        self.assertEqual([len(values) for _, values in singles], [3] * 32)
        reports["f" * 64] = "x"
        sql, values = next(member_publisher._fundamental_inserts("id", reports))
        self.assertEqual(len(values), 96)
        fill = 90_000 - member_publisher._check_sql_size(sql, values)
        for i, key in enumerate(list(reports)[:32]):
            reports[key] += "x" * (fill // 32 + (i < fill % 32))
        first = next(member_publisher._fundamental_inserts("id", reports))
        self.assertEqual(member_publisher._check_sql_size(*first), 90_000)
        reports["0" * 64] += "x"
        self.assertEqual(len(next(member_publisher._fundamental_inserts("id", reports))[1]), 93)
        # 12 statements, 11 semicolons with newlines, one final semicolon.
        sizes = [90_000] * 11 + [1024 * 1024 - 990_000 - 23]
        statements = [("?", ("x" * (size - 2),)) for size in sizes]
        self.assertEqual(len(member_publisher._write_batches(statements)), 1)
        statements[-1] = ("?", ("x" * (sizes[-1] - 1),))
        self.assertEqual(len(member_publisher._write_batches(statements)), 2)

    def test_large_report_import_uses_bounded_files_and_reads_every_row(self):
        report = self.report_fixture()
        report["fields"][2]["text"] = "会社の'開示'「資料」?\n" * 108
        folder = self.root / "large-reports"
        # Exercise every pin and row check without creating thousands of files in CI.
        sidecars = {}
        pin = projection(folder, source(4), report=report, report_count=8129, report_files=sidecars)
        read_file = member_publisher._read

        def read_fixture(path, limit):
            if path not in sidecars:
                return read_file(path, limit)
            raw = sidecars[path].encode()
            self.assertLessEqual(len(raw), limit)
            return raw, sidecars[path]

        writes, reads = [], []

        class MeasuredD1(FaultableD1):
            def query(wrapped, sql, values=()):
                rows = super().query(sql, values)
                if sql.startswith("SELECT sha256,json"):
                    reads.append(len(rows))
                return rows

            def batch(wrapped, statements):
                self.assertLessEqual(len(statements), 32)
                compiled = []
                for sql, values in statements:
                    segments = sql.split("?")
                    self.assertEqual(len(segments), len(values) + 1)
                    rendered = segments[0] + "".join(publisher.literal(v) + s for v, s in zip(values, segments[1:]))
                    self.assertLessEqual(len(rendered.encode()), 90_000)
                    compiled.append(rendered)
                self.assertLessEqual(len((";\n".join(compiled) + ";").encode()), 1024 * 1024)
                reading = compiled[0].startswith("SELECT")
                allowed = publisher.is_read_only_select if reading else publisher._import_statement_allowed
                self.assertTrue(all(allowed(sql) for sql in compiled))
                results = [wrapped.db.query(sql) for sql in compiled]
                if reading:
                    self.assertLessEqual(len(json.dumps(results, ensure_ascii=False, indent=2).encode()), 1024 * 1024)
                    reads.append(sum(map(len, results)))
                else:
                    writes.append(len(statements))
                return results

        wrapped = MeasuredD1(self.member)
        with patch.object(member_publisher, "_read", read_fixture), self.member.db:
            self.member.db.execute("BEGIN")
            self.assertEqual(self.ingest(db=wrapped, prepared=(folder, pin))["status"], "activated")
        self.assertEqual(sum(reads), 8129)
        self.assertTrue(0 < len(writes) < 64 and 0 < len(reads) < 64)
        self.assertEqual(wrapped.marker_writes, 1)

    def test_grouped_readback_rejects_missing_or_conflicting_last_result_before_cas(self):
        folder = self.root / "grouped-reports"
        pin = projection(folder, source(4), report=self.report_fixture(), report_count=33)

        class FaultyRead(FaultableD1):
            def batch(wrapped, statements):
                results = super().batch(statements)
                if statements[0][0].startswith("SELECT"):
                    if wrapped.drop:
                        return results[:-1]
                    results[-1][-1]["json"] += " "
                return results

        wrapped = FaultyRead(self.member)
        for wrapped.drop in (True, False):
            with self.assertRaisesRegex(ValueError, "readback_fundamental_conflict"):
                self.ingest(db=wrapped, prepared=(folder, pin))
        self.assertEqual(wrapped.marker_writes, 0)
        self.assertIsNone(read_member_marker(self.member))
        self.assertEqual(self.ingest(prepared=(folder, pin))["status"], "activated")

    def test_conflicting_existing_bytes_withhold_activation(self):
        staged = self.ingest(activate=False)
        self.member.query(
            "UPDATE private_projection_part SET json=? WHERE identity=? AND kind='history'",
            ('{"bad":true}', staged["identity"]),
        )
        with self.assertRaisesRegex(ValueError, "readback_part_conflict"):
            self.ingest()
        self.assertIsNone(read_member_marker(self.member))
        self.assertEqual(self.member.query(
            "SELECT json FROM private_projection_part WHERE identity=? AND kind='history'", (staged["identity"],),
        ), [{"json": '{"bad":true}'}])

    def test_owner_changes_before_marker_and_leaves_no_active_projection(self):
        read_count = 0

        def moves_during_stage():
            nonlocal read_count
            read_count += 1
            if read_count == 2:
                self.put_owner(source(5))
            return self.read_owner()

        with self.assertRaisesRegex(ValueError, "owner_ready_changed"):
            self.ingest(read_owner=moves_during_stage)
        self.assertIsNone(read_member_marker(self.member))
        self.assertEqual(self.member.query("SELECT COUNT(*) AS n FROM private_projection_part"), [{"n": 5}])

    def test_owner_change_during_cas_is_not_reported_as_success(self):
        wrapped = FaultableD1(self.member, before_marker=lambda: self.put_owner(source(5)))
        with self.assertRaisesRegex(ValueError, "owner_ready_changed"):
            self.ingest(db=wrapped)
        old = read_member_marker(self.member)
        self.assertEqual(old["identity"], encode(source(4)))
        self.assertEqual(self.read_owner(), source(5))
        self.assertEqual(wrapped.marker_writes, 1)

    def test_partial_immutable_stage_can_be_resumed_with_exact_bytes(self):
        class PartialStage(FaultableD1):
            def batch(self, statements):
                self.db.batch(statements[:1])
                raise RuntimeError("synthetic interrupted stage")

        wrapped = PartialStage(self.member)
        with self.assertRaisesRegex(RuntimeError, "interrupted stage"):
            self.ingest(db=wrapped)
        self.assertEqual(wrapped.marker_writes, 0)
        self.assertIsNone(read_member_marker(self.member))
        self.assertEqual(self.member.query("SELECT COUNT(*) AS n FROM private_projection_part"), [{"n": 1}])
        self.assertEqual(self.ingest()["status"], "activated")
        self.assertEqual(self.member.query("SELECT COUNT(*) AS n FROM private_projection_part"), [{"n": 5}])

    def upload_failure_db(self, *, failures=1, category='remote_d1_upload_internal_error_reconcile_before_retry', after_failure=lambda: None):
        class UploadFailure(FaultableD1):
            def __init__(wrapped, db):
                super().__init__(db)
                wrapped.groups = []
            def batch(wrapped, statements):
                wrapped.groups.append(tuple(statements))
                if len(wrapped.groups) <= failures:
                    after_failure()
                    raise RemoteD1Error(category)
                return super().batch(statements)
        return UploadFailure(self.member)

    def test_transient_upload_reconciles_and_retries_only_exact_immutable_group_once(self):
        wrapped = self.upload_failure_db()
        self.assertEqual(self.ingest(db=wrapped)['status'], 'activated')
        self.assertEqual(len(wrapped.groups), 2)
        self.assertEqual(wrapped.groups[0], wrapped.groups[1])
        self.assertEqual(wrapped.marker_writes, 1)
        self.assertEqual(self.member.query('SELECT COUNT(*) AS n FROM private_projection_part'), [{'n': 5}])

    def test_second_upload_failure_stops_without_activating_or_restarting(self):
        wrapped = self.upload_failure_db(failures=2)
        with self.assertRaises(RemoteD1Error):
            self.ingest(db=wrapped)
        self.assertEqual(len(wrapped.groups), 2)
        self.assertEqual(wrapped.marker_writes, 0)
        self.assertIsNone(read_member_marker(self.member))

    def test_unknown_or_authentication_failure_does_not_retry(self):
        for category in ('remote_d1_operation_failed_reconcile_before_retry',
                         'remote_d1_authorization_failed_reconcile_before_retry'):
            wrapped = self.upload_failure_db(category=category)
            with self.assertRaises(RemoteD1Error):
                self.ingest(db=wrapped)
            self.assertEqual(len(wrapped.groups), 1)
            self.assertEqual(wrapped.marker_writes, 0)

    def test_changed_owner_after_upload_failure_blocks_retry(self):
        wrapped = self.upload_failure_db(after_failure=lambda: self.put_owner(source(5)))
        with self.assertRaisesRegex(ValueError, 'owner_ready_changed'):
            self.ingest(db=wrapped)
        self.assertEqual(len(wrapped.groups), 1)
        self.assertIsNone(read_member_marker(self.member))

    def test_changed_member_marker_after_upload_failure_blocks_retry(self):
        competing = encode(source(3))
        def move_marker():
            self.member.query('INSERT INTO private_projection_manifest VALUES (?,?,?)', (competing, 'f' * 64, '{}'))
            self.member.query('INSERT INTO private_projection_ready VALUES (1,?,?)', (competing, 'f' * 64))
        wrapped = self.upload_failure_db(after_failure=move_marker)
        with self.assertRaisesRegex(ValueError, 'marker_changed'):
            self.ingest(db=wrapped)
        self.assertEqual(len(wrapped.groups), 1)
        self.assertEqual(read_member_marker(self.member)['identity'], competing)

    def test_concurrent_member_cas_keeps_the_other_marker(self):
        self.ingest()
        previous = read_member_marker(self.member)
        self.put_owner(source(6))
        folder = self.root / "p6"
        pin = projection(folder, source(6))
        competing = encode(source(5))
        competing_digest = "f" * 64

        def move_marker():
            self.member.query("INSERT INTO private_projection_manifest VALUES (?,?,?)", (competing, competing_digest, "{}"))
            self.member.query("UPDATE private_projection_ready SET identity=?,digest=?", (competing, competing_digest))

        wrapped = FaultableD1(self.member, before_marker=move_marker)
        with self.assertRaisesRegex(ValueError, "marker_compare_and_swap"):
            self.ingest(db=wrapped, prepared=(folder, pin), baseline=previous)
        self.assertEqual(read_member_marker(self.member), {"identity": competing, "digest": competing_digest})
        self.assertEqual(wrapped.marker_writes, 1)

    def test_unknown_write_outcome_reads_back_without_reissuing(self):
        class LostAck(FaultableD1):
            def query(self, sql, values=()):
                result = super().query(sql, values)
                if sql.lstrip().startswith("INSERT INTO private_projection_ready"):
                    raise RuntimeError("synthetic lost acknowledgement")
                return result

        wrapped = LostAck(self.member)
        self.assertEqual(self.ingest(db=wrapped)["status"], "activated")
        self.assertEqual(wrapped.marker_writes, 1)
        self.assertEqual(self.ingest(db=wrapped)["status"], "already_active")
        self.assertEqual(wrapped.marker_writes, 1)

    def test_unconfirmed_cas_preserves_marker_and_does_not_retry(self):
        def lose_ack_before_write():
            raise RuntimeError("synthetic unknown provider outcome")

        wrapped = FaultableD1(self.member, before_marker=lose_ack_before_write)
        with self.assertRaisesRegex(RuntimeError, "marker_unconfirmed"):
            self.ingest(db=wrapped)
        self.assertIsNone(read_member_marker(self.member))
        self.assertEqual(wrapped.marker_writes, 1)

    def publication_fixture(self, *, after_runtime_read=lambda count: None,
                            after_reference=lambda mask, calendar: None, notice_counts=None):
        root = private_root(self.root)
        bundle = root / "runs/fixture/bundle"
        bundle.mkdir(parents=True)
        row, manifest, active = read_active_metadata(self.owner)
        atomic_write(bundle / "manifest.json", manifest)
        run = {
            "strategy": "A_BASE", "detection_executed": True, "dry_run": False,
            "latest_session": manifest["as_of"], "snapshot_sha256": manifest["daily_snapshot_sha256"],
            "source_version": row["source_version"], "bundle_directory": str(bundle),
        }
        publication = {
            "schema": "NEW_A_PRIVATE_PUBLICATION_RECEIPT_V1", "published": True,
            "active_readback_verified": True, "existing_owner_gate_verified": True,
            "as_of": manifest["as_of"], "snapshot_sha256": manifest["daily_snapshot_sha256"],
            **{key: row[key] for key in ("dataset_id", "revision", "manifest_sha256", "source_version")},
        }
        atomic_write(root / "latest-run.json", run)
        atomic_write(root / "latest-publication.json", publication)
        release = {
            "source_commit": "5" * 40, "version_id": "12345678-1111-2222-3333-1234567890ab",
            "build_input_sha256": "6" * 64, "policy_sha256": "7" * 64,
        }
        reads = 0

        def observe(**kwargs):
            nonlocal reads
            reads += 1
            self.assertEqual(kwargs, {
                "source": release["source_commit"], "version_id": release["version_id"],
                "build_input_sha256": release["build_input_sha256"], "policy_sha256": release["policy_sha256"],
                "active": active,
            })
            after_runtime_read(reads)
            return "8" * 64

        calendar = root / "event-calendar.json"

        def prepare_calendar(repo, retained, private, original):
            self.assertEqual((repo, retained, private, original),
                             (self.root.resolve(), bundle, root, source(row["revision"])))
            atomic_write(calendar, {"source": original})
            return calendar

        def build(args, **kwargs):
            entry = Path(args[1]).name
            self.assertIn(entry, {"prepare-new-a-member-projection.cjs", "prepare-new-a-reference-view.cjs"})
            self.assertEqual(len(args), 14 if entry == "prepare-new-a-reference-view.cjs" else 10)
            self.assertEqual(kwargs["cwd"], self.root.resolve())
            self.assertTrue(kwargs["capture_output"])
            flags = dict(zip(args[2::2], args[3::2]))
            self.assertEqual(Path(flags["--bundle"]), bundle)
            proof_path = Path(flags["--ready-proof"])
            pin = file_sha(proof_path)
            self.assertEqual(flags["--ready-proof-sha256"], pin)
            proof = read(proof_path)
            self.assertEqual(proof["d1_active_sha256"], active)
            self.assertEqual(proof["active_manifest_sha256"], row["manifest_sha256"])
            self.assertEqual(proof["active_dataset_id"], row["dataset_id"])
            self.assertEqual(proof["active_revision"], row["revision"])
            self.assertIs(proof["owner_http_observed"], False)
            output = Path(flags["--out"])
            if entry == "prepare-new-a-reference-view.cjs":
                self.assertEqual(Path(flags["--event-calendar"]), calendar)
                self.assertIn(flags["--event-filter"], ("0", "1", "2", "3"))
                mask = int(flags["--event-filter"])
                atomic_write(output / "reference-view.json", reference_views(row["revision"])[mask])
                if notice_counts:
                    atomic_write(output / "notice-counts.json", notice_counts(mask))
                after_reference(mask, calendar)
            else:
                projection(
                    output, source(row["revision"]),
                    source_manifest_sha256=proof["active_logical_manifest_sha256"], owner_readback_sha256=pin,
                )
            return SimpleNamespace(returncode=0)

        release_patch = patch.object(member_publication, "_verified_release", return_value=release)
        observe_patch = patch.object(member_publication, "observe_normal_response", side_effect=observe)
        builder_patch = patch.object(member_publication.subprocess, "run", side_effect=build)
        calendar_patch = patch("weak_early_beta.new_a.event_calendar.prepare_event_calendar",
                               side_effect=prepare_calendar)
        for patcher in (release_patch, observe_patch, builder_patch, calendar_patch):
            self.addCleanup(patcher.stop)
        calendar_patch.start()
        release_patch.start()
        return root, release, observe_patch.start(), builder_patch.start()

    def test_each_publication_check_reads_pinned_approvals_in_a_fresh_git_process(self):
        from weak_early_beta.new_a.approval_git import approval_git

        def git(*args):
            return subprocess.check_output(["git", *args], cwd=self.root)

        git("init", "-q")
        evidence = b"approved\x00\xff\r\n"
        (self.root / "approval.bin").write_bytes(evidence)
        git("add", "approval.bin")
        git("-c", "user.name=Approval Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "approval")
        revision = git("rev-parse", "HEAD").decode().strip()
        seen = []

        def verify(repo):
            self.assertEqual(repo, self.root)
            for _ in range(4):
                self.assertEqual(approval_git(repo, "show", revision + ":approval.bin"), evidence)
            seen.append(approval_git(repo, "rev-parse", "HEAD"))
            return len(seen)

        with (patch.object(member_publication, "ordinary_runtime_release", side_effect=verify),
              patch.object(subprocess, "Popen", wraps=subprocess.Popen) as processes):
            self.assertEqual(member_publication._verified_release(self.root), 1)
            self.assertEqual(member_publication._verified_release(self.root), 2)

        commands = [list(call.args[0]) for call in processes.call_args_list]
        self.assertEqual(sum(c[-2:] == ["cat-file", "--batch"] for c in commands), 2)
        self.assertEqual(sum(c[-2:] == ["rev-parse", "HEAD"] for c in commands), 2)
        self.assertFalse(any("show" in c for c in commands))
        self.assertEqual([v.decode().strip() for v in seen], [revision, revision])

    def test_changed_final_approval_keeps_previous_receipt_until_reconciled(self):
        root, release, _, _ = self.publication_fixture()
        receipt = root / "latest-member-publication.json"
        previous = {"schema": "NEW_A_MEMBER_PUBLICATION_V1", "source": source(3)}
        atomic_write(receipt, previous)
        with patch.object(member_publication, "_verified_release", side_effect=[release, release, None]) as read_release:
            with self.assertRaisesRegex(ValueError, "Approved Worker or owner generation changed"):
                member_publication.publish_current_member_view(self.root, self.owner, self.member, node="node")
        self.assertEqual(read_release.call_count, 3)
        self.assertEqual(read_member_marker(self.member)["identity"], encode(source(4)))
        self.assertEqual(read(receipt), previous)

    def test_publication_records_only_the_exact_owner_generation_and_replay(self):
        root, release, observer, builder = self.publication_fixture()
        result = member_publication.publish_current_member_view(self.root, self.owner, self.member, node="node")
        marker = read_member_marker(self.member)
        self.assertEqual(result, {
            "schema": "NEW_A_MEMBER_PUBLICATION_V1", "published": True, "active_readback_verified": True,
            "source": source(4), "projection_sha256": marker["digest"], "parts": 5,
            "worker_version_id": release["version_id"], "same_generation_replay": False,
        })
        self.assertEqual(marker["identity"], encode(source(4)))
        ready = self.member.query(
            "SELECT json FROM private_projection_part WHERE identity=? AND kind='analytics' AND idx=?",
            (marker["identity"] + "\n" + REFERENCE_SCHEMA, READY_INDEX),
        )
        self.assertEqual(len(ready), 1)
        self.assertEqual(read(root / "latest-member-publication.json"), result)
        self.assertEqual(observer.call_count, 2)
        self.assertEqual(builder.call_count, 5)
        calls = [call.args[0] for call in builder.call_args_list[1:]]
        self.assertEqual([args[args.index("--event-filter") + 1] for args in calls], ["0", "1", "2", "3"])
        replay = member_publication.publish_current_member_view(self.root, self.owner, self.member, node="node")
        self.assertEqual(replay, {**result, "same_generation_replay": True})

    def test_first_activation_only_pins_complete_counts_without_dispatch(self):
        def counts(mask):
            return {"source": source(4), "filter": mask, "for_date": "2026-11-20",
                    "levels": {level: {"entry": mask, "entry_ex": min(mask, 1), "exit": 1, "rights": 0, "earnings": 0}
                               for level in ("defensive", "medium", "return_priority")}}

        root, _, _, _ = self.publication_fixture(notice_counts=counts)
        with patch("weak_early_beta.new_a.member_push_host._post") as post:
            receipt = member_publication.publish_current_member_view(self.root, self.owner, self.member, node="node")
            plan = root / "latest-member-notice-plan.json"
            self.assertEqual(file_sha(plan), receipt["notice_plan_sha256"])
            self.assertEqual(read(plan)["plan"]["plans"]["medium:2"]["entry"], 2)
            self.assertEqual(read(plan)["plan"]["plans"]["medium:2"]["entry_ex"], 1)
            replay = member_publication.publish_current_member_view(self.root, self.owner, self.member, node="node")
            self.assertTrue(replay["same_generation_replay"])
            self.assertNotIn("notice_plan_sha256", replay)
            post.assert_not_called()

    def test_legacy_notice_counts_hold_push_without_blocking_publication(self):
        root, _, _, _ = self.publication_fixture(notice_counts=lambda mask: {
            "source": source(4), "filter": mask, "for_date": "2026-11-20",
            "levels": {level: {"entry": 1, "exit": 1, "rights": 1, "earnings": 0}
                       for level in ("defensive", "medium", "return_priority")},
        })
        receipt = member_publication.publish_current_member_view(self.root, self.owner, self.member, node="node")
        self.assertTrue(receipt["published"])
        self.assertNotIn("notice_plan_sha256", receipt)
        self.assertFalse((root / "latest-member-notice-plan.json").exists())

    def test_unknown_next_session_holds_push_without_blocking_publication(self):
        root, _, _, _ = self.publication_fixture(notice_counts=lambda mask: {
            "source": source(4), "filter": mask, "for_date": None,
            "levels": {"defensive": None, "medium": None, "return_priority": None},
        })
        receipt = member_publication.publish_current_member_view(self.root, self.owner, self.member, node="node")
        self.assertTrue(receipt["published"])
        self.assertNotIn("notice_plan_sha256", receipt)
        self.assertFalse((root / "latest-member-notice-plan.json").exists())

    def test_calendar_change_during_last_build_prevents_all_member_writes(self):
        def change_on_last(mask, calendar):
            if mask == 3:
                atomic_write(calendar, {"source": source(5)})

        root, _, _, builder = self.publication_fixture(after_reference=change_on_last)
        with self.assertRaisesRegex(ValueError, "reference inputs changed during build"):
            member_publication.publish_current_member_view(self.root, self.owner, self.member, node="node")
        self.assertEqual(builder.call_count, 5)
        self.assertFalse(self.member.query("SELECT identity FROM private_projection_manifest"))
        self.assertIsNone(read_member_marker(self.member))
        self.assertFalse((root / "latest-member-publication.json").exists())

    def test_incomplete_mixed_or_invalid_filters_fail_before_staging_any_reference(self):
        views = reference_views(4)
        missing_history = copy.deepcopy(views)
        del missing_history[3]["variants"]["history.closed.medium.1"]
        del missing_history[3]["variants"]["history.closed.medium.index"]
        for invalid in (
            missing_history,
            {k: v for k, v in views.items() if k != 3},
            {**views, 4: views[0]},
            {False: views[0], 1: views[1], 2: views[2], 3: views[3]},
            {**views, 3: {**views[3], "source": source(5)}},
            {**views, 3: {**views[3], "variants": {}}},
            {**views, 3: views[2]},
            {**views, 3: {key: val for key, val in views[3].items() if key != "filter"}},
            *({**views, 0: {**views[0], "filter": bad}} for bad in (False, 0.0, "0", None, -1, 4)),
        ):
            with self.assertRaises(ValueError):
                member_reference_publication.import_member_references(
                    self.member, invalid, source(4), self.read_owner,
                )
            self.assertFalse(self.member.query("SELECT identity FROM private_projection_manifest"))

    def test_reference_parts_and_sql_batches_respect_encoded_byte_limits(self):
        view = reference_views(4)[0]
        markup = "<section>" + ("漢'🔔" * 52_000) + "</section>"
        view["variants"].update({item: markup for item in VARIANTS})
        manifest, parts = member_reference_publication.validated_display(view, source(4))
        self.assertLessEqual(len(manifest.encode()), 64 * 1024)
        self.assertTrue(all(len(text.encode()) <= 48 * 1024 for text in parts))
        for item in json.loads(manifest)["variants"]:
            decoded = "".join(json.loads(parts[part["index"]])["markup"] for part in item["parts"])
            self.assertEqual(decoded, view["variants"][item["item"]])
        with patch.object(self.member, "batch", wraps=self.member.batch) as calls:
            member_reference_publication.import_member_references(
                self.member, {**reference_views(4), 0: view}, source(4), self.read_owner,
            )
        self.assertGreater(calls.call_count, 4)
        for call in calls.call_args_list:
            batch, = call.args
            self.assertLessEqual(len(batch), 32)
            size = sum(member_publisher._check_sql_size(sql, args) + 2 for sql, args in batch) - 1
            self.assertLessEqual(size, 1024 * 1024)

    @unittest.skipUnless(shutil.which("node") and (GATE / "node_modules/typescript/lib/typescript.js").is_file(),
                         "Node and Worker test dependencies required")
    def test_worker_reads_each_selected_filter_from_the_python_import(self):
        imported = self.ingest()
        views = reference_views(4)
        for mask, view in views.items():
            for item in VARIANTS:
                view["variants"][item] = f"<section>{mask} {item}</section>"
        member_reference_publication.import_member_references(self.member, views, source(4), self.read_owner)
        reader = r"""
          const assert = require('node:assert/strict');
          const { DatabaseSync } = require('node:sqlite');
          const { modules } = require('./tests/helpers/cloud-worker-modules.cjs');
          const reference = modules().load('new-a-member-reference');
          const db = new DatabaseSync(process.argv[1], { readOnly: true });
          const source = JSON.parse(process.argv[2]);
          const read = reference.createMemberReferenceReader({ withSession(constraint) {
            assert.equal(constraint, 'first-primary');
            return { prepare(sql) { return { bind(...values) {
              return { first: async () => db.prepare(sql).get(...values) ?? null,
                all: async () => ({ results: db.prepare(sql).all(...values) }) };
            } }; } };
          } });
          (async () => {
            for (const mask of [0, 1, 2, 3]) {
              const selected = await read.capture(source, mask);
              for (const level of ['defensive', 'medium', 'return_priority']) {
                for (const item of ['dashboard.' + level, 'analytics.' + level]) {
                  assert.equal(await selected.read(item), '<section>' + mask + ' ' + item + '</section>');
                }
              }
            }
            assert.equal(await read(source, 'dashboard.medium'), '<section>0 dashboard.medium</section>');
            db.close();
          })().catch(error => { console.error(error); process.exitCode = 1; });
        """
        checked = subprocess.run(
            ["node", "-e", reader, str(self.member_path), imported["identity"]],
            cwd=REPO, capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(checked.returncode, 0, checked.stderr)

    def test_same_owner_v12_reference_is_additive_and_preserves_prior_bytes_and_markers(self):
        self.ingest()
        owner_before = self.read_owner()
        member_before = read_member_marker(self.member)
        original = reference_views(4)
        legacy, parts = member_reference_publication.validated_display(original[0], source(4))
        legacy = json.loads(legacy)
        del legacy["filter"]
        old_identities = []
        for version in range(2, 12):
            schema = f"NEW_A_MEMBER_REFERENCE_V{version}"
            text = encode({**legacy, "schema": schema})
            identity = encode(source(4)) + "\n" + schema
            self.member.query(member_publisher._INSERT_MANIFEST, (identity, sha(text), text))
            for idx, part in enumerate(parts):
                self.member.query(member_publisher._INSERT_PART, (identity, "analytics", idx, part))
            self.member.query(member_publisher._INSERT_PART,
                              (identity, "analytics", READY_INDEX, encode({"digest": sha(text)})))
            old_identities.append(identity)

        def retained_older():
            return [(self.member.query("SELECT * FROM private_projection_manifest WHERE identity=?", (identity,)),
                     self.member.query("SELECT * FROM private_projection_part WHERE identity=? ORDER BY kind,idx", (identity,)))
                    for identity in old_identities]
        old_bytes = retained_older()
        updated = copy.deepcopy(original)
        for view in updated.values():
            view["variants"]["dashboard.defensive"] = "<section>Calendar</section>"
        # A changed owner leaves a resumable staged namespace, never a READY marker.
        new_identity = encode(source(4)) + "\n" + REFERENCE_SCHEMA
        ready_sql = "SELECT json FROM private_projection_part WHERE identity=? AND kind='analytics' AND idx=?"
        # Interrupt the third condition after its parts, leaving both it and the default unselected.
        reads = iter([source(4)] * 7 + [source(5)])
        with self.assertRaisesRegex(ValueError, "owner generation changed before reference selection"):
            member_reference_publication.import_member_references(self.member, updated, source(4), lambda: next(reads))
        self.assertEqual(self.member.query(ready_sql, (new_identity, READY_INDEX)), [])
        self.assertEqual(self.member.query(ready_sql, (new_identity + "\nfilter=3", READY_INDEX)), [])
        for mask in (1, 2):
            self.assertEqual(len(self.member.query(ready_sql, (new_identity + f"\nfilter={mask}", READY_INDEX))), 1)
        self.assertEqual(retained_older(), old_bytes)
        self.assertEqual(read_member_marker(self.member), member_before)
        result = member_reference_publication.import_member_references(self.member, updated, source(4), self.read_owner)
        self.assertEqual(REFERENCE_SCHEMA, "NEW_A_MEMBER_REFERENCE_V12")
        self.assertEqual(len({record["manifest_sha256"] for record in result.values()}), 4)
        marks = self.member.query(
            "SELECT identity FROM private_projection_part WHERE idx=? AND identity LIKE ? ORDER BY rowid",
            (READY_INDEX, new_identity + "%"),
        )
        self.assertEqual([row["identity"] for row in marks],
                         [new_identity + f"\nfilter={mask}" for mask in (1, 2, 3)] + [new_identity])
        self.assertEqual(retained_older(), old_bytes)
        self.assertEqual(self.read_owner(), owner_before)
        self.assertEqual(read_member_marker(self.member), member_before)
        for mask, record in result.items():
            self.assertEqual(record["source"], source(4))
            identity = new_identity + (f"\nfilter={mask}" if mask else "")
            manifest, = self.member.query("SELECT json FROM private_projection_manifest WHERE identity=?", (identity,))
            self.assertEqual(json.loads(manifest["json"])["schema"], REFERENCE_SCHEMA)
            self.assertEqual(json.loads(manifest["json"])["filter"], mask)
            marker, = self.member.query(ready_sql, (identity, READY_INDEX))
            self.assertEqual(json.loads(marker["json"]), {"digest": record["manifest_sha256"]})
        from_receipt = json.loads(json.dumps(source(4), sort_keys=True))
        self.assertEqual(member_reference_publication.import_member_references(
            self.member, updated, from_receipt, self.read_owner), result)
        changed_again = copy.deepcopy(updated)
        changed_again[2]["variants"]["dashboard.return_priority"] = "<section>replacement rejected</section>"
        with self.assertRaisesRegex(ValueError, "manifest readback differs"):
            member_reference_publication.import_member_references(self.member, changed_again, source(4), self.read_owner)
        self.assertEqual(retained_older(), old_bytes)

    def test_publication_rejects_mismatched_owner_revision_or_run_date_before_build(self):
        root, _, observer, builder = self.publication_fixture()
        for name, fields in (
            ("latest-publication.json", {"revision": 3}),
            ("latest-run.json", {"latest_session": "2026-11-18"}),
        ):
            with self.subTest(file=name):
                path = root / name
                original = read(path)
                atomic_write(path, {**original, **fields})
                with self.assertRaisesRegex(ValueError, "Active owner generation differs"):
                    member_publication.publish_current_member_view(self.root, self.owner, self.member, node="node")
                atomic_write(path, original)
        observer.assert_not_called()
        builder.assert_not_called()
        self.assertIsNone(read_member_marker(self.member))
        self.assertFalse((root / "latest-member-publication.json").exists())

    def test_publication_keeps_previous_receipt_when_owner_changes_after_import(self):
        def advance_after_second_observation(count):
            if count == 2:
                self.put_owner(source(5))

        root, _, observer, builder = self.publication_fixture(after_runtime_read=advance_after_second_observation)
        previous = {"schema": "NEW_A_MEMBER_PUBLICATION_V1", "source": source(3)}
        receipt_path = root / "latest-member-publication.json"
        atomic_write(receipt_path, previous)
        with self.assertRaisesRegex(ValueError, "owner generation changed after member publication"):
            member_publication.publish_current_member_view(self.root, self.owner, self.member, node="node")
        self.assertEqual(self.read_owner(), source(5))
        self.assertEqual(read_member_marker(self.member)["identity"], encode(source(4)))
        self.assertEqual(read(receipt_path), previous)
        self.assertEqual(observer.call_count, 2)
        self.assertEqual(builder.call_count, 5)

    @unittest.skipUnless(shutil.which("node"), "Node required to exercise the Worker reader")
    def test_worker_reader_serves_sqlite_import_and_withholds_superseded_generation(self):
        imported = self.ingest()
        # An owner update after member CAS can leave an active marker for the old generation.
        # Read using the unmodified Worker reader against the exact database we wrote.
        reader = r"""
          const assert = require('node:assert/strict');
          const { DatabaseSync } = require('node:sqlite');
          const { createNewAMemberProjectionReader } = require(process.argv[1]);
          const db = new DatabaseSync(process.argv[2], { readOnly: true });
          const source = JSON.parse(process.argv[3]);
          let official = source;
          const binding = {
            withSession(constraint) {
              assert.equal(constraint, 'first-primary');
              return { prepare(sql) {
                return {
                  bind(...args) { return { first: async () => db.prepare(sql).get(...args) ?? null }; },
                  first: async () => db.prepare(sql).get() ?? null,
                };
              } };
            },
          };
          const read = createNewAMemberProjectionReader(binding, async () => official);
          (async () => {
            const history = await read(source, 'history', 0);
            assert.deepEqual(history?.rows, [{ date: source.as_of, symbol: '123A', state: 'WATCHING' }]);
            official = { ...source, revision: source.revision + 1 };
            assert.equal(await read(source, 'history', 0), null);
            db.close();
          })().catch(error => { console.error(error); process.exitCode = 1; });
        """
        checked = subprocess.run(
            ["node", "-e", reader, str(GATE / "src/new-a-member-projection.ts"),
             str(self.member_path), imported["identity"]],
            capture_output=True, text=True, timeout=20,
        )
        self.assertEqual(checked.returncode, 0, checked.stderr)


class CompletedReferencePrivacyTests(unittest.TestCase):
    def fixture(self):
        from weak_early_beta.new_a.member_reference_publication import validated_display
        trade=["FILLED",True,["2026-11-02",100,100,10000],["2026-11-10",110,1000,0.1]]
        row={"date":"2026-11-01","symbol":"0010","companyName":"Closed company",
             "levels":[trade,trade,["UNFILLED",False,None,None]],"item":"7.2026-11-01.0010"}
        variants={**reference_views(20)[0]["variants"],
                  "history.closed.defensive.1":encode({"page":1,"rows":[row]}),
                  "history.closed.defensive.index":encode({"names":["Closed company"],"rows":[[row["date"],row["symbol"],0]]})}
        return validated_display,{"source":source(20),"variants":variants,"filter":0},row

    def test_completed_reference_preserves_original_selector_in_new_immutable_namespace(self):
        validate,value,row=self.fixture()
        manifest,parts=validate(value,source(20))
        self.assertEqual(json.loads(manifest)["schema"],REFERENCE_SCHEMA)
        self.assertIn("7.2026-11-01.0010","".join(parts))
        self.assertNotIn("PRIVATE_CURRENT_STOCK","".join(parts))

    def test_completed_reference_rejects_unfinished_levels_and_unreferenced_index_names(self):
        validate,value,row=self.fixture()
        pending=copy.deepcopy(value)
        row["levels"][2]=["FILLED",True,["2026-11-02",100,100,10000],None]
        pending["variants"]["history.closed.defensive.1"]=encode({"page":1,"rows":[row]})
        with self.assertRaisesRegex(ValueError,"unfinished Free level"):
            validate(pending,source(20))
        leaked=copy.deepcopy(value)
        leaked["variants"]["history.closed.defensive.index"]=encode({"names":["Closed company","PRIVATE_CURRENT_STOCK"],"rows":[["2026-11-01","0010",0]]})
        with self.assertRaisesRegex(ValueError,"unreferenced names"):
            validate(leaked,source(20))


if __name__ == "__main__":
    unittest.main()
