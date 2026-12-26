"""Self-contained HTML dashboard for one or more validation reports.

No external scripts, fonts or network access: open the file in any browser.
Charts are drawn as SVG by a small inline script from embedded JSON data.
"""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any


def _thin(curve: list[dict[str, Any]], key: str, limit: int = 900) -> list[list[Any]]:
    step = max(1, len(curve) // limit)
    pts = curve[::step]
    if pts and pts[-1] is not curve[-1]:
        pts.append(curve[-1])
    return [[p["date"], round(p[key], 4)] for p in pts]


def _payload(report: dict[str, Any]) -> dict[str, Any]:
    bt = report["backtest"]
    wf = report["walk_forward"]
    return {
        "label": bt["strategy"]["label"],
        "name": bt["strategy"]["name"],
        "description": bt["strategy"]["description"],
        "verdict": report["verdict"],
        "verdict_reason": report["verdict_reason"],
        "checks": report["checks"],
        "flags": report["flags"],
        "metrics": bt["metrics"],
        "trade_stats": bt["trade_stats"],
        "benchmark_metrics": bt["benchmark"]["metrics"],
        "vs_benchmark": bt["vs_benchmark"],
        "equity": _thin(bt["curve"], "equity"),
        "bench_equity": _thin(bt["benchmark"]["curve"], "equity"),
        "cost_stress": report["cost_stress"],
        "wf": {
            "available": wf.get("available", False),
            "reason": wf.get("reason"),
            "windows": wf.get("windows", []),
            "train_years": round(wf["train_sessions"] / bt["metrics"]["sessions_per_year"], 1) if wf.get("available") else None,
            "test_years": round(wf["test_sessions"] / bt["metrics"]["sessions_per_year"], 1) if wf.get("available") else None,
            "oos_sharpe": wf.get("oos_sharpe"),
            "mean_is": wf.get("mean_in_sample_sharpe"),
            "oos_metrics": wf.get("oos_metrics"),
            "oos_bench": wf.get("oos_benchmark_metrics"),
            "curve": _thin(wf["oos_curve"], "equity") if wf.get("available") else [],
            "bench_curve": _thin(wf["oos_benchmark_curve"], "equity") if wf.get("available") else [],
        },
        "sweep": {"trials": report["parameter_sweep"]["trials"], "dsr": report["parameter_sweep"]["deflated_sharpe"]},
        "trades": bt["trades"][-25:],
        "open_trade": bt["open_trade"],
        "costs": bt["costs"],
        "risk": bt["risk"],
    }


def render_dashboard(reports: list[dict[str, Any]], title: str | None = None) -> str:
    if not reports:
        raise ValueError("Need at least one validation report")
    first = reports[0]["backtest"]
    symbols = {r["backtest"]["symbol"] for r in reports}
    meta = {
        "symbol": ", ".join(sorted(symbols)),
        "market": first["market"],
        "currency": first["currency"],
        "start": first["start"],
        "end": first["end"],
        "sessions": first["sessions"],
        "synthetic": any(r["backtest"]["synthetic_data"] for r in reports),
        "price_basis": first["price_basis"],
        "capital": first["initial_capital"],
        "disclaimer": reports[0]["disclaimer"],
    }
    data = {"meta": meta, "strategies": [_payload(r) for r in reports]}
    title = title or f"QuantMind backtest: {meta['symbol']} ({meta['market']})"
    blob = json.dumps(data, separators=(",", ":")).replace("</", "<\\/")
    return _TEMPLATE.replace("__TITLE__", html.escape(title)).replace("__DATA__", blob)


def write_dashboard(reports: list[dict[str, Any]], path: str | Path, title: str | None = None) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_dashboard(reports, title), encoding="utf-8")
    return path


