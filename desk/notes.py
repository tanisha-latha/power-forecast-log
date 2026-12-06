"""Monthly notes on the biggest Alberta misses.

Once a month ends, the daily job writes notes/YYYY-MM.md with the month's
scores and the five largest misses, each with the facts that usually explain
one: how far the weather forecast was off, whether a few hours spiked, how load
moved, and what outages were known going in versus what actually happened.

The "My read" and "What I'd change" lines are left for a person to fill in. The
job never overwrites a note that already exists, so those edits are kept.

    python -m desk.notes 2026-11 --backtest   # example note from the backtest
"""

import argparse
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from . import aeso, log, model, supply, weather
from .config import AB_TZ, FORECASTS, RESULTS, ROOT

NOTES = ROOT / "notes"
SPIKE = 300.0  # $/MWh: an hour at or above this counts as a spike hour
MIN_DAYS = 15  # a month needs this many scored live forecasts to get a note
DISPATCHABLE_OUTAGE = ["outage_sc", "outage_cogen", "outage_cc", "outage_gfs", "outage_hydro", "outage_energy_storage", "outage_biomass_and_other"]


def _money(v) -> str:
    return "–" if v is None or not np.isfinite(v) else (f"-${abs(v):,.0f}" if v < 0 else f"${v:,.0f}")


def _num(v, fmt="{:.0f}") -> str:
    return "–" if v is None or not np.isfinite(v) else fmt.format(v)


def _outage_mw(row) -> float | None:
    if row is None:
        return None
    return float(sum(row.get(c, 0) or 0 for c in DISPATCHABLE_OUTAGE))


def _scores(rows: pd.DataFrame) -> str:
    s = model.summary(rows)
    return (
        f"mean absolute error **{_money(s['mae_model'])}/MWh** for the model, "
        f"{_money(s['mae_persistence'])} for the last settled day and {_money(s['mae_mean_7d'])} for the 7-day average"
    )


def build(month: pd.Period, flat: pd.DataFrame, blocks: pd.DataFrame, hourly: pd.DataFrame, daily: pd.DataFrame, wx_used: pd.DataFrame, source: str) -> str:
    """flat: target_date, forecast, actual, persistence, mean_7d (+ made_at_utc for live)."""
    flat = flat.dropna(subset=["actual", "forecast"]).copy()
    flat["miss"] = flat["forecast"] - flat["actual"]
    worst = flat.reindex(flat["miss"].abs().sort_values(ascending=False).index).head(5)

    start, end = month.start_time.date(), month.end_time.date()
    try:
        observed = weather.observed(start, end)
    except Exception as e:  # the archive lags a few days; the note still works without it
        print(f"notes: no observed weather ({e})")
        observed = pd.DataFrame()

    lines = [
        f"# {month.strftime('%B %Y')}: biggest misses",
        "",
        f"**Source:** {source}. {len(flat)} days scored; {_scores(flat)}.",
    ]
    for block in ("onpeak", "offpeak"):
        b = blocks[blocks["block"] == block].dropna(subset=["actual", "forecast"]) if not blocks.empty else blocks
        if len(b):
            label = "On-peak (HE08-HE23)" if block == "onpeak" else "Off-peak"
            lines.append(f"{label}: {_scores(b)}.")
    lines += [
        "",
        "## The five biggest misses",
        "",
        "| Day | Forecast | Actual | Miss | Top hour | Hours at $300+ | Wind, forecast → observed (km/h) | Temp, forecast → observed (°C) | Load vs last settled day |",
        "|---|---:|---:|---:|---|---:|---|---|---:|",
    ]
    details = []
    for _, r in worst.iterrows():
        t = pd.Timestamp(r["target_date"])
        h = hourly[pd.to_datetime(hourly["date"]) == t]
        top = h.loc[h["price"].idxmax()] if len(h) else None
        spikes = int((h["price"] >= SPIKE).sum()) if len(h) else 0
        wf = wx_used.loc[t] if t in wx_used.index else None
        wo = observed.loc[t] if t in observed.index else None
        wind_f, wind_o = (wf["wind_mean"] if wf is not None else np.nan), (wo["wind_mean"] if wo is not None else np.nan)
        temp_f, temp_o = (wf["temp_mean"] if wf is not None else np.nan), (wo["temp_mean"] if wo is not None else np.nan)
        prev = t - pd.Timedelta(days=2)
        load_chg = (daily.at[t, "ail"] / daily.at[prev, "ail"] - 1) if t in daily.index and prev in daily.index else np.nan
        top_txt = f"HE{int(top['he']):02d} at {_money(top['price'])}" if top is not None else "–"
        lines.append(
            f"| {t:%a %b} {t.day} | {_money(r['forecast'])} | {_money(r['actual'])} | {_money(r['miss'])} | {top_txt} | {spikes} | "
            f"{_num(wind_f)} → {_num(wind_o)} | {_num(temp_f, '{:.1f}')} → {_num(temp_o, '{:.1f}')} | {_num(100 * load_chg, '{:+.1f}%')} |"
        )

        facts = []
        direction = "over" if r["miss"] > 0 else "under"
        facts.append(f"Forecast {direction} by {_money(abs(r['miss']))}/MWh.")
        if spikes:
            share = h.loc[h["price"] >= SPIKE, "price"].sum() / h["price"].sum()
            facts.append(f"{spikes} hour{'s' if spikes != 1 else ''} at $300 or more, {share:.0%} of the day's price total. Top hour: {top_txt}.")
        if np.isfinite(wind_f) and np.isfinite(wind_o):
            facts.append(f"Wind came in {abs(wind_o - wind_f):.0f} km/h {'above' if wind_o > wind_f else 'below'} the forecast the model used.")
        if np.isfinite(temp_f) and np.isfinite(temp_o):
            facts.append(f"Temperature was {abs(temp_o - temp_f):.1f}°C {'warmer' if temp_o > temp_f else 'colder'} than forecast.")
        if np.isfinite(load_chg):
            facts.append(f"Average load was {abs(load_chg):.1%} {'higher' if load_chg > 0 else 'lower'} than on the last settled day.")
        if "made_at_utc" in r and isinstance(r.get("made_at_utc"), str):
            known_o = _outage_mw(supply.known_at_forecast(supply.OUTAGES, t, r["made_at_utc"]))
            final_o = _outage_mw(supply.final(supply.OUTAGES, t))
            known_c = supply.known_at_forecast(supply.CAPABILITY, t, r["made_at_utc"])
            if known_o is not None and final_o is not None:
                facts.append(f"Dispatchable generation on outage: {known_o:,.0f} MW known at forecast time, {final_o:,.0f} MW in the final report.")
            if known_c is not None:
                facts.append(f"Dispatchable capability AESO expected for the day: {known_c['dispatchable_avail_mw']:,.0f} MW.")
        else:
            facts.append("Outage and capability snapshots weren't being collected yet for this day.")
        details += [f"### {t:%a %b} {t.day}: forecast {_money(r['forecast'])}, actual {_money(r['actual'])}", ""]
        details += [f"- {f}" for f in facts]
        details += ["- **My read:** _to write_", "- **What I'd change:** _to write_", ""]

    lines += ["", "## What happened", ""] + details
    lines += [
        "---",
        f"<sub>Generated {datetime.now(timezone.utc):%Y-%m-%d} by the daily job. Observed weather is Open-Meteo's ERA5 archive; "
        "forecast weather is what the model used. Spike hours use a $300/MWh threshold.</sub>",
        "",
    ]
    return "\n".join(lines)


