"""An undated original must retain the host's independent evidence throughout HTML registration."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from weak_early_beta.historical_fundamentals import (
    FIELD_ORDER, validate_forward_report, validate_forward_reports, validate_historical_report,
)
from weak_early_beta.new_a.files import digest
from weak_early_beta.new_a.fundamentals import _history, _receipt


class ReviewedDataTests(unittest.TestCase):
    def setUp(self):
        self.alert = dict(alertId="new-issuer", symbolCode="1777", symbolName="試験発行元", signalType="WEAK_EARLY_BETA",
                          episodeIdentity="test-episode", signalDate="2026-12-28", analysisCutoff="2026-12-28T08:58:44.710Z")
        self.claim = dict(claimId="1"*64, claimedCount=1, alerts=[self.alert], snapshotSha256="2"*64)
        url = "https://example.org/ir/nov.pdf"
        label = "2026-12-10付 月例発表〔2026-12-26までに公開確認・掲載日不明〕(時刻記載なし)"
        fields = {"開示リンク": f"[{label}]({url})", "Sources": "[会社](https://example.org/ir/) [適時開示](https://td.example.org/)",
                  "材料インパクト": "様子見：対象月の売上を公表"}
        self.item = dict(
            title="月例発表", url=url, contentReviewed=True, contentSha256="3"*64, reviewedPageCount=2, totalPageCount=2,
            issuerIdentityProfile={"url": "https://example.org/profile/", "formalName": "株式会社試験発行元"},
            publicationSourceUrl="https://example.org/ir/", documentDate="2026-12-10",
            publicationDateKnown=False, publicationTimeKnown=False, verifiedVisibleBy={
                "format": "issuer-reviewed-public-by-v2", "acquiredUtcDay": "2026-12-25",
                "exclusiveUpperBoundUtc": "2026-12-26T00:00:00.000Z", "latestDayJst": "2026-12-26",
                "historicalPdfSha256": None, "captureSha256": "4"*64, "materialSha256": "5"*64})
        self.report = {**self.alert, "auditStatus": "pass", "disclosures": [self.item],
                       "fields": [{"name": k, "value": fields.get(k, "検証用")} for k in FIELD_ORDER],
                       "sourceChecks": [{"role": "official_ir", "url": "https://example.org/ir/"},
                                        {"role": "irbank_or_tdnet", "url": "https://td.example.org/"}]}
        self.doc = dict(
            alertId=self.alert["alertId"], symbolCode="1777", symbolName=self.alert["symbolName"],
            analysisCutoff=self.alert["analysisCutoff"], cutoffSource="IMMUTABLE_CLAIM", url=url,
            documentSha256=self.item["contentSha256"], label=label, disclosure=deepcopy(self.item), integratedOriginal=False,
            verificationMethod="HOST_REVIEWED_ISSUER_DATA", publication=dict(
                documentDate="2026-12-10", publicationDateKnown=False, publicationTimeKnown=False,
                historicalPdfSha256=None, verifiedVisibleBy=deepcopy(self.item["verifiedVisibleBy"]),
                reviewSha256="6"*64, listingSha256="7"*64, profileSha256="8"*64, extractionSha256="9"*64))
        self.review = {"claimId": self.claim["claimId"], "proofSha256": "a"*64, "documents": [self.doc]}

    def project(self):
        return validate_forward_reports(self.claim, [self.report], html_only=True, issuer_review=self.review)

    def test_does_not_accept_a_report_or_legacy_flow_alone(self):
        self.assertEqual(self.project(), ["2026-12-28|1777"])
        self.report["issuerReview"] = self.review
        with self.assertRaises(ValueError):
            validate_forward_report(self.report, self.alert, html_only=True)
        with self.assertRaises(ValueError):
            validate_forward_reports(self.claim, [self.report], issuer_review=self.review)
        with self.assertRaises(ValueError):
            validate_historical_report(self.report)

    def test_foreign_proof_changed_cutoff_hash_label_or_issuer_fails(self):
        for target, field, value in (
            (self.review, "documents", [self.doc, self.doc]), (self.review, "claimId", "f"*64),
            (self.doc, "symbolCode", "1111"), (self.doc, "analysisCutoff", "2026-12-29T10:00:00Z"),
            (self.doc, "documentSha256", "b"*64), (self.doc, "label", "借用"), (self.item, "contentReviewed", 1),
            (self.item, "title", "別の資料"), (self.item, "publishedAt", "2026-12-10"), (self.item, "totalPageCount", 1),
            (self.doc["publication"], "historicalPdfSha256", "1"*64), (self.doc["publication"], "reviewSha256", "bad"),
        ):
            with self.subTest(field=field):
                before = target.copy()
                target[field] = value
                with self.assertRaises(ValueError):
                    self.project()
                target.clear()
                target.update(before)

    def test_same_jst_day_and_invented_precision_are_rejected_even_with_a_matching_projection(self):
        for when in ["2026-12-26T23:59:58+09:00", "2026-12-25T06:00:00Z"]:
            self.alert["analysisCutoff"] = self.report["analysisCutoff"] = self.doc["analysisCutoff"] = when
            with self.assertRaises(ValueError):
                self.project()
        self.setUp()
        for item in (self.item, self.doc["disclosure"], self.doc["publication"]):
            item["verifiedVisibleBy"]["exclusiveUpperBoundUtc"] = "2026-12-25T05:00:00.000Z"
        with self.assertRaises(ValueError):
            self.project()

    def test_verified_history_rechecks_the_bound_without_refetching(self):
        snapshot = {"payload_sha256": self.claim["snapshotSha256"]}
        saved = _receipt("2026-12-28", snapshot, self.claim, [self.report], self.review)
        with TemporaryDirectory() as temp:
            root = Path(temp)
            f = root/"fundamentals/verified/2026-12-28.json"
            f.parent.mkdir(parents=True)
            f.write_text(json.dumps(saved), encoding="utf8")
            self.assertEqual(_history(root, "2026-12-28"), saved["presentation"])
            self.assertEqual(len(saved["presentation"]["test-episode"]["fields"]), 7)
            saved.pop("issuerReview")
            saved.pop("sha256")
            saved["sha256"] = digest(saved)
            f.write_text(json.dumps(saved), encoding="utf8")
            with self.assertRaises(ValueError):
                _history(root, "2026-12-28")

    def test_sidecar_accepts_only_the_exact_forward_html_preview(self):
        script = Path(__file__).resolve().parents[1]/"weak_early_beta/scripts/post_historical_snapshot.mjs"
        with TemporaryDirectory() as temp:
            root = Path(temp)
            state, draft = root/"state.json", root/"report.json"
            draft.write_text(json.dumps({"reports": [self.report]}), encoding="utf8")

            def preview(**extra):
                state.write_text(json.dumps({"claims": {self.alert["alertId"]: self.alert}, **extra}), encoding="utf8")
                return subprocess.run(["node", str(script), "--dry-run", "--save-only", "--input", str(draft),
                                       "--state", str(state)], capture_output=True, timeout=25)

            self.assertNotEqual(preview().returncode, 0)
            verified = preview(issuerReview=self.review)
            self.assertEqual(verified.returncode, 0, verified.stderr)
            self.assertTrue(json.loads(verified.stdout)["dryRun"])
            self.doc["label"] += "x"
            self.assertNotEqual(preview(issuerReview=self.review).returncode, 0)
