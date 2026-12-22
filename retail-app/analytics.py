"""Pure analytics for the Retail Insights pages (no Streamlit imports).

- Demand forecast & reorder (moving average x day-of-week seasonality).
- ABC (revenue Pareto) / XYZ (weekly demand variability) classification.
- Period-over-period comparison and daily revenue anomaly detection.
"""

from __future__ import annotations

from dataclasses import dataclass
from statistics import NormalDist

import numpy as np
import pandas as pd

SERIES_KEYS = ["store", "region", "category", "product"]
MIN_HISTORY_DAYS = 14


# --------------------------------------------------------------------------
# Demand forecast & reorder
# --------------------------------------------------------------------------
def history_days(df: pd.DataFrame) -> int:
    """Number of distinct calendar days covered by `df`."""
    return int(df["date"].nunique()) if not df.empty else 0


def daily_units_matrix(df: pd.DataFrame, keys=SERIES_KEYS) -> pd.DataFrame:
    """Wide matrix: one row per calendar day (gaps filled with 0), one column per series."""
    keys = list(keys)
    if df.empty:
        return pd.DataFrame(columns=pd.MultiIndex.from_tuples([], names=keys))
    wide = df.pivot_table(
        index="date", columns=keys, values="units", aggfunc="sum", fill_value=0
    )
    full = pd.date_range(df["date"].min(), df["date"].max(), freq="D", name="date")
    return wide.reindex(full, fill_value=0).astype(float)


def _dow_profile(hist: pd.DataFrame) -> pd.DataFrame:
    """Mean units per day of week (rows 0..6), NaN where a weekday is absent."""
    return hist.groupby(hist.index.day_of_week).mean().reindex(range(7))


def forecast_demand(
    matrix: pd.DataFrame,
    horizon: int,
    level_window: int = 28,
    season_window: int = 56,
) -> pd.DataFrame:
    """Daily forecast for the `horizon` days after the last date in `matrix`.

    forecast(d) = level x seasonal_index[weekday(d)], where
      * level = weekday-balanced mean of the last `level_window` days
        (mean of per-weekday means, so partial weeks do not bias it);
      * seasonal_index[w] = mean units on weekday w over the last
        `season_window` days / weekday-balanced mean of the same window
        (1.0 when the weekday is missing or the series has zero demand).
    Deterministic and always >= 0.
    """
    if horizon < 1:
        raise ValueError("horizon must be >= 1")
    if matrix.empty or len(matrix.index) == 0:
        raise ValueError("empty history")
    last = matrix.index.max()
    future = pd.date_range(last + pd.Timedelta(days=1), periods=horizon, freq="D", name="date")

    level = _dow_profile(matrix.iloc[-level_window:]).mean(skipna=True)
    season = _dow_profile(matrix.iloc[-season_window:])
    season_mean = season.mean(skipna=True)
    index = season.div(season_mean.where(season_mean > 0)).fillna(1.0)

    fdow = future.day_of_week
    values = index.loc[fdow].to_numpy() * level.fillna(0.0).to_numpy()[None, :]
    out = pd.DataFrame(np.clip(values, 0, None), index=future, columns=matrix.columns)
    return out


def z_score(service_level: float) -> float:
    """One-sided normal quantile for a cycle service level in (0, 1)."""
    if not 0 < service_level < 1:
        raise ValueError("service_level must be in (0, 1)")
    return NormalDist().inv_cdf(service_level)


def safety_stock(sigma_daily, lead_time_days: float, service_level: float):
    """SS = z(service level) x sigma_daily x sqrt(lead time)."""
    sigma = np.clip(np.asarray(sigma_daily, dtype=float), 0, None)
    return z_score(service_level) * sigma * np.sqrt(max(lead_time_days, 0))


def order_quantity(target_level, stock_on_hand):
    """Units to order to bring stock up to `target_level` (integer, never negative)."""
    gap = np.asarray(target_level, dtype=float) - np.asarray(stock_on_hand, dtype=float)
    return np.ceil(np.clip(gap, 0, None) - 1e-9).astype(int)


