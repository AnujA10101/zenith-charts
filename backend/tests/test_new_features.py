"""Offline tests for the new charts (6-10), provenance, the agent fallback
planner, and audit logging. No network: EDGAR/FMP are monkeypatched.
"""

import asyncio

import pytest

from app.data import sec_edgar, fmp
from app.core import builders
from app.agents.chart_agent import ChartAgent
from app import audit

FACTS = {"facts": {"us-gaap": {
    "Revenues": {"units": {"USD": [
        {"start": "2022-01-01", "end": "2022-12-31", "val": 120, "form": "10-K", "accn": "0000320193-23-000106", "filed": "2023-02-01"},
    ]}},
    "NetIncomeLoss": {"units": {"USD": [
        {"start": "2022-01-01", "end": "2022-12-31", "val": 30, "form": "10-K", "accn": "0000320193-23-000106", "filed": "2023-02-01"},
    ]}},
    "NetCashProvidedByUsedInOperatingActivities": {"units": {"USD": [
        {"start": "2022-01-01", "end": "2022-12-31", "val": 50, "form": "10-K", "accn": "x", "filed": "2023-02-01"},
    ]}},
    "PaymentsToAcquirePropertyPlantAndEquipment": {"units": {"USD": [
        {"start": "2022-01-01", "end": "2022-12-31", "val": 12, "form": "10-K", "accn": "x", "filed": "2023-02-01"},
    ]}},
    "CashAndCashEquivalentsAtCarryingValue": {"units": {"USD": [
        {"end": "2022-12-31", "val": 40, "form": "10-K", "accn": "x", "filed": "2023-02-01"},
    ]}},
    "LongTermDebt": {"units": {"USD": [
        {"end": "2022-12-31", "val": 90, "form": "10-K", "accn": "x", "filed": "2023-02-01"},
    ]}},
}}}


@pytest.fixture(autouse=True)
def _patch(monkeypatch):
    monkeypatch.setattr(sec_edgar, "get_cik", lambda t: "0000320193")
    monkeypatch.setattr(sec_edgar, "get_company_facts", lambda c: FACTS)


# ---- new charts ----

def test_cash_vs_debt_two_series_and_provenance():
    spec = builders.build_chart("cash_vs_debt", "AAPL")
    labels = [s.label for s in spec.series]
    assert labels == ["Cash", "Total debt"]
    i = spec.labels.index("2022")
    assert spec.series[0].data[i] == 40.0
    assert spec.series[1].data[i] == 90.0
    # provenance present and linkable
    assert spec.sources and all(s.period_end for s in spec.sources)


def test_source_table_has_links():
    spec = builders.build_chart("source_table", "AAPL")
    assert spec.columns[0] == "Metric"
    rev_row = next(r for r in spec.rows if r[0] == "Revenue")
    assert rev_row[1] == "2022-12-31"           # period
    assert rev_row[2] == "$120"                  # value
    assert "sec.gov/Archives" in rev_row[5]      # source filing link


def test_revenue_chart_carries_source_refs():
    spec = builders.build_chart("revenue_trend", "AAPL")
    assert spec.sources[0].accession == "0000320193-23-000106"
    assert spec.sources[0].url and "sec.gov" in spec.sources[0].url


# ---- indexed comparison / price performance (FMP, mocked) ----

def test_indexed_comparison_rebased_to_100(monkeypatch):
    hist = {
        "AAPL": [{"date": "2024-01-02", "close": 100}, {"date": "2024-06-03", "close": 150}],
        "MSFT": [{"date": "2024-01-02", "close": 200}, {"date": "2024-06-03", "close": 220}],
    }
    monkeypatch.setattr(fmp, "get_price_history", lambda s, f, t: hist[s])
    spec = builders.build_chart("indexed_comparison", "AAPL,MSFT")
    # both start at 100; AAPL ends at 150, MSFT at 110
    assert spec.series[0].data[0] == 100.0 and spec.series[1].data[0] == 100.0
    assert spec.series[0].data[-1] == 150.0
    assert spec.series[1].data[-1] == 110.0


def test_price_performance_table(monkeypatch):
    monkeypatch.setattr(
        fmp, "get_price_history",
        lambda s, f, t: [{"date": "2024-01-02", "close": 100}, {"date": "2025-01-02", "close": 130}],
    )
    spec = builders.build_chart("price_performance_table", "AAPL")
    assert spec.columns == ["Ticker", "1M", "3M", "6M", "YTD", "1Y"]
    assert spec.rows[0][0] == "AAPL"


# ---- agent fallback planner (no LLM) ----

def test_agent_fallback_routes_keywords():
    agent = ChartAgent(use_llm=False)
    out = asyncio.run(agent.generate_chart("show me AAPL free cash flow"))
    assert out["format"] == "chart"
    assert out["chart_id"] == "free_cash_flow"


def test_agent_fallback_multi_ticker_comparison():
    agent = ChartAgent(use_llm=False)
    plan = agent._plan_fallback("compare AAPL vs MSFT")
    assert plan.chart_id == "indexed_comparison"
    assert plan.symbols == ["AAPL", "MSFT"]


# ---- audit ----

def test_audit_writes_events(tmp_path, monkeypatch):
    monkeypatch.setattr(audit, "_LOG_DIR", str(tmp_path))
    audit.audit_event("unit_test", foo="bar")
    recent = audit.read_recent(10)
    assert recent and recent[0]["kind"] == "unit_test" and recent[0]["foo"] == "bar"
