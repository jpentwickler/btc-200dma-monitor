"""Render the report as a single static HTML page with a USD / EUR switch.

Each currency gets its own "view" (cards, table rows, chart data). The status block
is shared: the buy signal is always computed in USD.
"""
from __future__ import annotations

import html
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from .costbasis import CheckResult
from . import powerlaw as plm
from .signals import CANDIDATE, CONFIRMED, FLOOR, WAIT, Config

STATUS_STYLE = {
    WAIT: ("#6b7280", "Price is below the 200-day average and well above the 200-week floor."),
    FLOOR: ("#b45309", "Price is near or below the 200-week average, the historical long-term floor."),
    CANDIDATE: ("#2563eb", "Price has closed above the 200-day average. Waiting for confirmation."),
    CONFIRMED: ("#15803d", "Price has held above the 200-day average for the required number of closes."),
}
FFILL_LIMIT = 10  # days a delayed cost-basis value may be carried forward for the ratio
SYMBOL = {"usd": "$", "eur": "€"}


def _money(x, ccy: str = "usd") -> str:
    if x is None or pd.isna(x):
        return "–"
    s = SYMBOL[ccy]
    return f"-{s}{abs(x):,.0f}" if x < 0 else f"{s}{x:,.0f}"


def _usd(x) -> str:  # kept for callers and tests
    return _money(x, "usd")


def _pct(x) -> str:
    return "–" if x is None or pd.isna(x) else f"{x:+.1%}"


def _num(s, nd: int = 2) -> list:
    return [None if pd.isna(v) else round(float(v), nd) for v in s]


def costbasis_frame(table: pd.DataFrame, cb: pd.DataFrame) -> pd.DataFrame:
    """Daily frame for chart 2: price (Kraken where available, else BGeometrics),
    realized price, True Market Mean, and price / TMM."""
    k = table.set_index("date")["close"]
    c = cb.set_index("date")
    idx = k.index.union(c.index)
    f = pd.DataFrame(index=idx)
    f["price"] = k.reindex(idx).combine_first(c["price"].reindex(idx))
    f["realized_price"] = c["realized_price"].reindex(idx)
    f["tmm"] = c["tmm"].reindex(idx)
    f["ratio"] = f["price"] / f["tmm"].ffill(limit=FFILL_LIMIT)
    f.index.name = "date"
    return f.reset_index()


def powerlaw_data(table: pd.DataFrame, weekly: pd.DataFrame, own: plm.Model,
                  divisor=None) -> dict:
    """Weekly closes (+ latest daily close) on a log-days axis, with both models' lines.
    All inputs are USD; `divisor(dates)` (USD per EUR) converts the money values for the EUR view."""
    pts = weekly[["week_end", "close"]].rename(columns={"week_end": "date"})
    pts = pd.concat([pts[pts["date"] < table["date"].iloc[-1]],
                     table[["date", "close"]].tail(1)]).reset_index(drop=True)
    days = plm.days_since_genesis(pts["date"])
    grid_dates = pd.date_range(pts["date"].iloc[0], "2029-01-01", freq="7D")
    gdays = plm.days_since_genesis(grid_dates)
    P = plm.PUBLISHED
    dv_p = np.asarray(divisor(pts["date"])) if divisor else 1.0
    dv_g = np.asarray(divisor(grid_dates)) if divisor else 1.0
    years = list(range(pts["date"].iloc[0].year + 1, 2030))
    return {
        "days": days.tolist(), "price": _num(pts["close"].to_numpy() / dv_p),
        "dates": pts["date"].dt.strftime("%Y-%m-%d").tolist(),
        "ratio": _num(pts["close"].to_numpy() / P.center(days), 4),
        "gdays": gdays.tolist(), "gdates": grid_dates.strftime("%Y-%m-%d").tolist(),
        "center": _num(P.center(gdays) / dv_g), "lower": _num(P.lower(gdays) / dv_g),
        "upper": _num(P.upper(gdays) / dv_g), "own": _num(own.center(gdays) / dv_g),
        "tickvals": plm.days_since_genesis([pd.Timestamp(f"{y}-01-01") for y in years]).tolist(),
        "ticktext": [str(y) for y in years],
        "band_lo": round(10 ** (-plm.BAND_SIGMAS * P.sigma), 4),
        "band_hi": round(10 ** (plm.BAND_SIGMAS * P.sigma), 4),
    }


