"""Output contracts shared by the backend and the React frontend.

A ChartSpec / TableSpec is renderer-agnostic JSON. The frontend reads it and
draws the chart with Recharts — the backend never renders pixels, and the LLM
never produces the numeric `data` (those come only from EDGAR/FMP).
"""

from __future__ import annotations

from typing import List, Literal, Optional

from pydantic import BaseModel, Field

ChartType = Literal["line", "bar", "area"]

DISCLAIMER = "Informational only. Not financial advice."


class SourceRef(BaseModel):
    """Provenance for an individual data point — makes every number auditable."""

    label: str                          # what this number is, e.g. "Revenue 2023"
    value: Optional[float] = None
    period_end: Optional[str] = None
    concept: Optional[str] = None       # the XBRL concept tag (EDGAR)
    accession: Optional[str] = None     # SEC filing accession number
    filed: Optional[str] = None         # filing date
    url: Optional[str] = None           # link to the source filing / API


class ChartSeries(BaseModel):
    label: str
    data: List[Optional[float]]  # aligned to ChartSpec.labels; None = gap (never faked)
    color: Optional[str] = None


class ChartSpec(BaseModel):
    chart_id: str                       # e.g. "revenue_trend"
    chart_type: ChartType
    title: str
    x_label: str
    y_label: str
    labels: List[str]                   # x-axis categories (fiscal years or dates)
    series: List[ChartSeries]
    source: str                         # "SEC EDGAR XBRL (10-K)" | "Financial Modeling Prep"
    unit: str = "USD"
    notes: Optional[str] = None
    sources: List[SourceRef] = Field(default_factory=list)  # per-point provenance
    disclaimer: str = DISCLAIMER


class TableSpec(BaseModel):
    chart_id: str
    title: str
    columns: List[str]
    rows: List[List[str]]
    source: str
    notes: Optional[str] = None
    sources: List[SourceRef] = Field(default_factory=list)
    disclaimer: str = DISCLAIMER


class ChartPlan(BaseModel):
    """What the LLM chart agent will emit (structured) once wired in.

    The agent only chooses *what* to chart; code fetches the data and builds
    the ChartSpec from it.
    """

    symbols: List[str] = Field(default_factory=list)
    chart_id: str
    from_date: Optional[str] = None
    to_date: Optional[str] = None
