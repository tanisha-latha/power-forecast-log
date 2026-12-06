"""Weather forecasts for Alberta from Open-Meteo (free, no key).

Training uses the forecast each weather model made two days before the hour
(Open-Meteo's previous-runs API), not the weather that actually happened, so
the backtest only sees what a forecaster could have seen. Live runs use the
current forecast.
"""

from datetime import date, timedelta

import pandas as pd
import requests

from .config import AB_TZ, DATA, HISTORY_START, WEATHER_SITES

HISTORY = DATA / "weather_daily.csv"
PREVIOUS_RUNS = "https://previous-runs-api.open-meteo.com/v1/forecast"
LIVE = "https://api.open-meteo.com/v1/forecast"
ARCHIVE = "https://archive-api.open-meteo.com/v1/archive"
COLUMNS = ["temp_mean", "temp_min", "wind_mean"]


def _variable(kind: str) -> str:
    return "temperature_2m" if kind == "temp" else "wind_speed_100m"


def _hourly(url: str, lat: float, lon: float, variable: str, **params) -> pd.Series:
    r = requests.get(
        url,
        params={"latitude": lat, "longitude": lon, "hourly": variable, "timezone": AB_TZ, **params},
        timeout=120,
    )
    r.raise_for_status()
    h = r.json()["hourly"]
    return pd.Series(h[variable], index=pd.to_datetime(h["time"]), dtype="float64")


def _summarise(series: dict[str, pd.Series]) -> pd.DataFrame:
    """Hourly site series -> daily temp_mean, temp_min, wind_mean (averaged over sites)."""
    temps = pd.concat([s for k, s in series.items() if WEATHER_SITES[k][2] == "temp"], axis=1).mean(axis=1)
    winds = pd.concat([s for k, s in series.items() if WEATHER_SITES[k][2] == "wind"], axis=1).mean(axis=1)
    day = lambda s: s.index.normalize()
    out = pd.DataFrame(
        {
            "temp_mean": temps.groupby(day(temps)).mean(),
            "temp_min": temps.groupby(day(temps)).min(),
            # A day with less than 20 hours of wind forecast counts as missing.
            "wind_mean": winds.groupby(day(winds)).mean().where(winds.groupby(day(winds)).count() >= 20),
        }
    )
    out.index.name = "date"
    return out


def fetch_history(start: date, end: date) -> pd.DataFrame:
    series = {}
    for name, (lat, lon, kind) in WEATHER_SITES.items():
        var = _variable(kind) + "_previous_day2"
        parts = []
        cur = start
        while cur <= end:
            stop = min(end, cur + timedelta(days=364))
            parts.append(_hourly(PREVIOUS_RUNS, lat, lon, var, start_date=cur.isoformat(), end_date=stop.isoformat()))
            cur = stop + timedelta(days=1)
        series[name] = pd.concat(parts)
    return _summarise(series)


def load_history() -> pd.DataFrame:
    if not HISTORY.exists():
        return pd.DataFrame(columns=COLUMNS, index=pd.DatetimeIndex([], name="date"))
    return pd.read_csv(HISTORY, index_col="date", parse_dates=True)


def update_history(today: date) -> pd.DataFrame:
    """Keep the 2-day-ahead forecast history current through yesterday."""
    old = load_history()
    start = date.fromisoformat(HISTORY_START) if old.empty else (old.index.max() - pd.Timedelta(days=3)).date()
    end = today - timedelta(days=1)
    if start > end:
        return old
    new = fetch_history(start, end)
    df = pd.concat([old[old.index < pd.Timestamp(start)], new]).sort_index()
    df.to_csv(HISTORY)
    return df


def forecast_for(day: date) -> dict:
    """Current forecast summary for one future day."""
    series = {}
    for name, (lat, lon, kind) in WEATHER_SITES.items():
        s = _hourly(LIVE, lat, lon, _variable(kind), forecast_days=4)
        series[name] = s[s.index.normalize() == pd.Timestamp(day)]
    row = _summarise(series)
    if pd.Timestamp(day) not in row.index:
        raise RuntimeError(f"no weather forecast for {day}")
    return row.loc[pd.Timestamp(day)].to_dict()


def observed(start: date, end: date) -> pd.DataFrame:
    """What the weather actually did (ERA5 reanalysis), for the monthly notes. Lags a few days."""
    series = {}
    for name, (lat, lon, kind) in WEATHER_SITES.items():
        series[name] = _hourly(ARCHIVE, lat, lon, _variable(kind), start_date=start.isoformat(), end_date=end.isoformat())
    return _summarise(series)
