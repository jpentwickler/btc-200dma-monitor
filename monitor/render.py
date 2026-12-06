"""Render the signal table as a single static HTML page."""
from __future__ import annotations

import html
import json
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pandas as pd

from .signals import CANDIDATE, CONFIRMED, FLOOR, WAIT, Config

STATUS_STYLE = {
    WAIT: ("#6b7280", "Price is below the 200-day average and well above the 200-week floor."),
    FLOOR: ("#b45309", "Price is near or below the 200-week average, the historical long-term floor."),
    CANDIDATE: ("#2563eb", "Price has closed above the 200-day average. Waiting for confirmation."),
    CONFIRMED: ("#15803d", "Price has held above the 200-day average for the required number of closes."),
}


def _usd(x: float) -> str:
    return "–" if pd.isna(x) else f"${x:,.0f}"


def _pct(x: float) -> str:
    return "–" if pd.isna(x) else f"{x:+.1%}"


def render(table: pd.DataFrame, cfg: Config = Config(), now: datetime | None = None) -> str:
    now = now or datetime.now(timezone.utc)
    berlin = now.astimezone(ZoneInfo("Europe/Berlin")).strftime("%d.%m.%Y %H:%M")
    last = table.iloc[-1]
    colour, explanation = STATUS_STYLE[last["status"]]
    slope = "rising" if last["dma_slope"] > 0 else "falling"

    chart = {
        "dates": table["date"].dt.strftime("%Y-%m-%d").tolist(),
        "close": table["close"].round(2).tolist(),
        "sma200d": table["sma200d"].round(2).tolist(),
        "sma200w": [None if pd.isna(v) else round(v, 2) for v in table["sma200w"]],
    }

    rows = []
    for _, r in table.tail(30).iloc[::-1].iterrows():
        c = STATUS_STYLE[r["status"]][0]
        rows.append(
            f"<tr><td>{r['date']:%d.%m.%Y}</td><td>{_usd(r['close'])}</td>"
            f"<td>{_usd(r['sma200d'])}</td><td>{_pct(r['dist_dma'])}</td>"
            f"<td>{_usd(r['sma200w'])}</td><td>{_pct(r['dist_wma'])}</td>"
            f"<td>{int(r['streak'])}</td>"
            f"<td><span class='pill' style='background:{c}'>{html.escape(r['status'])}</span></td></tr>"
        )

    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>BTC 200-DMA monitor</title>
<script src="https://cdn.jsdelivr.net/npm/plotly.js-dist-min@2.35.2/plotly.min.js"></script>
<style>
 body{{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;margin:0;background:#f8fafc;color:#0f172a}}
 main{{max-width:1000px;margin:0 auto;padding:20px}}
 h1{{font-size:1.3rem;margin:0 0 4px}} .muted{{color:#64748b;font-size:.85rem}}
 .status{{border-radius:12px;padding:18px 20px;color:#fff;margin:16px 0;background:{colour}}}
 .status .label{{font-size:1.6rem;font-weight:700;letter-spacing:.02em}}
 .grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin-bottom:16px}}
 .card{{background:#fff;border:1px solid #e2e8f0;border-radius:10px;padding:12px 14px}}
 .card .k{{font-size:.75rem;color:#64748b;text-transform:uppercase;letter-spacing:.04em}}
 .card .v{{font-size:1.25rem;font-weight:600;margin-top:2px}} .card .s{{font-size:.85rem;color:#475569}}
 #chart{{background:#fff;border:1px solid #e2e8f0;border-radius:10px;height:460px}}
 table{{width:100%;border-collapse:collapse;background:#fff;font-size:.85rem;margin-top:16px}}
 th,td{{padding:6px 8px;border-bottom:1px solid #e2e8f0;text-align:right;white-space:nowrap}}
 th:first-child,td:first-child{{text-align:left}} th{{color:#64748b;font-weight:600}}
 .pill{{color:#fff;border-radius:999px;padding:2px 8px;font-size:.75rem}}
 .tablewrap{{overflow-x:auto}} footer{{margin:20px 0;font-size:.8rem;color:#64748b}}
</style></head><body><main>
<h1>BTC 200-day moving average monitor</h1>
<div class="muted">Last completed daily close: {last['date']:%d.%m.%Y} (UTC) · updated {berlin} Berlin time · data: Kraken BTC/USD</div>

<div class="status"><div class="label">{html.escape(last['status'])}</div><div>{explanation}</div></div>

<div class="grid">
 <div class="card"><div class="k">Close</div><div class="v">{_usd(last['close'])}</div></div>
 <div class="card"><div class="k">200-day average</div><div class="v">{_usd(last['sma200d'])}</div>
  <div class="s">price {_pct(last['dist_dma'])} · line {slope} ({_pct(last['dma_slope'])} in {cfg.slope_lookback}d)</div></div>
 <div class="card"><div class="k">200-week average</div><div class="v">{_usd(last['sma200w'])}</div>
  <div class="s">price {_pct(last['dist_wma'])}</div></div>
 <div class="card"><div class="k">Closes above 200-DMA</div><div class="v">{int(last['streak'])} / {cfg.confirm_closes}</div>
  <div class="s">needed to confirm</div></div>
</div>

<div id="chart"></div>

<div class="tablewrap"><table>
<thead><tr><th>Date</th><th>Close</th><th>200-DMA</th><th>vs DMA</th><th>200-WMA</th><th>vs WMA</th><th>Streak</th><th>Status</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table></div>

<footer>
Rules: <b>CONFIRMED</b> = {cfg.confirm_closes}+ consecutive daily closes above the 200-day simple average.
<b>RECLAIM CANDIDATE</b> = 1–{cfg.confirm_closes - 1} closes above it.
<b>FLOOR ZONE</b> = below the 200-day average and within +{cfg.floor_band:.0%} of the 200-week average (or below it).
Daily candles close at 00:00 UTC; weekly candles (Kraken) close Thursdays 00:00 UTC.
Full history: <a href="history.csv">history.csv</a>. Information only, not investment advice.
</footer>
</main>
<script>
const d = {json.dumps(chart)};
const start = d.dates[Math.max(0, d.dates.length - 365)];
Plotly.newPlot('chart', [
  {{x:d.dates, y:d.close, name:'Close', line:{{color:'#0f172a', width:1.5}}}},
  {{x:d.dates, y:d.sma200d, name:'200-day avg', line:{{color:'#2563eb', width:2}}}},
  {{x:d.dates, y:d.sma200w, name:'200-week avg', line:{{color:'#b45309', width:2, dash:'dot'}}}}
], {{
  margin:{{l:60,r:20,t:20,b:40}}, hovermode:'x unified', legend:{{orientation:'h', y:1.08}},
  yaxis:{{type:'log', tickprefix:'$', tickformat:',.0f'}},
  xaxis:{{range:[start, d.dates[d.dates.length-1]], rangeslider:{{visible:true}},
         rangeselector:{{buttons:[{{count:3,label:'3M',step:'month',stepmode:'backward'}},
                                 {{count:1,label:'1Y',step:'year',stepmode:'backward'}},{{step:'all',label:'All'}}]}}}}
}}, {{responsive:true, displaylogo:false}});
</script></body></html>
"""
