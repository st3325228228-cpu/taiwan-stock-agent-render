"""Deterministic question routing for the stock agent."""

from __future__ import annotations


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
