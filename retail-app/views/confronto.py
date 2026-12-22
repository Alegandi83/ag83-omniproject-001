"""Confronto con il periodo precedente e rilevazione anomalie sul fatturato giornaliero."""

import plotly.graph_objects as go
import streamlit as st

import analytics
import common
from common import eur

sales, _ = common.load()
f = common.current_filters()

st.title("🔍 Confronto periodi & anomalie")

st.caption(common.period_caption(f))

st.sidebar.subheader("Anomalie")
window = st.sidebar.slider("Finestra media mobile (giorni)", 7, 56, 14)
k = st.sidebar.slider("Soglia k (deviazioni standard)", 1.0, 5.0, 2.5, step=0.5)

cur = f.apply(sales)  # whole selected period (used by the anomaly section)
if cur.empty:
    st.warning("Nessun dato per i filtri selezionati.")
    st.stop()

# ---------------- KPI comparison ----------------
st.subheader("Confronto KPI")
MODES = {
    analytics.COMPARE_FULL: "Intero periodo selezionato vs precedente",
    analytics.COMPARE_LAST_N: "Ultimi N giorni vs N precedenti",
}
mc, nc = st.columns([3, 1])
mode = mc.radio(
    "Finestra di confronto", list(MODES), format_func=MODES.get, horizontal=True
)
n_days = nc.number_input("N giorni", min_value=7, max_value=182, value=28, step=7)
win = analytics.comparison_windows(
    f.start, f.end, mode, int(n_days), sales["date"].min(), sales["date"].max()
)
if win.fell_back:
    why = (
        "non ci sono dati per il periodo precedente di pari durata"
        if win.fallback_reason == "no_previous_data"
        else "il periodo precedente di pari durata è disponibile solo in parte"
    )
    st.info(
        f"Confronto sull'intero periodo non disponibile: {why} (lo storico inizia il "
        f"{sales['date'].min():%d/%m/%Y}). Uso gli ultimi {win.days} giorni vs i "
        f"{win.days} precedenti."
    )
st.caption(
    f"Periodo corrente: {win.cur_start:%d/%m/%Y} – {win.cur_end:%d/%m/%Y} · "
    f"periodo precedente: {win.prev_start:%d/%m/%Y} – {win.prev_end:%d/%m/%Y}"
)


def _window(start, end):
    return common.Filters(
        start.date(), end.date(), f.regions, f.stores, f.categories
    ).apply(sales)


cmp_cur = _window(win.cur_start, win.cur_end)
prev = _window(win.prev_start, win.prev_end)
if prev.empty:
    st.info(
        "Nessun dato per il periodo precedente (fuori dallo storico disponibile): "
        "riduci N o l'intervallo date per abilitare il confronto."
    )
cmp = analytics.compare_periods(cmp_cur, prev)
has_prev = not prev.empty


def _delta(m: dict, fmt: str):
    """Delta text starting with its sign (st.metric colours on a leading '-')."""
    if not has_prev:
        return None
    abs_txt = fmt.format(m["delta"]).replace(",", ".")
    if m["delta_pct"] != m["delta_pct"]:  # NaN: previous value is zero
        return abs_txt
    return f"{m['delta_pct']:+.1f}% ({abs_txt})"


c1, c2, c3, c4 = st.columns(4)
c1.metric("Fatturato", eur(cmp["revenue"]["current"]), _delta(cmp["revenue"], "{:+,.0f} €"))
c2.metric("Unità vendute", common.fmt_int(cmp["units"]["current"]),
          _delta(cmp["units"], "{:+,.0f}"))
c3.metric("Scontrino medio", f"€ {cmp['avg_ticket']['current']:.2f}",
          _delta(cmp["avg_ticket"], "{:+.2f} €"))
c4.metric(
    "Margine lordo %", f"{cmp['margin_pct']['current']:.1f}%",
    f"{cmp['margin_pct']['delta']:+.1f} p.p." if has_prev else None,
)