def _live(month: pd.Period, daily: pd.DataFrame):
    flat = log.read(FORECASTS / "aeso.csv")
    blocks = log.read(FORECASTS / "aeso_blocks.csv")
    if flat.empty:
        return flat, blocks, pd.DataFrame()
    for df in (flat, blocks):
        if not df.empty:
            df["target_date"] = pd.to_datetime(df["target_date"])
    flat = flat[flat["target_date"].dt.to_period("M") == month].copy()
    flat["actual"] = flat["target_date"].map(daily["price"])
    if not blocks.empty:
        blocks = blocks[blocks["target_date"].dt.to_period("M") == month].copy()
        blocks["actual"] = [daily.at[t, b] if t in daily.index else np.nan for t, b in zip(blocks["target_date"], blocks["block"])]
    wx_used = flat.set_index("target_date")[["temp_mean", "wind_mean"]]
    return flat, blocks, wx_used


def write_due(hourly: pd.DataFrame, daily: pd.DataFrame) -> None:
    """Write last month's note if it has enough live forecasts and doesn't exist yet."""
    this_month = pd.Timestamp(datetime.now(timezone.utc).astimezone(pd.Timestamp(0, tz=AB_TZ).tz).date()).to_period("M")
    month = this_month - 1
    path = NOTES / f"{month}.md"
    if path.exists():
        return
    flat, blocks, wx_used = _live(month, daily)
    scored = flat.dropna(subset=["actual"]) if not flat.empty else flat
    if len(scored) < MIN_DAYS:
        return
    NOTES.mkdir(exist_ok=True)
    path.write_text(build(month, flat, blocks, hourly, daily, wx_used, "live forecast log"), encoding="utf-8")
    print(f"notes: wrote {path.name}")


def write_backtest_example(month: pd.Period) -> None:
    hourly = aeso.load_hourly()
    daily = aeso.daily(hourly)
    bt = pd.read_csv(RESULTS / "aeso_backtest.csv", parse_dates=["target_date"])
    bt = bt[bt["target_date"].dt.to_period("M") == month]
    flat, blocks = bt[bt["block"] == "flat"], bt[bt["block"] != "flat"]
    wx_used = weather.load_history()
    NOTES.mkdir(exist_ok=True)
    path = NOTES / f"{month}-backtest-example.md"
    path.write_text(build(month, flat, blocks, hourly, daily, wx_used, "walk-forward backtest (an example of the format, not the live record)"), encoding="utf-8")
    print(f"notes: wrote {path.name}")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("month", help="YYYY-MM")
    p.add_argument("--backtest", action="store_true", required=True, help="build from the backtest (live notes are written by the daily job)")
    write_backtest_example(pd.Period(p.parse_args().month, freq="M"))
