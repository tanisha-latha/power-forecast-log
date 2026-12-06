---
name: test-model-change
description: Test a change to the Alberta price model before keeping it. Backtests the new code against main on the same data and says whether the change helped. Use when the user has changed, or wants to change, the model's inputs or settings (desk/model.py, desk/weather.py, desk/config.py) and asks to test it, backtest it, or whether it helps.
---

# Test a model change

The question this answers: does the change make the forecasts better, or did it just get lucky? It
runs the walk-forward backtest twice on the same data, once with the code on `main` and once with the
code in the folder now, and compares the errors.

The user is learning Python with this project. If they want to make the change themselves, explain
which lines to change and why, let them type it, then review their diff. Don't write it for them
unless they ask.

## 1. See what changed

Run `git status` and `git diff`. If nothing has changed yet, ask what they want to try. If the change
isn't to the model (the README, the daily job, tests), this skill doesn't apply.

## 2. Check the change only uses what was known at forecast time

This matters more than the score. A forecast for day T is made on the evening of T-1, so it can only
use:

- prices and load settled through T-2: anything built from `daily` needs `.shift(INFO_LAG_DAYS)` or more
- the weather *forecast* for T from `data/weather_daily.csv` (Open-Meteo's 2-day-ahead runs), never
  observed weather
- calendar facts known in advance: day of week, month, holidays

Not yet: AESO outage and capability snapshots. There isn't enough history to backtest them fairly.

If the change uses anything else, stop and explain why it would make the backtest look better than
the live forecasts can ever be.

## 3. Work on a branch

If the current branch is `main`, run `git switch -c try/<short-name>`, which carries uncommitted
edits over. The nightly job commits to `main`, so experiments stay off it.

## 4. Run the tests

`python -m pytest -q`. If Python can't import pandas or scikit-learn, ask before setting up a
`.venv` and installing `requirements.txt`, then use that Python for everything below. If a new input
needs a new column in the test data, update `_daily()` in `tests/test_rules.py`.

## 5. Get any new data first

If the change needs data that isn't in `data/` yet (a new weather variable, for example), stop and
tell the user. Rebuilding the weather history downloads four years of forecasts from Open-Meteo and
takes several minutes. Only do it with their OK.

## 6. Compare

```
python -m desk.compare
```

It takes a few minutes. `--base <branch or commit>` compares against something other than `main`.
It doesn't touch `data/`, `results/` or `forecasts/`.

## 7. Explain the result

Show the table and the verdict, then say in plain words what happened:

- **keep:** the full-day error went down in more than half the months, and neither on-peak nor
  off-peak got more than 2% worse.
- **unclear:** it helped overall but only in a few months, or it hurt another block. A few big days
  can swing the average, so this usually means luck. Say which.
- **drop:** the full-day error didn't go down. That's a normal result and still worth knowing.
- **no difference:** no forecast moved. Usually the new input isn't in `FEATURES`, or it's empty.

The verdict is a starting point, not a rule. If the user has a market reason to expect the change to
help only in certain months (winter evenings, say), look at those months too.

## 8. If they keep it

Ask before each step that commits or pushes.

1. Commit on the branch. Lowercase message, the user's own name, and no `Co-Authored-By` line or any
   other mention of Claude.
2. Bring the branch up to date: `git switch main && git pull --ff-only && git switch - && git rebase main`.
3. Refresh the published backtest from the data now in the repo, without downloading anything:
   `python backtest.py --no-fetch`.
4. Add a line at the top of `## Changes` in `README.md`, using the numbers from the comparison, in
   this form:
   `- **YYYY-MM-DD:** added <what> as an input. Backtest full-day error $A → $B/MWh, better in K of N months.`
5. Commit `results/aeso_backtest.csv` and `README.md` together, then
   `git switch main && git merge --ff-only try/<short-name>` and delete the branch.
6. Push only when the user says to. The nightly job rebuilds the rest of the README and the charts.

Forecasts already in `forecasts/` stay as they were made. The change only affects forecasts from the
next nightly run on.

## 9. If they don't keep it

Say so plainly. Ask before deleting the branch (`git switch main && git branch -D try/<short-name>`),
because that throws the edits away.

## Never

- Run `run_daily.py` here. It writes to the forecast logs, which only the nightly job should do.
- Edit anything in `forecasts/`.
