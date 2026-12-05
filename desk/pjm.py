"""PJM congestion persistence rule, from pjm-flowgate-binding.

Rule: if an area's real-time congestion spread is above $10/MWh for 6 or more
hours today, take tomorrow's spread (1 MW, every hour). The decision is made in
the evening, ET, from PJM's unverified hourly LMPs, counting only the hours that
have printed so far, so it can only miss a trigger, never invent one. Trades are
scored on the verified real-time LMPs once PJM publishes them.

Needs a free PJM Data Miner API key in PJM_API_KEY.
"""

import os
from datetime import date

import pandas as pd

from .config import DATA, ET_TZ, PJM_AREAS, PJM_MIN_HOURS, PJM_MW, PJM_NODE_TYPES, PJM_THRESHOLD

SPREADS = DATA / "pjm_spreads.csv"


def enabled() -> bool:
    return bool(os.environ.get("PJM_API_KEY"))


def _client():
    import gridstatus  # heavy import, only needed when PJM is on

    return gridstatus.PJM()


def _name_column(df: pd.DataFrame) -> str:
    for col in ("Location Name", "Location", "pnode_name"):
        if col in df.columns:
            return col
    raise KeyError(f"no node name column in {list(df.columns)}")


def spreads_from_lmps(lmps: pd.DataFrame) -> pd.DataFrame:
    """Hourly congestion spread per area from a long table of node LMPs."""
    name = _name_column(lmps)
    start = pd.to_datetime(lmps["Interval Start"])
    if start.dt.tz is not None:
        start = start.dt.tz_convert(ET_TZ)
    wide = (
        lmps.assign(hour=start.dt.tz_localize(None) if start.dt.tz is not None else start)
        .pivot_table(index="hour", columns=name, values="Congestion", aggfunc="mean")
    )
    out = pd.DataFrame(index=wide.index)
    for area, nodes in PJM_AREAS.items():
        missing = [n for n in nodes.values() if n not in wide.columns]
        if missing:
            raise KeyError(f"{area}: PJM returned no prices for {missing}")
        out[area] = wide[nodes["rich"]] - wide[nodes["cheap"]]
    out.index.name = "hour_beginning_ept"
    return out


def fetch_spreads(day: date, verified: bool) -> pd.DataFrame:
    pjm = _client()
    frames = []
    for node_type in PJM_NODE_TYPES:
        if verified:
            df = pjm.get_lmp(
                date=pd.Timestamp(day),
                market="REAL_TIME_HOURLY",
                locations="ALL",
                location_type=node_type,
            )
        else:
            df = pjm.get_lmp_real_time_unverified_hourly(date=pd.Timestamp(day), location_type=node_type)
        frames.append(df)
    return spreads_from_lmps(pd.concat(frames, ignore_index=True))


def decide(spreads_today: pd.DataFrame) -> pd.DataFrame:
    """Per area: hours seen, hours congested, and whether the rule says take tomorrow."""
    congested = (spreads_today > PJM_THRESHOLD).sum()
    return pd.DataFrame(
        {
            "hours_seen": spreads_today.notna().sum(),
            "congested_hours": congested,
            "take": congested >= PJM_MIN_HOURS,
        }
    )


def day_pnl(spreads_day: pd.DataFrame) -> pd.Series:
    """Receiving the spread for every hour of the day, 1 MW."""
    return spreads_day.sum() * PJM_MW


def load_spreads() -> pd.DataFrame:
    if not SPREADS.exists():
        return pd.DataFrame()
    return pd.read_csv(SPREADS, index_col=0, parse_dates=True)


def save_spreads(new: pd.DataFrame) -> None:
    old = load_spreads()
    df = pd.concat([old[~old.index.isin(new.index)], new]).sort_index() if not old.empty else new
    df.to_csv(SPREADS)
