"""Append-only forecast logs.

A row is written once, before its target day starts, and never edited. Scores
are computed from these rows into results/, which is rebuilt on every run.
"""

import csv
from pathlib import Path

import pandas as pd


def read(path: Path) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame()
    return pd.read_csv(path)


def has(path: Path, **key) -> bool:
    df = read(path)
    if df.empty:
        return False
    mask = pd.Series(True, index=df.index)
    for k, v in key.items():
        mask &= df[k].astype(str) == str(v)
    return bool(mask.any())


def append(path: Path, row: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists()
    if not new:
        with open(path, newline="", encoding="utf-8") as f:
            header = next(csv.reader(f))
        if list(row) != header:
            raise ValueError(f"{path.name}: columns {list(row)} don't match {header}")
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(row))
        if new:
            w.writeheader()
        w.writerow(row)
