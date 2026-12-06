"""Score the logs and rebuild the track-record section of the README."""

from datetime import datetime, timezone
from html import escape

import numpy as np
import pandas as pd

from . import log, model, pjm, supply
from .config import FORECASTS, RESULTS, ROOT

START, END = "<!-- record:start -->", "<!-- record:end -->"
INK, MUTED, GRID = "#1f2328", "#59636e", "#d8dee4"
BLUE, ORANGE, GREY = "#2a78d6", "#eb6834", "#9aa4ae"


# ------------------------------------------------------------------ scoring


def score_blocks(daily: pd.DataFrame) -> pd.DataFrame:
    df = log.read(FORECASTS / "aeso_blocks.csv")
    if df.empty:
        return df
    df["target_date"] = pd.to_datetime(df["target_date"])
    df["actual"] = [daily.at[t, b] if t in daily.index else np.nan for t, b in zip(df["target_date"], df["block"])]
    df.to_csv(RESULTS / "aeso_blocks_live_scored.csv", index=False)
    return df


def score_aeso(daily: pd.DataFrame) -> pd.DataFrame:
    df = log.read(FORECASTS / "aeso.csv")
    if df.empty:
        return df
    df["target_date"] = pd.to_datetime(df["target_date"])
    df["actual"] = df["target_date"].map(daily["price"])
    df["error"] = df["forecast"] - df["actual"]
    df.to_csv(RESULTS / "aeso_live_scored.csv", index=False)
    return df


def score_pjm() -> pd.DataFrame:
    df = log.read(FORECASTS / "pjm.csv")
    if df.empty:
        return df
    spreads = pjm.load_spreads()
    df["target_date"] = pd.to_datetime(df["target_date"])
    if spreads.empty:
        df["pnl"] = np.nan
    else:
        by_day = spreads.groupby(spreads.index.normalize()).sum() * pjm.PJM_MW
        complete = spreads.groupby(spreads.index.normalize()).size() >= 23
        df["pnl"] = [
            (by_day.at[d, a] if d in by_day.index and complete.get(d, False) else np.nan) if t else 0.0
            for d, a, t in zip(df["target_date"], df["area"], df["take"])
        ]
    df.to_csv(RESULTS / "pjm_live_scored.csv", index=False)
    return df


# ------------------------------------------------------------------- charts


def line_chart(x: pd.DatetimeIndex, series: dict, title: str, unit: str, path, zero: bool = False) -> None:
    """Small dependency-free SVG line chart. series: name -> (values, colour)."""
    w, h, left, right, top, bottom = 760, 300, 64, 20, 44, 36
    vals = np.concatenate([np.asarray(v, dtype=float) for v, _ in series.values()])
    vals = vals[np.isfinite(vals)]
    lo, hi = float(vals.min()), float(vals.max())
    if zero:
        lo, hi = min(lo, 0.0), max(hi, 0.0)
    pad = (hi - lo) * 0.08 or 1.0
    lo, hi = lo - pad, hi + pad
    xs = (x - x.min()) / max((x.max() - x.min()), pd.Timedelta(days=1))
    px = lambda i: left + float(xs[i]) * (w - left - right)
    py = lambda v: top + (hi - v) / (hi - lo) * (h - top - bottom)

    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" font-family="-apple-system,Segoe UI,Helvetica,Arial,sans-serif">',
        f'<rect width="{w}" height="{h}" fill="#ffffff"/>',
        f'<text x="{left}" y="22" font-size="15" font-weight="600" fill="{INK}">{escape(title)}</text>',
    ]
    raw_step = (hi - lo) / 5
    mag = 10 ** np.floor(np.log10(raw_step))
    step = min((m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw_step), default=mag * 10)
    for t in np.arange(np.ceil(lo / step) * step, hi, step):
        y = py(t)
        out.append(f'<line x1="{left}" x2="{w - right}" y1="{y:.1f}" y2="{y:.1f}" stroke="{GRID}"/>')
        out.append(f'<text x="{left - 8}" y="{y + 4:.1f}" font-size="11" text-anchor="end" fill="{MUTED}">{t:,.0f}</text>')
    if zero and lo < 0 < hi:
        out.append(f'<line x1="{left}" x2="{w - right}" y1="{py(0):.1f}" y2="{py(0):.1f}" stroke="{MUTED}"/>')
    out.append(f'<text x="14" y="{top + (h - top - bottom) / 2:.0f}" font-size="11" fill="{MUTED}" transform="rotate(-90 14 {top + (h - top - bottom) / 2:.0f})" text-anchor="middle">{escape(unit)}</text>')
    for i in np.unique(np.linspace(0, len(x) - 1, min(6, len(x))).astype(int)):
        anchor = "start" if i == 0 else "end" if i == len(x) - 1 else "middle"
        out.append(f'<text x="{px(i):.1f}" y="{h - 12}" font-size="11" text-anchor="{anchor}" fill="{MUTED}">{x[i]:%b} {x[i].day}, {x[i].year}</text>')
    lx = w - right
    for name, (v, colour) in reversed(list(series.items())):
        v = np.asarray(v, dtype=float)
        pts = " ".join(f"{px(i):.1f},{py(val):.1f}" for i, val in enumerate(v) if np.isfinite(val))
        out.append(f'<polyline points="{pts}" fill="none" stroke="{colour}" stroke-width="1.8" stroke-linejoin="round"/>')
        tw = 7 * len(name) + 22
        lx -= tw
        out.append(f'<rect x="{lx}" y="13" width="12" height="3" fill="{colour}"/>')
        out.append(f'<text x="{lx + 16}" y="19" font-size="12" fill="{INK}">{escape(name)}</text>')
    out.append("</svg>")
    path.write_text("\n".join(out) + "\n", encoding="utf-8")


