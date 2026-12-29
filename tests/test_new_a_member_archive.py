"""Isolated tests. All fixtures are synthetic. Never access remote D1."""
import copy
from concurrent.futures import ThreadPoolExecutor
import gzip
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from weak_early_beta.new_a import member_archive as store
from weak_early_beta.new_a import member_reference_publication as reference


SOURCE = dict(status="READY", dataset_id="a-" + "4" * 24, revision=12,
              as_of="2026-12-29", source_version="2" * 64)


def text(data):
    return json.dumps(data, separators=(",", ":"), ensure_ascii=False)


def sha(value):
    return hashlib.sha256(value.encode()).hexdigest()


def core(n=3, pad=""):
    identity = text(SOURCE)
    reports = []
    history = []
    for j in range(n):
        symbol = f"{j:04d}"
        article = text(dict(date=SOURCE["as_of"], symbol=symbol, company_name="検証用",
                            analysis_cutoff="2026-12-29T15:32:00+09:00", fields=[
                                {"label": label, "text": "株数 100株\n本文\u3000'\\例" + (pad if i == 0 else "")}
                                for i, label in enumerate(("材料インパクト", "事業概要", "足元材料",
                                                           "ファンダ要点", "注意点", "開示リンク", "Sources"))]))
        pin = sha(article)
        reports.append(dict(identity=identity, sha256=pin, json=article))
        history.append(dict(date=SOURCE["as_of"], symbol=symbol, state="TRIGGERED", fundamental_sha256=pin))
    parts, descriptions = [], []

    def add(k, idx, rows):
        # Keep spaces, newlines and escape style that would be lost by parsing and re-encoding.
        blob = json.dumps(dict(kind=k, index=idx, rows=rows), ensure_ascii=False, indent=1) + "\r\n"
        descriptions.append(dict(kind=k, index=idx, rows=len(rows), bytes=len(blob.encode()), sha256=sha(blob)))
        parts.append(dict(identity=identity, kind=k, idx=idx, json=blob))

    for start in range(0, n, 100):
        add("history", start // 100, history[start:start + 100])
    pages = len(parts)
    add("history", pages, [])
    add("analytics", 0, [{"preset": p, "from": SOURCE["as_of"], "through": SOURCE["as_of"],
                          "resolved": False, "metrics": None} for p in ("defensive", "medium", "return_priority")])
    for i in range(3):
        add("chart", i, [dict(date=SOURCE["as_of"], equity_yen=1000000, holding_count=0)])
    blob = text(dict(schema="NEW_A_SHARED_READONLY_VIEW_V3", source=SOURCE, fundamental_reports=n,
                     history_layout=dict(premium_pages=pages, completed_pages=0),
                     audience="AUTHENTICATED_TIERED_DISCORD_VIEW", basis="SHARED_SIMULATION_DEFAULTS_NOT_OWNER_SETTINGS",
                     parts=descriptions))
    return dict(identity=identity, digest=sha(blob), json=blob), parts, reports


def ref(mask=0, legacy=False):
    variant = {k: "<section>" + ("権利付け日" * 5001 if k == "dashboard.medium" else "一覧") + "</section>"
               for k in reference.VARIANTS}
    variant.update({k: "[{},{},{}]" if k == "data.analytics" else "[]" for k in reference.DATA_VARIANTS})
    for name in ("history.", "history.closed.defensive.", "history.closed.medium.",
                 "history.closed.return_priority."):
        variant[name + "index"] = text({"names": [], "rows": []})
        variant[name + "1"] = text({"page": 1, "rows": []})
    blob, chunks = reference.validated_display(dict(source=SOURCE, filter=mask, variants=variant), SOURCE)
    identity = reference.reference_identity(SOURCE, mask)
    if legacy:
        old = json.loads(blob)
        del old["filter"]
        old["schema"] = "NEW_A_MEMBER_REFERENCE_V11"
        blob = text(old)
        identity = text(SOURCE) + "\n" + old["schema"]
    rows = [dict(identity=identity, kind="analytics", idx=i, json=s) for i, s in enumerate(chunks)]
    rows.append(dict(identity=identity, kind="analytics", idx=reference.READY_INDEX, json=text({"digest": sha(blob)})))
    return dict(identity=identity, digest=sha(blob), json=blob), rows, []


class ProjectionArchiveTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root = self.base / "保管"

    def test_preserves_the_origin_bytes_and_uses_original_keys(self):
        m, p, r = core()
        raw = copy.deepcopy((m, p, r))
        path = store.archive_projection(self.root, m, p, r)
        self.assertEqual(path, self.root / (sha(m["identity"]) + ".naarc"))
        self.assertEqual(path, store.archive_path(self.root, m["identity"]))
        self.assertEqual(store.load_projection(path),
                         (m, sorted(p, key=lambda v: (v["kind"], v["idx"])), sorted(r, key=lambda v: v["sha256"])))
        self.assertEqual((m, p, r), raw)
        before = path.stat()
        self.assertEqual(store.archive_projection(self.root, m, p[::-1], r[::-1]), path)
        self.assertEqual((before.st_ino, before.st_mtime_ns), (path.stat().st_ino, path.stat().st_mtime_ns))
        self.assertEqual(list(self.root.iterdir()), [path])

    def test_reference_inventory(self):
        records = [ref(legacy=True), *(ref(i) for i in range(4))]
        for item in records:
            self.assertEqual(store.load_projection(store.archive_projection(self.root, *item)), item)
        self.assertEqual(len(list(self.root.glob("*.naarc"))), 5)

    def test_existing_archive_rejects_different_valid_content(self):
        original = core()
        path = store.archive_projection(self.root, *original)
        saved = path.read_bytes()
        with self.assertRaises(ValueError):
            store.archive_projection(self.root, *core(pad="異なる内容"))
        self.assertEqual(path.read_bytes(), saved)

    def test_conflicting_writers_never_clobber(self):
        variants = [core(pad=str(i)) for i in range(4)]

        def run(key):
            try:
                return store.archive_projection(self.root, *variants[key]), key
            except ValueError:
                return None

        with ThreadPoolExecutor(max_workers=4) as pool:
            successful = [result for result in pool.map(run, range(4)) if result]
        self.assertEqual(len(successful), 1)
        (path, key), = successful
        self.assertEqual(store.load_projection(path)[0], variants[key][0])
        self.assertEqual(list(self.root.iterdir()), [path])

    def rejected(self, item):
        with self.assertRaises(ValueError):
            store.archive_projection(self.root, *item)
        if self.root.exists():
            self.assertFalse(list(self.root.iterdir()))

    def test_foreign_identity_extra_columns_duplicates_private_rows_and_invalid_types(self):
        for which, change in (
            (1, {"identity": "not the same"}), (2, {"identity": "another"}),
            (2, {"scope": "user data"}), (1, {"kind": "settings"}),
            (1, {"idx": False}), (1, {"idx": -1}), (1, {"json": b"{}"}),
            (2, {"sha256": "0" * 64}), (1, {"json": "{}"}),
            (2, {"json": "{not-json"}), (2, {"json": "{}"}),
        ):
            with self.subTest(which=which, change=change):
                record = core()
                record[which][0].update(change)
                self.rejected(record)
        for i in (1, 2):
            record = core()
            record[i].append(dict(record[i][0]))
            self.rejected(record)
            record = core()
            record[i].pop()
            self.rejected(record)
        record = core()
        record[0]["digest"] = "f" * 64
        self.rejected(record)
        record = core()
        record[0]["identity"] = "not even a filename/../"
        self.rejected(record)

    def test_corrupt_marker_missing_chunk_or_different_reassembled_bytes(self):
        for fault in ("missing", "extra", "changed", "descriptor", "marker", "mask"):
            with self.subTest(fault=fault):
                m, p, r = ref(1)
                if fault == "missing":
                    p.pop(0)
                elif fault == "extra":
                    p.insert(-1, dict(p[0], idx=9999))
                elif fault == "changed":
                    p[0]["json"] += " "
                elif fault == "marker":
                    p[-1]["json"] = "{}"
                else:
                    info = json.loads(m["json"])
                    if fault == "descriptor":
                        info["variants"][0]["sha256"] = "0" * 64
                    else:
                        info["filter"] = 2
                    m["json"] = text(info)
                    m["digest"] = sha(m["json"])
                    p[-1]["json"] = text({"digest": m["digest"]})
                self.rejected((m, p, r))

    def test_missing_report_and_valid_but_unrelated_report(self):
        m, p, r = core()
        r[0] = core(pad="他社資料")[2][0]
        self.rejected((m, p, r))

    def test_restore_reads_sqlite_and_is_independent_of_d1(self):
        path = store.archive_projection(self.root, *core())
        trace = []
        connect = sqlite3.connect

        def checked(name):
            self.assertEqual(name, ":memory:")
            db = connect(name)
            db.set_trace_callback(lambda sql: trace.append(sql.split()[0]))
            return db

        with patch.object(store.sqlite3, "connect", checked):
            store.load_projection(path)
        self.assertEqual(trace.count("CREATE"), 3)
        self.assertEqual(trace.count("SELECT"), 3)
        self.assertEqual(trace.count("INSERT"), 10)
        self.assertGreaterEqual(trace.count("PRAGMA"), 4)

    def test_partial_write_and_failed_sqlite_do_not_publish(self):
        with patch.object(store.os, "fsync", side_effect=OSError("simulated disk error")):
            with self.assertRaises(OSError):
                store.archive_projection(self.root, *core())
        self.assertEqual(list(self.root.iterdir()), [])
        with patch.object(store.sqlite3, "connect", side_effect=sqlite3.DatabaseError("unavailable")):
            self.rejected(core())

    def test_corrupt_archive_cannot_be_silently_replaced(self):
        source = core()
        path = store.archive_projection(self.root, *source)
        before = path.read_bytes()
        for raw in (before[:-1], before + b"!", before[:22] + b"?" + before[23:],
                    before[:90] + bytes([before[90] ^ 1]) + before[91:]):
            path.write_bytes(raw)
            with self.assertRaises(ValueError):
                store.load_projection(path)
            with self.assertRaises(ValueError):
                store.archive_projection(self.root, *source)
            self.assertEqual(path.read_bytes(), raw)

    def test_truncated_payload_excess_data_and_fake_counts_even_with_new_checksum(self):
        source = core()
        path = store.archive_projection(self.root, *source)
        encoded = path.read_bytes()
        body = gzip.decompress(encoded[len(store._MAGIC) + 32:])
        for raw in (body[:-34], body + b"{}\n", b"[1,987654321]\n" + body,
                    b'"' + b"x" * store._MAX_LINE + b'"\n'):
            compressed = gzip.compress(raw)
            path.write_bytes(store._MAGIC + hashlib.sha256(compressed).digest() + compressed)
            with self.assertRaises(ValueError):
                store.load_projection(path)

    def test_renaming_or_invalid_paths_are_rejected(self):
        path = store.archive_projection(self.root, *core())
        other = self.root / ("c" * 64 + ".naarc")
        other.write_bytes(path.read_bytes())
        with self.assertRaises(ValueError):
            store.load_projection(other)
        for location in (Path("."), self.root / ".." / "sibling"):
            with self.assertRaises(ValueError):
                store.archive_projection(location, *core())
        with self.assertRaises(ValueError):
            store.load_projection(self.root / "bad-name")

    def test_symlink_at_any_level(self):
        path = store.archive_projection(self.root, *core())
        alias = self.base / "alias"
        try:
            alias.symlink_to(self.root, target_is_directory=True)
        except OSError as e:
            if os.name != "nt":
                self.skipTest("symlink unavailable: " + str(e.errno))
            # Standard users on Windows may create a junction but not a symlink.
            import _winapi
            _winapi.CreateJunction(str(self.root), str(alias))
            try:
                self.assertTrue(store._redirect(alias.lstat()))
                with self.assertRaises(ValueError):
                    store.load_projection(alias / path.name)
                with self.assertRaises(ValueError):
                    store.archive_projection(alias / "other", *core())
                self.assertFalse((self.root / "other").exists())
            finally:
                if store._redirect(alias.lstat()):
                    alias.rmdir()
            self.assertEqual(store.load_projection(path)[0], core()[0])
            return
        with self.assertRaises(ValueError):
            store.load_projection(alias / path.name)
        with self.assertRaises(ValueError):
            store.archive_projection(alias / "other", *core())
        other = self.base / "other"
        other.mkdir()
        link = other / path.name
        link.symlink_to(path)
        with self.assertRaises(ValueError):
            store.load_projection(link)
        with self.assertRaises(ValueError):
            store.archive_projection(other, *core())
        self.assertEqual(store.load_projection(path)[0], core()[0])

    def test_symlink_and_windows_reparse_checks_when_os_does_not_allow_symlink_creation(self):
        class Reparse:
            st_mode = store.stat.S_IFDIR
            st_file_attributes = 0x400
        self.assertTrue(store._redirect(Reparse()))
        self.assertTrue(store._redirect(os.stat_result((store.stat.S_IFLNK,) + (0,) * 9)))

    def test_sqlite_rejects_invalid_json_independently_of_digest(self):
        m, p, r = core()
        invalid = "{"
        p[0]["json"] = invalid
        info = json.loads(m["json"])
        info["parts"][0].update(bytes=len(invalid), sha256=sha(invalid))
        m["json"] = text(info)
        m["digest"] = sha(m["json"])
        self.rejected((m, p, r))


if __name__ == "__main__":
    unittest.main()
