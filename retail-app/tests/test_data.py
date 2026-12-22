import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import data  # noqa: E402


@pytest.fixture(scope="module")
def sales():
    return data.generate_sales(days=60)


def test_generation_is_deterministic(sales):
    again = data.generate_sales(days=60)
    pd.testing.assert_frame_equal(sales, again)
    other = data.generate_sales(seed=7, days=60)
    assert not sales["units"].equals(other["units"])


def test_shape_and_columns(sales):
    n_products = sum(len(v) for v in data.PRODUCTS.values())
    assert list(sales.columns) == data.SALES_COLUMNS
    assert len(sales) == 60 * len(data.STORES) * n_products
    assert (sales["units"] >= 0).all()
    assert np.allclose(sales["margin"], sales["revenue"] - sales["cost"], atol=0.011)


def test_default_covers_twelve_months():
    df = data.generate_sales()
    assert (df["date"].max() - df["date"].min()).days == data.DEFAULT_DAYS - 1


def test_filter_sales(sales):
    f = data.filter_sales(sales, "2026-01-10", "2026-01-20", regions=["Nord"], categories=["Casa"])
    assert f["date"].min() >= pd.Timestamp("2026-01-10")
    assert f["date"].max() <= pd.Timestamp("2026-01-20")
    assert set(f["region"]) == {"Nord"}
    assert set(f["category"]) == {"Casa"}
    assert len(data.filter_sales(sales)) == len(sales)


def test_kpis(sales):
    k = data.compute_kpis(sales)
    assert k["revenue"] == pytest.approx(sales["revenue"].sum())
    assert k["avg_ticket"] == pytest.approx(k["revenue"] / sales["transactions"].sum())
    assert 0 < k["gross_margin_pct"] < 100
    empty = data.compute_kpis(sales.iloc[0:0])
    assert empty["avg_ticket"] == 0 and empty["gross_margin_pct"] == 0


def test_aggregations_sum_to_total(sales):
    total = sales["revenue"].sum()
    assert data.revenue_trend(sales, "W")["revenue"].sum() == pytest.approx(total)
    cat = data.revenue_by_category(sales)
    assert cat["revenue"].sum() == pytest.approx(total)
    assert cat["revenue"].is_monotonic_decreasing
    perf = data.store_performance(sales)
    assert perf["revenue"].sum() == pytest.approx(total)
    assert perf["revenue_share_pct"].sum() == pytest.approx(100)
    top = data.top_products(sales, 5)
    assert len(top) == 5 and top["revenue"].is_monotonic_decreasing


def test_inventory_and_alerts(sales):
    inv = data.generate_inventory(sales)
    assert len(inv) == len(data.STORES) * sum(len(v) for v in data.PRODUCTS.values())
    alerts = data.low_stock_alerts(inv)
    assert len(alerts) > 0
    assert (alerts["stock_on_hand"] <= alerts["reorder_point"]).all()
    assert (alerts["suggested_order"] >= 0).all()
    assert alerts["days_of_cover"].is_monotonic_increasing
