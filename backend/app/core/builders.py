"""Chart builders: turn sourced data series into a ChartSpec / TableSpec.

Pure transform layer. All numeric values come from EDGAR/FMP only (the LLM is
never in this path, so charts cannot contain fabricated numbers). Every
fundamentals chart also carries `sources` — per-point provenance (filing
accession, filed date, EDGAR link) — so any number is auditable.

Add a chart by writing a builder and registering it in CHART_CATALOG.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Callable, Union

from app.audit import audit_event
from app.data import fmp, sec_edgar
from app.schemas.chart import ChartSeries, ChartSpec, SourceRef, TableSpec

EDGAR_SOURCE = "SEC EDGAR XBRL (10-K)"
FMP_SOURCE = "Financial Modeling Prep"

Spec = Union[ChartSpec, TableSpec]


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------

def _symbols(ticker: str) -> list[str]:
    """Parse one or more comma-separated symbols."""
    return [s.strip().upper() for s in ticker.split(",") if s.strip()]


def _sources_from_rows(label_prefix: str, rows: list[dict]) -> list[SourceRef]:
    return [
        SourceRef(
            label=f"{label_prefix} {r['fiscal_year']}",
            value=r["value"],
            period_end=r["period_end"],
            concept=r.get("concept"),
            accession=r.get("accession"),
            filed=r.get("filed"),
            url=r.get("url"),
        )
        for r in rows
    ]


# --------------------------------------------------------------------------
# Fundamentals charts (SEC EDGAR)
# --------------------------------------------------------------------------

def _fundamental_bar(ticker: str, metric: str, chart_id: str, title: str) -> ChartSpec:
    rows = sec_edgar.get_fundamental_series(_symbols(ticker)[0], metric)
    return ChartSpec(
        chart_id=chart_id,
        chart_type="bar",
        title=f"{_symbols(ticker)[0]} — {title}",
        x_label="Fiscal year",
        y_label="USD",
        labels=[str(r["fiscal_year"]) for r in rows],
        series=[ChartSeries(label=title, data=[r["value"] for r in rows])],
        source=EDGAR_SOURCE,
        unit="USD",
        sources=_sources_from_rows(title, rows),
    )


def build_revenue_trend(ticker: str, **_) -> ChartSpec:
    return _fundamental_bar(ticker, "revenue", "revenue_trend", "Revenue")


def build_net_income_trend(ticker: str, **_) -> ChartSpec:
    return _fundamental_bar(ticker, "net_income", "net_income_trend", "Net income")


def build_free_cash_flow(ticker: str, **_) -> ChartSpec:
    sym = _symbols(ticker)[0]
    rows = sec_edgar.get_free_cash_flow_series(sym)
    # provenance: the underlying OCF + capex filings
    ocf = sec_edgar.get_fundamental_series(sym, "operating_cash_flow")
    capex = sec_edgar.get_fundamental_series(sym, "capital_expenditures")
    return ChartSpec(
        chart_id="free_cash_flow",
        chart_type="bar",
        title=f"{sym} — Free cash flow",
        x_label="Fiscal year",
        y_label="USD",
        labels=[str(r["fiscal_year"]) for r in rows],
        series=[ChartSeries(label="Free cash flow", data=[r["value"] for r in rows])],
        source=EDGAR_SOURCE,
        notes="Free cash flow = operating cash flow − capital expenditures.",
        sources=_sources_from_rows("Operating cash flow", ocf)
        + _sources_from_rows("Capital expenditures", capex),
    )


def build_margin_trend(ticker: str, **_) -> ChartSpec:
    sym = _symbols(ticker)[0]
    kinds = ["gross", "operating", "net"]
    raw = {k: sec_edgar.get_margin_series(sym, k) for k in kinds}
    years = sorted({r["fiscal_year"] for k in kinds for r in raw[k]})
    by_year = {k: {r["fiscal_year"]: r["value"] for r in raw[k]} for k in kinds}
    series = [
        ChartSeries(label=f"{k.capitalize()} margin", data=[by_year[k].get(y) for y in years])
        for k in kinds
    ]
    # provenance: the revenue + numerator filings used
    prov = _sources_from_rows("Revenue", sec_edgar.get_fundamental_series(sym, "revenue"))
    for k, m in (("gross", "gross_profit"), ("operating", "operating_income"), ("net", "net_income")):
        prov += _sources_from_rows(m.replace("_", " ").capitalize(),
                                   sec_edgar.get_fundamental_series(sym, m))
    return ChartSpec(
        chart_id="margin_trend",
        chart_type="line",
        title=f"{sym} — Margin trend",
        x_label="Fiscal year",
        y_label="%",
        labels=[str(y) for y in years],
        series=series,
        source=EDGAR_SOURCE,
        unit="%",
        sources=prov,
    )


def build_cash_vs_debt(ticker: str, **_) -> ChartSpec:
    sym = _symbols(ticker)[0]
    cash = sec_edgar.get_fundamental_series(sym, "cash")
    debt = sec_edgar.get_fundamental_series(sym, "total_debt")
    years = sorted({r["fiscal_year"] for r in cash + debt})
    cash_by = {r["fiscal_year"]: r["value"] for r in cash}
    debt_by = {r["fiscal_year"]: r["value"] for r in debt}
    return ChartSpec(
        chart_id="cash_vs_debt",
        chart_type="bar",
        title=f"{sym} — Cash vs debt",
        x_label="Fiscal year",
        y_label="USD",
        labels=[str(y) for y in years],
        series=[
            ChartSeries(label="Cash", data=[cash_by.get(y) for y in years]),
            ChartSeries(label="Total debt", data=[debt_by.get(y) for y in years]),
        ],
        source=EDGAR_SOURCE,
        sources=_sources_from_rows("Cash", cash) + _sources_from_rows("Total debt", debt),
    )


def build_source_table(ticker: str, **_) -> TableSpec:
    """Auditability chart: latest filing behind each headline metric."""
    sym = _symbols(ticker)[0]
    metrics = [
        ("revenue", "Revenue"),
        ("net_income", "Net income"),
        ("operating_cash_flow", "Operating cash flow"),
        ("cash", "Cash"),
        ("total_debt", "Total debt"),
    ]
    rows: list[list[str]] = []
    prov: list[SourceRef] = []
    for metric, label in metrics:
        series = sec_edgar.get_fundamental_series(sym, metric)
        if not series:
            rows.append([label, "—", "—", "—", "—", "—"])
            continue
        last = series[-1]
        rows.append([
            label,
            last["period_end"],
            sec_edgar.format_usd(last["value"]),
            last.get("concept") or "—",
            last.get("filed") or "—",
            last.get("url") or "—",
        ])
        prov.append(SourceRef(
            label=label, value=last["value"], period_end=last["period_end"],
            concept=last.get("concept"), accession=last.get("accession"),
            filed=last.get("filed"), url=last.get("url"),
        ))
    return TableSpec(
        chart_id="source_table",
        title=f"{sym} — Data sources (latest filing per metric)",
        columns=["Metric", "Period", "Value", "XBRL concept", "Filed", "Source filing"],
        rows=rows,
        source=EDGAR_SOURCE,
        sources=prov,
    )


def build_cash_flow_table(ticker: str, **_) -> TableSpec:
    sym = _symbols(ticker)[0]
    metrics = [
        ("operating_cash_flow", "Operating"),
        ("investing_cash_flow", "Investing"),
        ("financing_cash_flow", "Financing"),
    ]
    data = {m: {r["fiscal_year"]: r for r in sec_edgar.get_fundamental_series(sym, m)}
            for m, _ in metrics}
    years = sorted({y for m, _ in metrics for y in data[m]})
    rows = []
    prov: list[SourceRef] = []
    for y in years:
        row = [str(y)]
        for m, label in metrics:
            r = data[m].get(y)
            row.append(sec_edgar.format_usd(r["value"]) if r else "—")
            if r:
                prov.append(SourceRef(label=f"{label} {y}", value=r["value"],
                                      period_end=r["period_end"], concept=r.get("concept"),
                                      accession=r.get("accession"), filed=r.get("filed"),
                                      url=r.get("url")))
        rows.append(row)
    return TableSpec(
        chart_id="cash_flow_table",
        title=f"{sym} — Cash flow statement (annual)",
        columns=["Fiscal year"] + [label for _, label in metrics],
        rows=rows,
        source=EDGAR_SOURCE,
        sources=prov,
    )


# --------------------------------------------------------------------------
# Market charts (FMP)
# --------------------------------------------------------------------------

def build_price_history(ticker: str, from_date: str | None = None,
                        to_date: str | None = None, **_) -> ChartSpec:
    sym = _symbols(ticker)[0]
    to_date = to_date or date.today().isoformat()
    from_date = from_date or (date.today() - timedelta(days=365)).isoformat()
    rows = fmp.get_price_history(sym, from_date, to_date)
    return ChartSpec(
        chart_id="price_history",
        chart_type="line",
        title=f"{sym} — Price history",
        x_label="Date",
        y_label="USD",
        labels=[r["date"] for r in rows],
        series=[ChartSeries(label=f"{sym} close", data=[r["close"] for r in rows])],
        source=FMP_SOURCE,
    )


def build_indexed_comparison(ticker: str, from_date: str | None = None,
                             to_date: str | None = None, **_) -> ChartSpec:
    """Compare multiple tickers, each normalized to 100 at the first common date."""
    symbols = _symbols(ticker)
    to_date = to_date or date.today().isoformat()
    from_date = from_date or (date.today() - timedelta(days=365)).isoformat()
    closes = {s: {r["date"]: r["close"] for r in fmp.get_price_history(s, from_date, to_date)}
              for s in symbols}
    # common dates across all symbols, in order
    common = sorted(set.intersection(*[set(c) for c in closes.values()])) if all(closes.values()) else []
    series = []
    for s in symbols:
        if not common:
            series.append(ChartSeries(label=s, data=[]))
            continue
        base = closes[s][common[0]]
        series.append(ChartSeries(label=s, data=[round(closes[s][d] / base * 100, 2) for d in common]))
    return ChartSpec(
        chart_id="indexed_comparison",
        chart_type="line",
        title=f"Indexed comparison — {', '.join(symbols)}",
        x_label="Date",
        y_label="Index (start = 100)",
        labels=common,
        series=series,
        source=FMP_SOURCE,
        unit="index",
        notes="Each series rebased to 100 at the first shared trading day.",
    )


def _pct_return(closes: dict[str, float], days: int | None = None,
                ytd: bool = False) -> str:
    """Return formatted % change over a trailing window (or YTD)."""
    if not closes:
        return "—"
    dates = sorted(closes)
    last_date, last = dates[-1], closes[dates[-1]]
    if ytd:
        target = f"{last_date[:4]}-01-01"
    else:
        target = (datetime.fromisoformat(last_date) - timedelta(days=days)).date().isoformat()
    # nearest trading day on/after the target
    past_dates = [d for d in dates if d >= target]
    if not past_dates:
        return "—"
    past = closes[past_dates[0]]
    if not past:
        return "—"
    pct = (last / past - 1) * 100
    return f"{'+' if pct >= 0 else ''}{pct:.1f}%"


def build_price_performance_table(ticker: str, **_) -> TableSpec:
    symbols = _symbols(ticker)
    to_date = date.today().isoformat()
    from_date = (date.today() - timedelta(days=400)).isoformat()
    rows = []
    for s in symbols:
        closes = {r["date"]: r["close"] for r in fmp.get_price_history(s, from_date, to_date)}
        rows.append([
            s,
            _pct_return(closes, 30),
            _pct_return(closes, 90),
            _pct_return(closes, 180),
            _pct_return(closes, ytd=True),
            _pct_return(closes, 365),
        ])
    return TableSpec(
        chart_id="price_performance_table",
        title=f"Price performance — {', '.join(symbols)}",
        columns=["Ticker", "1M", "3M", "6M", "YTD", "1Y"],
        rows=rows,
        source=FMP_SOURCE,
    )


# --------------------------------------------------------------------------
# Catalog / dispatch
# --------------------------------------------------------------------------

CHART_CATALOG: dict[str, dict] = {
    "revenue_trend":            {"label": "Revenue trend",        "backend": "edgar", "multi": False, "builder": build_revenue_trend},
    "net_income_trend":         {"label": "Net income trend",     "backend": "edgar", "multi": False, "builder": build_net_income_trend},
    "margin_trend":             {"label": "Margin trend",         "backend": "edgar", "multi": False, "builder": build_margin_trend},
    "cash_flow_table":          {"label": "Cash flow table",      "backend": "edgar", "multi": False, "builder": build_cash_flow_table},
    "free_cash_flow":           {"label": "Free cash flow",       "backend": "edgar", "multi": False, "builder": build_free_cash_flow},
    "cash_vs_debt":             {"label": "Cash vs debt",         "backend": "edgar", "multi": False, "builder": build_cash_vs_debt},
    "price_history":            {"label": "Price history",        "backend": "fmp",   "multi": False, "builder": build_price_history},
    "indexed_comparison":       {"label": "Indexed comparison",   "backend": "fmp",   "multi": True,  "builder": build_indexed_comparison},
    "price_performance_table":  {"label": "Price performance",    "backend": "fmp",   "multi": True,  "builder": build_price_performance_table},
    "source_table":             {"label": "Source table",         "backend": "edgar", "multi": False, "builder": build_source_table},
}


def list_charts() -> list[dict]:
    return [
        {"chart_id": cid, "label": m["label"], "backend": m["backend"], "multi": m["multi"]}
        for cid, m in CHART_CATALOG.items()
    ]


def build_chart(chart_id: str, ticker: str, *, trace_id: str | None = None, **kwargs) -> Spec:
    meta = CHART_CATALOG.get(chart_id)
    if not meta:
        raise KeyError(f"Unknown chart_id: {chart_id}")
    builder: Callable[..., Spec] = meta["builder"]
    spec = builder(ticker, **kwargs)
    payload = spec.model_dump()
    audit_event(
        "chart_built", trace_id=trace_id, chart_id=chart_id, ticker=ticker.upper(),
        backend=meta["backend"], source=payload.get("source"),
        points=len(payload.get("labels", payload.get("rows", []))),
        source_refs=len(payload.get("sources", [])),
    )
    return spec
