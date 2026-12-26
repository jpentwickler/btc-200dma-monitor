# BTC 200-DMA monitor

A daily report on where Bitcoin trades relative to its 200-day and 200-week moving averages,
published as a static page with GitHub Pages.

**Report:** https://jpentwickler.github.io/btc-200dma-monitor/

## What it does

Every night at 00:37 UTC (01:37 Berlin), with a backup run at 04:37 UTC, GitHub Actions:

1. Fetches completed daily and weekly BTC/USD candles from Kraken's public API (no account needed).
2. Calculates the 200-day simple moving average, the 200-week simple moving average, the
   20-day slope of the 200-day average and the number of consecutive closes above it.
3. Assigns a status to each day.
4. Publishes `index.html` and `history.csv` to GitHub Pages and commits `history.csv` to the repo.

## Cost basis (on-chain)

The page also shows two cost-basis prices, **retrieved** (not calculated) from the free
[BGeometrics API](https://bitcoin-data.com) with about a 7-day delay:

- **Realized price**: every coin valued at the price when it last moved, averaged over all coins.
- **True Market Mean** (Active Investor Price, Cointime Economics by Checkmate and David Puell):
  excludes miner issuance and weights coins by activity, approximating what active investors paid.

The full 4-year history is downloaded once into `costbasis.csv`; each night only the last
3 weeks are re-fetched (6 requests; the free tier allows about 15/day). A daily data check
verifies realized cap = investor cap + thermocap within 1%, no daily jump above 3% and an age
under 14 days. If BGeometrics fails, the page still builds with the stored values and a warning.

## Power law

A long-term reference model, price = 10^a × days^b (days since 3 Jan 2009), **calculated here**:

- **Published**: Santostasi & Perrenod (2026), a = −16.509, b = 5.690; band = ±2σ of residuals
  (σ = 0.302 in log10, i.e. 0.25× to 4.0× the center line). The band comes from the TradingView
  "Bitcoin Power Law" script; the paper defines no corridor.
- **Own fit**: OLS on Kraken weekly closes since Oct 2013, re-fitted every run as an independent
  cross-check of the published exponent.

## € / $ switch

The page shows every value in USD or EUR (switch at the top right, remembered per browser).
EUR closes come from Kraken BTC/EUR (stored in `daily_eur.csv`, `weekly_eur.csv`); the 200-day and
200-week averages are computed from them. Cost basis and power law exist only in USD and are converted
at the rate implied by Kraken (BTC/USD ÷ BTC/EUR). **The status and streak are always computed in USD**,
so both views show the same signal.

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
- Kraken returns up to 720 candles per interval. Each run merges them into `daily.csv` and `weekly.csv`,
  so the stored history keeps growing (daily from Dec 2024, weekly from Oct 2013) instead of rolling off.
- Run locally: `pip install -r requirements.txt && python -m monitor.build --out site`
- Run tests: `python -m pytest -q`
- Trigger a run manually: Actions → *Daily BTC 200-DMA report* → *Run workflow*.

Information only, not investment advice.

## Other page in this repo

`mathe-abi/` is a separate static page (a study plan), copied unchanged into the published site at
https://jpentwickler.github.io/btc-200dma-monitor/mathe-abi/. It shares no code or data with the report.
Entries made there stay in the visitor's browser.
