# /benchmark-postpaid

Extract postpaid mobile plan data for all telecom operators registered for a given country, and append the results to `data/<country>_postpaid_plans.csv` with a fresh timestamp. Never overwrite existing rows — only append.

**Usage:** `/benchmark-postpaid <country_code>` (e.g. `/benchmark-postpaid pe`)

---

## Step 1: Resolve country and timestamp

- `COUNTRY` = the country code argument, lowercased (e.g. `pe`, `us`).
- Run:
  ```bash
  date -u +"%Y-%m-%dT%H:%M:%SZ"
  ```
  Store this value as `SCRAPED_AT`. Every row written in this run uses the same timestamp.

---

## Step 2: Load operator registry

Read `config/operators/{COUNTRY}.json`. The `operators` array defines which sites to scrape, in what order, and their `currency`. If the file doesn't exist, stop and tell the user to create it (see "Adding a new country" below).

---

## Step 3: Scrape each operator

For each operator in the registry, follow this sequence.

### 3a. Navigate and dismiss overlays

Navigate to the operator's `url`, then apply its `pre_extraction` method using the operator-specific notes for this country (see "Operator notes" below).

### 3b. Extract page-level metadata

Run a `browser_evaluate` call to capture:
- `page_h1`: the main H1 headline
- `global_promo_message`: the campaign banner text visible across the full page

### 3c. Extract plan cards per segment

For each segment listed in the operator's `segments` array, locate the plan cards using the operator's `plan_carousel_selector` and the DOM-specific guidance in "Operator notes" below.

For each plan card, extract:

| Field | What to extract |
|-------|----------------|
| `plan_name` | The plan title text |
| `price_regular` | Regular monthly price, numeric, no currency symbol |
| `price_promo` | Promotional price if shown (numeric); empty if not shown |
| `promo_duration_months` | Duration of the promo price (numeric); empty if none |
| `data_gb_regular` | Data GB after promo / base data |
| `data_gb_promo` | Data GB during promo period; empty if no promo |
| `data_type` | Description of data (e.g. "Unlimited apps for 12 months") |
| `calls_unlimited` | TRUE / FALSE |
| `sms_unlimited` | TRUE / FALSE |
| `intl_data_gb` | International data GB (numeric); empty if none |
| `intl_coverage` | International roaming zones text |
| `intl_calls_min` | International call minutes text |
| `bonus_gb` | Bonus GB on top of base data; empty if none |
| `bonus_duration_months` | Duration of the bonus GB; empty if none |
| `full_claro_bonus_gb_promo` | Claro "Full Claro" bundle bonus GB (promo); empty for other operators |
| `full_claro_bonus_gb_base` | Claro "Full Claro" bundle bonus GB (base); empty for other operators |
| `streaming_services` | Streaming platforms included (text) |
| `social_apps_unlimited` | TRUE / FALSE — social apps zero-rated |
| `whatsapp_viajero_ilimitado` | TRUE / FALSE — Movistar's unlimited international WhatsApp perk |
| `tiktok_bonus_gb` | TikTok bonus GB (numeric); empty if none |
| `other_discounts` | Semicolon-separated list of other benefits |
| `discount_message` | Exact discount label shown on the card |
| `campaign_badge` | Visual badge on card (e.g. "NEW", "Recommended plan") |
| `customer_segment` | From the segment config (e.g. "New line", "Portability", "Renewal", "All") |
| `customer_segment_note` | Plain-text explanation of the operator's segmentation model |
| `is_online_exclusive` | TRUE / FALSE — from the segment config |
| `is_featured` | TRUE if the card is visually highlighted as recommended |

Operator-level fields to add to every row:
- `scraped_at`: the `SCRAPED_AT` value from Step 1
- `operator`: the operator's `name` field
- `currency`: the operator's `currency` field (e.g. "PEN", "USD")
- `plan_category`: human-readable category (e.g. "Postpaid portability plan")
- `page_h1`: from Step 3b
- `global_promo_message`: from Step 3b
- `source_url`: the operator's `url`

> `full_claro_bonus_gb_promo`, `full_claro_bonus_gb_base`, and `whatsapp_viajero_ilimitado` are operator-specific bundle fields kept under their original product names. They will be empty for every operator that doesn't offer that exact bundle.

### 3d. Build plan_id

Format: `{operator_id}_{category_slug}_{price_integer}_{segment_id}`

Examples:
- `movistar_pospago_6990_portabilidad`
- `claro_max_ilimitado_7990`

