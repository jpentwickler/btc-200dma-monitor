"""Bitcoin power-law model: price = 10^a * days^b, days since the genesis block.

Two versions are shown side by side:
- PUBLISHED: constants from Santostasi & Perrenod (2026), as used in the
  TradingView "Bitcoin Power Law" script; bands = +/-2 sigma of the fit residuals
  (the paper itself defines no corridor).
- Own fit: ordinary least squares on log10(price) vs log10(days) over the Kraken
  weekly closes we have (from October 2013). If its exponent lands close to the
  published one, that independently supports the published line.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

GENESIS = pd.Timestamp("2009-01-03")
BAND_SIGMAS = 2.0


@dataclass(frozen=True)
class Model:
    name: str
    a: float
    b: float
    sigma: float       # std of log10 residuals
    r2: float | None = None
    n: int | None = None
    start: pd.Timestamp | None = None

    def center(self, days):
        return 10 ** (self.a + self.b * np.log10(days))

    def lower(self, days):
        return self.center(days) * 10 ** (-BAND_SIGMAS * self.sigma)

    def upper(self, days):
        return self.center(days) * 10 ** (BAND_SIGMAS * self.sigma)

    def zscore(self, days, price):
        return (np.log10(price) - np.log10(self.center(days))) / self.sigma


PUBLISHED = Model("Santostasi & Perrenod (2026)", a=-16.509, b=5.690, sigma=0.302)


def days_since_genesis(dates) -> np.ndarray:
    s = pd.to_datetime(pd.Series(list(dates) if not isinstance(dates, pd.Series) else dates))
    return (s - GENESIS).dt.days.to_numpy(dtype=float)


def fit(dates: pd.Series, prices: pd.Series) -> Model:
    x = np.log10(days_since_genesis(pd.Series(dates)))
    y = np.log10(prices.to_numpy(dtype=float))
    b, a = np.polyfit(x, y, 1)
    resid = y - (a + b * x)
    r2 = 1 - resid.var() / y.var()
    return Model("Own fit", a=float(a), b=float(b), sigma=float(resid.std(ddof=2)),
                 r2=float(r2), n=len(x), start=pd.Timestamp(min(dates)))
