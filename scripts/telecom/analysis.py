"""
Run-over-run diff/alerts and weighted market scoring for postpaid-plan benchmarks.

Reads data/<country>_postpaid_plans.csv (the append-only history written by
append_rows.py) and derives two things:

  - compute_diff(): what changed between the two most recent scrape runs
    (price moves, new/discontinued plans, feature flips).
  - compute_market_scores(): a weighted 0-100 score per plan in the latest
    run, benchmarked against comparable plans in the same country, with
    per-dimension strengths/weaknesses.

plan_id bakes the price into itself (see append_rows.py), so it cannot be
used to track "the same plan" across runs once its price changes. Identity
across runs is instead (operator, plan_name, customer_segment) — verified
against real data that the same plan_name legitimately repeats across
different customer_segment tabs (e.g. Movistar PE), so segment must stay
part of the key.

Stdlib only, no external dependencies.
"""
import csv
import glob
import os
import re
import sys

REPO_ROOT = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", ".."))
DATA_DIR = os.path.join(REPO_ROOT, "data")

sys.path.insert(0, os.path.dirname(__file__))
from append_rows import COLUMNS  # noqa: E402  (canonical column list, reused not redefined)

NUMERIC_FIELDS = {
    "price_regular", "price_promo", "promo_duration_months",
    "data_gb_regular", "data_gb_promo", "intl_data_gb",
    "bonus_gb", "bonus_duration_months", "tiktok_bonus_gb",
}
BOOL_FIELDS = {
    "calls_unlimited", "sms_unlimited", "social_apps_unlimited",
    "whatsapp_viajero_ilimitado", "is_online_exclusive", "is_featured",
}
UNLIMITED_RE = re.compile(r"unlimited|ilimitad", re.IGNORECASE)

DEFAULT_WEIGHTS = {"price": 0.40, "data": 0.30, "international": 0.15, "extras": 0.15}
NOTABLE_PCT_THRESHOLD = 10.0


def csv_path(country: str) -> str:
    return os.path.join(DATA_DIR, f"{country.lower()}_postpaid_plans.csv")


def discover_countries() -> list:
    """Country codes derived from whatever data/*_postpaid_plans.csv files exist."""
    paths = glob.glob(os.path.join(DATA_DIR, "*_postpaid_plans.csv"))
    codes = [os.path.basename(p)[: -len("_postpaid_plans.csv")] for p in paths]
    return sorted(codes)


def load_rows(country: str) -> list:
    path = csv_path(country)
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def coerce_row(row: dict) -> dict:
    """Copy of row with NUMERIC_FIELDS -> float|None and BOOL_FIELDS -> True/False/None."""
    out = dict(row)
    for field in NUMERIC_FIELDS:
        raw = (out.get(field) or "").strip()
        out[field] = float(raw) if raw else None
    for field in BOOL_FIELDS:
        raw = (out.get(field) or "").strip().upper()
        out[field] = {"TRUE": True, "FALSE": False}.get(raw)
    return out


def is_unlimited(row: dict) -> bool:
    """row must already be coerced (data_gb_regular is float|None)."""
    if row.get("data_gb_regular") is not None:
        return False
    data_type = row.get("data_type") or ""
    plan_category = row.get("plan_category") or ""
    return bool(UNLIMITED_RE.search(data_type) or UNLIMITED_RE.search(plan_category))


def classify_group(row: dict) -> str:
    """Comparable-plan bucket for scoring. row must already be coerced."""
    if (row.get("plan_category") or "") == "Add-on bundle":
        return "addon_bundle"
    if is_unlimited(row):
        return "unlimited_postpaid"
    return "tiered_postpaid"


def list_runs(rows: list) -> list:
    """Distinct scraped_at values, ascending (ISO8601 strings sort chronologically)."""
    return sorted({row["scraped_at"] for row in rows})


def latest_two_runs(rows: list):
    """(previous_ts, latest_ts). previous_ts is None if fewer than 2 distinct runs exist."""
    runs = list_runs(rows)
    if not runs:
        return None, None
    if len(runs) == 1:
        return None, runs[0]
    return runs[-2], runs[-1]


