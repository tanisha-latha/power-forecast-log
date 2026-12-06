"""Walk-forward backtest of the AESO model. Writes results/aeso_backtest.csv.

    python backtest.py              # fetch the latest data first
    python backtest.py --no-fetch   # use the data already in data/
"""

import argparse
from datetime import datetime, timezone

import pandas as pd

from desk import aeso, model, weather
from desk.config import AB_TZ, BACKTEST_START, RESULTS


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--no-fetch", action="store_true", help="don't download new prices or weather first")
    args = p.parse_args()
    if args.no_fetch:
        daily, wx = aeso.daily(aeso.load_hourly()), weather.load_history()
    else:
        today = datetime.now(timezone.utc).astimezone(pd.Timestamp(0, tz=AB_TZ).tz).date()
        daily, wx = aeso.daily(aeso.update_hourly(today)), weather.update_history(today)
    bt = model.walk_forward(daily, wx, BACKTEST_START)
    RESULTS.mkdir(exist_ok=True)
    bt.round(2).to_csv(RESULTS / "aeso_backtest.csv", index=False)
    for block in model.BLOCKS:
        print(f"--- {block}")
        for k, v in model.summary(bt[bt["block"] == block]).items():
            print(f"{k:>18}: {v:,.3f}" if isinstance(v, float) else f"{k:>18}: {v}")


if __name__ == "__main__":
    main()