def _powerlaw_card(table: pd.DataFrame, ccy: str = "usd", rate_last: float = 1.0,
                   usd_close: float | None = None) -> str:
    last = table.iloc[-1]
    d = plm.days_since_genesis([last["date"]])
    P = plm.PUBLISHED
    c, lo = float(P.center(d)[0]) / rate_last, float(P.lower(d)[0]) / rate_last
    z = float(P.zscore(d, usd_close if usd_close is not None else last["close"])[0])
    return (f"<div class='card'><div class='k'>Power law center</div><div class='v'>{_money(c, ccy)}</div>"
            f"<div class='s'>price {_pct(last['close'] / c - 1)} · {z:+.1f}σ · "
            f"lower band {_money(lo, ccy)}</div></div>")


def _cost_cards(table, cb, check: CheckResult | None, cb_error: str | None,
                ccy: str = "usd") -> tuple[str, str]:
    if cb is None or cb.empty:
        msg = html.escape(cb_error or "no cost-basis data yet")
        return "", f"<div class='warn'>⚠️ Cost-basis data unavailable: {msg}</div>"
    close = table.iloc[-1]["close"]
    mark = "✅" if check and check.ok else "⚠️"
    tip = "Data check passed" if check and check.ok else "; ".join(check.messages if check else [])
    cards = []
    for col, label, sub in (("realized_price", "Realized price", "all coins"),
                            ("tmm", "True Market Mean", "active investors")):
        s = cb.dropna(subset=[col])
        if s.empty:
            continue
        v, d = s.iloc[-1][col], s.iloc[-1]["date"]
        cards.append(
            f"<div class='card'><div class='k'>{label} <span title='{html.escape(tip)}'>{mark}</span></div>"
            f"<div class='v'>{_money(v, ccy)}</div><div class='s'>price {_pct(close / v - 1)} · {sub} · "
            f"value of {d:%d.%m.}</div></div>")
    notes = []
    if check and not check.ok:
        notes.append("Data check: " + "; ".join(check.messages))
    if cb_error:
        notes.append(cb_error + " (showing stored values)")
    warn = "".join(f"<div class='warn'>⚠️ {html.escape(n)}</div>" for n in notes)
    return "".join(cards), warn


@dataclass
class View:
    """Everything that differs between the USD and EUR versions of the page."""
    ccy: str
    table: pd.DataFrame                 # date, close, sma200d, dist_dma, dma_slope, sma200w, dist_wma, streak, status
    cb: pd.DataFrame | None = None      # cost basis in this currency
    divisor: object = None              # f(dates) -> USD per EUR, None for USD
    rate_last: float = 1.0
    usd_close: float | None = None


