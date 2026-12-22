"""Synthetic retail dataset generation and aggregation helpers.

Everything is deterministic (seeded) and self-contained: no warehouse,
Unity Catalog or network access is required.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

DEFAULT_SEED = 42
DEFAULT_START = "2026-01-01"
DEFAULT_DAYS = 365

STORES = {
    "Milano Centro": "Nord",
    "Torino Lingotto": "Nord",
    "Bologna Fiera": "Centro",
    "Firenze Novoli": "Centro",
    "Roma Eur": "Centro",
    "Napoli Vomero": "Sud",
    "Bari Japigia": "Sud",
    "Palermo Libertà": "Isole",
}

# category -> list of (product, unit price EUR, unit cost EUR)
PRODUCTS = {
    "Alimentari": [
        ("Pasta di semola 1kg", 1.9, 1.1),
        ("Olio EVO 1L", 9.5, 6.2),
        ("Caffè macinato 250g", 4.2, 2.4),
        ("Passata di pomodoro", 1.4, 0.7),
    ],
    "Bevande": [
        ("Acqua minerale 6x1.5L", 3.2, 1.6),
        ("Vino rosso DOC", 8.9, 4.8),
        ("Succo d'arancia 1L", 2.5, 1.3),
    ],
    "Casa": [
        ("Detersivo lavatrice", 7.9, 4.1),
        ("Carta casa 4 rotoli", 3.6, 1.9),
        ("Set piatti", 24.9, 12.0),
    ],
    "Elettronica": [
        ("Cuffie Bluetooth", 49.0, 31.0),
        ("Power bank 10000mAh", 29.0, 17.5),
        ("Lampadina LED smart", 14.9, 8.0),
    ],
    "Abbigliamento": [
        ("T-shirt cotone", 12.9, 5.5),
        ("Felpa con cappuccio", 34.9, 16.0),
        ("Calzini (3 paia)", 8.9, 3.2),
    ],
}

# Product popularity follows a Zipf-Mandelbrot law,
# weight = 1 / (rank + POPULARITY_OFFSET) ** POPULARITY_EXPONENT, with ranks shuffled
# by the seed, so revenue is concentrated on a minority of products.
POPULARITY_OFFSET = 3.0
POPULARITY_EXPONENT = 2.2
# Weekly demand volatility tiers (sigma of a mean-1 lognormal weekly shock shared by
# all stores), one per product: stable, variable and erratic/promotional. Tiers are
# assigned by a jittered popularity rank, so best sellers tend to be steadier.
VOLATILITY_TIERS = (
    0.05, 0.08, 0.10, 0.15, 0.20, 0.25, 0.30, 0.35,
    0.55, 0.65, 0.75, 0.85, 0.95, 1.05, 1.15, 1.25,
)
VOLATILITY_RANK_JITTER = 6.0
MAX_WEEKLY_SHOCK = 4.0

SALES_COLUMNS = [
    "date", "store", "region", "category", "product",
    "units", "transactions", "revenue", "cost", "margin",
]


def generate_sales(
    seed: int = DEFAULT_SEED, start: str = DEFAULT_START, days: int = DEFAULT_DAYS
) -> pd.DataFrame:
    """Daily sales per store x product with weekly/annual seasonality.

    Each product has a popularity weight (Zipf-Mandelbrot, mean 1) and a weekly
    volatility: a mean-1 lognormal shock per (calendar week, product) with a
    product-specific sigma drawn from VOLATILITY_TIERS (capped at
    MAX_WEEKLY_SHOCK). Deterministic for a given seed.
    """
    rng = np.random.default_rng(seed)
    dates = pd.date_range(start, periods=days, freq="D")
    products = [
        (cat, name, price, cost)
        for cat, items in PRODUCTS.items()
        for name, price, cost in items
    ]
    stores = list(STORES.items())

    n_d, n_s, n_p = len(dates), len(stores), len(products)
    store_factor = rng.uniform(0.7, 1.4, size=n_s)
    base_units = np.array([max(2.0, 120.0 / p[2]) for p in products])
    ranks = rng.permutation(n_p) + 1
    popularity = 1.0 / (ranks + POPULARITY_OFFSET) ** POPULARITY_EXPONENT
    popularity /= popularity.mean()
    tiers = np.resize(np.sort(np.array(VOLATILITY_TIERS)), n_p)
    jittered = ranks + rng.uniform(0, VOLATILITY_RANK_JITTER, size=n_p)
    sigma = np.empty(n_p)
    sigma[np.argsort(jittered)] = np.sort(tiers)

    dow = dates.day_of_week.to_numpy()
    weekly = np.where(dow >= 5, 1.35, 1.0)
    doy = dates.day_of_year.to_numpy()
    annual = 1.0 + 0.15 * np.sin(2 * np.pi * (doy - 80) / 365.0)
    december = np.where(dates.month.to_numpy() == 12, 1.25, 1.0)
    day_factor = weekly * annual * december

    week_id = (np.arange(n_d) + dow[0]) // 7  # Mon-Sun calendar weeks
    z = rng.standard_normal((week_id[-1] + 1, n_p))
    shock = np.minimum(np.exp(sigma * z - sigma**2 / 2), MAX_WEEKLY_SHOCK)[week_id]

    lam = (
        day_factor[:, None, None]
        * store_factor[None, :, None]
        * (base_units * popularity)[None, None, :]
        * shock[:, None, :]
    )
    units = rng.poisson(lam)
    discount = rng.uniform(0.9, 1.0, size=units.shape)

    price = np.array([p[2] for p in products])[None, None, :]
    unit_cost = np.array([p[3] for p in products])[None, None, :]
    revenue = np.round(units * price * discount, 2)
    cost = np.round(units * unit_cost, 2)
    # roughly 1 receipt line every ~2.5 units
    transactions = np.ceil(units / rng.uniform(1.8, 3.2, size=units.shape)).astype(int)

    idx = pd.MultiIndex.from_product(
        [range(n_d), range(n_s), range(n_p)], names=["d", "s", "p"]
    )
    d_i, s_i, p_i = (idx.get_level_values(k).to_numpy() for k in ("d", "s", "p"))
    df = pd.DataFrame(
        {
            "date": dates[d_i],
            "store": [stores[i][0] for i in s_i],
            "region": [stores[i][1] for i in s_i],
            "category": [products[i][0] for i in p_i],
            "product": [products[i][1] for i in p_i],
            "units": units.ravel(),
            "transactions": transactions.ravel(),
            "revenue": revenue.ravel(),
            "cost": cost.ravel(),
        }
    )
    df["margin"] = (df["revenue"] - df["cost"]).round(2)
    return df[SALES_COLUMNS]


def generate_inventory(sales: pd.DataFrame, seed: int = DEFAULT_SEED) -> pd.DataFrame:
    """Current stock per store x product, with reorder point from recent demand."""
    rng = np.random.default_rng(seed + 1)
    last_date = sales["date"].max()
    recent = sales[sales["date"] > last_date - pd.Timedelta(days=28)]
    demand = (
        recent.groupby(["store", "region", "category", "product"], as_index=False)["units"]
        .sum()
        .rename(columns={"units": "units_28d"})
    )
    demand["avg_daily_units"] = (demand["units_28d"] / 28.0).round(2)
    # Reorder point = 7 days of cover (lead time + safety stock)
    demand["reorder_point"] = np.ceil(demand["avg_daily_units"] * 7).astype(int)
    cover_days = rng.uniform(1.0, 30.0, size=len(demand))
    demand["stock_on_hand"] = np.floor(demand["avg_daily_units"] * cover_days).astype(int)
    demand["days_of_cover"] = np.where(
        demand["avg_daily_units"] > 0,
        (demand["stock_on_hand"] / demand["avg_daily_units"]).round(1),
        np.inf,
    )
    return demand.drop(columns=["units_28d"])


def filter_sales(
    df: pd.DataFrame,
    start=None,
    end=None,
    regions=None,
    stores=None,
    categories=None,
) -> pd.DataFrame:
    """Filter by inclusive date range and optional region/store/category lists."""
    mask = pd.Series(True, index=df.index)
    if start is not None:
        mask &= df["date"] >= pd.Timestamp(start)
    if end is not None:
        mask &= df["date"] <= pd.Timestamp(end)
    if regions:
        mask &= df["region"].isin(regions)
    if stores:
        mask &= df["store"].isin(stores)
    if categories:
        mask &= df["category"].isin(categories)
    return df[mask]


def compute_kpis(df: pd.DataFrame) -> dict:
    revenue = float(df["revenue"].sum())
    units = int(df["units"].sum())
    transactions = int(df["transactions"].sum())
    margin = float(df["margin"].sum())
    return {
        "revenue": revenue,
        "units": units,
        "transactions": transactions,
        "avg_ticket": revenue / transactions if transactions else 0.0,
        "gross_margin_pct": 100.0 * margin / revenue if revenue else 0.0,
    }


def revenue_trend(df: pd.DataFrame, freq: str = "W") -> pd.DataFrame:
    """Revenue/margin over time, resampled to `freq` (D, W, MS)."""
    out = (
        df.set_index("date")[["revenue", "margin", "units"]]
        .resample(freq)
        .sum()
        .reset_index()
    )
    return out


def revenue_by_category(df: pd.DataFrame) -> pd.DataFrame:
    out = df.groupby("category", as_index=False)[["revenue", "margin", "units"]].sum()
    out["margin_pct"] = (100 * out["margin"] / out["revenue"]).where(out["revenue"] > 0, 0.0)
    return out.sort_values("revenue", ascending=False, ignore_index=True)


def top_products(df: pd.DataFrame, n: int = 10) -> pd.DataFrame:
    out = df.groupby(["product", "category"], as_index=False)[["revenue", "units"]].sum()
    return out.nlargest(n, "revenue").reset_index(drop=True)


def store_performance(df: pd.DataFrame) -> pd.DataFrame:
    out = df.groupby(["region", "store"], as_index=False)[
        ["revenue", "margin", "units", "transactions"]
    ].sum()
    out["avg_ticket"] = (out["revenue"] / out["transactions"]).where(out["transactions"] > 0, 0.0)
    out["margin_pct"] = (100 * out["margin"] / out["revenue"]).where(out["revenue"] > 0, 0.0)
    total = out["revenue"].sum()
    out["revenue_share_pct"] = 100 * out["revenue"] / total if total else 0.0
    return out.sort_values("revenue", ascending=False, ignore_index=True)


def low_stock_alerts(inventory: pd.DataFrame) -> pd.DataFrame:
    """Items at or below reorder point, with suggested order qty (to 21 days cover)."""
    low = inventory[inventory["stock_on_hand"] <= inventory["reorder_point"]].copy()
    target = np.ceil(low["avg_daily_units"] * 21).astype(int)
    low["suggested_order"] = (target - low["stock_on_hand"]).clip(lower=0)
    return low.sort_values("days_of_cover", ignore_index=True)
