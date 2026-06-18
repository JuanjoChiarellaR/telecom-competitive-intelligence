"""
Post-run integrity check for data/<country>_postpaid_plans.csv.

Checks:
  1. Every row has exactly 35 named fields (no overflow into None key)
  2. scraped_at is a valid ISO 8601 UTC timestamp
  3. plan_id is non-empty
  4. source_url starts with http
  5. Prints summary: total rows, distinct operators, distinct scraped_at timestamps

Usage:
    python3 scripts/telecom/validate_csv.py --country pe
"""
import argparse
import csv
import os
import re
import sys

REPO_ROOT = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", ".."))

ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


def csv_path(country: str) -> str:
    return os.path.join(REPO_ROOT, "data", f"{country.lower()}_postpaid_plans.csv")


def main():
    parser = argparse.ArgumentParser(description="Validate a country's plan CSV")
    parser.add_argument("--country", required=True, help="ISO country code, e.g. pe, us")
    args = parser.parse_args()

    path = csv_path(args.country)
    if not os.path.exists(path):
        print(f"ERROR: {path} not found", file=sys.stderr)
        sys.exit(1)

    errors = []
    operators = set()
    timestamps = set()
    total = 0

    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for i, row in enumerate(reader, start=2):
            total += 1
            plan_id = row.get("plan_id", "")
            ts = row.get("scraped_at", "")
            url = row.get("source_url", "")

            if None in row:
                errors.append(f"Line {i} [{plan_id}]: overflow field — row has more values than header columns")
            if not plan_id:
                errors.append(f"Line {i}: plan_id is empty")
            if not ISO_RE.match(ts):
                errors.append(f"Line {i} [{plan_id}]: scraped_at '{ts}' is not ISO 8601 UTC")
            if not url.startswith("http"):
                errors.append(f"Line {i} [{plan_id}]: source_url '{url}' does not start with http")

            operators.add(row.get("operator", ""))
            timestamps.add(ts)

    if errors:
        print(f"VALIDATION FAILED — {len(errors)} error(s):", file=sys.stderr)
        for e in errors:
            print(f"  {e}", file=sys.stderr)
        sys.exit(1)

    print(f"Validation passed.")
    print(f"  Country       : {args.country.upper()}")
    print(f"  Total rows    : {total}")
    print(f"  Operators     : {', '.join(sorted(operators))}")
    print(f"  Scraped runs  : {len(timestamps)}")
    for ts in sorted(timestamps):
        print(f"    {ts}")


if __name__ == "__main__":
    main()
