"""Analisi ABC (contributo al fatturato) / XYZ (variabilità della domanda)."""

import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

import analytics
import common

sales, _ = common.load()
f = common.current_filters()

st.title("🧮 Analisi ABC/XYZ prodotti")
st.caption(common.period_caption(f))

st.sidebar.subheader("Soglie ABC/XYZ")
a_thr, b_thr = st.sidebar.slider(
    "Soglie ABC (% fatturato cumulato)", 50, 99, (80, 95),
    help="A fino alla prima soglia, B fino alla seconda, C oltre.",
)
x_thr, y_thr = st.sidebar.slider(
    "Soglie XYZ (CV unità settimanali)", 0.0, 1.0, (0.10, 0.25), step=0.01,
    help="X se CV ≤ prima soglia, Y se ≤ seconda, Z oltre.",
)

df = f.apply(sales)
if df.empty or df["revenue"].sum() <= 0:
    st.warning("Nessun dato (o fatturato nullo) per i filtri selezionati.")
    st.stop()

table = analytics.abc_xyz(df, a_thr, b_thr, x_thr, y_thr)
xyz_ok = table["xyz"].notna().any()
if not xyz_ok:
    st.info(
        "Storico insufficiente per l'analisi XYZ: servono almeno 2 settimane complete "
        "(lun–dom) nel periodo. Viene mostrata solo l'analisi ABC."
    )

# ---------------- Pareto ----------------
fig = go.Figure()
fig.add_bar(
    x=table["product"], y=table["share_pct"], name="Quota fatturato %",
    marker_color=common.COLOR_PRIMARY,
    customdata=table[["abc", "revenue"]],
    hovertemplate="%{x}<br>Quota %{y:.1f}%<br>Classe %{customdata[0]}"
    "<br>Fatturato € %{customdata[1]:,.0f}<extra></extra>",
)
fig.add_scatter(
    x=table["product"], y=table["cum_share_pct"], name="Quota cumulata %",
    mode="lines+markers", line={"color": common.COLOR_SECONDARY, "width": 2}, marker={"size": 8},
    hovertemplate="%{x}<br>Cumulata %{y:.1f}%<extra></extra>",
)
for thr, label in [(a_thr, "A"), (b_thr, "B")]:
    fig.add_hline(y=thr, line_dash="dot", line_color="gray", annotation_text=f"Soglia {label} {thr}%")
fig.update_layout(
    title="Pareto del fatturato per prodotto", yaxis_title="% fatturato",
    yaxis_range=[0, 105], xaxis_title="Prodotto", bargap=0.15,
)
st.plotly_chart(fig)

# ---------------- Matrix ----------------
if xyz_ok:
    st.subheader("Matrice ABC/XYZ")
    counts = analytics.abc_xyz_matrix(table, "count")
    revenue = analytics.abc_xyz_matrix(table, "revenue")
    left, right = st.columns(2)
    labels = {"x": "XYZ (variabilità)", "y": "ABC (valore)", "color": ""}
    left.plotly_chart(
        px.imshow(counts, text_auto=True, color_continuous_scale="Blues", labels=labels,
                  title="Numero di prodotti"),
    )
    right.plotly_chart(
        px.imshow(revenue, text_auto=",.0f", color_continuous_scale="Blues", labels=labels,
                  title="Fatturato (€)"),
    )

# ---------------- Table ----------------
st.subheader("Classificazione prodotti")
cols = ["product", "category", "revenue", "share_pct", "cum_share_pct", "abc",
        "mean_weekly_units", "cv", "xyz", "class", "action"]
st.dataframe(
    table[cols],
    hide_index=True,
    column_config={
        "product": "Prodotto",
        "category": "Categoria",
        "revenue": st.column_config.NumberColumn("Fatturato", format="€ %.0f"),
        "share_pct": st.column_config.NumberColumn("Quota %", format="%.1f%%"),
        "cum_share_pct": st.column_config.NumberColumn("Quota cumulata %", format="%.1f%%"),
        "abc": "ABC",
        "mean_weekly_units": st.column_config.NumberColumn("Unità/settimana", format="%.0f"),
        "cv": st.column_config.NumberColumn("CV settimanale", format="%.2f"),
        "xyz": "XYZ",
        "class": "Classe",
        "action": "Azione consigliata",
    },
)
export = table[cols].rename(
    columns={
        "product": "prodotto", "category": "categoria", "revenue": "fatturato",
        "share_pct": "quota_pct", "cum_share_pct": "quota_cumulata_pct",
        "mean_weekly_units": "unita_settimana", "cv": "cv_settimanale",
        "class": "classe", "action": "azione_consigliata",
    }
)
common.download_csv(export, "analisi_abc_xyz.csv")