if has_prev:
    cfg = {
        "revenue_cur": st.column_config.NumberColumn("Fatturato", format="€ %.0f"),
        "revenue_prev": st.column_config.NumberColumn("Fatturato prec.", format="€ %.0f"),
        "revenue_delta": st.column_config.NumberColumn("Δ Fatturato", format="€ %+.0f"),
        "revenue_delta_pct": st.column_config.NumberColumn("Δ Fatturato %", format="%+.1f%%"),
        "units_cur": st.column_config.NumberColumn("Unità", format="%.0f"),
        "units_prev": st.column_config.NumberColumn("Unità prec.", format="%.0f"),
        "units_delta_pct": st.column_config.NumberColumn("Δ Unità %", format="%+.1f%%"),
        "margin_pct_cur": st.column_config.NumberColumn("Margine %", format="%.1f%%"),
        "margin_pct_prev": st.column_config.NumberColumn("Margine % prec.", format="%.1f%%"),
        "margin_pct_delta_pp": st.column_config.NumberColumn("Δ Margine (p.p.)", format="%+.1f"),
    }
    left, right = st.columns(2)
    left.markdown("**Per negozio**")
    left.dataframe(analytics.compare_by(cmp_cur, prev, "store"), hide_index=True,
                   column_config={"store": "Negozio", **cfg})
    right.markdown("**Per categoria**")
    right.dataframe(analytics.compare_by(cmp_cur, prev, "category"), hide_index=True,
                    column_config={"category": "Categoria", **cfg})

# ---------------- Anomalies ----------------
st.subheader("Anomalie sul fatturato giornaliero")
daily = analytics.daily_revenue(cur)
if len(daily) <= window:
    st.info(
        f"Storico insufficiente per la rilevazione: servono più di {window} giorni "
        f"(selezionati {len(daily)}). Amplia l'intervallo o riduci la finestra."
    )
    st.stop()

an = analytics.detect_anomalies(daily, window=window, k=k)
fig = go.Figure()
fig.add_scatter(
    x=an["date"], y=an["upper"], mode="lines", line={"width": 0}, showlegend=False,
    hoverinfo="skip",
)
fig.add_scatter(
    x=an["date"], y=an["lower"], mode="lines", line={"width": 0}, fill="tonexty",
    fillcolor="rgba(37,125,224,0.12)", name=f"Banda ±{k:g}σ", hoverinfo="skip",
)
fig.add_scatter(
    x=an["date"], y=an["revenue"], mode="lines", name="Fatturato",
    line={"color": common.COLOR_PRIMARY, "width": 2},
)
fig.add_scatter(
    x=an["date"], y=an["mean"], mode="lines", name=f"Media mobile {window} gg",
    line={"color": "gray", "width": 2, "dash": "dot"},
)
flag = an[an["is_anomaly"]]
fig.add_scatter(
    x=flag["date"], y=flag["revenue"], mode="markers", name="Anomalia",
    marker={"color": common.COLOR_ALERT, "size": 11, "symbol": "x"},
    customdata=flag[["direction", "zscore"]],
    hovertemplate="%{x|%d/%m/%Y}<br>€ %{y:,.0f}<br>%{customdata[0]} (z=%{customdata[1]:.1f})"
    "<extra></extra>",
)
fig.update_layout(
    title="Fatturato giornaliero con banda di controllo",
    xaxis_title="Data", yaxis_title="Fatturato (€)", hovermode="x unified",
)
st.plotly_chart(fig)

st.caption(f"{len(flag)} giorni anomali su {int(an['mean'].notna().sum())} valutati.")
if flag.empty:
    st.info("Nessuna anomalia rilevata con i parametri correnti.")
else:
    st.dataframe(
        flag[["date", "revenue", "mean", "lower", "upper", "zscore", "direction"]],
        hide_index=True,
        column_config={
            "date": st.column_config.DateColumn("Data", format="DD/MM/YYYY"),
            "revenue": st.column_config.NumberColumn("Fatturato", format="€ %.0f"),
            "mean": st.column_config.NumberColumn("Media mobile", format="€ %.0f"),
            "lower": st.column_config.NumberColumn("Limite inferiore", format="€ %.0f"),
            "upper": st.column_config.NumberColumn("Limite superiore", format="€ %.0f"),
            "zscore": st.column_config.NumberColumn("z-score", format="%+.2f"),
            "direction": "Tipo",
        },
    )
