import csv
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import barcheck

HERE = Path(__file__).resolve().parents[1]


class BarcheckTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.file = Path(self.temp.name) / "data.csv"

    def check_rows(self, rows, head=None, limit=10, ordered=False):
        self.file.write_text((head or ",".join(barcheck.HEADER)) + "\n" + rows, encoding="utf-8")
        return barcheck.read_bars(self.file, limit, ordered)

    def cli(self, *args):
        return subprocess.run([sys.executable, str(HERE / "barcheck.py"), *map(str, args)],
                              capture_output=True, text=True, check=False)

    def test_clean_fixture_returns_success(self):
        run = self.cli(HERE / "fixtures/reference.csv", "--require-sorted")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(json.loads(run.stdout)["candidate"]["usable_unique_rows"], 3)

    def test_comparison_distinguishes_missing_extra_and_price_difference(self):
        run = self.cli(HERE / "fixtures/candidate.csv", "--reference", HERE / "fixtures/reference.csv")
        self.assertEqual(run.returncode, 1)
        match = json.loads(run.stdout)["reconciliation"]
        self.assertEqual(match["counts"], {"matched": 1, "missing_from_candidate": 1,
                                          "extra_in_candidate": 1, "value_mismatch": 1})
        differing = next(x for x in match["examples"] if x["code"] == "value_mismatch")
        self.assertEqual(differing["fields"], {"close": {"reference": "11", "candidate": "11.01"}})

    def test_duplicate_and_ohlc_errors_block_comparison(self):
        run = self.cli(HERE / "fixtures/invalid.csv", "--reference", HERE / "fixtures/reference.csv")
        self.assertEqual(run.returncode, 1)
        body = json.loads(run.stdout)
        self.assertIsNone(body["reconciliation"])
        self.assertEqual(body["candidate"]["error_counts"], {"duplicate_bar": 1, "invalid_ohlc_range": 1})

    def test_matching_files_return_success(self):
        ref = HERE / "fixtures/reference.csv"
        run = self.cli(ref, "--reference", ref)
        self.assertEqual(run.returncode, 0)
        self.assertTrue(json.loads(run.stdout)["ok"])

    def test_identical_prices_with_different_decimal_text_match(self):
        ref, _ = self.check_rows("2026-01-05,XTEST,A,10,10,10,10.001,0\n")
        self.assertFalse(ref)
        ref, _ = self.check_rows("2026-01-05,XTEST,A,10,11,10,10.001,0\n")
        same, _ = self.check_rows("2026-01-05,XTEST,A,10.000,11,10,10.0010,0\n")
        diff, _ = self.check_rows("2026-01-05,XTEST,A,10,11,10,10.002,0\n")
        self.assertEqual(barcheck.reconcile(ref, same, 0)["counts"], {"matched": 1})
        self.assertEqual(barcheck.reconcile(ref, diff, 0)["counts"], {"value_mismatch": 1})

    def test_zero_volume_accepted_but_negative_and_fractional_rejected(self):
        _, report = self.check_rows("2026-01-05,XTEST,A,10,10,10,10,0\n"
                                    "2026-01-06,XTEST,A,10,10,10,10,-1\n"
                                    "2026-01-07,XTEST,A,10,10,10,10,1.1\n")
        self.assertEqual(report["usable_unique_rows"], 1)
        self.assertEqual(report["error_counts"], {"invalid_volume": 2})

    def test_dates_and_identity_are_strict(self):
        _, report = self.check_rows("2026-02-29,XTEST,A,10,10,10,10,1\n"
                                    "2026-01-01,XTEST,=A,10,10,10,10,1\n"
                                    "20260101,XTEST,A,10,10,10,10,1\n")
        self.assertEqual(report["error_counts"], {"invalid_date": 2, "invalid_identity": 1})

    def test_ampersand_symbol_reconciles_without_colliding_with_plain_symbol(self):
        row = "2026-01-05,XTEST,{},10,11,9,10,1\n"
        self.check_rows(row.format("M&M") + row.format("MM"))
        reference = self.file.with_name("other.csv")
        reference.write_text(",".join(barcheck.HEADER) + "\n" + row.format("M&M"), encoding="utf-8")
        run = self.cli(self.file, "--reference", reference, "--expected-session", "2026-01-05")
        self.assertEqual(run.returncode, 1, run.stderr)
        match = json.loads(run.stdout)["reconciliation"]
        self.assertEqual(match["counts"], {"matched": 1, "extra_in_candidate": 1})
        self.assertEqual(match["examples"][0]["key"], ["XTEST", "MM", "2026-01-05"])

    def test_ampersand_symbols_keep_existing_duplicate_and_length_checks(self):
        row = "2026-01-05,XTEST,{},10,11,9,10,1\n"
        longest = "A" * 62 + "&1"
        bars, report = self.check_rows(row.format("M&MFIN") * 2 + row.format(longest))
        self.assertEqual(report["error_counts"], {"duplicate_bar": 1})
        self.assertEqual(report["examples"][0]["key"][1], "M&MFIN")
        self.assertIn(("XTEST", longest, "2026-01-05"), bars)

    def test_ampersand_is_only_allowed_between_symbol_letters_or_digits(self):
        for venue, symbol in (("X&TEST", "MM"), ("XTEST", "&MM"), ("XTEST", "MM&"),
                              ("XTEST", "M&&M"), ("XTEST", "M.&M"), ("XTEST", "M&-M"),
                              ("XTEST", "A" * 63 + "&B")):
            with self.subTest(venue=venue, symbol=symbol):
                _, report = self.check_rows(f"2026-01-05,{venue},{symbol},10,11,9,10,1\n")
                self.assertEqual(report["error_counts"], {"invalid_identity": 1})

    def write_identifier_rows(self, path, pairs):
        with path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(barcheck.HEADER)
            writer.writerows(("2026-01-05", venue, symbol, 10, 11, 9, 10, 1)
                             for venue, symbol in pairs)
        return path

    def test_global_mode_compares_examples_from_multiple_venues_and_feeds(self):
        pairs = [
            ("NASDAQ", "AAPL"), ("NYSE", "BRK.B"), ("NSE", "M&M"),
            ("CME", "ES1!"), ("OTC/FX", "EUR/USD"), ("Synthetic", "CL1!-CL2!"),
            ("Binance Futures", "BTC/USDT:USDT"), ("Vendor X", "CBOT_MINI:MYM1!"),
            ("Options", "SPY   261218C00600000"), ("海外銘柄", "試験-指数"),
        ]
        candidate = self.write_identifier_rows(self.file, pairs)
        reference = self.write_identifier_rows(self.file.with_name("reference.csv"), reversed(pairs))
        run = self.cli(candidate, "--reference", reference, "--identifier-mode", "global",
                       "--expected-session", "2026-01-05", "--require-sorted")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(json.loads(run.stdout)["reconciliation"]["counts"], {"matched": len(pairs)})
        strict = self.cli(candidate, "--reference", reference)
        self.assertEqual(strict.returncode, 1, strict.stderr)
        self.assertGreater(json.loads(strict.stdout)["candidate"]["error_counts"]["invalid_identity"], 0)

    def test_global_labels_are_not_normalized_or_aliased(self):
        pairs = [("Venue", "BTC/USD"), ("Venue", "BTCUSD"), ("Venue", "btc/usd"),
                 ("Venue", "ÉQ"), ("Venue", "E\u0301Q"), ("venue", "BTC/USD")]
        candidate = self.write_identifier_rows(self.file, pairs)
        reference = self.write_identifier_rows(self.file.with_name("reference.csv"), pairs[:1])
        run = self.cli(candidate, "--reference", reference, "--identifier-mode", "global")
        self.assertEqual(run.returncode, 1, run.stderr)
        match = json.loads(run.stdout)["reconciliation"]
        self.assertEqual(match["counts"], {"matched": 1, "extra_in_candidate": 5})
        self.assertEqual({tuple(item["key"][:2]) for item in match["examples"]}, set(pairs[1:]))

    def test_global_mode_rejects_invalid_labels_in_both_columns(self):
        bad = ("", " ", " LEADING", "TRAILING ", "T\tAB", "LINE\nBREAK", "NB\u00a0SP",
               "ABC\x1f", "ABC\u200d", "ABC\u202e", "字" * 257)
        for swap in (False, True):
            with self.subTest(venue=swap):
                pairs = [(label, "VALID") if swap else ("VALID", label) for label in bad]
                path = self.write_identifier_rows(self.file, pairs)
                run = self.cli(path, "--identifier-mode", "global", "--max-examples", "0")
                self.assertEqual(run.returncode, 1, run.stderr)
                report = json.loads(run.stdout)["candidate"]
                self.assertEqual(report["usable_unique_rows"], 0)
                self.assertEqual(report["error_counts"], {"invalid_identity": len(bad)})
                self.assertEqual(report["examples"], [])

    def test_global_mode_rejects_nul_in_both_columns(self):
        # Python 3.10's CSV writer cannot emit NUL. Its reader rejects the
        # whole record, while newer readers pass the label to Barcheck.
        code = "invalid_csv_or_encoding" if sys.version_info < (3, 11) else "invalid_identity"
        for venue, symbol in (("ABC\x00", "VALID"), ("VALID", "ABC\x00")):
            with self.subTest(venue=venue, symbol=symbol):
                self.file.write_text(
                    ",".join(barcheck.HEADER) + f"\n2026-01-05,{venue},{symbol},10,11,9,10,1\n",
                    encoding="utf-8",
                )
                run = self.cli(self.file, "--identifier-mode", "global", "--max-examples", "0")
                self.assertEqual(run.returncode, 1, run.stderr)
                report = json.loads(run.stdout)["candidate"]
                self.assertEqual(report["usable_unique_rows"], 0)
                self.assertEqual(report["error_counts"], {code: 1})
                self.assertEqual(report["examples"], [])

    def test_global_labels_preserve_limits_and_duplicate_checks(self):
        maximum = ("場" * 256, "数" * 256)
        self.write_identifier_rows(self.file, [maximum, maximum])
        run = self.cli(self.file, "--reference", self.file, "--identifier-mode", "global")
        self.assertEqual(run.returncode, 1, run.stderr)
        report = json.loads(run.stdout)
        self.assertEqual(report["candidate"]["usable_unique_rows"], 1)
        self.assertEqual(report["candidate"]["error_counts"], {"duplicate_bar": 1})
        self.assertIsNone(report["reconciliation"])

    def test_invalid_identifier_mode_is_a_usage_error(self):
        run = self.cli(self.file, "--identifier-mode", "guess")
        self.assertEqual(run.returncode, 2, run.stderr)
        self.assertIn("invalid choice", run.stderr)

    def test_bad_numbers_and_nonpositive_price(self):
        _, report = self.check_rows("2026-01-01,XTEST,A,0,10,0,10,1\n"
                                    "2026-01-02,XTEST,A,NaN,10,9,10,1\n"
                                    "2026-01-03,XTEST,A,1e1,10,9,10,1\n")
        self.assertEqual(report["error_counts"], {"nonpositive_price": 1, "invalid_price": 2})

    def test_order_is_per_venue_and_symbol_and_opt_in(self):
        rows = ("2026-01-06,XTEST,A,10,10,10,10,1\n"
                "2026-01-01,YTEST,A,10,10,10,10,1\n"
                "2026-01-05,XTEST,A,10,10,10,10,1\n")
        self.assertFalse(self.check_rows(rows)[1]["error_counts"])
        self.assertEqual(self.check_rows(rows, ordered=True)[1]["error_counts"], {"out_of_order": 1})

    def test_header_reordering_and_utf8_bom(self):
        data, result = self.check_rows("A,XTEST,2026-01-05,10,10,10,10,1\n",
                                      head="\ufeffsymbol,venue,date,open,high,low,close,volume")
        self.assertFalse(result["error_counts"])
        self.assertIn(("XTEST", "A", "2026-01-05"), data)

    def test_header_rejects_duplicates_extra_fields_and_empty_inputs(self):
        self.assertEqual(self.check_rows("", head="date,date")[1]["error_counts"], {"invalid_header": 1})
        self.assertEqual(self.check_rows("", head=",".join(barcheck.HEADER) + ",notes")[1]["error_counts"],
                         {"invalid_header": 1})
        self.assertEqual(self.check_rows("")[1]["error_counts"], {"no_bars": 1})

    def test_examples_are_capped_not_counts(self):
        _, report = self.check_rows("one,two\nthree,four\n", limit=1)
        self.assertEqual(report["error_counts"], {"wrong_field_count": 2})
        self.assertEqual(len(report["examples"]), 1)

    def test_parser_errors_report_without_traceback(self):
        _, report = self.check_rows('"unterminated\n')
        self.assertEqual(report["error_counts"], {"invalid_csv_or_encoding": 1})
        self.file.write_bytes(b"\xff")
        self.assertEqual(barcheck.read_bars(self.file, 1)[1]["error_counts"],
                         {"invalid_csv_or_encoding": 1})

    def write_bars(self, path, *sessions):
        path.write_text(
            ",".join(barcheck.HEADER) + "\n"
            + "".join(f"{session},XTEST,A,10,11,9,10.5,1\n" for session in sessions),
            encoding="utf-8",
        )
        return path

    def test_matching_stale_files_are_rejected(self):
        old = self.write_bars(self.file, "2026-01-05")
        self.assertEqual(self.cli(old, "--reference", old).returncode, 0)
        run = self.cli(old, "--reference", old, "--expected-session", "2026-01-06")
        self.assertEqual(run.returncode, 1, run.stderr)
        report = json.loads(run.stdout)
        self.assertIsNone(report["reconciliation"])
        for key in ("candidate", "reference"):
            self.assertEqual(report[key]["error_counts"], {"unexpected_session": 1})
            self.assertEqual(report[key]["examples"][0]["expected"], "2026-01-06")
            self.assertEqual(report[key]["examples"][0]["key"][-1], "2026-01-05")

    def test_mixed_history_still_works_without_guard(self):
        mixed = self.write_bars(self.file, "2026-01-05", "2026-01-06")
        self.assertEqual(self.cli(mixed).returncode, 0)
        run = self.cli(mixed, "--expected-session", "2026-01-06", "--max-examples", "0")
        self.assertEqual(run.returncode, 1)
        report = json.loads(run.stdout)["candidate"]
        self.assertEqual(report["error_counts"], {"unexpected_session": 1})
        self.assertEqual(report["examples"], [])
        self.assertEqual(report["usable_unique_rows"], 1)

    def test_clean_session_reconciles(self):
        current = self.write_bars(self.file, "2028-02-29")
        run = self.cli(current, "--reference", current, "--expected-session", "2028-02-29")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(json.loads(run.stdout)["reconciliation"]["counts"], {"matched": 1})

    def test_wrong_reference_session_blocks_reconciliation(self):
        current = self.write_bars(self.file, "2026-01-06")
        old = self.write_bars(self.file.with_name("old.csv"), "2026-01-05")
        run = self.cli(current, "--reference", old, "--expected-session", "2026-01-06")
        self.assertEqual(run.returncode, 1)
        report = json.loads(run.stdout)
        self.assertFalse(report["candidate"]["error_counts"])
        self.assertEqual(report["reference"]["error_counts"], {"unexpected_session": 1})
        self.assertIsNone(report["reconciliation"])

    def test_invalid_expected_session_is_usage_error(self):
        for invalid in ("2026-02-29", "20260106", "2026-1-6"):
            with self.subTest(invalid=invalid):
                run = self.cli(self.file, "--expected-session", invalid)
                self.assertEqual(run.returncode, 2)
                self.assertIn("expected a real date in YYYY-MM-DD format", run.stderr)
                self.assertNotIn("Traceback", run.stderr)

    def test_bound_and_exit_status_for_operational_errors(self):
        self.file.write_text(",".join(barcheck.HEADER) + "\n2026-01-05,XTEST,A,10,10,10,10,1\n")
        with patch.object(barcheck, "LIMIT_ROWS", 0):
            with self.assertRaisesRegex(ValueError, "records"):
                barcheck.read_bars(self.file, 1)
        self.assertEqual(self.cli(self.file.with_name("no-such-file.csv")).returncode, 2)
        self.assertEqual(self.cli(self.file, "--max-examples", "-1").returncode, 2)


if __name__ == "__main__":
    unittest.main()
