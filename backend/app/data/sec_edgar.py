"""Standalone SEC EDGAR XBRL fundamentals lookup (no service/DB/key needed).

Talks directly to SEC's free public XBRL API. This is the fundamentals data
source for the chart agent (revenue / net income / margin / cash-flow / FCF).

SEC rules: every request needs a descriptive User-Agent (see config), and the
rate limit is ~10 req/s — so company_tickers.json and each companyfacts
response are cached.

Smoke test:  python -m app.data.sec_edgar AAPL revenue
"""

from __future__ import annotations

import functools
import re
import sys
from datetime import date
from typing import Optional

import httpx

from app.audit import audit_event
from app.config import settings

EDGAR_BASE = "https://data.sec.gov"
TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"

ANNUAL_FORMS = {"10-K", "10-K/A", "20-F", "20-F/A"}
_MIN_ANNUAL_DAYS = 350

CONCEPT_MAP: dict[str, list[str]] = {
    "revenue": [
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "Revenues",
        "SalesRevenueNet",
        "RevenueFromContractWithCustomerIncludingAssessedTax",
    ],
    "gross_profit": ["GrossProfit"],
    "operating_income": ["OperatingIncomeLoss"],
    "net_income": ["NetIncomeLoss"],
    "operating_cash_flow": ["NetCashProvidedByUsedInOperatingActivities"],
    "investing_cash_flow": ["NetCashProvidedByUsedInInvestingActivities"],
    "financing_cash_flow": ["NetCashProvidedByUsedInFinancingActivities"],
    "capital_expenditures": [
        "PaymentsToAcquirePropertyPlantAndEquipment",
        "PaymentsToAcquireProductiveAssets",
    ],
    "cost_of_goods_sold": ["CostOfGoodsAndServicesSold", "CostOfRevenue"],
    "cash": [
        "CashAndCashEquivalentsAtCarryingValue",
        "CashCashEquivalentsAndShortTermInvestments",
    ],
    "total_debt": ["LongTermDebt", "LongTermDebtAndCapitalLeaseObligations"],
}

_MARGIN_PARTS: dict[str, tuple[str, str]] = {
    "gross": ("gross_profit", "revenue"),
    "operating": ("operating_income", "revenue"),
    "net": ("net_income", "revenue"),
}


def _headers() -> dict[str, str]:
    return {"User-Agent": settings.EDGAR_USER_AGENT}


def _normalize_ticker(raw: str) -> str:
    t = raw.strip().upper().lstrip("$")
    if ":" in t:
        t = t.split(":", 1)[1]
    t = re.sub(r"\.(US|UK|L|T|HK|TO|AX)$", "", t)
    t = re.sub(r"[./]([A-Z])$", r"-\1", t)
    return t


@functools.lru_cache(maxsize=1)
def _ticker_table() -> dict[str, str]:
    resp = httpx.get(TICKERS_URL, headers=_headers(), timeout=20)
    resp.raise_for_status()
    table: dict[str, str] = {}
    for entry in resp.json().values():
        ticker = str(entry.get("ticker", "")).upper()
        cik = str(entry.get("cik_str", "")).zfill(10)
        if ticker:
            table[ticker] = cik
    return table


def get_cik(ticker: str) -> Optional[str]:
    return _ticker_table().get(_normalize_ticker(ticker))


@functools.lru_cache(maxsize=256)
def get_company_facts(cik: str) -> dict:
    url = f"{EDGAR_BASE}/api/xbrl/companyfacts/CIK{cik}.json"
    resp = httpx.get(url, headers=_headers(), timeout=30)
    resp.raise_for_status()
    audit_event("data_fetch", source="sec_edgar", cik=cik, url=url, status=resp.status_code)
    return resp.json()


def edgar_url(cik: str, accession: str | None) -> str | None:
    """Build a link to the source filing folder on SEC EDGAR."""
    if not accession:
        return None
    return (
        f"https://www.sec.gov/Archives/edgar/data/"
        f"{cik.lstrip('0')}/{accession.replace('-', '')}/"
    )


def _to_date(s: str) -> Optional[date]:
    try:
        return date.fromisoformat(s)
    except (ValueError, TypeError):
        return None


