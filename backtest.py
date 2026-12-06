"""Walk-forward backtest of the AESO model. Writes results/aeso_backtest.csv.

    python backtest.py
"""

from datetime import datetime, timezone

import pandas as pd

from desk import aeso, model, weather
from desk.config import AB_TZ, BACKTEST_START, RESULTS


def main() -> None:
    today = datetime.now(timezone.utc).astimezone(pd.Timestamp(0, tz=AB_TZ).tz).date()
    daily = aeso.daily(aeso.update_hourly(today))
    wx = weather.update_history(today)
    bt = model.walk_forward(daily, wx, BACKTEST_START)
    RESULTS.mkdir(exist_ok=True)
    bt.round(2).to_csv(RESULTS / "aeso_backtest.csv", index=False)
    for block in model.BLOCKS:
        print(f"--- {block}")
        for k, v in model.summary(bt[bt["block"] == block]).items():
            print(f"{k:>18}: {v:,.3f}" if isinstance(v, float) else f"{k:>18}: {v}")


if __name__ == "__main__":
    main()
