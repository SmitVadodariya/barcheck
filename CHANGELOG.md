# Change log

## Unreleased

- Bundle a dated SEC ticker-association snapshot and provide an explicit, independent refresh command.
- Search a local dated ticker catalog or a clearly fictional demo without requiring a registry for validation.
- Add an optional catalog-free global venue and ticker format with exact keys.
- Accept symbols with an internal ampersand, such as NSE's `M&M`, without changing venue validation.
- Add an optional expected-session check to catch stale or mixed-date daily imports before reconciliation.

## 0.1.0

- Validate daily OHLCV CSV structure, keys, price relationships, and volume.
- Reconcile two valid inputs by exact key and decimal value.
- Add synthetic passing and failing inputs, JSON reports, and regression tests.