def plan_key(row: dict):
    return (row.get("operator", ""), row.get("plan_name", ""), row.get("customer_segment", ""))


def rows_for_run(rows: list, scraped_at: str):
    """Index coerced rows for one run by plan_key(). Returns (index, warnings)."""
    index = {}
    warnings = []
    for row in rows:
        if row["scraped_at"] != scraped_at:
            continue
        coerced = coerce_row(row)
        key = plan_key(coerced)
        if key in index:
            warnings.append(
                f"Duplicate plan_key {key} in run {scraped_at}; kept first occurrence"
            )
            continue
        index[key] = coerced
    return index, warnings


def _fmt(value):
    return "" if value is None else value


def _price_alert(key, previous, latest, previous_run, latest_run):
    prev_price = previous.get("price_regular")
    new_price = latest.get("price_regular")
    if prev_price is None or new_price is None or prev_price == new_price:
        return None
    delta = new_price - prev_price
    delta_pct = (delta / prev_price * 100) if prev_price else None
    operator, plan_name, segment = key
    direction = "increased" if delta > 0 else "decreased"
    pct_txt = f" ({delta_pct:+.1f}%)" if delta_pct is not None else ""
    return {
        "type": "price_increase" if delta > 0 else "price_decrease",
        "operator": operator,
        "plan_name": plan_name,
        "customer_segment": segment,
        "plan_category": latest.get("plan_category", ""),
        "previous_run": previous_run,
        "latest_run": latest_run,
        "field": "price_regular",
        "previous_value": prev_price,
        "latest_value": new_price,
        "delta": delta,
        "delta_pct": delta_pct,
        "severity": "notable" if delta_pct is not None and abs(delta_pct) >= NOTABLE_PCT_THRESHOLD else "info",
        "summary": (
            f"{operator} {plan_name} ({segment}): price {direction} "
            f"{abs(delta):.2f} {latest.get('currency', '')}{pct_txt}, "
            f"from {prev_price:.2f} to {new_price:.2f}"
        ),
    }


def _data_alert(key, previous, latest, previous_run, latest_run):
    prev_unlimited, new_unlimited = is_unlimited(previous), is_unlimited(latest)
    operator, plan_name, segment = key

    if prev_unlimited != new_unlimited:
        direction = "became unlimited" if new_unlimited else "lost unlimited data"
        return {
            "type": "feature_change",
            "operator": operator,
            "plan_name": plan_name,
            "customer_segment": segment,
            "plan_category": latest.get("plan_category", ""),
            "previous_run": previous_run,
            "latest_run": latest_run,
            "field": "data_type",
            "previous_value": previous.get("data_type", ""),
            "latest_value": latest.get("data_type", ""),
            "delta": None,
            "delta_pct": None,
            "severity": "notable",
            "summary": f"{operator} {plan_name} ({segment}): {direction}",
        }

    prev_gb, new_gb = previous.get("data_gb_regular"), latest.get("data_gb_regular")
    if prev_gb is None or new_gb is None or prev_gb == new_gb:
        return None
    delta = new_gb - prev_gb
    delta_pct = (delta / prev_gb * 100) if prev_gb else None
    direction = "increased" if delta > 0 else "decreased"
    pct_txt = f" ({delta_pct:+.1f}%)" if delta_pct is not None else ""
    return {
        "type": "data_increase" if delta > 0 else "data_decrease",
        "operator": operator,
        "plan_name": plan_name,
        "customer_segment": segment,
        "plan_category": latest.get("plan_category", ""),
        "previous_run": previous_run,
        "latest_run": latest_run,
        "field": "data_gb_regular",
        "previous_value": prev_gb,
        "latest_value": new_gb,
        "delta": delta,
        "delta_pct": delta_pct,
        "severity": "notable" if delta_pct is not None and abs(delta_pct) >= NOTABLE_PCT_THRESHOLD else "info",
        "summary": f"{operator} {plan_name} ({segment}): data {direction} {abs(delta):.0f}GB{pct_txt}",
    }


