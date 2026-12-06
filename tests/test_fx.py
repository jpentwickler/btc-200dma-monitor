import numpy as np
import pandas as pd

from monitor import fx
from monitor.render import View, render
from monitor.signals import Config, build_table


def _usd_eur(rate=1.10):
    dates = pd.date_range(end="2026-12-05", periods=260, freq="D")
    usd = pd.DataFrame({"date": dates, "close": [100_000.0] * 200 + [43_000.0] * 60})
    eur = usd.assign(close=usd["close"] / rate)
    wk = pd.date_range(end="2026-12-03", periods=210, freq="7D")
    wusd = pd.DataFrame({"week_end": wk, "close": 60_000.0})
    weur = wusd.assign(close=60_000.0 / (rate + 0.05))
    return usd, eur, wusd, weur


def test_implied_rate_daily_then_weekly():
    usd, eur, wusd, weur = _usd_eur(1.10)
    r = fx.implied_rate(usd, eur, wusd, weur)
    assert abs(r.loc["2026-12-05"] - 1.10) < 1e-12          # daily where both exist
    assert abs(r.loc[wusd["week_end"].iloc[0] - pd.Timedelta(days=1)] - 1.15) < 1e-12  # weekly before
    later = fx.rate_at(r, [pd.Timestamp("2028-01-01")])
    assert abs(later.iloc[0] - 1.10) < 1e-12                  # past the end: last known


def test_eur_table_keeps_usd_signal():
    usd, eur, wusd, weur = _usd_eur()
    t_usd = build_table(usd, wusd, Config())
    # make EUR closes cross the line on a day the USD ones do not
    eur.loc[eur.index[-1], "close"] = 1_000_000.0
    t_eur = fx.eur_table(build_table(eur, weur, Config()), t_usd)
    assert t_eur["status"].iloc[-1] == t_usd["status"].iloc[-1]
    assert t_eur["streak"].iloc[-1] == t_usd["streak"].iloc[-1] == 0


def test_render_has_switch_and_both_views():
    usd, eur, wusd, weur = _usd_eur()
    t_usd = build_table(usd, wusd, Config())
    r = fx.implied_rate(usd, eur, wusd, weur)
    v = View("eur", fx.eur_table(build_table(eur, weur, Config()), t_usd),
             divisor=lambda d: fx.rate_at(r, d), rate_last=1.10)
    page = render(t_usd, Config(), weekly=wusd, eur=v)
    assert "€ EUR" in page and "ccy-eur" in page and "€39,091" in page   # 43,000 / 1.10
    assert page.count("Power law center") == 2
    page_usd_only = render(t_usd, Config(), weekly=wusd)
    assert "€ EUR" not in page_usd_only
