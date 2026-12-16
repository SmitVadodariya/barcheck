import io
import json
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from email.message import Message
from pathlib import Path
from unittest.mock import patch

import sec_catalog as sec

HERE = Path(__file__).resolve().parents[1]
STAMP = "Mon, 14 Dec 2026 19:12:14 GMT"
NOW = datetime(2026, 12, 16, 8, 35, 16, tzinfo=timezone.utc)


def data(*extra):
    source = [[320193, "Apple Inc.", "AAPL", "Nasdaq"], [1, "Example filer", "ZZZ", None]]
    return json.dumps({"fields": sec.FIELDS, "data": source + list(extra)}).encode()


class SecCatalogTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.cache = Path(temp.name) / "test.json.gz"

    def cli(self, *args):
        return subprocess.run([sys.executable, str(HERE / "find_tickers.py"), *map(str, args)],
                              capture_output=True, text=True, check=False)

    def test_bundled_actual_catalog_loads_with_provenance(self):
        result = self.cli("AAPL", "--bundled-sec", "--venue", "Nasdaq", "--exact")
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["catalog_kind"], "bundled_sec")
        self.assertEqual(report["source_url"], sec.SOURCE)
        self.assertGreaterEqual(report["catalog_rows"], sec.MIN_ROWS)
        self.assertEqual(report["matches"], [{"name": "Apple Inc.", "symbol": "AAPL", "venue": "Nasdaq"}])
        self.assertIn("not a listing verification date", report["date_basis"])

    def test_copy_preserves_exact_associations_and_excludes_unknown_venue(self):
        with patch.object(sec, "MIN_ROWS", 1):
            snapshot = sec.from_source(data([2, "Different filer", "AAPL", "OTC"]), STAMP, NOW)
            sec.save(snapshot, self.cache)
            self.assertEqual(sec.load(self.cache), snapshot)
        self.assertEqual(snapshot["rows"], [["Nasdaq", "AAPL", "Apple Inc."], ["OTC", "AAPL", "Different filer"]])
        self.assertEqual(snapshot["excluded_no_venue"], 1)
        report = sec.describe(snapshot, NOW + timedelta(days=8))
        self.assertEqual(report["recency"], "over_7_days_old")
        self.assertEqual(report["as_of"], "2026-12-14")
        self.assertEqual(sec.describe(snapshot, NOW)["recency"], "within_7_days")

    def test_rejects_invalid_schema_dates_duplicates_and_data(self):
        with patch.object(sec, "MIN_ROWS", 1):
            for payload, last_modified in [
                (b'{"fields":[]}', STAMP), (data(), None), (data(), "invalid"),
                (data([17, "Example", "AAPL", "Nasdaq"]), STAMP),
                (data([17, "Example", "X\tY", "Nasdaq"]), STAMP),
                (data([False, "Example", "X", 3]), STAMP),
            ]:
                with self.subTest(last_modified=last_modified, payload=payload):
                    with self.assertRaises(ValueError):
                        sec.from_source(payload, last_modified, NOW)
        with self.assertRaisesRegex(ValueError, "count outside"):
            sec.from_source(data(), STAMP, NOW)

    def test_failed_replacements_keep_the_previous_bytes(self):
        with patch.object(sec, "MIN_ROWS", 1):
            current = sec.from_source(data(), STAMP, NOW)
            sec.save(current, self.cache)
            previous = self.cache.read_bytes()
            for candidate in [
                dict(current, rows=[]),
                dict(current, http_last_modified_utc="2026-12-13T12:00:00+00:00"),
                dict(current, source_sha256="0"*64),
            ]:
                with self.assertRaises(ValueError):
                    sec.save(candidate, self.cache)
                self.assertEqual(self.cache.read_bytes(), previous)
            with patch.object(sec.os, "replace", side_effect=OSError("blocked")):
                with self.assertRaises(OSError):
                    sec.save(current, self.cache)
                self.assertEqual(self.cache.read_bytes(), previous)
                self.assertEqual(list(self.cache.parent.iterdir()), [self.cache])

    def test_download_has_one_fixed_source_request_with_no_redirects(self):
        response = io.BytesIO(data())
        response.status = 200
        response.headers = Message()
        response.headers["Last-Modified"] = STAMP
        response.headers["Content-Type"] = "application/json"
        with patch.object(sec, "MIN_ROWS", 1), patch.object(sec, "build_opener") as make_opener:
            opener = make_opener.return_value
            opener.open.return_value = response
            snapshot = sec.download("Example operator admin@example.com")
            opener.open.assert_called_once()
            request = opener.open.call_args.args[0]
            self.assertEqual(request.full_url, sec.SOURCE)
            self.assertEqual(request.get_header("User-agent"), "Example operator admin@example.com")
            redirect_handler = make_opener.call_args.args[0]
            self.assertIsNone(redirect_handler.redirect_request(None, None, 302, None, None, "https://example.com"))
            self.assertEqual(snapshot["rows"], [["Nasdaq", "AAPL", "Apple Inc."]])

    def test_bad_local_snapshot_returns_clean_error(self):
        self.cache.write_bytes(b"not a gzip")
        result = self.cli("aapl", "--sec-snapshot", self.cache)
        self.assertEqual(result.returncode, 2)
        self.assertFalse(result.stdout)
        self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
