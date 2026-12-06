"""market.csv: the daily market series the private dashboard reads.

One row per day: BTC close in USD and EUR (Kraken), the 200-day simple average in
each currency, and the on-chain realized price and True Market Mean (BGeometrics,
USD) with their EUR conversion at the implied BTC/USD ÷ BTC/EUR rate of that day.
"""
from __future__ import annotations

import pandas as pd

START = "2025-04-01"


def build(daily_usd: pd.DataFrame, daily_eur: pd.DataFrame, cb: pd.DataFrame | None,
          start: str = START) -> pd.DataFrame:
    m = pd.concat([daily_usd.set_index("date")["close"].rename("close_usd"),
                   daily_eur.set_index("date")["close"].rename("close_eur")], axis=1).sort_index()
    m["sma200d_usd"] = m["close_usd"].rolling(200).mean()
    m["sma200d_eur"] = m["close_eur"].rolling(200).mean()
    rate = m["close_usd"] / m["close_eur"]
    if cb is not None and not cb.empty:
        c = cb.set_index("date")[["realized_price", "tmm"]].reindex(m.index)
        m["realized_usd"], m["tmm_usd"] = c["realized_price"], c["tmm"]
    else:
        m["realized_usd"] = m["tmm_usd"] = float("nan")
    m["realized_eur"] = m["realized_usd"] / rate
    m["tmm_eur"] = m["tmm_usd"] / rate
    m = m[m.index >= start].round(2)
    m.index.name = "date"
    out = m.reset_index()
    out["date"] = out["date"].dt.strftime("%Y-%m-%d")
    return out
