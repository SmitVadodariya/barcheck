"""Read and explicitly refresh a local snapshot of SEC ticker associations."""

import argparse
import gzip
import hashlib
import http.client
import json
import os
import re
import sys
import tempfile
import zlib
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.request import HTTPRedirectHandler, Request, build_opener

from barcheck import printable_identifier

SOURCE = "https://www.sec.gov/files/company_tickers_exchange.json"
BUNDLED = Path(__file__).resolve().parent / "catalog" / "sec-associations.json.gz"
MAX_BYTES = 4 * 1024 * 1024
MIN_ROWS, MAX_ROWS = 5_000, 30_000
FIELDS = ["cik", "name", "ticker", "exchange"]


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def utc(value):
    if not isinstance(value, str):
        raise ValueError("invalid snapshot timestamp")
    stamp = datetime.fromisoformat(value)
    if stamp.utcoffset() != timezone.utc.utcoffset(stamp):
        raise ValueError("snapshot timestamp must be UTC")
    return stamp


def _validate_labels(values):
    return all(isinstance(item, str) and printable_identifier(item) for item in values)


def validate(snapshot):
    expected = {
        "format", "source_url", "fetched_at_utc", "http_last_modified_utc",
        "source_sha256", "excluded_no_venue", "rows",
    }
    if not isinstance(snapshot, dict) or set(snapshot) != expected:
        raise ValueError("invalid SEC snapshot structure")
    if type(snapshot["format"]) is not int or snapshot["format"] != 1 or snapshot["source_url"] != SOURCE:
        raise ValueError("unsupported SEC snapshot format or source")
    fetched_at = utc(snapshot["fetched_at_utc"])
    if utc(snapshot["http_last_modified_utc"]) > fetched_at:
        raise ValueError("SEC file modification time is later than download")
    source_hash = snapshot["source_sha256"]
    if not isinstance(source_hash, str) or not re.fullmatch(r"[0-9a-f]{64}", source_hash):
        raise ValueError("invalid SEC source SHA-256")
    rows, excluded = snapshot["rows"], snapshot["excluded_no_venue"]
    if not isinstance(rows, list) or type(excluded) is not int or excluded < 0:
        raise ValueError("invalid SEC snapshot counts")
    if len(rows) < MIN_ROWS or len(rows) + excluded > MAX_ROWS:
        raise ValueError("SEC snapshot count outside safety bounds")
    prior = ("", "")
    for row in rows:
        if not isinstance(row, list) or len(row) != 3 or not _validate_labels(row):
            raise ValueError("invalid SEC snapshot row")
        key = tuple(row[:2])
        if key <= prior:
            raise ValueError("duplicate or unsorted SEC venue and ticker")
        prior = key
    return snapshot


def from_source(body, last_modified, fetched_at):
    if not last_modified:
        raise ValueError("SEC response is missing Last-Modified; not replacing snapshot")
    modified = parsedate_to_datetime(last_modified)
    if modified.tzinfo is None:
        raise ValueError("SEC Last-Modified has no timezone")
    source = json.loads(body)
    if not isinstance(source, dict) or source.get("fields") != FIELDS or not isinstance(source.get("data"), list):
        raise ValueError("unexpected SEC document schema")
    if not MIN_ROWS <= len(source["data"]) <= MAX_ROWS:
        raise ValueError("SEC payload count outside safety bounds")
    rows, excluded = [], 0
    for row in source["data"]:
        if not isinstance(row, list) or len(row) != len(FIELDS):
            raise ValueError("unexpected SEC row schema")
        cik, name, symbol, venue = row
        if type(cik) is not int or cik <= 0 or not _validate_labels((name, symbol)):
            raise ValueError("invalid SEC row")
        if venue is None:
            excluded += 1
            continue
        rows.append([venue, symbol, name])
    return validate({
        "format": 1, "source_url": SOURCE,
        "fetched_at_utc": fetched_at.isoformat(timespec="seconds"),
        "http_last_modified_utc": modified.astimezone(timezone.utc).isoformat(timespec="seconds"),
        "source_sha256": hashlib.sha256(body).hexdigest(),
        "excluded_no_venue": excluded, "rows": sorted(rows),
    })


def load(path):
    try:
        with gzip.open(path, "rb") as stream:
            body = stream.read(MAX_BYTES + 1)
    except zlib.error:
        raise ValueError("invalid SEC snapshot compression") from None
    if len(body) > MAX_BYTES:
        raise ValueError("SEC snapshot exceeds 4 MiB uncompressed")
    return validate(json.loads(body))


def describe(snapshot, now=None):
    now = now if now is not None else datetime.now(timezone.utc)
    modified = utc(snapshot["http_last_modified_utc"])
    age = (now - modified).total_seconds()
    return {
        "source_url": SOURCE, "as_of": modified.date().isoformat(),
        "date_basis": "SEC HTTP Last-Modified, not a listing verification date",
        "fetched_at_utc": snapshot["fetched_at_utc"],
        "http_last_modified_utc": snapshot["http_last_modified_utc"],
        "source_sha256": snapshot["source_sha256"],
        "source_age_days": max(0, int(age // 86_400)) if age >= 0 else None,
        "recency": "clock_unverified" if age < 0 else "over_7_days_old" if age > 7 * 86_400 else "within_7_days",
        "catalog_rows": len(snapshot["rows"]), "excluded_no_venue": snapshot["excluded_no_venue"],
    }


def download(user_agent):
    request = Request(SOURCE, headers={"User-Agent": user_agent, "Accept": "application/json"})
    with build_opener(NoRedirect()).open(request, timeout=20) as response:
        if response.status != 200 or response.headers.get_content_type() != "application/json":
            raise ValueError("unexpected SEC response status or content type")
        body = response.read(MAX_BYTES + 1)
        if len(body) > MAX_BYTES:
            raise ValueError("SEC response exceeds 4 MiB")
        return from_source(body, response.headers.get("Last-Modified"), datetime.now(timezone.utc))


def save(snapshot, output):
    validate(snapshot)
    if output.exists():
        old = load(output)
        if utc(snapshot["http_last_modified_utc"]) < utc(old["http_last_modified_utc"]):
            raise ValueError("SEC response is older than the existing snapshot")
        if (snapshot["http_last_modified_utc"] == old["http_last_modified_utc"]
                and snapshot["source_sha256"] != old["source_sha256"]):
            raise ValueError("SEC bytes changed without a new Last-Modified timestamp")
    body = json.dumps(snapshot, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(body) > MAX_BYTES:
        raise ValueError("SEC snapshot exceeds 4 MiB uncompressed")
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(dir=output.parent, delete=False) as file:
            temp_path = Path(file.name)
            file.write(gzip.compress(body, mtime=0))
        os.replace(temp_path, output)
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="local SEC snapshot .json.gz destination")
    parser.add_argument("--user-agent", required=True, help="your organization and administrative contact")
    args = parser.parse_args(argv)
    if not printable_identifier(args.user_agent) or not args.user_agent.isascii():
        parser.error("--user-agent must be a printable ASCII contact string")
    if not args.output.name.endswith(".json.gz"):
        parser.error("--output must end with .json.gz")
    try:
        snapshot = download(args.user_agent)
        save(snapshot, args.output)
    except (ValueError, OSError, EOFError, http.client.HTTPException) as error:
        print(f"sec_catalog: {error}", file=sys.stderr)
        return 2
    print(json.dumps(describe(snapshot), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
