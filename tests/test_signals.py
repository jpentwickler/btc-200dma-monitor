import numpy as np
import pandas as pd

from monitor.kraken import parse_ohlc
from monitor.render import render
from monitor.signals import (CANDIDATE, CONFIRMED, FLOOR, WAIT, Config,
                             above_streak, build_table, classify)

CFG = Config()


def make_data(closes):
    dates = pd.date_range("2024-01-01", periods=len(closes), freq="D")
    daily = pd.DataFrame({"date": dates, "close": closes})
    # weekly: 210 completed weeks before the daily series starts, flat at 50k
    week_ends = pd.date_range(end=dates[0], periods=210, freq="7D")
    weekly = pd.DataFrame({"week_end": week_ends, "close": 50_000.0})
    return daily, weekly


def test_streak():
    s = pd.Series([True, True, False, True, True, True, False])
    assert above_streak(s).tolist() == [1, 2, 0, 1, 2, 3, 0]


def test_classify():
    assert classify(3, 0.5, CFG) == CONFIRMED
    assert classify(1, 0.5, CFG) == CANDIDATE
    assert classify(0, 0.04, CFG) == FLOOR
    assert classify(0, -0.10, CFG) == FLOOR
    assert classify(0, 0.20, CFG) == WAIT


def test_sma_value_and_reclaim_sequence():
    # 200 days at 100k, then a drop to 80k for 50 days, then 3 days back at 120k
    closes = [100_000.0] * 200 + [80_000.0] * 50 + [120_000.0] * 3
    daily, weekly = make_data(closes)
    t = build_table(daily, weekly, CFG)
    assert t.iloc[0]["sma200d"] == 100_000.0       # first row = first full window
    expected = np.mean(closes[-200:])
    assert abs(t.iloc[-1]["sma200d"] - expected) < 1e-6
    assert t["status"].tail(3).tolist() == [CANDIDATE, CANDIDATE, CONFIRMED]
    assert t.iloc[-1]["sma200w"] == 50_000.0


def test_floor_zone():
    closes = [100_000.0] * 200 + [51_000.0] * 5   # 2% above the flat 50k 200-WMA
    daily, weekly = make_data(closes)
    t = build_table(daily, weekly, CFG)
    assert t.iloc[-1]["status"] == FLOOR


def test_weekly_uses_only_closed_weeks():
    daily, weekly = make_data([100_000.0] * 205)
    # a weekly candle that closes after the last daily candle must not be used
    future = pd.DataFrame({"week_end": [daily["date"].iloc[-1] + pd.Timedelta(days=3)],
                           "close": [1.0]})
    t = build_table(daily, pd.concat([weekly, future]), CFG)
    assert t.iloc[-1]["sma200w"] == 50_000.0


def test_parse_drops_unfinished_candle():
    payload = {"error": [], "result": {
        "XXBTZUSD": [[1795046400, "1", "1", "1", "60000.0", "1", "1", 1],
                     [1795651200, "1", "1", "1", "58865.8", "1", "1", 1],
                     [1796256000, "1", "1", "1", "42331.7", "1", "1", 1]],
        "last": 1795651200}}
    df = parse_ohlc(payload)
    assert df["close"].tolist() == [60000.0, 58865.8]


def test_render_smoke():
    closes = [100_000.0] * 200 + [80_000.0] * 40
    daily, weekly = make_data(closes)
    page = render(build_table(daily, weekly, CFG), CFG)
    assert "<!DOCTYPE html>" in page and "WAIT" in page


def test_store_keeps_old_and_updates(tmp_path):
    from monitor.store import merge_closes
    p = tmp_path / "daily.csv"
    first = pd.DataFrame({"date": pd.date_range("2026-01-01", periods=3), "close": [1.0, 2.0, 3.0]})
    merge_closes(p, first, "date")
    # Kraken window moved: the oldest day is gone, the last day was revised, a new day arrived
    second = pd.DataFrame({"date": pd.date_range("2026-01-02", periods=3), "close": [2.0, 3.5, 4.0]})
    out = merge_closes(p, second, "date")
    assert out["close"].tolist() == [1.0, 2.0, 3.5, 4.0]
    assert pd.read_csv(p)["date"].tolist()[0] == "2026-01-01"