def reorder_plan(
    matrix: pd.DataFrame,
    inventory: pd.DataFrame,
    horizon: int,
    lead_time: int,
    service_level: float,
    review_days: int = 7,
    level_window: int = 28,
) -> pd.DataFrame:
    """Periodic-review (order-up-to) plan per store x product.

    * demand_horizon: forecast units over the selected horizon;
    * demand_lead_time: forecast units over the lead time;
    * safety_stock: z x sigma x sqrt(lead_time + review_days), sigma = std of
      daily units over the last `level_window` days;
    * reorder_point = demand_lead_time + safety_stock_LT (SS over lead time only);
    * if stock <= reorder point, order up to
      forecast(lead_time + review_days) + safety_stock.
    """
    keys = list(matrix.columns.names)
    cover = lead_time + review_days
    fc = forecast_demand(matrix, max(horizon, cover, 1), level_window=level_window)
    sigma = matrix.iloc[-level_window:].std(ddof=1).fillna(0.0)

    plan = pd.DataFrame(
        {
            "demand_horizon": fc.iloc[:horizon].sum().to_numpy(),
            "demand_lead_time": fc.iloc[:lead_time].sum().to_numpy(),
            "demand_cover": fc.iloc[:cover].sum().to_numpy(),
            "sigma_daily": sigma.to_numpy(),
        },
        index=matrix.columns,
    ).reset_index()
    plan["safety_stock"] = safety_stock(plan["sigma_daily"], cover, service_level)
    plan["reorder_point"] = plan["demand_lead_time"] + safety_stock(
        plan["sigma_daily"], lead_time, service_level
    )
    stock = inventory[keys + ["stock_on_hand"]]
    plan = plan.merge(stock, on=keys, how="left")
    plan["stock_on_hand"] = plan["stock_on_hand"].fillna(0).astype(int)
    target = plan["demand_cover"] + plan["safety_stock"]
    needs = plan["stock_on_hand"] <= plan["reorder_point"]
    has_demand = plan["demand_cover"] > 0
    plan["to_reorder"] = needs & has_demand
    plan["suggested_order"] = np.where(
        plan["to_reorder"], order_quantity(target, plan["stock_on_hand"]), 0
    )
    for c in ["demand_horizon", "demand_lead_time", "safety_stock", "reorder_point"]:
        plan[c] = plan[c].round(1)
    plan = plan.drop(columns=["demand_cover", "sigma_daily"])
    return plan.sort_values(
        ["to_reorder", "suggested_order"], ascending=[False, False], ignore_index=True
    )


# --------------------------------------------------------------------------
# ABC / XYZ
# --------------------------------------------------------------------------
ACTIONS = {
    "AX": "Riordino automatico, scorte minime: alto valore e domanda stabile",
    "AY": "Monitoraggio frequente, scorta di sicurezza moderata",
    "AZ": "Gestione su commessa/previsione manuale, alta attenzione",
    "BX": "Riordino automatico con revisione periodica",
    "BY": "Revisione periodica dei parametri di riordino",
    "BZ": "Scorte prudenti, valutare riduzione assortimento",
    "CX": "Riordino semplice a lotti economici",
    "CY": "Ridurre giacenze, riordino periodico",
    "CZ": "Candidato a delisting o vendita su ordinazione",
}


def abc_classification(
    df: pd.DataFrame, a_threshold: float = 80.0, b_threshold: float = 95.0, by: str = "product"
) -> pd.DataFrame:
    """ABC by cumulative revenue share (%), sorted by revenue desc.

    An item is A if the cumulative share of the items *before* it is below
    `a_threshold` (so the item crossing the threshold is still A), B if below
    `b_threshold`, otherwise C. Zero-revenue items are always C.
    """
    if not 0 < a_threshold <= b_threshold <= 100:
        raise ValueError("thresholds must satisfy 0 < A <= B <= 100")
    cols = [by, "category"] if by != "category" else [by]
    out = df.groupby(cols, as_index=False)[["revenue", "units"]].sum()
    out = out.sort_values(["revenue", by], ascending=[False, True], ignore_index=True)
    total = out["revenue"].sum()
    out["share_pct"] = 100 * out["revenue"] / total if total > 0 else 0.0
    out["cum_share_pct"] = out["share_pct"].cumsum()
    prev = out["cum_share_pct"] - out["share_pct"]
    out["abc"] = np.select([prev < a_threshold, prev < b_threshold], ["A", "B"], "C")
    out.loc[out["revenue"] <= 0, "abc"] = "C"
    return out


def weekly_units(df: pd.DataFrame, by: str = "product", complete_weeks_only: bool = True):
    """Units per item x ISO week (Mon-Sun); missing weeks filled with 0.

    With `complete_weeks_only`, weeks with fewer than 7 distinct days in the
    data (partial weeks at the edges of the period) are dropped.
    """
    if df.empty:
        return pd.DataFrame()
    week = df["date"].dt.to_period("W-SUN")
    wide = df.assign(week=week).pivot_table(
        index="week", columns=by, values="units", aggfunc="sum", fill_value=0
    )
    if complete_weeks_only:
        days = df.assign(week=week).groupby("week")["date"].nunique()
        wide = wide.loc[days[days >= 7].index.intersection(wide.index)]
    return wide.astype(float)


