# Barcheck

A local command-line tool to validate normalized daily OHLCV CSV files and compare two sources without floating-point rounding. Use it before importing a price file into a dashboard, database, or backtest. It has no network calls, dependencies, broker access, or trade functions.

## Run

Unzip, open the project folder, and use Python 3.10 or newer. On Windows, substitute **py -3** for **python3**.

    python3 barcheck.py fixtures/reference.csv
    python3 barcheck.py fixtures/candidate.csv --reference fixtures/reference.csv
    python3 -m unittest discover -s tests -v

The first command passes. The second intentionally returns one exact match, one one-cent close mismatch, one missing row, and one extra row. All examples are synthetic.

## Input

Supply a UTF-8 CSV (optional BOM) containing exactly these lowercase column names in any order:

    date,venue,symbol,open,high,low,close,volume
    2026-01-05,XTEST,ALPHA,10.00,11.00,9.75,10.75,100

- Date is a real YYYY-MM-DD trading-session label supplied by the file producer, not an inferred timestamp.
- The unique key is venue + symbol + date. Use uppercase identifiers. Include a series or contract identifier in the symbol when needed to avoid collisions.
- Prices are finite, positive decimal numbers, with at most 16 whole and 12 fractional digits. Open and close must lie inside low and high. Volume is a nonnegative integer of up to 18 digits. Zero volume is allowed; no missing bar is synthesized.
- Add **--require-sorted** to check ascending dates *within* each venue and symbol. File row order does not affect reconciliation.
- Inputs are capped at 64 MiB and 250,000 rows per file. Reports cap displayed examples with **--max-examples**, but retain complete error and reconciliation counts for in-limit files.

Use the same currency, price basis, adjustment convention, volume units, and instrument scope for comparisons. Normalize vendor-specific columns first. The tool cannot identify stale data, exchange holidays, corporate actions, or which source is correct. It does not certify completeness; it reports keys present in only one of two supplied files. Reconciliation is skipped if either file has structural errors.

JSON is written to stdout. Exit **0** means valid with no differences if a reference was supplied, **1** means data errors or discrepancies, and **2** means a usage or file error.

## Status

Private review build, version 0.1.0. No GitHub repository has been created or published. See RELEASE_CHECKLIST.md before choosing a public license or publishing.