def _feature_alerts(key, previous, latest, previous_run, latest_run):
    operator, plan_name, segment = key
    alerts = []
    for field in sorted(BOOL_FIELDS):
        prev_val, new_val = previous.get(field), latest.get(field)
        if prev_val is None or new_val is None or prev_val == new_val:
            continue
        alerts.append({
            "type": "feature_change",
            "operator": operator,
            "plan_name": plan_name,
            "customer_segment": segment,
            "plan_category": latest.get("plan_category", ""),
            "previous_run": previous_run,
            "latest_run": latest_run,
            "field": field,
            "previous_value": prev_val,
            "latest_value": new_val,
            "delta": None,
            "delta_pct": None,
            "severity": "notable",
            "summary": f"{operator} {plan_name} ({segment}): {field} changed from {prev_val} to {new_val}",
        })
    return alerts


BENEFIT_NUMERIC_FIELDS = {
    "bonus_gb": "GB de bono",
    "intl_data_gb": "GB de datos internacionales",
    "tiktok_bonus_gb": "GB de bono TikTok",
}
BENEFIT_STRING_FIELDS = {
    "streaming_services": "servicios de streaming",
    "other_discounts": "otros beneficios",
    "discount_message": "mensaje de descuento",
    "campaign_badge": "badge de campana",
}


def _benefit_numeric_alert(key, field, label, previous, latest, previous_run, latest_run):
    prev_val, new_val = previous.get(field), latest.get(field)
    if prev_val is None and new_val is None:
        return None
    if prev_val == new_val:
        return None
    operator, plan_name, segment = key
    if prev_val is None:
        return {
            "type": "benefit_increase",
            "operator": operator, "plan_name": plan_name, "customer_segment": segment,
            "plan_category": latest.get("plan_category", ""),
            "previous_run": previous_run, "latest_run": latest_run,
            "field": field, "previous_value": prev_val, "latest_value": new_val,
            "delta": None, "delta_pct": None, "severity": "info",
            "summary": f"{operator} {plan_name} ({segment}): ahora incluye {new_val:.0f} {label}",
        }
    if new_val is None:
        return {
            "type": "benefit_decrease",
            "operator": operator, "plan_name": plan_name, "customer_segment": segment,
            "plan_category": latest.get("plan_category", ""),
            "previous_run": previous_run, "latest_run": latest_run,
            "field": field, "previous_value": prev_val, "latest_value": new_val,
            "delta": None, "delta_pct": None, "severity": "notable",
            "summary": f"{operator} {plan_name} ({segment}): perdio el beneficio de {label} ({prev_val:.0f})",
        }
    delta = new_val - prev_val
    delta_pct = (delta / prev_val * 100) if prev_val else None
    direction = "increased" if delta > 0 else "decreased"
    pct_txt = f" ({delta_pct:+.1f}%)" if delta_pct is not None else ""
    return {
        "type": "benefit_increase" if delta > 0 else "benefit_decrease",
        "operator": operator, "plan_name": plan_name, "customer_segment": segment,
        "plan_category": latest.get("plan_category", ""),
        "previous_run": previous_run, "latest_run": latest_run,
        "field": field, "previous_value": prev_val, "latest_value": new_val,
        "delta": delta, "delta_pct": delta_pct,
        "severity": "notable" if delta_pct is not None and abs(delta_pct) >= NOTABLE_PCT_THRESHOLD else "info",
        "summary": f"{operator} {plan_name} ({segment}): {label} {direction} de {prev_val:.0f} a {new_val:.0f}{pct_txt}",
    }


