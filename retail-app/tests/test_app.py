"""Streamlit AppTest smoke tests: every page of the multipage app runs cleanly."""

from datetime import date
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

APP_DIR = Path(__file__).resolve().parents[1]

PAGES = {
    "views/panoramica.py": "🛒 Retail Insights",
    "views/previsione.py": "📈 Previsione domanda & riordino",
    "views/abc_xyz.py": "🧮 Analisi ABC/XYZ prodotti",
    "views/confronto.py": "🔍 Confronto periodi & anomalie",
}


def _app() -> AppTest:
    return AppTest.from_file(str(APP_DIR / "app.py"), default_timeout=60)


@pytest.mark.parametrize("page", list(PAGES))
def test_page_runs_without_exceptions(page):
    at = _app().run()
    if page != "views/panoramica.py":
        at.switch_page(page).run()
    assert not at.exception, at.exception
    assert at.title[0].value == PAGES[page]


@pytest.mark.parametrize("page", list(PAGES))
def test_page_handles_single_day_period(page):
    """Very short period: insufficient history must show a message, not crash."""
    at = _app().run()
    if page != "views/panoramica.py":
        at.switch_page(page).run()
    at.date_input[0].set_value((date(2026, 6, 10), date(2026, 6, 10))).run()
    assert not at.exception, at.exception
    if page in ("views/previsione.py", "views/confronto.py"):
        assert len(at.info) >= 1


def test_comparison_with_previous_period_data():
    at = _app().run()
    at.switch_page("views/confronto.py").run()
    at.date_input[0].set_value((date(2026, 11, 1), date(2026, 12, 31))).run()
    assert not at.exception, at.exception
    assert len(at.metric) == 4
    assert all(m.delta for m in at.metric)
    assert len(at.dataframe) >= 2


def test_comparison_default_filters_falls_back_to_last_n_days():
    at = _app().run()
    at.switch_page("views/confronto.py").run()
    assert not at.exception, at.exception
    assert any("Uso gli ultimi 28 giorni" in i.value for i in at.info)
    assert len(at.metric) == 4 and all(m.delta for m in at.metric)
    assert len(at.dataframe) >= 2


def test_comparison_last_n_mode_selectable():
    at = _app().run()
    at.switch_page("views/confronto.py").run()
    radio = next(r for r in at.radio if r.label == "Finestra di confronto")
    radio.set_value("last_n").run()
    at.number_input[0].set_value(14).run()
    assert not at.exception, at.exception
    assert not any("Uso gli ultimi" in i.value for i in at.info)
    assert any("Periodo corrente: 18/12/2026 – 31/12/2026" in c.value for c in at.caption)