def _annual_entries(units: dict) -> list[dict]:
    entries = (
        units.get("USD")
        or units.get("USD/shares")
        or units.get("shares")
        or next(iter(units.values()), [])
    )
    out: list[dict] = []
    for e in entries:
        if e.get("form") not in ANNUAL_FORMS:
            continue
        end = e.get("end", "")
        if len(end) != 10:
            continue
        start = e.get("start")
        if start and len(start) == 10:
            d0, d1 = _to_date(start), _to_date(end)
            if d0 and d1 and (d1 - d0).days < _MIN_ANNUAL_DAYS:
                continue
        out.append(e)
    return out


def get_fundamental_series(ticker: str, metric: str) -> list[dict]:
    """Annual series for one metric, oldest->newest, one row per fiscal year.

    Returns [] if ticker/metric can't be resolved. NEVER fabricates.
    """
    concepts = CONCEPT_MAP.get(metric.lower())
    if not concepts:
        return []
    cik = get_cik(ticker)
    if not cik:
        return []

    gaap = get_company_facts(cik).get("facts", {}).get("us-gaap", {})
    for concept in concepts:
        node = gaap.get(concept)
        if not node:
            continue
        entries = _annual_entries(node.get("units", {}))
        if not entries:
            continue
        by_end: dict[str, dict] = {}
        for e in entries:
            end = e["end"]
            prev = by_end.get(end)
            if prev is None or e.get("filed", "") > prev.get("filed", ""):
                by_end[end] = e
        series = [
            {
                "fiscal_year": int(e["end"][:4]),
                "period_end": e["end"],
                "value": float(e["val"]),
                "concept": concept,
                "form": e.get("form"),
                "accession": e.get("accn"),
                "filed": e.get("filed"),
                "cik": cik,
                "url": edgar_url(cik, e.get("accn")),
            }
            for e in by_end.values()
        ]
        series.sort(key=lambda r: r["period_end"])
        audit_event(
            "series_resolved", source="sec_edgar", ticker=ticker.upper(),
            metric=metric.lower(), concept=concept, rows=len(series),
        )
        return series
    return []


def get_margin_series(ticker: str, kind: str = "net") -> list[dict]:
    if kind not in _MARGIN_PARTS:
        return []
    num_metric, den_metric = _MARGIN_PARTS[kind]
    numerator = {r["fiscal_year"]: r for r in get_fundamental_series(ticker, num_metric)}
    revenue = {r["fiscal_year"]: r["value"] for r in get_fundamental_series(ticker, den_metric)}
    out: list[dict] = []
    for fy in sorted(numerator):
        rev = revenue.get(fy)
        if rev:
            out.append(
                {
                    "fiscal_year": fy,
                    "period_end": numerator[fy]["period_end"],
                    "value": round(numerator[fy]["value"] / rev * 100, 2),
                }
            )
    return out


def get_free_cash_flow_series(ticker: str) -> list[dict]:
    ocf = {r["fiscal_year"]: r for r in get_fundamental_series(ticker, "operating_cash_flow")}
    capex = {r["fiscal_year"]: r["value"] for r in get_fundamental_series(ticker, "capital_expenditures")}
    out: list[dict] = []
    for fy in sorted(ocf):
        if fy in capex:
            out.append(
                {
                    "fiscal_year": fy,
                    "period_end": ocf[fy]["period_end"],
                    "value": ocf[fy]["value"] - abs(capex[fy]),
                }
            )
    return out


def format_usd(v: float) -> str:
    sign = "-" if v < 0 else ""
    a = abs(v)
    if a >= 1e12:
        return f"{sign}${a / 1e12:.2f}T"
    if a >= 1e9:
        return f"{sign}${a / 1e9:.2f}B"
    if a >= 1e6:
        return f"{sign}${a / 1e6:.2f}M"
    return f"{sign}${a:,.0f}"


if __name__ == "__main__":
    tkr = sys.argv[1] if len(sys.argv) > 1 else "AAPL"
    met = sys.argv[2] if len(sys.argv) > 2 else "revenue"
    if met == "free_cash_flow":
        rows = get_free_cash_flow_series(tkr)
    elif met.endswith("_margin"):
        rows = get_margin_series(tkr, met.replace("_margin", ""))
    else:
        rows = get_fundamental_series(tkr, met)
    for r in rows:
        v = r["value"]
        shown = f"{v:.2f}%" if met.endswith("_margin") else format_usd(v)
        print(r["fiscal_year"], r["period_end"], shown)
