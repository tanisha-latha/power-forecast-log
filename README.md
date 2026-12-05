# Power forecast log

A public, timestamped record of next-day power market calls, scored against what actually happened.

Every day a GitHub Action writes tomorrow's forecast to a log before tomorrow starts, then scores it once the prices settle. The log is append-only and every row is a git commit, so the timestamps can't be backfilled and a bad day can't be quietly deleted. A backtest shows what a method would have done. This shows what it did.

Two markets:

- **Alberta (AESO):** a forecast of tomorrow's average pool price, compared with two naive forecasts that need no model at all.
- **PJM:** a paper trade on the congestion rule from my [pjm-flowgate-binding](https://github.com/tanisha-latha/pjm-flowgate-binding) study: if an area was congested for six or more hours today, take tomorrow's spread.

## The record

<!-- record:start -->
<sub>Updated automatically 2026-12-05 23:55 UTC.</sub>

### Alberta pool price (AESO)

The live log hasn't started yet. The first forecast is written on the next scheduled run.

**Walk-forward backtest**, January 2025 to December 2026 (703 days). Retrained at the start of each month on data it could have had then, using weather forecasts made two days ahead. This is a backtest, not the live record.

| Error, $/MWh | Model | Last settled day | 7-day average |
|---|---:|---:|---:|
| Mean absolute | **23.22** | 35.33 | 29.65 |
| Median absolute | **12.66** | 15.41 | 17.62 |

- **22%** lower mean error than the better of the two naive forecasts.
- Called the direction of the move from the last settled day right **80%** of the time.

![Backtest: rolling 30-day mean absolute error](results/aeso_backtest_error.svg)

### PJM congestion persistence

Not live yet: this part needs a PJM Data Miner API key. The rule comes from [pjm-flowgate-binding](https://github.com/tanisha-latha/pjm-flowgate-binding): if an area was congested for 6+ hours today, take tomorrow's real-time congestion spread.

<!-- record:end -->

## How it works

### Alberta: next-day average pool price

**What's forecast.** The flat (24-hour) average pool price for tomorrow, in $/MWh.

**When.** The forecast is written on the morning of the day before, using only prices that have settled by then: through the day before yesterday. That's the information a trader has when the next-day market opens. The job runs at 06:41 MST, with a backup run in the evening, and never writes a forecast for a day that has already started.

**What the model sees.**

| Input | Why |
|---|---|
| Last settled day's flat and on-peak average | Prices are sticky day to day |
| 7-day and 30-day averages, same weekday last week | Level and weekly shape |
| Last settled day's Alberta internal load | Demand level |
| Day of week, month | Weekends and seasons |
| Forecast temperature, Calgary and Edmonton | Heating and cooling load |
| Forecast 100 m wind speed at Pincher Creek, Lethbridge and Forty Mile | Wind is the biggest swing factor in Alberta prices |

The model is a gradient-boosted tree ensemble with an absolute-error loss, so one $900 hour can't drag the whole fit around. It retrains every day on everything up to the forecast's information cutoff.

**What it's measured against.** A forecast is only worth something if it beats the obvious answers, so every forecast is scored next to two that need no model:

- **Last settled day:** tomorrow looks like the day before yesterday.
- **7-day average:** tomorrow looks like the last week.

**No P&L for Alberta, on purpose.** There's no free public forward price for Alberta, and marking a paper trade against the last settled day would credit the model for mean reversion the market already prices. So Alberta is scored on forecast error only.

### PJM: congestion persistence

**The rule**, fixed in advance and taken unchanged from the study: in Baltimore (BGE over PECO), Richmond (Dominion over SOUTH) and Chicago (Western Hub over ComEd), an hour is congested when the real-time congestion spread is above $10/MWh. If an area has six or more congested hours today, take tomorrow's spread: 1 MW, every hour, no costs.

**When.** The decision is written after 8 p.m. ET from PJM's unverified hourly prices, counting only hours that have printed. Missing the last few hours can only make the rule fire less often, never more. Trades are scored on PJM's verified real-time prices once they're published.

### Keeping it honest

- Forecast logs in [`forecasts/`](forecasts) are append-only. The daily job fails if any existing line is changed or removed.
- Every rule lives in [`desk/config.py`](desk/config.py). Changing one shows up in git history.
- The backtest uses **weather forecasts made two days ahead** (Open-Meteo's archive of past model runs), not the weather that actually happened. Training on actual weather would make the backtest look better than anything that could run live.
- Tests in [`tests/`](tests) check the timing rules directly: a forecast's inputs can't change when later prices do.

## Data

| Data | Source | Key needed |
|---|---|---|
| Alberta hourly pool price and internal load | [AESO historical pool price report](http://ets.aeso.ca) | No |
| Temperature and wind forecasts, past and current | [Open-Meteo](https://open-meteo.com) | No |
| PJM hourly real-time LMPs, unverified and verified | [PJM Data Miner 2](https://dataminer2.pjm.com) via [gridstatus](https://github.com/gridstatus/gridstatus) | Yes, free |

## Limits

- **Alberta is scored on error, not money.** See above.
- **Wind forecasts only go back to early 2024**, so the model has less than three years of history with its most important input.
- **Live weather inputs are fresher than the backtest's.** Live runs use the current forecast, about a day ahead; the backtest uses forecasts made two days ahead. If anything, that should make live results slightly better than the backtest.
- **PJM trades ignore costs** and assume you could receive the real-time spread, as the original study did.
- **Daily averages hide the hours that matter.** A good daily forecast can still miss a four-hour evening spike.

## Running it

```bash
pip install -r requirements.txt
python backtest.py      # walk-forward backtest -> results/aeso_backtest.csv
python run_daily.py     # what the daily job runs
pytest -q
```

Set `PJM_API_KEY` to turn on the PJM side.
