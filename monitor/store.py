"""Persist raw Kraken closes in the repo so history only grows.

Kraken returns at most 720 candles per interval. Each run merges the fresh
candles into daily.csv / weekly.csv (fresh values win), so older candles are
kept after Kraken stops returning them.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd


def merge_closes(path: Path, fresh: pd.DataFrame, key: str) -> pd.DataFrame:
    """Merge `fresh` (columns [key, close]) into the CSV at `path`, write it, return the result."""
    fresh = fresh[[key, "close"]]
    if path.exists():
        old = pd.read_csv(path, parse_dates=[key])
        merged = pd.concat([old, fresh]).drop_duplicates(subset=key, keep="last")
    else:
        merged = fresh
    merged = merged.sort_values(key).reset_index(drop=True)
    merged.assign(**{key: merged[key].dt.strftime("%Y-%m-%d")}).to_csv(path, index=False)
    return merged
