"""Retail Insights — Databricks App (Streamlit + Plotly) on synthetic data."""

import plotly.express as px
import streamlit as st

import data

st.set_page_config(page_title="Retail Insights", page_icon="🛒", layout="wide")


@st.cache_data
def load():
    sales = data.generate_sales()
    inventory = data.generate_inventory(sales)
    return sales, inventory


def eur(x: float) -> str:
    return f"€ {x:,.0f}".replace(",", ".")


sales, inventory = load()

# ---------------- Sidebar filters ----------------
st.sidebar.header("Filtri")
min_d, max_d = sales["date"].min().date(), sales["date"].max().date()
date_sel = st.sidebar.date_input(
    "Intervallo date", value=(min_d, max_d), min_value=min_d, max_value=max_d
)
start, end = (date_sel if isinstance(date_sel, tuple) and len(date_sel) == 2 else (min_d, max_d))

regions = st.sidebar.multiselect("Regione", sorted(sales["region"].unique()))
store_opts = sorted(
    sales.loc[sales["region"].isin(regions), "store"].unique() if regions else sales["store"].unique()
)
stores = st.sidebar.multiselect("Negozio", store_opts)
categories = st.sidebar.multiselect("Categoria", sorted(sales["category"].unique()))
top_n = st.sidebar.slider("Top N prodotti", 5, 16, 10)
granularity = st.sidebar.radio("Granularità trend", ["Giorno", "Settimana", "Mese"], index=1)
st.sidebar.caption("Dati sintetici generati in-app (seed fisso).")

df = data.filter_sales(sales, start, end, regions, stores, categories)

st.title("🛒 Retail Insights")
st.caption(f"Periodo: {start:%d/%m/%Y} – {end:%d/%m/%Y} · {len(df):,} righe di vendita".replace(",", "."))

if df.empty:
    st.warning("Nessun dato per i filtri selezionati.")
    st.stop()

# ---------------- KPI row ----------------
k = data.compute_kpis(df)
c1, c2, c3, c4 = st.columns(4)
c1.metric("Fatturato", eur(k["revenue"]))
c2.metric("Unità vendute", f"{k['units']:,}".replace(",", "."))
c3.metric("Scontrino medio", f"€ {k['avg_ticket']:.2f}")
c4.metric("Margine lordo %", f"{k['gross_margin_pct']:.1f}%")

# ---------------- Trend ----------------
freq = {"Giorno": "D", "Settimana": "W", "Mese": "MS"}[granularity]
trend = data.revenue_trend(df, freq)
fig = px.line(
    trend, x="date", y=["revenue", "margin"],
    labels={"date": "Data", "value": "€", "variable": "Metrica"},
    title="Andamento fatturato e margine",
)
fig.for_each_trace(lambda t: t.update(name={"revenue": "Fatturato", "margin": "Margine"}[t.name]))
st.plotly_chart(fig)

# ---------------- Category / Top products ----------------
left, right = st.columns(2)
cat = data.revenue_by_category(df)
fig_cat = px.bar(
    cat, x="category", y="revenue", color="margin_pct", color_continuous_scale="Blues",
    labels={"category": "Categoria", "revenue": "Fatturato (€)", "margin_pct": "Margine %"},
    title="Fatturato per categoria",
)
left.plotly_chart(fig_cat)

top = data.top_products(df, top_n)
fig_top = px.bar(
    top.sort_values("revenue"), x="revenue", y="product", orientation="h", color="category",
    labels={"product": "Prodotto", "revenue": "Fatturato (€)", "category": "Categoria"},
    title=f"Top {top_n} prodotti per fatturato",
)
right.plotly_chart(fig_top)

# ---------------- Store performance ----------------
st.subheader("Performance negozi")
perf = data.store_performance(df)
st.dataframe(
    perf,
    hide_index=True,
    column_config={
        "region": "Regione",
        "store": "Negozio",
        "revenue": st.column_config.NumberColumn("Fatturato", format="€ %.0f"),
        "margin": st.column_config.NumberColumn("Margine", format="€ %.0f"),
        "units": st.column_config.NumberColumn("Unità"),
        "transactions": st.column_config.NumberColumn("Scontrini"),
        "avg_ticket": st.column_config.NumberColumn("Scontrino medio", format="€ %.2f"),
        "margin_pct": st.column_config.NumberColumn("Margine %", format="%.1f%%"),
        "revenue_share_pct": st.column_config.ProgressColumn(
            "Quota fatturato", format="%.1f%%", min_value=0, max_value=100
        ),
    },
)

# ---------------- Low stock ----------------
st.subheader("⚠️ Alert sotto-scorta / riordino")
inv = data.filter_sales(inventory, regions=regions, stores=stores, categories=categories)
alerts = data.low_stock_alerts(inv)
st.caption(
    f"{len(alerts)} articoli su {len(inv)} sono al di sotto del punto di riordino "
    "(7 giorni di copertura). Quantità suggerita per arrivare a 21 giorni."
)
st.dataframe(
    alerts,
    hide_index=True,
    column_config={
        "store": "Negozio",
        "region": "Regione",
        "category": "Categoria",
        "product": "Prodotto",
        "avg_daily_units": st.column_config.NumberColumn("Domanda media/giorno", format="%.1f"),
        "reorder_point": "Punto di riordino",
        "stock_on_hand": "Giacenza",
        "days_of_cover": st.column_config.NumberColumn("Giorni copertura", format="%.1f"),
        "suggested_order": "Ordine suggerito",
    },
)
