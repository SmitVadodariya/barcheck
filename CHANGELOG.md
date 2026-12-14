# Change log

## Unreleased

- Add an optional expected-session check to catch stale or mixed-date daily imports before reconciliation.

## 0.1.0

- Validate daily OHLCV CSV structure, keys, price relationships, and volume.
- Reconcile two valid inputs by exact key and decimal value.
- Add synthetic passing and failing inputs, JSON reports, and regression tests.
