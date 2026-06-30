"""zenith-charts backend — FastAPI app.

Serves ChartSpec / TableSpec JSON built from SEC EDGAR (fundamentals) and FMP
(market) data. The React frontend renders the specs with Recharts.

Every request, data fetch, chart build, and LLM planning decision is written to
an append-only audit log (see app/audit.py and GET /api/audit).

Run:  uvicorn app.main:app --reload --port 8200
Docs: http://localhost:8200/docs
"""

from __future__ import annotations

import time

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api.charts import router as charts_router
from app.audit import audit_event, read_recent
from app.config import settings

app = FastAPI(title="Zenith Charts API", version="0.2.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def audit_requests(request: Request, call_next):
    """Record every HTTP request with method, path, status, and duration."""
    start = time.perf_counter()
    response = await call_next(request)
    audit_event(
        "http",
        method=request.method,
        path=request.url.path,
        query=str(request.url.query),
        status=response.status_code,
        ms=round((time.perf_counter() - start) * 1000, 1),
    )
    return response


app.include_router(charts_router)


@app.get("/healthz", tags=["meta"])
def healthz():
    return {"status": "ok"}


@app.get("/api/audit", tags=["meta"])
def get_audit(limit: int = 100):
    """Read the most recent audit events (newest first) for review."""
    return read_recent(limit)
