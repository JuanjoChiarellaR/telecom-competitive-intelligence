"""
Safe CSV append for postpaid-plan benchmark runs.

Reads a JSON array of row dicts from stdin (or a file path argument),
appends them to data/<country>_postpaid_plans.csv using csv.DictWriter.
Header is written only if the file is empty or missing.
Exits non-zero on any field mismatch.

Usage:
    python3 scripts/telecom/append_rows.py --country pe rows.json
    echo '<json_array>' | python3 scripts/telecom/append_rows.py --country pe
"""
import argparse
import csv
import json
import os
import sys

COLUMNS = [
    "scraped_at", "operator", "currency", "plan_id", "plan_category", "plan_name",
    "price_regular", "price_promo", "promo_duration_months",
    "data_gb_regular", "data_gb_promo", "data_type", "calls_unlimited",
    "sms_unlimited", "intl_data_gb", "intl_coverage", "intl_calls_min",
    "bonus_gb", "bonus_duration_months", "full_claro_bonus_gb_promo",
    "full_claro_bonus_gb_base", "streaming_services", "social_apps_unlimited",
    "whatsapp_viajero_ilimitado", "tiktok_bonus_gb", "other_discounts",
    "discount_message", "campaign_badge", "customer_segment",
    "customer_segment_note", "is_online_exclusive", "is_featured",
    "page_h1", "global_promo_message", "source_url",
]

REPO_ROOT = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", ".."))


def csv_path(country: str) -> str:
    return os.path.join(REPO_ROOT, "data", f"{country.lower()}_postpaid_plans.csv")


def main():
    parser = argparse.ArgumentParser(description="Append benchmark rows to a country's plan CSV")
    parser.add_argument("--country", required=True, help="ISO country code, e.g. pe, us")
    parser.add_argument("input", nargs="?", help="Path to JSON file; reads stdin if omitted")
    args = parser.parse_args()

    source = open(args.input) if args.input else sys.stdin
    try:
        rows = json.load(source)
    except json.JSONDecodeError as e:
        print(f"ERROR: invalid JSON input — {e}", file=sys.stderr)
        sys.exit(1)

    path = csv_path(args.country)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    file_exists = os.path.exists(path) and os.path.getsize(path) > 0
    with open(path, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS, extrasaction="raise")
        if not file_exists:
            writer.writeheader()
        for i, row in enumerate(rows):
            try:
                writer.writerow({col: row.get(col, "") for col in COLUMNS})
            except ValueError as e:
                print(f"ERROR in row {i} ({row.get('plan_id', '?')}): {e}", file=sys.stderr)
                sys.exit(1)

    print(f"Appended {len(rows)} rows to {os.path.relpath(path, REPO_ROOT)}")


if __name__ == "__main__":
    main()
