"""Entry point: fetch data, compute signals, write site/index.html, history.csv and costbasis.csv.

Usage:  python -m monitor.build [--out site]
"""
from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from . import costbasis, fx, kraken, market, powerlaw, store
from .render import View
from .render import render
from .signals import Config, build_table


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--out", default="site")
    p.add_argument("--history", default="history.csv")
    p.add_argument("--costbasis", default="costbasis.csv")
    p.add_argument("--daily", default="daily.csv")
    p.add_argument("--weekly", default="weekly.csv")
    p.add_argument("--daily-eur", default="daily_eur.csv")
    p.add_argument("--weekly-eur", default="weekly_eur.csv")
    p.add_argument("--market", default="market.csv")
    args = p.parse_args()

    cfg = Config()
    # raw closes are stored in the repo so history keeps growing past Kraken's 720-candle limit
    daily = store.merge_closes(Path(args.daily), kraken.fetch_daily(), "date")
    weekly = store.merge_closes(Path(args.weekly), kraken.fetch_weekly(), "week_end")
    table = build_table(daily, weekly, cfg)
    if table.empty:
        raise SystemExit("Not enough data to compute the 200-day average")

    # On-chain cost basis: optional. A failure here keeps the stored data and
    # shows a warning on the page instead of breaking the report.
    cb_path = Path(args.costbasis)
    cb, cb_error = costbasis.update(cb_path)
    check = None
    if not cb.empty:
        cb.assign(date=cb["date"].dt.strftime("%Y-%m-%d")).to_csv(cb_path, index=False)
        check = costbasis.run_checks(cb, pd.Timestamp.now(tz="UTC").tz_localize(None))

    # EUR view: optional. The signal stays in USD; a failure here only drops the switch.
    eur_view = None
    try:
        daily_eur = store.merge_closes(Path(args.daily_eur), kraken.fetch_daily("XBTEUR"), "date")
        weekly_eur = store.merge_closes(Path(args.weekly_eur), kraken.fetch_weekly("XBTEUR"), "week_end")
        rate = fx.implied_rate(daily, daily_eur, weekly, weekly_eur)
        t_eur = fx.eur_table(build_table(daily_eur, weekly_eur, cfg), table)
        cb_eur = fx.costbasis_in_eur(cb, rate) if not cb.empty else None
        eur_view = View("eur", t_eur, cb_eur, divisor=lambda d: fx.rate_at(rate, d),
                        rate_last=float(fx.rate_at(rate, [table["date"].iloc[-1]]).iloc[0]))
        mk = market.build(daily, daily_eur, cb)
        mk.to_csv(args.market, index=False)
        print(f"market.csv: {len(mk)} rows, last {mk['date'].iloc[-1]}")
        print(f"eur: close={t_eur.iloc[-1]['close']:.0f} sma200d={t_eur.iloc[-1]['sma200d']:.0f} "
              f"rate={eur_view.rate_last:.4f} rows={len(t_eur)}")
    except Exception as exc:  # noqa: BLE001
        print(f"EUR view skipped: {exc}")

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "index.html").write_text(
        render(table, cfg, cb=cb, check=check, cb_error=cb_error, weekly=weekly, eur=eur_view),
        encoding="utf-8")

    csv = table.assign(date=table["date"].dt.strftime("%Y-%m-%d")).round(
        {"close": 2, "sma200d": 2, "sma200w": 2, "dist_dma": 4, "dist_wma": 4, "dma_slope": 4})
    csv.to_csv(args.history, index=False)
    csv.to_csv(out / "history.csv", index=False)
    for f in (cb_path, Path(args.market)):
        if f.exists():
            (out / f.name).write_text(f.read_text())

    last = table.iloc[-1]
    print(f"{last['date']:%Y-%m-%d} close={last['close']:.0f} sma200d={last['sma200d']:.0f} "
          f"sma200w={last['sma200w']:.0f} streak={last['streak']} status={last['status']}")
    own = powerlaw.fit(weekly["week_end"], weekly["close"])
    print(f"powerlaw own fit: a={own.a:.3f} b={own.b:.3f} sigma={own.sigma:.3f} r2={own.r2:.3f} n={own.n}")
    print(f"stored closes: daily {len(daily)} ({daily['date'].min():%Y-%m-%d}..), "
          f"weekly {len(weekly)} ({weekly['week_end'].min():%Y-%m-%d}..)")
    if cb_error:
        print(cb_error)
    if check is not None:
        r = cb.dropna(subset=["realized_price", "tmm"]).iloc[-1]
        print(f"costbasis {r['date']:%Y-%m-%d} realized={r['realized_price']:.0f} tmm={r['tmm']:.0f} "
              f"rows={len(cb)} check={'OK' if check.ok else check.messages}")


if __name__ == "__main__":
    main()
