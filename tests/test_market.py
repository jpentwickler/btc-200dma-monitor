import pandas as pd

from monitor import market


def test_market_columns_and_conversion():
    dates = pd.date_range("2025-01-01", periods=260, freq="D")
    usd = pd.DataFrame({"date": dates, "close": 100_000.0})
    eur = usd.assign(close=100_000.0 / 1.1)
    cb = pd.DataFrame({"date": dates, "realized_price": 50_000.0, "tmm": 77_000.0})
    m = market.build(usd, eur, cb, start="2025-01-01")
    assert list(m.columns) == ["date", "close_usd", "close_eur", "sma200d_usd", "sma200d_eur",
                               "realized_usd", "tmm_usd", "realized_eur", "tmm_eur"]
    last = m.iloc[-1]
    assert last["sma200d_usd"] == 100_000.0 and abs(last["tmm_eur"] - 70_000.0) < 0.01
    assert m["sma200d_usd"].isna().sum() == 199
