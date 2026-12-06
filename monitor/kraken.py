"""Fetch completed BTC/USD candles from Kraken's public OHLC endpoint (no account needed).

Kraken returns at most 720 candles per interval. Its last candle is the one still
in progress; the "last" field gives the timestamp of the newest completed candle,
so anything after it is dropped. Weekly candles start on Thursday 00:00 UTC.
"""
from __future__ import annotations

import pandas as pd
import requests

URL = "https://api.kraken.com/0/public/OHLC"
PAIR = "XBTUSD"
DAY = 1440
WEEK = 10080


def parse_ohlc(payload: dict) -> pd.DataFrame:
    if payload.get("error"):
        raise RuntimeError(f"Kraken error: {payload['error']}")
    result = payload["result"]
    last = int(result["last"])
    key = next(k for k in result if k != "last")
    rows = [(int(r[0]), float(r[4])) for r in result[key] if int(r[0]) <= last]
    df = pd.DataFrame(rows, columns=["start", "close"])
    df["start"] = pd.to_datetime(df["start"], unit="s")
    return df


def fetch(interval: int, session: requests.Session | None = None, pair: str = PAIR) -> pd.DataFrame:
    s = session or requests.Session()
    r = s.get(URL, params={"pair": pair, "interval": interval}, timeout=30)
    r.raise_for_status()
    return parse_ohlc(r.json())


def fetch_daily(pair: str = PAIR) -> pd.DataFrame:
    df = fetch(DAY, pair=pair)
    return df.rename(columns={"start": "date"})


def fetch_weekly(pair: str = PAIR) -> pd.DataFrame:
    df = fetch(WEEK, pair=pair)
    df["week_end"] = df["start"] + pd.Timedelta(days=7)
    return df[["week_end", "close"]]
