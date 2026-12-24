# Power forecast log

A public, timestamped record of next-day power market calls, scored against what actually happened.

Every day a GitHub Action writes tomorrow's forecast to a log before tomorrow starts, then scores it once the prices settle. The log is append-only and every row is a git commit, so the timestamps can't be backfilled and a bad day can't be quietly deleted. A backtest shows what a method would have done. This shows what it did.

Two markets:

- **Alberta (AESO):** forecasts of tomorrow's average pool price, for the whole day and for the on-peak and off-peak blocks, compared with two naive forecasts that need no model at all.
- **PJM:** a paper trade on the congestion rule from my [pjm-flowgate-binding](https://github.com/tanisha-latha/pjm-flowgate-binding) study: if an area was congested for six or more hours today, take tomorrow's spread.

## The record

<!-- record:start -->
<sub>Updated automatically 2026-12-24 08:49 UTC.</sub>

### Alberta pool price (AESO)

Live since **December 6, 2026**: 20 forecasts logged, 18 scored.

| Error, $/MWh | Model | Last settled day | 7-day average |
|---|---:|---:|---:|
| Mean absolute | **6.46** | 12.10 | 15.20 |
| Median absolute | **5.92** | 6.11 | 11.59 |

- **47%** lower mean error than the better of the two naive forecasts.
- Called the direction of the move from the last settled day right **78%** of the time.

| Mean absolute error, $/MWh | Model | Last settled day | 7-day average | Better than best naive by |
|---|---:|---:|---:|---:|
| Flat (24 hours) | **6.46** | 12.10 | 15.20 | 47% |
| On-peak (HE08-HE23) | **5.84** | 9.09 | 16.30 | 36% |
| Off-peak | **7.41** | 9.05 | 8.20 | 10% |

| Day | Flat forecast | On-peak | Off-peak | Last settled day (flat) | Actual (flat) | Error |
|---|---:|---:|---:|---:|---:|---:|
| Fri Dec 25 | $22.11 | $23.74 | $15.45 | $28.92 | pending |  |
| Thu Dec 24 | $16.10 | $23.47 | $11.51 | $32.80 | pending |  |
| Wed Dec 23 | $27.62 | $26.40 | $25.63 | $22.73 | $28.92 | -1.30 |
| Tue Dec 22 | $40.28 | $40.58 | $35.99 | $44.27 | $32.80 | +7.48 |
| Mon Dec 21 | $32.42 | $25.15 | $26.38 | $35.12 | $22.73 | +9.69 |
| Sun Dec 20 | $33.88 | $41.09 | $22.57 | $15.18 | $44.27 | -10.39 |
| Sat Dec 19 | $32.47 | $33.89 | $27.36 | $19.10 | $35.12 | -2.65 |

![Live forecasts against actual prices](results/aeso_live.svg)

**Walk-forward backtest**, January 2025 to December 2026 (703 days). Retrained at the start of each month on data it could have had then, using weather forecasts made two days ahead. This is a backtest, not the live record.

| Error, $/MWh | Model | Last settled day | 7-day average |
|---|---:|---:|---:|
| Mean absolute | **23.25** | 35.33 | 29.65 |
| Median absolute | **12.36** | 15.41 | 17.62 |

- **22%** lower mean error than the better of the two naive forecasts.
- Called the direction of the move from the last settled day right **78%** of the time.

| Mean absolute error, $/MWh | Model | Last settled day | 7-day average | Better than best naive by |
|---|---:|---:|---:|---:|
| Flat (24 hours) | **23.25** | 35.33 | 29.65 | 22% |
| On-peak (HE08-HE23) | **30.40** | 46.94 | 39.52 | 23% |
| Off-peak | **12.23** | 17.84 | 15.54 | 21% |

![Backtest: rolling 30-day mean absolute error](results/aeso_backtest_error.svg)

### Supply and outage snapshots

Daily snapshots of AESO's outage and available capability reports since **December 6, 2026** (19 days). They join the model once there are about six months of them; until then they feed the monthly notes.

### Monthly notes on the biggest misses

The first live note is written after the first full month.

Format example from the backtest: [2026-11-backtest-example](notes/2026-11-backtest-example.md).

### PJM congestion persistence

Not live yet: this part needs a PJM Data Miner API key. The rule comes from [pjm-flowgate-binding](https://github.com/tanisha-latha/pjm-flowgate-binding): if an area was congested for 6+ hours today, take tomorrow's real-time congestion spread.

<!-- record:end -->

## How it works

### Alberta: next-day average pool price

**What's forecast.** Tomorrow's average pool price in $/MWh, three ways: flat (all 24 hours), on-peak (hour ending 8 through 23) and off-peak (the other 8 hours). Blocks are what actually trade, and they behave differently: on-peak is where the spikes are. Each gets its own model and its own naive baselines.

**When.** The job runs once a day, at 19:17 MST, and writes the forecast for tomorrow. GitHub sometimes starts scheduled jobs late or skips them, so two backup runs at 20:47 and 22:17 MST log the forecast only if it isn't logged yet. Each forecast's `made_at_utc` shows exactly when it was made. It uses only prices settled through yesterday: the same information a trader had when the next-day market opened that morning. It never writes a forecast for a day that has already started.

**What the model sees.**

| Input | Why |
|---|---|
| Last settled day's flat, on-peak and off-peak averages | Prices are sticky day to day |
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

### Supply and outages

AESO publishes a daily generation outage report and a 7-day available capability report, but only as they stand right now. There's no public history of what was known on a given day, and training on today's after-the-fact numbers would let the model see forced outages nobody knew about at forecast time. So every run saves a dated snapshot of both into [`data/`](data). They join the model once there are about six months of snapshots to train and backtest on what was actually known each day. Until then they feed the monthly notes.

### Monthly notes on the biggest misses

After each month, the job writes a note in [`notes/`](notes) with the month's scores and its five biggest misses. For each miss it lays out the facts that usually explain one: how far the weather forecast was off, whether a few hours spiked, how load moved, and which outages were known going in versus the final report. The interpretation is left blank on purpose, to be written by hand. [Here's the format](notes/2026-11-backtest-example.md), built from the backtest for November 2026. Its two biggest misses were evening spikes on days the weather forecast got right, which is the gap the outage snapshots are meant to close.

### PJM: congestion persistence

**The rule**, fixed in advance and taken unchanged from the study: in Baltimore (BGE over PECO), Richmond (Dominion over SOUTH) and Chicago (Western Hub over ComEd), an hour is congested when the real-time congestion spread is above $10/MWh. If an area has six or more congested hours today, take tomorrow's spread: 1 MW, every hour, no costs.

**When.** The decision is written after 8 p.m. ET from PJM's unverified hourly prices, counting only hours that have printed. Missing the last few hours can only make the rule fire less often, never more. Trades are scored on PJM's verified real-time prices once they're published.

### Keeping it honest

- Forecast logs in [`forecasts/`](forecasts) are append-only. The daily job fails if any existing line is changed or removed.
- Every rule lives in [`desk/config.py`](desk/config.py). Changing one shows up in git history.
- The backtest uses **weather forecasts made two days ahead** (Open-Meteo's archive of past model runs), not the weather that actually happened. Training on actual weather would make the backtest look better than anything that could run live.
- Tests in [`tests/`](tests) check the timing rules directly: a forecast's inputs can't change when later prices do.

## Changes

Changes to the model or rules, by date. Forecasts logged before a change were made by the earlier version.

- **2026-12-06:** added two backup runs later in the evening, after GitHub started one night's run 8 hours late (at 03:20 MST, so it forecast Dec 7 and Dec 6's on-peak and off-peak forecasts were never made). The backups only log forecasts that are still missing.
- **2026-12-06:** added on-peak and off-peak forecasts (logged in [`forecasts/aeso_blocks.csv`](forecasts/aeso_blocks.csv)) and the last settled day's off-peak average as an input. Started saving AESO outage and capability snapshots and writing monthly notes.
- **2026-12-05:** first live forecast.

## Data

| Data | Source | Key needed |
|---|---|---|
| Alberta hourly pool price and internal load | [AESO historical pool price report](http://ets.aeso.ca) | No |
| Generation outages and available capability, daily snapshots | AESO daily outage and 7-day available capability reports | No |
| Temperature and wind forecasts, past and current; observed weather for the notes | [Open-Meteo](https://open-meteo.com) | No |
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
python -m desk.compare  # backtest the code as it is now against main, on the same data
python run_daily.py     # what the daily job runs
pytest -q
```

To test a model change with Claude Code, ask it to test the change. The steps it follows are in
[`.claude/skills/test-model-change/SKILL.md`](.claude/skills/test-model-change/SKILL.md).

Set `PJM_API_KEY` to turn on the PJM side.