def _string_benefit_alerts(key, previous, latest, previous_run, latest_run):
    operator, plan_name, segment = key
    alerts = []
    for field, label in BENEFIT_STRING_FIELDS.items():
        prev_val = (previous.get(field) or "").strip()
        new_val = (latest.get(field) or "").strip()
        if prev_val == new_val:
            continue
        if not prev_val and new_val:
            alert_type, summary = "benefit_added", f"{operator} {plan_name} ({segment}): nuevo {label} - \"{new_val}\""
        elif prev_val and not new_val:
            alert_type, summary = "benefit_removed", f"{operator} {plan_name} ({segment}): se quito {label} (antes: \"{prev_val}\")"
        else:
            alert_type, summary = "promo_changed", f"{operator} {plan_name} ({segment}): cambio {label} de \"{prev_val}\" a \"{new_val}\""
        alerts.append({
            "type": alert_type,
            "operator": operator, "plan_name": plan_name, "customer_segment": segment,
            "plan_category": latest.get("plan_category", ""),
            "previous_run": previous_run, "latest_run": latest_run,
            "field": field, "previous_value": prev_val, "latest_value": new_val,
            "delta": None, "delta_pct": None,
            "severity": "notable" if alert_type in ("benefit_added", "benefit_removed") else "info",
            "summary": summary,
        })
    return alerts


def _operator_communication_alerts(rows_by_operator_run: dict, previous_run, latest_run) -> list:
    """rows_by_operator_run: operator -> {run_ts: representative coerced row}."""
    alerts = []
    for operator, by_run in sorted(rows_by_operator_run.items()):
        previous = by_run.get(previous_run)
        latest = by_run.get(latest_run)
        if previous is None or latest is None:
            continue
        for field, label in (("page_h1", "titular de la pagina"), ("global_promo_message", "mensaje de campana")):
            prev_val = (previous.get(field) or "").strip()
            new_val = (latest.get(field) or "").strip()
            if prev_val == new_val:
                continue
            alerts.append({
                "type": "communication_change",
                "operator": operator, "plan_name": None, "customer_segment": None,
                "plan_category": None,
                "previous_run": previous_run, "latest_run": latest_run,
                "field": field, "previous_value": prev_val, "latest_value": new_val,
                "delta": None, "delta_pct": None, "severity": "info",
                "summary": f"{operator}: cambio su {label} de \"{prev_val}\" a \"{new_val}\"",
            })
        prev_featured = previous.get("_featured_plan_name")
        new_featured = latest.get("_featured_plan_name")
        if prev_featured != new_featured and (prev_featured or new_featured):
            alerts.append({
                "type": "communication_change",
                "operator": operator, "plan_name": None, "customer_segment": None,
                "plan_category": None,
                "previous_run": previous_run, "latest_run": latest_run,
                "field": "featured_plan", "previous_value": prev_featured, "latest_value": new_featured,
                "delta": None, "delta_pct": None, "severity": "info",
                "summary": f"{operator}: cambio su plan destacado de \"{prev_featured or '(ninguno)'}\" a \"{new_featured or '(ninguno)'}\"",
            })
    return alerts


def compute_diff(rows: list, country: str) -> dict:
    previous_run, latest_run = latest_two_runs(rows)
    if previous_run is None:
        return {
            "country": country,
            "has_history": False,
            "previous_run": None,
            "latest_run": latest_run,
            "alerts": [],
            "warnings": [],
        }

    previous_index, warnings_prev = rows_for_run(rows, previous_run)
    latest_index, warnings_latest = rows_for_run(rows, latest_run)
    warnings = warnings_prev + warnings_latest

    alerts = []
    for key, latest in latest_index.items():
        previous = previous_index.get(key)
        if previous is None:
            operator, plan_name, segment = key
            alerts.append({
                "type": "new_plan",
                "operator": operator,
                "plan_name": plan_name,
                "customer_segment": segment,
                "plan_category": latest.get("plan_category", ""),
                "previous_run": None,
                "latest_run": latest_run,
                "field": None,
                "previous_value": None,
                "latest_value": None,
                "delta": None,
                "delta_pct": None,
                "severity": "notable",
                "summary": f"{operator} {plan_name} ({segment}): new plan",
            })
            continue

        for alert in (
            _price_alert(key, previous, latest, previous_run, latest_run),
            _data_alert(key, previous, latest, previous_run, latest_run),
        ):
            if alert:
                alerts.append(alert)
        for field, label in BENEFIT_NUMERIC_FIELDS.items():
            alert = _benefit_numeric_alert(key, field, label, previous, latest, previous_run, latest_run)
            if alert:
                alerts.append(alert)
        alerts.extend(_feature_alerts(key, previous, latest, previous_run, latest_run))
        alerts.extend(_string_benefit_alerts(key, previous, latest, previous_run, latest_run))

    for key, previous in previous_index.items():
        if key in latest_index:
            continue
        operator, plan_name, segment = key
        alerts.append({
            "type": "discontinued_plan",
            "operator": operator,
            "plan_name": plan_name,
            "customer_segment": segment,
            "plan_category": previous.get("plan_category", ""),
            "previous_run": previous_run,
            "latest_run": None,
            "field": None,
            "previous_value": None,
            "latest_value": None,
            "delta": None,
            "delta_pct": None,
            "severity": "notable",
            "summary": f"{operator} {plan_name} ({segment}): discontinued",
        })

    rows_by_operator_run = {}
    for run_ts, index in ((previous_run, previous_index), (latest_run, latest_index)):
        by_operator = {}
        for row in index.values():
            by_operator.setdefault(row.get("operator", ""), []).append(row)
        for operator, op_rows in by_operator.items():
            featured = next((r.get("plan_name") for r in op_rows if r.get("is_featured")), None)
            representative = dict(op_rows[0])
            representative["_featured_plan_name"] = featured
            rows_by_operator_run.setdefault(operator, {})[run_ts] = representative
    alerts.extend(_operator_communication_alerts(rows_by_operator_run, previous_run, latest_run))

    return {
        "country": country,
        "has_history": True,
        "previous_run": previous_run,
        "latest_run": latest_run,
        "alerts": alerts,
        "warnings": warnings,
    }


