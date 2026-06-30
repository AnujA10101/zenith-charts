"""Chart Agent — natural-language -> chart.

The LLM only produces a ChartPlan (which chart + which ticker(s) + optional
date range). It NEVER produces data values — code calls builders.build_chart()
for the numbers. If no OpenAI key is configured, or the LLM call fails or
returns something invalid, the agent falls back to a deterministic keyword
planner so the endpoint always works.

Every planning decision is written to the audit log (query, method, model,
chosen plan), so you can review why a given chart was produced.
"""

from __future__ import annotations

import json
import re

from app.audit import audit_event, new_trace_id
from app.config import settings
from app.core import builders
from app.schemas.chart import ChartPlan

_KEYWORDS: list[tuple[str, str]] = [
    ("free cash flow", "free_cash_flow"),
    ("fcf", "free_cash_flow"),
    ("cash vs debt", "cash_vs_debt"),
    ("debt", "cash_vs_debt"),
    ("margin", "margin_trend"),
    ("cash flow", "cash_flow_table"),
    ("net income", "net_income_trend"),
    ("profit", "net_income_trend"),
    ("revenue", "revenue_trend"),
    ("sales", "revenue_trend"),
    ("source", "source_table"),
    ("compare", "indexed_comparison"),
    (" vs ", "indexed_comparison"),
    ("performance", "price_performance_table"),
    ("price", "price_history"),
]

_TICKER_RE = re.compile(r"\$?\b([A-Z]{1,5})\b")
# words that look like tickers but aren't, so the fallback doesn't grab them
_STOPWORDS = {"A", "I", "THE", "VS", "AND", "OR", "OF", "FOR", "ME", "MY"}


class ChartAgent:
    def __init__(self, llm_client=None, use_llm: bool | None = None):
        self._llm = llm_client
        # Auto-enable the LLM path when a key exists, unless explicitly overridden.
        if use_llm is None:
            use_llm = bool(settings.OPENAI_API_KEY)
        self._use_llm = use_llm

    async def generate_chart(self, query: str, trace_id: str | None = None) -> dict:
        trace_id = trace_id or new_trace_id()
        plan, method = await self._plan(query, trace_id)

        audit_event(
            "agent_plan", trace_id=trace_id, query=query, method=method,
            model=(settings.CHART_LLM_MODEL if method == "llm" else None),
            chart_id=plan.chart_id, symbols=plan.symbols,
        )

        if not plan.symbols or plan.chart_id not in builders.CHART_CATALOG:
            return {"format": "error",
                    "message": "Couldn't determine a ticker and chart from that request."}

        ticker = ",".join(plan.symbols)
        spec = builders.build_chart(
            plan.chart_id, ticker, trace_id=trace_id,
            from_date=plan.from_date, to_date=plan.to_date,
        )
        payload = spec.model_dump()
        fmt = "table" if "rows" in payload else "chart"
        if fmt == "chart" and not payload.get("labels"):
            return {"format": "empty", "chart_id": plan.chart_id,
                    "message": f"No data found for {ticker} / {plan.chart_id}."}
        return {"format": fmt, **payload}

    # ---- planning ----
    async def _plan(self, query: str, trace_id: str) -> tuple[ChartPlan, str]:
        if self._use_llm:
            try:
                return await self._plan_with_llm(query), "llm"
            except Exception as exc:  # any LLM/parse/validation failure -> fallback
                audit_event("agent_plan_fallback", trace_id=trace_id, error=str(exc))
        return self._plan_fallback(query), "fallback"

    def _plan_fallback(self, query: str) -> ChartPlan:
        q = query.lower()
        chart_id = next((cid for kw, cid in _KEYWORDS if kw in q), "revenue_trend")
        symbols = [t for t in _TICKER_RE.findall(query) if t not in _STOPWORDS]
        if not symbols:
            first = (query.split() or [""])[0].upper()
            symbols = [first] if first else []
        # single-ticker charts only need the first symbol
        if not builders.CHART_CATALOG.get(chart_id, {}).get("multi"):
            symbols = symbols[:1]
        return ChartPlan(symbols=symbols, chart_id=chart_id)

    async def _plan_with_llm(self, query: str) -> ChartPlan:
        """Structured planning via OpenAI (the 'strong' model tier).

        Returns a validated ChartPlan. Raises on any problem so _plan() can
        fall back deterministically.
        """
        client = self._get_client()
        catalog_lines = "\n".join(
            f"- {cid}: {m['label']}"
            + (" (accepts multiple tickers)" if m["multi"] else "")
            for cid, m in builders.CHART_CATALOG.items()
        )
        system = (
            "You route a user's request to exactly one financial chart. "
            "Choose a chart_id from this list and the ticker symbol(s):\n"
            f"{catalog_lines}\n\n"
            "Return ONLY JSON: {\"chart_id\": str, \"symbols\": [str], "
            "\"from_date\": null, \"to_date\": null}. "
            "Use uppercase tickers. Use multiple symbols only for charts that accept them. "
            "Do NOT include any data values."
        )
        resp = await client.chat.completions.create(
            model=settings.CHART_LLM_MODEL,
            messages=[{"role": "system", "content": system},
                      {"role": "user", "content": query}],
            response_format={"type": "json_object"},
            temperature=0,
        )
        data = json.loads(resp.choices[0].message.content)
        plan = ChartPlan(**data)
        if plan.chart_id not in builders.CHART_CATALOG or not plan.symbols:
            raise ValueError(f"invalid plan from LLM: {data}")
        return plan

    def _get_client(self):
        if self._llm is None:
            from openai import AsyncOpenAI  # imported lazily so no key = no import cost
            self._llm = AsyncOpenAI(api_key=settings.OPENAI_API_KEY)
        return self._llm
