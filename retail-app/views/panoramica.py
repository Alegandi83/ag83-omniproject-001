"""Panoramica: KPI, trend, categorie, top prodotti, negozi e alert sotto-scorta."""

import plotly.express as px
import streamlit as st

import common
import data
from common import eur

sales, inventory = common.load()
f = common.current_filters()
start, end = f.start, f.end
regions, stores, categories = f.regions, f.stores, f.categories

# Page-specific sidebar controls (shared filters are rendered by app.py)
top_n = st.sidebar.slider("Top N prodotti", 5, 16, 10)
granularity = st.sidebar.radio("Granularità trend", ["Giorno", "Settimana", "Mese"], index=1)

df = f.apply(sales)

st.title("🛒 Retail Insights")
st.caption(common.period_caption(f, len(df)))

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