Rules:
- `price_integer` = `price_regular` × 100, as integer (39.90 → 3990)
- `category_slug` = lowercase, spaces replaced with `_`, accents removed
- Omit `_{segment_id}` suffix when the operator's segments are all `"All"` (i.e. it doesn't differentiate by customer segment)

---

## Step 4: Write rows to CSV

Serialize all extracted rows as a JSON array and pipe to the append script:

```bash
echo '<json_array>' | python3 scripts/telecom/append_rows.py --country {COUNTRY}
```

Or write to a temp file first:

```bash
python3 scripts/telecom/append_rows.py --country {COUNTRY} /tmp/telecom_rows.json
```

The script uses `csv.DictWriter` — it will fail loudly if any field name is wrong or if a row has extra keys.

---

## Step 5: Validate

```bash
python3 scripts/telecom/validate_csv.py --country {COUNTRY}
```

This checks that every row has exactly 35 fields, timestamps are valid ISO 8601, `plan_id` is non-empty, and `source_url` starts with `http`. Surface any errors before reporting success.

---

## Step 6: Report

Print:
- How many rows were appended
- Which operators were scraped
- The `scraped_at` timestamp used
- Any validation warnings

---

## CSV schema (35 columns, canonical order)

```
scraped_at, operator, currency, plan_id, plan_category, plan_name,
price_regular, price_promo, promo_duration_months,
data_gb_regular, data_gb_promo, data_type,
calls_unlimited, sms_unlimited,
intl_data_gb, intl_coverage, intl_calls_min,
bonus_gb, bonus_duration_months,
full_claro_bonus_gb_promo, full_claro_bonus_gb_base,
streaming_services, social_apps_unlimited,
whatsapp_viajero_ilimitado, tiktok_bonus_gb,
other_discounts, discount_message, campaign_badge,
customer_segment, customer_segment_note,
is_online_exclusive, is_featured,
page_h1, global_promo_message, source_url
```

**NEVER use string concatenation to build CSV rows. Always pass data through `append_rows.py`.**

---

## Operator notes

### Peru (pe)

- **Movistar**: Remove the exit-intent overlay before interacting with the page:
  ```js
  document.querySelectorAll('.atm-c2c, .atm-c2c-lb-overlay, [id*="onexit"]').forEach(el => el.remove());
  ```
  All tab content is simultaneously present in the DOM (Swiper carousel). Filter `.swiper-slide` elements by the segment's tab context. Tabs: Online, Portabilidad, Renovacion, Plan Adicional.
- **Claro**: Dismiss the subscription popup by clicking the button with text "Aún no". All slides are in the DOM via a Slick carousel. Use `.slick-slide:not(.slick-cloned)` to avoid duplicates. Tabs: Max Ilimitado (tabIndex 0), Max (tabIndex 1).
- **Entel** (`https://www.entel.pe/planes/postpago`): No overlay to dismiss. Plan data is NOT in the rendered DOM — it's a JSON array in the `eds-card` attribute of `<andino-card-planes-moviles-ecommerce>`; read it with `document.querySelector('andino-card-planes-moviles-ecommerce').getAttribute('eds-card')` and `JSON.parse` it directly. Each entry has `type` (plan label incl. price), `title` (GB or "Todo ilimitado"), `price`/`priceLater` (promo vs regular), `label.text`/`label.secondText` (discount badge, e.g. "Portabilidad"), `chupalla.text` ("recomendado" marks the featured card), `tagSavings.text` (a conditional portability-only bonus GB — applies only if the customer does portability, do not fold it into `bonus_gb` for the generic "Todos" segment), and `details[]` (feature lines — "Apps ilimitadas" vs plain "Apps" distinguishes `social_apps_unlimited`; a "Roaming: N GB en 50 países" line gives `intl_data_gb`/`intl_coverage`, or "Roaming: WhatsApp ilimitado..." sets `whatsapp_viajero_ilimitado=TRUE` instead). Plan ids ending in "SD" are Solo Digital (online-exclusive). The "Quiero ser cliente"/"Soy cliente Entel" tabs did not change the `eds-card` data in testing — treat as one undifferentiated segment.
- **Bitel** (`https://bitel.com.pe/planes/control/ilimitado`): No overlay. Plain HTML, no carousel/web-component — locate the 9 plan cards via every `<a>` whose text is exactly "Lo quiero" (not `<button>` — an easy mistake), then walk up ~5 parent levels to the card container holding the title, an optional "Portabilidad" badge, the price block ("Paga ahora" + promo price + either "Mensual" or "x N meses, luego S/X.XX"), and the feature list. Each card renders twice in the DOM (compact + "Ver más" expanded modal with identical data) — dedupe by title before parsing. Cards with a "Portabilidad" badge and a %dscto are `customer_segment="Portabilidad"`; flat-priced cards with no badge are `customer_segment="Linea nueva"`. A trailing "Bitel Beneficios" loyalty block is not a plan — exclude it.

