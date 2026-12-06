# BTC 200-DMA monitor

A daily report on where Bitcoin trades relative to its 200-day and 200-week moving averages,
published as a static page with GitHub Pages.

**Report:** https://jpentwickler.github.io/btc-200dma-monitor/

## What it does

Every night at 00:10 UTC (01:10 Berlin), GitHub Actions:

1. Fetches completed daily and weekly BTC/USD candles from Kraken's public API (no account needed).
2. Calculates the 200-day simple moving average, the 200-week simple moving average, the
   20-day slope of the 200-day average and the number of consecutive closes above it.
3. Assigns a status to each day.
4. Publishes `index.html` and `history.csv` to GitHub Pages and commits `history.csv` to the repo.

## Status rules

| Status | Meaning |
|---|---|
| **CONFIRMED** | 3+ consecutive daily closes above the 200-day average |
| **RECLAIM CANDIDATE** | 1–2 consecutive closes above the 200-day average |
| **FLOOR ZONE** | below the 200-day average and within +5% of the 200-week average (or below it) |
| **WAIT** | none of the above |

Thresholds are set in `monitor/signals.py` (`CONFIRM_CLOSES`, `FLOOR_BAND`, `SLOPE_LOOKBACK`).

## Notes

- Daily candles close at 00:00 UTC. Kraken's weekly candles close on Thursdays 00:00 UTC, so the
  200-week value can differ slightly from charts that use Monday-based weeks.
- Kraken returns up to 720 candles per interval, so the history covers roughly the last 520 days.
- Run locally: `pip install -r requirements.txt && python -m monitor.build --out site`
- Run tests: `python -m pytest -q`
- Trigger a run manually: Actions → *Daily BTC 200-DMA report* → *Run workflow*.

Information only, not investment advice.
