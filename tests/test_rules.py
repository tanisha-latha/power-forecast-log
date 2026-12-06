"""The rules the track record depends on: timing, scoring and the append-only log."""

from datetime import datetime, timezone

import numpy as np
import pandas as pd
import pytest

from desk import aeso, log, model, pjm, supply
from desk.config import INFO_LAG_DAYS, PJM_THRESHOLD

REPORT = '''Pool Price

""

Date (HE),Price ($),30Ravg ($),AIL Demand (MW)
"11/01/2026 01","43.81","28.95","10,658.0"
"11/01/2026 02","31.25","28.95","10536.0"
"11/01/2026 02*","30.00","28.95","10500.0"
"11/01/2026 03","-","28.94","10414.0"
'''


def test_parse_report_keeps_dst_repeat_and_drops_blank_prices():
    df = aeso.parse_report(REPORT)
    assert list(df["he"]) == [1, 2, 2]
    assert list(df["dst_repeat"]) == [False, False, True]
    assert df["ail"].iloc[0] == 10658.0


def test_daily_only_counts_complete_days():
    rows = [{"date": pd.Timestamp("2026-01-01").date(), "he": h, "dst_repeat": False, "price": 10.0, "ail": 1.0} for h in range(1, 25)]
    rows += [{"date": pd.Timestamp("2026-01-02").date(), "he": h, "dst_repeat": False, "price": 10.0, "ail": 1.0} for h in range(1, 12)]
    d = aeso.daily(pd.DataFrame(rows))
    assert list(d.index) == [pd.Timestamp("2026-01-01")]


def _daily(n=60):
    idx = pd.date_range("2026-01-01", periods=n, freq="D")
    p = np.arange(n, dtype=float)
    return pd.DataFrame({"price": p, "onpeak": p, "offpeak": p, "ail": 1.0}, index=idx)


def test_features_only_use_prices_through_t_minus_2():
    daily = _daily()
    target = daily.index[40]
    X = model.features(daily, pd.DataFrame(), pd.DatetimeIndex([target]))
    # price on day i is i, so the last settled price for day 40 must be day 38's
    assert INFO_LAG_DAYS == 2
    assert X.loc[target, "p_last"] == 38
    assert X.loc[target, "p_7"] == np.mean(range(32, 39))
    assert X.loc[target, "p_week_ago"] == 33


def test_features_ignore_a_future_price_change():
    daily = _daily()
    target = daily.index[40]
    before = model.features(daily, pd.DataFrame(), pd.DatetimeIndex([target]))
    changed = daily.copy()
    changed.loc[daily.index[39]:, "price"] = 9999.0  # T-1 and later
    after = model.features(changed, pd.DataFrame(), pd.DatetimeIndex([target]))
    pd.testing.assert_frame_equal(before, after)


def test_training_set_stops_before_cutoff():
    daily = _daily()
    X, y = model.training_set(daily, pd.DataFrame(), before=daily.index[50])
    assert X.index.max() < daily.index[50]


def test_pjm_rule_counts_hours_above_threshold():
    hours = pd.date_range("2026-07-01", periods=24, freq="h")
    spreads = pd.DataFrame({"baltimore": [PJM_THRESHOLD + 1] * 6 + [0] * 18, "richmond": [PJM_THRESHOLD] * 24, "chicago": np.nan}, index=hours)
    d = pjm.decide(spreads)
    assert d.loc["baltimore", "take"]
    assert not d.loc["richmond", "take"]  # equal to the threshold is not above it
    assert d.loc["chicago", "hours_seen"] == 0 and not d.loc["chicago", "take"]


def test_pjm_spreads_from_lmps():
    hour = pd.Timestamp("2026-07-01 13:00", tz="America/New_York")
    nodes = {"BGE_RESID_AGG": 30, "PECO_RESID_AGG": 5, "DOM_RESID_AGG": 12, "SOUTH": 2, "WESTERN HUB": 8, "COMED_RESID_AGG": -4}
    lmps = pd.DataFrame({"Interval Start": hour, "Location Name": list(nodes), "Congestion": list(nodes.values())})
    s = pjm.spreads_from_lmps(lmps)
    assert s.iloc[0].to_dict() == {"baltimore": 25, "richmond": 10, "chicago": 12}


