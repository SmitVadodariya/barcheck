"""Search an offline venue/symbol catalog without changing Barcheck validation."""

import argparse
import csv
import json
import sys
from heapq import nsmallest
from pathlib import Path

from barcheck import LIMIT_BYTES, LIMIT_ROWS, parse_session, printable_identifier
from sec_catalog import BUNDLED, describe, load

HEADER = ("venue", "symbol", "name", "as_of")
DEMO = Path(__file__).resolve().parent / "fixtures" / "synthetic-tickers.csv"


def search(rows, query, venue=None, exact=False, limit=20):
    total = 0
    folded = query.casefold()

    def ranked():
        nonlocal total
        for row_venue, symbol, name in rows:
            if venue is not None and venue != row_venue:
                continue
            label = symbol.casefold()
            if symbol == query or (not exact and folded == label):
                rank = 0
            elif not exact and label.startswith(folded):
                rank = 1
            elif not exact and (folded in label or folded in name.casefold()):
                rank = 2
            else:
                continue
            total += 1
            yield rank, row_venue, symbol, name

    best = nsmallest(limit, ranked())
    return {
        "total_matches": total, "truncated": total > len(best),
        "matches": [{"venue": v, "symbol": s, "name": n} for _, v, s, n in best],
    }


def find(path, query, venue=None, exact=False, limit=20):
    if not path.is_file() or path.stat().st_size > LIMIT_BYTES:
        raise ValueError("expected a catalog file no larger than 64 MiB")
    seen = set()
    as_of = None
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        header = next(reader, [])
        if len(header) != len(HEADER) or set(header) != set(HEADER):
            raise ValueError("expected catalog header venue,symbol,name,as_of")
        indexes = [header.index(column) for column in HEADER]

        def read_rows():
            nonlocal as_of
            for count, row in enumerate(reader, start=1):
                line = reader.line_num
                if count > LIMIT_ROWS:
                    raise ValueError("maximum of 250,000 catalog records exceeded")
                if len(row) != len(HEADER):
                    raise ValueError(f"line {line}: expected four catalog fields")
                row_venue, symbol, name, stamp = (row[i] for i in indexes)
                if not all(printable_identifier(s) for s in (row_venue, symbol, name)):
                    raise ValueError(f"line {line}: invalid venue, symbol, or name")
                try:
                    parse_session(stamp)
                except argparse.ArgumentTypeError:
                    raise ValueError(f"line {line}: invalid as_of date") from None
                if as_of is None:
                    as_of = stamp
                elif as_of != stamp:
                    raise ValueError(f"line {line}: catalog must use one as_of date")
                key = (row_venue, symbol)
                if key in seen:
                    raise ValueError(f"line {line}: duplicate venue and symbol")
                seen.add(key)
                yield row_venue, symbol, name

        result = search(read_rows(), query, venue, exact, limit)
    if as_of is None:
        raise ValueError("catalog has no entries")
    return {"as_of": as_of, **result}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query", help="search ticker or name")
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--catalog", type=Path, help="dated local UTF-8 catalog CSV")
    inputs.add_argument("--demo", action="store_true", help="use fictional examples only")
    inputs.add_argument("--bundled-sec", action="store_true", help="search the bundled SEC snapshot offline")
    inputs.add_argument("--sec-snapshot", type=Path, help="search a locally refreshed SEC snapshot")
    parser.add_argument("--venue", help="restrict to an exact, case-sensitive venue")
    parser.add_argument("--exact", action="store_true",
                        help="require an exact, case-sensitive symbol")
    parser.add_argument("--limit", type=int, default=20, help="max results to show (1–200)")
    args = parser.parse_args(argv)
    if not printable_identifier(args.query) or args.venue is not None and not printable_identifier(args.venue):
        parser.error("query and venue must be 1–256 printable characters with no surrounding spaces")
    if not 1 <= args.limit <= 200:
        parser.error("--limit must be 1–200")
    try:
        if args.bundled_sec or args.sec_snapshot is not None:
            snapshot = load(BUNDLED if args.bundled_sec else args.sec_snapshot)
            report = search(snapshot["rows"], args.query, args.venue, args.exact, args.limit)
            report.update(describe(snapshot))
            report["catalog_kind"] = "bundled_sec" if args.bundled_sec else "local_sec_snapshot"
        else:
            report = find(DEMO if args.demo else args.catalog, args.query, args.venue, args.exact, args.limit)
            report["catalog_kind"] = "synthetic_example" if args.demo else "user_supplied"
    except (ValueError, OSError, EOFError, csv.Error) as error:
        print(f"find_tickers: {error}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["total_matches"] else 1


if __name__ == "__main__":
    sys.exit(main())
