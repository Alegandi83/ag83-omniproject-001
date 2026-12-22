"""Retail Insights — Databricks App (Streamlit + Plotly) on synthetic data.

Entrypoint of a multipage app: renders the shared sidebar filters once, then
runs the selected page from `views/`.
"""

import streamlit as st

import common

st.set_page_config(page_title="Retail Insights", page_icon="🛒", layout="wide")

pages = [
    st.Page("views/panoramica.py", title="Panoramica", icon="🛒", default=True),
    st.Page("views/previsione.py", title="Previsione domanda & riordino", icon="📈"),
    st.Page("views/abc_xyz.py", title="Analisi ABC/XYZ prodotti", icon="🧮"),
    st.Page("views/confronto.py", title="Confronto periodi & anomalie", icon="🔍"),
]
pg = st.navigation(pages)

sales, _ = common.load()
common.render_sidebar_filters(sales)
st.sidebar.caption("Dati sintetici generati in-app (seed fisso).")

pg.run()
