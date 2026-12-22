import numpy as np
import pandas as pd
import pytest

import analytics
import data


@pytest.fixture(scope="module")
def sales():
    return data.generate_sales(days=84)


@pytest.fixture(scope="module")
def matrix(sales):
    return analytics.daily_units_matrix(sales)


def _sales_frame(dates, units, product="P", store="S", price=1.0):
    n = len(dates)
    return pd.DataFrame(
        {
            "date": pd.to_datetime(dates),
            "store": store,
            "region": "R",
            "category": "C",
            "product": product,
            "units": units,
            "transactions": np.maximum(1, np.asarray(units)),
            "revenue": np.asarray(units, dtype=float) * price,
            "cost": np.asarray(units, dtype=float) * price * 0.6,
            "margin": np.asarray(units, dtype=float) * price * 0.4,
        },
        index=range(n),
    )


# ---------------- forecast ----------------
def test_daily_units_matrix_fills_gaps():
    df = _sales_frame(["2026-01-01", "2026-01-04"], [3, 5])
    m = analytics.daily_units_matrix(df)
    assert len(m) == 4
    assert m.iloc[:, 0].tolist() == [3, 0, 0, 5]
    assert analytics.daily_units_matrix(df.iloc[0:0]).empty


def test_forecast_shape_nonneg_deterministic(matrix):
    fc = analytics.forecast_demand(matrix, 21)
    assert fc.shape == (21, matrix.shape[1])
    assert list(fc.columns) == list(matrix.columns)
    assert fc.index[0] == matrix.index[-1] + pd.Timedelta(days=1)
    assert (fc.index.to_series().diff().dropna() == pd.Timedelta(days=1)).all()
    assert (fc.to_numpy() >= 0).all()
    pd.testing.assert_frame_equal(fc, analytics.forecast_demand(matrix, 21))


def test_forecast_captures_weekday_seasonality():
    dates = pd.date_range("2026-03-02", periods=56, freq="D")  # starts on Monday
    units = np.where(dates.day_of_week >= 5, 20, 10)
    m = analytics.daily_units_matrix(_sales_frame(dates, units))
    fc = analytics.forecast_demand(m, 14).iloc[:, 0]
    assert np.allclose(fc[fc.index.day_of_week >= 5], 20)
    assert np.allclose(fc[fc.index.day_of_week < 5], 10)


def test_forecast_zero_demand_and_partial_week():
    dates = pd.date_range("2026-03-04", periods=17, freq="D")  # partial weeks
    m = analytics.daily_units_matrix(_sales_frame(dates, np.zeros(17, dtype=int)))
    fc = analytics.forecast_demand(m, 7)
    assert (fc.to_numpy() == 0).all()
    m2 = analytics.daily_units_matrix(_sales_frame(dates, np.full(17, 4)))
    assert np.allclose(analytics.forecast_demand(m2, 7), 4)
    with pytest.raises(ValueError):
        analytics.forecast_demand(m, 0)


def test_history_days(sales):
    assert analytics.history_days(sales) == 84
    assert analytics.history_days(sales.iloc[0:0]) == 0


def test_safety_stock_and_order_qty():
    assert analytics.z_score(0.5) == pytest.approx(0.0)
    assert analytics.z_score(0.95) == pytest.approx(1.6449, abs=1e-3)
    ss = analytics.safety_stock([2.0, 0.0], 4, 0.95)
    assert ss[0] == pytest.approx(1.6449 * 2.0 * 2.0, abs=1e-3)
    assert ss[1] == 0
    assert analytics.safety_stock(3.0, 9, 0.99) > analytics.safety_stock(3.0, 9, 0.9)
    assert analytics.order_quantity([10.2, 5, 3.0], [4, 9, 3]).tolist() == [7, 0, 0]
    with pytest.raises(ValueError):
        analytics.z_score(1.0)


def test_reorder_plan(sales, matrix):
    inv = data.generate_inventory(sales)
    plan = analytics.reorder_plan(matrix, inv, horizon=14, lead_time=5, service_level=0.95)
    assert len(plan) == matrix.shape[1]
    assert (plan["suggested_order"] >= 0).all()
    assert (plan.loc[~plan["to_reorder"], "suggested_order"] == 0).all()
    reorder = plan[plan["to_reorder"]]
    assert len(reorder) > 0
    assert (reorder["stock_on_hand"] <= reorder["reorder_point"]).all()
    assert (reorder["suggested_order"] > 0).all()
    assert (plan["reorder_point"] >= plan["demand_lead_time"]).all()
    # Higher service level never lowers the order
    hi = analytics.reorder_plan(matrix, inv, 14, 5, 0.99)
    merged = plan.merge(hi, on=analytics.SERIES_KEYS, suffixes=("", "_hi"))
    assert (merged["suggested_order_hi"] >= merged["suggested_order"]).all()


