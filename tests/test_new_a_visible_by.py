"""Forward projection checks only. Independent archive and origin checks run in the host resolver."""

from copy import deepcopy
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from weak_early_beta.historical_fundamentals import (
    FIELD_ORDER, detection_cutoff, validate_forward_report, validate_historical_report,
)


URL = "https://www.look-holdings.jp/irinfo/monthly/pdf/261210.pdf"
LABEL = "2026-12-10付 月次売上概況（11月度）〔12月26日までに公開確認・掲載日不明〕(時刻記載なし)"


class ReviewedVisibilityTests(unittest.TestCase):
    def setUp(self):
        self.claim = {
            "alertId": "fixture", "symbolCode": "8029", "signalType": "WEAK_EARLY_BETA",
            "signalDate": "2026-12-28", "analysisCutoff": "2026-12-28T08:58:44.710Z",
        }
        item = {
            "title": "月次売上概況（11月度）", "url": URL, "contentReviewed": True,
            "contentSha256": "e5e88daa31917f720d675c34b269dc742d49ce8d76585b30cc8bce1a9dffe5ae",
            "reviewedPageCount": 1, "totalPageCount": 1,
            "publicationSourceUrl": "https://www.look-holdings.jp/irinfo/monthly/",
            "issuerIdentityProfile": {"url": "https://www.look-holdings.jp/company/profile.html",
                                      "formalName": "株式会社ルックホールディングス"},
            "documentDate": "2026-12-10", "publicationDateKnown": False, "publicationTimeKnown": False,
            "verifiedVisibleBy": {
                "format": "issuer-reviewed-public-by-v1",
                "acquiredUtcDay": "2026-12-25", "exclusiveUpperBoundUtc": "2026-12-26T00:00:00.000Z",
                "latestDayJst": "2026-12-26", "historicalPdfSha256": None,
                "materialSha256": "bfccd72fc100b672c1c591d180ecc42842983721d6bfe1d3e378b134498c0618",
                "captureSha256": "4e2cb8c1be88933609a8aa268434239e5ba976b1d32cd6ff02130532aa94d4bd",
            },
        }
        fields = {"開示リンク": f"[{LABEL}]({URL})", "Sources": "[資料](https://issuer.example/) [一覧](https://exchange.example/)"}
        self.report = {
            **self.claim, "symbolName": "ルックホールディングス", "auditStatus": "pass",
            "fields": [{"name": k, "value": fields.get(k, "検証用")} for k in FIELD_ORDER],
            "disclosures": [item],
            "sourceChecks": [{"role": "official_ir", "url": "https://issuer.example/"},
                             {"role": "irbank_or_tdnet", "url": "https://exchange.example/"}],
        }

    def check_report(self, report):
        return validate_forward_report(report, self.claim, html_only=True)

    def test_exact_observation_shape_has_no_publication_date(self):
        self.assertEqual(self.check_report(self.report), "2026-12-28|8029")
        self.assertNotIn("publishedAt", self.report["disclosures"][0])

    def test_no_historical_or_non_html_reuse(self):
        with self.assertRaises(ValueError):
            validate_forward_report(self.report, self.claim)
        self.report["analysisCutoff"] = detection_cutoff(self.report["signalDate"])
        with self.assertRaises(ValueError):
            validate_historical_report(self.report)

    def test_cutoff_day_must_be_later_in_japan(self):
        for cutoff in ["2026-12-26T14:59:59.999Z", "2026-12-24T14:01:00Z", "2027-01-25T00:00:00+09:00"]:
            self.claim["analysisCutoff"] = self.report["analysisCutoff"] = cutoff
            with self.subTest(cutoff=cutoff), self.assertRaises(ValueError):
                self.check_report(self.report)
        self.claim["analysisCutoff"] = self.report["analysisCutoff"] = "2026-12-26T15:00:00Z"
        self.assertEqual(self.check_report(self.report), "2026-12-28|8029")

    def test_reject_changed_original_and_publication_assertions(self):
        for key, value in {"publishedAt": "2026-12-10", "publishedAtPrecision": "date_only", "contentReviewed": 1,
                           "documentDate": "2026-12-09", "totalPageCount": True, "contentSha256": "a" * 64,
                           "title": "別版", "publicationDateKnown": True, "publicationTimeKnown": True,
                           "url": URL + "?other", "verifiedVisibleBy": None}.items():
            changed = deepcopy(self.report)
            changed["disclosures"][0][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.check_report(changed)
        changed = deepcopy(self.report)
        del changed["disclosures"][0]["verifiedVisibleBy"]
        changed["disclosures"][0].update(publishedAt="2026-12-10", publishedAtPrecision="date_only")
        with self.assertRaises(ValueError):
            self.check_report(changed)

    def test_reject_wrong_bound_or_history(self):
        for key, value in {"latestDayJst": "2026-12-25", "historicalPdfSha256": "a" * 64,
                           "acquiredUtcDay": "2026-12-24", "captureSha256": "b" * 64, "materialSha256": "c" * 64,
                           "exclusiveUpperBoundUtc": "2026-12-25T00:00:00Z"}.items():
            changed = deepcopy(self.report)
            changed["disclosures"][0]["verifiedVisibleBy"][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.check_report(changed)

    def test_reject_wrong_company_label_duplicate_or_hidden_clock(self):
        changed = deepcopy(self.report)
        changed["symbolName"] = "別会社"
        with self.assertRaises(ValueError):
            self.check_report(changed)
        changed = deepcopy(self.report)
        changed["disclosures"].append(changed["disclosures"][0])
        with self.assertRaises(ValueError):
            self.check_report(changed)
        for phrase in ["掲載日不明", "までに公開確認", "時刻記載なし"]:
            changed = deepcopy(self.report)
            field = next(f for f in changed["fields"] if f["name"] == "開示リンク")
            field["value"] = field["value"].replace(phrase, "15:31")
            with self.subTest(phrase=phrase), self.assertRaises(ValueError):
                self.check_report(changed)

    def test_forward_only_html_sidecar_has_no_delivery_or_save_permission(self):
        script = Path(__file__).resolve().parents[1] / "weak_early_beta/scripts/post_historical_snapshot.mjs"
        self.claim["symbolName"] = self.report["symbolName"]
        next(f for f in self.report["fields"] if f["name"] == "材料インパクト")["value"] = "様子見：検証用"
        with TemporaryDirectory() as tmp:
            state, report_path = Path(tmp, "state.json"), Path(tmp, "report.json")

            def invoke(claim, draft, *flags):
                original = json.dumps({"claims": {"fixture": claim}}).encode()
                state.write_bytes(original)
                report_path.write_text(json.dumps({"reports": [draft]}), encoding="utf-8")
                result = subprocess.run(
                    ["node", str(script), "--state", str(state), "--input", str(report_path), *flags],
                    cwd=tmp, capture_output=True, timeout=30, check=False,
                )
                self.assertEqual(state.read_bytes(), original)
                return result

            flags = ("--save-only", "--dry-run")
            accepted = invoke(self.claim, self.report, *flags)
            self.assertEqual(accepted.returncode, 0, accepted.stderr)
            self.assertTrue(json.loads(accepted.stdout)["dryRun"])
            for missing in ["--dry-run", "--save-only"]:
                rejected = invoke(self.claim, self.report, missing)
                self.assertNotEqual(rejected.returncode, 0)
                self.assertIn(b"requires a forward HTML dry-run", rejected.stderr)
            for bad in ("date", "clock", "same-day", "wrong-issuer", "title", "hash", "historical"):
                claim, report = deepcopy(self.claim), deepcopy(self.report)
                item = report["disclosures"][0]
                if bad == "date":
                    item["publishedAt"] = "2026-12-10"
                elif bad == "clock":
                    item["publicationTimeKnown"] = True
                elif bad == "same-day":
                    claim["analysisCutoff"] = report["analysisCutoff"] = "2026-12-26T19:00:00+09:00"
                elif bad == "wrong-issuer":
                    claim["symbolName"] = "別会社"
                elif bad == "title":
                    field = next(f for f in report["fields"] if f["name"] == "開示リンク")
                    field["value"] = field["value"].replace("掲載日不明", "初出日")
                elif bad == "hash":
                    item["verifiedVisibleBy"]["captureSha256"] = "1" * 64
                elif bad == "historical":
                    claim["signalType"] = "HISTORICAL"
                    claim["receivedAt"] = report["analysisCutoff"] = detection_cutoff(report["signalDate"])
                with self.subTest(bad=bad):
                    self.assertNotEqual(invoke(claim, report, *flags).returncode, 0)