def test_log_is_append_only(tmp_path):
    path = tmp_path / "log.csv"
    log.append(path, {"target_date": "2026-01-02", "forecast": 1.0})
    log.append(path, {"target_date": "2026-01-03", "forecast": 2.0})
    assert log.has(path, target_date="2026-01-02")
    with pytest.raises(ValueError):
        log.append(path, {"forecast": 3.0, "target_date": "2026-01-04"})
    assert path.read_text().count("\n") == 3


OUTAGE_REPORT = '''Daily Outage Report

"Generation outage records received as of:"," Saturday, December 05 2026 06:02:08 PM"

"       ","   Generation   ","       "
"   Date   ","   SC   ","   Cogen   ","   CC   ","   Wind   "
"06-Dec-2026","219","1,187","403","160"
'''

CAPABILITY_HTML = """<TABLE>
<TR><TD ROWSPAN=2>SC<br /><small>(MC&nbsp;=&nbsp;<font color="blue"><em> 1000&nbsp;MW</font color></em>&nbsp;)</small></TD><TD><div style="width: 60px">06-Dec-26</div></TD>""" + "<TD>50.0%</TD>" * 24 + """</TR>
<TR><TD ROWSPAN=2>WIND<br /><small>(MC&nbsp;=&nbsp;<font color="blue"><em> 2000&nbsp;MW</font color></em>&nbsp;)</small></TD><TD><div style="width: 60px">06-Dec-26</div></TD>""" + "<TD>100.0%</TD>" * 24 + """</TR>
</TABLE>"""


def test_parse_outages():
    df = supply.parse_outages(OUTAGE_REPORT)
    row = df.loc[pd.Timestamp("2026-12-06")]
    assert row["outage_cogen"] == 1187 and row["outage_wind"] == 160


def test_parse_capability_leaves_wind_out_of_dispatchable():
    df = supply.parse_capability(CAPABILITY_HTML)
    row = df.loc[pd.Timestamp("2026-12-06")]
    assert row["avail_sc"] == 500 and row["avail_wind"] == 2000
    assert row["dispatchable_avail_mw"] == 500


def test_backup_runs_only_go_ahead_while_tomorrow_is_missing(tmp_path, monkeypatch):
    import run_daily

    monkeypatch.setattr(run_daily, "AESO_LOG", tmp_path / "aeso.csv")
    monkeypatch.setattr(run_daily, "BLOCKS_LOG", tmp_path / "blocks.csv")
    monkeypatch.setattr(run_daily.pjm, "enabled", lambda: False)
    late = datetime(2026, 12, 6, 10, 20, tzinfo=timezone.utc)  # 03:20 in Calgary, so tomorrow is Dec 7
    assert run_daily.due(late) == ["aeso forecast for 2026-12-07"]
    log.append(run_daily.AESO_LOG, {"target_date": "2026-12-07", "forecast": 1.0})
    assert run_daily.due(late)  # on-peak and off-peak still missing
    log.append(run_daily.BLOCKS_LOG, {"target_date": "2026-12-07", "block": "onpeak", "forecast": 1.0})
    assert run_daily.due(late) == []
    backup = datetime(2026, 12, 7, 5, 17, tzinfo=timezone.utc)  # 22:17 on Dec 6 in Calgary
    assert run_daily.due(backup) == []
    assert run_daily.due(datetime(2026, 12, 8, 2, 17, tzinfo=timezone.utc)) == ["aeso forecast for 2026-12-08"]


def test_block_baselines_use_t_minus_2():
    daily = _daily()
    daily["offpeak"] = daily["price"] * 10  # day i is worth 10*i
    target = daily.index[40]
    base = model.baselines(daily, pd.DatetimeIndex([target]), "offpeak")
    assert base.loc[target, "persistence"] == 380
