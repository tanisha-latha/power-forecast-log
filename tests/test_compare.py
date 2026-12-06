"""Scoring a model change against the version before it."""

import pandas as pd

from desk import compare


def _backtest(errors_by_month: dict, extra_day: bool = False) -> pd.DataFrame:
    """Every block misses by the given amount each month; actual is always 100."""
    rows = []
    for month, err in errors_by_month.items():
        for t in pd.date_range(f"{month}-01", periods=10, freq="D"):
            for block in ("flat", "onpeak", "offpeak"):
                rows.append({"target_date": t, "block": block, "actual": 100.0, "forecast": 100.0 + err, "persistence": 120.0, "mean_7d": 115.0})
    if extra_day:
        rows.append({"target_date": pd.Timestamp("2027-01-01"), "block": "flat", "actual": 100.0, "forecast": 0.0, "persistence": 120.0, "mean_7d": 115.0})
    return pd.DataFrame(rows)


def test_compare_scores_only_days_both_versions_forecast():
    before = _backtest({"2026-01": 10, "2026-02": 10, "2026-03": 10})
    after = _backtest({"2026-01": 5, "2026-02": 5, "2026-03": 5}, extra_day=True)
    t = compare.compare(before, after)
    assert t.loc["flat", "days"] == 30
    assert t.loc["flat", "mae_before"] == 10 and t.loc["flat", "mae_after"] == 5
    assert t.loc["flat", "months_better"] == 3
    assert round(t.loc["flat", "skill_after"], 4) == round(1 - 5 / 15, 4)
    assert compare.verdict(t).startswith("keep")


def test_one_good_month_is_not_enough():
    before = _backtest({"2026-01": 10, "2026-02": 10, "2026-03": 10})
    after = _backtest({"2026-01": 0, "2026-02": 11, "2026-03": 11})
    assert compare.verdict(compare.compare(before, after)).startswith("unclear")


def test_no_change_and_worse():
    before = _backtest({"2026-01": 10, "2026-02": 10})
    assert compare.verdict(compare.compare(before, before)).startswith("no difference")
    assert compare.verdict(compare.compare(before, _backtest({"2026-01": 12, "2026-02": 12}))).startswith("drop")
