"""Offline validation and exact reconciliation of normalized daily OHLCV CSVs."""

import argparse
import csv
import json
import re
import sys
from collections import Counter
from datetime import date
from decimal import Decimal
from pathlib import Path

HEADER = ("date", "venue", "symbol", "open", "high", "low", "close", "volume")
FIELDS = HEADER[3:]
LIMIT_BYTES = 64 * 1024 * 1024
LIMIT_ROWS = 250_000
MAX_GLOBAL_IDENTIFIER = 256
IDENT = re.compile(r"[A-Z0-9][A-Z0-9._:-]{0,63}", re.ASCII)
# An ampersand must have an ASCII letter or digit on both sides.
SYMBOL = re.compile(r"[A-Z0-9](?:[A-Z0-9._:-]|(?<=[A-Z0-9])&(?=[A-Z0-9])){0,63}", re.ASCII)
PRICE = re.compile(r"[0-9]{1,16}(?:\.[0-9]{1,12})?", re.ASCII)
LOTS = re.compile(r"[0-9]{1,18}", re.ASCII)
DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", re.ASCII)


def parse_session(value):
    if DAY.fullmatch(value):
        try:
            return date.fromisoformat(value).isoformat()
        except ValueError:
            pass
    raise argparse.ArgumentTypeError("expected a real date in YYYY-MM-DD format")


def printable_identifier(value):
    # Keep intentional ASCII spaces within vendor keys (e.g. padded option roots).
    # isprintable also rejects non-ASCII whitespace and invisible format marks.
    return (1 <= len(value) <= MAX_GLOBAL_IDENTIFIER
            and value.isprintable() and not value.startswith(" ") and not value.endswith(" "))


def read_bars(path, limit, ordered=False, *, expected_session=None, identifier_mode="strict"):
    if identifier_mode not in ("strict", "global"):
        raise ValueError("identifier_mode must be strict or global")
    venue_ok, symbol_ok = (printable_identifier, printable_identifier) if identifier_mode == "global" else (
        IDENT.fullmatch, SYMBOL.fullmatch
    )
    data, seen, latest = {}, set(), {}
    counts, examples = Counter(), []
    rows = 0

    def add(code, line, **detail):
        counts[code] += 1
        if len(examples) < limit:
            examples.append({"code": code, "line": line, **detail})

    if not path.is_file() or path.stat().st_size > LIMIT_BYTES:
        raise ValueError("expected a regular file no larger than 64 MiB")
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        try:
            header = next(reader, [])
            if len(header) != len(HEADER) or set(header) != set(HEADER):
                add("invalid_header", 1)
            else:
                index = [header.index(name) for name in HEADER]
                while True:
                    line = reader.line_num + 1
                    row = next(reader, None)
                    if row is None:
                        break
                    rows += 1
                    if rows > LIMIT_ROWS:
                        raise ValueError("maximum of 250,000 records per file exceeded")
                    if len(row) != len(HEADER):
                        add("wrong_field_count", line)
                        continue
                    d, venue, symbol, *raw = (row[i] for i in index)
                    try:
                        if not DAY.fullmatch(d):
                            raise ValueError
                        date.fromisoformat(d)
                    except ValueError:
                        add("invalid_date", line)
                        continue
                    if not venue_ok(venue) or not symbol_ok(symbol):
                        add("invalid_identity", line)
                        continue
                    key = (venue, symbol, d)
                    if expected_session is not None and d != expected_session:
                        add("unexpected_session", line, key=key, expected=expected_session)
                        continue
                    duplicate = key in seen
                    if duplicate:
                        add("duplicate_bar", line, key=key)
                    seen.add(key)
                    group = key[:2]
                    if ordered and d < latest.get(group, d):
                        add("out_of_order", line, key=key)
                    latest[group] = max(latest.get(group, d), d)
                    if not all(PRICE.fullmatch(x) for x in raw[:4]):
                        add("invalid_price", line, key=key)
                        continue
                    o, h, low, c = map(Decimal, raw[:4])
                    if min(o, h, low, c) <= 0:
                        add("nonpositive_price", line, key=key)
                        continue
                    if not low <= min(o, c) <= max(o, c) <= h:
                        add("invalid_ohlc_range", line, key=key)
                        continue
                    if not LOTS.fullmatch(raw[4]):
                        add("invalid_volume", line, key=key)
                        continue
                    if not duplicate:
                        data[key] = (o, h, low, c, int(raw[4]))
                if not rows:
                    add("no_bars", 2)
        except (csv.Error, UnicodeError):
            add("invalid_csv_or_encoding", max(1, reader.line_num))
    return data, {
        "rows_read": rows,
        "usable_unique_rows": len(data),
        "error_counts": dict(counts),
        "examples": examples,
    }


def reconcile(reference, candidate, limit):
    counts = Counter()
    examples = []

    def add(code, key, **details):
        counts[code] += 1
        if len(examples) < limit:
            examples.append({"code": code, "key": key, **details})

    for key in sorted(reference.keys() | candidate.keys()):
        if key not in candidate:
            add("missing_from_candidate", key)
        elif key not in reference:
            add("extra_in_candidate", key)
        else:
            old, new = reference[key], candidate[key]
            changes = {
                f: {"reference": str(a), "candidate": str(b)}
                for f, a, b in zip(FIELDS, old, new) if a != b
            }
            if changes:
                add("value_mismatch", key, fields=changes)
            else:
                counts["matched"] += 1
    return {"counts": dict(counts), "examples": examples}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--reference", type=Path, help="compare a second normalized CSV")
    parser.add_argument("--expected-session", type=parse_session, metavar="YYYY-MM-DD",
                        help="require every bar in both inputs to have this date")
    parser.add_argument("--identifier-mode", choices=("strict", "global"), default="strict",
                        help="global accepts exact printable venue and ticker labels without a catalog")
    parser.add_argument("--require-sorted", action="store_true",
                        help="require ascending dates within each venue and symbol")
    parser.add_argument("--max-examples", type=int, default=20,
                        help="cap examples in each section (0–1000); counts remain complete")
    args = parser.parse_args(argv)
    if not 0 <= args.max_examples <= 1000:
        parser.error("--max-examples must be 0–1000")
    try:
        candidate, summary = read_bars(
            args.candidate, args.max_examples, args.require_sorted,
            expected_session=args.expected_session, identifier_mode=args.identifier_mode,
        )
        result = {"candidate": summary}
        valid = not summary["error_counts"]
        if args.reference:
            reference, other = read_bars(
                args.reference, args.max_examples, args.require_sorted,
                expected_session=args.expected_session, identifier_mode=args.identifier_mode,
            )
            result["reference"] = other
            valid = valid and not other["error_counts"]
            result["reconciliation"] = (
                reconcile(reference, candidate, args.max_examples) if valid else None
            )
            if valid:
                valid = set(result["reconciliation"]["counts"]) <= {"matched"}
        result["ok"] = bool(valid)
    except (ValueError, OSError) as error:
        print(f"barcheck: {error}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if valid else 1


if __name__ == "__main__":
    sys.exit(main())