_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
.viz-root{color-scheme:light;--page:#f9f9f9;--surface:#ffffff;--ink:#191919;--ink2:#666666;--grid:#e7e7e7;--axis:#c2c2c2;
  --s1:#257de0;--bench:#8a8a8a;--good:#0aac23;--warn:#fbb315;--crit:#dc3c3d;--goodtext:#006c10;--ring:rgba(11,11,11,.10);--chip:#f1f1f1}
@media (prefers-color-scheme:dark){:root:where(:not([data-theme="light"])) .viz-root{color-scheme:dark;--page:#0b0b0b;--surface:#191919;--ink:#efefef;--ink2:#9c9c9c;
  --grid:#303030;--axis:#474747;--s1:#338ced;--bench:#8f8f8f;--goodtext:#53c556;--ring:rgba(255,255,255,.10);--chip:#262626}}
:root[data-theme="dark"] .viz-root{color-scheme:dark;--page:#0b0b0b;--surface:#191919;--ink:#efefef;--ink2:#9c9c9c;--grid:#303030;--axis:#474747;
  --s1:#338ced;--bench:#8f8f8f;--goodtext:#53c556;--ring:rgba(255,255,255,.10);--chip:#262626}
*{box-sizing:border-box}
body{margin:0;font:14px/1.45 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
.viz-root{background:var(--page);color:var(--ink);min-height:100vh;padding:24px clamp(12px,3vw,40px) 48px}
header h1{font-size:22px;margin:0 0 4px;font-weight:650}
.sub{color:var(--ink2);margin:0 0 12px}
.banner{border-radius:10px;padding:10px 14px;margin:12px 0;border:1px solid var(--ring);background:var(--surface)}
.banner.synthetic{border-left:4px solid var(--warn)}
.row{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin:16px 0}
.tab{border:1px solid var(--ring);background:var(--surface);color:var(--ink);padding:7px 12px;border-radius:999px;cursor:pointer;font:inherit}
.tab[aria-pressed="true"]{background:var(--ink);color:var(--surface)}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px}
.card{background:var(--surface);border:1px solid var(--ring);border-radius:12px;padding:14px 16px}
.kpi .v{font-size:22px;font-weight:650;font-variant-numeric:tabular-nums}
.kpi .l{color:var(--ink2);font-size:12px}
.kpi .d{font-size:12px;color:var(--ink2)}
h2{font-size:16px;margin:26px 0 10px;font-weight:650}
.panel{background:var(--surface);border:1px solid var(--ring);border-radius:12px;padding:14px 16px;margin-bottom:12px}
.panel h3{margin:0 0 2px;font-size:14px;font-weight:600}
.panel .note{color:var(--ink2);font-size:12px;margin:0 0 6px}
.legend{display:flex;gap:14px;color:var(--ink2);font-size:12px;margin:4px 0}
.legend i{display:inline-block;width:14px;height:2px;vertical-align:middle;margin-right:6px}
.chart{position:relative}
.chart svg{display:block;width:100%;height:auto;overflow:visible}
.tip{position:absolute;pointer-events:none;background:var(--surface);border:1px solid var(--ring);border-radius:8px;padding:6px 9px;font-size:12px;
  box-shadow:0 2px 10px rgba(0,0,0,.12);white-space:nowrap;display:none;font-variant-numeric:tabular-nums}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}
th,td{text-align:right;padding:6px 8px;border-bottom:1px solid var(--grid);font-size:13px}
th:first-child,td:first-child{text-align:left}
#t-trades td:nth-child(2),#t-trades th:nth-child(2),#t-wf td:nth-child(2),#t-wf th:nth-child(2){text-align:left}
th{color:var(--ink2);font-weight:500}
.scroll{overflow-x:auto}
.status{display:inline-flex;align-items:center;gap:6px;font-weight:600;font-size:12px;padding:2px 8px;border-radius:999px;background:var(--chip)}
.status .dot{width:16px;height:16px;border-radius:50%;display:inline-flex;align-items:center;justify-content:center;color:#fff;font-size:11px}
.status.pass .dot{background:var(--good)} .status.warn .dot{background:var(--warn);color:#0b0b0b} .status.fail .dot{background:var(--crit)} .status.info .dot{background:var(--s1)}
.verdict{font-size:15px;font-weight:650}
.checks td{text-align:left;vertical-align:top}
.checks td:first-child{white-space:nowrap}
.two{display:grid;grid-template-columns:repeat(auto-fit,minmax(380px,1fr));gap:12px}
footer{color:var(--ink2);font-size:12px;margin-top:28px}
.themebtn{float:right}
.pos{color:var(--goodtext)}
</style>
</head>
<body>
<div class="viz-root">
<header>
  <button class="tab themebtn" id="theme" type="button">Toggle theme</button>
  <h1 id="title"></h1>
  <p class="sub" id="subtitle"></p>
</header>
<div id="banner"></div>
<div class="row" id="tabs" role="group" aria-label="Strategy"></div>
<section id="verdict" class="panel"></section>
<div class="grid" id="kpis"></div>

<h2>Equity and drawdown</h2>
<div class="panel"><h3>Account value</h3><p class="note">Full period, after costs. Gray line: buying and holding the same asset with the same costs.</p>
  <div class="legend"><span><i style="background:var(--s1)"></i>Strategy</span><span><i style="background:var(--bench)"></i>Buy and hold</span></div>
  <div class="chart" id="c-equity"></div></div>
<div class="panel"><h3>Drawdown</h3><p class="note">Percent below the previous peak.</p>
  <div class="legend"><span><i style="background:var(--s1)"></i>Strategy</span><span><i style="background:var(--bench)"></i>Buy and hold</span></div>
  <div class="chart" id="c-dd"></div></div>

<h2>Out-of-sample test (walk-forward)</h2>
<div class="panel"><h3>Unseen-data account value</h3><p class="note" id="wf-note"></p>
  <div class="legend"><span><i style="background:var(--s1)"></i>Strategy (parameters picked on past data only)</span><span><i style="background:var(--bench)"></i>Buy and hold</span></div>
  <div class="chart" id="c-wf"></div>
  <div class="scroll"><table id="t-wf"></table></div></div>

<h2>Robustness</h2>
<div class="two">
  <div class="panel"><h3>Cost stress</h3><p class="note">Same strategy with fees, spread and slippage multiplied.</p><table id="t-cost"></table></div>
  <div class="panel"><h3>All strategies compared</h3><p class="note">Full-period, in-sample numbers. Use the out-of-sample section to judge. The buy_and_hold row uses your risk settings (stops, kill switch); the gray benchmark line does not.</p><div class="scroll"><table id="t-compare"></table></div></div>
</div>

<h2>Trades</h2>
<div class="panel"><p class="note" id="trade-note"></p><div class="scroll"><table id="t-trades"></table></div></div>

<h2>Assumptions</h2>
<div class="panel"><div class="scroll"><table id="t-assume"></table></div></div>
<footer id="footer"></footer>
</div>
<script>
const DATA = __DATA__;
const M = DATA.meta;
let cur = 0;
const $ = id => document.getElementById(id);
const pct = (v, d=1) => v == null ? "–" : (v*100).toFixed(d) + "%";
const num = (v, d=2) => v == null ? "–" : Number(v).toFixed(d);
const money = v => v == null ? "–" : Math.round(v).toLocaleString() + " " + M.currency;
const esc = s => String(s).replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const STATUS = {pass:["✓","Pass"], warn:["!","Warning"], fail:["✕","Fail"], info:["i","Info"]};
const SHORT = {demo_only:"Demo", benchmark:"Benchmark", reject:"Reject", inconclusive:"Inconclusive", candidate_for_paper_trading:"Candidate"};
const chip = s => `<span class="status ${s}"><span class="dot" aria-hidden="true">${STATUS[s][0]}</span>${STATUS[s][1]}</span>`;
const VERDICT = {demo_only:["warn","Demo only (synthetic data)"], benchmark:["info","Benchmark (not graded)"], reject:["fail","Reject"], inconclusive:["warn","Inconclusive"],
                 candidate_for_paper_trading:["pass","Candidate for paper trading"]};

$("title").textContent = `QuantMind backtest: ${M.symbol}`;
$("subtitle").textContent = `${M.market} · ${M.currency} · ${M.start} to ${M.end} · ${M.sessions.toLocaleString()} sessions · starting capital ${money(M.capital)}`;
$("banner").innerHTML = M.synthetic
  ? `<div class="banner synthetic"><strong>Synthetic data.</strong> These prices were generated to test the software. Nothing on this page says anything about real markets.</div>`
  : `<div class="banner">Historical simulation on ${esc(M.price_basis.replace(/_/g," "))} prices. Not investment advice.</div>`;
$("footer").textContent = M.disclaimer;
$("theme").onclick = () => { const r = document.documentElement; const dark = r.dataset.theme ? r.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches; r.dataset.theme = dark ? "light" : "dark"; render(); };

function tabs() {
  $("tabs").innerHTML = DATA.strategies.map((s, i) => `<button class="tab" type="button" aria-pressed="${i===cur}" data-i="${i}">${esc(s.label)}</button>`).join("");
  $("tabs").querySelectorAll("button").forEach(b => b.onclick = () => { cur = +b.dataset.i; render(); });
}

function lineChart(el, series, {fmt = v => v.toFixed(0), area = false, height = 260} = {}) {
  const W = el.clientWidth || 800, H = height, P = {l:64, r:16, t:10, b:26};
  const all = series.flatMap(s => s.pts.map(p => p[1]));
  let lo = Math.min(...all), hi = Math.max(...all);
  if (area) hi = Math.max(hi, 0);
  if (lo === hi) { lo -= 1; hi += 1; }
  const pad = (hi - lo) * 0.04; lo -= pad; if (!area) hi += pad;
  const rawStep = (hi - lo) / 5, mag = Math.pow(10, Math.floor(Math.log10(rawStep)));
  const step = [1, 2, 2.5, 5, 10].map(f => f * mag).find(s => s >= rawStep);
  lo = Math.floor(lo / step) * step; hi = Math.ceil(hi / step) * step;
  const dates = series[0].pts.map(p => p[0]);
  const n = dates.length;
  const x = i => P.l + (W - P.l - P.r) * (n === 1 ? 0 : i / (n - 1));
  const y = v => P.t + (H - P.t - P.b) * (1 - (v - lo) / (hi - lo));
  const gl = [];
  for (let v = lo; v <= hi + step / 2; v += step) { gl.push(`<line x1="${P.l}" x2="${W-P.r}" y1="${y(v)}" y2="${y(v)}" stroke="var(--grid)"/><text x="${P.l-8}" y="${y(v)+4}" text-anchor="end" fill="var(--ink2)" font-size="11">${fmt(v)}</text>`); }
  const years = []; let last = "";
  dates.forEach((d, i) => { const yr = d.slice(0,4); if (yr !== last) { last = yr; years.push(`<text x="${x(i)}" y="${H-6}" text-anchor="middle" fill="var(--ink2)" font-size="11">${yr}</text>`); } });
  const paths = series.map(s => {
    const idx = new Map(s.pts.map(p => [p[0], p[1]]));
    const pts = dates.map((d, i) => idx.has(d) ? [x(i), y(idx.get(d))] : null).filter(Boolean);
    const dpath = "M" + pts.map(p => p[0].toFixed(1) + "," + p[1].toFixed(1)).join("L");
    const fill = area && s.fill ? `<path d="${dpath}L${pts[pts.length-1][0]},${y(0)}L${pts[0][0]},${y(0)}Z" fill="${s.color}" opacity=".14"/>` : "";
    return fill + `<path d="${dpath}" fill="none" stroke="${s.color}" stroke-width="2" stroke-linejoin="round" ${s.dash ? 'stroke-dasharray="5 4"' : ""}/>`;
  }).join("");
  const base = area ? `<line x1="${P.l}" x2="${W-P.r}" y1="${y(0)}" y2="${y(0)}" stroke="var(--axis)"/>` : `<line x1="${P.l}" x2="${W-P.r}" y1="${H-P.b}" y2="${H-P.b}" stroke="var(--axis)"/>`;
  el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(series.map(s=>s.name).join(" vs "))}">${gl.join("")}${years.join("")}${base}${paths}
    <line class="xh" y1="${P.t}" y2="${H-P.b}" stroke="var(--axis)" visibility="hidden"/>${series.map((s,i)=>`<circle class="dot${i}" r="4" fill="${s.color}" stroke="var(--surface)" stroke-width="2" visibility="hidden"/>`).join("")}
    <rect x="${P.l}" y="0" width="${W-P.l-P.r}" height="${H}" fill="transparent"/></svg><div class="tip"></div>`;
  const svg = el.querySelector("svg"), tip = el.querySelector(".tip"), xh = svg.querySelector(".xh");
  const maps = series.map(s => new Map(s.pts.map(p => [p[0], p[1]])));
  svg.addEventListener("pointermove", ev => {
    const r = svg.getBoundingClientRect(), sx = (ev.clientX - r.left) * W / r.width;
    const i = Math.max(0, Math.min(n - 1, Math.round((sx - P.l) / (W - P.l - P.r) * (n - 1))));
    const d = dates[i]; xh.setAttribute("x1", x(i)); xh.setAttribute("x2", x(i)); xh.setAttribute("visibility", "visible");
    let rows = `<div style="color:var(--ink2)">${d}</div>`;
    series.forEach((s, k) => { const v = maps[k].get(d); const c = svg.querySelector(".dot"+k);
      if (v == null) { c.setAttribute("visibility","hidden"); return; }
      c.setAttribute("cx", x(i)); c.setAttribute("cy", y(v)); c.setAttribute("visibility","visible");
      rows += `<div><span style="display:inline-block;width:8px;height:8px;border-radius:50%;background:${s.color};margin-right:6px"></span>${esc(s.name)}: <b>${fmt(v)}</b></div>`; });
    tip.innerHTML = rows; tip.style.display = "block";
    const px = x(i) * r.width / W; tip.style.left = (px > r.width * .6 ? px - tip.offsetWidth - 12 : px + 12) + "px"; tip.style.top = "8px";
  });
  svg.addEventListener("pointerleave", () => { tip.style.display = "none"; xh.setAttribute("visibility","hidden"); series.forEach((_,k)=>svg.querySelector(".dot"+k).setAttribute("visibility","hidden")); });
}

function drawdown(pts) { let peak = -Infinity; return pts.map(([d, v]) => { peak = Math.max(peak, v); return [d, v / peak - 1]; }); }
const css = n => getComputedStyle(document.querySelector(".viz-root")).getPropertyValue(n).trim();

function table(el, head, rows) {
  el.innerHTML = `<thead><tr>${head.map(h=>`<th scope="col">${h}</th>`).join("")}</tr></thead><tbody>${rows.map(r=>`<tr>${r.map(c=>`<td>${c}</td>`).join("")}</tr>`).join("")}</tbody>`;
}

function render() {
  tabs();
  const S = DATA.strategies[cur], m = S.metrics, b = S.benchmark_metrics, t = S.trade_stats;
  const [vs, vl] = VERDICT[S.verdict];
  $("verdict").innerHTML = `<div class="verdict">${chip(vs)} ${esc(vl)}</div><p class="note" style="margin:6px 0 10px">${esc(S.verdict_reason)} ${esc(S.description)}</p>
    <table class="checks"><tbody>${S.checks.map(c=>`<tr><td>${chip(c.status)}</td><td><b>${esc(c.check.replace(/_/g," "))}</b></td><td style="text-align:left">${esc(c.detail)}</td></tr>`).join("")}
    ${S.flags.filter(f=>f.level!=="fail").map(f=>`<tr><td>${chip("warn")}</td><td><b>${esc(f.code.replace(/_/g," "))}</b></td><td style="text-align:left">${esc(f.detail)}</td></tr>`).join("")}</tbody></table>`;
  const k = (l, v, d) => `<div class="card kpi"><div class="l">${l}</div><div class="v">${v}</div><div class="d">${d}</div></div>`;
  $("kpis").innerHTML = [
    k("Annual return (CAGR)", pct(m.cagr), `Buy and hold ${pct(b.cagr)}`),
    k("Sharpe ratio", num(m.sharpe), `Buy and hold ${num(b.sharpe)}`),
    k("Max drawdown", pct(m.max_drawdown), `Buy and hold ${pct(b.max_drawdown)}`),
    k("Out-of-sample Sharpe", num(S.wf.oos_sharpe), S.wf.available ? `In-sample avg ${num(S.wf.mean_is)}` : "not enough data"),
    k("Win rate", t.win_rate == null ? "–" : pct(t.win_rate, 0), `${t.closed_trades} closed trades`),
    k("Costs paid", money(m.total_costs), `${pct(m.costs_pct_of_initial_capital)} of starting capital`),
  ].join("");
  const s1 = css("--s1"), bench = css("--bench");
  lineChart($("c-equity"), [{name:"Buy and hold", pts:S.bench_equity, color:bench, dash:true}, {name:"Strategy", pts:S.equity, color:s1}], {fmt: v => Math.round(v).toLocaleString()});
  lineChart($("c-dd"), [{name:"Buy and hold", pts:drawdown(S.bench_equity), color:bench, dash:true}, {name:"Strategy", pts:drawdown(S.equity), color:s1, fill:true}], {fmt: v => (v*100).toFixed(0)+"%", area:true, height:180});
  if (S.wf.available) {
    $("wf-note").textContent = `${S.wf.windows.length} windows. Each one: pick the best parameters on the previous ${S.wf.train_years} years only, then trade the next ${S.wf.test_years} year(s) without changing them. Out-of-sample CAGR ${pct(S.wf.oos_metrics.cagr)} vs buy and hold ${pct(S.wf.oos_bench.cagr)}; Sharpe ${num(S.wf.oos_sharpe)} vs ${num(S.wf.oos_bench.sharpe)}.`;
    lineChart($("c-wf"), [{name:"Buy and hold", pts:S.wf.bench_curve, color:bench, dash:true}, {name:"Strategy", pts:S.wf.curve, color:s1}], {fmt: v => Math.round(v).toLocaleString(), height:220});
    table($("t-wf"), ["Test period", "Chosen parameters", "Train Sharpe", "Test Sharpe", "Test return"],
      S.wf.windows.map(w => [`${w.test_start} → ${w.test_end}`, esc(Object.entries(w.chosen_params).map(([a,v])=>a+"="+v).join(", ") || "none"), num(w.train_sharpe), num(w.test_sharpe), pct(w.test_return)]));
  } else { $("wf-note").textContent = S.wf.reason || "Not available"; $("c-wf").innerHTML = ""; $("t-wf").innerHTML = ""; }
  table($("t-cost"), ["Costs", "Round trip", "CAGR", "Sharpe", "Max DD"], S.cost_stress.map(r => [r.cost_multiplier + "×", num(r.round_trip_bps, 0) + " bp", pct(r.cagr), num(r.sharpe), pct(r.max_drawdown)]));
  table($("t-compare"), ["Strategy", "Verdict", "CAGR", "Sharpe", "Max DD", "OOS Sharpe", "Trades"], DATA.strategies.map(x => [esc(x.label), SHORT[x.verdict], pct(x.metrics.cagr), num(x.metrics.sharpe), pct(x.metrics.max_drawdown), num(x.wf.oos_sharpe), x.trade_stats.closed_trades]));
  $("trade-note").textContent = `Last ${S.trades.length} closed trades. Average win ${pct(t.avg_win_return)}, average loss ${pct(t.avg_loss_return)}, profit factor ${num(t.profit_factor)}.` + (S.open_trade ? ` Open position since ${S.open_trade.entry_date}: ${pct(S.open_trade.return)} so far.` : "");
  table($("t-trades"), ["Entry", "Exit", "Sessions", "Cost basis", "P&L", "Return"], S.trades.slice().reverse().map(x => [x.entry_date, x.exit_date, x.sessions_held, money(x.cost_basis), `<span class="${x.pnl>0?"pos":""}">${money(x.pnl)}</span>`, pct(x.return)]));
  const r = S.risk, c = S.costs;
  table($("t-assume"), ["Setting", "Value"], [
    ["Execution", "Signal on today's close, fill at next open"],
    ["Commission", num(c.commission_bps, 1) + " bp (min " + c.min_commission + " " + M.currency + ")"],
    ["Bid-ask spread", num(c.spread_bps, 1) + " bp (half paid per fill)"],
    ["Slippage", num(c.slippage_bps, 1) + " bp per fill"],
    ["Sell tax", num(c.sell_tax_bps, 1) + " bp"],
    ["Max position", pct(r.max_position_weight, 0)],
    ["Volatility target", r.vol_target_annual == null ? "off" : pct(r.vol_target_annual, 0)],
    ["Stop loss / trailing stop", (r.stop_loss_pct == null ? "off" : pct(r.stop_loss_pct, 0)) + " / " + (r.trailing_stop_pct == null ? "off" : pct(r.trailing_stop_pct, 0))],
    ["Drawdown kill switch", r.max_drawdown_halt == null ? "off" : pct(r.max_drawdown_halt, 0)],
    ["Parameter sets tried", S.sweep.trials + (S.sweep.dsr ? ` (deflated Sharpe probability ${num(S.sweep.dsr.deflated_sharpe_probability)})` : "")],
  ]);
}
render();
let rt; addEventListener("resize", () => { clearTimeout(rt); rt = setTimeout(render, 150); });
</script>
</body>
</html>
"""