def build_operator_narratives(diff: dict) -> dict:
    """Deterministic, template-based (no LLM) per-operator narrative + global executive summary."""
    if not diff.get("has_history"):
        return {"executive_summary": [], "by_operator": {}}

    by_operator = {}
    for alert in diff["alerts"]:
        by_operator.setdefault(alert["operator"], []).append(alert)

    narratives = {}
    most_changes = (None, -1)
    for operator, op_alerts in sorted(by_operator.items()):
        counts = {}
        for a in op_alerts:
            counts[a["type"]] = counts.get(a["type"], 0) + 1

        parts = []
        if counts.get("new_plan"):
            parts.append(f"{counts['new_plan']} plan(es) nuevo(s)")
        if counts.get("discontinued_plan"):
            parts.append(f"{counts['discontinued_plan']} plan(es) discontinuado(s)")

        price_inc = [a for a in op_alerts if a["type"] == "price_increase" and a["delta_pct"] is not None]
        price_dec = [a for a in op_alerts if a["type"] == "price_decrease" and a["delta_pct"] is not None]
        if price_inc:
            avg_pct = sum(a["delta_pct"] for a in price_inc) / len(price_inc)
            parts.append(f"precio subio en {len(price_inc)} plan(es) (+{avg_pct:.1f}% prom.)")
        if price_dec:
            avg_pct = sum(a["delta_pct"] for a in price_dec) / len(price_dec)
            parts.append(f"precio bajo en {len(price_dec)} plan(es) ({avg_pct:.1f}% prom.)")

        benefit_inc = [a for a in op_alerts if a["type"] == "benefit_increase"]
        benefit_dec = [a for a in op_alerts if a["type"] == "benefit_decrease"]
        if benefit_inc:
            parts.append(f"mejoro beneficios en {len(benefit_inc)} plan(es)")
        if benefit_dec:
            parts.append(f"redujo beneficios en {len(benefit_dec)} plan(es)")

        added = [a for a in op_alerts if a["type"] == "benefit_added"]
        removed = [a for a in op_alerts if a["type"] == "benefit_removed"]
        if added:
            parts.append(f"agrego {len(added)} beneficio(s) nuevo(s) (streaming/descuentos)")
        if removed:
            parts.append(f"quito {len(removed)} beneficio(s) (streaming/descuentos)")

        comm = [a for a in op_alerts if a["type"] == "communication_change"]
        if comm:
            details = "; ".join(a["summary"].split(": ", 1)[1] for a in comm)
            parts.append(f"cambio su comunicacion ({details})")
        else:
            parts.append("sin cambios en su mensaje principal")

        sentence = f"{operator}: " + ", ".join(parts) + "." if parts else f"{operator}: sin cambios detectados."
        narratives[operator] = {
            "sentence": sentence,
            "alert_count": len(op_alerts),
            "counts_by_type": counts,
        }
        if len(op_alerts) > most_changes[1]:
            most_changes = (operator, len(op_alerts))

    total_new = sum(n["counts_by_type"].get("new_plan", 0) for n in narratives.values())
    total_discontinued = sum(n["counts_by_type"].get("discontinued_plan", 0) for n in narratives.values())
    total_price_up = sum(n["counts_by_type"].get("price_increase", 0) for n in narratives.values())
    total_price_down = sum(n["counts_by_type"].get("price_decrease", 0) for n in narratives.values())

    executive_summary = [
        f"{total_new} plan(es) nuevo(s) y {total_discontinued} discontinuado(s) en total entre "
        f"{diff['previous_run']} y {diff['latest_run']}.",
        f"El precio subio en {total_price_up} plan(es) y bajo en {total_price_down} plan(es) en todo el mercado.",
    ]
    if most_changes[0]:
        executive_summary.append(f"{most_changes[0]} fue el operador con mas cambios ({most_changes[1]} alertas).")

    return {"executive_summary": executive_summary, "by_operator": narratives}


