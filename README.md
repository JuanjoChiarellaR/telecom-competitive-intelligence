# Telecom Competitive Intelligence

An automated system that monitors telecom operators' postpaid plans, detects what changed between visits, and scores competitive positioning — turning a recurring manual research task into a repeatable, decision-support workflow. Built to work in any country, for any market.

## The business problem

Product, pricing, and commercial teams routinely need to answer: *what are competitors charging, what's changed, and where do we stand?* Doing this by hand — revisiting operator websites, screenshotting pricing pages, rebuilding comparison spreadsheets — doesn't scale past a handful of competitors and quietly stops happening the moment it gets busy.

This project replaces that manual loop with a system that runs the same eight steps every time, for any market:

1. **Monitor** competitor websites for postpaid plans and offers
2. **Extract** pricing, promotions, data allowances, and benefits from each operator's site
3. **Standardize** heterogeneous plan pages into one consistent schema
4. **Snapshot** every run, so history builds up automatically
5. **Detect** what changed since the last observation
6. **Score** competitive positioning using a configurable weighting model
7. **Narrate** changes into alerts and an executive summary
8. **Surface** everything in an interactive dashboard for decision-making

Today it runs against 9 operators across two countries — Peru and the United States — as proof of the architecture, not as its limit.

## Skills demonstrated

Each business capability below is paired with the mechanism that implements it, because the two were designed together.

