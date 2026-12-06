"""Entry point: fetch data, compute signals, write site/index.html and history.csv.

Usage:  python -m monitor.build [--out site]
"""
from __future__ import annotations

import argparse
from pathlib import Path

from . import kraken
from .render import render
from .signals import Config, build_table


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--out", default="site")
    p.add_argument("--history", default="history.csv")
    args = p.parse_args()

    cfg = Config()
    table = build_table(kraken.fetch_daily(), kraken.fetch_weekly(), cfg)
    if table.empty:
        raise SystemExit("Not enough data to compute the 200-day average")

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "index.html").write_text(render(table, cfg), encoding="utf-8")

    csv = table.assign(date=table["date"].dt.strftime("%Y-%m-%d")).round(
        {"close": 2, "sma200d": 2, "sma200w": 2, "dist_dma": 4, "dist_wma": 4, "dma_slope": 4})
    csv.to_csv(args.history, index=False)
    csv.to_csv(out / "history.csv", index=False)

    last = table.iloc[-1]
    print(f"{last['date']:%Y-%m-%d} close={last['close']:.0f} sma200d={last['sma200d']:.0f} "
          f"sma200w={last['sma200w']:.0f} streak={last['streak']} status={last['status']}")


if __name__ == "__main__":
    main()