def xyz_classification(
    df: pd.DataFrame, x_threshold: float = 0.5, y_threshold: float = 1.0, by: str = "product"
) -> pd.DataFrame:
    """XYZ by coefficient of variation (population std / mean) of weekly units.

    X if CV <= x_threshold, Y if CV <= y_threshold, else Z. Zero-demand items
    get CV = inf (Z). Needs at least 2 complete weeks, otherwise CV is NaN and
    the class is missing.
    """
    if not 0 <= x_threshold <= y_threshold:
        raise ValueError("thresholds must satisfy 0 <= X <= Y")
    wk = weekly_units(df, by=by)
    items = df[by].unique() if not df.empty else []
    n_weeks = len(wk.index)
    if n_weeks < 2:
        return pd.DataFrame(
            {by: items, "weeks": n_weeks, "mean_weekly_units": np.nan, "cv": np.nan, "xyz": None}
        )
    mean = wk.mean()
    std = wk.std(ddof=0)
    cv = (std / mean).where(mean > 0, np.inf)
    out = pd.DataFrame(
        {by: wk.columns, "weeks": n_weeks, "mean_weekly_units": mean.to_numpy(), "cv": cv.to_numpy()}
    )
    out["xyz"] = np.select([out["cv"] <= x_threshold, out["cv"] <= y_threshold], ["X", "Y"], "Z")
    return out


def abc_xyz(
    df: pd.DataFrame,
    a_threshold: float = 80.0,
    b_threshold: float = 95.0,
    x_threshold: float = 0.5,
    y_threshold: float = 1.0,
) -> pd.DataFrame:
    """Product table with ABC, XYZ, combined class and recommended action."""
    abc = abc_classification(df, a_threshold, b_threshold)
    xyz = xyz_classification(df, x_threshold, y_threshold)
    out = abc.merge(xyz, on="product", how="left")
    out["class"] = out["abc"] + out["xyz"].fillna("")
    out["action"] = out["class"].map(ACTIONS).fillna("Storico insufficiente per XYZ")
    return out


def abc_xyz_matrix(table: pd.DataFrame, value: str = "count") -> pd.DataFrame:
    """3x3 matrix (rows A/B/C, columns X/Y/Z) of product counts or revenue."""
    t = table.dropna(subset=["xyz"])
    if value == "count":
        m = t.pivot_table(index="abc", columns="xyz", values="product", aggfunc="count")
    else:
        m = t.pivot_table(index="abc", columns="xyz", values="revenue", aggfunc="sum")
    return m.reindex(index=list("ABC"), columns=list("XYZ")).fillna(0)


# --------------------------------------------------------------------------
# Period comparison & anomalies
# --------------------------------------------------------------------------
def previous_period(start, end) -> tuple[pd.Timestamp, pd.Timestamp]:
    """Immediately preceding period of equal length (inclusive bounds)."""
    start, end = pd.Timestamp(start), pd.Timestamp(end)
    if end < start:
        raise ValueError("end must be >= start")
    prev_end = start - pd.Timedelta(days=1)
    return prev_end - (end - start), prev_end


COMPARE_FULL = "full"
COMPARE_LAST_N = "last_n"


@dataclass(frozen=True)
class ComparisonWindows:
    """Current and previous windows (inclusive) actually used for a comparison."""

    cur_start: pd.Timestamp
    cur_end: pd.Timestamp
    prev_start: pd.Timestamp
    prev_end: pd.Timestamp
    mode: str
    requested_mode: str
    fallback_reason: str | None = None  # "no_previous_data" | "partial_previous_data"

    @property
    def fell_back(self) -> bool:
        return self.fallback_reason is not None

    @property
    def days(self) -> int:
        return (self.cur_end - self.cur_start).days + 1


def last_n_days_windows(end, n_days: int, data_end=None):
    """Last `n_days` ending at min(end, data_end) and the `n_days` just before."""
    if n_days < 1:
        raise ValueError("n_days must be >= 1")
    cur_end = pd.Timestamp(end)
    if data_end is not None:
        cur_end = min(cur_end, pd.Timestamp(data_end))
    cur_start = cur_end - pd.Timedelta(days=n_days - 1)
    prev_start, prev_end = previous_period(cur_start, cur_end)
    return cur_start, cur_end, prev_start, prev_end


def comparison_windows(
    start, end, mode: str, n_days: int, data_start, data_end
) -> ComparisonWindows:
    """Resolve the comparison windows for the selected period.

    * COMPARE_FULL: whole selected period vs the preceding period of equal
      length. If that previous period is not fully covered by the available
      data (`data_start`..`data_end`), fall back to COMPARE_LAST_N and record
      why ("no_previous_data" if it is entirely before `data_start`,
      "partial_previous_data" otherwise).
    * COMPARE_LAST_N: last `n_days` ending at the end of the selected period
      (capped at `data_end`) vs the `n_days` just before.
    """
    if mode not in (COMPARE_FULL, COMPARE_LAST_N):
        raise ValueError(f"unknown mode {mode!r}")
    data_start, data_end = pd.Timestamp(data_start), pd.Timestamp(data_end)
    if mode == COMPARE_FULL:
        cur_start, cur_end = pd.Timestamp(start), min(pd.Timestamp(end), data_end)
        prev_start, prev_end = previous_period(cur_start, cur_end)
        if prev_start >= data_start:
            return ComparisonWindows(cur_start, cur_end, prev_start, prev_end, mode, mode)
        reason = "no_previous_data" if prev_end < data_start else "partial_previous_data"
    else:
        reason = None
    windows = last_n_days_windows(end, n_days, data_end)
    return ComparisonWindows(*windows, COMPARE_LAST_N, mode, reason)