def _view_parts(v: View, cfg: Config, check, cb_error, weekly_usd, own) -> dict:
    t, ccy = v.table, v.ccy
    last = t.iloc[-1]
    slope = "rising" if last["dma_slope"] > 0 else "falling"
    trend_cards = f"""
 <div class="card"><div class="k">Close</div><div class="v">{_money(last['close'], ccy)}</div></div>
 <div class="card"><div class="k">200-day average</div><div class="v">{_money(last['sma200d'], ccy)}</div>
  <div class="s">price {_pct(last['dist_dma'])} · line {slope} ({_pct(last['dma_slope'])} in {cfg.slope_lookback}d)</div></div>
 <div class="card"><div class="k">200-week average</div><div class="v">{_money(last['sma200w'], ccy)}</div>
  <div class="s">price {_pct(last['dist_wma'])}</div></div>
 <div class="card"><div class="k">Closes above 200-DMA</div><div class="v">{int(last['streak'])} / {cfg.confirm_closes}</div>
  <div class="s">needed to confirm{' · signal in USD' if ccy == 'eur' else ''}</div></div>"""
    cost_cards, cost_warn = _cost_cards(t, v.cb, check, cb_error, ccy)
    pl_card = chart3 = None
    if weekly_usd is not None and own is not None:
        pl_card = _powerlaw_card(t, ccy, v.rate_last, v.usd_close)
        chart3 = powerlaw_data(t if ccy == "usd" else t.assign(close=v.usd_close), weekly_usd, own, v.divisor)
    rows = []
    for _, r in t.tail(30).iloc[::-1].iterrows():
        c = STATUS_STYLE[r["status"]][0]
        rows.append(
            f"<tr><td>{r['date']:%d.%m.%Y}</td><td>{_money(r['close'], ccy)}</td>"
            f"<td>{_money(r['sma200d'], ccy)}</td><td>{_pct(r['dist_dma'])}</td>"
            f"<td>{_money(r['sma200w'], ccy)}</td><td>{_pct(r['dist_wma'])}</td>"
            f"<td>{int(r['streak'])}</td>"
            f"<td><span class='pill' style='background:{c}'>{html.escape(r['status'])}</span></td></tr>")
    chart2 = None
    if v.cb is not None and not v.cb.empty:
        f = costbasis_frame(t, v.cb)
        chart2 = {"dates": f["date"].dt.strftime("%Y-%m-%d").tolist(), "price": _num(f["price"]),
                  "realized": _num(f["realized_price"]), "tmm": _num(f["tmm"]), "ratio": _num(f["ratio"], 4)}
    chart1 = {"dates": t["date"].dt.strftime("%Y-%m-%d").tolist(), "close": _num(t["close"]),
              "sma200d": _num(t["sma200d"]), "sma200w": _num(t["sma200w"])}
    return {"trend_cards": trend_cards, "val_cards": (pl_card or "") + cost_cards, "warn": cost_warn,
            "rows": "".join(rows), "charts": {"d1": chart1, "d2": chart2, "d3": chart3, "sym": SYMBOL[ccy]}}


def render(table: pd.DataFrame, cfg: Config = Config(), now: datetime | None = None,
           cb: pd.DataFrame | None = None, check: CheckResult | None = None,
           cb_error: str | None = None, weekly: pd.DataFrame | None = None,
           eur: View | None = None) -> str:
    """`table`, `cb`, `weekly` are USD. `eur`, if given, adds the EUR view and the switch."""
    now = now or datetime.now(timezone.utc)
    berlin = now.astimezone(ZoneInfo("Europe/Berlin")).strftime("%d.%m.%Y %H:%M")
    last = table.iloc[-1]
    colour, explanation = STATUS_STYLE[last["status"]]

    own = None
    if weekly is not None and len(weekly) > 50:
        own = plm.fit(weekly["week_end"], weekly["close"])
    w = weekly if own is not None else None

    views = {"usd": _view_parts(View("usd", table, cb), cfg, check, cb_error, w, own)}
    if eur is not None:
        eur.usd_close = float(last["close"])
        views["eur"] = _view_parts(eur, cfg, check, cb_error, w, own)

    def block(part, wrap="div", cls=""):
        return "".join(f"<{wrap} class='ccy ccy-{k} {cls}'>{p[part]}</{wrap}>" for k, p in views.items())

    switch = ""
    if "eur" in views:
        switch = """<div class="switch" role="group" aria-label="Currency">
 <button data-ccy="usd" class="on">$ USD</button><button data-ccy="eur">€ EUR</button></div>"""

    pl_html = ""
    if own is not None:
        P = plm.PUBLISHED
        pl_html = f"""
<h2>Power law</h2>
<div class="muted">Price against Bitcoin's age (days since 3 Jan 2009, log scale). Solid line and band: {P.name},
price = 10^{P.a} × days^{P.b} in USD, band = ±2σ (σ = {P.sigma} in log10). Dashed line: own fit on Kraken weekly closes since
{own.start:%b %Y} ({own.n} weeks): exponent {own.b:.3f}, R² = {own.r2:.3f}. A fitted curve, not a law; shown as a long-term reference only.
In the € view the USD lines are converted at the implied BTC/USD ÷ BTC/EUR rate.</div>
<div id="chart3" class="chart" style="height:600px"></div>"""
    chart2_html = ""
    if views["usd"]["charts"]["d2"]:
        chart2_html = """
<h2>Cost basis</h2>
<div class="muted">What holders paid on average. Below the dashed line at 1.0, active investors are at a loss on average.
On-chain values come from BGeometrics with about a 7-day delay.</div>
<div id="chart2" class="chart" style="height:560px"></div>"""

    data = {k: p["charts"] for k, p in views.items()}

    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>BTC 200-DMA monitor</title>
