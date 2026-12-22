# Retail Insights — Databricks App

Dashboard Streamlit + Plotly per il dominio **Retail**, deployata come Databricks App
(`ag83-retail-insights`).

L'app genera in memoria un **dataset sintetico deterministico** (seed fisso): 12 mesi di
vendite giornaliere per 8 negozi in 4 regioni (Nord, Centro, Sud, Isole), 5 categorie e 16
prodotti, con unità, scontrini, fatturato, costo, margine e giacenze di magazzino.
Non richiede SQL warehouse, Unity Catalog né permessi aggiuntivi.

## Pagine

App multipagina (`st.navigation` / `st.Page`). `app.py` è l'entrypoint: imposta la pagina,
disegna una sola volta i **filtri condivisi** in sidebar (intervallo date, regione, negozio,
categoria, tramite `common.render_sidebar_filters`) e poi esegue la pagina selezionata. Ogni
pagina legge i filtri con `common.current_filters()` e aggiunge in sidebar solo i propri
parametri.

### 🛒 Panoramica
Dashboard originale, comportamento invariato.
- **Parametri pagina:** Top N, granularità trend.
- **KPI:** fatturato, unità vendute, scontrino medio, margine lordo %.
- **Grafici:** trend fatturato/margine (giorno/settimana/mese), fatturato per categoria,
  top N prodotti.
- **Tabella performance negozi:** fatturato, margine, scontrini, scontrino medio, quota.
- **Alert sotto-scorta:** articoli con giacenza ≤ punto di riordino (7 giorni di copertura),
  con quantità d'ordine suggerita per arrivare a 21 giorni.

### 📈 Previsione domanda & riordino
Previsione giornaliera per **prodotto × negozio** su un orizzonte di 7–28 giorni.
- **Metodo (spiegabile, solo numpy/pandas):** `previsione(g) = livello × indice[giorno settimana]`.
  - *livello* = media delle ultime 4 settimane, bilanciata per giorno della settimana
    (media delle medie per giorno), così le settimane parziali non introducono distorsioni;
  - *indice* = media di ciascun giorno della settimana nelle ultime 8 settimane / media
    complessiva (1 se il giorno manca o la domanda è nulla). Deterministico e sempre ≥ 0.
- **Riordino (revisione periodica, order-up-to):** con lead time *L*, periodo di revisione *R*
  e livello di servizio (z = quantile normale):
  - scorta di sicurezza `SS = z · σ · √(L+R)`, σ = deviazione standard della domanda
    giornaliera degli ultimi 28 giorni;
  - punto di riordino `ROP = domanda prevista su L + z · σ · √L`;
  - se giacenza ≤ ROP: `ordine = ⌈domanda prevista su (L+R) + SS − giacenza⌉`, altrimenti 0.
- **UI:** orizzonte, lead time, periodo di revisione e livello di servizio configurabili;
  grafico storico (ultime 8 settimane) vs previsione per SKU/negozio; tabella piano di riordino
  con filtro "solo da riordinare" ed export CSV.
- Lo storico usato è quello del periodo filtrato (fino alla data di fine); la giacenza è lo
  snapshot attuale del magazzino sintetico. Servono almeno 14 giorni di storico, altrimenti
  viene mostrato un messaggio.

