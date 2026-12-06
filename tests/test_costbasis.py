import pandas as pd

from monitor import costbasis as cbm
from monitor.render import costbasis_frame, render
from monitor.signals import Config, build_table


def cb_frame(n=60, end="2026-11-29", rp=53_000.0, tmm=77_500.0, supply=20_000_000.0):
    dates = pd.date_range(end=end, periods=n, freq="D")
    realized_cap = rp * supply
    thermo = 96e9
    return pd.DataFrame({
        "date": dates, "price": 60_000.0, "realized_price": rp, "tmm": tmm,
        "investor_cap": realized_cap - thermo, "thermo_cap": thermo, "supply": supply,
    })


def test_parse_series():
    payload = [{"d": "2026-11-28", "unixTs": 1, "trueMarketMean": 77324.61},
               {"d": "2026-11-29", "unixTs": 2, "trueMarketMean": "77501.11"}]
    s = cbm.parse_series(payload)
    assert s.tolist() == [77324.61, 77501.11]
    assert s.index[-1] == pd.Timestamp("2026-11-29")


def test_merge_new_values_win_and_keep_old():
    old = cb_frame(5, end="2026-11-25")
    new = cb_frame(3, end="2026-11-27", rp=54_000.0)
    m = cbm.merge(old, new)
    assert len(m) == 7
    assert m.set_index("date").loc["2026-11-21", "realized_price"] == 53_000.0
    assert m.set_index("date").loc["2026-11-25", "realized_price"] == 54_000.0


def test_checks_pass_on_consistent_data():
    res = cbm.run_checks(cb_frame(), pd.Timestamp("2026-12-06"))
    assert res.ok, res.messages
    assert res.as_of == pd.Timestamp("2026-11-29")


def test_check_identity_fails():
    df = cb_frame()
    df.loc[df.index[-1], "thermo_cap"] = 200e9
    res = cbm.run_checks(df, pd.Timestamp("2026-12-06"))
    assert not res.ok and any("identity" in m for m in res.messages)


def test_check_jump_and_stale():
    df = cb_frame()
    df.loc[df.index[-1], "tmm"] = 90_000.0
    res = cbm.run_checks(df, pd.Timestamp("2027-01-30"))
    joined = " ".join(res.messages)
    assert "True Market Mean moved" in joined and "days old" in joined


def test_update_keeps_stored_data_on_error(tmp_path, monkeypatch):
    path = tmp_path / "costbasis.csv"
    stored = cb_frame(5)
    stored.to_csv(path, index=False)

    def boom(start, session=None):
        raise ConnectionError("rate limited")
    monkeypatch.setattr(cbm, "fetch", boom)
    df, err = cbm.update(path)
    assert len(df) == 5 and "rate limited" in err


def _table():
    dates = pd.date_range(end="2026-12-05", periods=240, freq="D")
    daily = pd.DataFrame({"date": dates, "close": [100_000.0] * 200 + [43_000.0] * 40})
    weekly = pd.DataFrame({"week_end": pd.date_range(end=dates[0], periods=210, freq="7D"),
                           "close": 60_000.0})
    return build_table(daily, weekly, Config())


def test_ratio_uses_latest_price_and_carried_tmm():
    f = costbasis_frame(_table(), cb_frame())
    last = f.iloc[-1]
    assert last["date"] == pd.Timestamp("2026-12-05")
    assert abs(last["ratio"] - 43_000 / 77_500) < 1e-9   # TMM carried 6 days forward


def test_render_with_and_without_costbasis():
    t = _table()
    cb = cb_frame()
    page = render(t, Config(), cb=cb, check=cbm.run_checks(cb, pd.Timestamp("2026-12-06")))
    assert "True Market Mean" in page and "✅" in page and "chart2" in page
    page2 = render(t, Config(), cb=pd.DataFrame(), cb_error="BGeometrics update failed: x")
    assert "Cost-basis data unavailable" in page2
