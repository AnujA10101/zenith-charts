# Zenith Charts

Financial charting service for Zenith. Builds **ChartSpec / TableSpec JSON** from
real data and renders it in a React website.

- **Fundamentals** (revenue, net income, margins, cash flow, free cash flow) → **SEC EDGAR XBRL** (free public API, no key).
- **Market / price** → **FMP** (needs an API key).
- The LLM never produces the numbers — it only (later) picks *what* to chart. Values come straight from filings/FMP, so charts can't be hallucinated.

```
zenith-charts/
  backend/      FastAPI — data → ChartSpec JSON   (Python)
  frontend/     React + Recharts website          (Vite)
```

## v1 scope
The first five fundamentals charts plus a price chart:
revenue trend · net income trend · margin trend · cash-flow table · free cash flow · price history.

---

## Run the backend
```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # add FMP_API_KEY (and your EDGAR contact email)
uvicorn app.main:app --reload --port 8200
```
- API docs: http://localhost:8200/docs
- Smoke test the EDGAR client directly: `python -m app.data.sec_edgar AAPL revenue`
- Run tests (offline, no network): `pytest`

## Run the frontend
```bash
cd frontend
npm install
npm run dev        # http://localhost:5173  (proxies /api to :8200)
```

---

## How it fits together
```
React (Recharts)  ──GET /api/charts/{id}?ticker=──►  FastAPI
                                                       │
                                   ┌───────────────────┴───────────────────┐
                              fundamentals?                            market?
                          app/data/sec_edgar.py                    app/data/fmp.py
                                   │                                       │
                                   └────────► app/core/builders.py ◄───────┘
                                              (series → ChartSpec/TableSpec)
                                                       │
                                              JSON {format, ...} ──► frontend renders
```

## Architecture notes
- `app/schemas/chart.py` — the ChartSpec/TableSpec contract (shared with the frontend).
- `app/core/builders.py` — add a chart by writing a builder + registering it in `CHART_CATALOG`.
- `app/agents/chart_agent.py` — natural-language → chart. Works today with a keyword
  fallback; swap in the LLM planner (model tiering via `CHART_LLM_MODEL`) to finish the
  agentic layer. See `../zenith-ai/CHART_AGENT_SPEC.md`.
- Data values come **only** from EDGAR/FMP. Empty results return an explicit empty
  state — never fabricated numbers.

## Status
- ✅ Backend data → ChartSpec path (6 charts) — verified with offline fixture tests.
- ✅ React + Recharts frontend rendering ChartSpec/TableSpec.
- ⏳ LLM chart agent — scaffolded with keyword fallback; LLM planner is a TODO.
- ⏳ Charts 6–10 from the priority list (cash vs debt, indexed comparison, etc.).
