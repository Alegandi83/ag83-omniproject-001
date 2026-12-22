"""Previsione domanda & riordino per prodotto x negozio."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import analytics
import common

sales, inventory = common.load()
f = common.current_filters()

st.title("📈 Previsione domanda & riordino")
st.caption(
    common.period_caption(f)
    + " · storico usato fino alla data di fine; giacenze = snapshot attuale di magazzino."
)

st.sidebar.subheader("Parametri previsione")
horizon = st.sidebar.slider("Orizzonte previsione (giorni)", 7, 28, 14)
lead_time = st.sidebar.slider("Lead time fornitore (giorni)", 1, 21, 5)
review_days = st.sidebar.slider("Periodo di revisione ordini (giorni)", 0, 14, 7)
service_level = st.sidebar.select_slider(
    "Livello di servizio",
    options=[0.80, 0.85, 0.90, 0.95, 0.975, 0.99],
    value=0.95,
    format_func=lambda v: f"{v:.1%}".replace(".", ","),
)

hist = f.apply(sales)
n_days = analytics.history_days(hist)
if hist.empty:
    st.warning("Nessun dato per i filtri selezionati.")
    st.stop()
if n_days < analytics.MIN_HISTORY_DAYS:
    st.info(
        f"Storico insufficiente: servono almeno {analytics.MIN_HISTORY_DAYS} giorni "
        f"(selezionati {n_days}). Amplia l'intervallo date."
    )
    st.stop()

matrix = analytics.daily_units_matrix(hist)
forecast = analytics.forecast_demand(matrix, horizon)

with st.expander("ℹ️ Metodo"):
    st.markdown(
        "- **Previsione** = livello × indice giorno della settimana. Il *livello* è la media "
        "delle ultime 4 settimane (bilanciata per giorno della settimana); l'*indice* è il "
        "rapporto tra la media di ciascun giorno della settimana nelle ultime 8 settimane "
        "e la media complessiva.\n"
        "- **Scorta di sicurezza** = z(livello di servizio) × σ domanda giornaliera × "
        "√(lead time + revisione).\n"
        "- **Punto di riordino** = domanda prevista nel lead time + z × σ × √lead time. "
        "Se la giacenza è ≤ punto di riordino si ordina fino a: domanda prevista su "
        "(lead time + revisione) + scorta di sicurezza."
    )

# ---------------- Chart for one SKU / store ----------------
stores = sorted(matrix.columns.get_level_values("store").unique())
c1, c2 = st.columns(2)
store = c1.selectbox("Negozio", stores)
products = sorted(
    p for s, _, _, p in matrix.columns if s == store
)
product = c2.selectbox("Prodotto", products)
col = next(c for c in matrix.columns if c[0] == store and c[3] == product)

past = matrix[col].iloc[-56:]
fut = forecast[col]
fig = go.Figure()
fig.add_scatter(
    x=past.index, y=past.values, name="Storico", mode="lines",
    line={"color": common.COLOR_PRIMARY, "width": 2},
)
fig.add_scatter(
    x=fut.index, y=fut.values, name="Previsione", mode="lines+markers",
    line={"color": common.COLOR_SECONDARY, "width": 2, "dash": "dash"}, marker={"size": 8},
)
fig.update_layout(
    title=f"Domanda giornaliera: {product} · {store}",
    xaxis_title="Data", yaxis_title="Unità", hovermode="x unified",
)
st.plotly_chart(fig)

m1, m2, m3 = st.columns(3)
m1.metric("Media storica (28 gg)", f"{past.iloc[-28:].mean():.1f} u/giorno")
m2.metric(f"Domanda prevista ({horizon} gg)", common.fmt_int(fut.sum()))
inv_row = inventory[(inventory["store"] == store) & (inventory["product"] == product)]
m3.metric(
    "Giacenza attuale",
    common.fmt_int(inv_row["stock_on_hand"].iloc[0]) if not inv_row.empty else "n.d.",
)

# ---------------- Reorder table ----------------
st.subheader("Piano di riordino")
plan = analytics.reorder_plan(
    matrix, f.apply(inventory, dates=False), horizon, lead_time, service_level, review_days
)
only_reorder = st.checkbox("Mostra solo articoli da riordinare", value=False)
view = plan[plan["to_reorder"]] if only_reorder else plan
st.caption(
    f"{int(plan['to_reorder'].sum())} articoli su {len(plan)} da riordinare · "
    f"ordine totale suggerito: {common.fmt_int(plan['suggested_order'].sum())} unità."
)
st.dataframe(
    view,
    hide_index=True,
    column_config={
        "store": "Negozio",
        "region": "Regione",
        "category": "Categoria",
        "product": "Prodotto",
        "demand_horizon": st.column_config.NumberColumn(
            f"Domanda prevista {horizon} gg", format="%.1f"
        ),
        "demand_lead_time": st.column_config.NumberColumn("Domanda nel lead time", format="%.1f"),
        "safety_stock": st.column_config.NumberColumn("Scorta di sicurezza", format="%.1f"),
        "reorder_point": st.column_config.NumberColumn("Punto di riordino", format="%.1f"),
        "stock_on_hand": "Giacenza",
        "to_reorder": st.column_config.CheckboxColumn("Da riordinare"),
        "suggested_order": "Ordine suggerito",
    },
)
export = view.rename(
    columns={
        "store": "negozio", "region": "regione", "category": "categoria", "product": "prodotto",
        "demand_horizon": f"domanda_prevista_{horizon}gg", "demand_lead_time": "domanda_lead_time",
        "safety_stock": "scorta_sicurezza", "reorder_point": "punto_riordino",
        "stock_on_hand": "giacenza", "to_reorder": "da_riordinare",
        "suggested_order": "ordine_suggerito",
    }
)
common.download_csv(export, f"piano_riordino_{pd.Timestamp(f.end):%Y%m%d}.csv")
