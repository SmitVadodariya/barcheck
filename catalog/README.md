# SEC ticker-association snapshot

- Source: [SEC company ticker and exchange associations](https://www.sec.gov/files/company_tickers_exchange.json), documented in [Accessing EDGAR Data](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data#cik-ticker-and-exchange-associations).
- Retrieved: 2026-12-16 08:35:16 UTC. SEC HTTP Last-Modified: 2026-12-14 19:12:14 UTC. These are file timestamps, not listing or session dates.
- Source response SHA-256: `0ee6d8ecd9370f768c950d7c5da6b59457edff349d479245e23155d202744e97`.
- Included: 10,198 unmodified venue, symbol, and filer-name associations: Nasdaq 4,329; NYSE 3,237; OTC 2,568; CBOE 50; TXSE 14.
- Excluded: 150 source rows without a named venue. CIK and any data besides the three lookup columns are not carried into the snapshot. The SEC may correct associations and does not guarantee scope or accuracy. There are no price bars, trading-status guarantees, TradingView data, or global ticker coverage.

## Reuse

The [SEC Website Dissemination policy](https://www.sec.gov/privacy.htm#dissemination) permits copying and further distribution of public information presented on sec.gov. The [SEC webmaster FAQ](https://www.sec.gov/about/webmaster-frequently-asked-questions) confirms reuse of government-created material and public filing content. This snapshot comes from the SEC's own ticker-association file. The project MIT license applies to Barcheck code and original examples; SEC-derived fields are reproduced under the SEC policy, not re-licensed via MIT. No logos, artwork, or claim of endorsement are included.

## Verify or refresh

Example offline lookup: `python3 find_tickers.py AAPL --bundled-sec --venue Nasdaq --exact`.

The refresh command in the [project README](../README.md#search-the-bundled-sec-catalog-or-refresh-it) performs a single request using your declared contact and checks file type, schema, timestamps, size and associations before replacement. Treat `--sec-snapshot` files as local inputs you trust; source hashes are for provenance, not signatures.
