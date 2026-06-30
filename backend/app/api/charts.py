"""Chart API routes.

GET  /api/charts                      -> list available charts (for the UI menu)
GET  /api/charts/{chart_id}           -> build one chart for a ticker (returns a spec)
POST /api/charts/agent                -> natural-language -> chart (LLM agent; see agents/)
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import JSONResponse

from app.agents.chart_agent import ChartAgent
from app.audit import audit_event, new_trace_id
from app.core import builders

router = APIRouter(prefix="/api/charts", tags=["charts"])

_agent = ChartAgent()


@router.get("")
def get_chart_catalog() -> list[dict]:
    """List the charts the UI can request."""
    return builders.list_charts()


@router.get("/{chart_id}")
def get_chart(
    chart_id: str,
    ticker: str = Query(..., min_length=1, description="Stock symbol, e.g. AAPL"),
    from_date: str | None = Query(None, alias="from"),
    to_date: str | None = Query(None, alias="to"),
):
    """Build a single chart. Returns a ChartSpec or TableSpec as JSON.

    The response always includes a `format` field ("chart" | "table") so the
    frontend knows which renderer to use.
    """
    trace_id = new_trace_id()
    audit_event("api_request", trace_id=trace_id, route="get_chart",
                chart_id=chart_id, ticker=ticker.upper())
    try:
        spec = builders.build_chart(chart_id, ticker, trace_id=trace_id,
                                    from_date=from_date, to_date=to_date)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Unknown chart_id: {chart_id}")
    except Exception as exc:  # network/data errors -> 502, never a fake chart
        audit_event("api_error", trace_id=trace_id, route="get_chart", error=str(exc))
        raise HTTPException(status_code=502, detail=f"Data source error: {exc}")

    payload = spec.model_dump()
    fmt = "table" if "rows" in payload else "chart"
    # Empty result -> explicit empty state, never fabricated
    if fmt == "chart" and not payload.get("labels"):
        return JSONResponse(
            {"format": "empty", "chart_id": chart_id,
             "message": f"No data found for {ticker.upper()} / {chart_id}."}
        )
    return JSONResponse({"format": fmt, **payload})


@router.post("/agent")
async def chart_from_query(body: dict):
    """Natural-language entry point: {"query": "Apple revenue last 5 years"}.

    Routes through the LLM chart agent, which decides the chart + ticker and
    then builds the spec from real data.
    """
    query = (body or {}).get("query", "").strip()
    if not query:
        raise HTTPException(status_code=400, detail="Missing 'query'")
    result = await _agent.generate_chart(query)
    return JSONResponse(result)
