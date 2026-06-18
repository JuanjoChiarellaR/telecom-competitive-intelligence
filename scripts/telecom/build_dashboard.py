"""
Generate a single self-contained static HTML dashboard from the postpaid-plan
benchmark CSVs, covering every country found in data/*_postpaid_plans.csv.

No server, no build step: the output is one HTML file with Chart.js loaded
from a CDN and the benchmark data embedded as JSON. Open it directly in a
browser, or publish docs/ via GitHub Pages.

Usage:
    python3 scripts/telecom/build_dashboard.py [--output docs/index.html]
"""
import argparse
import base64
import json
import mimetypes
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(__file__))
import analysis  # noqa: E402

REPO_ROOT = analysis.REPO_ROOT
DEFAULT_OUTPUT = os.path.join(REPO_ROOT, "docs", "index.html")
CONFIG_DIR = os.path.join(REPO_ROOT, "config", "operators")
FALLBACK_BRAND_COLOR = "#6b7280"


def _logo_data_uri(logo_path: str) -> str:
    """Reads an asset file relative to REPO_ROOT and returns a base64 data: URI, or '' if missing."""
    if not logo_path:
        return ""
    full_path = os.path.join(REPO_ROOT, logo_path)
    if not os.path.isfile(full_path):
        return ""
    mime, _ = mimetypes.guess_type(full_path)
    mime = mime or "application/octet-stream"
    with open(full_path, "rb") as f:
        encoded = base64.b64encode(f.read()).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def _load_operator_config(country: str) -> dict:
    """name -> {brand_color, logo_data_uri} for every operator configured for this country."""
    path = os.path.join(CONFIG_DIR, f"{country.lower()}.json")
    if not os.path.isfile(path):
        return {}
    with open(path, encoding="utf-8") as f:
        config = json.load(f)
    result = {}
    for op in config.get("operators", []):
        result[op["name"]] = {
            "brand_color": op.get("brand_color") or FALLBACK_BRAND_COLOR,
            "logo_data_uri": _logo_data_uri(op.get("logo_path", "")),
        }
    return result


def _operator_summary(latest_rows: list, country: str) -> list:
    by_operator = {}
    for row in latest_rows:
        by_operator.setdefault(row["operator"], []).append(row)

    operator_config = _load_operator_config(country)

    summary = []
    for operator, rows in sorted(by_operator.items()):
        prices = [r["price_regular"] for r in rows if r.get("price_regular") is not None]
        featured = next((r.get("plan_name") for r in rows if r.get("is_featured")), None)
        cfg = operator_config.get(operator, {})
        summary.append({
            "operator": operator,
            "plan_count": len(rows),
            "currency": rows[0].get("currency", ""),
            "min_price": min(prices) if prices else None,
            "max_price": max(prices) if prices else None,
            "avg_price": (sum(prices) / len(prices)) if prices else None,
            "brand_color": cfg.get("brand_color", FALLBACK_BRAND_COLOR),
            "logo_data_uri": cfg.get("logo_data_uri", ""),
            "page_h1": rows[0].get("page_h1", ""),
            "global_promo_message": rows[0].get("global_promo_message", ""),
            "featured_plan_name": featured,
        })
    return summary


def build_payload() -> dict:
    countries = {}
    for country in analysis.discover_countries():
        rows = analysis.load_rows(country)
        diff = analysis.compute_diff(rows, country)
        scores = analysis.compute_market_scores(rows, country)
        narratives = analysis.build_operator_narratives(diff)

        latest_index, _ = analysis.rows_for_run(rows, scores["scraped_at"]) if scores["scraped_at"] else ({}, [])
        latest_rows = list(latest_index.values())

        countries[country] = {
            "diff": diff,
            "scores": scores,
            "narratives": narratives,
            "raw_latest_rows": latest_rows,
            "operator_summary": _operator_summary(latest_rows, country),
        }

    return {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "default_weights": analysis.DEFAULT_WEIGHTS,
        "countries": countries,
    }


HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Telecom Competitive Intelligence</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
<style>
  :root { --border: #e2e2e2; --muted: #6b7280; --bg: #f7f7f8; --accent: #2563eb; }
  * { box-sizing: border-box; }
  body { font-family: -apple-system, Segoe UI, Roboto, sans-serif; margin: 0; background: var(--bg); color: #111; }
  header { background: #111827; color: #fff; padding: 16px 24px; display: flex; align-items: center; gap: 24px; flex-wrap: wrap; }
  header h1 { font-size: 18px; margin: 0; }
  header .meta { font-size: 12px; color: #9ca3af; }
  header select { padding: 6px 10px; border-radius: 6px; border: none; font-size: 14px; }
  nav.tabs { display: flex; gap: 4px; padding: 12px 24px 0; background: #fff; border-bottom: 1px solid var(--border); }
  nav.tabs button { padding: 10px 16px; border: none; background: none; cursor: pointer; font-size: 14px; color: var(--muted); border-bottom: 2px solid transparent; }
  nav.tabs button.active { color: var(--accent); border-bottom-color: var(--accent); font-weight: 600; }
  main { padding: 24px; max-width: 1200px; margin: 0 auto; }
  .tab-panel { display: none; }
  .tab-panel.active { display: block; }
  .cards { display: flex; gap: 12px; flex-wrap: wrap; margin-bottom: 20px; }
  .card { background: #fff; border: 1px solid var(--border); border-top: 4px solid var(--muted); border-radius: 10px; padding: 14px 18px; min-width: 220px; max-width: 280px; }
  .card img.op-logo { height: 26px; max-width: 140px; object-fit: contain; display: block; margin-bottom: 8px; }
  .card h3 { margin: 0 0 6px; font-size: 14px; }
  .card p { margin: 2px 0; font-size: 13px; color: var(--muted); }
  .card p.focus { color: #111; font-style: italic; }
  .chart-wrap { background: #fff; border: 1px solid var(--border); border-radius: 10px; padding: 16px; margin-bottom: 20px; }
  .chart-row { display: flex; gap: 16px; flex-wrap: wrap; }
  .chart-row .chart-wrap { flex: 1; min-width: 320px; }
  .filters { display: flex; gap: 10px; margin-bottom: 12px; flex-wrap: wrap; align-items: center; }
  .filters select, .filters input[type=text] { padding: 6px 10px; border: 1px solid var(--border); border-radius: 6px; font-size: 13px; }
  .filters label { font-size: 13px; color: var(--muted); display: flex; align-items: center; gap: 6px; }
  table { width: 100%; border-collapse: collapse; background: #fff; font-size: 13px; }
  th, td { text-align: left; padding: 8px 10px; border-bottom: 1px solid var(--border); }
  th { background: #f3f4f6; cursor: pointer; position: sticky; top: 0; }
  .group-block { background: #fff; border: 1px solid var(--border); border-radius: 10px; padding: 16px; margin-bottom: 20px; }
  .group-block h3 { margin-top: 0; }
  .chip { display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 11px; margin-right: 4px; margin-bottom: 4px; }
  .chip.strength { background: #dcfce7; color: #166534; }
  .chip.weakness { background: #fee2e2; color: #991b1b; }
  .plan-row { cursor: pointer; }
  .plan-row:hover { background: #f3f4f6; }
  .alert-card { border-left: 4px solid #d1d5db; background: #fff; border-radius: 6px; padding: 10px 14px; margin-bottom: 8px; font-size: 13px; }
  .alert-card.notable { border-left-color: #dc2626; }
  .alert-card.info { border-left-color: #f59e0b; }
  .muted-note { color: var(--muted); font-style: italic; }
  #market-detail canvas { max-width: 360px; }
  .formula-box { background: #fff; border: 1px solid var(--border); border-radius: 10px; padding: 16px 20px; margin-bottom: 20px; font-size: 13px; }
  .formula-box h3 { margin-top: 0; }
  .formula-box ul { margin: 6px 0; padding-left: 20px; }
  .weights-panel { display: flex; gap: 18px; flex-wrap: wrap; margin-bottom: 16px; }
  .weight-control { display: flex; flex-direction: column; font-size: 12px; color: var(--muted); min-width: 140px; }
  .weight-control output { font-weight: 600; color: #111; }
  .op-details { margin-bottom: 12px; border: 1px solid var(--border); border-radius: 10px; background: #fff; overflow: hidden; }
  .op-details summary { padding: 10px 14px; cursor: pointer; display: flex; align-items: center; gap: 10px; font-size: 14px; list-style: none; }
  .op-details summary::-webkit-details-marker { display: none; }
  .op-details summary img { height: 20px; max-width: 90px; object-fit: contain; }
  .op-details .op-body { padding: 0 14px 14px; }
  .op-details .op-body table { margin-bottom: 12px; font-size: 12px; }
</style>
</head>
<body>
<header>
  <h1>Telecom Competitive Intelligence</h1>
  <div class="meta">Generado: <span id="generated-at"></span></div>
  <label style="margin-left:auto;">País:
    <select id="country-select"></select>
  </label>
</header>
<nav class="tabs">
  <button class="tab-btn active" data-tab="overview">Overview</button>
  <button class="tab-btn" data-tab="plans">Planes</button>
  <button class="tab-btn" data-tab="market">Analisis de mercado</button>
  <button class="tab-btn" data-tab="alerts">Alertas</button>
</nav>
<main>
  <section id="tab-overview" class="tab-panel active">
    <div id="operator-cards" class="cards"></div>
    <div class="chart-row">
      <div class="chart-wrap"><canvas id="chart-operator-count" height="160"></canvas></div>
      <div class="chart-wrap"><canvas id="chart-operator-avg-price" height="160"></canvas></div>
    </div>
  </section>

  <section id="tab-plans" class="tab-panel">
    <div class="chart-wrap"><canvas id="chart-price-data" height="120"></canvas></div>
    <div class="chart-wrap"><canvas id="chart-benefits" height="100"></canvas></div>
    <div class="filters">
      <select id="filter-operator"><option value="">Todos los operadores</option></select>
      <select id="filter-category"><option value="">Toda categoria</option></select>
      <input id="filter-search" type="text" placeholder="Buscar plan...">
    </div>
    <table id="plans-table">
      <thead><tr></tr></thead>
      <tbody></tbody>
    </table>
  </section>

  <section id="tab-market" class="tab-panel">
    <div class="formula-box">
      <h3>Como se calcula el score (0-100)</h3>
      <p>Cada plan se compara solo contra planes del mismo grupo (ilimitados / con tope de datos / add-ons), en la corrida mas reciente unicamente — el Analisis de mercado no compara fechas, eso es lo que hacen las Alertas. Pesos por defecto:</p>
      <ul>
        <li><strong>Precio (40%)</strong>: min-max, menor precio = mejor score.</li>
        <li><strong>Datos (30%)</strong>: min-max sobre GB; los planes ilimitados reciben un GB sintetico por encima del maximo finito del grupo.</li>
        <li><strong>Internacional (15%)</strong>: min-max sobre GB de datos internacionales; si solo hay texto de cobertura (sin GB) se asigna 50 puntos fijos; si no hay nada, 0.</li>
        <li><strong>Extras (15%)</strong>: promedio de senales con datos reales (streaming, apps sociales ilimitadas, WhatsApp viajero, bono de datos, bono TikTok).</li>
      </ul>
      <p class="muted-note">Si una dimension no tiene señal o no tiene variacion entre los planes del grupo (todos empatan), se excluye del score y su peso se redistribuye proporcionalmente entre las demas — y tampoco se considera para fortalezas/debilidades.</p>
      <p>Los pesos son <strong>ajustables</strong> con los controles abajo (se renormalizan a 100% automaticamente) y el filtro de precio recalcula el ranking solo sobre el subconjunto filtrado, todo en el navegador.</p>
    </div>
    <div class="filters">
      <label>Precio min <input id="price-min" type="number" step="0.01" style="width:90px;"></label>
      <label>Precio max <input id="price-max" type="number" step="0.01" style="width:90px;"></label>
      <button id="price-reset" type="button">Reset filtro</button>
    </div>
    <div class="weights-panel">
      <div class="weight-control">Precio <output id="weight-price-label">40%</output>
        <input id="weight-price" type="range" min="0" max="100" step="1" value="40"></div>
      <div class="weight-control">Datos <output id="weight-data-label">30%</output>
        <input id="weight-data" type="range" min="0" max="100" step="1" value="30"></div>
      <div class="weight-control">Internacional <output id="weight-international-label">15%</output>
        <input id="weight-international" type="range" min="0" max="100" step="1" value="15"></div>
      <div class="weight-control">Extras <output id="weight-extras-label">15%</output>
        <input id="weight-extras" type="range" min="0" max="100" step="1" value="15"></div>
      <button id="weight-reset" type="button">Reset pesos</button>
    </div>
    <div id="market-groups"></div>
    <div id="market-detail" class="group-block" style="display:none;">
      <h3 id="market-detail-title"></h3>
      <canvas id="chart-radar"></canvas>
    </div>
  </section>

  <section id="tab-alerts" class="tab-panel">
    <div id="alerts-list"></div>
  </section>
</main>

<script id="telecom-data" type="application/json">__PAYLOAD_JSON__</script>
<script>
const DATA = JSON.parse(document.getElementById('telecom-data').textContent);
const charts = {};
const GROUP_LABELS = {
  unlimited_postpaid: "Planes ilimitados",
  tiered_postpaid: "Planes con tope de datos",
  addon_bundle: "Add-ons / bundles",
};
const ALERT_LABELS = {
  price_increase: "Precio subio",
  price_decrease: "Precio bajo",
  data_increase: "Datos aumentaron",
  data_decrease: "Datos disminuyeron",
  benefit_increase: "Beneficio aumento",
  benefit_decrease: "Beneficio disminuyo",
  benefit_added: "Beneficio nuevo",
  benefit_removed: "Beneficio eliminado",
  promo_changed: "Cambio de promocion",
  communication_change: "Cambio de comunicacion",
  new_plan: "Plan nuevo",
  discontinued_plan: "Plan discontinuado",
  feature_change: "Cambio de feature",
};
const WEIGHT_KEYS = ['price', 'data', 'international', 'extras'];

function $(sel, root) { return (root || document).querySelector(sel); }
function $all(sel, root) { return Array.from((root || document).querySelectorAll(sel)); }

function destroyChart(key) {
  if (charts[key]) { charts[key].destroy(); delete charts[key]; }
}

function fmtMoney(value, currency) {
  if (value === null || value === undefined) return "-";
  return (currency || "") + " " + value.toFixed(2);
}

function operatorColorMap(country) {
  var map = {};
  country.operator_summary.forEach(function (o) { map[o.operator] = o.brand_color || '#6b7280'; });
  return map;
}

function switchTab(tab) {
  $all('.tab-btn').forEach(function (b) { b.classList.toggle('active', b.dataset.tab === tab); });
  $all('.tab-panel').forEach(function (p) { p.classList.toggle('active', p.id === 'tab-' + tab); });
}

function renderOverview(country) {
  var wrap = $('#operator-cards');
  wrap.innerHTML = '';
  country.operator_summary.forEach(function (op) {
    var card = document.createElement('div');
    card.className = 'card';
    card.style.borderTopColor = op.brand_color || '#6b7280';
    var logo = op.logo_data_uri ? '<img class="op-logo" src="' + op.logo_data_uri + '" alt="' + op.operator + '">' : '';
    var focus = op.page_h1 ? '<p class="focus">"' + op.page_h1 + '"</p>' : '';
    var promo = op.global_promo_message ? '<p>' + op.global_promo_message + '</p>' : '';
    var featured = op.featured_plan_name ? '<p>Plan destacado: <strong>' + op.featured_plan_name + '</strong></p>' : '';
    card.innerHTML = logo + '<h3>' + op.operator + '</h3>' +
      '<p>' + op.plan_count + ' planes &middot; ' + fmtMoney(op.min_price, op.currency) + ' - ' + fmtMoney(op.max_price, op.currency) + '</p>' +
      focus + promo + featured;
    wrap.appendChild(card);
  });

  var ops = country.operator_summary;
  destroyChart('operatorCount');
  charts.operatorCount = new Chart($('#chart-operator-count'), {
    type: 'bar',
    data: {
      labels: ops.map(function (o) { return o.operator; }),
      datasets: ops.map(function (o, i) {
        return {
          label: o.operator,
          data: ops.map(function (_, j) { return j === i ? o.plan_count : null; }),
          backgroundColor: o.brand_color || '#6b7280',
        };
      }),
    },
    options: { responsive: true, plugins: { legend: { display: true, position: 'bottom' }, title: { display: true, text: 'Planes por operador' } } },
  });

  destroyChart('operatorAvgPrice');
  charts.operatorAvgPrice = new Chart($('#chart-operator-avg-price'), {
    type: 'bar',
    data: {
      labels: ops.map(function (o) { return o.operator; }),
      datasets: ops.map(function (o, i) {
        return {
          label: o.operator,
          data: ops.map(function (_, j) { return j === i ? (o.avg_price !== null && o.avg_price !== undefined ? Number(o.avg_price.toFixed(2)) : null) : null; }),
          backgroundColor: o.brand_color || '#6b7280',
        };
      }),
    },
    options: { responsive: true, plugins: { legend: { display: true, position: 'bottom' }, title: { display: true, text: 'Precio promedio por operador (' + (ops[0] ? ops[0].currency : '') + ')' } } },
  });
}

function effectiveGbForChart(row) {
  if (row.data_gb_regular !== null && row.data_gb_regular !== undefined) return row.data_gb_regular;
  return null; // plotted on a separate "unlimited" lane below
}

function renderPlansChart(rows, country) {
  destroyChart('priceData');
  var colorMap = operatorColorMap(country);
  var operators = Array.from(new Set(rows.map(function (r) { return r.operator; })));
  var currency = country.operator_summary[0] ? country.operator_summary[0].currency : '';
  var datasets = operators.map(function (op) {
    var points = rows.filter(function (r) { return r.operator === op; }).map(function (r) {
      var gb = effectiveGbForChart(r);
      return { x: r.price_regular, y: gb === null ? -5 : gb, label: r.plan_name, unlimited: gb === null };
    });
    return {
      label: op,
      data: points,
      backgroundColor: colorMap[op] || '#6b7280',
      pointRadius: points.map(function (p) { return p.unlimited ? 8 : 5; }),
    };
  });
  charts.priceData = new Chart($('#chart-price-data'), {
    type: 'scatter',
    data: { datasets: datasets },
    options: {
      responsive: true,
      scales: {
        x: { title: { display: true, text: 'Precio regular (' + currency + ')' } },
        y: { title: { display: true, text: 'GB (-5 = ilimitado)' } },
      },
      plugins: {
        tooltip: {
          callbacks: {
            label: function (ctx) {
              var p = ctx.raw;
              return ctx.dataset.label + ' - ' + p.label + ': ' + ctx.parsed.x + ' / ' + (p.unlimited ? 'ilimitado' : p.y + 'GB');
            },
          },
        },
      },
    },
  });
}

function renderBenefitsChart(country) {
  destroyChart('benefits');
  var colorMap = operatorColorMap(country);
  var ops = Array.from(new Set(country.raw_latest_rows.map(function (r) { return r.operator; }))).sort();
  var dims = [
    { label: 'Streaming', test: function (r) { return !!(r.streaming_services || '').trim(); } },
    { label: 'Apps sociales ilimitadas', test: function (r) { return r.social_apps_unlimited === true; } },
    { label: 'Bono de datos', test: function (r) { return r.bonus_gb !== null && r.bonus_gb !== undefined; } },
    { label: 'Datos internacionales', test: function (r) { return r.intl_data_gb !== null && r.intl_data_gb !== undefined; } },
    { label: 'Bono TikTok', test: function (r) { return r.tiktok_bonus_gb !== null && r.tiktok_bonus_gb !== undefined; } },
  ];
  var datasets = ops.map(function (op) {
    var rows = country.raw_latest_rows.filter(function (r) { return r.operator === op; });
    return {
      label: op,
      data: dims.map(function (d) { return rows.length ? Math.round(100 * rows.filter(d.test).length / rows.length) : 0; }),
      backgroundColor: colorMap[op] || '#6b7280',
    };
  });
  charts.benefits = new Chart($('#chart-benefits'), {
    type: 'bar',
    data: { labels: dims.map(function (d) { return d.label; }), datasets: datasets },
    options: {
      responsive: true,
      plugins: { title: { display: true, text: '% de planes que incluyen cada beneficio (propuesta de valor mas alla del precio)' }, legend: { position: 'bottom' } },
      scales: { y: { min: 0, max: 100, title: { display: true, text: '% de planes' } } },
    },
  });
}

function renderPlansTable(rows) {
  var cols = ['operator', 'plan_name', 'plan_category', 'customer_segment', 'price_regular', 'price_promo', 'data_gb_regular', 'data_type', 'intl_data_gb', 'streaming_services'];
  var labels = ['Operador', 'Plan', 'Categoria', 'Segmento', 'Precio', 'Precio promo', 'GB', 'Tipo de datos', 'GB intl', 'Streaming'];
  var headRow = $('#plans-table thead tr');
  headRow.innerHTML = '';
  labels.forEach(function (l) {
    var th = document.createElement('th');
    th.textContent = l;
    headRow.appendChild(th);
  });
  var tbody = $('#plans-table tbody');
  tbody.innerHTML = '';
  rows.forEach(function (row) {
    var tr = document.createElement('tr');
    cols.forEach(function (c) {
      var td = document.createElement('td');
      var value = row[c];
      td.textContent = (value === null || value === undefined || value === '') ? '-' : value;
      tr.appendChild(td);
    });
    tbody.appendChild(tr);
  });
}

function applyPlansFilters(country) {
  var operator = $('#filter-operator').value;
  var category = $('#filter-category').value;
  var search = $('#filter-search').value.trim().toLowerCase();
  var rows = country.raw_latest_rows.filter(function (r) {
    if (operator && r.operator !== operator) return false;
    if (category && r.plan_category !== category) return false;
    if (search && !(r.plan_name || '').toLowerCase().includes(search)) return false;
    return true;
  });
  renderPlansTable(rows);
  renderPlansChart(rows, country);
}

function renderPlans(country) {
  var opSel = $('#filter-operator');
  var catSel = $('#filter-category');
  opSel.innerHTML = '<option value="">Todos los operadores</option>';
  catSel.innerHTML = '<option value="">Toda categoria</option>';
  Array.from(new Set(country.raw_latest_rows.map(function (r) { return r.operator; }))).sort().forEach(function (op) {
    var o = document.createElement('option'); o.value = op; o.textContent = op; opSel.appendChild(o);
  });
  Array.from(new Set(country.raw_latest_rows.map(function (r) { return r.plan_category; }))).sort().forEach(function (cat) {
    var o = document.createElement('option'); o.value = cat; o.textContent = cat; catSel.appendChild(o);
  });
  opSel.onchange = function () { applyPlansFilters(country); };
  catSel.onchange = function () { applyPlansFilters(country); };
  $('#filter-search').oninput = function () { applyPlansFilters(country); };
  renderBenefitsChart(country);
  applyPlansFilters(country);
}

// ---- Stage C: faithful JS port of analysis.py's scoring formula, for live client-side recompute ----

function isUnlimitedJS(row) {
  if (row.data_gb_regular !== null && row.data_gb_regular !== undefined) return false;
  var dt = (row.data_type || '') + ' ' + (row.plan_category || '');
  return /unlimited|ilimitad/i.test(dt);
}

function classifyGroupJS(row) {
  if ((row.plan_category || '') === 'Add-on bundle') return 'addon_bundle';
  if (isUnlimitedJS(row)) return 'unlimited_postpaid';
  return 'tiered_postpaid';
}

function minmaxScoreJS(value, values, higherIsBetter) {
  var present = values.filter(function (v) { return v !== null && v !== undefined; });
  if (value === null || value === undefined || !present.length) return null;
  var lo = Math.min.apply(null, present), hi = Math.max.apply(null, present);
  if (hi === lo) return 100.0;
  var frac = (value - lo) / (hi - lo);
  return 100.0 * (higherIsBetter ? frac : 1 - frac);
}

function effectiveGbJS(row, finiteGbs) {
  if (isUnlimitedJS(row)) return finiteGbs.length ? Math.max.apply(null, finiteGbs) * 1.25 : 999.0;
  return row.data_gb_regular || 0.0;
}

function extrasSignalJS(row) {
  return {
    streaming: (row.streaming_services || '').trim() ? 1.0 : 0.0,
    bonus_gb: (row.bonus_gb === null || row.bonus_gb === undefined) ? null : row.bonus_gb,
    tiktok_bonus_gb: (row.tiktok_bonus_gb === null || row.tiktok_bonus_gb === undefined) ? null : row.tiktok_bonus_gb,
    social_apps_unlimited: row.social_apps_unlimited === true ? 1.0 : (row.social_apps_unlimited === false ? 0.0 : null),
    whatsapp_viajero_ilimitado: row.whatsapp_viajero_ilimitado === true ? 1.0 : (row.whatsapp_viajero_ilimitado === false ? 0.0 : null),
  };
}

function scoreGroupJS(groupRows, weights) {
  var finiteGbs = groupRows.filter(function (r) { return r.data_gb_regular !== null && r.data_gb_regular !== undefined; }).map(function (r) { return r.data_gb_regular; });
  var effectiveGbs = groupRows.map(function (r) { return effectiveGbJS(r, finiteGbs); });
  var prices = groupRows.map(function (r) { return r.price_regular; });
  var intlGbs = groupRows.map(function (r) { return r.intl_data_gb; });

  var extrasRaw = groupRows.map(extrasSignalJS);
  var extrasKeysWithSignal = ['bonus_gb', 'tiktok_bonus_gb'].filter(function (k) {
    return extrasRaw.some(function (e) { return e[k] !== null; });
  });
  var bonusValues = {};
  extrasKeysWithSignal.forEach(function (k) { bonusValues[k] = extrasRaw.map(function (e) { return e[k]; }); });

  var dimsPresent = {
    price: prices.some(function (p) { return p !== null && p !== undefined; }),
    data: groupRows.some(function (r) { return (r.data_gb_regular !== null && r.data_gb_regular !== undefined) || isUnlimitedJS(r); }),
    international: groupRows.some(function (r) { return (r.intl_data_gb !== null && r.intl_data_gb !== undefined) || (r.intl_coverage || '').trim(); }),
    extras: true,
  };
  var activeWeightTotal = 0;
  WEIGHT_KEYS.forEach(function (d) { if (dimsPresent[d]) activeWeightTotal += weights[d]; });
  var effectiveWeights = {};
  WEIGHT_KEYS.forEach(function (d) { effectiveWeights[d] = (dimsPresent[d] && activeWeightTotal) ? weights[d] / activeWeightTotal : 0.0; });

  var scored = groupRows.map(function (row, i) {
    var priceScore = minmaxScoreJS(row.price_regular, prices, false);
    var dataScore = minmaxScoreJS(effectiveGbs[i], effectiveGbs, true);
    var intlGb = row.intl_data_gb;
    var intlScore;
    if (intlGb !== null && intlGb !== undefined) intlScore = minmaxScoreJS(intlGb, intlGbs, true);
    else if ((row.intl_coverage || '').trim()) intlScore = 50.0;
    else intlScore = 0.0;

    var extras = extrasRaw[i];
    var subScores = [];
    ['streaming', 'social_apps_unlimited', 'whatsapp_viajero_ilimitado'].forEach(function (k) {
      if (extras[k] !== null) subScores.push(extras[k] * 100.0);
    });
    extrasKeysWithSignal.forEach(function (k) {
      var s = minmaxScoreJS(extras[k], bonusValues[k], true);
      if (s !== null) subScores.push(s);
    });
    var extrasScore = subScores.length ? subScores.reduce(function (a, b) { return a + b; }, 0) / subScores.length : 0.0;

    var dimScores = {
      price: priceScore !== null ? priceScore : 0.0,
      data: dataScore !== null ? dataScore : 0.0,
      international: intlScore,
      extras: extrasScore,
    };
    var total = 0;
    WEIGHT_KEYS.forEach(function (d) { total += effectiveWeights[d] * dimScores[d]; });

    return {
      operator: row.operator || '',
      plan_name: row.plan_name || '',
      customer_segment: row.customer_segment || '',
      plan_id: row.plan_id || '',
      dimension_scores: dimScores,
      total_score: total,
    };
  });

  var groupSize = scored.length;
  scored.sort(function (a, b) { return b.total_score - a.total_score; });
  scored.forEach(function (plan, idx) {
    plan.rank_in_group = idx + 1;
    plan.group_size = groupSize;
    plan.percentile_in_group = groupSize > 1 ? 100.0 * (groupSize - plan.rank_in_group) / (groupSize - 1) : 100.0;
    plan.insufficient_group_size = groupSize < 2;
  });

  WEIGHT_KEYS.forEach(function (dim) {
    var dimValuesDesc = scored.map(function (p) { return p.dimension_scores[dim]; }).sort(function (a, b) { return b - a; });
    if (!dimsPresent[dim] || dimValuesDesc[0] === dimValuesDesc[dimValuesDesc.length - 1]) return;
    scored.forEach(function (plan) {
      var rank = dimValuesDesc.indexOf(plan.dimension_scores[dim]) + 1;
      var percentile = groupSize > 1 ? 100.0 * (groupSize - rank) / (groupSize - 1) : 50.0;
      plan._dimPercentiles = plan._dimPercentiles || {};
      plan._dimPercentiles[dim] = percentile;
    });
  });

  scored.forEach(function (plan) {
    var percentiles = plan._dimPercentiles || {};
    delete plan._dimPercentiles;
    plan.strengths = Object.keys(percentiles).filter(function (d) { return percentiles[d] >= 75; }).sort(function (a, b) { return percentiles[b] - percentiles[a]; });
    plan.weaknesses = Object.keys(percentiles).filter(function (d) { return percentiles[d] <= 25; }).sort(function (a, b) { return percentiles[a] - percentiles[b]; });
  });

  return scored;
}

function computeMarketScoresJS(rows, weights) {
  var byGroup = {};
  rows.forEach(function (row) {
    var g = classifyGroupJS(row);
    (byGroup[g] = byGroup[g] || []).push(row);
  });
  return Object.keys(byGroup).sort().map(function (g) {
    return { group_key: g, plan_count: byGroup[g].length, weights: weights, plans: scoreGroupJS(byGroup[g], weights) };
  });
}

function getCurrentWeights() {
  var w = {};
  WEIGHT_KEYS.forEach(function (k) { w[k] = parseFloat($('#weight-' + k).value) / 100; });
  return w;
}

function setWeightInputs(weights) {
  WEIGHT_KEYS.forEach(function (k) {
    var pct = Math.round((weights[k] || 0) * 100);
    $('#weight-' + k).value = pct;
    $('#weight-' + k + '-label').textContent = pct + '%';
  });
}

function onWeightSliderChange(changedKey) {
  var vals = {};
  WEIGHT_KEYS.forEach(function (k) { vals[k] = parseFloat($('#weight-' + k).value); });
  var changedVal = Math.min(100, Math.max(0, vals[changedKey]));
  var others = WEIGHT_KEYS.filter(function (k) { return k !== changedKey; });
  var othersSum = others.reduce(function (s, k) { return s + vals[k]; }, 0);
  var remaining = 100 - changedVal;
  if (othersSum <= 0) {
    others.forEach(function (k) { vals[k] = remaining / others.length; });
  } else {
    others.forEach(function (k) { vals[k] = vals[k] / othersSum * remaining; });
  }
  vals[changedKey] = changedVal;
  WEIGHT_KEYS.forEach(function (k) {
    $('#weight-' + k).value = vals[k];
    $('#weight-' + k + '-label').textContent = Math.round(vals[k]) + '%';
  });
}

function renderMarketGroups(groups) {
  var wrap = $('#market-groups');
  wrap.innerHTML = '';
  $('#market-detail').style.display = 'none';

  groups.forEach(function (group, gi) {
    var block = document.createElement('div');
    block.className = 'group-block';
    var title = document.createElement('h3');
    title.textContent = (GROUP_LABELS[group.group_key] || group.group_key) + ' (' + group.plan_count + ' planes)';
    block.appendChild(title);
    var canvas = document.createElement('canvas');
    canvas.id = 'chart-group-' + gi;
    canvas.height = Math.max(60, group.plans.length * 26);
    block.appendChild(canvas);

    var list = document.createElement('div');
    group.plans.forEach(function (plan) {
      var row = document.createElement('div');
      row.className = 'plan-row';
      row.style.padding = '6px 0';
      var chips = plan.strengths.map(function (s) { return '<span class="chip strength">+ ' + s + '</span>'; }).join('') +
        plan.weaknesses.map(function (w) { return '<span class="chip weakness">- ' + w + '</span>'; }).join('');
      row.innerHTML = '<strong>' + plan.operator + ' ' + plan.plan_name + '</strong> - score ' + plan.total_score.toFixed(1) +
        ' (#' + plan.rank_in_group + '/' + plan.group_size + ')' +
        (plan.insufficient_group_size ? ' <span class="muted-note">sin suficientes pares para comparar</span>' : '') +
        '<br>' + chips;
      row.addEventListener('click', function () { showPlanDetail(plan); });
      list.appendChild(row);
    });
    block.appendChild(list);
    wrap.appendChild(block);

    destroyChart('group-' + gi);
    charts['group-' + gi] = new Chart(canvas, {
      type: 'bar',
      data: {
        labels: group.plans.map(function (p) { return p.operator + ' ' + p.plan_name; }),
        datasets: [{ label: 'Score total', data: group.plans.map(function (p) { return p.total_score; }), backgroundColor: '#2563eb' }],
      },
      options: { indexAxis: 'y', responsive: true, plugins: { legend: { display: false } }, scales: { x: { min: 0, max: 100 } } },
    });
  });
}

function renderMarket(country) {
  var prices = country.raw_latest_rows.map(function (r) { return r.price_regular; }).filter(function (p) { return p !== null && p !== undefined; });
  var minP = prices.length ? Math.min.apply(null, prices) : 0;
  var maxP = prices.length ? Math.max.apply(null, prices) : 0;
  $('#price-min').value = minP;
  $('#price-max').value = maxP;

  var defaultWeights = country.default_weights || DATA.default_weights;
  setWeightInputs(defaultWeights);

  function recompute() {
    var pmin = parseFloat($('#price-min').value);
    var pmax = parseFloat($('#price-max').value);
    var filtered = country.raw_latest_rows.filter(function (r) {
      if (r.price_regular === null || r.price_regular === undefined) return true;
      return r.price_regular >= pmin && r.price_regular <= pmax;
    });
    var groups = computeMarketScoresJS(filtered, getCurrentWeights());
    renderMarketGroups(groups);
  }

  $('#price-min').oninput = recompute;
  $('#price-max').oninput = recompute;
  $('#price-reset').onclick = function () { $('#price-min').value = minP; $('#price-max').value = maxP; recompute(); };
  $('#weight-reset').onclick = function () { setWeightInputs(defaultWeights); recompute(); };
  WEIGHT_KEYS.forEach(function (k) {
    $('#weight-' + k).oninput = function () { onWeightSliderChange(k); recompute(); };
  });
  recompute();
}

function showPlanDetail(plan) {
  var detail = $('#market-detail');
  detail.style.display = 'block';
  $('#market-detail-title').textContent = plan.operator + ' - ' + plan.plan_name;
  destroyChart('radar');
  var dims = Object.keys(plan.dimension_scores);
  charts.radar = new Chart($('#chart-radar'), {
    type: 'radar',
    data: {
      labels: dims,
      datasets: [{ label: 'Score por dimension', data: dims.map(function (d) { return plan.dimension_scores[d]; }), backgroundColor: 'rgba(37,99,235,0.2)', borderColor: '#2563eb' }],
    },
    options: { scales: { r: { min: 0, max: 100 } } },
  });
  detail.scrollIntoView({ behavior: 'smooth' });
}

function renderAlerts(country) {
  var wrap = $('#alerts-list');
  wrap.innerHTML = '';
  var diff = country.diff;
  if (!diff.has_history) {
    wrap.innerHTML = '<p class="muted-note">Solo hay una corrida registrada para este pais. Volve a ejecutar el benchmark mas adelante para detectar cambios.</p>';
    return;
  }

  var narratives = country.narratives || { executive_summary: [], by_operator: {} };
  if (narratives.executive_summary.length) {
    var summary = document.createElement('div');
    summary.className = 'chart-wrap';
    summary.innerHTML = '<h3>Resumen ejecutivo (' + diff.previous_run + ' &rarr; ' + diff.latest_run + ')</h3>' +
      '<ul>' + narratives.executive_summary.map(function (s) { return '<li>' + s + '</li>'; }).join('') + '</ul>';
    wrap.appendChild(summary);
  }

  if (diff.warnings && diff.warnings.length) {
    diff.warnings.forEach(function (w) {
      var card = document.createElement('div');
      card.className = 'alert-card info';
      card.textContent = 'Aviso de calidad de datos: ' + w;
      wrap.appendChild(card);
    });
  }

  var byOperator = {};
  diff.alerts.forEach(function (a) { (byOperator[a.operator] = byOperator[a.operator] || []).push(a); });

  var opMeta = {};
  country.operator_summary.forEach(function (o) { opMeta[o.operator] = o; });

  Object.keys(byOperator).sort().forEach(function (operator) {
    var alerts = byOperator[operator];
    var meta = opMeta[operator] || {};
    var details = document.createElement('details');
    details.className = 'op-details';
    details.style.borderLeft = '4px solid ' + (meta.brand_color || '#6b7280');

    var summary = document.createElement('summary');
    var logo = meta.logo_data_uri ? '<img src="' + meta.logo_data_uri + '" alt="' + operator + '">' : '';
    summary.innerHTML = logo + '<strong>' + operator + '</strong> <span class="muted-note">' + alerts.length + ' cambio(s)</span>';
    details.appendChild(summary);

    var body = document.createElement('div');
    body.className = 'op-body';
    var narrSentence = (narratives.by_operator[operator] || {}).sentence;
    if (narrSentence) {
      var p = document.createElement('p');
      p.textContent = narrSentence;
      body.appendChild(p);
    }

    var planRows = country.raw_latest_rows.filter(function (r) { return r.operator === operator; });
    if (planRows.length) {
      var table = document.createElement('table');
      table.innerHTML = '<thead><tr><th>Plan</th><th>Precio</th><th>Datos</th></tr></thead>';
      var tbody = document.createElement('tbody');
      planRows.forEach(function (r) {
        var tr = document.createElement('tr');
        var dataTxt = (r.data_gb_regular !== null && r.data_gb_regular !== undefined) ? r.data_gb_regular + 'GB' : (isUnlimitedJS(r) ? 'Ilimitado' : '-');
        tr.innerHTML = '<td>' + r.plan_name + '</td><td>' + fmtMoney(r.price_regular, r.currency) + '</td><td>' + dataTxt + '</td>';
        tbody.appendChild(tr);
      });
      table.appendChild(tbody);
      body.appendChild(table);
    }

    alerts.forEach(function (alert) {
      var card = document.createElement('div');
      card.className = 'alert-card ' + (alert.severity === 'notable' ? 'notable' : 'info');
      card.innerHTML = '<strong>' + (ALERT_LABELS[alert.type] || alert.type) + '</strong> - ' + alert.summary;
      body.appendChild(card);
    });

    details.appendChild(body);
    wrap.appendChild(details);
  });

  if (!diff.alerts.length) {
    wrap.innerHTML += '<p class="muted-note">Sin cambios detectados entre ' + diff.previous_run + ' y ' + diff.latest_run + '.</p>';
  }
}

function renderCountry(code) {
  var country = DATA.countries[code];
  renderOverview(country);
  renderPlans(country);
  renderMarket(country);
  renderAlerts(country);
}

function init() {
  $('#generated-at').textContent = DATA.generated_at;
  var codes = Object.keys(DATA.countries).sort();
  var sel = $('#country-select');
  codes.forEach(function (c) {
    var opt = document.createElement('option');
    opt.value = c;
    opt.textContent = c.toUpperCase();
    sel.appendChild(opt);
  });
  sel.addEventListener('change', function () { renderCountry(sel.value); });
  $all('.tab-btn').forEach(function (btn) {
    btn.addEventListener('click', function () { switchTab(btn.dataset.tab); });
  });
  if (codes.length) renderCountry(codes[0]);
}

init();
</script>
</body>
</html>
"""


def render_html(payload: dict) -> str:
    payload_json = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    return HTML_TEMPLATE.replace("__PAYLOAD_JSON__", payload_json)


def main():
    parser = argparse.ArgumentParser(description="Build the static telecom benchmark dashboard")
    parser.add_argument("--output", default=DEFAULT_OUTPUT, help="Output HTML path (default: docs/index.html)")
    args = parser.parse_args()

    payload = build_payload()
    html = render_html(payload)

    os.makedirs(os.path.dirname(args.output), exist_ok=True)
    with open(args.output, "w", encoding="utf-8") as f:
        f.write(html)

    print(f"Wrote {os.path.relpath(args.output, REPO_ROOT)}")
    print(f"Countries: {', '.join(sorted(payload['countries'].keys()))}")
    for code, country in sorted(payload["countries"].items()):
        diff = country["diff"]
        n_alerts = len(diff["alerts"])
        history_note = "no history yet" if not diff["has_history"] else f"vs {diff['previous_run']}"
        print(f"  {code}: {n_alerts} alert(s) ({history_note}), {len(country['raw_latest_rows'])} current plans")


if __name__ == "__main__":
    main()
