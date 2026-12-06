import numpy as np
import pandas as pd

from monitor import powerlaw as plm
from monitor.render import powerlaw_data, render
from monitor.signals import Config, build_table


def test_days_since_genesis():
    assert plm.days_since_genesis([pd.Timestamp("2009-01-04")]).tolist() == [1.0]


def test_published_center_value():
    # 10^(-16.509) * 6545^5.690 at 2026-12-05 (6545 days after genesis)
    d = plm.days_since_genesis([pd.Timestamp("2026-12-05")])
    assert d[0] == 6545
    expected = 10 ** (-16.509 + 5.690 * np.log10(6545))
    assert abs(plm.PUBLISHED.center(d)[0] - expected) < 1e-6
    assert 150_000 < expected < 170_000
    lo = plm.PUBLISHED.lower(d)[0]
    assert abs(lo / expected - 10 ** -0.604) < 1e-9


def test_fit_recovers_known_parameters():
    rng = np.random.default_rng(1)
    dates = pd.Series(pd.date_range("2013-10-03", "2026-12-03", freq="7D"))
    days = plm.days_since_genesis(dates)
    price = 10 ** (-16.5 + 5.69 * np.log10(days) + rng.normal(0, 0.05, len(days)))
    m = plm.fit(dates, pd.Series(price))
    assert abs(m.b - 5.69) < 0.05 and abs(m.sigma - 0.05) < 0.01 and m.r2 > 0.98


def _weekly_and_table():
    rng = np.random.default_rng(2)
    wk = pd.date_range("2013-10-03", "2026-12-03", freq="7D")
    days = plm.days_since_genesis(wk)
    w = pd.DataFrame({"week_end": wk,
                      "close": 10 ** (-16.509 + 5.69 * np.log10(days) + rng.normal(0, 0.2, len(wk)))})
    dates = pd.date_range(end="2026-12-05", periods=240, freq="D")
    daily = pd.DataFrame({"date": dates, "close": [100_000.0] * 200 + [43_000.0] * 40})
    return w, build_table(daily, w, Config())


def test_powerlaw_data_and_render():
    w, t = _weekly_and_table()
    own = plm.fit(w["week_end"], w["close"])
    d = powerlaw_data(t, w, own)
    assert d["price"][-1] == 43_000.0 and d["dates"][-1] == "2026-12-05"
    assert len(d["gdays"]) == len(d["center"]) == len(d["own"])
    assert d["ticktext"][-1] == "2029"
    page = render(t, Config(), weekly=w)
    assert "Power law center" in page and "chart3" in page and "Santostasi" in page
