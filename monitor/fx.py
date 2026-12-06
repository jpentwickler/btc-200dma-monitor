"""EUR view helpers.

The buy signal (status, streak) is always computed in USD. For the EUR view the
moving averages are computed from Kraken's own BTC/EUR closes, and everything that
only exists in USD (on-chain cost basis, power law) is converted with the exchange
rate implied by Kraken's two prices: USD per EUR = BTC/USD close ÷ BTC/EUR close.
"""
from __future__ import annotations

import pandas as pd


def implied_rate(daily_usd: pd.DataFrame, daily_eur: pd.DataFrame,
                 weekly_usd: pd.DataFrame, weekly_eur: pd.DataFrame) -> pd.Series:
    """Daily series of USD per EUR: daily where both closes exist, else weekly (carried)."""
    d = (daily_usd.set_index("date")["close"] / daily_eur.set_index("date")["close"]).dropna()
    w = (weekly_usd.set_index("week_end")["close"] / weekly_eur.set_index("week_end")["close"]).dropna()
    w.index = w.index - pd.Timedelta(days=1)        # a weekly close belongs to the last day of that week
    start = min(d.index.min(), w.index.min())
    idx = pd.date_range(start, max(d.index.max(), w.index.max()), freq="D")
    rate = d.reindex(idx).combine_first(w.reindex(idx)).ffill().bfill()
    rate.index.name = "date"
    return rate


def rate_at(rate: pd.Series, dates) -> pd.Series:
    """Rate for each date; dates past the end take the last known rate."""
    dates = pd.to_datetime(pd.Series(list(dates)))
    r = rate.reindex(rate.index.union(pd.DatetimeIndex(dates))).ffill().bfill()
    return pd.Series(r.reindex(pd.DatetimeIndex(dates)).to_numpy(), index=dates.index)


def eur_table(table_eur: pd.DataFrame, table_usd: pd.DataFrame) -> pd.DataFrame:
    """EUR moving averages, with streak and status taken from the USD signal."""
    sig = table_usd.set_index("date")[["streak", "status"]]
    t = table_eur.drop(columns=["streak", "status"]).set_index("date").join(sig, how="inner")
    return t.reset_index()


def costbasis_in_eur(cb: pd.DataFrame, rate: pd.Series) -> pd.DataFrame:
    out = cb.copy()
    r = rate_at(rate, out["date"]).to_numpy()
    for col in ("price", "realized_price", "tmm"):
        out[col] = out[col] / r
    return out
