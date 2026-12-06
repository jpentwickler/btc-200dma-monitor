"""Pure calculation logic: moving averages, streaks and daily status.

Everything here works on plain pandas objects so it can be tested without network access.
"""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

DMA_WINDOW = 200          # days
WMA_WINDOW = 200          # weeks
CONFIRM_CLOSES = 3        # consecutive daily closes above the 200-DMA
FLOOR_BAND = 0.05         # "floor zone" = price within +5% of the 200-WMA (or below it)
SLOPE_LOOKBACK = 20       # days used to decide whether the 200-DMA is rising or falling

WAIT = "WAIT"
FLOOR = "FLOOR ZONE"
CANDIDATE = "RECLAIM CANDIDATE"
CONFIRMED = "CONFIRMED"


@dataclass(frozen=True)
class Config:
    dma_window: int = DMA_WINDOW
    wma_window: int = WMA_WINDOW
    confirm_closes: int = CONFIRM_CLOSES
    floor_band: float = FLOOR_BAND
    slope_lookback: int = SLOPE_LOOKBACK


def above_streak(above: pd.Series) -> pd.Series:
    """Number of consecutive True values ending at each row (0 where False)."""
    above = above.fillna(False).astype(bool)
    groups = (~above).cumsum()
    return above.astype(int).groupby(groups).cumsum()


def classify(streak: int, dist_wma: float, cfg: Config) -> str:
    if streak >= cfg.confirm_closes:
        return CONFIRMED
    if streak >= 1:
        return CANDIDATE
    if pd.notna(dist_wma) and dist_wma <= cfg.floor_band:
        return FLOOR
    return WAIT


def build_table(daily: pd.DataFrame, weekly: pd.DataFrame, cfg: Config = Config()) -> pd.DataFrame:
    """Combine completed daily and weekly closes into one daily signal table.

    daily:  columns [date, close]  — date = UTC day of the candle, one row per completed day
    weekly: columns [week_end, close] — week_end = UTC timestamp when the weekly candle closed
    """
    d = daily.sort_values("date").reset_index(drop=True).copy()
    d["sma200d"] = d["close"].rolling(cfg.dma_window).mean()

    w = weekly.sort_values("week_end").reset_index(drop=True).copy()
    w["sma200w"] = w["close"].rolling(cfg.wma_window).mean()

    # A daily candle for date D closes at D+1 00:00 UTC; use the latest weekly
    # average whose candle had closed by then.
    d["day_end"] = d["date"] + pd.Timedelta(days=1)
    d = pd.merge_asof(d, w[["week_end", "sma200w"]], left_on="day_end",
                      right_on="week_end", direction="backward")

    d["dist_dma"] = d["close"] / d["sma200d"] - 1
    d["dist_wma"] = d["close"] / d["sma200w"] - 1
    d["dma_slope"] = d["sma200d"] / d["sma200d"].shift(cfg.slope_lookback) - 1
    d["streak"] = above_streak(d["close"] > d["sma200d"])
    d["status"] = [classify(s, dw, cfg) for s, dw in zip(d["streak"], d["dist_wma"])]

    d = d.dropna(subset=["sma200d"]).reset_index(drop=True)
    return d[["date", "close", "sma200d", "dist_dma", "dma_slope",
              "sma200w", "dist_wma", "streak", "status"]]
