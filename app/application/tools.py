"""Tool wrappers used by the planner and orchestration layer."""

from __future__ import annotations

from typing import Any

import pandas as pd

from ..domain.indicators import calculate_indicators
from ..domain.models import ToolResult
from .ports import MarketDataProvider, NewsSource


class PriceTool:
    """Read-only latest price and daily OHLCV history tool."""

    name = "股價 Tool"

    def __init__(self, provider: MarketDataProvider) -> None:
        self.provider = provider

    def run(self, symbol: str, period: str = "2y") -> tuple[ToolResult, pd.DataFrame]:
        # One history request feeds both the snapshot and the indicators; the
        # provider also resolves listed (.TW) versus OTC (.TWO) here.
        history = self.provider.fetch_history(symbol, period=period)
        result = self.provider.fetch_snapshot(symbol, history=history)
        return result, history


class TechnicalAnalysisTool:
    """Compute transparent, reproducible daily technical indicators."""

    name = "技術分析 Tool"

    def run(self, history: pd.DataFrame) -> ToolResult:
        result = calculate_indicators(history)
        return ToolResult(tool="technical", data=result, source="local calculation")


class FundamentalTool:
    """Read-only company profile and provider fundamental fields."""

    name = "基本面 Tool"

    def __init__(self, provider: MarketDataProvider) -> None:
        self.provider = provider

    def run(self, symbol: str) -> ToolResult:
        return self.provider.fetch_fundamentals(symbol)


class NewsSearchTool:
    """Read-only recent news search tool."""

    name = "新聞搜尋 Tool"

    def __init__(
        self,
        provider: MarketDataProvider,
        limit: int = 8,
        source: NewsSource | None = None,
    ) -> None:
        self.provider = provider
        self.limit = limit
        # With a source, the tool goes through the fallback chain; without one
        # it keeps the original single-provider behaviour (offline tests, bench).
        self.source = source

    def run(self, symbol: str) -> ToolResult:
        if self.source is not None:
            return self.source.fetch(symbol, self.limit)
        return self.provider.fetch_news(symbol, limit=self.limit)


class DatabaseTool:
    """Persistence tool for prior analyses and evidence snapshots."""

    name = "資料庫 Tool"

    # Previous reports are prompt context, not evidence; keep them short so a
    # few long reports cannot crowd out this run's data or inflate token cost.
    excerpt_chars = 600

    def __init__(self, store: Any) -> None:
        self.store = store

    def load_context(self, symbol: str, limit: int = 3) -> ToolResult:
        analyses = self.store.recent_analyses(symbol, limit)
        for item in analyses:
            report = item.pop("report", "") or ""
            item["report_excerpt"] = (
                report
                if len(report) <= self.excerpt_chars
                else report[: self.excerpt_chars] + "…（節錄）"
            )
        return ToolResult(
            tool="database",
            data={"recent_analyses": analyses, "history_requested": True},
            source="local SQLite",
        )

    def save_snapshot(self, symbol: str, result: ToolResult) -> None:
        self.store.save_snapshot(symbol, result.tool, result.to_dict())

    def save_analysis(self, bundle: Any, report: str) -> int:
        return self.store.save_analysis(bundle, report)