### United States (us)

- **AT&T** (`https://www.att.com/plans/unlimited-data-plans/`): Direct automated fetches return HTTP 403 (bot protection) — a real browser session loads normally, no cookie banner blocked interaction in the verified run. Plans are tiers, not acquisition-channel tabs, in a Slick carousel (`.slick-slide:not(.slick-cloned)`, `.plan-card-heading`/`.plan-card-price`): **Value 2.0** ($30/mo), **Extra 2.0** ($40/mo, 100GB high-speed data), **Premium 2.0** ($50/mo, unlimited premium data, 100GB hotspot), **Elite 2.0** ($70/mo, 250GB hotspot, intl data). Prices shown are "per line when you get 4 lines" (after AutoPay/paperless/wireless discounts) — use that as `price_regular` and note the condition in `discount_message`.
- **Verizon** (`https://www.verizon.com/plans/unlimited/`): No cookie banner blocked interaction in the verified run. Single base **Simplicity** plan ($30/mo for 1 line, after AutoPay + Switcher discount, under the `h1`) plus a separate carousel of ~10 add-on bundles (`group[aria-label^='Carousel'] > [aria-label^='Slide N of 10'] > article.service`, each with an `h3` title and a promo/regular price pair). Treat the base plan and each bundle as separate rows; `plan_category` should distinguish "Base plan" from "Add-on bundle".
- **T-Mobile** (`https://www.t-mobile.com/cell-phone-plans`): OneTrust cookie banner (`#onetrust-consent-sdk`) intercepts pointer events even when not visibly blocking — dismiss via `#onetrust-accept-btn-handler` before interacting. No tabs — plans are filtered by a line-count radiogroup (`#tiles-lines-N`, 1-8 lines); the default view is a 3-line promo, select `#tiles-lines-1` for 1-line pricing. Tiers (`li > h3` plan name with sibling price divs): **Experience Beyond** ($105/mo, premium data, Netflix+Hulu+Apple TV), **Experience More** ($90/mo, Netflix, 60GB hotspot), **Essentials** ($65/mo, 50GB then throttled). A lower "Compare" widget duplicates the same 3 plans but its 55+/Military/First Responder segment tabs did not reliably persist in the DOM across interactions — segment-specific pricing (e.g. Essentials Choice 55) needs a fresh run to verify.
- **Spectrum Mobile** (`https://www.spectrum.com/mobile/plans`, cable MVNO on Verizon's network): No overlay. Plain HTML, no carousel — 3 tiers render as flat text blocks readable via `document.body.innerText`: **Unlimited Plus** ($40/mo per additional line, premium data reduced after 50GB), **Unlimited** ($30/mo, reduced after 30GB), **By the Gig** ($20/mo first GB, then $5/GB metered). Pricing is "per additional line" and requires an active Spectrum Internet subscription — note that in `customer_segment_note`. No new-line/portability/renewal tabs.
- **Xfinity Mobile** (`https://www.xfinity.com/learn/mobile/plan`, cable MVNO on Verizon's network — note the URL is `/learn/mobile/plan`, not `/mobile/plans`, which 404s): No overlay. Plain HTML, no carousel — 2 tiers via `document.body.innerText`: **Mobile Select** ($30/mo regular, $0/mo for the first year with Xfinity Internet) and **Mobile Plus** ($45/mo regular, $15/mo first year), both unlimited talk/text/data in the US plus unlimited international data in 215+ destinations; Plus adds 4K video and device protection vs Select's 720p. Regular price requires an active Xfinity Internet subscription — note that in `customer_segment_note`; capture the promo separately in `price_promo`/`promo_duration_months`.

---

## Adding a new country (e.g. United States — `us`)

1. Create `config/operators/us.json` with an `operators` array. Each entry needs:
   - `id`, `name`, `country`, `currency`, `url`
   - `pre_extraction` method and relevant selector
   - `plan_carousel_selector` for the DOM element containing plan cards
   - `segments` array with tab structure

2. Add an "Operator notes" subsection above for the new country describing:
   - Any site-specific DOM quirks
   - How to dismiss popups or overlays
   - Whether plan tabs are simultaneously in the DOM or loaded on click

3. Run `/benchmark-postpaid us` — it writes to `data/us_postpaid_plans.csv` automatically.

No changes to `append_rows.py` or `validate_csv.py` are needed — both are country-agnostic and driven entirely by the `--country` flag.