def test_reorder_plan_exact_values():
    dates = pd.date_range("2026-03-02", periods=28, freq="D")
    m = analytics.daily_units_matrix(_sales_frame(dates, np.full(28, 10)))
    inv = pd.DataFrame(
        {"store": ["S"], "region": ["R"], "category": ["C"], "product": ["P"],
         "stock_on_hand": [30]}
    )
    plan = analytics.reorder_plan(m, inv, horizon=7, lead_time=5, service_level=0.95,
                                  review_days=7)
    row = plan.iloc[0]
    # constant demand -> sigma 0 -> no safety stock; ROP = 50 > stock 30
    assert row["demand_horizon"] == 70 and row["demand_lead_time"] == 50
    assert row["safety_stock"] == 0 and bool(row["to_reorder"])
    assert row["suggested_order"] == 120 - 30
    # missing stock row counts as zero; zero demand never triggers an order
    m0 = analytics.daily_units_matrix(_sales_frame(dates, np.zeros(28, dtype=int)))
    plan0 = analytics.reorder_plan(m0, inv.iloc[0:0], 7, 5, 0.95)
    assert plan0.loc[0, "stock_on_hand"] == 0 and plan0.loc[0, "suggested_order"] == 0


# ---------------- ABC / XYZ ----------------
def _abc_frame():
    revenue = {"P1": 50, "P2": 30, "P3": 10, "P4": 6, "P5": 4, "P6": 0}
    frames = [_sales_frame(["2026-01-05"], [r], product=p) for p, r in revenue.items()]
    return pd.concat(frames, ignore_index=True)


def test_abc_classification_thresholds_and_totals():
    abc = analytics.abc_classification(_abc_frame())
    assert abc["product"].tolist() == ["P1", "P2", "P3", "P4", "P5", "P6"]
    assert abc["share_pct"].sum() == pytest.approx(100)
    assert abc["cum_share_pct"].iloc[-1] == pytest.approx(100)
    # prev-cum: P1 0, P2 50, P3 80, P4 90, P5 96 -> A A B B C ; zero revenue -> C
    assert abc["abc"].tolist() == ["A", "A", "B", "B", "C", "C"]
    custom = analytics.abc_classification(_abc_frame(), a_threshold=50, b_threshold=90)
    assert custom["abc"].tolist() == ["A", "B", "B", "C", "C", "C"]
    with pytest.raises(ValueError):
        analytics.abc_classification(_abc_frame(), 95, 80)


def test_abc_all_zero_revenue():
    df = _abc_frame()
    df["revenue"] = 0.0
    abc = analytics.abc_classification(df)
    assert (abc["abc"] == "C").all() and (abc["share_pct"] == 0).all()


def test_weekly_units_drops_partial_weeks():
    dates = pd.date_range("2026-03-04", "2026-03-24", freq="D")  # Wed .. Tue
    wk = analytics.weekly_units(_sales_frame(dates, np.ones(len(dates), dtype=int)))
    assert len(wk) == 2  # only the two full Mon-Sun weeks
    assert (wk.iloc[:, 0] == 7).all()
    wk_all = analytics.weekly_units(
        _sales_frame(dates, np.ones(len(dates), dtype=int)), complete_weeks_only=False
    )
    assert len(wk_all) == 4


