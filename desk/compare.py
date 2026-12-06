"""Test a model change: the code as it is now against another version, on the same data.

Runs the walk-forward backtest twice, once with the code at --base (main by
default) and once with the code in this folder, uncommitted edits included. Both
runs read the same copy of data/, so the only difference is the code. Nothing in
data/, results/ or forecasts/ is changed.

    python -m desk.compare               # this folder vs main
    python -m desk.compare --base HEAD~1
"""

import argparse
import shutil
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

import pandas as pd

from .config import ROOT

# Runs inside each version of the code, so it only uses functions every version has.
_RUN = (
    "import sys; from desk import aeso, model, weather; from desk.config import BACKTEST_START; "
    "model.walk_forward(aeso.daily(aeso.load_hourly()), weather.load_history(), BACKTEST_START)"
    ".to_csv(sys.argv[1], index=False)"
)
LABELS = {"flat": "Full day", "onpeak": "On-peak (HE08-HE23)", "offpeak": "Off-peak"}
WORSE_BLOCK = 0.02  # on-peak or off-peak getting this much worse makes the result unclear


def _git(*args) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, text=True).stdout.strip()


@contextmanager
def _base_tree(ref: str):
    """A temporary checkout of `ref`, given a copy of this folder's data/."""
    tmp = Path(tempfile.mkdtemp(prefix="model-base-"))
    tree = tmp / "base"
    _git("worktree", "add", "--detach", str(tree), ref)
    try:
        shutil.copytree(ROOT / "data", tree / "data", dirs_exist_ok=True)
        yield tree
    finally:
        _git("worktree", "remove", "--force", str(tree))
        shutil.rmtree(tmp, ignore_errors=True)


def _backtest(tree: Path, out: Path, which: str) -> pd.DataFrame:
    if subprocess.run([sys.executable, "-c", _RUN, str(out)], cwd=tree).returncode != 0:
        sys.exit(f"\nthe backtest with the {which} code failed: its error is just above")
    return pd.read_csv(out, parse_dates=["target_date"])


def compare(before: pd.DataFrame, after: pd.DataFrame) -> pd.DataFrame:
    """One row per block, scored on the days both versions forecast."""
    key = ["target_date", "block"]
    both = before.merge(after[key + ["forecast"]], on=key, suffixes=("_before", "_after"))
    both = both.dropna(subset=["actual", "forecast_before", "forecast_after", "persistence", "mean_7d"])
    rows = {}
    for block, g in both.groupby("block", sort=False):
        err_b = (g["forecast_before"] - g["actual"]).abs()
        err_a = (g["forecast_after"] - g["actual"]).abs()
        by_month = pd.DataFrame({"b": err_b, "a": err_a}).groupby(pd.to_datetime(g["target_date"]).dt.to_period("M")).mean()
        best_naive = min((g["persistence"] - g["actual"]).abs().mean(), (g["mean_7d"] - g["actual"]).abs().mean())
        rows[block] = {
            "days": len(g),
            "first": pd.Timestamp(g["target_date"].min()).date(),
            "last": pd.Timestamp(g["target_date"].max()).date(),
            "mae_before": err_b.mean(),
            "mae_after": err_a.mean(),
            "change_pct": err_a.mean() / err_b.mean() - 1,
            "months_better": int((by_month["a"] < by_month["b"]).sum()),
            "months": len(by_month),
            "skill_before": 1 - err_b.mean() / best_naive,
            "skill_after": 1 - err_a.mean() / best_naive,
            "moved": float((g["forecast_after"] - g["forecast_before"]).abs().max()),
        }
    return pd.DataFrame.from_dict(rows, orient="index")


def verdict(table: pd.DataFrame) -> str:
    if (table["moved"] < 1e-6).all():
        return "no difference: the change didn't move a single forecast."
    flat = table.loc["flat"]
    if flat["mae_after"] >= flat["mae_before"]:
        return "drop: the full-day error didn't go down."
    worse = [LABELS[b].split(" (")[0].lower() for b in table.index if b != "flat" and table.loc[b, "change_pct"] > WORSE_BLOCK]
    if worse:
        return f"unclear: the full-day error went down, but {' and '.join(worse)} got more than {WORSE_BLOCK:.0%} worse."
    k, n = int(flat["months_better"]), int(flat["months"])
    if k <= n / 2:
        return f"unclear: the full-day error went down, but only in {k} of {n} months, so it may be a few lucky days."
    return f"keep: the full-day error went down, in {k} of {n} months, and neither on-peak nor off-peak got more than {WORSE_BLOCK:.0%} worse."


def report(table: pd.DataFrame) -> str:
    flat = table.loc["flat"]
    lines = [
        f"{int(flat['days'])} days, {flat['first']} to {flat['last']}. Error is the average miss in $/MWh.",
        "",
        "| Block | Error before | Error after | Change | Better in | Beats the best naive guess by |",
        "|---|---:|---:|---:|---|---|",
    ]
    for b, r in table.iterrows():
        lines.append(
            f"| {LABELS.get(b, b)} | {r['mae_before']:.2f} | {r['mae_after']:.2f} | {r['change_pct']:+.1%} | "
            f"{int(r['months_better'])} of {int(r['months'])} months | {r['skill_before']:.0%} before, {r['skill_after']:.0%} after |"
        )
    return "\n".join(lines + ["", f"Verdict: {verdict(table)}"])


def main() -> None:
    p = argparse.ArgumentParser(description="Backtest the code as it is now against another version, on the same data.")
    p.add_argument("--base", default="main", help="git branch or commit to compare against (default: main)")
    base = p.parse_args().base
    print(f"comparing this folder against {base} ({_git('rev-parse', '--short', base)}) on the same data", flush=True)
    with tempfile.TemporaryDirectory() as out:
        with _base_tree(base) as tree:
            print("backtest with the old code...", flush=True)
            before = _backtest(tree, Path(out) / "before.csv", "old")
        print("backtest with the new code...", flush=True)
        after = _backtest(ROOT, Path(out) / "after.csv", "new")
    print()
    print(report(compare(before, after)))


if __name__ == "__main__":
    main()
