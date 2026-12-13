"""Environment-backed configuration."""

from __future__ import annotations

import os
from dataclasses import dataclass


def _as_bool(value: str | None, default: bool) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "y", "on"}


@dataclass(frozen=True)
class Settings:
    """Runtime settings with safe local defaults."""

    database_path: str = "data/agent.db"
    llm_model: str = "gpt-5-mini"
    use_llm: bool = True
    news_limit: int = 8
    provider: str = "yfinance"
    llm_timeout: float = 45.0
    llm_reasoning_effort: str = "minimal"
    max_question_chars: int = 500
    max_api_key_chars: int = 400
    news_fallback: bool = True

    @classmethod
    def from_env(cls) -> Settings:
        return cls(
            database_path=os.getenv("STOCK_AGENT_DB", "data/agent.db"),
            llm_model=os.getenv("LLM_MODEL", "gpt-5-mini"),
            use_llm=_as_bool(os.getenv("USE_LLM"), True),
            news_limit=max(1, int(os.getenv("NEWS_LIMIT", "8"))),
            provider=os.getenv("STOCK_DATA_PROVIDER", "yfinance").lower(),
            llm_timeout=float(os.getenv("LLM_TIMEOUT", "45")),
            llm_reasoning_effort=os.getenv("LLM_REASONING_EFFORT", "minimal").strip(),
            max_question_chars=max(50, int(os.getenv("MAX_QUESTION_CHARS", "500"))),
            max_api_key_chars=max(20, int(os.getenv("MAX_API_KEY_CHARS", "400"))),
            news_fallback=_as_bool(os.getenv("NEWS_FALLBACK"), True),
        )
