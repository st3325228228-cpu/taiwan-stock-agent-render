"""Ports the application layer depends on.

Application code imports these Protocols only; concrete yfinance, SQLite or
OpenAI adapters live in `app.infrastructure` and are wired in the composition
root (`app.api`, `app.main`, `web.py`). Tests can substitute fakes without
network access.
"""

from __future__ import annotations

from typing import Any, Protocol

import pandas as pd

from ..domain.models import AnalysisBundle, ToolResult


class MarketDataProvider(Protocol):
    """Minimal market data contract used by the tools."""

    name: str

    def fetch_history(self, symbol: str, period: str = "2y") -> pd.DataFrame:
        ...

    def fetch_snapshot(
        self, symbol: str, history: pd.DataFrame | None = None
    ) -> ToolResult:
        ...

    def fetch_fundamentals(self, symbol: str) -> ToolResult:
        ...

    def fetch_news(self, symbol: str, limit: int = 8) -> ToolResult:
        ...


class NewsSource(Protocol):
    """One place news can come from (provider, TWSE, RSS)."""

    name: str

    def fetch(self, symbol: str, limit: int = 8) -> ToolResult:
        ...


class ReportGenerator(Protocol):
    """Turns structured evidence into a Markdown report."""

    def generate(self, bundle: AnalysisBundle) -> str:
        ...


class AnalysisRepository(Protocol):
    """Persistence contract for analyses and evidence snapshots."""

    def save_snapshot(self, symbol: str, tool: str, payload: dict[str, Any]) -> None:
        ...

    def save_analysis(self, bundle: AnalysisBundle, report: str) -> int:
        ...

    def recent_analyses(self, symbol: str, limit: int = 3) -> list[dict[str, Any]]:
        ...
