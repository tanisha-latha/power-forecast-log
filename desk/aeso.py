"""AESO pool price, from the public ETS historical pool price report (no key)."""

import io
from datetime import date, timedelta

import pandas as pd
import requests

from .config import DATA, HISTORY_START, ONPEAK_HE

URL = "http://ets.aeso.ca/ets_web/ip/Market/Reports/HistoricalPoolPriceReportServlet"
HOURLY = DATA / "aeso_hourly.csv"


def parse_report(text: str) -> pd.DataFrame:
    """Turn the report CSV into one row per hour: date, he, price, ail."""
    lines = text.splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith("Date (HE)"))
    raw = pd.read_csv(io.StringIO("\n".join(lines[start:])), dtype=str)
    stamp = raw["Date (HE)"].str.replace("*", "", regex=False).str.strip()
    out = pd.DataFrame(
        {
            "date": pd.to_datetime(stamp.str[:10], format="%m/%d/%Y").dt.date,
            "he": stamp.str[11:13].astype(int),
            # The second 02 on the autumn DST day is marked with *; keep both hours.
            "dst_repeat": raw["Date (HE)"].str.contains(r"\*", regex=True),
            "price": pd.to_numeric(raw["Price ($)"].str.replace(",", ""), errors="coerce"),
            "ail": pd.to_numeric(raw["AIL Demand (MW)"].str.replace(",", ""), errors="coerce"),
        }
    )
    return out.dropna(subset=["price"])


def fetch(start: date, end: date) -> pd.DataFrame:
    """Hourly prices for start..end inclusive, pulled a year at a time."""
    frames = []
    cur = start
    while cur <= end:
        stop = min(end, cur + timedelta(days=364))
        params = {
            "beginDate": cur.strftime("%m%d%Y"),
            # The report's end date is exclusive.
            "endDate": (stop + timedelta(days=1)).strftime("%m%d%Y"),
            "contentType": "csv",
        }
        r = requests.get(URL, params=params, timeout=120, headers={"User-Agent": "power-forecast-log"})
        r.raise_for_status()
        part = parse_report(r.text)
        frames.append(part[(part["date"] >= cur) & (part["date"] <= stop)])
        cur = stop + timedelta(days=1)
    return pd.concat(frames, ignore_index=True)


def load_hourly() -> pd.DataFrame:
    if not HOURLY.exists():
        return pd.DataFrame(columns=["date", "he", "dst_repeat", "price", "ail"])
    df = pd.read_csv(HOURLY)
    df["date"] = pd.to_datetime(df["date"]).dt.date
    return df


def update_hourly(today: date) -> pd.DataFrame:
    """Refresh the cache. The last few days are re-pulled in case AESO revised them."""
    old = load_hourly()
    if old.empty:
        start = date.fromisoformat(HISTORY_START)
    else:
        start = max(old["date"]) - timedelta(days=3)
    new = fetch(start, today)
    keep = old[old["date"] < start] if not old.empty else old
    df = pd.concat([keep, new], ignore_index=True).sort_values(["date", "he", "dst_repeat"])
    df.to_csv(HOURLY, index=False)
    return df


def daily(hourly: pd.DataFrame) -> pd.DataFrame:
    """Daily flat and on-peak averages, complete days only."""
    g = hourly.groupby("date")
    out = pd.DataFrame(
        {
            "price": g["price"].mean(),
            "ail": g["ail"].mean(),
            "hours": g.size(),
        }
    )
    is_onpeak = hourly["he"].isin(list(ONPEAK_HE))
    out["onpeak"] = hourly[is_onpeak].groupby("date")["price"].mean()
    out["offpeak"] = hourly[~is_onpeak].groupby("date")["price"].mean()
    # A day is complete once it has its last hour (HE24). DST days have 23 or 25 hours.
    last_he = g["he"].max()
    out = out[(last_he == 24) & (out["hours"] >= 23)]
    out.index = pd.to_datetime(out.index)
    return out.drop(columns="hours")
