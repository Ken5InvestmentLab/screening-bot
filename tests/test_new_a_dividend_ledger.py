import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import subprocess

from weak_early_beta.new_a.dividend_ledger import observe, prepare_payments, save_observations
from weak_early_beta.new_a.dividend_updates import DividendLookupError
from weak_early_beta.new_a.files import atomic_write, file_sha, read


class TestDividendLedger(unittest.TestCase):
    def test_split_timing(self):
        import pandas as pd
        df = pd.DataFrame({"dividends": [0, 7.5, 0], "stock_splits": [0, 3, 2]})
        days = pd.DatetimeIndex(["2026-12-25", "2026-12-28", "2027-01-04"])
        self.assertEqual(observe("7777.T", df, days, "2027-01-04"), [["7777", "2026-12-28", 15]])
        self.assertEqual(observe("7777.T", df, days, "2026-12-25"), [])

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.base = self.root / ".cache/weak_early_beta/dividends"
        self.source = self.root / "manifest.json"
        self.part = self.root / "part.json"
        atomic_write(self.part, [{"symbol":"1234","trigger_date":"2026-12-28"}])
        self.desc = dict(name=self.part.name, rows=1, bytes=self.part.stat().st_size, sha256=file_sha(self.part))
        self.obs = [["1234","2026-12-30",16], ["5678","2026-12-30",18], ["1234","2026-12-29",10]]
        self.event = dict(symbol="1234",name="企業名",ex="2026-12-30",pub="2027-02-04",
                          pay="2027-03-01",yen=16.0,source="issuer")
        self.save("2026-12-30","a",self.obs)

    def save(self, day, key, rows):
        self.manifest = dict(as_of=day,source_version=key*64, input_header={"calendar":sorted({
            "2026-12-28", "2026-12-29", "2026-12-30", day})},collections={"intents":[self.desc]})
        atomic_write(self.source, self.manifest)
        save_observations(self.root, day, rows)
        self.file = self.base / "generations" / (key*64 + ".json")

    def build(self):
        prepare_payments(self.root, self.root)
        return read(self.file)

    @patch("weak_early_beta.new_a.dividend_updates.lookup_payment")
    def test_pending_recovery_and_consumer(self, lookup):
        lookup.return_value = None
        self.assertEqual(len(self.build()["pending"]), 1)
        self.assertEqual(lookup.call_count, 1)
        lookup.side_effect = DividendLookupError("unverified")
        self.save("2027-02-03", "b", [])
        self.assertEqual(self.build()["payments"], [])
        lookup.side_effect = None
        lookup.return_value = self.event
        self.save("2027-02-04", "c", [])
        self.assertEqual(self.build()["payments"], [])
        self.save("2027-03-01", "d", [])
        self.assertEqual(self.build()["payments"], [self.event])
        self.assertEqual(self.build()["payments"], [self.event])
        self.assertEqual(lookup.call_count, 4)
        self.save("2027-03-02", "e", [])
        self.assertEqual(self.build()["payments"], [self.event])
        self.assertEqual(lookup.call_count, 4)
        src = Path(__file__).resolve().parents[1] / "weak-early-beta-gate/scripts/dividends.cjs"
        code = "const m=require(process.argv[2]);console.log(JSON.stringify(require(process.argv[1]).paymentsFor(m,m.input_header.calendar,process.argv[3])))"
        actual = json.loads(subprocess.check_output(["node", "-e", code, str(src), str(self.source), str(self.file.parent)]))
        self.assertEqual(actual, [{k:self.event[k] for k in ("symbol","ex","pay","yen","name")}])

    def test_manifest_integrity(self):
        atomic_write(self.part, [])
        with self.assertRaisesRegex(ValueError, "source mismatch"):
            self.build()
        self.assertFalse(self.file.exists())

    def test_seed_matches_issuer_data(self):
        seed = read(Path(__file__).resolve().parents[1] / "weak-early-beta-gate/scripts/dividend-history.json")
        self.assertEqual(len({(r["symbol"],r["ex"]) for r in seed}), len(seed))
        self.assertTrue(all(r["ex"] < r["pub"] <= r["pay"] and r["yen"] > 0 and
                            r["source"].startswith("https://www2.jpx.co.jp/disc/"+r["symbol"]+"0/") for r in seed))
        self.assertTrue(any(r["symbol"]=="7520" and r["pay"]=="2023-05-26" and r["yen"]==55 for r in seed))
