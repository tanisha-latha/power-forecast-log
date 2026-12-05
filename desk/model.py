"""Next-day Alberta pool price model.

Target: the flat (24-hour) average pool price for day T.
Information: settled prices through T-2, the calendar, and the 2-day-ahead
weather forecast for T.
"""

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

from .config import INFO_LAG_DAYS

FEATURES = [
    "p_last",  # flat average on T-2, the last settled day
    "p_last_onpeak",  # on-peak average on T-2
    "p_7",  # mean flat average over the 7 days ending T-2
    "p_30",  # same over 30 days
    "p_week_ago",  # flat average on T-7, same weekday last week
    "ail_last",  # average Alberta internal load on T-2
    "dow",
    "month",
    "temp_mean",
    "temp_min",
    "wind_mean",
]


def features(daily: pd.DataFrame, weather: pd.DataFrame, targets: pd.DatetimeIndex) -> pd.DataFrame:
    """One row per target day, built only from information available on the morning of T-1."""
    d = daily.reindex(pd.date_range(daily.index.min(), targets.max(), freq="D"))
    lag = INFO_LAG_DAYS
    price = d["price"]
    f = pd.DataFrame(index=d.index)
    f["p_last"] = price.shift(lag)
    f["p_last_onpeak"] = d["onpeak"].shift(lag)
    f["p_7"] = price.rolling(7, min_periods=5).mean().shift(lag)
    f["p_30"] = price.rolling(30, min_periods=20).mean().shift(lag)
    f["p_week_ago"] = price.shift(7)
    f["ail_last"] = d["ail"].shift(lag)
    f["dow"] = f.index.dayofweek
    f["month"] = f.index.month
    f = f.join(weather.reindex(f.index))
    return f.reindex(index=targets, columns=FEATURES)


def fit(X: pd.DataFrame, y: pd.Series) -> HistGradientBoostingRegressor:
    # Absolute-error loss: price spikes shouldn't drag the whole fit around.
    model = HistGradientBoostingRegressor(
        loss="absolute_error",
        learning_rate=0.05,
        max_iter=300,
        max_leaf_nodes=15,
        min_samples_leaf=20,
        categorical_features=[FEATURES.index("dow"), FEATURES.index("month")],
        random_state=0,
    )
    return model.fit(X, y)


def training_set(daily: pd.DataFrame, weather: pd.DataFrame, before: pd.Timestamp):
    """All targets strictly before `before` with a known actual and enough history."""
    targets = daily.index[daily.index < before]
    X = features(daily, weather, targets)
    ok = X[["p_last", "p_7", "p_30", "p_week_ago"]].notna().all(axis=1)
    return X[ok], daily.loc[X.index[ok], "price"]


def walk_forward(daily: pd.DataFrame, weather: pd.DataFrame, start: str) -> pd.DataFrame:
    """Retrain at the start of each month, forecast every day in it."""
    rows = []
    months = pd.date_range(pd.Timestamp(start), daily.index.max(), freq="MS")
    for m in months:
        X_train, y_train = training_set(daily, weather, before=m - pd.Timedelta(days=INFO_LAG_DAYS - 1))
        model = fit(X_train, y_train)
        days = daily.index[(daily.index >= m) & (daily.index < m + pd.offsets.MonthBegin(1))]
        if len(days) == 0:
            continue
        X = features(daily, weather, days)
        pred = model.predict(X)
        for t, p in zip(days, pred):
            x = X.loc[t]
            actual = daily.loc[t, "price"]
            rows.append(
                {
                    "target_date": t.date(),
                    "actual": actual,
                    "forecast": p,
                    "persistence": x["p_last"],
                    "mean_7d": x["p_7"],
                    "trained_through": (m - pd.Timedelta(days=INFO_LAG_DAYS)).date(),
                }
            )
    return pd.DataFrame(rows)


def summary(scored: pd.DataFrame) -> dict:
    """Headline accuracy numbers for a scored set of forecasts."""
    s = scored.dropna(subset=["actual", "forecast", "persistence", "mean_7d"])
    if s.empty:
        return {}
    abs_err = {c: (s[c] - s["actual"]).abs() for c in ("forecast", "persistence", "mean_7d")}
    moved = np.sign(s["actual"] - s["persistence"])
    called = np.sign(s["forecast"] - s["persistence"])
    best_naive = min(abs_err["persistence"].mean(), abs_err["mean_7d"].mean())
    return {
        "days": len(s),
        "mae_model": float(abs_err["forecast"].mean()),
        "mae_persistence": float(abs_err["persistence"].mean()),
        "mae_mean_7d": float(abs_err["mean_7d"].mean()),
        "median_model": float(abs_err["forecast"].median()),
        "median_persistence": float(abs_err["persistence"].median()),
        "median_mean_7d": float(abs_err["mean_7d"].median()),
        "skill": float(1 - abs_err["forecast"].mean() / best_naive),
        "direction_hit": float((moved == called)[moved != 0].mean()),
    }
