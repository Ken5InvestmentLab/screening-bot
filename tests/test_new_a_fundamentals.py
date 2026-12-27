"""The exact New A worktree/runtime shapes, with only isolated synthetic data."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest

from weak_early_beta.new_a.files import atomic_write, digest, encode, file_sha, private_root, read
from weak_early_beta.new_a.fundamentals import HISTORICAL_SCHEMA, publication_readiness, retain_verified_for_publication, stage
from weak_early_beta.new_a.cli import publish
from weak_early_beta.new_a.publisher import LocalD1, publish_bundle, verify_dataset
from weak_early_beta.historical_fundamentals import FIELD_ORDER


class NewAFundamentalTests(unittest.TestCase):
    day = "2026-11-18"
    episode = "3133|2026-11-18|test-episode"
    source = "b" * 64

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo = Path(temp.name).resolve()
        self.runtime = self.repo / "isolated-runtime"
        self.runtime.mkdir()
        self.root = private_root(self.repo)
        self.row = {
            "identity": self.episode, "symbol": "3133", "signalDate": self.day,
            "companyName": "テスト社", "nameStatus": "CURRENT_SOURCE_REFERENCE_NOT_HISTORICAL_NAME",
            "analysisCutoff": None, "fundamental": None,
        }
        self.event = {
            "symbol": "3133", "kind": "WATCH_STARTED", "candidate_date": self.day,
            "session": self.day, "episode_id": "test-episode", "event_id": "a" * 64,
            "observation_kind": "LIVE_OBSERVATION", "is_new_live_signal": True,
        }
        self.build(self.day, [self.event])

    def build(self, day, events, *, delayed=False):
        self.start = f"{day}T08:00:00Z"
        self.cutoff = f"{day}T08:13:42.123Z"
        (self.runtime / "daily.lock").write_text(self.start, encoding="utf-8")
        atomic_write(self.runtime / "daily-latest.json", {
            "startedAt": self.start, "date": day, "stage": "fundamental",
        })
        self.target = self.root / "runs" / day / self.source / "live"
        self.base = self.target / "bundle"
        self.base.mkdir(parents=True)
        snapshot = {
            "schema": "NEW_A_OWNER_DAILY_SNAPSHOT_V1", "strategy": "A_BASE",
            "audience": "EXISTING_CLOUD_OWNER_ONLY", "source_sha256": self.source,
            "as_of": day, "observed_at": f"{day}T08:10:00Z", "observation_kind": "LIVE_OBSERVATION",
            "events": events, "new_live_signals": sum(x["is_new_live_signal"] for x in events),
        }
        snapshot["payload_sha256"] = digest(snapshot)
        atomic_write(self.target / "snapshot.json", snapshot)
        presentation = self.base / "presentation-000.json"
        content = encode([self.row])
        presentation.write_bytes(content.encode())
        manifest = {
            "schema": "A_BROWSER_PRIVATE_INPUT_V1", "strategy": "A_BASE",
            "audience": "EXISTING_CLOUD_OWNER_ONLY", "source_version": "c" * 64,
            "input_header": {"source_version": "c" * 64}, "as_of": day,
            "daily_snapshot_sha256": snapshot["payload_sha256"], "quotes": [],
            "collections": {"episodes": [], "intents": [], "watches": [], "current_daily": [],
                            "presentation": [{"name": presentation.name, "sha256": file_sha(presentation),
                                              "rows": 1, "bytes": len(content.encode())}]},
        }
        atomic_write(self.base / "manifest.json", manifest)
        atomic_write(self.base / "receipt.json", {
            "as_of": day, "manifest_sha256": file_sha(self.base / "manifest.json"),
            "daily_snapshot_sha256": snapshot["payload_sha256"], "source_version": "c" * 64,
        })
        atomic_write(self.root / "latest-run.json", {
            "identity": "NEW_A_CLOUD_DAILY_V1", "strategy": "A_BASE", "detection_executed": True,
            "dry_run": False, "source_sha256": self.source, "latest_session": day,
            "snapshot_file": str(self.target / "snapshot.json"), "bundle_directory": str(self.base),
            "source_version": "c" * 64,
            "snapshot_sha256": snapshot["payload_sha256"], "delayed_recovery": {"test": True} if delayed else None,
        })
        self.target_day = day

    def test_presentation_packing_keeps_eight_thousand_reports_and_does_not_rewrite_base(self):
        from weak_early_beta.new_a import fundamentals as f
        from weak_early_beta.new_a.publisher import PRESENTATION_PART_BYTES

        original = file_sha(self.base / 'manifest.json')
        rows = [dict(self.row, identity='item-' + str(i)) for i in range(8129)]
        reports = {row['identity']: dict(symbol=row['symbol'], signalDate=row['signalDate'],
                                         analysisCutoff=self.cutoff, content='抽出時点' * 150)
                   for row in rows}
        manifest, receipt = f._manifest(self.base)
        folder, version = f._bundle(self.base, manifest, receipt, self.target, rows, reports)
        packed, new_receipt = f._manifest(folder)
        parts = packed['collections']['presentation']
        self.assertTrue(all(65536 < part['bytes'] <= PRESENTATION_PART_BYTES for part in parts[:-1]))
        self.assertLess(len(parts), 250)
        self.assertEqual(f._rows(folder, packed), rows)
        self.assertTrue(all(row['fundamental'] == reports[row['identity']] for row in rows))
        self.assertEqual(packed['daily_snapshot_sha256'], receipt['daily_snapshot_sha256'])
        self.assertEqual(file_sha(self.base / 'manifest.json'), original)
        self.assertEqual(f._bundle(folder, packed, new_receipt, self.target, rows, reports), (folder, version))

    def prepare(self):
        return stage(self.repo, self.runtime, self.target_day, self.start, "prepare", self.cutoff)

    def finish(self, sha=None):
        return stage(self.repo, self.runtime, self.target_day, self.start, "finish", reports_sha256=sha)

    def completed_recovery(self):
        prepared=self.prepare()
        claim_path=Path(prepared['claimPath'])
        (self.runtime/'daily.lock').unlink()
        atomic_write(self.runtime/'daily-latest.json',{'startedAt':self.start,'date':self.day,'ok':True,
                     'completedAt':self.day+'T09:30:00Z'})
        run=read(self.root/'latest-run.json')
        atomic_write(self.root/'latest-publication.json',{'as_of':self.day,'snapshot_sha256':run['snapshot_sha256'],
                     'source_version':run['source_version'],'published':True,'active_readback_verified':True})
        lease={'schema':'NEW_A_COMPLETED_FUNDAMENTAL_RECOVERY_V1','source_commit':'e'*40,'day':self.day,
               'original_daily_started_at':self.start,'completed_daily_sha256':file_sha(self.runtime/'daily-latest.json'),
               'producer_sha256':file_sha(self.root/'latest-run.json'),'claim_sha256':file_sha(claim_path),'token':'fixture'}
        atomic_write(self.runtime/'fundamental-recovery.lock',lease)
        return prepared,file_sha(self.runtime/'fundamental-recovery.lock')

    def test_completed_recovery_keeps_the_original_claim_cutoff_and_never_replays_detection(self):
        prepared,lease=self.completed_recovery()
        claim=read(prepared['claimPath'])
        snapshot=file_sha(self.target/'snapshot.json')
        daily=file_sha(self.runtime/'daily-latest.json')
        with patch('weak_early_beta.new_a.fundamentals.approved_recovery_source',return_value='e'*40):
            again=stage(self.repo,self.runtime,self.day,self.start,'prepare','2026-11-19T00:00:00Z',recovery_sha256=lease)
            self.assertEqual(read(again['claimPath']),claim)
            sha=self.emit_reports(prepared,[self.report(claim['alerts'][0])])
            result=stage(self.repo,self.runtime,self.day,self.start,'finish',reports_sha256=sha,recovery_sha256=lease)
        self.assertTrue(result['ok'])
        self.assertEqual(result['imported'],1)
        self.assertEqual(result['posted'],0)
        self.assertEqual(file_sha(self.target/'snapshot.json'),snapshot)
        self.assertEqual(file_sha(self.runtime/'daily-latest.json'),daily)
        self.assertFalse((self.runtime/'daily.lock').exists())

    def test_completed_recovery_rejects_a_changed_daily_result_claim_or_source(self):
        prepared,lease=self.completed_recovery()
        with patch('weak_early_beta.new_a.fundamentals.approved_recovery_source',return_value='f'*40):
            with self.assertRaisesRegex(ValueError,'frozen run or admission'):
                stage(self.repo,self.runtime,self.day,self.start,'prepare',recovery_sha256=lease)
        with patch('weak_early_beta.new_a.fundamentals.approved_recovery_source',return_value='e'*40):
            Path(prepared['claimPath']).write_text('{}',encoding='utf-8')
            with self.assertRaisesRegex(ValueError,'retained claim'):
                stage(self.repo,self.runtime,self.day,self.start,'prepare',recovery_sha256=lease)
            self.assertFalse((self.root/'fundamentals/verified').exists())

    def test_completed_recovery_never_competes_with_a_new_daily_runner(self):
        _,lease=self.completed_recovery()
        (self.runtime/'daily.lock').write_text('new-owner',encoding='utf-8')
        with patch('weak_early_beta.new_a.fundamentals.approved_recovery_source',return_value='e'*40):
            with self.assertRaisesRegex(ValueError,'frozen run or admission'):
                stage(self.repo,self.runtime,self.day,self.start,'prepare',recovery_sha256=lease)

    def report(self, alert):
        fields = {name: "確認した資料に基づくテスト本文" for name in FIELD_ORDER}
        fields["材料インパクト"] = "様子見：テスト本文"
        fields["開示リンク"] = "・[2026-11-17 テスト開示(15:30)](https://example.com/filing.pdf)"
        fields["Sources"] = "[IR](https://example.com/ir)\n[TDnet](https://example.com/tdnet)"
        return {
            "alertId": alert["alertId"], "symbolCode": alert["symbolCode"],
            "symbolName": alert["symbolName"], "signalDate": alert["signalDate"],
            "analysisCutoff": alert["analysisCutoff"], "auditStatus": "pass",
            "fields": [{"name": name, "value": value} for name, value in fields.items()],
            "disclosures": [{"title": "テスト開示", "publishedAt": "2026-11-17T15:30:00+09:00",
                             "url": "https://example.com/filing.pdf", "contentReviewed": True}],
            "sourceChecks": [{"role": "official_ir", "url": "https://example.com/ir"},
                             {"role": "irbank_or_tdnet", "url": "https://example.com/tdnet"}],
        }

    def emit_reports(self, prepared, reports):
        path = Path(prepared["reportsPath"])
        atomic_write(path, {"reports": reports})
        return file_sha(path)

    def test_exact_audited_analysis_reaches_owner_bundle_and_is_preserved_on_zero_day(self):
        prepared = self.prepare()
        self.assertEqual(prepared["claimed"], 1)
        claim = read(prepared["claimPath"])
        self.assertEqual(claim["rules"], {"model": "gpt-6.1-sol", "reasoningEffort": "xhigh", "destination": "html", "workflow": "premium-legacy-1fa6d89"})
        self.assertEqual(claim["alerts"][0]["eventId"], self.event["event_id"])
        self.assertEqual(claim["alerts"][0]["receivedAt"], "2026-11-18T08:10:00Z")
        report = self.report(claim["alerts"][0])
        sha = self.emit_reports(prepared, [report])
        base_before = file_sha(self.base / "manifest.json")
        snapshot_before = file_sha(self.target / "snapshot.json")
        result = self.finish(sha)
        self.assertEqual((result["status"], result["imported"], result["posted"]), ("COMPLETE", 1, 0))
        applied = read(self.root / "latest-run.json")
        enriched = Path(applied["bundle_directory"])
        self.assertNotEqual(enriched, self.base)
        self.assertEqual(file_sha(self.base / "manifest.json"), base_before)
        self.assertEqual(file_sha(self.target / "snapshot.json"), snapshot_before)
        presentation = read(enriched / "presentation-000.json")[0]
        self.assertEqual(presentation["fundamental"]["identity"], "2026-11-18|3133")
        self.assertEqual(presentation["analysisCutoff"], self.cutoff)
        schema = Path(__file__).resolve().parents[1] / "weak-early-beta-gate/schema/new-a-private.sql"
        db = LocalD1(self.repo / "isolated-d1.sqlite", schema)
        try:
            published = publish_bundle(db, enriched)
            self.assertTrue(published["active_readback_verified"])
            self.assertFalse(published["published"])
            _, stored_manifest = verify_dataset(db, published["dataset_id"])
            self.assertEqual(stored_manifest["daily_snapshot_sha256"], applied["snapshot_sha256"])
            self.assertEqual(stored_manifest["source_version"], applied["source_version"])
        finally:
            db.close()
        self.assertEqual(self.finish(sha), result)
        next_day = "2026-11-19"
        self.build(next_day, [])
        self.assertEqual(self.prepare()["claimed"], 0)
        self.assertEqual(self.finish()["status"], "NO_NEW_SIGNALS")
        retained = Path(read(self.root / "latest-run.json")["bundle_directory"])
        self.assertEqual(read(retained / "presentation-000.json")[0], presentation)

    def test_refuses_wrong_owner_digest_missing_reports_and_later_disclosure(self):
        prepared = self.prepare()
        claim = read(prepared["claimPath"])
        self.emit_reports(prepared, [])
        with self.assertRaisesRegex(ValueError, "after Node"):
            self.finish("f" * 64)
        with self.assertRaisesRegex(ValueError, "exactly match"):
            self.finish(file_sha(prepared["reportsPath"]))
        report = self.report(claim["alerts"][0])
        report["disclosures"][0]["publishedAt"] = "2026-11-18T08:13:42.124Z"
        with self.assertRaisesRegex(ValueError, "post-analysis-start"):
            self.finish(self.emit_reports(prepared, [report]))
        self.assertEqual(read(self.root / "latest-run.json")["bundle_directory"], str(self.base))
        self.assertFalse((self.root / "fundamentals" / "verified").exists())

    def store_historical_ledger(self, profiles):
        directory = self.root / "fundamentals" / "historical"
        staged = directory / "verified-ledger.json"
        atomic_write(staged, {
            "schema": HISTORICAL_SCHEMA, "scope": "owner-presentation",
            "frozen_snapshot_sha256": "a" * 64, "frozen_archive_index_sha256": "b" * 64,
            "frozen_owner_manifest_sha256": "c" * 64, "inventory_sha256": "d" * 64,
            "profiles": profiles,
        })
        sha = file_sha(staged)
        staged.replace(directory / (sha + ".json"))
        atomic_write(directory / "latest.json", {"sha256": sha})
        return sha

    def test_historical_report_is_bound_to_exact_episode_and_daily_input_pin(self):
        episode = "3133|2026-11-18|1"
        self.row["identity"] = episode
        self.build("2026-11-19", [])
        cutoff = self.day + "T16:15:00+09:00"
        report = {
            "identity": "2026-11-18|3133", "signalDate": self.day, "symbol": "3133",
            "analysisCutoff": cutoff, "auditStatus": "pass",
            "fields": [{"label": name, "text": "照合済み資料"} for name in FIELD_ORDER],
        }
        profile = {
            "presentation": report, "company_name": "テスト社", "cutoff": cutoff,
            "report_sha256": "1" * 64, "validation_sha256": "2" * 64, "validator_sha256": "3" * 64,
        }
        historical_sha = self.store_historical_ledger({episode: profile})
        prepared = self.prepare()
        self.assertEqual(prepared["claimed"], 0)
        self.store_historical_ledger({"3133|2026-11-18|2": profile})
        result = self.finish()
        self.assertEqual(result["historical"], {
            "ledgerSha256": historical_sha, "attached": 1, "available": 1,
            "alreadyVerified": 0, "unmatched": 0,
        })
        output = Path(read(self.root / "latest-run.json")["bundle_directory"])
        self.assertEqual(read(output / "presentation-000.json")[0]["fundamental"], report)
        self.assertEqual(self.finish(), result)
        self.build("2026-11-20", [])
        self.prepare()
        result = self.finish()
        self.assertEqual(result["historical"]["attached"], 0)
        self.assertEqual(result["historical"]["unmatched"], 1)

    def test_historical_hash_mismatch_cannot_change_owner_bundle(self):
        self.build("2026-11-19", [])
        sha = self.store_historical_ledger({})
        self.prepare()
        path = self.root / "fundamentals" / "historical" / (sha + ".json")
        path.write_text("{}", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "historical fundamental ledger changed"):
            self.finish()
        self.assertEqual(read(self.root / "latest-run.json")["bundle_directory"], str(self.base))
        (self.runtime / "daily.lock").write_text("other-owner", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "lock owner"):
            self.prepare()

    def test_refuses_old_or_delayed_detection_before_claim(self):
        run_path = self.root / "latest-run.json"
        run = read(run_path)
        atomic_write(run_path, {**run, "delayed_recovery": {"fixture": True}})
        with self.assertRaisesRegex(ValueError, "same-day ordinary"):
            self.prepare()
        self.assertFalse((self.target / "fundamental-analysis").exists())

    def replace_presentation(self, folder, rows):
        manifest = read(folder / "manifest.json")
        content = encode(rows)
        part = folder / "presentation-000.json"
        part.write_text(content, encoding="utf-8")
        manifest["collections"]["presentation"] = [{
            "name": part.name, "sha256": file_sha(part), "rows": len(rows),
            "bytes": len(content.encode()),
        }]
        (folder / "manifest.json").write_bytes(encode(manifest).encode())
        receipt = read(folder / "receipt.json")
        atomic_write(folder / "receipt.json", {**receipt, "manifest_sha256": file_sha(folder / "manifest.json")})

    def local_owner(self):
        schema = Path(__file__).resolve().parents[1] / "weak-early-beta-gate/schema/new-a-private.sql"
        db = LocalD1(self.repo / "owner.sqlite", schema)
        self.addCleanup(db.close)
        return db

    def test_missing_claim_cannot_publish_even_with_a_forged_complete_flag(self):
        run_path = self.root / "latest-run.json"
        before = read(run_path)
        atomic_write(run_path, {**before, "fundamentals": {"status": "COMPLETE", "imported": 1}})
        old_publication = {"as_of": "2026-11-17", "published": True, "snapshot_sha256": "1" * 64}
        atomic_write(self.root / "latest-publication.json", old_publication)
        snapshot_sha = file_sha(self.target / "snapshot.json")
        base_sha = file_sha(self.base / "manifest.json")
        with patch("weak_early_beta.new_a.cli.publish_bundle", side_effect=AssertionError("Remote write forbidden")):
            receipt = publish(self.root, object())
        self.assertEqual(receipt["status"], "WAITING_FOR_FUNDAMENTALS")
        self.assertEqual(receipt["verified"], 0)
        self.assertEqual(read(self.root / "latest-publication.json"), old_publication)
        self.assertEqual(file_sha(self.target / "snapshot.json"), snapshot_sha)
        self.assertEqual(file_sha(self.base / "manifest.json"), base_sha)
        self.assertFalse((self.root / "notification-outbox.sqlite").exists())

    def test_all_receipt_fields_and_each_current_body_are_revalidated(self):
        prepared = self.prepare()
        self.finish(self.emit_reports(prepared, [self.report(read(prepared["claimPath"])["alerts"][0])]))
        run = read(self.root / "latest-run.json")
        positive = self.root / "fundamentals/verified" / (self.day + ".json")
        original = read(positive)
        mutations = {
            "model": "unapproved-model", "reasoningEffort": "low", "schema": "other",
            "snapshotSha256": "0" * 64, "sha256": "0" * 64,
            "reports": [], "presentation": {},
        }
        with patch("weak_early_beta.new_a.cli.publish_bundle", side_effect=AssertionError("Remote write forbidden")):
            for field, value in mutations.items():
                with self.subTest(field=field):
                    atomic_write(positive, {**original, field: value})
                    receipt = publish(self.root, object())
                    self.assertFalse(receipt["ready"])
                    self.assertEqual(receipt["status"], "WAITING_FOR_FUNDAMENTALS")
                    self.assertEqual(read(self.root / "latest-run.json"), run)
        atomic_write(positive, original)
        self.assertTrue(publication_readiness(self.root, run)["ready"])
        folder = Path(run["bundle_directory"])
        original_rows = read(folder / "presentation-000.json")
        from copy import deepcopy
        for field, value in [("symbol", "9999"), ("signalDate", "2026-11-17"),
                             ("analysisCutoff", "2026-11-18T09:00:00Z"), ("fundamental", None)]:
            with self.subTest(presentation_field=field):
                rows = deepcopy(original_rows)
                rows[0][field] = value
                self.replace_presentation(folder, rows)
                self.assertFalse(publication_readiness(self.root, run)["ready"])
        self.replace_presentation(folder, original_rows)
        self.assertTrue(publication_readiness(self.root, run)["ready"])

    def test_partial_two_symbol_receipt_never_publishes_a_complete_subset(self):
        extra = {**self.event, "symbol": "9999", "episode_id": "other", "event_id": "d" * 64}
        self.build("2026-11-19", [])
        self.build("2026-11-20", [
            {**self.event, "session": "2026-11-20", "candidate_date": "2026-11-20"},
            {**extra, "session": "2026-11-20", "candidate_date": "2026-11-20"},
        ])
        rows = [{**self.row, "signalDate": self.target_day, "identity": f"3133|{self.target_day}|test-episode"},
                {**self.row, "symbol": "9999", "signalDate": self.target_day,
                 "identity": f"9999|{self.target_day}|other"}]
        self.replace_presentation(self.base, rows)
        prepared = self.prepare()
        alerts = read(prepared["claimPath"])["alerts"]
        self.finish(self.emit_reports(prepared, [self.report(alert) for alert in alerts]))
        positive = self.root / "fundamentals/verified" / (self.target_day + ".json")
        partial = read(positive)
        partial["reports"].pop()
        partial["sha256"] = digest({key: value for key, value in partial.items() if key != "sha256"})
        atomic_write(positive, partial)
        with patch("weak_early_beta.new_a.cli.publish_bundle", side_effect=AssertionError("Remote write forbidden")):
            receipt = publish(self.root, object())
        self.assertEqual((receipt["required"], receipt["verified"], receipt["ready"]), (2, 0, False))
        self.assertFalse((self.root / "latest-publication.json").exists())

    def test_completed_receipt_uses_original_claim_name_and_ignores_stale_held_metadata(self):
        self.row.update(companyName="", nameStatus="NAME_UNVERIFIED")
        self.replace_presentation(self.base, [self.row])
        prepared = self.prepare()
        claim = read(prepared["claimPath"])
        self.assertEqual(claim["alerts"][0]["symbolName"], "")
        claim_sha = file_sha(prepared["claimPath"])
        self.finish(self.emit_reports(prepared, [self.report(claim["alerts"][0])]))
        run = read(self.root / "latest-run.json")
        folder = Path(run["bundle_directory"])
        rows = read(folder / "presentation-000.json")
        rows[0].update(companyName="正式な参照社名", nameStatus="CURRENT_SOURCE_REFERENCE_NOT_HISTORICAL_NAME")
        self.replace_presentation(folder, rows)
        atomic_write(self.root / "latest-run.json", {**run, "fundamentals": {"status": "HELD", "imported": 0}})
        run = read(self.root / "latest-run.json")
        ready = publication_readiness(self.root, run)
        self.assertEqual((ready["status"], ready["verified"], ready["ready"]), ("COMPLETE", 1, True))
        receipt = publish(self.root, self.local_owner())
        self.assertTrue(receipt["active_readback_verified"])
        self.assertEqual(file_sha(prepared["claimPath"]), claim_sha)

    def test_clean_zero_without_a_claim_publishes_and_preserves_past_analysis(self):
        prepared = self.prepare()
        self.finish(self.emit_reports(prepared, [self.report(read(prepared["claimPath"])["alerts"][0])]))
        prior = read(Path(read(self.root / "latest-run.json")["bundle_directory"]) / "presentation-000.json")[0]
        prior_sha = file_sha(self.root / "fundamentals/verified" / (self.day + ".json"))
        self.build("2026-11-19", [])
        ready = publication_readiness(self.root, read(self.root / "latest-run.json"))
        self.assertEqual((ready["required"], ready["verified"], ready["status"]), (0, 0, "NO_NEW_SIGNALS"))
        receipt = publish(self.root, self.local_owner())
        self.assertTrue(receipt["active_readback_verified"])
        run = read(self.root / "latest-run.json")
        self.assertEqual(read(Path(run["bundle_directory"]) / "presentation-000.json")[0], prior)
        self.assertFalse((self.target / "fundamental-analysis/claim.json").exists())
        self.assertEqual(file_sha(self.root / "fundamentals/verified" / (self.day + ".json")), prior_sha)

    def test_held_research_preserves_prior_inputs_and_never_publishes(self):
        self.row["identity"] = f"3133|{self.day}|1"
        new_day = "2026-11-19"
        new_event = {**self.event, "symbol": "9999", "session": new_day,
                     "candidate_date": new_day, "episode_id": "new-episode", "event_id": "d" * 64}
        self.build(new_day, [new_event])
        new_row = {**self.row, "identity": f"9999|{new_day}|new-episode", "symbol": "9999",
                   "signalDate": new_day, "companyName": "新しいテスト社"}
        self.replace_presentation(self.base, [self.row, new_row])
        cutoff = self.day + "T16:15:00+09:00"
        old_report = {"identity": self.day + "|3133", "signalDate": self.day, "symbol": "3133",
                      "analysisCutoff": cutoff, "auditStatus": "pass",
                      "fields": [{"label": name, "text": "以前の検証済み本文"} for name in FIELD_ORDER]}
        self.store_historical_ledger({self.row["identity"]: {
            "presentation": old_report, "company_name": "テスト社", "cutoff": cutoff,
            "report_sha256": "1" * 64, "validation_sha256": "2" * 64, "validator_sha256": "3" * 64,
        }})
        prepared = self.prepare()
        self.assertEqual(prepared["claimed"], 1)
        claim_sha = file_sha(prepared["claimPath"])
        snapshot_sha = file_sha(self.target / "snapshot.json")
        base_sha = file_sha(self.base / "manifest.json")
        (self.runtime / "daily.lock").unlink()
        before = read(self.root / "latest-run.json")
        with patch("weak_early_beta.new_a.fundamentals.stage", side_effect=AssertionError("No new research")):
            receipt = publish(self.root, self.local_owner())
        self.assertEqual(read(self.root / "latest-run.json"), before)
        self.assertEqual(receipt["status"], "WAITING_FOR_FUNDAMENTALS")
        self.assertFalse(receipt["published"])
        self.assertFalse((self.root / "latest-publication.json").exists())
        self.assertEqual(receipt["snapshot_sha256"], before["snapshot_sha256"])
        self.assertEqual(file_sha(prepared["claimPath"]), claim_sha)
        self.assertEqual(file_sha(self.target / "snapshot.json"), snapshot_sha)
        self.assertEqual(file_sha(self.base / "manifest.json"), base_sha)
        self.assertFalse((self.root / "fundamentals/verified").exists())
        self.assertFalse((self.root / "notification-outbox.sqlite").exists())

    def test_successful_analysis_publication_and_republication_do_not_change_its_generation(self):
        prepared = self.prepare()
        sha = self.emit_reports(prepared, [self.report(read(prepared["claimPath"])["alerts"][0])])
        self.finish(sha)
        before = read(self.root / "latest-run.json")
        db = self.local_owner()
        initial = publish(self.root, db)
        first_run = read(self.root / "latest-run.json")
        again = publish(self.root, db)
        self.assertEqual(first_run, read(self.root / "latest-run.json"))
        self.assertEqual(first_run["bundle_directory"], before["bundle_directory"])
        self.assertEqual(first_run["source_version"], before["source_version"])
        self.assertEqual(initial["revision"], again["revision"])
        self.assertTrue(again["same_dataset_replay"])

    def test_conflicting_attached_analysis_is_not_overwritten_by_a_cache(self):
        prepared = self.prepare()
        self.finish(self.emit_reports(prepared, [self.report(read(prepared["claimPath"])["alerts"][0])]))
        run = read(self.root / "latest-run.json")
        folder = Path(run["bundle_directory"])
        rows = read(folder / "presentation-000.json")
        rows[0]["fundamental"]["fields"][0]["text"] = "矛盾する別の本文"
        self.replace_presentation(folder, rows)
        with self.assertRaisesRegex(ValueError, "overwrite other presentation evidence"):
            retain_verified_for_publication(self.root, run)
        self.assertEqual(run, read(self.root / "latest-run.json"))

    def test_invalid_retained_history_blocks_publication_without_erasing_previous_data(self):
        self.build("2026-11-19", [])
        sha = self.store_historical_ledger({})
        (self.root / "fundamentals/historical" / (sha + ".json")).write_text("{}", encoding="utf-8")
        run = read(self.root / "latest-run.json")
        with self.assertRaisesRegex(ValueError, "historical fundamental ledger changed"):
            publish(self.root, self.local_owner())
        self.assertEqual(run, read(self.root / "latest-run.json"))
        self.assertFalse((self.root / "latest-publication.json").exists())


if __name__ == "__main__":
    unittest.main()