def test_xyz_classification():
    dates = pd.date_range("2026-03-02", periods=28, freq="D")  # 4 full weeks
    week = (np.arange(28) // 7)
    stable = np.full(28, 10)
    medium = np.where(week % 2 == 0, 8, 12)  # weekly 56/84 -> CV 0.2
    erratic = np.where(week == 0, 40, 0)  # CV sqrt(3)
    zero = np.zeros(28, dtype=int)
    df = pd.concat(
        [_sales_frame(dates, u, product=p) for p, u in
         [("X1", stable), ("Y1", medium), ("Z1", erratic), ("Z0", zero)]],
        ignore_index=True,
    )
    xyz = analytics.xyz_classification(df, x_threshold=0.10, y_threshold=0.25).set_index("product")
    assert xyz.loc["X1", "cv"] == pytest.approx(0)
    assert xyz.loc["Y1", "cv"] == pytest.approx(0.2)
    assert xyz.loc["Z1", "cv"] == pytest.approx(np.sqrt(3))
    assert np.isinf(xyz.loc["Z0", "cv"])
    assert xyz["xyz"].to_dict() == {"X1": "X", "Y1": "Y", "Z1": "Z", "Z0": "Z"}
    # default thresholds X <= 0.5, Y <= 1.0
    default = analytics.xyz_classification(df).set_index("product")["xyz"].to_dict()
    assert default == {"X1": "X", "Y1": "X", "Z1": "Z", "Z0": "Z"}
    loose = analytics.xyz_classification(df, x_threshold=0.2, y_threshold=2.0).set_index("product")
    assert loose.loc["Y1", "xyz"] == "X" and loose.loc["Z1", "xyz"] == "Y"
    # Insufficient history (< 2 complete weeks) -> no class
    short = analytics.xyz_classification(df[df["date"] < "2026-03-09"])
    assert short["xyz"].isna().all()


def test_abc_xyz_table_and_matrix(sales):
    table = analytics.abc_xyz(sales)
    n_products = sum(len(v) for v in data.PRODUCTS.values())
    assert len(table) == n_products
    assert table["class"].str.fullmatch("[ABC][XYZ]").all()
    assert table["action"].notna().all()
    counts = analytics.abc_xyz_matrix(table, "count")
    revenue = analytics.abc_xyz_matrix(table, "revenue")
    assert counts.shape == (3, 3) and list(counts.index) == list("ABC")
    assert list(counts.columns) == list("XYZ")
    assert counts.to_numpy().sum() == n_products
    assert revenue.to_numpy().sum() == pytest.approx(sales["revenue"].sum())


# ---------------- period comparison ----------------
def test_default_dataset_abc_xyz_spread():
    """The synthetic data must produce every ABC and XYZ class with default thresholds."""
    table = analytics.abc_xyz(data.generate_sales())
    abc = table["abc"].value_counts()
    xyz = table["xyz"].value_counts()
    assert set(abc.index) == set("ABC") and set(xyz.index) == set("XYZ")
    assert abc["A"] < len(table) / 2  # A is a minority of products
    assert abc["C"] >= 2
    assert table["share_pct"].max() < 50  # no single product dominates


def test_last_n_days_windows():
    cs, ce, ps, pe = analytics.last_n_days_windows("2026-12-31", 28)
    assert (cs, ce) == (pd.Timestamp("2026-12-04"), pd.Timestamp("2026-12-31"))
    assert (ps, pe) == (pd.Timestamp("2026-11-06"), pd.Timestamp("2026-12-03"))
    assert (ce - cs).days + 1 == (pe - ps).days + 1 == 28
    # end beyond the available data is capped at data_end
    cs, ce, _, _ = analytics.last_n_days_windows("2027-02-01", 7, data_end="2026-12-31")
    assert (cs, ce) == (pd.Timestamp("2026-12-25"), pd.Timestamp("2026-12-31"))
    with pytest.raises(ValueError):
        analytics.last_n_days_windows("2026-12-31", 0)


def test_comparison_windows_full_and_fallback():
    d0, d1 = "2026-01-01", "2026-12-31"
    full = analytics.comparison_windows("2026-11-01", "2026-12-31", "full", 28, d0, d1)
    assert not full.fell_back and full.mode == "full" and full.days == 61
    assert (full.prev_start, full.prev_end) == (
        pd.Timestamp("2026-09-01"), pd.Timestamp("2026-10-31")
    )
    # default filter (whole history): no previous data -> last 28 vs previous 28
    fb = analytics.comparison_windows(d0, d1, "full", 28, d0, d1)
    assert fb.fell_back and fb.fallback_reason == "no_previous_data"
    assert fb.mode == "last_n" and fb.requested_mode == "full" and fb.days == 28
    assert (fb.cur_start, fb.cur_end) == (pd.Timestamp("2026-12-04"), pd.Timestamp(d1))
    assert fb.prev_end == fb.cur_start - pd.Timedelta(days=1)
    # previous period only partly covered -> also falls back
    part = analytics.comparison_windows("2026-03-01", "2026-06-30", "full", 14, d0, d1)
    assert part.fallback_reason == "partial_previous_data" and part.days == 14
    assert part.cur_end == pd.Timestamp("2026-06-30")
    # explicit last_n never reports a fallback
    ln = analytics.comparison_windows(d0, d1, "last_n", 7, d0, d1)
    assert not ln.fell_back and ln.days == 7
    with pytest.raises(ValueError):
        analytics.comparison_windows(d0, d1, "bogus", 7, d0, d1)


def test_previous_period():
    ps, pe = analytics.previous_period("2026-03-11", "2026-03-20")
    assert (ps, pe) == (pd.Timestamp("2026-03-01"), pd.Timestamp("2026-03-10"))
    ps, pe = analytics.previous_period("2026-03-05", "2026-03-05")
    assert ps == pe == pd.Timestamp("2026-03-04")
    with pytest.raises(ValueError):
        analytics.previous_period("2026-03-05", "2026-03-01")


def test_compare_periods_math():
    cur = _sales_frame(["2026-01-02"], [30], price=2.0)  # rev 60, margin 24
    prev = _sales_frame(["2026-01-01"], [20], price=2.0)  # rev 40
    prev["margin"] = 10.0  # margin 25%
    c = analytics.compare_periods(cur, prev)
    assert c["revenue"]["delta"] == pytest.approx(20)
    assert c["revenue"]["delta_pct"] == pytest.approx(50)
    assert c["units"]["delta_pct"] == pytest.approx(50)
    assert c["avg_ticket"]["current"] == pytest.approx(2.0)
    assert c["margin_pct"]["delta"] == pytest.approx(40 - 25)
    empty = analytics.compare_periods(cur, prev.iloc[0:0])
    assert np.isnan(empty["revenue"]["delta_pct"])
    assert empty["revenue"]["previous"] == 0


def test_compare_by(sales):
    cur = data.filter_sales(sales, "2026-02-01", "2026-02-28")
    prev = data.filter_sales(sales, "2026-01-04", "2026-01-31")
    by_store = analytics.compare_by(cur, prev, "store")
    assert len(by_store) == len(data.STORES)
    assert by_store["revenue_cur"].sum() == pytest.approx(cur["revenue"].sum())
    assert by_store["revenue_prev"].sum() == pytest.approx(prev["revenue"].sum())
    assert np.allclose(by_store["revenue_delta"],
                       by_store["revenue_cur"] - by_store["revenue_prev"])
    assert by_store["revenue_delta"].is_monotonic_decreasing
    # category missing in previous period -> prev 0, delta % NaN
    by_cat = analytics.compare_by(cur, prev[prev["category"] != "Casa"], "category")
    casa = by_cat.set_index("category").loc["Casa"]
    assert casa["revenue_prev"] == 0 and np.isnan(casa["revenue_delta_pct"])


# ---------------- anomalies ----------------
def test_daily_revenue_complete_calendar():
    df = _sales_frame(["2026-01-01", "2026-01-01", "2026-01-03"], [1, 2, 4])
    s = analytics.daily_revenue(df)
    assert s.tolist() == [3.0, 0.0, 4.0]
    assert analytics.daily_revenue(df.iloc[0:0]).empty


def test_detect_anomalies_crafted_series():
    idx = pd.date_range("2026-01-01", periods=40, freq="D", name="date")
    rng = np.random.default_rng(0)
    s = pd.Series(100 + rng.normal(0, 2, 40), index=idx)
    s.iloc[25] = 160  # spike
    s.iloc[33] = 40  # drop
    an = analytics.detect_anomalies(s, window=10, k=3)
    assert len(an) == 40
    flagged = an[an["is_anomaly"]]
    assert flagged["date"].tolist() == [idx[25], idx[33]]
    assert flagged["direction"].tolist() == ["Picco", "Calo"]
    assert not an["is_anomaly"].iloc[:10].any()  # no baseline yet
    assert an["mean"].iloc[:10].isna().all()
    # a larger k flags nothing; constant series (sigma 0) flags nothing
    assert not analytics.detect_anomalies(s, window=10, k=50)["is_anomaly"].any()
    flat = pd.Series(5.0, index=idx)
    assert not analytics.detect_anomalies(flat, window=7, k=2)["is_anomaly"].any()
