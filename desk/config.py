"""Everything that is fixed in advance lives here.

The rules below were set before the first live forecast and are not tuned on
live results. If one ever changes, the change shows up in git history.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
FORECASTS = ROOT / "forecasts"
RESULTS = ROOT / "results"

AB_TZ = "America/Edmonton"
ET_TZ = "America/New_York"

# ---------------------------------------------------------------- AESO

# Hourly pool price history starts here. 2-day-ahead temperature forecasts go
# back this far; 100 m wind forecasts only start in early 2024, and the model
# treats the earlier wind values as missing.
HISTORY_START = "2022-01-01"

# A forecast for day T uses settled prices through T-2 only: the information a
# trader has on the morning of T-1.
INFO_LAG_DAYS = 2

# Alberta on-peak hours (hour ending 8 through 23).
ONPEAK_HE = range(8, 24)

# Walk-forward backtest: retrain at the start of every month from here on.
BACKTEST_START = "2025-01-01"

# Weather sites. Temperatures drive load; the three southern sites sit in the
# main Alberta wind clusters.
WEATHER_SITES = {
    "calgary": (51.05, -114.07, "temp"),
    "edmonton": (53.55, -113.49, "temp"),
    "pincher_creek": (49.52, -113.95, "wind"),
    "lethbridge": (49.70, -112.83, "wind"),
    "forty_mile": (49.45, -111.00, "wind"),
}

# ----------------------------------------------------------------- PJM

# Same areas, nodes and threshold as github.com/tanisha-latha/pjm-flowgate-binding.
# spread = congestion price at `rich` minus `cheap`.
PJM_AREAS = {
    "baltimore": {"rich": "BGE_RESID_AGG", "cheap": "PECO_RESID_AGG"},
    "richmond": {"rich": "DOM_RESID_AGG", "cheap": "SOUTH"},
    "chicago": {"rich": "WESTERN HUB", "cheap": "COMED_RESID_AGG"},
}
PJM_NODE_TYPES = ["RESIDUAL_METERED_EDC", "INTERFACE", "HUB"]
PJM_THRESHOLD = 10.0  # $/MWh: an hour counts as congested above this
PJM_MIN_HOURS = 6  # "if congested for 6+ hours today, take tomorrow's spread"
PJM_MW = 1.0
# Decide no earlier than this hour (ET) so most of the day has printed.
PJM_DECISION_HOUR = 20