### 🧮 Analisi ABC/XYZ prodotti
- **ABC** per contributo al fatturato: prodotti ordinati per fatturato; un prodotto è A se la
  quota cumulata dei prodotti *precedenti* è < soglia A (default 80%), B se < soglia B
  (default 95%), altrimenti C (quindi il prodotto che fa superare la soglia resta nella classe
  della soglia: c'è sempre almeno un prodotto A). Fatturato nullo → C.
- **XYZ** per variabilità: coefficiente di variazione (dev. std. di popolazione / media)
  delle unità **settimanali** (lun–dom). Le settimane parziali ai bordi del periodo sono escluse;
  servono almeno 2 settimane complete. Default X ≤ 0,10, Y ≤ 0,25, Z oltre (configurabili; le
  soglie sono basse perché i dati sintetici aggregati sono molto regolari). Domanda nulla → Z.
- **UI:** grafico di Pareto (barre quota % + linea cumulata %, stesso asse in %), matrice 3×3
  ABC/XYZ (numero prodotti e fatturato), tabella prodotti con classe e azione consigliata,
  export CSV.

### 🔍 Confronto periodi & anomalie
- **Confronto:** periodo selezionato vs periodo immediatamente precedente di pari durata
  (es. 11–20 mar vs 1–10 mar). KPI con delta (`st.metric`): fatturato, unità, scontrino medio
  (Δ assoluto e %), margine % (Δ in punti percentuali). Tabelle delta per negozio e per
  categoria. Se il periodo precedente è fuori dallo storico (es. intero anno selezionato)
  viene mostrato un avviso.
- **Anomalie** sul fatturato giornaliero: baseline = media mobile dei *w* giorni **precedenti**
  (default 14, il punto non influenza la propria soglia), banda `media ± k·σ` (k default 2,5,
  configurabile). I primi *w* giorni non sono valutati. Anomalie evidenziate sul grafico
  ("Picco"/"Calo") ed elencate in tabella con z-score.

## Struttura

| File | Descrizione |
|------|-------------|
| `app.py` | Entrypoint Streamlit: navigazione e filtri condivisi |
| `common.py` | Helper Streamlit condivisi: caricamento dati in cache, filtri, formattazione, CSV |
| `views/panoramica.py` | Pagina Panoramica |
| `views/previsione.py` | Pagina Previsione domanda & riordino |
| `views/abc_xyz.py` | Pagina Analisi ABC/XYZ |
| `views/confronto.py` | Pagina Confronto periodi & anomalie |
| `data.py` | Generazione dati sintetici e funzioni di aggregazione (pure, testabili) |
| `analytics.py` | Logica di previsione, riordino, ABC/XYZ, confronto e anomalie (pura, senza Streamlit) |
| `app.yaml` | Comando di avvio per Databricks Apps |
| `requirements.txt` | Dipendenze Python |
| `tests/test_data.py`, `tests/test_analytics.py` | Test pytest delle funzioni pure |
| `tests/test_app.py` | Smoke test Streamlit `AppTest` per ogni pagina |

## Limiti noti

- Dati sintetici: il generatore usa volumi inversamente proporzionali al prezzo, quindi il
  fatturato per prodotto è quasi uniforme (~6% ciascuno) e l'ABC con soglie 80/95 risulta
  "piatto" (nessun prodotto C sul totale). Le soglie sono configurabili.
- La giacenza è uno snapshot unico (fine anno) anche se il periodo filtrato termina prima.

## Esecuzione locale

```bash
cd retail-app
pip install -r requirements.txt pytest
streamlit run app.py          # http://localhost:8501
python -m pytest tests -q     # test (pure + AppTest)
```

## Deploy su Databricks Apps

Databricks Apps imposta automaticamente porta/indirizzo di Streamlit
(`DATABRICKS_APP_PORT`), quindi `app.yaml` specifica solo `streamlit run app.py` in headless.

```bash
APP=ag83-retail-insights
DEST=/Workspace/Users/<utente>/$APP

databricks apps create $APP                          # solo la prima volta
# carica solo i file sorgente (niente tests/, venv, cache)
databricks workspace mkdirs $DEST
databricks workspace mkdirs $DEST/views
for f in app.py common.py data.py analytics.py app.yaml requirements.txt views/*.py; do
  databricks workspace import $DEST/$f --file $f --format RAW --overwrite
done
databricks apps deploy $APP --source-code-path $DEST
databricks apps get $APP                              # app_status RUNNING, deployment SUCCEEDED
```