<script src="https://cdn.jsdelivr.net/npm/plotly.js-dist-min@2.35.2/plotly.min.js"></script>
<style>
 body{{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;margin:0;background:#f8fafc;color:#0f172a}}
 main{{max-width:1000px;margin:0 auto;padding:20px}}
 .top{{display:flex;justify-content:space-between;align-items:flex-start;gap:12px}}
 h1{{font-size:1.3rem;margin:0 0 4px}} h2{{font-size:1.1rem;margin:28px 0 4px}} .muted{{color:#64748b;font-size:.85rem;margin-bottom:8px}}
 .switch{{display:inline-flex;border:1px solid #cbd5e1;border-radius:999px;overflow:hidden;flex-shrink:0}}
 .switch button{{border:0;background:#fff;color:#334155;padding:6px 14px;font:600 .85rem inherit;cursor:pointer}}
 .switch button.on{{background:#0f172a;color:#fff}}
 body:not(.eur) .ccy-eur, body.eur .ccy-usd{{display:none !important}}
 .status{{border-radius:12px;padding:18px 20px;color:#fff;margin:16px 0;background:{colour}}}
 .status .label{{font-size:1.6rem;font-weight:700;letter-spacing:.02em}}
 .grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:12px;margin-bottom:16px}}
 .card{{background:#fff;border:1px solid #e2e8f0;border-radius:10px;padding:12px 14px}}
 .card .k{{font-size:.75rem;color:#64748b;text-transform:uppercase;letter-spacing:.04em}}
 .card .v{{font-size:1.25rem;font-weight:600;margin-top:2px}} .card .s{{font-size:.85rem;color:#475569}}
 .chart{{background:#fff;border:1px solid #e2e8f0;border-radius:10px;height:460px}}
 .warn{{background:#fef3c7;color:#92400e;border-radius:8px;padding:8px 12px;margin:0 0 12px;font-size:.85rem}}
 table{{width:100%;border-collapse:collapse;background:#fff;font-size:.85rem;margin-top:16px}}
 th,td{{padding:6px 8px;border-bottom:1px solid #e2e8f0;text-align:right;white-space:nowrap}}
 th:first-child,td:first-child{{text-align:left}} th{{color:#64748b;font-weight:600}}
 .pill{{color:#fff;border-radius:999px;padding:2px 8px;font-size:.75rem}}
 .tablewrap{{overflow-x:auto}} footer{{margin:20px 0;font-size:.8rem;color:#64748b}}
</style></head><body><main>
<div class="top"><div>
<h1>BTC 200-day moving average monitor</h1>
<div class="muted">Last completed daily close: {last['date']:%d.%m.%Y} (UTC) · updated {berlin} Berlin time · prices: Kraken BTC/USD and BTC/EUR</div>
</div>{switch}</div>

<div class="status"><div class="label">{html.escape(last['status'])}</div><div>{explanation}</div></div>

{block("trend_cards", cls="grid")}
{block("val_cards", cls="grid valuation")}
{block("warn")}

<h2>Trend</h2>
<div id="chart" class="chart"></div>
{chart2_html}
{pl_html}

<div class="tablewrap"><table>
<thead><tr><th>Date</th><th>Close</th><th>200-DMA</th><th>vs DMA</th><th>200-WMA</th><th>vs WMA</th><th>Streak</th><th>Status</th></tr></thead>
{block("rows", wrap="tbody")}</table></div>

<footer>
Rules: <b>CONFIRMED</b> = {cfg.confirm_closes}+ consecutive daily closes above the 200-day simple average.
<b>RECLAIM CANDIDATE</b> = 1–{cfg.confirm_closes - 1} closes above it.
<b>FLOOR ZONE</b> = below the 200-day average and within +{cfg.floor_band:.0%} of the 200-week average (or below it).
The status and streak are always computed in USD (BTC/USD); the € view shows euro values with the same signal.
In the € view the 200-day and 200-week averages come from Kraken BTC/EUR closes; cost basis and power law are USD
values converted at the rate implied by Kraken (BTC/USD ÷ BTC/EUR).
Daily candles close at 00:00 UTC; weekly candles (Kraken) close Thursdays 00:00 UTC.
Realized price and True Market Mean are retrieved from BGeometrics (bitcoin-data.com), not calculated here;
✅ means they passed the daily consistency checks (realized cap = investor cap + thermocap within 1%, no daily jump above 3%, not older than 14 days).
Data: <a href="history.csv">history.csv</a> · <a href="costbasis.csv">costbasis.csv</a>. Information only, not investment advice.
</footer>
</main>
<script>
const DATA = {json.dumps(data)};
const cfg = {{responsive:true, displaylogo:false}};
const buttons = [{{count:3,label:'3M',step:'month',stepmode:'backward'}},
                 {{count:1,label:'1Y',step:'year',stepmode:'backward'}},{{step:'all',label:'All'}}];
const end0 = DATA.usd.d1.dates[DATA.usd.d1.dates.length - 1];
const start0 = new Date(new Date(end0).getTime() - 365 * 864e5).toISOString().slice(0, 10);
const rangeOf = id => {{ const g = document.getElementById(id); return g && g.layout && g.layout.xaxis && !g.layout.xaxis.autorange ? g.layout.xaxis.range : null; }};

function draw(ccy) {{
  const D = DATA[ccy] || DATA.usd, s = D.sym;
  const r1 = rangeOf('chart') || [start0, end0];
  Plotly.react('chart', [
    {{x:D.d1.dates, y:D.d1.close, name:'Close', line:{{color:'#0f172a', width:1.5}}}},
    {{x:D.d1.dates, y:D.d1.sma200d, name:'200-day avg', line:{{color:'#2563eb', width:2}}}},
    {{x:D.d1.dates, y:D.d1.sma200w, name:'200-week avg', line:{{color:'#b45309', width:2, dash:'dot'}}}}
  ], {{
    margin:{{l:60,r:20,t:20,b:40}}, hovermode:'x unified', legend:{{orientation:'h', y:1.08}},
    yaxis:{{type:'log', tickprefix:s, tickformat:',.0f'}},
    xaxis:{{range:r1, rangeslider:{{visible:true}}, rangeselector:{{buttons}}}}
  }}, cfg);
  if (D.d2) {{
    const r = D.d2.ratio.filter(v => v !== null);
    const lo = Math.min(0.4, Math.min(...r) * 0.95), hi = Math.max(1.6, Math.max(...r) * 1.05);
    const r2 = rangeOf('chart2') || r1;
    Plotly.react('chart2', [
      {{x:D.d2.dates, y:D.d2.price, name:'Price', line:{{color:'#0f172a', width:1.5}}}},
      {{x:D.d2.dates, y:D.d2.realized, name:'Realized price', line:{{color:'#7c3aed', width:2}}}},
      {{x:D.d2.dates, y:D.d2.tmm, name:'True Market Mean', line:{{color:'#059669', width:2}}}},
      {{x:D.d2.dates, y:D.d2.ratio, name:'Price ÷ TMM', yaxis:'y2', line:{{color:'#0f172a', width:1.5}}}}
    ], {{
      margin:{{l:60,r:20,t:50,b:40}}, hovermode:'x unified', legend:{{orientation:'h', x:0.2, y:1.1}},
      yaxis:{{type:'log', tickprefix:s, tickformat:',.0f', domain:[0.38, 1]}},
      yaxis2:{{domain:[0, 0.28], range:[lo, hi], title:{{text:'Price ÷ TMM'}}}},
      xaxis:{{range:r2, rangeselector:{{buttons, x:0, y:1.1, yref:'paper'}}, anchor:'y2'}},
      shapes:[
        {{type:'rect', xref:'paper', x0:0, x1:1, yref:'y2', y0:lo, y1:1, fillcolor:'#fee2e2', opacity:0.6, line:{{width:0}}, layer:'below'}},
        {{type:'line', xref:'paper', x0:0, x1:1, yref:'y2', y0:1, y1:1, line:{{color:'#991b1b', width:1, dash:'dash'}}}}
      ]
    }}, cfg);
  }}
  if (D.d3) {{
    const d3 = D.d3, band = {{color:'#d97706', width:1, dash:'dot'}}, ht = '%{{customdata}}: ' + s + '%{{y:,.0f}}';
    Plotly.react('chart3', [
      {{x:d3.gdays, y:d3.upper, customdata:d3.gdates, name:'Upper band', line:band, hovertemplate:ht}},
      {{x:d3.gdays, y:d3.lower, customdata:d3.gdates, name:'Lower band', line:band, fill:'tonexty', fillcolor:'rgba(217,119,6,0.07)', hovertemplate:ht}},
      {{x:d3.gdays, y:d3.center, customdata:d3.gdates, name:'Power law (published)', line:{{color:'#d97706', width:2}}, hovertemplate:ht}},
      {{x:d3.gdays, y:d3.own, customdata:d3.gdates, name:'Own fit', line:{{color:'#7c3aed', width:1.5, dash:'dash'}}, hovertemplate:ht}},
      {{x:d3.days, y:d3.price, customdata:d3.dates, name:'Price (weekly)', line:{{color:'#0f172a', width:1.5}}, hovertemplate:ht}},
      {{x:d3.days, y:d3.ratio, customdata:d3.dates, name:'Price ÷ power law', yaxis:'y2', showlegend:false, line:{{color:'#0f172a', width:1.5}}, hovertemplate:'%{{customdata}}: %{{y:.2f}}×'}}
    ], {{
      margin:{{l:60,r:20,t:30,b:40}}, hovermode:'closest', legend:{{orientation:'h', y:1.08}},
      xaxis:{{type:'log', tickvals:d3.tickvals, ticktext:d3.ticktext, anchor:'y2'}},
      yaxis:{{type:'log', domain:[0.38, 1], tickvals:[10,100,1e3,1e4,1e5,1e6], ticktext:[10,100,'1k','10k','100k','1M'].map(t => s + t)}},
      yaxis2:{{type:'log', domain:[0, 0.28], title:{{text:'Price ÷ power law'}}, tickvals:[0.25,0.5,1,2,4], ticktext:['0.25','0.5','1','2','4']}},
      shapes:[
        {{type:'line', xref:'paper', x0:0, x1:1, yref:'y2', y0:1, y1:1, line:{{color:'#d97706', width:1}}}},
        {{type:'line', xref:'paper', x0:0, x1:1, yref:'y2', y0:d3.band_lo, y1:d3.band_lo, line:{{color:'#d97706', width:1, dash:'dot'}}}},
        {{type:'line', xref:'paper', x0:0, x1:1, yref:'y2', y0:d3.band_hi, y1:d3.band_hi, line:{{color:'#d97706', width:1, dash:'dot'}}}}
      ]
    }}, cfg);
  }}
}}

function setCcy(ccy) {{
  if (!DATA[ccy]) ccy = 'usd';
  document.body.classList.toggle('eur', ccy === 'eur');
  document.querySelectorAll('.switch button').forEach(b => b.classList.toggle('on', b.dataset.ccy === ccy));
  try {{ localStorage.setItem('ccy', ccy); }} catch (e) {{}}
  draw(ccy);
}}
document.querySelectorAll('.switch button').forEach(b => b.addEventListener('click', () => setCcy(b.dataset.ccy)));
let saved = 'usd';
try {{ saved = localStorage.getItem('ccy') || 'usd'; }} catch (e) {{}}
setCcy(saved);

// keep the trend and cost-basis charts' time ranges in step
if (document.getElementById('chart2')) {{
  let syncing = false;
  const link = (src, dst) => document.getElementById(src).on('plotly_relayout', ev => {{
    if (syncing) return;
    let range = null;
    if (ev['xaxis.range[0]']) range = [ev['xaxis.range[0]'], ev['xaxis.range[1]']];
    else if (ev['xaxis.range']) range = ev['xaxis.range'];
    else if (ev['xaxis.autorange']) range = 'auto';
    if (!range) return;
    syncing = true;
    const upd = range === 'auto' ? {{'xaxis.autorange': true}} : {{'xaxis.range': range}};
    Plotly.relayout(dst, upd).then(() => {{ syncing = false; }});
  }});
  link('chart', 'chart2'); link('chart2', 'chart');
}}
</script></body></html>
"""
