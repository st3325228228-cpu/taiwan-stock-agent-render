"""Transparent instrumentation used only by the benchmark harness.

The decorators forward every call unchanged and record counters on the side, so
measured runs execute exactly the same code path as production requests.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from typing import Any, TypeVar

import pandas as pd

from app.domain.models import AnalysisBundle, ToolResult

T = TypeVar("T")


class CountingProvider:
    """Wrap a MarketDataProvider and count calls, failures and statuses."""

    def __init__(self, inner: Any) -> None:
        self.inner = inner
        self.name = getattr(inner, "name", type(inner).__name__)
        self.calls: Counter[str] = Counter()
        self.failures: Counter[str] = Counter()
        self.statuses: Counter[str] = Counter()

    def _timed(self, method: str, action: Callable[[], T]) -> T:
        try:
            result = action()
        except Exception:
            self.failures[method] += 1
            raise
        finally:
            self.calls[method] += 1
        status = getattr(result, "status", None)
        if isinstance(status, str):
            self.statuses[status] += 1
        return result

    def fetch_history(self, symbol: str, period: str = "2y") -> pd.DataFrame:
        return self._timed("fetch_history", lambda: self.inner.fetch_history(symbol, period))

    def fetch_snapshot(
        self, symbol: str, history: pd.DataFrame | None = None
    ) -> ToolResult:
        return self._timed(
            "fetch_snapshot", lambda: self.inner.fetch_snapshot(symbol, history=history)
        )

    def fetch_fundamentals(self, symbol: str) -> ToolResult:
        return self._timed("fetch_fundamentals", lambda: self.inner.fetch_fundamentals(symbol))

    def fetch_news(self, symbol: str, limit: int = 8) -> ToolResult:
        return self._timed("fetch_news", lambda: self.inner.fetch_news(symbol, limit))

    @property
    def total_calls(self) -> int:
        return sum(self.calls.values())

    @property
    def total_failures(self) -> int:
        return sum(self.failures.values())

    def snapshot(self) -> dict[str, Any]:
        return {
            "provider": self.name,
            "calls": dict(self.calls),
            "total_calls": self.total_calls,
            "failures": dict(self.failures),
            "total_failures": self.total_failures,
            "statuses": dict(self.statuses),
        }


class CountingLLM:
    """Wrap an LLMAnalyzer and record prompt size plus provider-reported tokens."""

    def __init__(self, inner: Any) -> None:
        self.inner = inner
        self.calls = 0
        self.prompt_chars = 0
        self.usage_tokens = 0
        self.fallbacks = 0

    def generate(self, bundle: AnalysisBundle) -> str:
        self.calls += 1
        text = self.inner.generate(bundle)
        self.prompt_chars += int(getattr(self.inner, "last_prompt_chars", 0) or 0)
        usage = getattr(self.inner, "last_usage", None) or {}
        self.usage_tokens += int(usage.get("total_tokens", 0) or 0)
        if getattr(self.inner, "last_error", None):
            self.fallbacks += 1
        return text

    def snapshot(self) -> dict[str, Any]:
        return {
            "calls": self.calls,
            "prompt_chars": self.prompt_chars,
            "usage_tokens": self.usage_tokens,
            "fallbacks": self.fallbacks,
            # Traditional Chinese averages roughly 1.5-2 characters per token;
            # dividing by 2 keeps the estimate conservative (an upper bound).
            "prompt_tokens_estimated": round(self.prompt_chars / 2),
        }
