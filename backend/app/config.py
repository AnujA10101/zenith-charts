"""Central configuration for the zenith-charts backend.

All values come from environment variables (see .env.example), so nothing
secret is hardcoded. Model-tiering vars are included now so the LLM chart
agent can be wired in later without touching the data/chart paths.
"""

from __future__ import annotations

import os
from functools import lru_cache

from dotenv import load_dotenv
from pydantic import BaseModel

load_dotenv()


class Settings(BaseModel):
    # --- SEC EDGAR (fundamentals backend) ---
    # SEC REQUIRES a descriptive User-Agent with a real contact email.
    EDGAR_USER_AGENT: str = os.getenv(
        "EDGAR_USER_AGENT", "UnboundX Zenith charts@unboundxinc.com"
    )

    # --- FMP (market / price backend) ---
    FMP_BASE_URL: str = os.getenv("FMP_BASE_URL", "https://financialmodelingprep.com/api")
    FMP_API_KEY: str = os.getenv("FMP_API_KEY", "")

    # --- LLM model tiering (used once the chart agent is wired in) ---
    OPENAI_API_KEY: str = os.getenv("OPENAI_API_KEY", "")
    CHAT_LLM_MODEL: str = os.getenv("CHAT_LLM_MODEL", "gpt-4o-mini")
    CHART_LLM_MODEL: str = os.getenv("CHART_LLM_MODEL", "gpt-4o")

    # --- App ---
    CORS_ORIGINS: list[str] = os.getenv(
        "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
    ).split(",")


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