| Business capability | How it's implemented |
|---|---|
| Competitive intelligence methodology — turning raw market observations into interpreted competitive signal | `analysis.py` separates the extracted facts (`data/*.csv`) from the derived signal (diffs, scores, narratives), so raw data and interpretation never get conflated |
| Run-over-run market monitoring — knowing what changed, not just what exists today | A diff engine keyed on `(operator, plan_name, customer_segment)` — deliberately not `plan_id`, which bakes the price in and would break identity across a price change |
| Configurable competitive-positioning framework — comparing commercial propositions across price, data, international benefits, and extras | A weighted 0–100 scoring model (default weights: price 40%, data 30%, international 15%, extras 15%) with min-max normalization within comparable plan groups — weights are a business lever, not a fixed verdict, and are live-adjustable in the dashboard |
| Translating market changes into executive-ready output | A deterministic, template-based narrative generator that turns raw diffs into per-operator summaries and a top-line executive brief — no LLM in the loop, so output is reproducible and auditable |
| Designing a framework portable across markets, and potentially industries | Config-driven architecture: adding the US market required only a new operator config file and site-specific extraction notes — zero changes to the ingestion or validation logic |
| Handling real-world, heterogeneous source data | Operator-specific extraction strategies driven by AI-agent browser automation — see [Handling heterogeneous sources](#handling-heterogeneous-sources) below |
| Config-driven, multi-operator, multi-country architecture | Per-country JSON operator registries (`config/operators/*.json`) drive extraction; no per-operator code branching in the pipeline |
| Schema-enforced, append-only data ingestion | `append_rows.py` writes through a fixed 35-column schema via `csv.DictWriter(extrasaction="raise")` — it fails loudly rather than silently corrupting history |
| Data quality assurance | `validate_csv.py` checks column counts, ISO-8601 timestamps, non-empty IDs, and well-formed source URLs after every run |
| Decision-support interface | A four-tab interactive dashboard (Overview, Plans, Market Analysis, Alerts) — self-contained, dependency-free, deployed via GitHub Pages |

## How it works

```mermaid
flowchart TD
    A["Operator config<br/>config/operators/&lt;country&gt;.json"] --> B["Monitor + extract<br/>/benchmark-postpaid command<br/>(Claude Code + Playwright browser automation)"]
    B --> C["Standardize<br/>append_rows.py<br/>35-column schema, append-only"]
    C --> D["Validate<br/>validate_csv.py<br/>integrity checks"]
    D --> E["Historical snapshots<br/>data/&lt;country&gt;_postpaid_plans.csv"]
    E --> F["Detect change + score<br/>analysis.py<br/>run-over-run diff, weighted scoring, narratives"]
    F --> G["Build dashboard<br/>build_dashboard.py"]
    G --> H["Decision-support interface<br/>docs/index.html<br/>published via GitHub Pages"]
```

## Dashboard

**Live demo:** [juanjochiarellar.github.io/telecom-competitive-intelligence](https://juanjochiarellar.github.io/telecom-competitive-intelligence/)

**Overview** — per-operator summary (plan count, price range, featured plan, current promo message) plus plan-count and average-price comparisons across operators. Switching the country selector re-renders the entire view against a different market's data, with zero code changes — the same dashboard is currently serving Peru (4 operators) and the US (5 operators).

![Overview tab — Peru](docs/screenshots/overview.png)
![Overview tab — United States](docs/screenshots/overview-us.png)

**Plans** — a price-vs-data view of every plan in the latest run, plus a benefits-coverage comparison (streaming, unlimited social apps, data bonuses, international data) showing value proposition beyond price alone. Filterable by operator and category with a sortable full data table.

![Plans tab](docs/screenshots/plans.png)

**Market Analysis** — the competitive scoring model, made explicit and adjustable. The page states the formula in plain language, then exposes the four weights as live sliders: moving them recomputes every ranking in the browser instantly. This is deliberate — the score is a configurable lens for comparing plans, not a fixed claim about which plan is "best."

![Market Analysis tab](docs/screenshots/market-analysis.png)

**Alerts** — the run-over-run monitoring output: an executive summary of what changed since the previous observation, followed by per-operator narratives (new/discontinued plans, price moves, benefit changes) with notable changes (≥10% price moves) flagged separately from routine ones.

![Alerts tab](docs/screenshots/alerts.png)

## Data & methodology

**Schema.** Every extracted plan is normalized into the same 35-column record — pricing (regular and promo), data allowance and type, calls/SMS terms, international roaming, bundled benefits (streaming, social apps, data bonuses), discount messaging, customer segment, and scrape provenance (timestamp, source URL). Two fields are kept operator-specific rather than genericized where genericizing would have lost real signal (Claro's "Full Claro" bundle allowance, Movistar's unlimited international WhatsApp perk) — they're simply empty for other operators. Current dataset: **116 normalized plan observations across 9 operators in 2 countries, across 4 scrape runs (2 per country)**.

**Competitive scoring.** Each plan in the latest run is scored 0–100 against comparable plans only — unlimited-data plans, tiered-data plans, and add-on bundles are scored within their own group, since comparing them directly would be meaningless. Default weights are price 40%, data 30%, international benefits 15%, extras 15% (streaming, social apps, data/TikTok bonuses); each dimension is min-max normalized within its group, unlimited data is treated as 1.25× the group's highest finite allowance for comparability, and a dimension with no signal in a group (e.g. "international" for a domestic-only tier) is dropped and its weight redistributed rather than penalizing every plan equally. Every plan gets a rank, a percentile, and flagged strengths/weaknesses. The weights are exposed as sliders in the dashboard precisely because there is no single objectively correct way to weigh price against benefits — the framework makes that judgment call explicit and adjustable rather than hard-coding one answer.

**Run-over-run alerts.** `analysis.py` compares the two most recent scrape runs and classifies every difference: new or discontinued plans, price increases/decreases (with a ±10% "notable" threshold), data allowance changes (including unlimited↔tiered flips), feature flips, and benefit changes — plus operator-level changes like a new hero headline or featured plan. A deterministic template layer turns that structured diff into per-operator narratives and a top-line executive summary, without an LLM in the loop, so the same diff always produces the same narrative.

## Handling heterogeneous sources

Real competitor websites don't expose data uniformly, and the extraction layer had to reason about each site rather than run one generic scraper. Three examples from the current implementation:

- **Entel** doesn't render plan data in visible DOM text at all — it's a JSON payload inside a custom element's attribute, parsed directly from `eds-card`.
- **AT&T**'s plan data isn't reachable via a direct HTTP fetch (403 bot protection), so extraction runs inside a real browser session instead.
- **T-Mobile** has a cookie-consent banner that intercepts pointer events even while visually hidden, which had to be accounted for before interacting with pricing tiles.

These aren't edge cases to work around once — they're evidence that any market-monitoring system has to handle real, inconsistent source structure, and the extraction layer (driven by [Claude Code](https://claude.com/product/claude-code) and Playwright browser automation) is built to reason about each operator individually via a per-operator config rather than assume a single page shape.

## Current implementation coverage

| Country | Operators | Plan observations | Scrape runs |
|---|---|---|---|
| 🇵🇪 Peru | Movistar, Claro, Entel, Bitel (4) | 77 | 2 |
| 🇺🇸 United States | Verizon, AT&T, T-Mobile, Spectrum Mobile, Xfinity Mobile (5) | 39 | 2 |
| **Total** | **9 operators** | **116** | **4** |

This is current coverage, not a ceiling — see below.

## Country- and market-agnostic architecture

Nothing in the ingestion, validation, scoring, or dashboard layer is Peru- or US-specific. Adding the US market to an initially Peru-only pipeline required exactly one new config file and a set of operator-specific extraction notes — `append_rows.py` and `validate_csv.py` were not touched. Extending to a new market follows the same three steps:

1. Add `config/operators/<country_code>.json` describing each operator's URL, popup-dismissal strategy, and plan-card selectors.
2. Add an "Operator notes" entry in `.claude/commands/benchmark-postpaid.md` documenting that country's site-specific extraction quirks.
3. Run `/benchmark-postpaid <country_code>` — a new `data/<country_code>_postpaid_plans.csv` is created automatically, and the dashboard picks it up on the next build with no code changes.

The same pattern — config-driven monitoring of heterogeneous competitor sources, standardized into one schema, scored and alerted on automatically — applies to any subscription-priced market, not only telecom. This project is one instance of a broader interest: using AI agents and analytics engineering to automate recurring business research workflows.

## Repository structure

```
.
├── .claude/commands/benchmark-postpaid.md   # Slash command: scraping steps, schema, per-operator extraction notes
├── assets/logos/                            # Operator brand marks used by the dashboard
├── config/operators/                        # One JSON registry per country (pe.json, us.json, ...)
├── data/                                    # One CSV per country, append-only history
├── docs/
│   ├── index.html                           # Generated interactive dashboard (published via GitHub Pages)
│   └── screenshots/                         # Dashboard screenshots used in this README
└── scripts/telecom/
    ├── append_rows.py                       # Schema-enforced CSV writer
    ├── validate_csv.py                      # Post-run integrity checks
    ├── analysis.py                          # Run-over-run diff, alerts, weighted scoring
    └── build_dashboard.py                   # Generates docs/index.html from the CSVs
```

## How to run it locally

```bash
# 1. Monitor + extract a market (drives a Claude Code + Playwright browser session)
/benchmark-postpaid pe

# 2. Everything below is plain Python 3, stdlib only
python3 scripts/telecom/validate_csv.py --country pe
python3 scripts/telecom/build_dashboard.py

# 3. Open the result
open docs/index.html
```

## Tech stack

- **Claude Code** custom slash command + **Playwright** browser automation for AI-agent-driven monitoring and extraction
- **Python 3**, standard library only (`csv`, `json`, `re`, `glob`) — zero external dependencies for ingestion, validation, and analytics
- **Chart.js** (the dashboard's only third-party dependency) + vanilla HTML/CSS/JS — no framework, no build step, self-contained single file
- **GitHub Pages** for deployment

## License

MIT — see [LICENSE](LICENSE).