# ------------------------------------------------------------------- README


def day(d) -> str:
    return f"{d:%B} {d.day}, {d.year}"


def short_day(d) -> str:
    return f"{d:%a %b} {d.day}"


def money(v: float) -> str:
    return "–" if not np.isfinite(v) else (f"-${abs(v):,.0f}" if v < 0 else f"${v:,.0f}")


def pct(v: float) -> str:
    return "–" if not np.isfinite(v) else f"{100 * v:.0f}%"


def metrics_table(s: dict) -> str:
    return "\n".join(
        [
            "| Error, $/MWh | Model | Last settled day | 7-day average |",
            "|---|---:|---:|---:|",
            f"| Mean absolute | **{s['mae_model']:.2f}** | {s['mae_persistence']:.2f} | {s['mae_mean_7d']:.2f} |",
            f"| Median absolute | **{s['median_model']:.2f}** | {s['median_persistence']:.2f} | {s['median_mean_7d']:.2f} |",
            "",
            f"- **{pct(s['skill'])}** lower mean error than the better of the two naive forecasts.",
            f"- Called the direction of the move from the last settled day right **{pct(s['direction_hit'])}** of the time.",
        ]
    )


def blocks_table(rows: pd.DataFrame) -> str:
    out = [
        "| Mean absolute error, $/MWh | Model | Last settled day | 7-day average | Better than best naive by |",
        "|---|---:|---:|---:|---:|",
    ]
    for block, label in (("flat", "Flat (24 hours)"), ("onpeak", "On-peak (HE08-HE23)"), ("offpeak", "Off-peak")):
        b = rows[rows["block"] == block]
        if len(b) == 0:
            continue
        s = model.summary(b)
        out.append(f"| {label} | **{s['mae_model']:.2f}** | {s['mae_persistence']:.2f} | {s['mae_mean_7d']:.2f} | {pct(s['skill'])} |")
    return "\n".join(out)