def _pct_delta(cur, prev):
    cur, prev = np.asarray(cur, dtype=float), np.asarray(prev, dtype=float)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(prev != 0, 100 * (cur - prev) / np.abs(prev), np.nan)


def _metrics(df: pd.DataFrame) -> dict:
    revenue = float(df["revenue"].sum())
    transactions = int(df["transactions"].sum())
    return {
        "revenue": revenue,
        "units": float(df["units"].sum()),
        "avg_ticket": revenue / transactions if transactions else 0.0,
        "margin_pct": 100 * float(df["margin"].sum()) / revenue if revenue else 0.0,
    }


def compare_periods(current: pd.DataFrame, previous: pd.DataFrame) -> dict:
    """Per metric: current, previous, delta (abs; p.p. for margin %), delta_pct."""
    cur, prev = _metrics(current), _metrics(previous)
    out = {}
    for k in cur:
        out[k] = {
            "current": cur[k],
            "previous": prev[k],
            "delta": cur[k] - prev[k],
            "delta_pct": float(_pct_delta(cur[k], prev[k])),
        }
    return out


def compare_by(current: pd.DataFrame, previous: pd.DataFrame, by: str) -> pd.DataFrame:
    """Revenue / units / margin % by `by` for both periods with deltas."""
    cols = ["revenue", "units", "margin"]
    c = current.groupby(by)[cols].sum()
    p = previous.groupby(by)[cols].sum()
    m = c.merge(p, how="outer", left_index=True, right_index=True, suffixes=("_cur", "_prev"))
    m = m.fillna(0.0)
    out = pd.DataFrame(index=m.index)
    out["revenue_cur"] = m["revenue_cur"]
    out["revenue_prev"] = m["revenue_prev"]
    out["revenue_delta"] = m["revenue_cur"] - m["revenue_prev"]
    out["revenue_delta_pct"] = _pct_delta(m["revenue_cur"], m["revenue_prev"])
    out["units_cur"] = m["units_cur"]
    out["units_prev"] = m["units_prev"]
    out["units_delta_pct"] = _pct_delta(m["units_cur"], m["units_prev"])
    with np.errstate(divide="ignore", invalid="ignore"):
        mc = np.where(m["revenue_cur"] > 0, 100 * m["margin_cur"] / m["revenue_cur"], np.nan)
        mp = np.where(m["revenue_prev"] > 0, 100 * m["margin_prev"] / m["revenue_prev"], np.nan)
    out["margin_pct_cur"] = mc
    out["margin_pct_prev"] = mp
    out["margin_pct_delta_pp"] = mc - mp
    return out.reset_index().sort_values("revenue_delta", ascending=False, ignore_index=True)


def daily_revenue(df: pd.DataFrame) -> pd.Series:
    """Daily revenue on a complete calendar (missing days = 0)."""
    if df.empty:
        return pd.Series(dtype=float, name="revenue")
    s = df.groupby("date")["revenue"].sum()
    full = pd.date_range(s.index.min(), s.index.max(), freq="D", name="date")
    return s.reindex(full, fill_value=0.0).rename("revenue")


def detect_anomalies(series: pd.Series, window: int = 14, k: float = 3.0) -> pd.DataFrame:
    """Flag points outside rolling mean +/- k x rolling std.

    The baseline uses the `window` days *before* each point (shifted, so an
    outlier does not inflate its own threshold). The first `window` points have
    no baseline and are never flagged.
    """
    if window < 2:
        raise ValueError("window must be >= 2")
    s = series.astype(float)
    base = s.shift(1).rolling(window, min_periods=window)
    mean, std = base.mean(), base.std(ddof=1)
    out = pd.DataFrame({"revenue": s, "mean": mean, "lower": mean - k * std, "upper": mean + k * std})
    out["zscore"] = ((s - mean) / std).where(std > 0)
    out["is_anomaly"] = (out["zscore"].abs() > k).fillna(False).astype(bool)
    out["direction"] = np.where(
        out["is_anomaly"], np.where(s > mean, "Picco", "Calo"), ""
    )
    out.index.name = series.index.name or "date"
    return out.reset_index()
