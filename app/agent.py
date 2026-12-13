"""Question routing and orchestration for the Taiwan stock agent."""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from .domain.models import AgentResponse, AnalysisBundle, AnalysisRequest, ToolResult
from .llm import LLMAnalyzer
from .providers import MarketDataProvider, normalize_tw_symbol
from .tools import (
    DatabaseTool,
    FundamentalTool,
    NewsSearchTool,
    PriceTool,
    TechnicalAnalysisTool,
)


class ToolPlanner:
    """Lightweight intent router; deterministic routing is easy to inspect and test."""

    _technical_terms = ("技術", "均線", "RSI", "MACD", "趨勢", "支撐", "壓力", "布林")
    _fundamental_terms = ("基本面", "財報", "營收", "獲利", "本益比", "估值", "毛利", "ROE", "公司")
    _news_terms = ("新聞", "消息", "事件", "法說", "公告", "近期", "產業")
    _history_terms = ("歷史", "上次", "過往", "資料庫", "比較")

    def plan(self, question: str) -> dict[str, bool]:
        text = question.upper()
        include_history = any(term.upper() in text for term in self._history_terms)
        price_only = any(phrase in text for phrase in ("只看股價", "只看價格", "僅看股價", "僅看價格"))
        if price_only:
            return {
                "price": True,
                "technical": False,
                "fundamentals": False,
                "news": False,
                "database": True,
                "include_history_context": include_history,
            }
        generic = not any(
            any(term.upper() in text for term in terms)
            for terms in (self._technical_terms, self._fundamental_terms, self._news_terms)
        )
        return {
            "price": True,
            "technical": generic or any(term.upper() in text for term in self._technical_terms),
            "fundamentals": generic
            or any(term.upper() in text for term in self._fundamental_terms),
            "news": generic or any(term.upper() in text for term in self._news_terms),
            "database": True,
            "include_history_context": include_history,
        }


class StockAgent:
    """Orchestrate data tools, synthesis, and local persistence."""

    def __init__(
        self,
        provider: MarketDataProvider,
        store,
        llm: LLMAnalyzer,
        news_limit: int = 8,
    ) -> None:
        self.provider = provider
        self.price_tool = PriceTool(provider)
        self.technical_tool = TechnicalAnalysisTool()
        self.fundamental_tool = FundamentalTool(provider)
        self.news_tool = NewsSearchTool(provider, limit=news_limit)
        self.database_tool = DatabaseTool(store)
        self.llm = llm
        self.planner = ToolPlanner()

    @staticmethod
    def _capture(
        tool_name: str, action: Callable[[], ToolResult], gaps: list[str]
    ) -> ToolResult:
        try:
            result = action()
            if result.status != "ok":
                gaps.append(f"{tool_name} 狀態為 {result.status}：{result.error or '未知原因'}")
            return result
        except Exception as exc:
            message = f"{tool_name} 失敗：{type(exc).__name__}: {exc}"
            gaps.append(message)
            return ToolResult(tool=tool_name, status="failed", error=str(exc), source="unavailable")

    @staticmethod
    def _manifest(result: ToolResult) -> dict[str, Any]:
        return {
            "source": result.source,
            "retrieved_at": result.retrieved_at,
            "data_as_of": result.data_as_of,
            "tool": result.tool,
            "status": result.status,
        }

    @staticmethod
    def _period_for(lookback_days: int) -> str:
        """Map the requested lookback to a yfinance period; 120 sessions need ~6 months."""
        if lookback_days <= 200:
            return "6mo"
        if lookback_days <= 400:
            return "1y"
        if lookback_days <= 800:
            return "2y"
        return "5y"

    def _run_parallel(
        self, jobs: dict[str, Callable[[], ToolResult]], gaps: list[str]
    ) -> dict[str, ToolResult]:
        """Run independent provider calls concurrently to cut wall-clock latency."""
        if not jobs:
            return {}
        with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
            futures = {
                name: pool.submit(self._capture, name, action, gaps)
                for name, action in jobs.items()
            }
            return {name: future.result() for name, future in futures.items()}

    def analyze(self, request: AnalysisRequest) -> AgentResponse:
        symbol = normalize_tw_symbol(request.symbol)
        plan = self.planner.plan(request.question)
        bundle = AnalysisBundle(symbol=symbol, question=request.question, plan=plan)
        gaps = bundle.data_gaps

        # Prior reports are only loaded when the question asks for history;
        # otherwise they would anchor the model to an old conclusion and waste tokens.
        if plan.get("include_history_context"):
            database_context = self._capture(
                "database",
                lambda: self.database_tool.load_context(symbol),
                gaps,
            )
        else:
            database_context = ToolResult(
                tool="database",
                data={"recent_analyses": [], "history_requested": False},
                source="local SQLite",
            )
        bundle.sections["database"] = database_context.to_dict()

        try:
            price_result, history = self.price_tool.run(
                symbol, period=self._period_for(request.lookback_days)
            )
        except Exception as exc:
            gaps.append(f"股價 Tool 失敗：{type(exc).__name__}: {exc}")
            price_result = ToolResult(
                tool="price", status="failed", error=str(exc), source="unavailable"
            )
            history = None
        bundle.sections["price"] = price_result.to_dict()
        bundle.source_manifest.append(self._manifest(price_result))
        try:
            self.database_tool.save_snapshot(symbol, price_result)
        except Exception as exc:
            gaps.append(f"資料庫 Tool 保存股價失敗：{type(exc).__name__}: {exc}")

        if plan["technical"] and history is not None:
            technical_result = self._capture(
                "technical",
                lambda: self.technical_tool.run(history),
                gaps,
            )
        else:
            technical_result = ToolResult(
                tool="technical", status="skipped", data={"reason": "問題未要求技術分析"}
            )
        bundle.sections["technical"] = technical_result.to_dict()
        bundle.source_manifest.append(self._manifest(technical_result))

        jobs: dict[str, Callable[[], ToolResult]] = {}
        if plan["fundamentals"] and request.include_fundamentals:
            jobs["fundamentals"] = lambda: self.fundamental_tool.run(symbol)
        if plan["news"] and request.include_news:
            jobs["news"] = lambda: self.news_tool.run(symbol)
        parallel_results = self._run_parallel(jobs, gaps)

        fundamentals_result = parallel_results.get("fundamentals") or ToolResult(
            tool="fundamentals", status="skipped", data={"reason": "問題未要求基本面"}
        )
        bundle.sections["fundamentals"] = fundamentals_result.to_dict()
        bundle.source_manifest.append(self._manifest(fundamentals_result))

        news_result = parallel_results.get("news") or ToolResult(
            tool="news", status="skipped", data={"items": [], "reason": "問題未要求新聞"}
        )
        bundle.sections["news"] = news_result.to_dict()
        bundle.source_manifest.append(self._manifest(news_result))

        report = self.llm.generate(bundle)
        try:
            analysis_id = self.database_tool.save_analysis(bundle, report)
        except Exception as exc:
            gaps.append(f"資料庫 Tool 保存分析失敗：{type(exc).__name__}: {exc}")
            analysis_id = None
        return AgentResponse(report=report, bundle=bundle, analysis_id=analysis_id)
