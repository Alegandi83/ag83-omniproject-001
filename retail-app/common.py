"""Shared Streamlit helpers: cached data, sidebar filters, formatting, CSV export."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

import pandas as pd
import streamlit as st

import data

FILTERS_KEY = "_retail_filters"

# Reference categorical slots (blue, orange) + red for anomalies.
COLOR_PRIMARY = "#257de0"
COLOR_SECONDARY = "#f47230"
COLOR_ALERT = "#ec4647"


@dataclass(frozen=True)
class Filters:
    start: date
    end: date
    regions: list = field(default_factory=list)
    stores: list = field(default_factory=list)
    categories: list = field(default_factory=list)

    def apply(self, df: pd.DataFrame, dates: bool = True) -> pd.DataFrame:
        """Apply the filters; `dates=False` keeps only the dimension filters."""
        start, end = (self.start, self.end) if dates else (None, None)
        return data.filter_sales(df, start, end, self.regions, self.stores, self.categories)


@st.cache_data
def load():
    sales = data.generate_sales()
    inventory = data.generate_inventory(sales)
    return sales, inventory


def render_sidebar_filters(sales: pd.DataFrame) -> Filters:
    """Render the shared filters (period, region, store, category) in the sidebar."""
    st.sidebar.header("Filtri")
    min_d, max_d = sales["date"].min().date(), sales["date"].max().date()
    date_sel = st.sidebar.date_input(
        "Intervallo date", value=(min_d, max_d), min_value=min_d, max_value=max_d
    )
    start, end = (
        date_sel if isinstance(date_sel, tuple) and len(date_sel) == 2 else (min_d, max_d)
    )
    regions = st.sidebar.multiselect("Regione", sorted(sales["region"].unique()))
    store_opts = sorted(
        sales.loc[sales["region"].isin(regions), "store"].unique()
        if regions
        else sales["store"].unique()
    )
    stores = st.sidebar.multiselect("Negozio", store_opts)
    categories = st.sidebar.multiselect("Categoria", sorted(sales["category"].unique()))
    filters = Filters(start, end, list(regions), list(stores), list(categories))
    st.session_state[FILTERS_KEY] = filters
    return filters


def current_filters() -> Filters:
    """Filters rendered by the entrypoint; renders them if the page runs standalone."""
    filters = st.session_state.get(FILTERS_KEY)
    if filters is None:
        filters = render_sidebar_filters(load()[0])
    return filters


def eur(x: float) -> str:
    return f"€ {x:,.0f}".replace(",", ".")


def fmt_int(x: float) -> str:
    return f"{x:,.0f}".replace(",", ".")


def period_caption(f: Filters, rows: int | None = None) -> str:
    text = f"Periodo: {f.start:%d/%m/%Y} – {f.end:%d/%m/%Y}"
    if rows is not None:
        text += f" · {rows:,} righe di vendita".replace(",", ".")
    return text


def download_csv(df: pd.DataFrame, filename: str, label: str = "⬇️ Scarica CSV") -> None:
    st.download_button(
        label,
        df.to_csv(index=False).encode("utf-8"),
        file_name=filename,
        mime="text/csv",
    )
