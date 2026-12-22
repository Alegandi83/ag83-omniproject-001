# Retail Insights — Databricks App

Dashboard Streamlit + Plotly per il dominio **Retail**, deployata come Databricks App
(`ag83-retail-insights`).

L'app genera in memoria un **dataset sintetico deterministico** (seed fisso): 12 mesi di
vendite giornaliere per 8 negozi in 4 regioni (Nord, Centro, Sud, Isole), 5 categorie e 16
prodotti, con unità, scontrini, fatturato, costo, margine e giacenze di magazzino.
Non richiede SQL warehouse, Unity Catalog né permessi aggiuntivi.

## Funzionalità

- **Filtri (sidebar):** intervallo date, regione, negozio, categoria, Top N, granularità trend.
- **KPI:** fatturato, unità vendute, scontrino medio, margine lordo %.
- **Grafici:** trend fatturato/margine (giorno/settimana/mese), fatturato per categoria,
  top N prodotti.
- **Tabella performance negozi:** fatturato, margine, scontrini, scontrino medio, quota.
- **Alert sotto-scorta:** articoli con giacenza ≤ punto di riordino (7 giorni di copertura),
  con quantità d'ordine suggerita per arrivare a 21 giorni.

## Struttura

| File | Descrizione |
|------|-------------|
| `app.py` | UI Streamlit |
| `data.py` | Generazione dati sintetici e funzioni di aggregazione (pure, testabili) |
| `app.yaml` | Comando di avvio per Databricks Apps |
| `requirements.txt` | Dipendenze Python |
| `tests/test_data.py` | Test pytest per `data.py` |

## Esecuzione locale

```bash
cd retail-app
pip install -r requirements.txt pytest
streamlit run app.py          # http://localhost:8501
python -m pytest tests -q     # test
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
for f in app.py data.py app.yaml requirements.txt; do
  databricks workspace import $DEST/$f --file $f --format RAW --overwrite
done
databricks apps deploy $APP --source-code-path $DEST
databricks apps get $APP                              # app_status RUNNING, deployment SUCCEEDED
```
