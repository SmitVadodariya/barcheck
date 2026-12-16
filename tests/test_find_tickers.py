import csv
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
STAMP = "2026-01-05"


class TickerLookupTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.file = Path(temp.name) / "tickers.csv"

    def write(self, rows):
        with self.file.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(("venue", "symbol", "name", "as_of"))
            writer.writerows(rows)

    def cli(self, *args):
        return subprocess.run(
            [sys.executable, str(HERE / "find_tickers.py"), *map(str, args)],
            capture_output=True, text=True, check=False,
        )

    def test_demo_labels_both_venues_and_reports_truncation(self):
        result = self.cli("alpha", "--demo", "--limit", "1")
        self.assertEqual(result.returncode, 0, result.stderr)
        body = json.loads(result.stdout)
        self.assertEqual(body["catalog_kind"], "synthetic_example")
        self.assertEqual(body["total_matches"], 2)
        self.assertTrue(body["truncated"])
        self.assertEqual(body["matches"][0]["venue"], "XDEMO-EQUITY")

    def test_searches_vendor_names_and_preserves_exact_unicode_and_spaces(self):
        key = ("Example Feed", "試験   26C")
        self.write([(*key, "Example Option", STAMP), ("Other Venue", key[1], "Other name", STAMP)])
        for query, flags in [("example option", ()), (key[1], ("--exact", "--venue", key[0]))]:
            result = self.cli(query, "--catalog", self.file, *flags)
            self.assertEqual(result.returncode, 0, result.stderr)
            body = json.loads(result.stdout)
            self.assertEqual(body["catalog_kind"], "user_supplied")
            self.assertEqual(body["as_of"], STAMP)
            self.assertEqual(body["total_matches"], 1)
            self.assertEqual((body["matches"][0]["venue"], body["matches"][0]["symbol"]), key)

    def test_exact_case_sensitive_and_no_match_is_not_operational_error(self):
        self.write([("X", "BTC/USD", "Pair", STAMP)])
        result = self.cli("btc/usd", "--catalog", self.file, "--exact")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(json.loads(result.stdout)["matches"], [])
        self.assertEqual(self.cli("btc/usd", "--catalog", self.file).returncode, 0)

    def test_rejects_bad_rows_even_if_not_selected(self):
        row = ("X", "BTC/USD", "Pair", STAMP)
        for bad in (row, ("Y", "ABC", "Example", "2026-01-06"),
                    ("Y", "ABC", "Example", "2026-02-29"), ("Y", "ABC\u200d", "Example", STAMP)):
            with self.subTest(bad=bad):
                self.write([row, bad])
                result = self.cli("BTC/USD", "--catalog", self.file, "--venue", "X")
                self.assertEqual(result.returncode, 2)
                self.assertFalse(result.stdout)
                self.assertIn("line 3:", result.stderr)

    def test_catalog_or_demo_required_and_bad_file_fails_cleanly(self):
        self.assertEqual(self.cli("ALPHA").returncode, 2)
        self.assertEqual(self.cli("ALPHA", "--demo", "--limit", "0").returncode, 2)
        self.file.write_bytes(b"\xff")
        result = self.cli("ALPHA", "--catalog", self.file)
        self.assertEqual(result.returncode, 2)
        self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
