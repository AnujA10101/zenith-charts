"""FMP (Financial Modeling Prep) market/price data — the second backend.

Used for price-history and quote charts. Requires FMP_API_KEY in the env.
Mirrors the data shape sec_edgar returns so the chart builders treat both
backends uniformly.
"""

from __future__ import annotations

from typing import Optional

import httpx

from app.audit import audit_event
from app.config import settings


def _get(path: str, params: Optional[dict] = None) -> Optional[dict | list]:
    if not settings.FMP_API_KEY:
        audit_event("data_fetch", source="fmp", path=path, status="skipped_no_key")
        return None
    params = dict(params or {})
    params["apikey"] = settings.FMP_API_KEY
    url = f"{settings.FMP_BASE_URL.rstrip('/')}{path}"
    resp = httpx.get(url, params=params, timeout=20)
    # Never log the API key.
    audit_event("data_fetch", source="fmp", path=path, status=resp.status_code)
    if resp.status_code != 200:
        return None
    return resp.json()


def get_price_history(symbol: str, from_date: str, to_date: str) -> list[dict]:
    """Daily closing prices, oldest->newest.

    Returns [{"date": "YYYY-MM-DD", "close": float}, ...] or [] on failure.
    NEVER fabricates.
    """
    data = _get(
        f"/v3/historical-price-full/{symbol.upper()}",
        {"from": from_date, "to": to_date},
    )
    if not data or "historical" not in data:
        return []
    rows = [
        {"date": d["date"], "close": float(d["close"])}
        for d in data["historical"]
        if d.get("close") is not None
    ]
    rows.sort(key=lambda r: r["date"])
    return rows


def get_quote(symbol: str) -> Optional[dict]:
    data = _get(f"/v3/quote/{symbol.upper()}")
    if isinstance(data, list) and data:
        return data[0]
    return None
