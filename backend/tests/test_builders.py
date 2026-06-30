"""Offline tests for the data->spec path. No network: we inject a synthetic
SEC companyfacts fixture and assert the builders produce correct specs.
"""

import pytest

from app.data import sec_edgar
from app.core import builders

FACTS = {"facts": {"us-gaap": {
    "Revenues": {"units": {"USD": [
        {"start": "2021-01-01", "end": "2021-12-31", "val": 100, "form": "10-K", "accn": "a1", "filed": "2022-02-01"},
        {"start": "2022-01-01", "end": "2022-12-31", "val": 120, "form": "10-K", "accn": "a2", "filed": "2023-02-01"},
        # restatement of 2021 filed later -> should win (101 not 100)
        {"start": "2021-01-01", "end": "2021-12-31", "val": 101, "form": "10-K", "accn": "a2", "filed": "2023-02-01"},
        # quarterly noise -> must be excluded
        {"start": "2022-10-01", "end": "2022-12-31", "val": 35, "form": "10-K", "accn": "a2", "filed": "2023-02-01"},
    ]}},
    "NetIncomeLoss": {"units": {"USD": [
        {"start": "2021-01-01", "end": "2021-12-31", "val": 20, "form": "10-K", "accn": "a1", "filed": "2022-02-01"},
        {"start": "2022-01-01", "end": "2022-12-31", "val": 30, "form": "10-K", "accn": "a2", "filed": "2023-02-01"},
    ]}},
    "GrossProfit": {"units": {"USD": [
        {"start": "2022-01-01", "end": "2022-12-31", "val": 60, "form": "10-K", "accn": "a2", "filed": "2023-02-01"},
    ]}},
    "OperatingIncomeLoss": {"units": {"USD": [
        {"start": "2022-01-01", "end": "2022-12-31", "val": 40, "form": "10-K", "accn": "a2", "filed": "2023-02-01"},
    ]}},
    "NetCashProvidedByUsedInOperatingActivities": {"units": {"USD": [
        {"start": "2022-01-01", "end": "2022-12-31", "val": 50, "form": "10-K", "accn": "a2", "filed": "2023-02-01"},
    ]}},
    "NetCashProvidedByUsedInInvestingActivities": {"units": {"USD": [
        {"start": "2022-01-01", "end": "2022-12-31", "val": -15, "form": "10-K", "accn": "a2", "filed": "2023-02-01"},
    ]}},
    "NetCashProvidedByUsedInFinancingActivities": {"units": {"USD": [
        {"start": "2022-01-01", "end": "2022-12-31", "val": -20, "form": "10-K", "accn": "a2", "filed": "2023-02-01"},
    ]}},
    "PaymentsToAcquirePropertyPlantAndEquipment": {"units": {"USD": [
        {"start": "2022-01-01", "end": "2022-12-31", "val": 12, "form": "10-K", "accn": "a2", "filed": "2023-02-01"},
    ]}},
}}}


@pytest.fixture(autouse=True)
def _patch_edgar(monkeypatch):
    monkeypatch.setattr(sec_edgar, "get_cik", lambda t: "0000000001")
    monkeypatch.setattr(sec_edgar, "get_company_facts", lambda c: FACTS)
    # clear lru cache so patched funcs are used
    sec_edgar.get_company_facts.cache_clear() if hasattr(sec_edgar.get_company_facts, "cache_clear") else None


def test_revenue_trend_uses_restated_value_and_drops_quarter():
    spec = builders.build_chart("revenue_trend", "X")
    assert spec.chart_type == "bar"
    assert spec.labels == ["2021", "2022"]
    assert spec.series[0].data == [101.0, 120.0]  # restated 2021 wins; no quarterly row
    assert spec.source == "SEC EDGAR XBRL (10-K)"


def test_net_income_trend():
    spec = builders.build_chart("net_income_trend", "X")
    assert spec.series[0].data == [20.0, 30.0]


def test_margin_trend_percentages():
    spec = builders.build_chart("margin_trend", "X")
    assert spec.unit == "%"
    # 2022 only has gross/operating; net exists 2021+2022
    labels = spec.labels
    net = spec.series[2]
    i2022 = labels.index("2022")
    assert net.data[i2022] == pytest.approx(25.0)  # 30/120
    gross = spec.series[0]
    assert gross.data[i2022] == pytest.approx(50.0)  # 60/120


def test_free_cash_flow():
    spec = builders.build_chart("free_cash_flow", "X")
    i = spec.labels.index("2022")
    assert spec.series[0].data[i] == pytest.approx(38.0)  # 50 - 12


def test_cash_flow_table():
    spec = builders.build_chart("cash_flow_table", "X")
    assert spec.columns == ["Fiscal year", "Operating", "Investing", "Financing"]
    row2022 = next(r for r in spec.rows if r[0] == "2022")
    assert row2022[1] == "$50"          # operating
    assert row2022[2] == "-$15"         # investing (negative rendered cleanly)
