# Barcheck

A local command-line tool to validate normalized daily OHLCV CSV files and compare two sources without floating-point rounding. Use it before importing a price file into a dashboard, database, or backtest. It has no network calls, dependencies, broker access, or trade functions.

## Run

Clone or download the repository, open the project folder, and use Python 3.10 or newer. On Windows, substitute **py -3** for **python3**.

    python3 barcheck.py fixtures/reference.csv
    python3 barcheck.py fixtures/candidate.csv --reference fixtures/reference.csv
    python3 -m unittest discover -s tests -v

The first command passes. The second intentionally returns one exact match, one one-cent close mismatch, one missing row, and one extra row. All examples are synthetic.

## Guard a daily import against stale files

When you expect files for one specific completed session, pass that date explicitly:

    python3 barcheck.py candidate.csv --reference reference.csv --expected-session 2026-01-06

Without this check, two copies of yesterday's file can agree exactly and return success. With it, bars from any other date in either input are reported as `unexpected_session`; the exit code is 1 and comparison is skipped. An invalid expected date is a usage error (exit 2).

Supply the session date from your own trustworthy source. Barcheck does not infer the latest trading session, validate holidays or coverage, or tell you if prices labeled with the right date are correct. Leave the option off when checking multi-session history.

## Use global and vendor-specific identifiers

    python3 barcheck.py candidate.csv --reference reference.csv --identifier-mode global

Global mode accepts labels from any feed without looking up a ticker catalog. For example, you can use
`CME` with `ES1!`, `OTC/FX` with `EUR/USD`, `Binance Futures` with `BTC/USDT:USDT`, or a
vendor-specific label such as `CBOT_MINI:MYM1!` or `CL1!-CL2!` in the symbol column.
Both venue and symbol must be 1–256 printable characters, with no leading or trailing spaces,
control characters, invisible formatting characters, or non-ASCII whitespace. Space padding
inside a label is preserved, as in an options code with a padded root.

This mode applies to both files. Keys are exact: `BTC/USD` and `BTCUSD` are different, as are `abc`
and `ABC`. Barcheck does not trim, normalize Unicode, map aliases, or verify that a label is a
listed instrument. Use the same vendor or an explicit mapping before comparing feeds. Without
the flag, Barcheck uses the original strict format.

## Find tickers in an optional local catalog

    python3 find_tickers.py ALPHA --demo
    python3 find_tickers.py "company name" --catalog my-tickers.csv
    python3 find_tickers.py "BTC/USDT:USDT" --catalog my-tickers.csv --venue "My Feed" --exact

The demo is fictional. For actual ticker lookup, normalize a dated export from your exchange,
broker, or vendor to UTF-8 CSV with the columns `venue,symbol,name,as_of`. Use the same
YYYY-MM-DD snapshot date for every row and the exact venue and symbol that your price CSV uses.
Catalogs are limited to 64 MiB and 250,000 entries. No catalog is downloaded or used by the validator.

Search is case-insensitive by ticker or name. `--exact` matches the symbol as written;
`--venue` restricts to the venue as written. The JSON reports the catalog date and total
matches, with at most 20 displayed by default (`--limit` accepts 1–200). Exit 0 means matches,
1 means none in this file, and 2 means invalid arguments or catalog. A match is an entry in
that snapshot, not proof that the listing is current or tradeable.

## Input

Supply a UTF-8 CSV (optional BOM) containing exactly these lowercase column names in any order:

    date,venue,symbol,open,high,low,close,volume
    2026-01-05,XTEST,ALPHA,10.00,11.00,9.75,10.75,100

- Date is a real YYYY-MM-DD trading-session label supplied by the file producer, not an inferred timestamp.
- The unique key is venue + symbol + date. In strict mode, use uppercase identifiers. Symbols can contain an ampersand between two letters or digits (for example, `M&M`); it is part of the key and is never stripped. Include a series or contract identifier in the symbol when needed to avoid collisions.
- Prices are finite, positive decimal numbers, with at most 16 whole and 12 fractional digits. Open and close must lie inside low and high. Volume is a nonnegative integer of up to 18 digits. Zero volume is allowed; no missing bar is synthesized.
- Add **--require-sorted** to check ascending dates *within* each venue and symbol. File row order does not affect reconciliation.
- Inputs are capped at 64 MiB and 250,000 rows per file. Reports cap displayed examples with **--max-examples**, but retain complete error and reconciliation counts for in-limit files.

Use the same currency, price basis, adjustment convention, volume units, and instrument scope for comparisons. Normalize vendor-specific columns first. The tool cannot infer data freshness, exchange holidays, corporate actions, or which source is correct. It does not certify completeness; it reports keys present in only one of two supplied files. Reconciliation is skipped if either file has structural errors.

JSON is written to stdout. Exit **0** means valid with no differences if a reference was supplied, **1** means data errors or discrepancies, and **2** means a usage or file error.

## License

Barcheck v0.1.0 is available under the [MIT License](LICENSE). The example data is synthetic.
