"""The daily job: refresh data, log new forecasts, score old ones, rebuild the README.

Runs once a day from GitHub Actions. Each step checks whether it is due, so a
repeat run (or a late one) never writes a forecast twice or after its day has
started.
"""

import os
import sys
from datetime import datetime, timedelta, timezone

import pandas as pd

from desk import aeso, log, model, notes, pjm, report, supply, weather
from desk.config import AB_TZ, ET_TZ, FORECASTS, INFO_LAG_DAYS, PJM_DECISION_HOUR

AESO_LOG = FORECASTS / "aeso.csv"
BLOCKS_LOG = FORECASTS / "aeso_blocks.csv"
PJM_LOG = FORECASTS / "pjm.csv"


def stamp(now: datetime) -> str:
    return now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def aeso_forecast(now: datetime, daily: pd.DataFrame, wx_history: pd.DataFrame) -> None:
    local = now.astimezone(pd.Timestamp(0, tz=AB_TZ).tz)
    target = pd.Timestamp(local.date()) + pd.Timedelta(days=1)
    info_through = target - pd.Timedelta(days=INFO_LAG_DAYS)
    flat_done = log.has(AESO_LOG, target_date=target.date())
    blocks_done = log.has(BLOCKS_LOG, target_date=target.date())
    if flat_done and blocks_done:
        print(f"aeso: {target.date()} already logged")
        return
    if info_through not in daily.index:
        print(f"aeso: {info_through.date()} not settled yet, skipping")
        return

    wx = weather.forecast_for(target.date())
    wx_frame = pd.DataFrame([wx], index=[target])
    X = model.features(daily, pd.concat([wx_history[wx_history.index != target], wx_frame]), pd.DatetimeIndex([target]))
    cutoff = info_through + pd.Timedelta(days=1)

    forecasts = {}
    for block, column in model.BLOCKS.items():
        X_train, y_train = model.training_set(daily, wx_history, before=cutoff, column=column)
        base = model.baselines(daily, pd.DatetimeIndex([target]), column).iloc[0]
        forecasts[block] = (float(model.fit(X_train, y_train).predict(X)[0]), base, len(y_train))

    if not flat_done:
        f, base, n = forecasts["flat"]
        log.append(
            AESO_LOG,
            {
                "made_at_utc": stamp(now),
                "target_date": target.date().isoformat(),
                "info_through": info_through.date().isoformat(),
                "forecast": round(f, 2),
                "persistence": round(float(base["persistence"]), 2),
                "mean_7d": round(float(base["mean_7d"]), 2),
                "temp_mean": round(float(wx["temp_mean"]), 2),
                "wind_mean": round(float(wx["wind_mean"]), 2),
                "train_days": n,
            },
        )
    if not blocks_done:
        for block in ("onpeak", "offpeak"):
            f, base, n = forecasts[block]
            log.append(
                BLOCKS_LOG,
                {
                    "made_at_utc": stamp(now),
                    "target_date": target.date().isoformat(),
                    "info_through": info_through.date().isoformat(),
                    "block": block,
                    "forecast": round(f, 2),
                    "persistence": round(float(base["persistence"]), 2),
                    "mean_7d": round(float(base["mean_7d"]), 2),
                    "train_days": n,
                },
            )
    print(
        f"aeso: {target.date()} forecast flat ${forecasts['flat'][0]:.2f}, "
        f"on-peak ${forecasts['onpeak'][0]:.2f}, off-peak ${forecasts['offpeak'][0]:.2f}"
    )


def pjm_decide(now: datetime) -> None:
    local = now.astimezone(pd.Timestamp(0, tz=ET_TZ).tz)
    today = local.date()
    target = today + timedelta(days=1)
    if local.hour < PJM_DECISION_HOUR:
        print(f"pjm: before {PJM_DECISION_HOUR}:00 ET, not deciding yet")
        return
    if log.has(PJM_LOG, target_date=target):
        print(f"pjm: {target} already decided")
        return
    spreads = pjm.fetch_spreads(today, verified=False)
    decisions = pjm.decide(spreads)
    for area, d in decisions.iterrows():
        log.append(
            PJM_LOG,
            {
                "made_at_utc": stamp(now),
                "target_date": target.isoformat(),
                "area": area,
                "hours_seen": int(d["hours_seen"]),
                "congested_hours": int(d["congested_hours"]),
                "take": bool(d["take"]),
            },
        )
        print(f"pjm: {area} {int(d['congested_hours'])}/{int(d['hours_seen'])} congested -> {'take' if d['take'] else 'pass'}")


def pjm_score(now: datetime) -> pd.DataFrame:
    """Fill in verified spreads for every taken day that has finished."""
    decisions = log.read(PJM_LOG)
    if decisions.empty:
        return decisions
    today = now.astimezone(pd.Timestamp(0, tz=ET_TZ).tz).date()
    cached = pjm.load_spreads()
    have = set(cached.index.date) if not cached.empty else set()
    for day in sorted(set(pd.to_datetime(decisions.loc[decisions["take"], "target_date"]).dt.date)):
        if day >= today or day in have:
            continue
        try:
            spreads = pjm.fetch_spreads(day, verified=True)
        except Exception as e:  # verified prices can lag a couple of days
            print(f"pjm: verified prices for {day} not available yet ({e})")
            continue
        if len(spreads) >= 23:
            pjm.save_spreads(spreads)
    return decisions


def due(now: datetime) -> list[str]:
    """What a run now would still log. Empty means an earlier run already did it."""
    target = (now.astimezone(pd.Timestamp(0, tz=AB_TZ).tz) + timedelta(days=1)).date()
    todo = []
    if not (log.has(AESO_LOG, target_date=target) and log.has(BLOCKS_LOG, target_date=target)):
        todo.append(f"aeso forecast for {target}")
    et = now.astimezone(pd.Timestamp(0, tz=ET_TZ).tz)
    pjm_target = et.date() + timedelta(days=1)
    if pjm.enabled() and et.hour >= PJM_DECISION_HOUR and not log.has(PJM_LOG, target_date=pjm_target):
        todo.append(f"pjm decision for {pjm_target}")
    return todo


def report_due() -> None:
    """For the workflow: the backup runs only go ahead if something is still due."""
    todo = due(datetime.now(timezone.utc))
    print("still due: " + ", ".join(todo) if todo else "nothing due: tomorrow's forecasts are already logged")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as f:
            f.write(f"due={'true' if todo else 'false'}\n")


def main() -> int:
    now = datetime.now(timezone.utc)
    today_ab = now.astimezone(pd.Timestamp(0, tz=AB_TZ).tz).date()

    hourly = aeso.update_hourly(today_ab)
    daily = aeso.daily(hourly)
    wx_history = weather.update_history(today_ab)
    print(f"aeso: settled through {daily.index.max().date()}, weather through {wx_history.index.max().date()}")

    supply.snapshot(now, today_ab)
    aeso_forecast(now, daily, wx_history)

    if pjm.enabled():
        pjm_decide(now)
        pjm_score(now)
    else:
        print("pjm: PJM_API_KEY not set, skipping")

    report.build(daily)
    notes.write_due(hourly, daily)
    return 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--due"]:
        report_due()
        sys.exit(0)
    sys.exit(main())
