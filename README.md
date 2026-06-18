# Telecom Competitive Intelligence

An automated benchmarking pipeline that scrapes postpaid mobile plan data directly from telecom operators' public websites, normalizes it into a structured dataset, and validates its integrity — built to run as a [Claude Code](https://claude.com/product/claude-code) custom slash command.

The pipeline is country-agnostic by design: today it's wired up for **Peru** (Movistar, Claro), but adding a new market — the **United States**, for example — only requires a new operator config file, no changes to the extraction or validation logic.

## Why this exists

Telecom pricing pages change constantly (promos rotate monthly, bundles get reshuffled), and manually tracking competitor plans across operators is tedious and error-prone. This project turns that into a repeatable command: point it at a country, and it produces a clean, append-only CSV ready for analysis in a spreadsheet or BI tool.

## How it works

1. **`/benchmark-postpaid <country_code>`** — a Claude Code slash command that drives a browser session, navigates to each registered operator's site, dismisses popups/overlays, and extracts plan cards per customer segment (new line, portability, renewal, etc.).
2. Extracted rows are piped through `append_rows.py`, which enforces a fixed 35-column schema via `csv.DictWriter` — it fails loudly on any malformed or unexpected field rather than silently corrupting the dataset.
3. `validate_csv.py` runs a post-write integrity check: column counts, ISO 8601 timestamps, non-empty plan IDs, and well-formed source URLs.

## Repository structure

```
.
├── .claude/commands/benchmark-postpaid.md   # The slash command definition: scraping steps, schema, operator notes
├── config/operators/                        # One JSON registry per country (pe.json, us.json, ...)
├── data/                                    # One CSV per country (pe_postpaid_plans.csv, ...), append-only
└── scripts/telecom/
    ├── append_rows.py                       # Schema-enforced CSV writer
    └── validate_csv.py                      # Post-run integrity checks
```

## Data schema

Each row in `data/<country>_postpaid_plans.csv` captures: pricing (regular and promotional, with currency), data allowances, calls/SMS terms, international roaming, bundled streaming and social-app perks, discount messaging, customer segment, and the source URL/timestamp of the scrape. The full column list and field definitions live in [`.claude/commands/benchmark-postpaid.md`](.claude/commands/benchmark-postpaid.md).

## Adding a new country

1. Add `config/operators/<country_code>.json` describing each operator's URL, popup-dismissal strategy, and plan-card selectors.
2. Add an "Operator notes" entry in the slash command file with that country's DOM-specific quirks.
3. Run `/benchmark-postpaid <country_code>` — output lands in a new `data/<country_code>_postpaid_plans.csv` automatically.

## Tech stack

- **Claude Code** custom slash commands + browser automation tools for scraping
- **Python 3** (standard library only — `csv`, `json`, `argparse`) for schema enforcement and validation
- Plain CSV as the storage format, optimized for portability into Excel/Sheets/BI tools

## Status

Currently implemented: 🇵🇪 Peru (Movistar, Claro). Next candidate market: 🇺🇸 United States.
