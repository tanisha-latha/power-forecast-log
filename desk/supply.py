"""AESO supply snapshots: generation outages and available capability.

AESO only publishes these as they stand right now: there is no public history of
what was known on a given day. Training on today's after-the-fact outage numbers
would let the model see forced outages nobody knew about at forecast time. So
every run saves a dated snapshot, and the snapshots join the model once there
are enough of them to train and backtest on what was actually known each day.
Until then they're used in the monthly misses notes.
"""

import io
import re
from datetime import date, datetime

import pandas as pd
import requests

from .config import DATA

BASE = "http://ets.aeso.ca/ets_web/ip/Market/Reports"
OUTAGES = DATA / "aeso_outage_snapshots.csv"
CAPABILITY = DATA / "aeso_capability_snapshots.csv"
HEADERS = {"User-Agent": "power-forecast-log"}

# Wind and solar availability is about equipment, not output, so the
# dispatchable totals leave them out.
NOT_DISPATCHABLE = {"wind", "solar"}
EVENING_PEAK_HE = range(17, 21)
KEEP_DAYS = (-3, 7)  # snapshot rows kept: from 3 days back to 7 days ahead


def _name(raw: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", raw.strip().lower()).strip("_")


def parse_outages(text: str) -> pd.DataFrame:
    """Daily Outage Report -> one row per date, outage MW by fuel type."""
    lines = text.splitlines()
    start = next(i for i, line in enumerate(lines) if line.replace('"', "").strip().startswith("Date"))
    raw = pd.read_csv(io.StringIO("\n".join(lines[start:])), dtype=str, skipinitialspace=True)
    raw.columns = [_name(c) for c in raw.columns]
    raw = raw[raw["date"].str.strip().str.match(r"\d{2}-[A-Za-z]{3}-\d{4}", na=False)]
    out = raw.set_index(pd.to_datetime(raw["date"].str.strip(), format="%d-%b-%Y")).drop(columns="date")
    out = out.apply(lambda s: pd.to_numeric(s.str.strip().str.replace(",", ""), errors="coerce"))
    out.index.name = "target_date"
    return out.add_prefix("outage_")


def parse_capability(html: str) -> pd.DataFrame:
    """7 Days Hourly Available Capability Report -> available MW per date and fuel type."""
    rows = []
    fuel, mc = None, None
    for tr in re.findall(r"<TR>(.*?)</TR>", html, flags=re.S | re.I):
        head = re.search(r">([A-Za-z ]+)<br />.*?MC&nbsp;=&nbsp;.*?([\d,]+)&nbsp;MW", tr, flags=re.S)
        if head:
            fuel, mc = _name(head.group(1)), float(head.group(2).replace(",", ""))
        day = re.search(r"(\d{2}-[A-Za-z]{3}-\d{2})</div>", tr)
        pcts = [float(p) for p in re.findall(r"<TD>([\d.]+)%</TD>", tr)]
        if fuel and day and len(pcts) >= 24:
            hourly = [mc * p / 100 for p in pcts[:24]]
            rows.append(
                {
                    "target_date": pd.to_datetime(day.group(1), format="%d-%b-%y"),
                    "fuel": fuel,
                    "mc_mw": mc,
                    "avail_mw": sum(hourly) / 24,
                    "avail_mw_peak": sum(hourly[h - 1] for h in EVENING_PEAK_HE) / len(EVENING_PEAK_HE),
                }
            )
    long = pd.DataFrame(rows)
    if long.empty:
        raise ValueError("no capability rows found in the AESO report")
    wide = long.pivot_table(index="target_date", columns="fuel", values="avail_mw").add_prefix("avail_")
    disp = long[~long["fuel"].isin(NOT_DISPATCHABLE)].groupby("target_date")
    wide["dispatchable_mc_mw"] = disp["mc_mw"].sum()
    wide["dispatchable_avail_mw"] = disp["avail_mw"].sum()
    wide["dispatchable_avail_mw_peak"] = disp["avail_mw_peak"].sum()
    return wide


def _fetch(report: str, params: dict) -> str:
    r = requests.get(f"{BASE}/{report}", params=params, headers=HEADERS, timeout=120)
    r.raise_for_status()
    return r.text


def _save(path, snap: pd.DataFrame, as_of: datetime, today: date) -> None:
    lo, hi = (pd.Timestamp(today) + pd.Timedelta(days=d) for d in KEEP_DAYS)
    snap = snap[(snap.index >= lo) & (snap.index <= hi)].round(1).reset_index()
    snap.insert(0, "as_of_utc", as_of.strftime("%Y-%m-%dT%H:%M:%SZ"))
    snap["target_date"] = snap["target_date"].dt.date
    if path.exists():
        old = pd.read_csv(path)
        snap = pd.concat([old, snap], ignore_index=True)
    snap.to_csv(path, index=False)


def snapshot(as_of: datetime, today: date) -> None:
    """Save today's outage and capability reports. Failures are reported, not fatal."""
    for name, path, get in (
        ("outages", OUTAGES, lambda: parse_outages(_fetch("DailyOutageReportServlet", {"contentType": "csv"}))),
        ("capability", CAPABILITY, lambda: parse_capability(_fetch("SevenDaysHourlyAvailableCapabilityReportServlet", {"contentType": "html"}))),
    ):
        try:
            _save(path, get(), as_of, today)
            print(f"supply: saved {name} snapshot")
        except Exception as e:
            print(f"supply: couldn't save {name} snapshot ({e})")


def known_at_forecast(path, target: pd.Timestamp, made_at: str) -> pd.Series | None:
    """The last snapshot of `target` taken at or before `made_at`."""
    if not path.exists():
        return None
    df = pd.read_csv(path, parse_dates=["target_date"])
    rows = df[(df["target_date"] == target) & (df["as_of_utc"] <= made_at)]
    return None if rows.empty else rows.sort_values("as_of_utc").iloc[-1]


def final(path, target: pd.Timestamp) -> pd.Series | None:
    """The last snapshot of `target` taken after the day was over."""
    if not path.exists():
        return None
    df = pd.read_csv(path, parse_dates=["target_date"])
    after = (target + pd.Timedelta(days=1)).strftime("%Y-%m-%dT07:00:00Z")
    rows = df[(df["target_date"] == target) & (df["as_of_utc"] >= after)]
    return None if rows.empty else rows.sort_values("as_of_utc").iloc[-1]
