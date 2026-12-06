"""On-chain cost-basis metrics from the BGeometrics free API (bitcoin-data.com).

The free tier needs no account, returns about the last 4 years and delays on-chain
values by about 7 days. It allows roughly 8 requests per hour and 15 per day, so
the full history is downloaded once and stored in costbasis.csv; later runs only
fetch the last few weeks and merge them in.

Values are retrieved, not calculated here. `run_checks` only tests that they are
consistent with each other and plausible.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd
import requests

BASE = "https://bitcoin-data.com/v1/"

# column name -> endpoint
METRICS = {
    "price": "btc-price",
    "realized_price": "realized-price",
    "tmm": "true-market-mean",
    "investor_cap": "investor-cap",
    "thermo_cap": "thermo-cap",
    "supply": "supply-current",
}
COLUMNS = ["date", *METRICS]

INCREMENTAL_DAYS = 21     # how far back each nightly run re-fetches
IDENTITY_TOLERANCE = 0.01 # realized cap vs investor cap + thermo cap
JUMP_LIMIT = 0.03         # max plausible day-to-day change of a cost-basis price
STALE_DAYS = 14           # newest value older than this = warning


def parse_series(payload) -> pd.Series:
    """[{d, unixTs, <value>}, ...] -> Series indexed by date."""
    if not isinstance(payload, list):
        raise ValueError(f"unexpected response: {str(payload)[:200]}")
    data = {}
    for item in payload:
        key = next((k for k in item if k not in ("d", "unixTs", "delayed", "message")), None)
        if key is None or item.get(key) is None:
            continue
        data[pd.Timestamp(item["d"])] = float(item[key])
    return pd.Series(data, dtype="float64").sort_index()


def fetch(start: pd.Timestamp | None, session: requests.Session | None = None) -> pd.DataFrame:
    s = session or requests.Session()
    params = {"startday": start.strftime("%Y-%m-%d")} if start is not None else {}
    cols = {}
    for col, endpoint in METRICS.items():
        r = s.get(BASE + endpoint, params=params, timeout=60)
        r.raise_for_status()
        cols[col] = parse_series(r.json())
    df = pd.DataFrame(cols)
    df.index.name = "date"
    return df.reset_index()


def load(path: Path) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame(columns=COLUMNS)
    df = pd.read_csv(path, parse_dates=["date"])
    return df.reindex(columns=COLUMNS)


def merge(old: pd.DataFrame, new: pd.DataFrame) -> pd.DataFrame:
    """New values win; a missing new value keeps the stored one."""
    if old.empty:
        out = new.copy()
    else:
        o = old.set_index("date")
        n = new.set_index("date").reindex(columns=o.columns)
        out = n.combine_first(o).reset_index()
    return out.sort_values("date").reset_index(drop=True)[COLUMNS]


def update(path: Path) -> tuple[pd.DataFrame, str | None]:
    """Refresh the stored history. On a network/API error keep the stored data
    and return the error text, so the rest of the report still builds."""
    old = load(path)
    if old.empty:  # first run: the free tier's full window (about 4 years)
        start = pd.Timestamp.now(tz="UTC").tz_localize(None).normalize() - pd.Timedelta(days=4 * 365 - 2)
    else:
        start = old["date"].max() - pd.Timedelta(days=INCREMENTAL_DAYS)
    try:
        new = fetch(start)
    except Exception as exc:  # noqa: BLE001 - any failure must not break the report
        return old, f"BGeometrics update failed: {exc}"
    return merge(old, new), None


@dataclass
class CheckResult:
    ok: bool
    messages: list[str] = field(default_factory=list)
    as_of: pd.Timestamp | None = None


def run_checks(df: pd.DataFrame, today: pd.Timestamp) -> CheckResult:
    msgs: list[str] = []
    base = df.dropna(subset=["realized_price", "tmm"])
    if base.empty:
        return CheckResult(False, ["no cost-basis data available"])
    as_of = base["date"].max()

    # 1. identity: realized price x supply = investor cap + thermo cap
    full = df.dropna(subset=["realized_price", "supply", "investor_cap", "thermo_cap"])
    if full.empty:
        msgs.append("identity check not possible (components missing)")
    else:
        r = full.iloc[-1]
        realized_cap = r["realized_price"] * r["supply"]
        diff = abs(realized_cap - (r["investor_cap"] + r["thermo_cap"])) / realized_cap
        if diff > IDENTITY_TOLERANCE:
            msgs.append(f"identity check failed on {r['date']:%Y-%m-%d}: difference {diff:.2%}")

    # 2. plausibility: no implausible daily jumps in the last 30 values
    for col, label in (("realized_price", "realized price"), ("tmm", "True Market Mean")):
        s = df.set_index("date")[col].dropna().tail(31)
        jump = s.pct_change().abs().max()
        if pd.notna(jump) and jump > JUMP_LIMIT:
            msgs.append(f"{label} moved {jump:.1%} in one day")

    # 3. freshness
    age = (today.normalize() - as_of).days
    if age > STALE_DAYS:
        msgs.append(f"newest value is {age} days old")

    return CheckResult(not msgs, msgs, as_of)