def _minmax_score(value, values, higher_is_better):
    """0-100 min-max score of value within values (None entries excluded from range)."""
    present = [v for v in values if v is not None]
    if value is None or not present:
        return None
    lo, hi = min(present), max(present)
    if hi == lo:
        return 100.0
    frac = (value - lo) / (hi - lo)
    return 100.0 * (frac if higher_is_better else 1 - frac)


def _effective_gb(row: dict, finite_gbs: list) -> float:
    if is_unlimited(row):
        return (max(finite_gbs) * 1.25) if finite_gbs else 999.0
    return row.get("data_gb_regular") or 0.0


def _extras_signal(row: dict):
    """dict of sub-signal name -> 0/1/None (presence-based or normalized later)."""
    return {
        "streaming": 1.0 if (row.get("streaming_services") or "").strip() else 0.0,
        "bonus_gb": row.get("bonus_gb"),
        "tiktok_bonus_gb": row.get("tiktok_bonus_gb"),
        "social_apps_unlimited": 1.0 if row.get("social_apps_unlimited") else (0.0 if row.get("social_apps_unlimited") is False else None),
        "whatsapp_viajero_ilimitado": 1.0 if row.get("whatsapp_viajero_ilimitado") else (0.0 if row.get("whatsapp_viajero_ilimitado") is False else None),
    }