def aeso_section(live: pd.DataFrame, blocks: pd.DataFrame, backtest: pd.DataFrame) -> list[str]:
    out = ["### Alberta pool price (AESO)", ""]
    scored = live.dropna(subset=["actual"]) if not live.empty else live
    if live.empty:
        out += ["The live log hasn't started yet. The first forecast is written on the next scheduled run.", ""]
    else:
        out += [f"Live since **{day(live['target_date'].min())}**: {len(live)} forecast{'s' if len(live) != 1 else ''} logged, {len(scored)} scored.", ""]
        if len(scored) >= 5:
            out += [metrics_table(model.summary(scored)), ""]
            scored_blocks = blocks.dropna(subset=["actual"]) if not blocks.empty else blocks
            if len(scored_blocks) >= 10:
                both = pd.concat([scored.assign(block="flat"), scored_blocks], ignore_index=True)
                out += [blocks_table(both), ""]
        wide = blocks.pivot_table(index="target_date", columns="block", values="forecast") if not blocks.empty else pd.DataFrame()
        out += [
            "| Day | Flat forecast | On-peak | Off-peak | Last settled day (flat) | Actual (flat) | Error |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
        for _, r in live.sort_values("target_date").tail(7).iloc[::-1].iterrows():
            done = pd.notna(r["actual"])
            t = r["target_date"]
            on = f"${wide.at[t, 'onpeak']:.2f}" if t in wide.index and "onpeak" in wide.columns else "–"
            off = f"${wide.at[t, 'offpeak']:.2f}" if t in wide.index and "offpeak" in wide.columns else "–"
            out.append(
                f"| {short_day(t)} | ${r['forecast']:.2f} | {on} | {off} | ${r['persistence']:.2f} | "
                f"{'$%.2f' % r['actual'] if done else 'pending'} | {'%+.2f' % r['error'] if done else ''} |"
            )
        out.append("")
        if len(scored) >= 14:
            out += ["![Live forecasts against actual prices](results/aeso_live.svg)", ""]
    if not backtest.empty:
        bt = backtest.copy()
        bt["target_date"] = pd.to_datetime(bt["target_date"])
        flat = bt[bt["block"] == "flat"]
        s = model.summary(flat)
        out += [
            f"**Walk-forward backtest**, {flat['target_date'].min():%B %Y} to {flat['target_date'].max():%B %Y} ({s['days']} days). "
            "Retrained at the start of each month on data it could have had then, using weather forecasts made two days ahead. "
            "This is a backtest, not the live record.",
            "",
            metrics_table(s),
            "",
            blocks_table(bt),
            "",
            "![Backtest: rolling 30-day mean absolute error](results/aeso_backtest_error.svg)",
            "",
        ]
    return out


def supply_section() -> list[str]:
    out = ["### Supply and outage snapshots", ""]
    days = set()
    for path in (supply.OUTAGES, supply.CAPABILITY):
        if path.exists():
            days |= set(pd.read_csv(path, usecols=["as_of_utc"])["as_of_utc"].str[:10])
    if not days:
        out += ["Collection starts on the next run.", ""]
    else:
        out += [
            f"Daily snapshots of AESO's outage and available capability reports since **{day(pd.Timestamp(min(days)))}** "
            f"({len(days)} day{'s' if len(days) != 1 else ''}). They join the model once there are about six months of them; "
            "until then they feed the monthly notes.",
            "",
        ]
    return out


def notes_section() -> list[str]:
    notes = sorted((ROOT / "notes").glob("*.md")) if (ROOT / "notes").exists() else []
    out = ["### Monthly notes on the biggest misses", ""]
    live = [n for n in notes if "example" not in n.stem]
    if live:
        out += [", ".join(f"[{pd.Period(n.stem, freq='M').strftime('%B %Y')}](notes/{n.name})" for n in reversed(live)), ""]
    else:
        out += ["The first live note is written after the first full month.", ""]
    for n in notes:
        if "example" in n.stem:
            out += [f"Format example from the backtest: [{n.stem}](notes/{n.name}).", ""]
    return out


def pjm_section(live: pd.DataFrame) -> list[str]:
    out = ["### PJM congestion persistence", ""]
    if live.empty:
        out += [
            "Not live yet: this part needs a PJM Data Miner API key. "
            "The rule comes from [pjm-flowgate-binding](https://github.com/tanisha-latha/pjm-flowgate-binding): "
            "if an area was congested for 6+ hours today, take tomorrow's real-time congestion spread.",
            "",
        ]
        return out
    taken = live[live["take"].astype(str) == "True"]
    scored = taken.dropna(subset=["pnl"])
    out += [
        f"Live since **{day(live['target_date'].min())}**. "
        f"The rule fired {len(taken)} times across Baltimore, Richmond and Chicago; {len(scored)} have settled.",
        "",
        "| Area | Trades | Profitable | Paper P&L (1 MW) |",
        "|---|---:|---:|---:|",
    ]
    for area in ["baltimore", "richmond", "chicago"]:
        a = scored[scored["area"] == area]
        hit = pct(float((a["pnl"] > 0).mean())) if len(a) else "–"
        out.append(f"| {area.title()} | {len(a)} | {hit} | {money(float(a['pnl'].sum())) if len(a) else '–'} |")
    out.append("")
    return out


def build(daily: pd.DataFrame) -> None:
    RESULTS.mkdir(exist_ok=True)
    live = score_aeso(daily)
    blocks = score_blocks(daily)
    bt_path = RESULTS / "aeso_backtest.csv"
    backtest = pd.read_csv(bt_path) if bt_path.exists() else pd.DataFrame()
    if not backtest.empty:
        bt = backtest.copy()
        bt["target_date"] = pd.to_datetime(bt["target_date"])
        bt = bt[bt["block"] == "flat"]
        roll = lambda col: (bt[col] - bt["actual"]).abs().rolling(30, min_periods=30).mean()
        line_chart(
            pd.DatetimeIndex(bt["target_date"]),
            {
                "Model": (roll("forecast"), BLUE),
                "7-day average": (roll("mean_7d"), ORANGE),
                "Last settled day": (roll("persistence"), GREY),
            },
            "AESO backtest: rolling 30-day mean absolute error, flat average",
            "$/MWh",
            RESULTS / "aeso_backtest_error.svg",
        )
    scored = live.dropna(subset=["actual"]) if not live.empty else live
    if len(scored) >= 14:
        recent = scored.sort_values("target_date").tail(90)
        line_chart(
            pd.DatetimeIndex(recent["target_date"]),
            {"Actual": (recent["actual"], INK), "Forecast": (recent["forecast"], BLUE)},
            "AESO live: next-day forecast against the settled daily average",
            "$/MWh",
            RESULTS / "aeso_live.svg",
        )
    pjm_live = score_pjm()

    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    body = [START, f"<sub>Updated automatically {stamp}.</sub>", ""]
    body += aeso_section(live, blocks, backtest)
    body += supply_section()
    body += notes_section()
    body += pjm_section(pjm_live)
    body.append(END)

    readme = ROOT / "README.md"
    text = readme.read_text(encoding="utf-8")
    a, b = text.index(START), text.index(END) + len(END)
    readme.write_text(text[:a] + "\n".join(body) + text[b:], encoding="utf-8")