def _score_group(group_rows: list, weights: dict) -> list:
    finite_gbs = [r["data_gb_regular"] for r in group_rows if r.get("data_gb_regular") is not None]
    effective_gbs = [_effective_gb(r, finite_gbs) for r in group_rows]
    prices = [r.get("price_regular") for r in group_rows]
    intl_gbs = [r.get("intl_data_gb") for r in group_rows]

    extras_raw = [_extras_signal(r) for r in group_rows]
    extras_keys_with_signal = [
        k for k in ("bonus_gb", "tiktok_bonus_gb")
        if any(e[k] is not None for e in extras_raw)
    ]
    bonus_values = {k: [e[k] for e in extras_raw] for k in extras_keys_with_signal}

    # Detect dimensions with zero signal across the whole group, redistribute their weight.
    dims_present = {
        "price": any(p is not None for p in prices),
        "data": any(r.get("data_gb_regular") is not None or is_unlimited(r) for r in group_rows),
        "international": any(
            (r.get("intl_data_gb") is not None) or (r.get("intl_coverage") or "").strip()
            for r in group_rows
        ),
        "extras": True,  # extras always has at least the streaming/social binary signals
    }
    active_weight_total = sum(w for dim, w in weights.items() if dims_present[dim])
    effective_weights = {
        dim: (weights[dim] / active_weight_total if dims_present[dim] and active_weight_total else 0.0)
        for dim in weights
    }

    scored = []
    for i, row in enumerate(group_rows):
        price_score = _minmax_score(row.get("price_regular"), prices, higher_is_better=False)
        data_score = _minmax_score(effective_gbs[i], effective_gbs, higher_is_better=True)

        intl_gb = row.get("intl_data_gb")
        if intl_gb is not None:
            intl_score = _minmax_score(intl_gb, intl_gbs, higher_is_better=True)
        elif (row.get("intl_coverage") or "").strip():
            intl_score = 50.0
        else:
            intl_score = 0.0

        extras = extras_raw[i]
        sub_scores = []
        for k in ("streaming", "social_apps_unlimited", "whatsapp_viajero_ilimitado"):
            if extras[k] is not None:
                sub_scores.append(extras[k] * 100.0)
        for k in extras_keys_with_signal:
            s = _minmax_score(extras[k], bonus_values[k], higher_is_better=True)
            if s is not None:
                sub_scores.append(s)
        extras_score = (sum(sub_scores) / len(sub_scores)) if sub_scores else 0.0

        dim_scores = {
            "price": price_score if price_score is not None else 0.0,
            "data": data_score if data_score is not None else 0.0,
            "international": intl_score,
            "extras": extras_score,
        }
        total = sum(effective_weights[d] * dim_scores[d] for d in dim_scores)

        scored.append({
            "operator": row.get("operator", ""),
            "plan_name": row.get("plan_name", ""),
            "customer_segment": row.get("customer_segment", ""),
            "plan_id": row.get("plan_id", ""),
            "dimension_scores": dim_scores,
            "total_score": total,
        })

    group_size = len(scored)
    scored.sort(key=lambda s: s["total_score"], reverse=True)
    for rank, plan in enumerate(scored, start=1):
        plan["rank_in_group"] = rank
        plan["group_size"] = group_size
        plan["percentile_in_group"] = 100.0 * (group_size - rank) / (group_size - 1) if group_size > 1 else 100.0
        plan["insufficient_group_size"] = group_size < 2

    # Only dimensions with real signal AND actual variance in this group are eligible for
    # strengths/weaknesses. A dimension nobody in the group has data for (e.g. "data" for
    # addon_bundle), or one where every plan ties at the same value (e.g. everyone scoring
    # 0 on "extras"), would otherwise rank-1 everyone and falsely read as a "strength".
    for dim in weights:
        dim_values_desc = sorted((p["dimension_scores"][dim] for p in scored), reverse=True)
        if not dims_present[dim] or dim_values_desc[0] == dim_values_desc[-1]:
            continue
        for plan in scored:
            rank = dim_values_desc.index(plan["dimension_scores"][dim]) + 1
            percentile = 100.0 * (group_size - rank) / (group_size - 1) if group_size > 1 else 50.0
            plan.setdefault("_dim_percentiles", {})[dim] = percentile

    for plan in scored:
        percentiles = plan.pop("_dim_percentiles", {})
        plan["strengths"] = sorted([d for d, p in percentiles.items() if p >= 75], key=lambda d: -percentiles[d])
        plan["weaknesses"] = sorted([d for d, p in percentiles.items() if p <= 25], key=lambda d: percentiles[d])

    return scored


def compute_market_scores(rows: list, country: str, scraped_at: str = None, weights: dict = None) -> dict:
    weights = weights or DEFAULT_WEIGHTS
    assert abs(sum(weights.values()) - 1.0) < 1e-6, "weights must sum to 1.0"

    if scraped_at is None:
        _, scraped_at = latest_two_runs(rows)
    if scraped_at is None:
        return {"country": country, "scraped_at": None, "groups": []}

    run_index, _ = rows_for_run(rows, scraped_at)
    run_rows = list(run_index.values())

    by_group = {}
    for row in run_rows:
        by_group.setdefault(classify_group(row), []).append(row)

    groups = []
    for group_name, group_rows in sorted(by_group.items()):
        groups.append({
            "group_key": group_name,
            "plan_count": len(group_rows),
            "weights": weights,
            "plans": _score_group(group_rows, weights),
        })

    return {"country": country, "scraped_at": scraped_at, "groups": groups}
